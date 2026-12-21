"""Durable, project-local requests for direct Board replies.

A launch with pending messages waits for their delivery before provider
checks, proof work or child launches. Failed delivery stays queued.
"""
from pathlib import Path
import json
import os
import uuid

from shared import board
from shared import live_mail
from shared import decision_inbox
from shared import locks
import projects
import quota_brakes
import subproject_manager
from shared import subprojects


def _file(root):
    return Path(root, "board", "queued_asks.json")


def _lock(root):
    folder = _file(root).parent
    folder.mkdir(exist_ok=True)
    return locks.FileLock(str(folder / ".asks.lock"))


def pending(root):
    try:
        return json.loads(_file(root).read_text("utf8"))
    except FileNotFoundError:
        return []


def active(root, pid=None):
    return (projects.running(root) and (pid is None or projects.pid(root) == pid)
            and not subproject_manager.launch_blocker(root)
            and not subproject_manager.stopping(root) and not quota_brakes.reason(root))


def starting(root):
    gate = subprojects.read_object(Path(root, ".qed-start.json"))
    return gate.get("state") == "sending" and gate.get("pid") == projects.pid(root) and bool(gate.get("pid"))


def launch(root, start, *, wait_parent=False):
    """Serialize the off-to-live transition with submit, including other UI servers."""
    with _lock(root):
        if projects.running(root):
            raise RuntimeError("Project already started.")
        token = uuid.uuid4().hex if wait_parent or pending(root) else None
        path = Path(root, ".qed-start.json")
        gate = dict(token=token, owner=os.getpid(), state="sending")
        if token:
            subprojects.write(path, gate)
        try:
            pid = start(token)
            if token:
                items = pending(root)
                for item in items:
                    item.pop("sending", None)
                subprojects.write(_file(root), items)
                subprojects.write(path, dict(gate, pid=pid))
            else:
                path.unlink(missing_ok=True)
            return pid, token
        except BaseException:
            if token:
                subprojects.write(path, dict(gate, state="failed"))
            raise


def finish_start(root, pid, token, success):
    with _lock(root):
        path = Path(root, ".qed-start.json")
        gate = subprojects.read_object(path)
        if gate.get("token") != token or gate.get("pid") != pid:
            return True
        if success and pending(root):
            return False
        subprojects.write(path, dict(gate, state="ready" if success else "failed"))
        return True


def submit(root, target, text, recipients, reply_to, review, *, post_type=None):
    with _lock(root):
        item = dict(target=target, text=text, to=recipients, reply_to=reply_to, review=review)
        if post_type:
            item["post_type"] = post_type
        if active(root) and not starting(root):
            return _post(root, item), projects.pid(root)
        item["key"] = uuid.uuid4().hex
        subprojects.write(_file(root), [*pending(root), item])
        return None, None


def cancel(root, key):
    with _lock(root):
        items = pending(root)
        if any(i["key"] == key and i.get("sending") == projects.pid(root) and projects.running(root)
               for i in items):
            return False
        keep = [i for i in items if i["key"] != key]
        if len(keep) == len(items):
            return False
        subprojects.write(_file(root), keep)
        return True


def _post(root, item):
    return board.post(root, "human", item["text"], to=item["to"], type=item.get("post_type", "question"),
                      reply_to=item["reply_to"], parse_mentions=False,
                      context={"queued_ask": item["key"]} if "key" in item else None)


def claim(root, pid):
    """Serialize servers and cancellation. Only claim one call at a time."""
    with _lock(root):
        items = pending(root)
        if items and active(root, pid):
            item = items[0]
            if item.get("sending") == pid:
                return
            item["sending"] = pid
            # A crash between posting and removing must not duplicate a request.
            history = board.read_all(root)
            msg = next((m for m in history
                        if m["from"] == "human" and m.get("context", {}).get("queued_ask") == item["key"]), None)
            if msg and any(m.get("reply_to") == msg["id"] and m.get("from") == item["target"]
                           and m.get("context", {}).get("live_chat") for m in history):
                item["answered"] = True
            if not msg:
                msg = _post(root, item)
            subprojects.write(_file(root), items)
            return item, msg


def acknowledge(root, item, pid, *, delivered):
    """Keep the original Board ID across a failed or interrupted delivery."""
    with _lock(root):
        items = pending(root)
        if items and items[0]["key"] == item["key"] and items[0].get("sending") == pid:
            if delivered:
                items.pop(0)
            else:
                items[0].pop("sending", None)
            subprojects.write(_file(root), items)


def _groups(tags):
    """Each explicit tag is one destination. Never wake an entire idle category."""
    return [group for tag in tags if (group := board.resolve_handles([tag]))]


def _matches(group, address):
    return "all" in group or address in group or board.base_handle(address) in group


def _responder(group):
    # Broadcast-only recipients have no model. Never silently fall back to the Chair.
    return next((h for h in group if h not in ("human","all","orchestrator")), None)


def _covered(group, groups):
    """When idle, an explicit member answers for the role or group as well."""
    return any(len(other) == 1 and other != group and _matches(group, other[0])
               for other in groups)


def _decision(root, beat):
    current = decision_inbox.active(root, beat)
    if current or not beat.get("decision_guidance") or beat.get("ended") or not beat.get("switch_run"):
        return current
    # The activity heartbeat can be empty between provider calls while a
    # Python tool runs. Only the latest open decision of this launch qualifies.
    numbers = (int(p.stem) for p in decision_inbox.path(root, 1).parent.glob("*.json")
               if p.stem.isascii() and p.stem.isdecimal() and 0 < len(p.stem) <= 9)
    number = max(numbers, default=0)
    if number:
        row = subprojects.read_object(decision_inbox.path(root, number))
        if row.get("open") and row.get("run") == beat["switch_run"]:
            return {"number": number}


def route(root, tags, text, reply_to, review):
    """Select listeners and reserve at most one idle chat per target under the same lock."""
    groups = _groups(tags)
    if not groups:
        raise ValueError("Choose a valid Board recipient.")
    with _lock(root):
        if not active(root) or starting(root):
            items = pending(root)
            added = []
            for group in groups:
                target = _responder(group)
                if target in added or (target and _covered(group, groups)):
                    continue
                added.append(target)
                item = dict(key=uuid.uuid4().hex, target=target or group[0], text=text,
                            to=group, reply_to=reply_to, review=review)
                if not target:
                    item["post_type"] = "info"
                items.append(item)
            subprojects.write(_file(root), items)
            return dict(mode="queued",target=added[0] or groups[0][0],id=None,to=board.resolve_handles(tags)), []
        pid = projects.pid(root)
        beat = projects.heartbeat(root) or {}
        run = beat.get("switch_run") or f"pid:{pid}"
        with live_mail.lock(root):
            listeners = list(live_mail.active(root,run))
            decision = _decision(root, beat) if any(_matches(g, "strategist") for g in groups) else None
            busy = []
            for call in beat.get("active", []):
                job = call.get("activity") or {}
                if job.get("guest"):
                    continue
                handle = live_mail.identity(call.get("call",""),job)
                if handle and board.base_handle(handle) in board.ROLES:
                    busy.append(handle)
            delivered, deferred, idle, recipients = {}, [], [], []
            chair = False
            for group in groups:
                matches = {f:row for f,row in listeners if _matches(group,row["address"])}
                delivered.update(matches)
                seen = [row["address"] for row in matches.values()]
                if decision and _matches(group,"strategist"):
                    chair = True
                    seen.append("strategist")
                for handle in busy:
                    if _matches(group,handle) and handle not in seen:
                        # A private call or a previous runner has no live file.
                        # Keep the directed Board note, never create a second instance.
                        deferred.append(handle)
                        seen.append(handle)
                if not seen:
                    target = _responder(group)
                    if target and _covered(group, groups):
                        continue
                    if target:
                        idle.append(target)
                        seen.append(target)
                    else:
                        seen = group
                recipients.extend(seen)
            recipients = list(dict.fromkeys(recipients))
            idle = list(dict.fromkeys(idle))
            msg = board.post(root, "human", text, to=recipients, type="question", reply_to=reply_to,
                             parse_mentions=False, context={"addressed_as":board.resolve_handles(tags)})
            for file, row in delivered.items():
                live_mail.deliver(file,row,msg)
            if chair:
                try:
                    decision_inbox.send(root,decision["number"],run,"message",text,board_id=msg["id"])
                except ValueError:
                    deferred.append("strategist")
                    chair = False
            chats = [(target,live_mail.register(root,run,target,question=msg["id"]),pid) for target in idle]
            count = len(delivered) + int(chair)
            mode = "live" if count else "ask" if idle else "board"
            return dict(mode=mode, id=msg["id"], target=recipients[0], to=recipients,
                        delivered=count, prompted=idle, deferred=list(dict.fromkeys(deferred))), chats

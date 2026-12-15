"""Durable, project-local requests for direct Board replies.

A launch with pending messages waits for their delivery before provider
checks, proof work or child launches. Failed delivery stays queued.
"""
from pathlib import Path
import json
import os
import uuid

import board
import locks
import projects
import quota_brakes
import subproject_manager
import subprojects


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

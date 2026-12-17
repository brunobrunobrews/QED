"""Durable Hybrid execution records. Only the project dispatcher launches work."""
from pathlib import Path
import hashlib
import json
import re
import time

import board
import family_chair
import knowledge
import settings
import subprojects as sp
from locks import FileLock

FINAL = {"done", "cancelled", "rejected", "withdrawn", "failed"}
GATED = {"investigation", "project", "seminar", "prove", "pipeline", "submit"}
CONTROL = {"prioritize", "redirect", "pause", "submit", "end-sitting", "report"}


def key(*parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:24]


def folder(out):
    return Path(out, "research", "hybrid")


def root(out):
    return next(knowledge.family(out))


def read(out, name):
    return sp.read_object(folder(out) / (name + ".json"))


def write(out, name, data):
    path = folder(out) / (name + ".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    sp.write(path, data)


def lock(out):
    folder(out).mkdir(parents=True, exist_ok=True)
    return FileLock(folder(out) / ".inbox.lock")


def rows(out, group="jobs"):
    return sorted((r for path in (folder(out)/group).glob("*.json")
                   if (r := sp.read_object(path))), key=lambda r: r.get("created", 0))


def current_jobs(out, cfg):
    """A mode change suspends unfinished work. Older unlabelled jobs belong to Hybrid."""
    mode = settings.research_mode(cfg)
    return [r for r in rows(out) if r.get("mode", "hybrid") == mode]


def job(out, jid):
    if not re.fullmatch(r"I[a-f0-9]{24}", str(jid)):
        raise ValueError("Unknown execution ID.")
    return read(out, "jobs/" + jid)


def save(out, row):
    write(out, "jobs/" + row["id"], row)


def enqueue(out, source, kind, actor, data, *, parent=None, target="", rank=3, gated=False):
    jid = "I" + key(source)
    with lock(out):
        old = job(out, jid)
        if old:
            return old
        row = dict(id=jid, mode=read(out,"sitting").get("mode","hybrid"), kind=kind, actor=actor, data=data, target=target,
                   state="approval" if gated else "ready", revision=1,
                   origin=source, created=time.time(), rank=rank,
                   parent=(parent or {}).get("id"), line=(parent or {}).get("line", jid))
        save(out, row)
        return row


def decisions(out, choices):
    """Validate the entire selected set before applying any revision."""
    if not isinstance(choices, list) or not choices:
        raise ValueError("Select one or more pending actions.")
    with lock(out):
        changes = {}
        for item in choices:
            if not isinstance(item,dict):
                raise ValueError("Expected a pending action.")
            row = job(out, item.get("id"))
            if (not row or row["id"] in changes or row["state"] != "approval"
                    or row["revision"] != item.get("revision")):
                raise ValueError("This decision has changed. Refresh the inbox.")
            action = item.get("action")
            if action == "edit":
                field = {"submit": "proof", "seminar": "agenda", "prove":"statement"}.get(row["kind"], "question")
                value = item.get("text")
                if not isinstance(value, str) or not value.strip():
                    raise ValueError("Supply the revised text.")
                row.setdefault("previous", []).append(dict(row["data"]))
                row["data"][field] = value.strip()
                row["data"].pop("body",None)
                row["revision"] += 1
            elif action == "approve":
                row.update(state="ready", approved=row["revision"])
            elif action in ("reject", "withdraw"):
                row.update(state="rejected" if action == "reject" else "withdrawn",
                           result=item.get("reason") or "Human " + action)
            else:
                raise ValueError("Unknown decision.")
            row["decided"] = time.time()
            changes[row["id"]] = row
        for row in changes.values():
            save(out, row)
            if row["state"] in FINAL:
                import hybrid_dispatch
                hybrid_dispatch.wake(out,dict(execution=row["id"],result=row["result"]))


def reconcile_gates(out, cfg):
    review = family_chair.human_review(out, cfg)
    with lock(out):
        for row in current_jobs(out,cfg):
            if row["kind"] not in GATED or row.get("started") or row.get("approved") == row["revision"]:
                continue
            if row["state"] in ("ready", "approval"):
                state = "approval" if review else "ready"
                if state != row["state"]:
                    row["state"] = state
                    save(out, row)


def claim(out, jid, cfg):
    review = family_chair.human_review(out, cfg)
    with lock(out):
        row = job(out, jid)
        if not row or row["state"] != "ready":
            return None
        if (review and row["kind"] in GATED and not row.get("started")
                and row.get("approved") != row["revision"]):
            row.update(state="approval")
            save(out, row)
            return None
        row.update(state="running", started=row.get("started") or time.time())
        save(out, row)
        return row


def profile(out, cfg):
    base = root(out)
    data = read(base, "human")
    if not family_chair.human_review(out, cfg) or not data.get("joined"):
        return {"joined": False, "available": False}
    return data


def participant(out, cfg, data):
    if not family_chair.human_review(out, cfg):
        raise ValueError("Research participation is available in HITL.")
    base = root(out)
    old = read(base, "human")
    info = dict(joined=bool(data.get("joined")), available=bool(data.get("available")),
                topic=str(data.get("topic", "")).strip(), interests=str(data.get("interests", "")).strip())
    if not info["joined"]:
        info["available"] = False
    write(base, "human", info)
    if not info["available"]:
        for project in knowledge.family(base):
            for wait in rows(project,"human_waits"):
                if wait["active"]:
                    write(project,"human_waits/"+str(wait["message"]),dict(wait,active=False))
    if old != info:
        text = ("I'm working on " + info["topic"] if info["topic"] else "Available for research") if info["available"] else "Away from research"
        board.post(str(out), "human", text, parse_mentions=False, context={"participation": True})
    return info


def hold_conversation(out,cfg,message,active):
    if not profile(out,cfg)["available"]:
        raise ValueError("Set yourself available to request a wait.")
    item=next((m for m in board.read_all(out) if m["id"]==message and "human" in m["to"]
               and m["context"].get("request")),None)
    if not item or not item["context"].get("execution"):
        raise ValueError("Choose an active research invitation.")
    jid=item["context"]["execution"]
    with lock(out):
        row=job(out,jid)
        if active and (not row or row["state"] in FINAL or row.get("role")=="strategist"):
            raise ValueError("That conversation has ended or is coordinating the programme. Reply on the Board.")
        write(out,"human_waits/"+str(message),dict(active=active,message=message,execution=jid))
    board.post(out,"human","Please wait for my contribution." if active else "Please carry on.",
               to=[item["from"]],reply_to=message,parse_mentions=False,context=dict(progress=True))


def overview(out, cfg, *, include_profile=True):
    jobs = current_jobs(out,cfg)
    return dict(mode=settings.research_mode(cfg), human=profile(out, cfg) if include_profile else {}, capacity=settings.parallel(cfg)["max_concurrent_agents"],
                approvals=[{k: r.get(k) for k in ("id","kind","revision","actor","data","line","created")}
                           for r in jobs if r["state"] == "approval"],
                work=[dict(id=r["id"], state=r["state"], kind=r["kind"], actor=r["actor"],
                           target=r["target"], line=r["line"], reason=r.get("reason",""),
                           question=r["data"].get("question") or r["data"].get("agenda",""))
                      for r in jobs if r["state"] not in FINAL],
                colleagues=rows(out, "roster"), sitting=read(out,"sitting"),
                closure=read(out,"closure").get("state"))


def diagnostics(out):
    jobs = rows(out)
    return dict(executions=[{k:r.get(k) for k in ("id","line","parent","actor","kind","state",
                "created","started","finished","target","reason","interventions")}
                | {"question": r["data"].get("question")} for r in jobs],
                deliveries=rows(out, "deliveries"), capacity=read(out,"health"))

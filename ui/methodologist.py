"""Idle-time reviews. No ability to launch, stop or steer a research project."""
import asyncio
import os
from pathlib import Path
import time
import uuid

import board_queue
from shared import locks
from shared import method_observations
from shared import methodology
import projects
import quota_brakes
from shared import roles
from shared import settings
import subproject_manager
from shared import subprojects as sp

THRESHOLD = 5
_tasks = {}


def _path(out):
    return Path(out, "methodology", "latest.json")


def latest(out):
    row = sp.read_object(_path(out))
    if row.get("status") == "running" and (type(row.get("pid")) is not int or row["pid"] <= 0
                                             or not projects._alive(row["pid"])):
        row.update(status="interrupted", error="Review interrupted. Request a fresh review.")
    return row


def busy(out):
    return latest(out).get("status") == "running"


def _idle(out):
    root = quota_brakes.tree_root(out)
    return not any(projects.running(d) or board_queue.starting(d)
                   for d in {str(out), root, *subproject_manager.descendants(root)})


def _check(out, cfg, automatic, edits):
    if not Path(out).is_dir() or not _idle(out):
        raise ValueError("Review waits until the project family is idle.")
    if projects.usage_limit(out):
        raise ValueError("The project is waiting for quota.")
    current = projects.config(out)
    policy = settings.research(current)
    if automatic and (not policy["methodologist_auto"] or settings.hitl(current)["mode"] == "hitl"):
        raise ValueError("Automatic review is disabled or requires human approval.")
    if edits and not policy["methodologist_edits"]:
        raise ValueError("Permission to propose changes was withdrawn.")
    if roles.agent(current, "methodologist") != roles.agent(cfg, "methodologist"):
        raise ValueError("Methodologist model changed. Request a fresh review.")
    brakes = quota_brakes.snapshot(current, out, monitor=True)
    if brakes.get("hit"):
        raise ValueError(brakes["hit"])
    if any(r.get("threshold") and r.get("assigned") and not r.get("meter")
           for r in brakes.get("models", [])):
        raise ValueError("A configured quota brake has no current reading.")


def trigger(beat, previous, notes, status):
    run = beat.get("switch_run")
    if not run or not beat.get("methodologist_auto") or beat.get("ended") not in ("finished", "stopped"):
        return None
    fresh = sum(n["ts"] > previous.get("started", 0) for n in notes)
    if previous.get("run") != run:
        if beat["ended"] == "stopped":
            return "Safe Stop"
        if status in ("Complete", "Proof verified", "No proof", "Failed"):
            return "Project conclusion"
    if fresh >= THRESHOLD:
        return "New observations"
    return None


def snapshot(out, cfg):
    row = latest(out)
    notes = Path(out, "methodology", "observations")
    try:
        version = str(notes.stat().st_mtime_ns)
    except OSError:
        version = ""
    role = roles.agent(cfg, "methodologist")
    policy=(cfg.get("network") or {}).get("method_watch",True)
    watch="On next launch" if policy else "Off"
    if projects.running(out):
        beat=sp.read_object(Path(out,"heartbeat.json"))
        if beat.get("method_watch"):
            watch="Available" if policy else "Off next launch"
    return dict(status=row.get("status", "idle"), id=row.get("id"), version=version,watch=watch,
                automatic=settings.research(cfg)["methodologist_auto"] and settings.hitl(cfg)["mode"]!="hitl",
                model=role.get("model", role["provider"]),
                busy=projects.running(out) or not _idle(out), trigger=row.get("trigger"), started=row.get("started"))


def history(out, selected=None):
    row = latest(out)
    reports = []
    for path in sorted(_path(out).parent.glob("review-*.json"), reverse=True):
        if path.is_symlink():
            continue
        record = sp.read_object(path)
        if not record.get("id"):
            continue
        reports.append({k: record.get(k) for k in ("id", "started", "status", "trigger")})
        if record["id"] == selected:
            row = record
    return dict(review=row, reports=reports, observations=method_observations.entries(out))


async def _run(out, cfg, notes, record, notify):
    path = _path(out)
    usage = methodology.Usage()

    def guard():
        _check(out, cfg, record["automatic"], record["edits"])
        if latest(out).get("id") != record["id"]:
            raise ValueError("Review has been superseded.")

    try:
        record["report"] = await methodology.review(out, cfg, notes, record["edits"], guard, usage, record["id"])
        record["status"] = "complete"
    except asyncio.CancelledError:
        record.update(status="interrupted", error="Review interrupted during shutdown.")
        raise
    except Exception as exc:
        record.update(status="failed", error=str(exc))
    finally:
        record.update(ended=time.time(), usage=usage.calls)
        if latest(out).get("id") == record["id"]:
            sp.write(path.with_name("review-" + record["id"] + ".json"), record)
            sp.write(path, record)
        await notify()


def start(out, notify, *, automatic=False):
    """Claim once across backend listeners. A failed job consumes its automatic trigger."""
    cfg = projects.config(out)
    policy = settings.research(cfg)
    if automatic and (not policy["methodologist_auto"] or settings.hitl(cfg)["mode"] == "hitl"):
        return False
    if busy(out):
        if automatic:
            return False
        raise ValueError("A Methodologist review is already running.")
    beat = sp.read_object(Path(out, "heartbeat.json"))
    if automatic and not beat.get("methodologist_auto"):
        return False
    notes = method_observations.entries(out)
    reason = "Manual request"
    if automatic:
        reason = trigger(beat, latest(out), notes, projects.status(out))
        if not reason:
            return False
    edits = policy["methodologist_edits"]
    _check(out, cfg, automatic, edits)
    path = _path(out)
    path.parent.mkdir(parents=True, exist_ok=True)
    with locks.FileLock(path.with_name(".claim.lock")):
        if busy(out) or (automatic and not trigger(beat, latest(out), notes, projects.status(out))):
            return False
        model = roles.agent(cfg, "methodologist")
        record = dict(id=f"{time.time_ns()}-{uuid.uuid4().hex[:8]}", pid=os.getpid(), started=time.time(),
                      status="running", trigger=reason, automatic=automatic, edits=edits,
                      model=model.get("model", model["provider"]), run=beat.get("switch_run"))
        sp.write(path, record)
    task = asyncio.create_task(_run(out, cfg, notes, record, notify))
    _tasks[record["id"]] = task
    task.add_done_callback(lambda _: _tasks.pop(record["id"], None))
    return True


async def shutdown():
    pending = list(_tasks.values())
    for task in pending:
        task.cancel()
    await asyncio.gather(*pending, return_exceptions=True)

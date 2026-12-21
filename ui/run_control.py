"""Run control: stopping a project tree.

One place owns how a stop reaches a run and its attached subprojects: the
subproject locks, the live-launch check, the Safe Stop request, quota-retry
cancellation, queued-child deferral and the kill. The HTTP server, the quota
brakes, the Orchestrator review and crash recovery all call ``stop_tree``.
"""
from __future__ import annotations

import contextlib
from pathlib import Path

from shared import board
import projects
import quota_brakes
import run_watch
from shared import safe_stop
import subproject_manager
from shared import subprojects
from shared.model_runner import clear_usage_limit


def broadcast_wrap(path, group, *, cancelled=False):
    action = "continue" if cancelled else "wrap-up"
    board.post(path, "orchestrator", safe_stop.wrap_message(cancelled=cancelled), to=["all"],
               type="event", parse_mentions=False,
               context={"wrap_up": True, "cancelled": cancelled, "chair_dispatch":f"{action}/{group}"})


def stop_tree(root, body, mode, *, chair=False, brake=False, crash=False):
    """Stop ``root`` and every live descendant as one group.

    ``mode`` is "safe" (each run finishes its current model call, then saves and
    exits), "safe_now" (also broadcast a wrap-up request) or "immediate" (kill now). ``body`` may carry the ``pid``/``run`` the
    operator confirmed; a changed run raises ValueError before anything stops.
    ``chair``: a Orchestrator-review stop of one child. ``brake``: a quota brake (no-op
    when other listeners already stopped this set). ``crash``: a crashed launch.
    Validates every live launch before issuing any stop, and notifies only the
    selected node's parent. Returns True when a Safe Stop is still pending.
    """
    if brake:
        mode = "safe_now"
    if mode not in ("safe", "safe_now", "immediate"):
        raise ValueError("Unknown stop mode.")
    safe = mode != "immediate"
    with contextlib.ExitStack() as held:
        paths = [root]
        # Synchronize with approvals and automatic child launches across web servers.
        for path in paths:
            if Path(path, "subprojects").is_dir():
                held.enter_context(subprojects.lock(path))
                paths.extend(child for child in subproject_manager.direct_children(path) if child not in paths)
        pids = {d: projects.pid(d) if projects.running(d) else None for d in paths}
        if "pid" in body and body["pid"] != pids[root]:
            raise ValueError("Run changed. Reopen Stop to confirm.")
        beats = {d: projects.heartbeat(d) for d in paths if pids[d] is not None}
        root_run = beats.get(root, {}).get("switch_run")
        if crash:
            body = {"run": root_run}
        if brake:
            # Other Harness listeners may already have stopped this exact set.
            if not beats or all(safe_stop.requested(d, b.get("switch_run"))
                                and safe_stop.stop_state(d, b.get("switch_run")).get("brake")
                                for d, b in beats.items()):
                return False
            reason = quota_brakes.reason(root)
            if not reason or quota_brakes.tree_root(root) != root:
                return False
            body = {"run": root_run}
        if ((not root_run and subproject_manager.stopping(root))
                or (safe_stop.requested(root, root_run) and not safe_stop.direct_request(root, root_run))):
            raise ValueError("An ancestor already controls this Safe Stop.")
        if safe:
            for d, beat in beats.items():
                run = beat.get("switch_run")
                if not beat.get("safe_stop") or not run or (d == root and run != body.get("run")):
                    raise ValueError(f"{projects.name(d)} cannot receive Safe Stop yet. Nothing was interrupted.")
        operator = not (chair or brake or crash)
        safe_stop.request_tree(root, beats, immediate=not safe, crash=crash, operator=operator,
                               wrap_up=mode == "safe_now", brake=brake)
        for d in paths:
            run_watch.cancel(d, immediate=mode == "immediate")
            for row in subprojects.requests(d):
                if row["state"] == "queued":
                    if row["direct"] or row.get("approved"):
                        subproject_manager.defer(d, row)
                        continue
                    row.pop("waiting_slot", None)
                    row.update(state="pending", reason="Recheck parent availability before launch")
                    subprojects.save(d, row)
        failures = []
        for d, pid in pids.items():
            if pid is None:
                # Cancel scheduled quota retries, including those of inactive descendants.
                clear_usage_limit(d)
            elif mode == "immediate":
                try:
                    projects.kill(d, expected_pid=pid)
                    if projects._alive(pid):
                        raise RuntimeError("Still active")
                except Exception:
                    failures.append(d)
    if mode == "safe_now":
        for d, beat in beats.items():
            run = beat["switch_run"]
            state = safe_stop.stop_state(d, run)
            if state.get("wrap_up") and safe_stop.requested(d, run):
                broadcast_wrap(d, state["group"])
    if brake:
        for d in dict.fromkeys([root, *beats]):
            board.post(d, "orchestrator", "Quota brake triggered. " + reason, to=["human"],
                       type="event", parse_mentions=False)
    if root not in failures and operator:
        run = beats[root]["switch_run"] if safe and root in beats else None
        if not safe_stop.private(run):
            subproject_manager.mark_direct_stop(root, run)
    if failures:
        raise ValueError("Could not stop " + ", ".join(projects.name(d) for d in failures))
    return safe and bool(beats)

"""Durable launch records shared by all Harness listeners."""
from pathlib import Path

import board
import projects
import safe_stop
import subprojects as sp


def watch(root):
    return Path(root, ".qed-watch.json")


def track(root):
    launch = sp.read_object(Path(root, projects.PID_FILE))
    if launch:
        sp.write(watch(root), launch)


def upgrade(root, beat):
    """One cooperative reload for a process launched before live controls existed."""
    run = beat.get("switch_run")
    if beat.get("live_strategy_controls") or not run or not beat.get("safe_stop"):
        return False
    with board._Lock(str(Path(root, ".qed-watch.lock"))):
        if projects.heartbeat(root).get("switch_run") != run or safe_stop.requested(root, run):
            return False
        track(root)
        sp.write(Path(root, ".qed-upgrade.json"), {"run": run})
        safe_stop.request(root, run)
        return True


def cancel(root, immediate=False):
    Path(root, ".qed-upgrade.json").unlink(missing_ok=True)
    if immediate:
        watch(root).unlink(missing_ok=True)


def inspect_launch(root, stop_tree, resume):
    """Claim a crash or legacy reload once, including after a UI server restart."""
    path = watch(root)
    if not path.exists() and not Path(root, projects.PID_FILE).exists():
        return
    with board._Lock(str(Path(root, ".qed-watch.lock"))):
        alive = projects.running(root)
        if alive and not path.exists():
            track(root)
        launch = sp.read_object(path)
        if not launch:
            return
        hb = sp.read_object(Path(root, "heartbeat.json"))
        if hb.get("ts", 0) < launch["started"] - 1:
            hb = {}
        run = hb.get("switch_run")
        ended = hb.get("ended", "")
        crash = sp.read_object(Path(root, ".qed-crash.json"))
        reason = crash.get("reason") if run and crash.get("run") == run else None
        if not alive and (not ended or ended.startswith("crashed")):
            reason = reason or ended or "Runner exited without a final heartbeat."
        if reason and not launch.get("reported"):
            stop_tree(root, reason)
            sp.write(path, dict(launch, reported=True))
            cancel(root)
        if alive:
            return
        pending = sp.read_object(Path(root, ".qed-upgrade.json"))
        path.unlink(missing_ok=True)
        cancel(root)
        if (not reason and run and pending.get("run") == run and ended == "stopped"
                and safe_stop.direct_request(root, run) and not projects.usage_limit(root)):
            try:
                resume(root)
            except (RuntimeError, ValueError, OSError) as exc:
                board.post(root, "orchestrator", f"Settings saved. Continue when ready. {exc}",
                           to=["human"], type="event", parse_mentions=False)

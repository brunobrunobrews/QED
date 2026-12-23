"""Durable launch records shared by all Harness listeners."""
from pathlib import Path
import time

from shared import board
from shared import locks
from shared import settings
import projects
from shared import safe_stop
from shared import subprojects as sp


def watch(root):
    return Path(root, ".qed-watch.json")


def track(root):
    launch = sp.read_object(Path(root, projects.PID_FILE))
    if launch:
        sp.write(watch(root), launch)


def record_exit(root, pid, code):
    """The parent is the only process that can reliably collect the exit status."""
    with locks.FileLock(str(Path(root, ".qed-watch.lock"))):
        launch = sp.read_object(watch(root))
        if launch and launch.get("pid") == pid:
            sp.write(watch(root), dict(launch, exit_code=code, exited_at=time.time()))


def record_interruption(root, launch, hb, reason):
    # Keep operational facts, never the task payloads or conversation.
    calls = [c.get("call") for c in hb.get("active") or [] if isinstance(c, dict)]
    details = dict(launch=launch, run=hb.get("switch_run"), last_heartbeat=hb.get("at"),
                   stage=hb.get("stage"), active_calls=calls, reason=reason, detected=time.time())
    try:
        folder = Path(root, "research", "diagnostics")
        folder.mkdir(parents=True, exist_ok=True)
        sp.write(folder / f"{int(launch['started'] * 1000)}-exit.json", details)
    except OSError as exc:
        print(f"Could not record interrupted launch: {exc}", flush=True)


def publish_settings(root, run, cfg):
    quick = projects.quick(cfg)
    limits = {k: quick[k] for k in (*settings.PLAN_KEYS, "max_strategies_tried")}
    review = {k: settings.strategist(cfg)[k] for k in settings.REVIEW_KEYS}
    review.update({k: quick[k] for k in ("lightbulb", *settings.LIVE_RESEARCH)})
    review["conference"] = quick["seminar"]  # Runs launched by older versions.
    settings.publish(root, run, quick["branches"], quick["strategist_count"],
                     settings.hitl(cfg), plans=limits, review=review)


def upgrade(root, beat):
    """One cooperative reload for a process launched before live controls existed."""
    run = beat.get("switch_run")
    if beat.get("live_strategy_controls") or not run or not beat.get("safe_stop"):
        return False
    with locks.FileLock(str(Path(root, ".qed-watch.lock"))):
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
    # Acquire the settings lock before the watcher lock, as in a live edit.
    if path.exists() and not sp.read_object(path).get("initialized"):
        with locks.FileLock(str(Path(root, ".qed-config.lock"))):
            launch = sp.read_object(path)
            hb = projects.heartbeat(root)
            run = hb.get("switch_run")
            if (launch and run and hb.get("live_branches") and not launch.get("initialized")
                    and not safe_stop.requested(root, run)):
                config_file = Path(projects.config_path(root))
                if config_file.is_file() and config_file.stat().st_mtime >= launch["started"]:
                    publish_settings(root, run, projects.config(root))
                if sp.read_object(path) == launch:
                    sp.write(path, dict(launch, initialized=True))
    with locks.FileLock(str(Path(root, ".qed-watch.lock"))):
        alive = projects.running(root)
        if alive and not path.exists():
            track(root)
        launch = sp.read_object(path)
        if not launch:
            return
        beat = Path(root, "heartbeat.json")
        hb = sp.read_object(beat)
        # One failed reading is not a death: a run that was beating moments ago is looked at again.
        last = hb.get("ts") or (beat.stat().st_mtime if beat.exists() else 0)
        if not alive and not hb.get("ended") and last >= launch["started"] - 1 and time.time() - last < projects.QUIET_AFTER:
            return
        if hb.get("ts", 0) < launch["started"] - 1:
            hb = {}
        run = hb.get("switch_run")
        ended = hb.get("ended", "")
        crash = sp.read_object(Path(root, ".qed-crash.json"))
        reason = crash.get("reason") if run and crash.get("run") == run else None
        if not alive and (not ended or ended.startswith("crashed")):
            reason = reason or ended or "Runner exited without a final heartbeat."
        if reason and not launch.get("reported"):
            record_interruption(root, launch, hb, reason)
            if "exit_code" in launch:
                reason += f" Process exit code {launch['exit_code']}."
            if hb.get("at"):
                reason += f" Last heartbeat {hb['at']} ({hb.get('stage') or 'unknown stage'})."
            stop_tree(root, reason)
            sp.write(path, dict(launch, reported=True))
            cancel(root)
        if alive:
            return
        if ended == "stopped":
            try:
                from shared import interim_report
                interim_report.capture_old_runner(root, launch["started"])
            except (OSError, ValueError, TypeError) as exc:
                print(f"Could not recover the legacy interim report for {root}: {exc}", flush=True)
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

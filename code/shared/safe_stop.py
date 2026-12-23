"""Cooperative stop requests belong to one launch, never to a future Continue."""
from shared import prompt_text
import asyncio
from contextlib import ExitStack
from contextvars import ContextVar
import hashlib
import json
import time
from shared.locks import FileLock, read_json, replace_file
import os
from pathlib import Path
import uuid


class SafeStop(BaseException):
    """Unwind through agent retry handlers without reporting a model failure."""


current_call = ContextVar("stop_call", default=None)
defer_mailbox_verify = ContextVar("defer_mailbox_verify", default=False)


# The launch ID selects the protocol before the first heartbeat. UI and runner
# agree even after a restart, with no workspace fallback for a missing marker.
_PRIVATE = "v2-"
_waiting = set()


def launch_id(*, loose=False):
    return ("" if loose else _PRIVATE) + uuid.uuid4().hex


def _control_base():
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "QED" / "control"
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "qed" / "control"


def private(run):
    return isinstance(run, str) and run.startswith(_PRIVATE)


def _directory(root, run):
    if not private(run):
        return Path(root)  # Legacy launches and the standalone Loose save protocol.
    project = Path(root).resolve()
    key = hashlib.sha256(os.fsencode(os.path.normcase(project))).hexdigest()
    directory = (_control_base() / key).resolve()
    if directory.is_relative_to(project):
        raise ValueError("QED control storage must be outside the project.")
    return directory


def _lock(root, run):
    directory = _directory(root, run)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    return FileLock(str(directory / ".qed-stop.lock"))


def _write(path, text):
    tmp = path.with_suffix("." + uuid.uuid4().hex + ".tmp")
    tmp.write_text(text, encoding="ascii")
    replace_file(tmp, path)


def wrap_message(*, cancelled=False):
    return prompt_text.load("shared/investigations#continue" if cancelled else "shared/investigations#wrap")


def wrap_cancelled(root, run):
    # Abort removes the launch marker while its last reversible state remains.
    # A busy/unreadable marker, Immediate Stop or a committed brake cannot lift a stop.
    state = stop_state(root, run)
    if not state.get("wrap_up") or not state.get("token"):
        return False
    try:
        (_directory(root, run) / ".qed-stop").stat()
    except FileNotFoundError:
        return True
    except OSError:
        pass
    return False


def stop_state(root, run_id):
    try:
        state = read_json(_directory(root, run_id) / ".qed-stop-state")
        return state if state.get("run") == run_id else {}
    except (OSError, ValueError, AttributeError):
        return {}


def request(root, run_id, *, reversible=False):
    with _lock(root, run_id):
        if requested(root, run_id):
            return pending_id(root, run_id)
        token = uuid.uuid4().hex if reversible else None
        state = dict(run=run_id, token=token, until=time.time() + 5 if token else 0)
        _write(_directory(root, run_id) / ".qed-stop-state", json.dumps(state))
        _write(_directory(root, run_id) / ".qed-stop", run_id)
        return token


def pending_id(root, run_id):
    if requested(root, run_id):
        state = stop_state(root, run_id)
        if not state.get("inherited"):
            return state.get("token")
    return None


def direct_request(root, run_id):
    return requested(root, run_id) and not stop_state(root, run_id).get("inherited")


def pending_tree(leader, run, runs):
    token = pending_id(leader, run)
    if not token:
        return None
    count = sum(1 for path, current in runs.items() if current and requested(path, current)
                and stop_state(path, current).get("token") == token)
    return token if count == stop_state(leader, run).get("members", 1) else None


def request_tree(leader, runs, *, immediate=False, crash=False, operator=False, wrap_up=False, brake=False):
    """An ancestor owns the entire stop, including any earlier child requests."""
    ids = {path: beat.get("switch_run") for path, beat in runs.items()}
    with ExitStack() as locks:
        for path in sorted(ids):
            locks.enter_context(_lock(path, ids[path]))
        previous = {path: stop_state(path, run) for path, run in ids.items() if requested(path, run)}
        if previous.get(leader, {}).get("inherited") and not immediate:
            raise ValueError("An ancestor already controls this Safe Stop.")
        if (not immediate and not crash and not brake and previous
                and (not wrap_up or all(s.get("wrap_up") for s in previous.values()))
                and pending_tree(leader, ids.get(leader), ids)):
            if len(previous) == len(ids) and len(ids) == previous[leader].get("members", 1):
                return  # Repeated request. Keep the original deadline and abort token.
        # Once any runner commits, no subsequent request can reopen its abort window.
        reversible = (not immediate and not crash and not brake and leader in ids
                      and all(b.get("abort_safe_stop") for b in runs.values())
                      and all(state.get("token") for state in previous.values()))
        token = uuid.uuid4().hex if reversible else None
        group = uuid.uuid4().hex if not immediate and not crash else None
        until = time.time() + 5 if token else 0
        written = []
        try:
            for path, run in ids.items():
                # Immediate Stop only invalidates pending requests before processes exit.
                if immediate and path not in previous:
                    continue
                state = dict(run=run, token=token, until=until, members=len(ids), group=group,
                             inherited=path != leader or bool(previous.get(path, {}).get("inherited")))
                if not immediate and (wrap_up or brake or previous.get(path, {}).get("wrap_up")):
                    state["wrap_up"] = True
                if brake:
                    state["brake"] = True
                if operator and path == leader and private(run):
                    state["operator"] = True
                _write(_directory(path, run) / ".qed-stop-state", json.dumps(state))
                written.append(path)
                if path not in previous:
                    _write(_directory(path, run) / ".qed-stop", run)
        except OSError:
            for path in reversed(written):
                if path in previous:
                    _write(_directory(path, ids[path]) / ".qed-stop-state", json.dumps(previous[path]))
                else:
                    (_directory(path, ids[path]) / ".qed-stop").unlink(missing_ok=True)
            raise


def abort_tree(leader, run, token, runs, *, withdrawn=None):
    """The first committed checkpoint closes the abort window for the entire group."""
    if not token or pending_id(leader, run) != token:
        return False
    with ExitStack() as locks:
        for path in sorted(runs):
            if runs[path]:
                locks.enter_context(_lock(path, runs[path]))
        # Another Harness process may have adopted this stop while we waited for locks.
        if pending_tree(leader, run, runs) != token:
            return False
        members = [path for path, current in runs.items() if current and requested(path, current)
                   and stop_state(path, current).get("token") == token]
        if leader not in members or len(members) != stop_state(leader, run).get("members", 1):
            return False
        for path in members:
            state = stop_state(path, runs[path])
            (_directory(path, runs[path]) / ".qed-stop").unlink()
            if withdrawn is not None and state.get("wrap_up"):
                withdrawn[path] = state["group"]
        return True


def abort(root, run_id, token):
    """Only the pending request shown in the UI can be withdrawn."""
    return abort_tree(root, run_id, token, {root: run_id})


def commit(root, run_id, token):
    with _lock(root, run_id):
        if not requested(root, run_id):
            return False
        state = stop_state(root, run_id)
        if state.get("token") != token:
            return False
        if token:
            state["token"] = None
            _write(_directory(root, run_id) / ".qed-stop-state", json.dumps(state))
        return True


def requested(root, run_id):
    if not root or not run_id:
        return False
    try:
        return (_directory(root, run_id) / ".qed-stop").read_text("ascii") == run_id
    except (OSError, UnicodeError):
        return False


async def checkpoint():
    """Hold queued calls at their boundary until withdrawal or final shutdown."""
    from shared import model_runner
    root, run_id, _ACTIVE = model_runner.run_dir(), model_runner.run_id(), model_runner.active_calls()
    if not requested(root, run_id):
        import launch_guard
        if not launch_guard.attached():
            raise SafeStop()
        return
    # A parent may be polling for this answer. Hand queued checks to the durable
    # dispatcher without committing the stop or waiting for that parent to exit.
    if defer_mailbox_verify.get():
        raise SafeStop()
    # Active call dictionaries are serialized into the agent-visible heartbeat.
    own = current_call.get()
    if own is not None:
        _waiting.add(own)
    try:
        while requested(root, run_id):
            state = stop_state(root, run_id)
            token = state.get("token")
            if token and (time.time() < state["until"] or any(
                    key not in _waiting and not c.get("waiting_until") for key, c in _ACTIVE.items())):
                await asyncio.sleep(0.2)
                continue
            if commit(root, run_id, token):
                raise SafeStop()
    finally:
        _waiting.discard(own)


async def delay(seconds):
    """Do not hold a stop request behind a quota or retry timer."""
    until = asyncio.get_running_loop().time() + seconds
    while True:
        await checkpoint()
        remaining = until - asyncio.get_running_loop().time()
        if remaining <= 0:
            return
        await asyncio.sleep(min(1, remaining))


def _wrap_family(path, root, run, *, brake=False):
    """Validate this launch and use the UI's family locks before signalling active calls."""
    import sys
    if requested(path, run) and (not brake or stop_state(path, run).get("brake")):
        return
    if (root / ".ui_pid").exists():
        ui = str(Path(__file__).resolve().parents[2] / "ui")
        if ui not in sys.path:
            sys.path.append(ui)
        import run_control
        leader = str(root)
        beat = run_control.projects.heartbeat(leader)
        if run_control.projects.heartbeat(str(path)).get("switch_run") != run or not beat.get("switch_run"):
            raise ValueError("Launch changed. Recheck before requesting a stop.")
        run_control.stop_tree(leader, {"run": beat["switch_run"]}, "safe_now", brake=brake)
    if not requested(path, run) or (brake and not stop_state(path, run).get("brake")):
        request_tree(str(path), {str(path): dict(switch_run=run)}, wrap_up=True, brake=brake)


def quota_brake(out):
    """Ask siblings to save before the dispatcher waits for their calls to finish."""
    from shared import model_runner, knowledge
    path = Path(out).resolve()
    run = model_runner.run_id()
    if run and Path(model_runner.run_dir()).resolve() == path:
        _wrap_family(path, next(knowledge.family(path)), run, brake=True)


def anomaly(out,actor,reason,source):
    """Use the same family locks, launch checks and wrap-up protocol as Safe Stop Now."""
    from shared import board
    from shared import model_runner
    from shared import knowledge
    path=Path(out).resolve()
    run=model_runner.run_id()
    if not run or Path(model_runner.run_dir()).resolve()!=path:
        raise ValueError("No matching active launch.")
    root=next(knowledge.family(path))
    _wrap_family(path, root, run)
    for dest in dict.fromkeys((path,root)):
        board.post(dest,actor,f"Anomaly · Safe Stop requested by @{board.public_handle(actor)} in {path.name}\n{reason}",
                   to=["human"],type="event",parse_mentions=False,
                   context=dict(derived=True,anomaly=True,chair_dispatch="anomaly/"+source))


def record_fault(root, run, error, stage):
    """Keep the latest stack for this launch and stage. Diagnostics must not prevent stopping."""
    import traceback
    fault = dict(run=run, pid=os.getpid(), ts=time.time(), stage=stage,
                 reason=f"{type(error).__name__}: {str(error)[:300]}",
                 errno=getattr(error, "errno", None), winerror=getattr(error, "winerror", None),
                 traceback="".join(traceback.format_exception(error))[-12000:])
    try:
        folder = Path(root, "research", "diagnostics")
        folder.mkdir(parents=True, exist_ok=True)
        name = hashlib.sha256(str(run).encode()).hexdigest()[:16]
        _write(folder / f"{name}-{stage}.json", json.dumps(fault))
    except OSError:
        print(f"[{stage}] {fault['traceback']}", flush=True)
    return fault


def crash_stop(error):
    """Stop taking new work while other calls reach their save points."""
    from shared import model_runner
    root, run = model_runner.run_dir(), model_runner.run_id()
    if not root or not run:
        return
    fault = record_fault(root, run, error, "crash")
    try:
        _write(Path(root, ".qed-crash.json"), json.dumps(fault))
    except OSError:
        print(f"[Crash] {fault['reason']}", flush=True)
    token = request(root, run)
    if token:
        commit(root, run, token)


async def gather(*calls):
    """A queued panelist hitting a checkpoint must not cancel active siblings."""
    tasks = [asyncio.create_task(call) for call in calls]
    try:
        return await asyncio.gather(*tasks)
    except SafeStop:
        await asyncio.gather(*tasks, return_exceptions=True)
        raise
    except Exception as exc:
        from shared.model_runner import UsageLimitError
        if not isinstance(exc, UsageLimitError):
            crash_stop(exc)
            await asyncio.gather(*tasks, return_exceptions=True)
        raise


PAUSED = "QED_PAUSED"
READY = "QED_READY"


def loose_instruction(branch):
    return (
        "\n\n" + prompt_text.load("loose/loose_prover_context#protocol", branch=branch)
    )


async def save_progress(root, branch, rnd, session, config, tracker, reply):
    """Ask for a single terminal checkpoint if the CLI returned before noticing the flag."""
    from shared import model_runner as mr
    provider = session["session_provider"]
    model = session["session_model"]
    call = f"loose_save_{branch}_r{rnd}"
    prompt = (
        prompt_text.load("loose/loose_prover_context#save", branch=branch, rnd=rnd) + "\n" + reply[-4000:]
    )
    _, merged = mr.resolve_agent_provider_config(config, {"provider": provider, "model": model})
    merged["call_timeout_seconds"] = 60
    opts = None
    if provider == "claude":
        opts = mr.make_claude_options(merged, root)
        opts.update(continue_session_id=session.get("session_id"), call_timeout_seconds=60,
                    checkpoint_only=True, tools=[], permission_mode="plan")
    hb = mr._call_started(provider, {"model": model}, call)
    outcome = "error"
    try:
        note = await asyncio.wait_for(mr.run_model(
            provider, prompt, root, {**config, provider: merged}, claude_opts=opts,
            progress_session={**session, "saving": True}, tracker=tracker, call_name=call,
        ), timeout=65)
        if not note or mr.is_usage_limit(note):
            return ""
        outcome = "ok"
        return note.strip()
    except Exception as exc:
        print(f"Safe Stop: {branch} checkpoint unavailable ({type(exc).__name__}). Keeping saved work.")
        return ""
    finally:
        mr._call_ended(hb, outcome)


def write_progress(work_dir, rnd, note):
    path = Path(work_dir) / f"progress_round_{rnd}.md"
    tmp = path.with_suffix("." + uuid.uuid4().hex + ".tmp")
    tmp.write_text(note, encoding="utf8")
    replace_file(tmp, path)
    return path.name

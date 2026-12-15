"""Cooperative stop requests belong to one launch, never to a future Continue."""
import asyncio
from contextlib import ExitStack
from contextvars import ContextVar
import json
import time
from locks import FileLock, read_json, replace_file
import os
from pathlib import Path
import uuid


class SafeStop(BaseException):
    """Unwind through agent retry handlers without reporting a model failure."""


current_call = ContextVar("stop_call", default=None)


def _write(path, text):
    tmp = path.with_suffix("." + uuid.uuid4().hex + ".tmp")
    tmp.write_text(text, encoding="ascii")
    replace_file(tmp, path)


def _state(root, run_id):
    try:
        state = read_json(Path(root) / ".qed-stop-state")
        return state if state.get("run") == run_id else {}
    except (OSError, ValueError, AttributeError):
        return {}


def request(root, run_id, *, reversible=False):
    with FileLock(str(Path(root) / ".qed-stop.lock")):
        if requested(root, run_id):
            return pending_id(root, run_id)
        token = uuid.uuid4().hex if reversible else None
        state = dict(run=run_id, token=token, until=time.time() + 5 if token else 0)
        _write(Path(root) / ".qed-stop-state", json.dumps(state))
        _write(Path(root) / ".qed-stop", run_id)
        return token


def pending_id(root, run_id):
    if requested(root, run_id):
        state = _state(root, run_id)
        if not state.get("inherited"):
            return state.get("token")
    return None


def direct_request(root, run_id):
    return requested(root, run_id) and not _state(root, run_id).get("inherited")


def pending_tree(leader, run, runs):
    token = pending_id(leader, run)
    if not token:
        return None
    count = sum(1 for path, current in runs.items() if current and requested(path, current)
                and _state(path, current).get("token") == token)
    return token if count == _state(leader, run).get("members", 1) else None


def request_tree(leader, runs, *, immediate=False, crash=False):
    """An ancestor owns the entire stop, including any earlier child requests."""
    with ExitStack() as locks:
        for path in sorted(runs):
            locks.enter_context(FileLock(str(Path(path, ".qed-stop.lock"))))
        ids = {path: beat.get("switch_run") for path, beat in runs.items()}
        previous = {path: _state(path, run) for path, run in ids.items() if requested(path, run)}
        if previous.get(leader, {}).get("inherited") and not immediate:
            raise ValueError("An ancestor already controls this Safe Stop.")
        if not immediate and not crash and previous and pending_tree(leader, ids.get(leader), ids):
            if len(previous) == len(ids) and len(ids) == previous[leader].get("members", 1):
                return  # Repeated request. Keep the original deadline and abort token.
        # Once any runner commits, no subsequent request can reopen its abort window.
        reversible = (not immediate and not crash and leader in ids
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
                _write(Path(path, ".qed-stop-state"), json.dumps(state))
                written.append(path)
                if path not in previous:
                    _write(Path(path, ".qed-stop"), run)
        except OSError:
            for path in reversed(written):
                if path in previous:
                    _write(Path(path, ".qed-stop-state"), json.dumps(previous[path]))
                else:
                    Path(path, ".qed-stop").unlink(missing_ok=True)
            raise


def abort_tree(leader, run, token, runs):
    """The first committed checkpoint closes the abort window for the entire group."""
    if not token or pending_id(leader, run) != token:
        return False
    with ExitStack() as locks:
        for path in sorted(runs):
            locks.enter_context(FileLock(str(Path(path, ".qed-stop.lock"))))
        # Another Harness process may have adopted this stop while we waited for locks.
        if pending_tree(leader, run, runs) != token:
            return False
        members = [path for path, current in runs.items() if current and requested(path, current)
                   and _state(path, current).get("token") == token]
        if leader not in members or len(members) != _state(leader, run).get("members", 1):
            return False
        for path in members:
            Path(path, ".qed-stop").unlink()
        return True


def abort(root, run_id, token):
    """Only the pending request shown in the UI can be withdrawn."""
    return abort_tree(root, run_id, token, {root: run_id})


def commit(root, run_id, token):
    with FileLock(str(Path(root) / ".qed-stop.lock")):
        if not requested(root, run_id):
            return False
        state = _state(root, run_id)
        if state.get("token") != token:
            return False
        if token:
            state["token"] = None
            _write(Path(root) / ".qed-stop-state", json.dumps(state))
        return True


def requested(root, run_id):
    if not root or not run_id:
        return False
    try:
        return (Path(root) / ".qed-stop").read_text("ascii") == run_id
    except (OSError, UnicodeError):
        return False


async def checkpoint():
    """Hold queued calls at their boundary until withdrawal or final shutdown."""
    import model_runner
    root, run_id, _ACTIVE = model_runner.run_dir(), model_runner.run_id(), model_runner.active_calls()
    if not requested(root, run_id):
        import launch_guard
        if not launch_guard.attached():
            raise SafeStop()
        return
    own = _ACTIVE.get(current_call.get(), {})
    own["at_stop"] = True
    try:
        while requested(root, run_id):
            state = _state(root, run_id)
            token = state.get("token")
            if token and (time.time() < state["until"] or any(
                    not c.get("at_stop") and not c.get("waiting_until") for c in _ACTIVE.values())):
                await asyncio.sleep(0.2)
                continue
            if commit(root, run_id, token):
                raise SafeStop()
    finally:
        own.pop("at_stop", None)


async def delay(seconds):
    """Do not hold a stop request behind a quota or retry timer."""
    until = asyncio.get_running_loop().time() + seconds
    while True:
        await checkpoint()
        remaining = until - asyncio.get_running_loop().time()
        if remaining <= 0:
            return
        await asyncio.sleep(min(1, remaining))


def crash_stop(error):
    """Stop taking new work while other calls reach their save points."""
    import model_runner
    root, run = model_runner.run_dir(), model_runner.run_id()
    if not root or not run:
        return
    _write(Path(root, ".qed-crash.json"), json.dumps({
        "run": run, "reason": f"{type(error).__name__}: {str(error)[:300]}"}))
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
        from model_runner import UsageLimitError
        if not isinstance(exc, UsageLimitError):
            crash_stop(exc)
            await asyncio.gather(*tasks, return_exceptions=True)
        raise


PAUSED = "QED_PAUSED"
READY = "QED_READY"


def loose_instruction(branch):
    return (
        f"\n\nOperator stop protocol for branch {branch}: check the project file .qed-stop "
        "between tool calls, before long computations, and before returning. A stop is active "
        "only if its contents equal the switch_run value in heartbeat.json. Ignore old requests. "
        "On Safe Stop, stop exploring immediately. Save partial work in your branch workspace. "
        "Do not overwrite a complete proof with notes. Return QED_PAUSED on the first line, "
        "then a concise progress note with results, unverified claims, files, blockers, and "
        "the next concrete step. If the complete proof is already on disk and ready for "
        "independent verification, use QED_READY instead. Then stop."
    )


async def save_progress(root, branch, rnd, session, config, tracker, reply):
    """Ask for a single terminal checkpoint if the CLI returned before noticing the flag."""
    import model_runner as mr
    provider = session["session_provider"]
    model = session["session_model"]
    call = f"loose_save_{branch}_r{rnd}"
    prompt = (
        f"SAFE STOP requested by the operator for branch {branch}, round {rnd}. "
        "Save your progress and stop now. Do not do more mathematics, start tools, or verify. "
        "The harness will save your reply in the branch workspace. Return QED_READY on the "
        "first line only if the proof is complete and ready for review. Otherwise return "
        "QED_PAUSED. Then summarize verified results, provisional claims, saved files, "
        "open issues and the next concrete step in at most 400 words. End the turn.\n"
        "Last response excerpt (context only):\n" + reply[-4000:]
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

"""Codex CLI adapter (Layer 1 — kernel.providers)."""
from __future__ import annotations

import asyncio
from datetime import datetime
import json
import os
import subprocess
import tempfile
import threading
import time
import uuid

from kernel.runtime import (
    DEFAULT_CALL_TIMEOUT,
    ModelRunnerError,
    UsageLimitError,
    _call_ended,
    _call_started,
    _checkpoint_prompt,
    _hook,
    _resume_key,
    _resume_text,
    _spawn_cli,
    drop_session,
    is_usage_limit,
    kill_process_tree,
    note_call,
    note_session,
    resumable_session,
    run_dir,
    set_session,
)
from shared import provider_sessions as sessions
from shared import safe_stop


DEFAULT_CODEX_MODEL = "gpt-6.2-astra"
# Highest efforts for general-purpose models in the Codex CLI catalog.
CODEX_MODEL_MAX_EFFORT = {
    "gpt-6.3-astra": "ultra",
    DEFAULT_CODEX_MODEL: "ultra", "gpt-6.2-sol": "ultra",
    "gpt-6.1-terra": "ultra", "gpt-6.1-sol": "ultra",
    "gpt-6-astra": "ultra", "gpt-6-sol": "ultra", "gpt-6-luna": "max",
    "gpt-5.6-sol": "ultra", "gpt-5.6-terra": "ultra", "gpt-5.6-luna": "max",
    "gpt-5.5": "xhigh",
}


CODEX_EFFORTS = ("low", "medium", "high", "xhigh", "max", "ultra", "persistent")


def codex_efforts(model: str) -> tuple[str, ...]:
    # Persistent is opt-in, never the default for an unattended run.
    if model == "gpt-6.3-astra":
        return CODEX_EFFORTS
    cap = CODEX_MODEL_MAX_EFFORT.get(model, "ultra")
    return CODEX_EFFORTS[:CODEX_EFFORTS.index(cap) + 1]


def codex_reasoning_effort(config: dict) -> str:
    model = config.get("model") or DEFAULT_CODEX_MODEL
    requested = config.get("reasoning_effort")
    if requested in (None, "", "default"):
        return CODEX_MODEL_MAX_EFFORT.get(model, "max")
    allowed = codex_efforts(model)
    return allowed[-1] if requested in CODEX_EFFORTS and requested not in allowed else requested


def _codex_environment():
    env = os.environ.copy()
    if os.name == "nt":
        # A standalone CLI started by QED has no desktop Core service connection.
        # Inheriting this marker makes it refuse to provision its own sandbox.
        env.pop("CODEX_WINDOWS_REGISTERED_CORE", None)
    return env


# A model sends nothing while it thinks. Codex takes five silent minutes for a dead connection, discards the thought
# and starts it again, so a longer thought never finishes. Its built-in provider cannot be changed, hence a copy with
# the same login and requests. A connection that drops is still noticed at once, and call_timeout_seconds still applies.
NO_LIMIT_MS = 2_147_483_647
_PATIENT_PROVIDER = [
    "-c", 'model_provider="qed-openai"',
    "-c", 'model_providers.qed-openai={name="OpenAI",wire_api="responses",requires_openai_auth=true,'
          f"supports_websockets=true,stream_idle_timeout_ms={NO_LIMIT_MS}}}"]


def _codex_sandbox_config(config):
    head = ["-c", 'approval_policy="never"',
            "-c", "sandbox_workspace_write.network_access=false",
            "-c", "sandbox_workspace_write.writable_roots=[]",
            "-c", "sandbox_workspace_write.exclude_tmpdir_env_var=true",
            "-c", "sandbox_workspace_write.exclude_slash_tmp=true"]
    if os.name == "nt":
        # --ignore-user-config drops [windows] sandbox from ~/.codex/config.toml;
        # without an explicit Windows sandbox mode, workspace-write + approval_policy="never"
        # rejects CreateProcess calls with "blocked by policy".
        win_sb = str(config.get("windows_sandbox") or "elevated").strip()
        if win_sb:
            head += ["-c", f'windows.sandbox="{win_sb}"']
    return head


def codex_command(prompt: str, config: dict, working_dir: str, resume: str = "") -> list[str]:
    review = config.get("_methodologist") is True
    no_search = review or config.get("_no_search") is True
    head = [config.get("cli_path", "codex"), *([] if no_search else ["--search"]), "-m", config.get("model", DEFAULT_CODEX_MODEL),
            "-c", f'model_reasoning_effort="{codex_reasoning_effort(config)}"',
            "--sandbox", "read-only" if review else "workspace-write", "--ask-for-approval", "never",
            *_codex_sandbox_config(config), *_PATIENT_PROVIDER]
    if no_search:
        head += ["-c", 'web_search="disabled"']
    if review:
        head += ["-c", "features.shell_tool=false"]
    head += ["exec", "--ignore-user-config", "--ignore-rules", "--json", "--skip-git-repo-check"]
    if resume:
        return head + ["resume", "--", resume, prompt]
    return head + ["-C", os.path.abspath(working_dir), "--", prompt]


_probe_lock = threading.Lock()
_probe_success = {}
_PROVISIONING_ERROR = "app runtime provisioning service is unavailable"


def check_codex_workspace(config, working_dir):
    """Exercise the actual Windows sandbox without a model call. Share checks across parallel seats."""
    if os.name != "nt":
        return
    root = os.path.abspath(working_dir)
    cmd = [config.get("cli_path", "codex"), "sandbox", "-c", 'sandbox_mode="workspace-write"',
           *_codex_sandbox_config(config)]
    key = (root, *cmd)
    with _probe_lock:
        if time.monotonic() < _probe_success.get(key, 0):
            return
        # Windows can transiently deny a newly provisioned directory during
        # concurrent launches. Retry only the local probe, never a model call.
        delays = (0, 0.5, 1.5)
        for delay in delays:
            if delay:
                time.sleep(delay)
            try:
                _hook("_probe_codex_workspace", _probe_codex_workspace)(cmd, root)
                _probe_success[key] = time.monotonic() + 120
                return
            except (OSError, subprocess.TimeoutExpired) as exc:
                denied = isinstance(exc, PermissionError) or "access is denied" in str(exc).lower()
                if not denied or delay == delays[-1]:
                    raise ModelRunnerError("codex", "workspace_unavailable",
                                           f"Sandbox read/write check failed in {root}. No model called. {exc}") from exc


def _probe_codex_workspace(cmd, root):
    with tempfile.TemporaryDirectory(prefix="qed-probe-", dir=root) as folder:
        token = uuid.uuid4().bytes
        with open(os.path.join(folder, "input"), "wb") as f:
            f.write(token)
        # Only generated relative names enter the command, even for project paths with spaces.
        name = os.path.basename(folder)
        shell = os.path.join(os.environ["SystemRoot"], "System32", "cmd.exe")
        result = subprocess.run(
            [*cmd, "--", shell, "/d", "/c", "copy", "/b", name + r"\input", name + r"\output"],
            cwd=root, env=_codex_environment(), stdin=subprocess.DEVNULL,
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        if result.returncode:
            raise OSError((result.stderr or result.stdout or "Sandbox command failed").strip()[-500:])
        with open(os.path.join(folder, "output"), "rb") as f:
            if f.read() != token:
                raise OSError("Sandbox returned incorrect test data")


def run_codex_cli(prompt: str, config: dict, working_dir: str, timeout=None, resume: str = "", on_thread=None):
    """Run Codex, streaming its JSONL so the thread id is known (on_thread) before it ends."""
    use_stdin = len(prompt or "") > 6000
    cmd = codex_command("-" if use_stdin else prompt, config, working_dir, resume)
    eff_timeout = timeout if timeout is not None else (
        float(config.get("call_timeout_seconds", DEFAULT_CALL_TIMEOUT)) or None
    )
    popen_kw: dict = dict(
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        stdin=subprocess.PIPE if use_stdin else subprocess.DEVNULL,
        text=True, encoding="utf-8", errors="replace", cwd=working_dir,
    )
    if os.name != "nt":
        popen_kw["start_new_session"] = True
    _hook("check_codex_workspace", check_codex_workspace)(config, working_dir)
    proc = _hook('_spawn_cli', _spawn_cli)(cmd, env=_codex_environment(), **popen_kw)
    if use_stdin and proc.stdin:
        try:
            proc.stdin.write(prompt)
            proc.stdin.close()
        except OSError:
            pass
    timed_out = [False]
    def _on_timeout():
        timed_out[0] = True
        kill_process_tree(proc)
    timer = threading.Timer(eff_timeout, _on_timeout) if eff_timeout else None
    if timer:
        timer.start()
    err: list[str] = []
    reader = threading.Thread(target=lambda: err.append(proc.stderr.read()), daemon=True)
    reader.start()
    lines = []
    try:
        for line in proc.stdout:
            lines.append(line)
            from shared import flow_events
            flow_events.provider(line)
            if on_thread and '"thread.started"' in line:
                try:
                    tid = json.loads(line).get("thread_id")
                except ValueError:
                    tid = None
                if tid:
                    on_thread(tid)
        proc.wait()
    finally:
        if timer:
            timer.cancel()
    reader.join(5)
    out_str = "".join(lines)
    err_str = "".join(err)
    if timed_out[0]:
        raise subprocess.TimeoutExpired(cmd, eff_timeout, output=out_str, stderr=err_str)
    return subprocess.CompletedProcess(cmd, proc.returncode, out_str, err_str)


def parse_codex_result(result, tracker=None, call_name="", model="", elapsed=0.0) -> str:
    """Read the assistant response and reject a failed turn, even after a progress message."""
    details = dict(exit_code=result.returncode, stderr=result.stderr, stdout=result.stdout)
    response = ""
    from kernel import codex_usage
    thread = ""
    receipt = {}
    input_tokens = output_tokens = cache_read = 0
    try:
        for line in result.stdout.splitlines():
            if not line.strip():
                continue
            event = json.loads(line)
            if not isinstance(event, dict):
                raise ValueError("Expected a Codex event object.")
            kind = event.get("type")
            if kind == "thread.started":
                thread = event.get("thread_id", "")
            if kind == "turn.failed":
                error = event.get("error")
                message = error.get("message") if isinstance(error, dict) else error
                raise ModelRunnerError("codex", "turn_failed", message or "Codex turn failed.", **details)
            if kind in ("error", "turn.started"):
                response = ""
            elif kind == "item.completed":
                item = event.get("item") or {}
                if item.get("type") == "agent_message" and item.get("phase") != "commentary":
                    response = item.get("text", "")
            elif kind == "turn.completed":
                usage = event.get("usage") or {}
                # The final receipt already includes earlier turns of this thread.
                receipt = codex_usage.meter(thread, usage)
                cache_read = min(usage.get("input_tokens", 0), usage.get("cached_input_tokens", 0))
                input_tokens = usage.get("input_tokens", 0) - cache_read
                output_tokens = usage.get("output_tokens", 0)
    except (ValueError, AttributeError, TypeError) as exc:
        raise ModelRunnerError("codex", "json_parse_error", f"Invalid Codex output: {exc}", **details) from exc
    finally:
        if tracker:
            tracker.record(call_name or "codex", input_tokens, output_tokens, elapsed,
                           provider="codex", model=model,
                           extra={"cache_read_tokens":cache_read, **({"codex_meter": receipt} if receipt else {})})
        active_turn = sessions.CURRENT.get()
        if active_turn and (input_tokens or cache_read or output_tokens):
            total = input_tokens + cache_read + output_tokens
            active_turn.record_usage(context_tokens=codex_usage.occupancy(thread),
                                     total_tokens=max(0, total - active_turn.cumulative_tokens))

    # Tool failures can still produce a successful turn and a normal exit code.
    if (_PROVISIONING_ERROR in (result.stderr or "").lower()
            or (isinstance(response, str) and _PROVISIONING_ERROR in response.lower())):
        with _probe_lock:
            _probe_success.clear()
        raise ModelRunnerError("codex", "workspace_unavailable",
                               "Codex could not provision its workspace. The affected step must be retried.",
                               **details)
    # Some CLI versions exit nonzero after returning an assistant message.
    if not isinstance(response, str) or not response.strip():
        if result.returncode:
            raise ModelRunnerError("codex", "non_zero_exit", f"Codex exited with code {result.returncode}.", **details)
        raise ModelRunnerError("codex", "empty_response", "Codex returned no response text.", **details)
    return response


async def run_codex_agent(
    prompt: str,
    working_dir: str,
    codex_config: dict,
    logger=None,
    tracker=None,
    call_name: str = "",
    progress_session: dict | None = None,
) -> str:
    model = codex_config.get("model", DEFAULT_CODEX_MODEL)
    start = datetime.now()
    key = _resume_key(call_name, prompt, None)
    prev = note_call(key, "codex", call_name, prompt)
    turn = sessions.CURRENT.get()
    resume = prev.get("session", "") or (turn.previous if turn else "")
    saving = bool(progress_session and progress_session.get("saving"))
    if saving:
        resume = progress_session.get("session_id") or ""
    text = turn.prompt(prompt) if turn and not prev else _resume_text(prompt, saving, resume, prev)
    actual = resume
    def capture(tid):
        nonlocal actual
        actual = tid
        set_session(key, tid)
    if resume and turn:
        set_session(key, resume)
    if logger:
        logger.log(f"[Codex] Starting {call_name} (model={model})"
                   + (f" — resuming session {resume}" if resume else " — continuing an interrupted run" if prev else ""))
    try:
        result = await asyncio.to_thread(_hook('run_codex_cli', run_codex_cli), text, codex_config, working_dir, None, resume,
                                         capture)
        if (not saving and resume and result.returncode and not is_usage_limit(result.stdout, result.stderr)
                and sessions.lost(result.stderr + result.stdout)):
            if turn:
                turn.forget()
            capture("")
            result = await asyncio.to_thread(_hook('run_codex_cli', run_codex_cli), _checkpoint_prompt(prompt), codex_config, working_dir,
                                             None, "", capture)
    except subprocess.TimeoutExpired as exc:
        elapsed = (datetime.now() - start).total_seconds()
        if tracker:
            tracker.record(call_name or "codex", 0, 0, elapsed, provider="codex", model=model)
        raise ModelRunnerError("codex", "timeout", str(exc)) from exc
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        elapsed = (datetime.now() - start).total_seconds()
        if tracker:
            tracker.record(call_name or "codex", 0, 0, elapsed, provider="codex", model=model)
        raise ModelRunnerError("codex", "subprocess_error", str(exc)) from exc

    elapsed = (datetime.now() - start).total_seconds()
    if logger and result.stderr.strip():
        logger.log(f"[Codex] stderr:\n{result.stderr.strip()}")
    try:
        response = parse_codex_result(result, tracker, call_name, model, elapsed)
    except ModelRunnerError as exc:
        if exc.error_type == "workspace_unavailable":
            # A completed BLOCKED turn cannot be resumed with the generic continue prompt.
            drop_session(key)
        raise
    if turn:
        turn.session = actual
    if progress_session is not None and not saving:
        progress_session["session_id"] = actual
    drop_session(key)
    if logger:
        logger.log(f"[Codex] Completed {call_name} in {elapsed:.0f}s (exit code {result.returncode})")
    return response


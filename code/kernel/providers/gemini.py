"""Gemini / Antigravity CLI adapter (Layer 1 — kernel.providers)."""
from __future__ import annotations

import asyncio
from datetime import datetime
import json
import os
import re
import subprocess
import tempfile
import threading
import time

from kernel.runtime import (
    DEFAULT_CALL_TIMEOUT,
    ModelRunnerError,
    UsageLimitError,
    _GEMINI_HOME_LOCK,
    _call_ended,
    _call_process,
    _call_started,
    _checkpoint_prompt,
    _hook,
    _resume_key,
    _resume_text,
    _spawn_cli,
    drop_session,
    find_gemini_session,
    is_usage_limit,
    kill_process_tree,
    note_call,
    note_session,
    prompt_marker,
    resumable_session,
    run_dir,
    set_session,
)
from shared.locks import replace_file
from shared import provider_sessions as sessions
from shared import safe_stop


def _run_gemini_process(cmd, **options):
    if _call_process.get() is None:
        return subprocess.run(cmd, **options)
    timeout = options.pop("timeout")
    text = options.pop("input", None)
    options.pop("capture_output")
    proc = _hook('_spawn_cli', _spawn_cli)(cmd, **options, stdin=subprocess.PIPE if text else subprocess.DEVNULL,
                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=os.name != "nt")
    try:
        out, err = proc.communicate(text, timeout=timeout)
    except subprocess.TimeoutExpired:
        kill_process_tree(proc)
        raise
    return subprocess.CompletedProcess(cmd, proc.returncode, out, err)



def is_antigravity_cli(cli_path: str) -> bool:
    return os.path.basename(cli_path).lower() in ("agy", "agy.exe")


def gemini_model(config: dict) -> str:
    # Older configurations can omit cli_path and use the original Gemini CLI.
    if is_antigravity_cli(config.get("cli_path", "gemini")):
        return config.get("model", "gemini-4-carbon")
    return config.get("model", "gemini-3.1-pro-preview")


def gemini_homes(config: dict, working_dir=None) -> list[str]:
    """Where the Gemini CLI keeps its chats: the user's home, or the run's own settings home."""
    homes = [os.environ.get("GEMINI_CLI_HOME") or os.path.expanduser("~")]
    if working_dir and (config.get("thinking_level") or config.get("thinking_budget") is not None):
        homes.append(os.path.join(working_dir, ".qed-gemini-home"))
    return homes


def run_gemini_cli(prompt: str, config: dict, working_dir=None, timeout=None, resume: str = "", on_session=None):
    """Run the selected Gemini client. Both clients return a JSON (or stream-json) envelope."""
    cli_path = config.get("cli_path", "gemini")
    model = gemini_model(config)
    approval = config.get("approval_mode", "auto_edit")
    level = config.get("thinking_level")
    budget = config.get("thinking_budget")
    env = os.environ.copy()
    if config.get("api_key"):
        env["GEMINI_API_KEY"] = config["api_key"]
    eff_timeout = timeout if timeout is not None else (
        float(config.get("call_timeout_seconds", DEFAULT_CALL_TIMEOUT)) or None
    )
    use_stdin = len(prompt or "") > 6000
    options: dict = dict(capture_output=True, text=True, encoding="utf-8", errors="replace",
                         cwd=working_dir, timeout=eff_timeout, env=env)
    if use_stdin:
        options["input"] = prompt

    if is_antigravity_cli(cli_path):
        if budget is not None:
            raise ValueError("Antigravity CLI cannot use thinking_budget. Set thinking_level or omit both settings.")
        cmd = [cli_path, "--model", model, "--output-format", "stream-json"]
        if resume:
            cmd.extend(["--resume", resume])
        if not use_stdin:
            cmd.extend(["-p", prompt])
        if level:
            cmd.extend(["--effort", level.lower()])
        # "accept-edits" auto-denies shell "command" tools in headless print mode;
        # "auto" allows sandboxed commands and edits under --sandbox without prompting.
        mode = "plan" if approval == "plan" else "auto"
        cmd.extend(["--sandbox", "--disable-slash-commands", "--mode", mode])
        popen_kw: dict = dict(
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            stdin=subprocess.PIPE if use_stdin else subprocess.DEVNULL,
            text=True, encoding="utf-8", errors="replace", cwd=working_dir, env=env,
        )
        if os.name != "nt":
            popen_kw["start_new_session"] = True
        proc = _hook('_spawn_cli', _spawn_cli)(cmd, **popen_kw)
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
        lines: list[str] = []
        reported_sid = False
        try:
            for line in proc.stdout:
                lines.append(line)
                from shared import flow_events
                flow_events.provider(line)
                if on_session and not reported_sid and '"conversation_id"' in line:
                    try:
                        ev = json.loads(line)
                        cid = ev.get("conversation_id") or (ev.get("result") or {}).get("conversation_id")
                    except ValueError:
                        cid = None
                    if cid:
                        reported_sid = True
                        on_session(cid)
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

    mode = approval if approval in ("plan", "default") else "auto_edit"
    cmd = [cli_path, "-m", model, "--sandbox", "--approval-mode", mode, "-o", "json"]
    cmd += (["--resume", resume] if resume else []) + ([] if use_stdin else ["-p", prompt])
    if not level and budget is None:
        return _hook("_run_gemini_process", _run_gemini_process)(cmd, **options)
    if level and budget is not None:
        raise ValueError("Select one Gemini thinking setting. Use thinking_level or thinking_budget.")

    thinking_config = {"thinkingLevel": level} if level else {"thinkingBudget": budget}
    settings = {"modelConfigs": {"overrides": [{
        "match": {"model": model},
        "modelConfig": {"generateContentConfig": {"thinkingConfig": thinking_config}},
    }]}}
    # A home kept in the run folder (not a temporary one) so its chats survive for --resume.
    if working_dir:
        gemini_home = os.path.join(working_dir, ".qed-gemini-home")
        with _GEMINI_HOME_LOCK:
            os.makedirs(os.path.join(gemini_home, ".gemini"), exist_ok=True)
            sp = os.path.join(gemini_home, ".gemini", "settings.json")
            tmp = f"{sp}.tmp.{os.getpid()}.{threading.get_ident()}"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(settings, f)
            replace_file(tmp, sp)
        env["GEMINI_CLI_HOME"] = gemini_home
        return _hook("_run_gemini_process", _run_gemini_process)(cmd, **options)
    with tempfile.TemporaryDirectory(prefix="qed-gemini-home-") as gemini_home:
        settings_dir = os.path.join(gemini_home, ".gemini")
        os.makedirs(settings_dir)
        with open(os.path.join(settings_dir, "settings.json"), "w", encoding="utf-8") as f:
            json.dump(settings, f)
        env["GEMINI_CLI_HOME"] = gemini_home
        return _hook("_run_gemini_process", _run_gemini_process)(cmd, **options)


def parse_gemini_result(result, tracker=None, call_name="", model="", elapsed=0.0) -> str:
    """Return assistant text. Reject failed calls and invalid JSON/stream-json envelopes."""
    details = dict(exit_code=result.returncode, stderr=result.stderr, stdout=result.stdout)
    data = None
    try:
        parsed = json.loads(result.stdout)
        if isinstance(parsed, dict):
            data = parsed.get("result") if parsed.get("event") == "result" and isinstance(parsed.get("result"), dict) else parsed
    except ValueError:
        # Handle Antigravity NDJSON (--output-format stream-json): unwrap the final result event.
        deltas: list[str] = []
        last_usage: dict | None = None
        for line in (result.stdout or "").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if not isinstance(ev, dict):
                continue
            if ev.get("event") == "result" and isinstance(ev.get("result"), dict):
                data = ev["result"]
            elif ev.get("event") == "error":
                data = {"status": "ERROR", "error": ev.get("error") or ev.get("message") or str(ev)}
            elif ev.get("event") == "step_update" and isinstance(ev.get("step_update"), dict):
                su = ev["step_update"]
                if su.get("step_type") == "agent_response" and isinstance(su.get("text_delta"), str):
                    deltas.append(su["text_delta"])
                if isinstance(su.get("usage"), dict):
                    last_usage = su["usage"]
        if data is None and deltas:
            data = {"status": "SUCCESS", "response": "".join(deltas), "usage": last_usage or {}}

    input_tokens = output_tokens = 0
    if isinstance(data, dict):
        if "usage" in data:  # Antigravity includes thinking tokens in output_tokens.
            usage = data.get("usage") or {}
            input_tokens = int(usage.get("input_tokens") or 0)
            output_tokens = int(usage.get("output_tokens") or 0)
        else:
            for stats in data.get("stats", {}).get("models", {}).values():
                tokens = stats.get("tokens", {})
                input_tokens += int(tokens.get("input") or 0)
                output_tokens += int(tokens.get("candidates") or 0) + int(tokens.get("thoughts") or 0)
    active_turn = sessions.CURRENT.get()
    if active_turn and (input_tokens or output_tokens):
        active_turn.record_usage(context_tokens=input_tokens, total_tokens=input_tokens + output_tokens)
    if tracker:
        tracker.record(call_name or "gemini", input_tokens, output_tokens, elapsed,
                       provider="gemini", model=model)
    if result.returncode:
        message = data.get("error") if isinstance(data, dict) else None
        raise ModelRunnerError("gemini", "non_zero_exit", str(message) if message else
                               f"Gemini CLI exited with code {result.returncode}.", **details)
    if not isinstance(data, dict):
        raise ModelRunnerError("gemini", "json_parse_error", "Expected a JSON object from Gemini.", **details)
    if data.get("error") or data.get("status", "SUCCESS") != "SUCCESS":
        message = data.get("error") or data.get("status")
        raise ModelRunnerError("gemini", "cli_error", str(message), **details)
    response = data.get("response")
    if not isinstance(response, str) or not response.strip():
        raise ModelRunnerError("gemini", "empty_response", "Gemini returned no response text.", **details)
    return response


async def run_gemini_agent(
    prompt: str,
    working_dir: str,
    gemini_config: dict,
    logger=None,
    tracker=None,
    call_name: str = "",
    progress_session: dict | None = None,
) -> str:
    """Run Gemini and record token usage on the pipeline thread."""
    model = gemini_model(gemini_config)
    start = datetime.now()
    key = _resume_key(call_name, prompt, None)
    prev = note_call(key, "gemini", call_name, prompt)
    is_agy = is_antigravity_cli(gemini_config.get("cli_path", "gemini"))
    turn = sessions.CURRENT.get()
    resume = turn.previous if turn else ""
    if prev:
        if is_agy or prev.get("session"):
            resume = prev.get("session", "")
        else:
            resume = find_gemini_session(prev.get("marker", ""), prev.get("started", 0),
                                         gemini_homes(gemini_config, working_dir))
    saving = bool(progress_session and progress_session.get("saving"))
    if saving:
        resume = progress_session.get("session_id") or ""
    text = turn.prompt(prompt) if turn and not prev else _resume_text(prompt, saving, resume, prev)
    actual = resume
    def capture(sid):
        nonlocal actual
        actual = sid
        set_session(key, sid)
    if resume and turn:
        set_session(key, resume)
    if logger:
        logger.log(f"[Gemini] Starting {call_name} (model={model})"
                   + (f" — resuming session {resume}" if resume else " — continuing an interrupted run" if prev else ""))
    try:
        result = await asyncio.to_thread(
            _hook('run_gemini_cli', run_gemini_cli), text, gemini_config, working_dir, None, resume,
            capture if is_agy else None,
        )
        if (not saving and resume and result.returncode and not is_usage_limit(result.stdout, result.stderr)
                and sessions.lost(result.stderr + result.stdout)):
            if turn:
                turn.forget()
            capture("")
            result = await asyncio.to_thread(
                _hook('run_gemini_cli', run_gemini_cli), _checkpoint_prompt(prompt), gemini_config, working_dir, None, "",
                capture if is_agy else None,
            )
    except subprocess.TimeoutExpired as exc:
        elapsed = (datetime.now() - start).total_seconds()
        if tracker:
            tracker.record(call_name or "gemini", 0, 0, elapsed, provider="gemini", model=model)
        raise ModelRunnerError("gemini", "timeout", str(exc)) from exc
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        elapsed = (datetime.now() - start).total_seconds()
        if tracker:
            tracker.record(call_name or "gemini", 0, 0, elapsed, provider="gemini", model=model)
        raise ModelRunnerError("gemini", "subprocess_error", str(exc)) from exc

    elapsed = (datetime.now() - start).total_seconds()
    if result.stderr and logger:
        logger.log(f"[Gemini] stderr:\n{result.stderr.strip()}")
    response = parse_gemini_result(result, tracker, call_name, model, elapsed)
    if not is_agy:
        try:
            envelope = json.loads(result.stdout)
            actual = envelope.get("session_id") or envelope.get("sessionId") or actual
        except (ValueError, AttributeError):
            pass
    if turn:
        turn.session = actual
    if progress_session is not None and not saving:
        progress_session["session_id"] = actual
    drop_session(key)
    if logger:
        logger.log(f"[Gemini] Completed {call_name} in {elapsed:.0f}s")
    return response


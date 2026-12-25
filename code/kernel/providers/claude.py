"""Claude CLI adapter (Layer 1 — kernel.providers)."""
from __future__ import annotations

import asyncio
from datetime import datetime
import json
import os
import subprocess
import time
import uuid

from kernel.runtime import (
    DEFAULT_CALL_TIMEOUT,
    ModelRunnerError,
    UsageLimitError,
    _call_started,
    _call_ended,
    _checkpoint_prompt,
    _hook,
    _limit_message,
    _resume_key,
    _resume_text,
    _spawn_cli,
    drop_session,
    is_usage_limit,
    kill_process_tree,
    note_call,
    note_session,
    ran_out_of_room,
    resumable_entry,
    resumable_session,
    run_dir,
    set_session,
)
from shared import provider_sessions as sessions
from shared import safe_stop


CLAUDE_MODEL = "claude-fable-5-2"

# --tools can re-enable code execution even in restricted mode. Intersect
# with a fixed list at launch, including for saved runs and role overrides.
DEFAULT_CLAUDE_TOOLS = ["Read", "Write", "Edit", "Glob", "Grep", "WebSearch", "WebFetch"]


def claude_cli_flags(options: dict) -> list[str]:
    requested = options.get("tools", DEFAULT_CLAUDE_TOOLS) or []
    tools = [tool for tool in DEFAULT_CLAUDE_TOOLS if tool in requested]
    mode = options.get("permission_mode")
    flags = ["--restricted", "--strict-mcp-config", "--disable-slash-commands",
             # Claude's own plan mode tells the agent it may not act, so it holds back its answer. "dontAsk" is as
             # read-only and says nothing.
             "--permission-mode", "dontAsk" if mode in ("plan", "dontAsk") else "acceptEdits",
             "--tools", ",".join(tools)]
    if options.get("reasoning_effort"):
        flags += ["--effort", str(options["reasoning_effort"])]
    return flags


def claude_usage(data: object) -> dict:
    """Full usage of one Claude CLI result, including cache traffic and cost.

    Cache reads dominate long agentic calls (the whole context is re-read on
    every tool turn), so input/output alone badly undercounts real usage.
    """
    usage = {"input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0,
             "cache_creation_tokens": 0, "thinking_tokens": 0,
             "web_searches": 0, "cost_usd": 0.0, "num_turns": 0}
    if not isinstance(data, dict):
        return usage
    for stats in (data.get("modelUsage") or {}).values():
        if isinstance(stats, dict):
            usage["input_tokens"] += stats.get("inputTokens", 0)
            usage["output_tokens"] += stats.get("outputTokens", 0)
            usage["cache_read_tokens"] += stats.get("cacheReadInputTokens", 0)
            usage["cache_creation_tokens"] += stats.get("cacheCreationInputTokens", 0)
            usage["thinking_tokens"] += stats.get("thinkingTokens", 0)
            usage["web_searches"] += stats.get("webSearchRequests", 0)
    usage["cost_usd"] = float(data.get("total_cost_usd") or 0.0)
    usage["num_turns"] = int(data.get("num_turns") or 0)
    return usage


def make_claude_options(claude_cfg: dict, working_dir: str | None = None) -> dict:
    """Select a model and credentials for the configured Claude provider."""
    provider = claude_cfg.get("provider", "subscription")
    if provider not in ("subscription", "api_key", "bedrock"):
        raise ValueError(f"Unknown Claude provider {provider!r}. Use 'subscription', 'api_key', or 'bedrock'.")
    settings = claude_cfg.get(provider, {})
    default_model = CLAUDE_MODEL
    env = {}
    if provider == "api_key":
        env["ANTHROPIC_API_KEY"] = settings.get("key") or os.environ.get("ANTHROPIC_API_KEY", "")
    elif provider == "bedrock":
        default_model = f"global.anthropic.{CLAUDE_MODEL}"
        env["CLAUDE_CODE_USE_BEDROCK"] = "1"
        env["AWS_PROFILE"] = settings.get("aws_profile", "default")

    options = {
        "cli_path": claude_cfg.get("cli_path", "claude"),
        "permission_mode": claude_cfg.get("permission_mode", "acceptEdits"),
        "reasoning_effort": claude_cfg.get("reasoning_effort"),
        "model": settings.get("model", default_model),
        "tools": claude_cfg.get("tools", DEFAULT_CLAUDE_TOOLS),
        "env": env,
    }
    if working_dir is not None:
        options["cwd"] = working_dir
    return options


# Claude Code also takes silence for a dead connection after five minutes, and allows ten for a first answer.
# QED's call_timeout_seconds is the only limit a long thought should meet. A value the user set is kept.
PATIENCE = {
    "CLAUDE_ENABLE_STREAM_WATCHDOG": "0", "CLAUDE_ENABLE_BYTE_WATCHDOG": "0", "CLAUDE_ENABLE_BYTE_WATCHDOG_BEDROCK": "0",
    "API_FORCE_IDLE_TIMEOUT": "0", "API_TIMEOUT_MS": "2147483647", "CLAUDE_ASYNC_AGENT_STALL_TIMEOUT_MS": "2147483647",
}


def claude_environment(options: dict) -> dict:
    """Isolate the selected Claude provider before invoking the CLI."""
    extra_env = options.get("env", {})
    if "ANTHROPIC_API_KEY" in extra_env and not extra_env["ANTHROPIC_API_KEY"].strip():
        raise ValueError("Claude API access requires ANTHROPIC_API_KEY or claude.api_key.key.")
    provider_vars = {
        "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY",
        "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_API_KEY", "AWS_PROFILE", "ANTHROPIC_MODEL",
    }
    env = {**PATIENCE, **{k: v for k, v in os.environ.items() if k not in provider_vars}}
    env.update(extra_env)
    if options.get("reasoning_effort"):
        env["CLAUDE_CODE_EFFORT_LEVEL"] = options["reasoning_effort"]
    return env



def claude_result_text(data: object) -> str:
    """Return the assistant text from a successful Claude CLI result."""
    if not isinstance(data, dict) or data.get("type", "result") != "result":
        raise ValueError("Claude returned an invalid result object")
    if data.get("is_error") or data.get("subtype", "success") != "success":
        detail = data.get("result") or data.get("errors") or data.get("subtype", "")
        raise ValueError(f"Claude reported an error: {str(detail)[:500]}")
    response = data.get("result")
    if not isinstance(response, str) or not response.strip():
        raise ValueError("Claude returned no assistant text")
    return response



async def run_claude_agent(
    prompt: str,
    working_dir: str,
    claude_opts: dict,
    logger=None,
    tracker=None,
    call_name: str = "",
    instructions: str | None = None,
) -> str:
    """Run the Claude CLI as a proof-search agent. Returns response text.

    Args:
        prompt: The full prompt string to send.
        working_dir: Directory the agent operates in (cwd for subprocess).
        claude_opts: Dict with keys: cli_path, model, env.
        logger: Optional PipelineLogger for streaming output.
        tracker: Optional TokenTracker for recording token usage.
        call_name: Human-readable label for this call.
        instructions: Optional system prompt to append.
    """
    from shared import flow_events
    cli_path = claude_opts.get("cli_path", "claude")
    model = claude_opts.get("model", CLAUDE_MODEL)
    env = claude_environment(claude_opts)

    base_cmd = [
        cli_path,
        "-p",
        *(["--output-format", "stream-json", "--verbose"] if flow_events.scope.get() and run_dir() else ["--output-format","json"]),
        "--model", model,
        *claude_cli_flags(claude_opts),
    ]
    inline_inst_prefix = ""
    if instructions:
        if os.name == "nt" and len(instructions) > 8000:
            inline_inst_prefix = f"<system_instructions>\n{instructions}\n</system_instructions>\n\n"
        else:
            base_cmd += ["--append-system-prompt", instructions]

    # Resume a session this same call left unfinished (limit, crash, Stop); else a new one.
    # Loose mode may also pass fixed_session_id (round 1) or continue_session_id (warm follow-up).
    fixed_sid = claude_opts.get("fixed_session_id")
    cont_sid = claude_opts.get("continue_session_id")
    raw_timeout = claude_opts.get("call_timeout_seconds", DEFAULT_CALL_TIMEOUT)
    call_timeout = float(raw_timeout) if raw_timeout and float(raw_timeout) > 0 else None
    resume_key = _resume_key(call_name, prompt, instructions)
    turn = sessions.CURRENT.get()
    interrupted = resumable_session(resume_key)
    if turn:
        cont_sid = turn.previous
    session = interrupted or cont_sid
    resuming = bool(session)
    next_question = bool(cont_sid and not interrupted)

    def _build() -> tuple[list[str], str]:
        nonlocal session
        if next_question and session == cont_sid:
            head = ["--resume", cont_sid]
            note_session(resume_key, session, call_name)
            text = inline_inst_prefix + (turn.prompt(prompt) if turn else prompt)
        elif resuming:
            head = ["--resume", session]
            text = _resume_text(prompt, False, session, resumable_entry(resume_key))
        else:
            session = fixed_sid or str(uuid.uuid4())
            note_session(resume_key, session, call_name)
            head = ["--session-id", session]
            text = inline_inst_prefix + (turn.prompt(prompt) if turn else prompt)
        # Pipe prompt via stdin to avoid Windows 32KB CreateProcessW argv limit.
        return base_cmd + head, text

    cmd, stdin_text = _build()
    if resuming and logger:
        logger.log(f"[Claude] Resuming the unfinished session {session} of {call_name}")

    running: list = []

    def _call():
        # Popen (not run) so a cancelled call or timeout can kill its process tree.
        popen_kw: dict = dict(
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            encoding="utf-8", errors="replace", cwd=working_dir, env=env,
        )
        if os.name != "nt":
            popen_kw["start_new_session"] = True
        proc = _hook('_spawn_cli', _spawn_cli)(cmd, **popen_kw)
        running.append(proc)
        try:
            out, err = proc.communicate(input=stdin_text, timeout=call_timeout)
        except subprocess.TimeoutExpired:
            kill_process_tree(proc)
            raise
        if "stream-json" in cmd:
            lines=out.splitlines()
            out=""
            for line in lines:
                flow_events.provider(line)
                try:
                    obj=json.loads(line)
                    if isinstance(obj,dict) and obj.get("type","result")=="result" and "result" in obj:
                        out=line
                except ValueError:
                    continue
        return subprocess.CompletedProcess(cmd, proc.returncode, out, err)

    # Usage summed over every attempt: failed attempts still consume tokens.
    total_usage = claude_usage(None)

    def _add_usage(u: dict) -> None:
        for k, v in u.items():
            total_usage[k] += v

    MAX_RETRIES = 1 if claude_opts.get("checkpoint_only") else 3
    RETRY_BACKOFF = [30, 60, 120]  # seconds between retries

    start = datetime.now()
    if logger:
        logger.log(f"[Claude] Starting {call_name} (model={model})")

    last_error = None
    for attempt in range(1, MAX_RETRIES + 1):
        attempt_start = datetime.now()

        try:
            result = await asyncio.to_thread(_call)
        except asyncio.CancelledError:
            for proc in running:
                kill_process_tree(proc)
            raise
        except Exception as exc:
            elapsed = (datetime.now() - attempt_start).total_seconds()
            if logger:
                logger.log(f"[Claude] EXCEPTION (attempt {attempt}/{MAX_RETRIES}): "
                           f"{type(exc).__name__}: {exc}")
            last_error = ModelRunnerError(
                provider="claude",
                error_type="subprocess_error",
                message=f"Failed to execute Claude CLI: {type(exc).__name__}: {exc}",
            )
            if attempt < MAX_RETRIES:
                wait = RETRY_BACKOFF[attempt - 1]
                if logger:
                    logger.log(f"[Claude] Retrying in {wait}s...")
                await safe_stop.delay(wait)
                next_question = False
                resuming = True      # pick the failed session up where it stopped
                cmd, stdin_text = _build()
                continue
            if tracker:
                tracker.record(call_name or "claude", total_usage["input_tokens"],
                               total_usage["output_tokens"],
                               (datetime.now() - start).total_seconds(),
                               provider="claude", model=model, extra=total_usage)
            raise last_error

        elapsed = (datetime.now() - attempt_start).total_seconds()

        # Log stderr if present (contains error messages from CLI)
        if result.stderr and result.stderr.strip() and logger:
            logger.log(f"[Claude] stderr:\n{result.stderr.strip()}")

        # --- Parse JSON output ---
        response = ""
        response_error = None

        try:
            data = json.loads(result.stdout)
            _add_usage(claude_usage(data))
            response = claude_result_text(data)
        except ValueError as exc:
            response_error = str(exc)
            error_type = "json_parse_error" if isinstance(exc, json.JSONDecodeError) else "invalid_response"

        if result.returncode != 0:
            error_type = "non_zero_exit"
            response_error = f"Claude CLI exited with code {result.returncode}"

        if (not claude_opts.get("checkpoint_only") and response_error and resuming
                and not is_usage_limit(result.stdout, result.stderr)
                and sessions.lost(result.stdout + result.stderr)):
            if turn:
                turn.forget()
            next_question = False
            # The saved session is gone: clear cont_sid & fixed_sid so we start cleanly afresh.
            resuming = False
            cont_sid = None
            fixed_sid = None
            drop_session(resume_key)
            cmd, stdin_text = _build()
            continue

        if response_error and is_usage_limit(response_error, (result.stdout or "")[-2000:], (result.stderr or "")[-2000:]):
            if logger:
                logger.log(f"[Claude] usage limit reached; not retrying: {response_error}")
            if tracker:
                tracker.record(call_name or "claude", total_usage["input_tokens"],
                               total_usage["output_tokens"],
                               (datetime.now() - start).total_seconds(),
                               provider="claude", model=model, extra=total_usage)
            raise UsageLimitError("claude", "usage_limit", _limit_message(response_error, result.stdout),
                                  exit_code=result.returncode, stderr=result.stderr, stdout=result.stdout)

        if response_error:
            if logger:
                logger.log(f"[Claude] {response_error} "
                           f"(attempt {attempt}/{MAX_RETRIES})")
            last_error = ModelRunnerError(
                provider="claude",
                error_type=error_type,
                message=response_error,
                exit_code=result.returncode,
                stderr=result.stderr,
                stdout=result.stdout,
            )
            if attempt < MAX_RETRIES and not ran_out_of_room(last_error):
                wait = RETRY_BACKOFF[attempt - 1]
                if logger:
                    logger.log(f"[Claude] Retrying in {wait}s...")
                await safe_stop.delay(wait)
                next_question = False
                resuming = True      # pick the failed session up where it stopped
                cmd, stdin_text = _build()
                continue
            if tracker:
                tracker.record(call_name or "claude", total_usage["input_tokens"],
                               total_usage["output_tokens"],
                               (datetime.now() - start).total_seconds(),
                               provider="claude", model=model, extra=total_usage)
            raise last_error

        # Success — break out of retry loop
        if attempt > 1 and logger:
            logger.log(f"[Claude] Succeeded on attempt {attempt}")
        if turn:
            turn.session = session
            in_total = (
                total_usage["input_tokens"]
                + total_usage["cache_read_tokens"]
                + total_usage["cache_creation_tokens"]
            )
            per_turn_ctx = in_total // max(1, total_usage["num_turns"])
            turn.record_usage(context_tokens=per_turn_ctx, total_tokens=in_total + total_usage["output_tokens"])
        drop_session(resume_key)
        break

    total_elapsed = (datetime.now() - start).total_seconds()
    if logger:
        logger.log(f"[Claude] Completed {call_name} in {total_elapsed:.0f}s "
                    f"({total_usage['input_tokens']} in / {total_usage['output_tokens']} out / "
                    f"{total_usage['cache_read_tokens']} cache-read / "
                    f"{total_usage['num_turns']} turns / ${total_usage['cost_usd']:.2f} est.)")

    if tracker:
        tracker.record(call_name or "claude", total_usage["input_tokens"],
                       total_usage["output_tokens"], total_elapsed,
                       provider="claude", model=model, extra=total_usage)

    return response


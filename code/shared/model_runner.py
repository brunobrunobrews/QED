#!/usr/bin/env python3
"""Unified multi-model dispatch facade for Claude, Codex, and Gemini.

Runtime primitives live in ``kernel.runtime``; provider CLI adapters live in
``kernel.providers.{claude,codex,gemini}``. All symbols are re-exported here
for backwards compatibility across pipeline stages, UI, and tests.
"""

import asyncio
import hashlib
import json
import os
import re
import sys
import tempfile
import time
import uuid

from shared import model_handoff
from shared import prompt_text
from shared import provider_sessions as sessions
from shared import safe_stop

from kernel.runtime import (  # noqa: F401
    CAPABILITIES,
    DEFAULT_CALL_TIMEOUT,
    HEARTBEAT_FILE,
    USAGE_LIMIT_FILE,
    ModelRunnerError,
    OutOfRoomError,
    UsageLimitError,
    _ACTIVE,
    _CallProcess,
    _GEMINI_HOME_LOCK,
    _HB,
    _RECENT,
    _USAGE_LIMIT,
    _branch,
    _call_ended,
    _call_process,
    _call_started,
    _checkpoint_prompt,
    _limit_message,
    _quota_retry_requested,
    _resume_key,
    _resume_load,
    _resume_path,
    _resume_save,
    _resume_text,
    _spawn_cli,
    active_calls,
    branch,
    clear_usage_limit,
    drop_session,
    find_gemini_session,
    heartbeat_loop,
    is_usage_limit,
    kill_process_tree,
    limit_reset_time,
    note_call,
    note_ran_out,
    note_session,
    prompt_marker,
    ran_out_of_room,
    record_usage_limit,
    request_quota_retry,
    resumable_session,
    run_dir,
    run_id,
    set_run_dir,
    set_session,
    set_stage,
    wait_for_quota,
    write_heartbeat,
)
from kernel.providers.claude import (  # noqa: F401
    CLAUDE_MODEL,
    DEFAULT_CLAUDE_TOOLS,
    claude_cli_flags,
    claude_environment,
    claude_result_text,
    claude_usage,
    make_claude_options,
    run_claude_agent,
)
from kernel.providers.codex import (  # noqa: F401
    CODEX_EFFORTS,
    CODEX_MODEL_MAX_EFFORT,
    DEFAULT_CODEX_MODEL,
    _PROVISIONING_ERROR,
    _codex_environment,
    _codex_sandbox_config,
    _probe_codex_workspace,
    check_codex_workspace,
    codex_command,
    codex_efforts,
    codex_reasoning_effort,
    parse_codex_result,
    run_codex_agent,
    run_codex_cli,
)
from kernel.providers.gemini import (  # noqa: F401
    _run_gemini_process,
    gemini_homes,
    gemini_model,
    is_antigravity_cli,
    parse_gemini_result,
    run_gemini_agent,
    run_gemini_cli,
)


# ---------------------------------------------------------------------------
# Provider configuration
# ---------------------------------------------------------------------------

def redact_config(config: dict) -> dict:
    """Return a copy with API keys redacted, including keys in per-agent overrides."""
    snapshot = {}
    for name, value in config.items():
        if isinstance(value, dict):
            snapshot[name] = redact_config(value)
        elif name in ("key", "api_key") and value:
            snapshot[name] = "[redacted]"
        else:
            snapshot[name] = value
    return snapshot


def resolve_agent_provider_config(
    full_config: dict,
    agent_role_cfg: dict,
) -> tuple[str, dict]:
    """Resolve a per-agent role config against the global provider section.

    Each agent role in config.yaml is a dict of the form::

        { provider: "codex", reasoning_effort: "high" }

    The provider name picks the global section (``codex:`` / ``gemini:`` /
    ``claude:``). Any other keys override the corresponding fields from the
    global section. Knobs not set on the agent fall back to global.

    For ``claude``, the global section contains nested
    ``subscription:`` / ``api_key:`` / ``bedrock:`` blocks; the per-agent
    ``model`` override (if any) overrides whichever block ``claude.provider``
    selects (the global ``claude.provider`` value still controls auth).

    Returns ``(provider, merged_provider_cfg)`` — ``merged_provider_cfg`` is
    a shallow copy of the global section with per-agent fields overlaid.
    """
    if not isinstance(agent_role_cfg, dict):
        raise ValueError("Use a mapping for each agent role, such as {provider: 'codex'}.")
    provider = agent_role_cfg.get("provider")
    if not provider:
        raise ValueError("Set the provider field for the agent role.")
    provider = provider.lower().strip()
    if provider not in ("claude", "codex", "gemini"):
        raise ValueError(
            f"Unknown provider {provider!r}; expected 'claude', 'codex', or 'gemini'."
        )

    overrides = {k: v for k, v in agent_role_cfg.items() if k != "provider"}
    global_section = full_config.get(provider, {})

    if provider == "claude":
        merged = {k: v for k, v in global_section.items()}
        auth_mode = merged.get("provider", "subscription")
        # Apply the per-agent model override into the active auth block
        if "model" in overrides:
            sub = dict(merged.get(auth_mode, {}))
            sub["model"] = overrides["model"]
            merged[auth_mode] = sub
        # Other claude-level overrides (cli_path, permission_mode) overlay directly
        for k, v in overrides.items():
            if k == "model":
                continue
            merged[k] = v
        if "call_timeout_seconds" not in merged and "call_timeout_seconds" in full_config:
            merged["call_timeout_seconds"] = full_config["call_timeout_seconds"]
        return provider, merged

    # codex / gemini: flat dict merge
    merged = {**global_section, **overrides}
    if "call_timeout_seconds" not in merged and "call_timeout_seconds" in full_config:
        merged["call_timeout_seconds"] = full_config["call_timeout_seconds"]
    if provider == "gemini":
        if overrides.get("thinking_budget") is not None and "thinking_level" not in overrides:
            merged.pop("thinking_level", None)
        if overrides.get("thinking_level") and "thinking_budget" not in overrides:
            merged.pop("thinking_budget", None)
    return provider, merged


# ---------------------------------------------------------------------------
# Unified dispatcher
# ---------------------------------------------------------------------------

def _standing_instructions(call_name, activity, prompt, instructions):
    """Cover separate pipeline templates, Board chat and restricted consultations.
    Keep JSON packets intact and never inherit the caller's role for a helper."""
    from shared import board
    if call_name.endswith("_subagent"):
        role = "subagent"
    elif call_name.startswith("board_chat_"):
        role = call_name[len("board_chat_"):].rsplit("_", 1)[0]
    elif call_name.startswith("methodologist_"):
        role = "methodologist"
    elif call_name.startswith(("easy_path_confirm_", "easy_path_verify_")):
        role = "detailed_verifier"
    elif call_name.startswith("loose_self_verify_"):
        role = "loose_verifier"
    else:
        role = _model_handle(call_name) or activity.get("handle")
    role = board.base_handle(role or "")
    if role == "human" or role not in (*board.ROLES, "messenger", "adversarial_reviewer", "loose_prover"):
        return instructions
    questions = prompt_text.standing(role)
    if questions in prompt or questions in (instructions or ""):
        return instructions
    return ("## Standing questions\n" + questions + "\n\n" + (instructions or "")).rstrip()


async def run_model(
    provider: str,
    prompt: str,
    working_dir: str,
    config: dict,
    *,
    claude_opts: dict | None = None,
    logger=None,
    tracker=None,
    call_name: str = "",
    instructions: str | None = None,
    progress_session: dict | None = None,
) -> str:
    """Serialize one agent's provider turns, including direct Board calls outside the pipeline."""
    options = config.get(provider,{})
    if provider == "claude":
        options = claude_opts or make_claude_options(options)
        model = options.get("model",CLAUDE_MODEL)
    elif provider == "gemini":
        model = gemini_model(options)
    else:
        model = options.get("model",DEFAULT_CODEX_MODEL)
    prior = progress_session
    if provider=="claude" and options.get("fixed_session_id") and prior:
        prior = dict(prior,_new_session=True)
    from shared import flow_events
    from shared import agent_runner
    from shared import knowledge
    import kernel
    activity=agent_runner.current_activity()
    if not (progress_session or {}).get("saving"):
        instructions = _standing_instructions(call_name, activity, prompt, instructions)
    actor=activity.get("address") or activity.get("handle") or _board_handle_for_call(call_name) or "workspace"
    project=run_dir() or str(sessions.project_root(working_dir))
    isolated=bool(project and knowledge.independent(project))
    profile=kernel.profile_for(call_name,activity,isolated_project=isolated,options=options)
    if isolated or call_name.startswith("private_idea"):
        # No shell, search, previous provider thread, or inherited project workspace.
        config,claude_opts,options=kernel.apply_provider_constraints(
            kernel.PROFILES["referee"],provider,config,claude_opts,options,call_name,activity,strict_tool_free=True)
        with sessions.restricted(project,actor,isolated=True) as scratch:
            return await _provider_call(provider,prompt,scratch,config,claude_opts=claude_opts,
                                        logger=logger,tracker=tracker,call_name=call_name,
                                        instructions=instructions,progress_session=None)
    config,claude_opts,options=kernel.apply_provider_constraints(
        profile,provider,config,claude_opts,options,call_name,activity)
    raw_cap = (config.get("network") or {}).get("max_session_turns")
    max_turns = raw_cap if type(raw_cap) is int and raw_cap >= 0 else None
    raw_ctx = (config.get("network") or {}).get("max_session_context_tokens")
    max_context_tokens = raw_ctx if type(raw_ctx) is int and raw_ctx >= 0 else None
    token=flow_events.scope.set((run_dir(),actor,call_name))
    try:
        async with sessions.conversation(
            call_name,
            str(sessions.project_root(working_dir)),
            provider,
            model,
            options,
            prior,
            max_turns=max_turns,
            max_context_tokens=max_context_tokens,
        ) as turn:
            result = await _provider_call(provider,prompt,working_dir,config,claude_opts=claude_opts,
                                          logger=logger,tracker=tracker,call_name=call_name,
                                          instructions=instructions,progress_session=progress_session)
            if turn and progress_session is not None:
                progress_session.update(session_id=turn.session,session_started=bool(turn.session),
                                        session_provider=provider,session_model=model)
            return result
    finally:
        flow_events.scope.reset(token)


async def _provider_call(
    provider: str,
    prompt: str,
    working_dir: str,
    config: dict,
    *,
    claude_opts: dict | None = None,
    logger=None,
    tracker=None,
    call_name: str = "",
    instructions: str | None = None,
    progress_session: dict | None = None,
) -> str:
    """Dispatch a prompt to the specified model provider.

    Args:
        provider: One of "claude", "codex", "gemini".
        prompt: The full prompt string.
        working_dir: Agent's working directory.
        config: Full pipeline config dict (with claude/codex/gemini sections).
        claude_opts: Claude CLI options dict (required when provider="claude").
        logger: Optional PipelineLogger.
        tracker: Optional TokenTracker.
        call_name: Human-readable label.
        instructions: Shared guidance, appended to Claude's system prompt or
            prepended to the task prompt for Codex and Gemini.

    Returns:
        The agent's response text.
    """
    if instructions and provider in ("codex", "gemini"):
        prompt = (
            prompt_text.load("shared/provider", instructions=instructions, prompt=prompt)
        )

    if provider == "claude":
        return await run_claude_agent(
            prompt, working_dir, claude_opts or make_claude_options(config.get("claude", {})),
            logger=logger, tracker=tracker, call_name=call_name,
            instructions=instructions,
        )
    elif provider == "codex":
        return await run_codex_agent(
            prompt, working_dir, config.get("codex", {}),
            logger=logger, tracker=tracker, call_name=call_name, progress_session=progress_session,
        )
    elif provider == "gemini":
        return await run_gemini_agent(
            prompt, working_dir, config.get("gemini", {}),
            logger=logger, tracker=tracker, call_name=call_name, progress_session=progress_session,
        )
    else:
        raise ValueError(f"Unknown model provider: {provider!r}. "
                         f"Expected 'claude', 'codex', or 'gemini'.")


# Colleague turns and funded investigations; hybrid_ is the prefix older runs used for both.
INSTITUTION_CALLS = ("turn_", "investigation_", "hybrid_")


def _board_handle_for_call(call_name: str) -> str:
    """Map a pipeline call_name to its Agent Board handle (empty if non-board call)."""
    cn = (call_name or "").strip().lower()
    if not cn or cn.startswith(("board_chat", "verdict", "probe", "smoke")):
        return ""
    m = re.match(r"^(strategist_[1-5])(?=_|\b)", cn)
    if m:
        return m.group(1)
    if cn.startswith("strategy_judge"):
        return "strategy_judge"
    if cn.startswith("strategist"):
        return "strategist"
    if cn.startswith("decomposer"):
        return "decomposer"
    if "key_prover" in cn:
        return "key_prover"
    if "detail_prover" in cn:
        return "detail_prover"
    if "single_prover" in cn:
        return "single_prover"
    if cn.startswith("regulator"):
        return "regulator"
    if "structural" in cn:
        return "structural_verifier"
    if "detailed" in cn or "independent_verify" in cn:
        return "detailed_verifier"
    if "literature" in cn:
        return "literature_survey"
    if cn.startswith("verify_writeup_"):
        return "loose_verifier"
    if cn == "easy_path_verify":
        return "detailed_verifier"
    if "writeup" in cn:
        return "proof_writeup"
    if "summary" in cn:
        return "proof_summary"
    if "loose_prover" in cn:
        return "key_prover"
    if "loose_verif" in cn:
        return "loose_verifier"
    return ""


def _ingest_board_from_call(working_dir: str, call_name: str, response: str) -> None:
    """Record any board-post blocks (or a concise response digest) after an agent call."""
    # The assignment wrapper attributes live replies to the exact recipient
    # and strips them before any tool or proof parser sees the response.
    from shared import live_mail
    if live_mail.CURRENT.get() is not None:
        from shared import board
        response, replies = board.split_human_replies(response)
        if replies and not board.parse_response_posts(response):
            return
    if "```qed-finding" in (response or ""):
        from shared import knowledge
        response = knowledge.NOTE.sub("", response).strip()
    if "qed-" in (response or ""):
        from shared import agent_workspace
        from shared import dialogue
        if agent_workspace.REQUEST.fullmatch(response.strip()) or dialogue.REQUEST.fullmatch(response.strip()):
            return
    if "qed-" in (response or "").lower():
        from shared import private_review
        if (private_review.REQUEST.fullmatch(response) or private_review.ADVERSARIAL_REQUEST.fullmatch(response)
                or private_review.PLANNING.fullmatch(response)):
            return
    # Orchestrator actions publish once under their exact address in hybrid_chair.
    # Never echo a private exchange under a prover role inferred from its name.
    if call_name.startswith((*INSTITUTION_CALLS, "exchange_", "private_")):
        return
    handle = _board_handle_for_call(call_name)
    if re.fullmatch(r"strategist_1_(map|expand|reframe)", call_name):
        handle = "strategist"  # Solo synthesis is the Orchestrator, not panel seat one.
    if not handle or not working_dir or not (response or "").strip():
        return
    root = str(sessions.project_root(working_dir))
    if not (os.path.isfile(os.path.join(root, "problem.tex"))
            or os.path.isdir(os.path.join(root, "board"))):
        return
    try:
        from shared import board as _board
        from shared import subprojects
        _board.ingest_response_posts(root, handle, subprojects.BLOCK.sub("", response), call_name=call_name)
    except Exception:
        pass


def _model_handle(call_name):
    if call_name.startswith((*INSTITUTION_CALLS, "exchange_")):
        from shared import agent_runner
        from shared import roles
        return roles.model_role(agent_runner.current_activity().get("handle", ""))
    # Private reviews inherit live role selections but never publish a Board digest.
    if call_name.startswith("private_"):
        from shared import agent_runner
        from shared import roles
        job = agent_runner.current_activity()
        if job.get("guest"):
            return ""  # Do not apply host model switches to a visiting speaker.
        return roles.model_role(job.get("handle") or roles.PRIVATE.get(call_name.split("_")[1], ""))
    if call_name == "easy_path_verify":
        return "detailed_verifier"
    if call_name.startswith("verify_writeup_"):
        return "loose_verifier"
    if call_name.startswith("proof_verify_") and call_name.endswith("_escalated"):
        return "escalated_verifier"
    if re.fullmatch(r"strategist_1_(map|expand|reframe)", call_name):
        return "strategist"
    return _board_handle_for_call(call_name)


async def run_model_for_agent(agent_role_cfg, prompt, working_dir, config, *,
                              claude_opts=None, logger=None, tracker=None, call_name="", instructions=None,
                              loose_session=None):
    """Retry only this dispatch when its role changes, preserving the branch coroutine."""
    await safe_stop.checkpoint()
    root, run_id = _HB["dir"], _HB.get("switch_run")
    handle = _model_handle(call_name)
    if handle == "strategist":
        from shared import family_chair
        prompt = family_chair.without_meters(prompt)
        if instructions:
            instructions = family_chair.without_meters(instructions)
    kwargs = dict(logger=logger, tracker=tracker, call_name=call_name, instructions=instructions,
                  loose_session=loose_session)
    if not root or not run_id or not handle:
        return await _dispatch_agent(agent_role_cfg, prompt, working_dir, config,
                                     claude_opts=claude_opts, **kwargs)

    def current():
        return model_handoff.override(root, run_id, config, handle)

    interrupted = False
    while True:
        selected = current()
        role_cfg, opts, role = agent_role_cfg, claude_opts, None
        task_prompt = prompt
        if selected:
            role, choice = selected
            role_cfg = {k: v for k, v in agent_role_cfg.items()
                        if k not in ("provider", "model", "reasoning_effort", "thinking_level",
                                     "thinking_budget", "cli_path")}
            provider = choice["provider"]
            role_cfg.update(provider=provider, model=choice["model"])
            if provider == "gemini":
                role_cfg["thinking_level"] = choice["effort"].upper()
            else:
                role_cfg["reasoning_effort"] = choice["effort"]
            opts = None
            if provider == "claude":
                _, merged = resolve_agent_provider_config(config, role_cfg)
                opts = make_claude_options(merged, working_dir)
            if (claude_opts or {}).get("continue_session_id"):
                task_prompt = "Read problem.tex and the saved proof before continuing.\n" + prompt
            task_prompt += "\nModel switch reference: " + choice["generation"]

        owner = _CallProcess()
        token = _call_process.set(owner)
        try:
            task = asyncio.create_task(_dispatch_agent(
                role_cfg, task_prompt, working_dir, config, claude_opts=opts, live_role=role, interrupted=interrupted,
                scheduled=bool(selected and choice.get("timing") == "next"), **kwargs))
        finally:
            _call_process.reset(token)
        try:
            while True:
                done, _ = await asyncio.wait([task], timeout=1)
                if done:
                    return task.result()
                if safe_stop.requested(root, run_id):
                    continue
                latest = current()
                if latest and latest != selected and latest[1].get("timing") != "next":
                    interrupted = True
                    if logger:
                        logger.log(f"Model changed. Retrying {call_name} on its replacement.")
                    break
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                await asyncio.to_thread(owner.stop)


def _check_weekly_brake(config: dict | None, provider: str, model: str) -> str | None:
    import kernel
    return kernel.check_weekly_brake(config, provider, model)


async def _dispatch_agent(
    agent_role_cfg: dict,
    prompt: str,
    working_dir: str,
    config: dict,
    *,
    live_role=None,
    loose_session=None,
    interrupted=False,
    scheduled=False,
    claude_opts: dict | None = None,
    logger=None,
    tracker=None,
    call_name: str = "",
    instructions: str | None = None,
) -> str:
    """Dispatch using a per-agent role config (the dict-with-provider format).

    Resolves ``agent_role_cfg`` against the global provider section, then
    invokes :func:`run_model` with an effective config in which the chosen
    provider's section has been overlaid with the per-agent overrides.

    Role settings take precedence over prebuilt Claude options.
    """
    provider, merged_provider_cfg = resolve_agent_provider_config(
        config, agent_role_cfg
    )
    if not call_name.endswith("_screen"):
        name = agent_role_cfg.get("model") or merged_provider_cfg.get("model")
        if not name and provider == "claude":
            name = (claude_opts or {}).get("model") or make_claude_options(merged_provider_cfg)["model"]
        handle = _model_handle(call_name)
        effort = model_handoff.live_effort(_HB["dir"], _HB.get("switch_run"),
                                           "chair" if handle == "strategist" else handle, provider, name)
        if call_name.startswith("turn_"):
            from shared import agent_runner
            from hybrid import wakes as watcher_effort
            level = agent_runner.current_activity().get("watch_level")
            if handle in watcher_effort.ROLES and level in ("routine", "deep"):
                live = model_handoff.live_effort(_HB["dir"], _HB.get("switch_run"),
                                                 f"watch/{handle}/{level}", provider, name)
                allowed = codex_efforts(name) if provider == "codex" else None
                chosen = live or watcher_effort.choose(config, handle, level, allowed)
                if chosen and chosen != "fixed":
                    effort = chosen
        if effort:
            change = {"thinking_level": effort.upper()} if provider == "gemini" else {"reasoning_effort": effort}
            agent_role_cfg = {**agent_role_cfg, **change}
            merged_provider_cfg = {**merged_provider_cfg, **change}
    effective_config = dict(config)
    effective_config[provider] = merged_provider_cfg

    if provider == "claude" and claude_opts:
        effective_claude_opts = dict(claude_opts)
        auth_mode = merged_provider_cfg.get("provider", "subscription")
        if auth_mode in agent_role_cfg:
            effective_claude_opts.update(make_claude_options(merged_provider_cfg))
        for key in ("cli_path", "model", "permission_mode", "reasoning_effort", "tools", "call_timeout_seconds"):
            if key in agent_role_cfg:
                effective_claude_opts[key] = agent_role_cfg[key]
        if "call_timeout_seconds" not in effective_claude_opts and "call_timeout_seconds" in merged_provider_cfg:
            effective_claude_opts["call_timeout_seconds"] = merged_provider_cfg["call_timeout_seconds"]
    else:
        effective_claude_opts = claude_opts

    opts = effective_claude_opts if provider == "claude" and effective_claude_opts else {}
    model = agent_role_cfg.get("model") or opts.get("model") or merged_provider_cfg.get("model")
    if not model and provider == "claude":
        model = make_claude_options(merged_provider_cfg)["model"]
    if loose_session is not None:
        # The Loose checkpoint is also used by Safe Stop. A model switch cannot inherit it.
        old_provider = loose_session.get("session_provider") or ("claude" if loose_session.get("session_started") else None)
        warm = (old_provider == provider and loose_session.get("session_model") == model
                and loose_session.get("session_id"))
        sid = warm or (str(uuid.uuid4()) if provider=="claude" else None)
        if provider=="claude":
            effective_claude_opts = dict(opts or make_claude_options(merged_provider_cfg, working_dir))
            effective_claude_opts["continue_session_id" if warm else "fixed_session_id"] = sid
        loose_session.update(session_id=sid, session_started=bool(sid), session_model=model, session_provider=provider)
    handoff = None if scheduled or call_name.startswith("private_") else model_handoff.pending(_HB["dir"], config, _model_handle(call_name), provider, model, live_role, interrupted)
    if handoff:
        prompt += handoff[2]
    hb = _call_started(provider, {**merged_provider_cfg,
                                  **{k: opts[k] for k in ("model", "reasoning_effort") if opts.get(k)},
                                  **agent_role_cfg}, call_name)
    stop_token = safe_stop.current_call.set(hb)
    outcome = "error"
    waited = 0.0
    timeout_retries = room_retries = 0
    try:
        while True:
            try:
                await safe_stop.checkpoint()
                if brake_reason := _check_weekly_brake(config, provider, model):
                    raise UsageLimitError(provider, "quota_brake", brake_reason)
                from shared import family_capacity
                async with family_capacity.turn(run_dir(), run_id(), config, working_dir, call_name or "") as notice:
                    result = await run_model(
                        provider,
                        prompt + notice,
                        working_dir,
                        effective_config,
                        claude_opts=effective_claude_opts,
                        logger=logger,
                        tracker=tracker,
                        call_name=call_name,
                        instructions=instructions,
                        **({"progress_session": loose_session} if loose_session is not None else {}),
                    )
                outcome = "ok"
                if handoff:
                    model_handoff.consumed(handoff)
                if not call_name.startswith("private_"):
                    _ingest_board_from_call(working_dir, call_name, result)
                return result
            except asyncio.CancelledError:
                outcome = "cancelled"
                raise
            except safe_stop.SafeStop:
                outcome = "stopped"
                raise
            except ModelRunnerError as exc:
                await safe_stop.checkpoint()
                if exc.policy_refusal and not isinstance(exc, UsageLimitError):
                    outcome = "provider refusal"
                    raise
                if exc.error_type == "workspace_unavailable":
                    outcome = "workspace unavailable"
                    raise
                if exc.error_type == "timeout" and timeout_retries < 3:
                    timeout_retries += 1
                    if logger:
                        logger.log(f"[{provider}] {call_name} timed out; resuming/retrying (attempt {timeout_retries + 1})")
                    continue
                if not isinstance(exc, UsageLimitError) and ran_out_of_room(exc):
                    note_ran_out(call_name)
                    if room_retries >= 2:
                        raise OutOfRoomError(provider, exc.error_type, str(exc.args[0]), exit_code=exc.exit_code,
                                             stderr=exc.stderr, stdout=exc.stdout) from exc
                    room_retries += 1
                    if logger:
                        logger.log(f"[{provider}] {call_name} ran out of room before answering; asking for a shorter answer (attempt {room_retries + 1})")
                    continue
                limit = exc if isinstance(exc, UsageLimitError) else None
                # Codex and Gemini report limits as ordinary CLI errors.
                if limit is None and is_usage_limit(str(exc), (exc.stderr or "")[-2000:], (exc.stdout or "")[-2000:]):
                    limit = UsageLimitError(exc.provider, "usage_limit", str(exc.args[0] if exc.args else exc),
                                            exit_code=exc.exit_code, stderr=exc.stderr, stdout=exc.stdout)
                if limit is None:
                    raise
                if limit.error_type == "quota_brake":
                    outcome = "quota brake"
                    raise limit
                message = str(limit.args[0] if limit.args else limit)
                started = time.time()
                if await wait_for_quota(provider, message, config, waited, hb):
                    waited += time.time() - started
                    if logger:
                        logger.log(f"[{provider}] retrying {call_name} after quota wait")
                    continue          # the Claude call resumes its own session
                outcome = "usage limit"
                if limit is exc:
                    raise
                raise limit from exc
    finally:
        safe_stop.current_call.reset(stop_token)
        _call_ended(hb, outcome)

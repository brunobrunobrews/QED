"""Unified execution kernel: single chokepoint for capability profiles, quota brakes,
capacity lanes, session scoping, and metering across every model call."""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path

from kernel import brakes


@dataclass(frozen=True)
class CapabilityProfile:
    name: str
    tool_free: bool
    no_search: bool
    isolated: bool
    lane: str
    max_turns: int  # 0 = disposable / never resume


PROFILES: dict[str, CapabilityProfile] = {
    "worker": CapabilityProfile(
        name="worker",
        tool_free=False,
        no_search=False,
        isolated=False,
        lane="",
        max_turns=10,
    ),
    "coordinator": CapabilityProfile(
        name="coordinator",
        tool_free=True,
        no_search=True,
        isolated=False,  # Uses empty scratch dir outside workspace with short bounded rotation
        lane="",
        max_turns=4,
    ),
    "immune": CapabilityProfile(
        name="immune",
        tool_free=False,  # Needs local Monty/Python sandbox for counterexample assays
        no_search=True,   # Quota-leak guard #5: never run open web search
        isolated=False,   # Stateful inside organism, scoped to workspaces/immune/
        lane="",
        max_turns=4,
    ),
    "referee": CapabilityProfile(
        name="referee",
        tool_free=True,
        no_search=True,
        isolated=True,  # Strictly disposable empty temp dir, never resumes
        lane="referee",
        max_turns=0,
    ),
}

COORDINATOR_HANDLES = frozenset({"strategist", "synthesizer", "teacher", "methodologist"})
WATCHER_HANDLES = frozenset({"synthesizer", "teacher", "immune", "methodologist"})
REFEREE_PREFIXES = (
    "private_idea",
    "private_lemma_",
    "private_critic_",
    "private_structure_",
    "private_extract_",
    "private_messenger_",
    "easy_path_",
    "loose_verifier_",
    "loose_self_verify_",
    "proof_verify_",
    "strategy_judge_",
)


def profile_for(
    call_name: str,
    activity: dict | None = None,
    *,
    isolated_project: bool = False,
    options: dict | None = None,
) -> CapabilityProfile:
    """Resolve the non-bypassable capability profile for any model invocation."""
    from shared import provider_sessions as sessions

    act = activity or {}
    handle = act.get("handle") or ""
    mode = act.get("mode") or ""
    if (
        isolated_project
        or call_name.startswith(REFEREE_PREFIXES)
        or handle in sessions.INDEPENDENT
        or (options or {}).get("tools") == []
    ):
        if call_name.startswith("methodologist_") or (mode == "hybrid" and handle in COORDINATOR_HANDLES):
            return PROFILES["coordinator"]
        if (options or {}).get("tools") == [] and not call_name.startswith(REFEREE_PREFIXES) and not isolated_project:
            return PROFILES["coordinator"]
        return PROFILES["referee"]
    if call_name.startswith("methodologist_"):
        return PROFILES["coordinator"]
    if mode == "hybrid" and call_name.startswith("turn_") and handle in COORDINATOR_HANDLES:
        return PROFILES["coordinator"]
    if handle == "immune" and not isolated_project:
        return PROFILES["immune"]
    return PROFILES["worker"]


def apply_provider_constraints(
    profile: CapabilityProfile,
    provider: str,
    config: dict,
    claude_opts: dict | None,
    options: dict,
    call_name: str,
    activity: dict | None = None,
    *,
    strict_tool_free: bool = False,
) -> tuple[dict, dict | None, dict]:
    """Enforce provider-specific sandboxing, tool removal, and search flags from the profile."""
    act = activity or {}
    handle = act.get("handle") or ""
    if strict_tool_free and provider == "gemini":
        raise ValueError("Independent inquiry requires a tool-free provider. Choose Codex or Claude.")

    effective_cfg = config
    effective_claude = claude_opts
    effective_opts = options

    if profile.tool_free:
        if provider == "codex":
            effective_cfg = dict(config, codex=dict(config.get("codex", {}), _methodologist=True))
            effective_opts = effective_cfg["codex"]
        elif provider == "claude":
            base = dict(options)
            base.update(tools=[], permission_mode="plan")
            if profile.isolated:
                base.pop("fixed_session_id", None)
                base.pop("continue_session_id", None)
            effective_claude = base
            effective_opts = base
    elif provider == "codex" and (
        profile.no_search
        or (call_name.startswith("turn_") and (act.get("watch_level") or handle in WATCHER_HANDLES))
    ):
        effective_cfg = dict(config, codex=dict(config.get("codex", {}), _no_search=True))
        effective_opts = effective_cfg["codex"]

    return effective_cfg, effective_claude, effective_opts


def check_weekly_brake(config: dict | None, provider: str, model: str) -> str | None:
    """Enforce configured weekly quota brakes regardless of whether UI server is running."""
    limits = ((config or {}).get("usage_limit") or {}).get("weekly_brakes") or {}
    if not isinstance(limits, dict) or not limits:
        return None
    try:
        rule_map = brakes.rules(config)
    except ValueError:
        return None
    key = f"{provider}/{model}" if model else ""
    watched = {k: v for k, v in rule_map.items() if k == key or (not key and k.startswith(provider + "/"))}
    if not watched:
        watched = dict(rule_map)
    meters = brakes.readings(watched)
    for mkey, threshold in watched.items():
        meter = meters.get(mkey)
        if threshold and meter and meter["remaining"] <= threshold:
            label = mkey.split("/", 1)[-1]
            return (
                f"Quota brake triggered. {label} has {meter['remaining']:g}% weekly quota remaining "
                f"(brake at {threshold}%)."
            )
    return None


class _TeeTracker:
    def __init__(self, primary, mirror):
        self.primary = primary
        self.mirror = mirror

    def record(self, *args, **kwargs):
        if self.primary is not None:
            self.primary.record(*args, **kwargs)
        if self.mirror is not None:
            self.mirror.record(*args, **kwargs)


def attach_tracker(out_dir: str | Path | None, model: str, existing=None):
    """Ensure every project-scoped call is metered into token_usage.json."""
    if not out_dir or not os.path.isdir(str(out_dir)):
        return existing
    try:
        import pipeline
        if isinstance(existing, pipeline.TokenTracker):
            return existing
        mirror = pipeline.TokenTracker(str(out_dir), model or "")
        return _TeeTracker(existing, mirror) if existing is not None else mirror
    except Exception:
        return existing


async def invoke(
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
    project_dir: str | Path | None = None,
) -> str:
    """Single non-bypassable gateway for direct callers (UI Board chat, Methodologist, etc.)."""
    from shared import model_runner as mr
    from shared import safe_stop

    await safe_stop.checkpoint()
    opts = claude_opts if provider == "claude" and claude_opts else (config.get(provider) or {})
    model = opts.get("model") or ""
    if brake := check_weekly_brake(config, provider, model):
        raise mr.UsageLimitError(provider, "quota_brake", brake)
    meter_dir = project_dir or (working_dir if os.path.isfile(os.path.join(str(working_dir), "problem.tex")) else None)
    sink = attach_tracker(meter_dir, model, tracker)
    return await mr.run_model(
        provider,
        prompt,
        working_dir,
        config,
        claude_opts=claude_opts,
        logger=logger,
        tracker=sink,
        call_name=call_name,
        instructions=instructions,
        progress_session=progress_session,
    )

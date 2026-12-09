"""Sidebar configuration panel for decomposition-mode runs."""

import copy

import streamlit as st

from model_runner import (
    CLAUDE_MODEL,
    DEFAULT_CODEX_MODEL,
    codex_reasoning_effort,
    gemini_model as resolve_gemini_model,
    is_antigravity_cli,
)
from utils import (
    load_config,
    ORIGINAL_CONFIG_PATH,
    MODEL_PROVIDERS,
    AGENT_NAMES,
    PIPELINE_AGENT_NAMES,
    CODEX_REASONING_LEVELS,
)


_CLAUDE_EFFORT_LEVELS = ("max", "xhigh", "high", "medium", "low", "auto")


def _select_effort(config: dict, levels: tuple, default_label: str, key: str) -> str:
    current = config.get("reasoning_effort") or default_label
    options = [default_label, *levels]
    if current not in options:
        options.append(current)
    selected = st.selectbox("Reasoning effort", options, index=options.index(current), key=key)
    return "" if selected == default_label else selected


# ---------------------------------------------------------------------------
# Config loading
# ---------------------------------------------------------------------------

def _init_config() -> dict:
    """Load config.yaml once and cache in session state."""
    if "config_disk" not in st.session_state:
        try:
            st.session_state.config_disk = load_config(ORIGINAL_CONFIG_PATH)
        except Exception:
            st.session_state.config_disk = {}
    return st.session_state.config_disk


# ---------------------------------------------------------------------------
# Global provider blocks (adapted from archived config_panel.py)
# ---------------------------------------------------------------------------

def _render_claude_block(claude_cfg: dict) -> dict:
    st.sidebar.subheader("Claude (Anthropic)")
    sub_cfg = claude_cfg.get("subscription", {})
    bed_cfg = claude_cfg.get("bedrock", {})
    api_cfg = claude_cfg.get("api_key", {})

    provider_options = ["subscription", "bedrock", "api_key"]
    current_provider = claude_cfg.get("provider", "api_key")
    if current_provider not in provider_options:
        current_provider = "api_key"
    claude_provider = st.sidebar.selectbox(
        "Authentication",
        provider_options,
        index=provider_options.index(current_provider),
        key="claude_provider",
    )

    sub_model = sub_cfg.get("model", CLAUDE_MODEL)
    bed_model = bed_cfg.get("model", f"global.anthropic.{CLAUDE_MODEL}")
    bed_profile = bed_cfg.get("aws_profile", "default")
    api_model = api_cfg.get("model", CLAUDE_MODEL)
    api_key_val = api_cfg.get("key", "")

    if claude_provider == "subscription":
        sub_model = st.sidebar.text_input(
            "Model", value=sub_model, key="claude_sub_model",
        )
    elif claude_provider == "bedrock":
        bed_model = st.sidebar.text_input(
            "Bedrock model ID", value=bed_model, key="claude_bed_model",
        )
        bed_profile = st.sidebar.text_input(
            "AWS profile", value=bed_profile, key="claude_bed_profile",
        )
    else:
        api_model = st.sidebar.text_input(
            "API model", value=api_model, key="claude_api_model",
        )
        api_key_val = st.sidebar.text_input(
            "Anthropic API key", value=api_key_val, type="password",
            key="claude_api_key",
        )
        st.sidebar.caption(
            "Enter your Anthropic API key here to use it for this run. "
            "If you leave this field empty, QED reads `ANTHROPIC_API_KEY` "
            "from the environment where you started the app. "
            "For a hosted app, set the variable on the server. "
            "Claude needs a key from either source in API key mode."
        )

    with st.sidebar:
        effort = _select_effort(
            claude_cfg, _CLAUDE_EFFORT_LEVELS, "Use Claude CLI settings", "claude_effort",
        )
    with st.sidebar.expander("Claude Advanced"):
        cli_path = st.text_input(
            "CLI path", value=claude_cfg.get("cli_path", "claude"),
            key="claude_cli",
        )
        perm_mode = st.text_input(
            "Permission mode",
            value=claude_cfg.get("permission_mode", "bypassPermissions"),
            key="claude_perm",
        )

    result = {
        **claude_cfg,
        "cli_path": cli_path,
        "permission_mode": perm_mode,
        "provider": claude_provider,
        "subscription": {**sub_cfg, "model": sub_model},
        "bedrock": {**bed_cfg, "model": bed_model, "aws_profile": bed_profile},
        "api_key": {**api_cfg, "model": api_model, "key": api_key_val},
    }
    if effort:
        result["reasoning_effort"] = effort
    else:
        result.pop("reasoning_effort", None)
    return result


def _render_codex_block(codex_cfg: dict) -> dict:
    st.sidebar.subheader("Codex (OpenAI)")
    codex_model = st.sidebar.text_input(
        "Model", value=codex_cfg.get("model", DEFAULT_CODEX_MODEL),
        key="codex_model",
    )
    default_effort = codex_reasoning_effort({"model": codex_model})
    with st.sidebar:
        codex_effort = _select_effort(
            codex_cfg, CODEX_REASONING_LEVELS, f"QED default ({default_effort})", "codex_effort",
        )
    with st.sidebar.expander("Codex Advanced"):
        codex_cli = st.text_input(
            "CLI path", value=codex_cfg.get("cli_path", "codex"),
            key="codex_cli",
        )
    result = {
        **codex_cfg,
        "cli_path": codex_cli,
        "model": codex_model,
    }
    if codex_effort:
        result["reasoning_effort"] = codex_effort
    else:
        result.pop("reasoning_effort", None)
    return result


def _gemini_levels(cli_path: str, model: str) -> tuple:
    levels = ("HIGH", "MEDIUM", "LOW")
    if is_antigravity_cli(cli_path):
        if model.lower() == "gemini-4-carbon":
            return levels
        return ("MAX", "XHIGH", *levels)
    return (*levels, "MINIMAL")


def _render_gemini_block(gemini_cfg: dict) -> dict:
    st.sidebar.subheader("Gemini (Google)")
    with st.sidebar.expander("Gemini Advanced"):
        gemini_cli = st.text_input(
            "CLI path", value=gemini_cfg.get("cli_path", "gemini"),
            key="gemini_cli",
        )
        gemini_approval = st.text_input(
            "Approval mode",
            value=gemini_cfg.get("approval_mode", "yolo"),
            key="gemini_approval",
        )
    gemini_model = st.sidebar.text_input(
        "Model", value=resolve_gemini_model({**gemini_cfg, "cli_path": gemini_cli}),
        key="gemini_model",
    )
    thinking_options = ("", *_gemini_levels(gemini_cli, gemini_model))
    cur_think = gemini_cfg.get(
        "thinking_level", "" if gemini_cfg.get("thinking_budget") is not None else "HIGH",
    ) or ""
    if cur_think.upper() not in thinking_options:
        thinking_options += (cur_think.upper(),)
    gemini_think = st.sidebar.selectbox(
        "Thinking level", list(thinking_options),
        index=thinking_options.index(cur_think.upper()),
        format_func=lambda level: level or "(model default)",
        key="gemini_think",
    )
    gemini_api = st.sidebar.text_input(
        "Gemini API key", value=gemini_cfg.get("api_key", ""),
        type="password", key="gemini_api",
    )
    result = {
        **gemini_cfg,
        "cli_path": gemini_cli,
        "model": gemini_model,
        "approval_mode": gemini_approval,
        "thinking_level": gemini_think,
        "api_key": gemini_api,
    }
    if gemini_think:
        result.pop("thinking_budget", None)
    return result


# ---------------------------------------------------------------------------
# Per-agent override blocks
# ---------------------------------------------------------------------------

_USE_GLOBAL = "(use global)"


def _agent_block(name: str, agent_cfg: dict, gemini_cfg: dict, tiers: dict | None = None) -> dict:
    """Render the per-agent override widgets for one agent.

    Returns a dict with at least ``provider`` and the optional ``model``,
    ``reasoning_effort``, ``thinking_level``, ``thinking_budget`` fields
    when the user has set them.
    """
    container = st.container(border=True)
    with container:
        st.markdown(f"**{name.replace('_', ' ').title()}**")
        tier = agent_cfg.get("tier")
        tier_cfg = (tiers or {}).get(tier, {}) if tier else {}
        if tier:
            st.caption(f"Tier **{tier}** (config.yaml `tiers:`): "
                       f"{tier_cfg.get('model', 'global model')}, "
                       f"effort {tier_cfg.get('reasoning_effort', 'global')}. "
                       "Blank fields below use the tier.")
        cur_provider = agent_cfg.get("provider") or tier_cfg.get("provider", "claude" if tier else "codex")
        if cur_provider not in MODEL_PROVIDERS:
            cur_provider = "codex"
        provider = st.selectbox(
            "Provider",
            list(MODEL_PROVIDERS),
            index=MODEL_PROVIDERS.index(cur_provider),
            key=f"agent_{name}_provider",
        )
        # Overrides belong to the provider that saved them, including a custom CLI path.
        selected_cfg = agent_cfg if provider == cur_provider else {}
        model_key = f"agent_{name}_model"
        if provider != cur_provider:
            model_key += f"_{provider}"
        model_value = st.text_input(
            "Model override (blank = use global)",
            value=selected_cfg.get("model", ""),
            key=model_key,
        )
        reasoning_value = None
        thinking_value = None
        thinking_budget = None
        if provider == "codex":
            reasoning_value = _select_effort(
                selected_cfg, CODEX_REASONING_LEVELS, _USE_GLOBAL, f"agent_{name}_reasoning",
            )
        elif provider == "claude":
            reasoning_value = _select_effort(
                selected_cfg, _CLAUDE_EFFORT_LEVELS, _USE_GLOBAL, f"agent_{name}_claude_reasoning",
            )
        elif provider == "gemini":
            cli = selected_cfg.get("cli_path", gemini_cfg["cli_path"])
            opts = [_USE_GLOBAL, *_gemini_levels(cli, model_value or gemini_cfg["model"])]
            cur = (selected_cfg.get("thinking_level") or "").upper()
            if cur and cur not in opts:
                opts.append(cur)
            thinking_value = st.selectbox(
                "Thinking level",
                opts, index=opts.index(cur) if cur else 0,
                key=f"agent_{name}_thinking",
            )
            if not is_antigravity_cli(cli) and thinking_value == _USE_GLOBAL:
                thinking_budget = st.number_input(
                    "Thinking budget (blank = use global)",
                    min_value=-1, value=selected_cfg.get("thinking_budget"),
                    step=1, key=f"agent_{name}_thinking_budget",
                )

    out = {k: v for k, v in selected_cfg.items()
           if k not in ("provider", "model", "reasoning_effort",
                        "thinking_level", "thinking_budget")}
    out["provider"] = provider
    if model_value.strip():
        out["model"] = model_value.strip()
    if reasoning_value:
        out["reasoning_effort"] = reasoning_value
    if thinking_value and thinking_value != _USE_GLOBAL:
        out["thinking_level"] = thinking_value
    if thinking_budget is not None:
        out["thinking_budget"] = int(thinking_budget)
    return out


# ---------------------------------------------------------------------------
# Main panel
# ---------------------------------------------------------------------------

def render_config_panel() -> dict:
    """Render the sidebar and return the full assembled config dict."""
    cfg = _init_config()

    st.sidebar.header("Global Provider Defaults")
    claude_block = _render_claude_block(cfg.get("claude", {}))
    codex_block = _render_codex_block(cfg.get("codex", {}))
    gemini_block = _render_gemini_block(cfg.get("gemini", {}))

    st.sidebar.caption("Prover mode: decomposition (only mode supported)")

    # --- Decomposition agents ---
    decomp_cfg = cfg.get("decomposition", {})
    models_cfg = decomp_cfg.get("models", {})

    with st.sidebar.expander("Decomposition Agents", expanded=False):
        max_proof_attempts = st.number_input(
            "max_proof_attempts (REVISE_PROOF)",
            min_value=1, max_value=20,
            value=int(decomp_cfg.get("max_proof_attempts", 4)),
            key="decomp_max_proof_attempts",
        )
        max_revisions = st.number_input(
            "max_revisions (REVISE_PLAN)",
            min_value=1, max_value=20,
            value=int(decomp_cfg.get("max_revisions", 4)),
            key="decomp_max_revisions",
        )
        max_decompositions = st.number_input(
            "max_decompositions (REWRITE)",
            min_value=1, max_value=20,
            value=int(decomp_cfg.get("max_decompositions", 4)),
            key="decomp_max_decompositions",
        )
        decomp_agents = {
            name: _agent_block(name, models_cfg.get(name, {}), gemini_block, cfg.get("tiers"))
            for name in AGENT_NAMES
        }

    # --- Pipeline (Stage 0 + Stage 2) agents ---
    pipeline_cfg = cfg.get("pipeline", {})
    with st.sidebar.expander("Pipeline Agents (Stage 0 & 2)", expanded=False):
        pipeline_agents = {
            name: _agent_block(name, pipeline_cfg.get(name, {}), gemini_block)
            for name in PIPELINE_AGENT_NAMES
        }

    # --- Assemble final dict; preserve unknown top-level keys ---
    result: dict = copy.deepcopy(cfg) if cfg else {}
    result["claude"] = claude_block
    result["codex"] = codex_block
    result["gemini"] = gemini_block
    result["prover"] = {"mode": "decomposition"}
    result["pipeline"] = {
        **{name: pipeline_agents[name] for name in PIPELINE_AGENT_NAMES},
    }
    # Preserve any other keys that were originally under pipeline.
    for k, v in pipeline_cfg.items():
        if k not in PIPELINE_AGENT_NAMES:
            result["pipeline"][k] = v
    result["decomposition"] = {
        "max_proof_attempts": int(max_proof_attempts),
        "max_revisions": int(max_revisions),
        "max_decompositions": int(max_decompositions),
        "models": decomp_agents,
    }
    # Preserve other top-level decomposition keys (rare but defensive).
    for k, v in decomp_cfg.items():
        if k not in ("max_proof_attempts", "max_revisions",
                     "max_decompositions", "models"):
            result["decomposition"][k] = v

    return result

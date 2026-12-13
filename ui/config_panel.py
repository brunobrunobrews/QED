"""Sidebar configuration panel for decomposition-mode runs."""

import copy

import streamlit as st

from model_runner import (
    CLAUDE_MODEL,
    DEFAULT_CLAUDE_TOOLS,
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

# Where the panel draws (the sidebar by default; the settings page passes a container).
_SB = st.sidebar
_BASE: dict | None = None


def _init_config() -> dict:
    """The config the widgets start from: the one passed in, else config.yaml (cached)."""
    if _BASE is not None:
        return _BASE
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
    _SB.subheader("Claude (Anthropic)")
    sub_cfg = claude_cfg.get("subscription", {})
    bed_cfg = claude_cfg.get("bedrock", {})
    api_cfg = claude_cfg.get("api_key", {})

    provider_options = ["subscription", "bedrock", "api_key"]
    current_provider = claude_cfg.get("provider", "api_key")
    if current_provider not in provider_options:
        current_provider = "api_key"
    claude_provider = _SB.selectbox(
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
        sub_model = _SB.text_input(
            "Model", value=sub_model, key="claude_sub_model",
        )
    elif claude_provider == "bedrock":
        bed_model = _SB.text_input(
            "Bedrock model ID", value=bed_model, key="claude_bed_model",
        )
        bed_profile = _SB.text_input(
            "AWS profile", value=bed_profile, key="claude_bed_profile",
        )
    else:
        api_model = _SB.text_input(
            "API model", value=api_model, key="claude_api_model",
        )
        api_key_val = _SB.text_input(
            "Anthropic API key", value=api_key_val, type="password",
            key="claude_api_key",
        )
        _SB.caption(
            "Enter your Anthropic API key here to use it for this run. "
            "If you leave this field empty, QED reads `ANTHROPIC_API_KEY` "
            "from the environment where you started the app. "
            "For a hosted app, set the variable on the server. "
            "Claude needs a key from either source in API key mode."
        )

    with _SB:
        effort = _select_effort(
            claude_cfg, _CLAUDE_EFFORT_LEVELS, "Use Claude CLI settings", "claude_effort",
        )
    with _SB.expander("Claude Advanced"):
        cli_path = st.text_input(
            "CLI path", value=claude_cfg.get("cli_path", "claude"),
            key="claude_cli",
        )
        perm_mode = st.text_input(
            "Permission mode",
            value=claude_cfg.get("permission_mode", "bypassPermissions"),
            key="claude_perm",
        )
        isolate = st.checkbox(
            "Isolate agent context", value=bool(claude_cfg.get("isolate", True)),
            key="claude_isolate",
            help="No MCP servers, slash commands or user settings in agent calls "
                 "(about 10k instead of about 48k fixed tokens per call).",
        )
        known = list(dict.fromkeys(list(DEFAULT_CLAUDE_TOOLS) + list(claude_cfg.get("tools") or [])))
        tools = st.multiselect(
            "Agent tools", known,
            default=[t for t in (claude_cfg.get("tools") or DEFAULT_CLAUDE_TOOLS) if t in known],
            key="claude_tools", help="Used when context isolation is on.",
        )

    result = {
        **claude_cfg,
        "cli_path": cli_path,
        "permission_mode": perm_mode,
        "isolate": isolate,
        "tools": tools,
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
    _SB.subheader("Codex (OpenAI)")
    codex_model = _SB.text_input(
        "Model", value=codex_cfg.get("model", DEFAULT_CODEX_MODEL),
        key="codex_model",
    )
    default_effort = codex_reasoning_effort({"model": codex_model})
    with _SB:
        codex_effort = _select_effort(
            codex_cfg, CODEX_REASONING_LEVELS, f"QED default ({default_effort})", "codex_effort",
        )
    with _SB.expander("Codex Advanced"):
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
    _SB.subheader("Gemini (Google)")
    with _SB.expander("Gemini Advanced"):
        gemini_cli = st.text_input(
            "CLI path", value=gemini_cfg.get("cli_path", "gemini"),
            key="gemini_cli",
        )
        gemini_approval = st.text_input(
            "Approval mode",
            value=gemini_cfg.get("approval_mode", "yolo"),
            key="gemini_approval",
        )
    gemini_model = _SB.text_input(
        "Model", value=resolve_gemini_model({**gemini_cfg, "cli_path": gemini_cli}),
        key="gemini_model",
    )
    thinking_options = ("", *_gemini_levels(gemini_cli, gemini_model))
    cur_think = gemini_cfg.get(
        "thinking_level", "" if gemini_cfg.get("thinking_budget") is not None else "HIGH",
    ) or ""
    if cur_think.upper() not in thinking_options:
        thinking_options += (cur_think.upper(),)
    gemini_think = _SB.selectbox(
        "Thinking level", list(thinking_options),
        index=thinking_options.index(cur_think.upper()),
        format_func=lambda level: level or "(model default)",
        key="gemini_think",
    )
    gemini_api = _SB.text_input(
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
    """Render per-agent override controls as an understated borderless section
    (no heavy card-in-card chrome inside expanders).
    """
    st.html(
        f'<div style="border-top:1px solid var(--border-subtle,#222731);padding-top:0.6rem;margin-top:0.45rem;'
        f'font-family:var(--font-ui,sans-serif);font-size:0.92rem;font-weight:600;color:var(--text,#E6E8EC)">'
        f'{name.removeprefix("sv_").replace("_", " ").title()}</div>'
    )
    tier = agent_cfg.get("tier")
    top_cols = st.columns(2) if tiers is not None else [st.container(), None]
    if tiers is not None:
        with top_cols[0]:
            tier_opts = ["(none)"] + list(tiers)
            cur = tier if tier in tiers else "(none)"
            picked = st.selectbox("Tier", tier_opts, index=tier_opts.index(cur),
                                  key=f"agent_{name}_tier")
            tier = None if picked == "(none)" else picked
    tier_cfg = (tiers or {}).get(tier, {}) if tier else {}
    cur_provider = agent_cfg.get("provider") or tier_cfg.get("provider", "claude" if tier else "codex")
    if cur_provider not in MODEL_PROVIDERS:
        cur_provider = "codex"
    prov_host = top_cols[1] if tiers is not None else top_cols[0]
    with prov_host:
        provider = st.selectbox(
            "Provider",
            list(MODEL_PROVIDERS),
            index=MODEL_PROVIDERS.index(cur_provider),
            key=f"agent_{name}_provider",
        )
    if tier:
        st.caption(f"Tier **{tier}**: "
                   f"{tier_cfg.get('model', 'global model')}, "
                   f"effort {tier_cfg.get('reasoning_effort', 'global')}. "
                   "Leave blank below to inherit the tier.")
    # Overrides belong to the provider that saved them, including a custom CLI path.
    selected_cfg = agent_cfg if provider == cur_provider else {}
    model_key = f"agent_{name}_model"
    if provider != cur_provider:
        model_key += f"_{provider}"
    row2_a, row2_b = st.columns(2)
    with row2_a:
        model_value = st.text_input(
            "Model override",
            value=selected_cfg.get("model", ""),
            placeholder="Use global / tier default",
            key=model_key,
        )
    reasoning_value = None
    thinking_value = None
    thinking_budget = None
    with row2_b:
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
                    "Thinking budget",
                    min_value=-1, value=selected_cfg.get("thinking_budget"),
                    step=1, key=f"agent_{name}_thinking_budget",
                    help="Leave empty to use the global budget.",
                )

    out = {k: v for k, v in selected_cfg.items()
           if k not in ("provider", "model", "reasoning_effort",
                        "thinking_level", "thinking_budget", "tier")}
    out["provider"] = provider
    if tier:
        out["tier"] = tier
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

_EFFORTS = ("low", "medium", "high", "xhigh", "max")


def _render_tiers(tiers_cfg: dict) -> dict:
    """Model tiers that roles can reference (tier: architect / worker)."""
    out = {}
    with _SB.expander("Model tiers (strategist / architect / worker)", expanded=False):
        st.caption("Roles with a tier take its model and effort; settings on the role win. "
                   "Strongest model in strategist, then architect, then worker "
                   "(stronger models may use paid credits).")
        names = list(tiers_cfg) or ["strategist", "architect", "worker"]
        order = ("strategist", "architect", "worker")
        for name in [n for n in order if n in names] + [n for n in names if n not in order]:
            cfg = tiers_cfg.get(name, {}) or {}
            st.markdown(f"**{name}**")
            prov = cfg.get("provider", "claude")
            prov = st.selectbox("Provider", list(MODEL_PROVIDERS),
                                index=list(MODEL_PROVIDERS).index(prov) if prov in MODEL_PROVIDERS else 0,
                                key=f"tier_{name}_provider")
            model = st.text_input("Model (blank = provider default)", value=cfg.get("model", ""),
                                  key=f"tier_{name}_model")
            effort_opts = list(_EFFORTS) if prov == "claude" else list(CODEX_REASONING_LEVELS)
            cur = cfg.get("reasoning_effort", effort_opts[-1])
            effort = st.selectbox("Effort", effort_opts,
                                  index=effort_opts.index(cur) if cur in effort_opts else len(effort_opts) - 1,
                                  key=f"tier_{name}_effort")
            entry = {k: v for k, v in cfg.items() if k not in ("provider", "model", "reasoning_effort")}
            entry.update({"provider": prov, "reasoning_effort": effort})
            if model.strip():
                entry["model"] = model.strip()
            out[name] = entry
        rank = {e: i for i, e in enumerate(_EFFORTS)}
        s_, a_ = out.get("strategist"), out.get("architect")
        weaker = rank.get(s_ and s_["reasoning_effort"], 0) < rank.get(a_ and a_["reasoning_effort"], 0)
        if s_ and a_ and s_.get("model") == a_.get("model") and weaker:
            st.warning("The strategist tier is weaker than architect.")
    return out


def _render_architecture(decomp_cfg: dict, tiers: dict) -> dict:
    """Prover mode, patches, verdict, verification cascade and lemma bank."""
    out = {}
    with _SB.expander("Architecture", expanded=False):
        out["prover_mode"] = st.radio(
            "Prover mode", ["split", "single"], horizontal=True,
            index=0 if decomp_cfg.get("prover_mode", "single") == "split" else 1,
            key="arch_prover_mode",
            help="split: the architect proves the key steps, the worker the rest. "
                 "single: one prover writes the whole proof (original QED).")
        out["patch_mode"] = st.checkbox(
            "Targeted patches on REVISE_PROOF", value=bool(decomp_cfg.get("patch_mode", True)),
            key="arch_patch_mode", help="Rewrite only the steps the regulator lists as failing.")
        out["verdict_mode"] = st.radio(
            "Verdict", ["deterministic", "llm"], horizontal=True,
            index=0 if decomp_cfg.get("verdict_mode", "deterministic") == "deterministic" else 1,
            key="arch_verdict_mode", help="deterministic: read the reports in Python (no tokens).")

        st.markdown("**Execution mode (Automatic vs. Human-in-the-Loop)**")
        hc = decomp_cfg.get("hitl", {}) or {}
        cur_mode = "hitl" if str(hc.get("mode", "auto")).lower() == "hitl" else "auto"
        hitl_mode = st.radio(
            "Mode", ["auto", "hitl"], horizontal=True,
            index=0 if cur_mode == "auto" else 1,
            format_func=lambda m: "Automatic (uninterrupted)" if m == "auto" else "Human-in-the-Loop (approval gates)",
            key="arch_hitl_mode",
            help="Automatic runs end-to-end without pausing. HITL pauses cleanly at enabled gates for your approval.",
        )
        h1, h2 = st.columns(2)
        out["hitl"] = {
            **hc,
            "mode": hitl_mode,
            "pause_after_map": h1.checkbox(
                "Pause after strategy map",
                value=bool(hc.get("pause_after_map", hitl_mode == "hitl")),
                key="arch_hitl_map", disabled=(hitl_mode != "hitl"),
                help="Review candidate strategies and edit brief/guidance before planning starts.",
            ),
            "pause_after_plan": h2.checkbox(
                "Pause after plan",
                value=bool(hc.get("pause_after_plan", hitl_mode == "hitl")),
                key="arch_hitl_plan", disabled=(hitl_mode != "hitl"),
                help="Review the decomposer's step plan before launching provers.",
            ),
        }

        st.markdown("**Verification cascade**")
        vc = decomp_cfg.get("verification_cascade", {}) or {}
        enabled = st.checkbox("Cheap screening passes first", value=bool(vc.get("enabled", False)),
                              key="arch_vc_enabled",
                              help="Screens can only reject, and only for a definite defect.")
        screen_effort = st.selectbox("Screen effort", list(_EFFORTS),
                                     index=list(_EFFORTS).index(vc.get("screen_effort", "medium"))
                                     if vc.get("screen_effort", "medium") in _EFFORTS else 1,
                                     key="arch_vc_effort", disabled=not enabled)
        screen_model = st.text_input("Screen model (blank = same model)",
                                     value=vc.get("screen_model", "") or "",
                                     key="arch_vc_model", disabled=not enabled)
        esc_opts = ["(off)"] + list(tiers)
        cur_esc = vc.get("escalate_tier", "architect") or "(off)"
        escalate = st.selectbox("When a verifier cannot follow a step, re-run at tier", esc_opts,
                                index=esc_opts.index(cur_esc) if cur_esc in esc_opts else 0,
                                key="arch_vc_escalate")
        confirm_passes = st.number_input(
            "Clean detailed passes to accept", 1, 5, int(vc.get("confirm_passes", 1)), key="arch_vc_passes",
            help="Independent detailed verifications a proof must pass before it is accepted. "
                 "Each extra pass costs one full verification, only on proofs that already passed.")
        out["verification_cascade"] = {**vc, "enabled": enabled, "screen_effort": screen_effort,
                                       "screen_model": screen_model.strip(),
                                       "escalate_tier": "" if escalate == "(off)" else escalate,
                                       "confirm_passes": int(confirm_passes)}

        st.markdown("**Strategy map**")
        stc = decomp_cfg.get("strategist", {}) or {}
        st_on = st.checkbox("Strategy map before planning", value=bool(stc.get("enabled", False)),
                            key="arch_st_on",
                            help="An architect-level agent lists the distinct proof strategies; "
                                 "each attempt (REWRITE) pursues a different one.")
        c1, c2 = st.columns(2)
        out["strategist"] = {
            **stc, "enabled": st_on,
            "min_strategies": int(c1.number_input("Min strategies", 1, 50, int(stc.get("min_strategies", 6)),
                                                  key="arch_st_min", disabled=not st_on)),
            "max_strategies": int(c2.number_input("Max strategies", 1, 80, int(stc.get("max_strategies", 15)),
                                                  key="arch_st_max", disabled=not st_on)),
            "expand_when_exhausted": st.checkbox(
                "Ask for new strategies when all were tried",
                value=bool(stc.get("expand_when_exhausted", True)), key="arch_st_exp", disabled=not st_on),
        }
        c1, c2, c3 = st.columns(3)
        out["strategist"].update({
            "max_expansions": int(c1.number_input(
                "Expansions", 0, 20, int(stc.get("max_expansions", 1)), key="arch_st_mexp",
                disabled=not st_on, help="EXPAND rounds before pausing for you.")),
            "attempts_per_strategy": int(c2.number_input(
                "Attempts / strategy", 1, 10, int(stc.get("attempts_per_strategy", 2)), key="arch_st_aps",
                disabled=not st_on, help="Plan attempts while the strategy judge says VIABLE.")),
            "max_strategies_tried": int(c3.number_input(
                "Strategy budget", 0, 100, int(stc.get("max_strategies_tried", 0)), key="arch_st_budget",
                disabled=not st_on, help="Strategies to try before pausing (0 = no limit).")),
        })
        c1, c2, c3, c4 = st.columns(4)
        sel_opts = ["judge", "ranked"]
        cur_sel = stc.get("selection", "judge")
        out["strategist"].update({
            "selection": c1.selectbox(
                "Next strategy by", sel_opts, index=sel_opts.index(cur_sel) if cur_sel in sel_opts else 0,
                key="arch_st_sel", disabled=not st_on,
                format_func=lambda o: {"judge": "Learned from the judge", "ranked": "Strategist's ranking"}[o],
                help="Learned: the judge's gap level plus measures from the plan graph predict the next "
                     "attempt's verified outcome; the model learns per project (Thompson sampling)."),
            "selection_seed": c2.text_input(
                "Learn from project", value=stc.get("selection_seed", "") or "", key="arch_st_seed",
                disabled=not st_on, placeholder="another run folder…", autocomplete="off",
                help="Optional: start from what another project's selection model learned."),
            "stagnation_after": int(c3.number_input(
                "Stagnation after", 0, 20, int(stc.get("stagnation_after", 3)), key="arch_st_stag",
                disabled=not st_on, help="Attempts without progress before a reframe review (0 = never).")),
            "max_reframes": int(c4.number_input("Reframes", 0, 10, int(stc.get("max_reframes", 1)),
                                                key="arch_st_reframes", disabled=not st_on)),
        })

        st.markdown("**Parallel branches**")
        pc = decomp_cfg.get("parallel", {}) or {}
        c1, c2, c3 = st.columns(3)
        cross = pc.get("cross_pollinate_after", 2)
        cross_on = st.checkbox("Cross-pollinate verified results between strategies",
                               value=cross not in (None, "", "off"), key="arch_par_cross_on")
        out["parallel"] = {
            **pc,
            "branches": int(c1.number_input(
                "Branches", 1, 16, int(pc.get("branches", 1)), key="arch_par_n",
                help="Proof lines running at once, one strategy each (needs the strategy map). "
                     "Cost grows with the number of branches.")),
            "max_concurrent_agents": int(c2.number_input(
                "Max concurrent calls", 1, 64, int(pc.get("max_concurrent_agents", 4)), key="arch_par_c")),
            "cross_pollinate_after": int(c3.number_input(
                "After rounds", 0, 50, int(cross) if cross_on and str(cross).isdigit() else 2,
                key="arch_par_r", disabled=not cross_on,
                help="Judged attempts before a verified result from one strategy is visible to others.")
            ) if cross_on else "off",
        }

        st.markdown("**Lemma bank**")
        lb = decomp_cfg.get("lemma_bank", {}) or {}
        lb_on = st.checkbox("Enabled", value=bool(lb.get("enabled", True)), key="arch_lb_enabled")
        out["lemma_bank"] = {
            **lb,
            "enabled": lb_on,
            "hide_on_rewrite": st.checkbox("Hide strategy lemmas after a REWRITE",
                                           value=bool(lb.get("hide_on_rewrite", True)),
                                           key="arch_lb_hide", disabled=not lb_on),
            "max_adds_per_call": int(st.number_input("Max lemmas added per prover call", 0, 10,
                                                     int(lb.get("max_adds_per_call", 2)),
                                                     key="arch_lb_max", disabled=not lb_on)),
            "archive_after_failures": int(st.number_input("Archive after N failed proofs", 1, 10,
                                                          int(lb.get("archive_after_failures", 2)),
                                                          key="arch_lb_archive", disabled=not lb_on)),
        }
        lib = lb.get("librarian", {}) or {}
        c1, c2 = st.columns(2)
        out["lemma_bank"]["librarian"] = {
            **lib,
            "enabled": c1.checkbox("Librarian answers bank queries", value=bool(lib.get("enabled", True)),
                                   key="arch_lb_lib", disabled=not lb_on,
                                   help="A cheap model (models.librarian, Haiku by default) picks the "
                                        "entries relevant to an agent's question. Banks up to the size on "
                                        "the right are searched by keyword instead, at no cost. The same "
                                        "model sorts the brief before the strategist reads it."),
            "direct_max": int(c2.number_input("Keyword search up to N entries", 0, 200,
                                              int(lib.get("direct_max", 12)), key="arch_lb_direct",
                                              disabled=not lb_on)),
        }

        st.markdown("**Token economy** (no model calls)")
        ec = decomp_cfg.get("economy", {}) or {}
        out["economy"] = {
            **ec,
            "prechecks": st.checkbox(
                "Pre-checks before verification", value=bool(ec.get("prechecks", True)),
                key="arch_ec_pre", help="Reject certain defects in Python (problem not restated, "
                "placeholders, malformed citations, missing key steps) with an automatic REVISE_PROOF."),
            "incremental_screens": st.checkbox(
                "Incremental screens on patches", value=bool(ec.get("incremental_screens", True)),
                key="arch_ec_inc", help="Screens focus on changed sections and their dependents; "
                "the full confirmation still checks everything."),
            "literature_digest": st.checkbox(
                "Agents read the literature digest", value=bool(ec.get("literature_digest", True)),
                key="arch_ec_lit", help="related_work_digest.md by default, full survey on demand."),
            "same_failure_cutoff": st.checkbox(
                "Revise the plan when the same steps fail twice",
                value=bool(ec.get("same_failure_cutoff", True)), key="arch_ec_cut"),
        }
    return out


def render_config_panel(box=None, base: dict | None = None) -> dict:
    """Render the settings into ``box`` (default: the sidebar), starting from
    ``base`` (default: config.yaml), and return the full assembled config."""
    global _SB, _BASE
    _SB, _BASE = (box if box is not None else st.sidebar), base
    cfg = _init_config()

    _SB.subheader("Providers")
    claude_block = _render_claude_block(cfg.get("claude", {}))
    codex_block = _render_codex_block(cfg.get("codex", {}))
    gemini_block = _render_gemini_block(cfg.get("gemini", {}))

    # --- Tiers and architecture ---
    decomp_cfg = cfg.get("decomposition", {})
    models_cfg = decomp_cfg.get("models", {})
    tiers = _render_tiers(cfg.get("tiers", {}) or {})
    arch = _render_architecture(decomp_cfg, tiers)

    with _SB.expander("Decomposition agents", expanded=False):
        c1, c2, c3 = st.columns(3)
        max_proof_attempts = c1.number_input(
            "Max proof attempts",
            min_value=1, max_value=20,
            value=int(decomp_cfg.get("max_proof_attempts", 4)),
            key="decomp_max_proof_attempts",
            help="Maximum proof attempts per plan revision (REVISE_PROOF).",
        )
        max_revisions = c2.number_input(
            "Max plan revisions",
            min_value=1, max_value=20,
            value=int(decomp_cfg.get("max_revisions", 4)),
            key="decomp_max_revisions",
            help="Maximum plan revisions per attempt (REVISE_PLAN).",
        )
        max_decompositions = c3.number_input(
            "Max rewrites",
            min_value=1, max_value=20,
            value=int(decomp_cfg.get("max_decompositions", 4)),
            key="decomp_max_decompositions",
            help="Maximum full rewrites when the strategy map is disabled (REWRITE).",
        )
        decomp_agents = {
            name: _agent_block(name, models_cfg.get(name, {}), gemini_block, tiers)
            for name in AGENT_NAMES
        }

    # --- Pipeline (Stage 0 + Stage 2) agents ---
    pipeline_cfg = cfg.get("pipeline", {})
    with _SB.expander("Pipeline agents (Stage 0 & 2)", expanded=False):
        pipeline_agents = {
            name: _agent_block(name, pipeline_cfg.get(name, {}), gemini_block)
            for name in PIPELINE_AGENT_NAMES
        }

    # --- Standalone verifier (verify/verify.py) ---
    sv_cfg = cfg.get("standalone_verifier", {}) or {}
    with _SB.expander("Standalone verifier", expanded=False):
        standalone = {name: _agent_block(f"sv_{name}", sv_cfg.get(name, {}), gemini_block)
                      for name in sv_cfg}

    # --- Assemble final dict; preserve unknown top-level keys ---
    result: dict = copy.deepcopy(cfg) if cfg else {}
    result["claude"] = claude_block
    result["codex"] = codex_block
    result["gemini"] = gemini_block
    result["prover"] = {"mode": "decomposition"}
    result["tiers"] = tiers
    if standalone:
        result["standalone_verifier"] = standalone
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
    result["decomposition"].update(arch)

    return result

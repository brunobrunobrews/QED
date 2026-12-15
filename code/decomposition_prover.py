#!/usr/bin/env python3
"""Decomposition-based prover for the QED pipeline.

This module implements a structured proof workflow that:
1. Decomposes a problem into a proof plan (intermediate steps)
2. Single prover writes a complete proof following the plan
3. Structural verification (Phases 1-5): problem integrity, completeness, citations, subgoal tree
4. Detailed verification (Phase 6): step-by-step logical analysis
5. Regulator decides next action on failure: REVISE_PROOF, REVISE_PLAN, or REWRITE

Pipeline flow:
    Decomposer → Single Prover → Structural Verifier → Detailed Verifier
         ↑                                                    ↓
         └──────────────────── Regulator ←────────────────────┘

This is the Stage 1 prover orchestrated by pipeline.py.
"""

import asyncio
import live_branches
import agent_runner
import attempt_store
import settings
import roles
import chair_actions
import chair_control
import safe_stop
import subprojects
import glob
import json
import os
import re
import yaml
from datetime import datetime
from pathlib import Path
from typing import Any

import board
import hitl
import lemma_bank
import private_review
import knowledge
import research
import family_chair
import lightbulb
import cross_pollination as exchange
import branches
import contextvars
import ledger
import selection
import time
import prechecks
import strategies
from model_runner import (ModelRunnerError, UsageLimitError, make_claude_options, redact_config,
                          resolve_agent_provider_config)


# ---------------------------------------------------------------------------
# Configuration defaults
# ---------------------------------------------------------------------------

MATH_SKILL_PATH = Path(__file__).resolve().parents[1] / "skill" / "super_math_skill.md"
# The strategist maps routes; the proof-writing manual above pushed it into proving them.
STRATEGIST_SKILL_PATH = Path(__file__).resolve().parents[1] / "skill" / "strategist_skill.md"

# Defaults come from config.yaml (settings.defaults()); roles resolve in roles.py.


# Branch of the proof line running in this asyncio task (None: single line).
CURRENT_BRANCH: contextvars.ContextVar = contextvars.ContextVar("qed_branch", default=None)


CURRENT_STATE = private_review.CURRENT_STATE

_CALL_ROLES = (("proof_verify_structural", "structural_verifier"), ("proof_verify_detailed", "detailed_verifier"),
               ("strategy_judge", "strategy_judge"), ("strategist", "strategist"), ("decomposer", "decomposer"),
               ("key_prover", "key_prover"), ("detail_prover", "detail_prover"),
               ("single_prover", "single_prover"), ("regulator", "regulator"))
_ORCHESTRATOR_FILES = ("status.json", "status.json.ready", "status.json.lock", "STRATEGIES.md", "STATUS.md", "log.txt", "branches.json",
                       "pause.json", "continue.json", "hitl_gate.json", "hitl_approved.json", ".writing", ".key_done")


def role_of_call(call_name: str) -> str:
    return next((r for prefix, r in _CALL_ROLES if (call_name or "").startswith(prefix)), call_name or "agent")


def with_ledger(fn, out: str):
    """Wrap the model runner so every agent call is recorded in the ledger
    with the artifacts it produced (never fatal)."""
    async def call(*a, **kw):
        from model_runner import _board_handle_for_call
        started = time.time()
        state = CURRENT_STATE.get()
        actor = _board_handle_for_call(kw.get("call_name", ""))
        if actor in subprojects.READERS:
            note = subprojects.result_note(out)
            if note:
                kw["instructions"] = (kw.get("instructions") or "") + "\n" + note
        roots = ([state.get_attempt_dir()] if state else []) + [os.path.join(out, "strategies")]
        before = ledger.snapshot(roots)
        try:
            bank_before = max([0] + [int(l["id"][1:]) for l in lemma_bank.load(out)])
            board_before = board.last_id(out)
        except Exception:
            bank_before, board_before = 0, 0
        ok = False
        try:
            result = await fn(*a, **kw)
            ok = True
            return result
        finally:
            try:
                role = kw.get("agent_role_cfg") or {}
                model = " ".join(str(x) for x in (role.get("model") or role.get("provider", ""),
                                                  role.get("reasoning_effort") or "") if x)
                call_name = kw.get("call_name", "")
                files = [p for p in ledger.changed(before, ledger.snapshot(roots))
                         if os.path.basename(p) not in _ORCHESTRATOR_FILES]
                bank_new = [l["id"] for l in lemma_bank.load(out) if int(l["id"][1:]) > bank_before]
                board_new = [m["id"] for m in board.read_all(out)
                             if m["id"] > board_before and m.get("from") != "orchestrator"]
                author = agent_runner.current_activity().get("handle") or role_of_call(call_name)
                ledger.record(out, call_name, instance(author), model, files,
                              bank_new, board_new, started, ok)
            except Exception as exc:
                print(f"[DecompProver] ledger record failed: {exc}")
    return call


def instance(handle: str) -> str:
    """Per-branch identity of a role (board cursor, bank attribution)."""
    br = CURRENT_BRANCH.get()
    return f"{handle}@{br}" if br else handle


# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------

def load_prompt(prompts_dir: str, name: str, **kwargs) -> str:
    """Load a prompt template and fill placeholders via ``str.format``.

    Uses the same renderer as ``pipeline.load_prompt`` so that ``{{...}}``
    escapes in the templates (used for literal braces inside LaTeX/math
    examples) are correctly unescaped to ``{...}`` in the rendered prompt.
    """
    path = os.path.join(prompts_dir, name)
    with open(path, encoding="utf-8") as f:
        template = f.read()
    return template.format(**kwargs)


_VERDICT_WORD = re.compile(r"\b(PASS|FAIL|UNCERTAIN|UNABLE_TO_VERIFY)\b")


def parse_report_verdict(report: str) -> str | None:
    """Read a verifier report's verdict without calling a model.

    Returns "PASS" only when the last ``Overall Verdict`` line says PASS and
    every row of the report's Summary table says PASS ("PASS (no rules)"
    counts). Returns "FAIL" when the report is empty, the overall verdict is
    anything but PASS, or a summary row contradicts a PASS. Returns None when
    no overall verdict can be found. Such reports cannot pass verification.
    """
    if not report or not report.strip():
        return "FAIL"
    overall = None
    for line in report.splitlines():
        if re.search(r"overall\s+verdict", line, re.IGNORECASE):
            tail = re.split(r"overall\s+verdict", line, flags=re.IGNORECASE)[-1]
            words = _VERDICT_WORD.findall(tail.upper())
            # Skip unfilled template lines such as "[PASS/FAIL]".
            if len(set(words)) == 1:
                overall = words[0]
    if overall is None:
        return None
    if overall != "PASS":
        return "FAIL"
    # Check legacy "## Summary" phase rows AND slimmed "| Step | Verdict | ... |" tables
    # so any per-step/per-phase FAIL/UNCERTAIN/ERROR overrides a contradictory Overall PASS.
    for line in report.splitlines():
        s = line.strip()
        if not s.startswith("|") or set(s.replace("|", "").replace("-", "").replace(":", "").strip()) == set():
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 2:
            continue
        header_low = " ".join(c.lower() for c in cells[:2])
        if "step" in header_low and "verdict" in header_low:
            continue
        if "phase" in header_low and ("status" in header_low or "verdict" in header_low):
            continue
        # Legacy summary table puts verdict in last column; slimmed step table puts verdict in col 2.
        if re.search(r"\bphase\b", cells[0], re.IGNORECASE):
            words = set(_VERDICT_WORD.findall(cells[-1].upper()))
            if words and words != {"PASS"}:
                return "FAIL"
        elif re.match(r"^(?:STEP|LEMMA|CLAIM|GOAL|S)\w*$", cells[0], re.IGNORECASE):
            words = set(_VERDICT_WORD.findall(cells[1].upper()))
            if words and words != {"PASS"}:
                return "FAIL"
    return "PASS"


def agent_instructions(output_dir: str, handle: str, *extra: str | None) -> str:
    """Appended system prompt for an agent: role-specific text plus the board
    section, including the messages addressed to it since its last call."""
    parts = [e for e in extra if e]
    current = CURRENT_STATE.get()
    if (current and current.output_dir == output_dir and
            handle in ("decomposer", "key_prover", "detail_prover", "single_prover", "regulator")):
        parts.append(lightbulb.instructions(output_dir, current.attempt))
        parts.append(research.instructions(output_dir, current.branch, current.attempt))
    try:
        unread = board.unread_for(output_dir, handle, cursor=instance(handle))
        parts.append(board.agent_instructions(output_dir, handle, unread=unread))
    except Exception as exc:  # the board must never break a run
        print(f"[DecompProver] board unavailable for @{handle}: {exc}")
    return "\n\n".join(parts)


def configure_bank(output_dir: str, config: dict) -> None:
    """Settings the bank CLI reads (agents call it from Bash; search/ask are pure Python)."""
    b = settings.bank(config)
    try:
        lemma_bank.configure(
            output_dir, hide_on_rewrite=b["hide_on_rewrite"],
            exchange=exchange.enabled(config),
            cross_after=None,  # clear the legacy timer on Continue
        )
    except Exception as exc:  # the bank must never break a run
        print(f"[DecompProver] bank settings not written: {exc}")


class StrategiesExhausted(Exception):
    """The strategy budget ran out: pause and ask the user."""


class _HitlGatePause(Exception):
    """Paused at a Human-in-the-Loop approval gate before proving."""


_STRATEGY_LOCK = asyncio.Lock()   # branches assign / expand one at a time


BRIEF_FILES = "## Attached files"   # same marker as the UI (ui/app.py)
_BRIEF_PARTS = ("STRATEGIST", "PROVE_GUIDANCE", "VERIFY_RULES")


_BRIEF_HEADING_VERIFY = re.compile(
    r"^\s*(?:#{1,4}\s*)?(?:\*{1,2})?(?:verify(?:ing)?|verifiers?|verification)(?:\s*rules?)?(?:\*{1,2})?\s*:?\s*$",
    re.IGNORECASE,
)
_BRIEF_HEADING_PROVE = re.compile(
    r"^\s*(?:#{1,4}\s*)?(?:\*{1,2})?(?:prov(?:e|er|ers)\s*(?:guidance|notes|hints)?|decomposer\s*guidance|guidance)(?:\*{1,2})?\s*:?\s*$",
    re.IGNORECASE,
)
_BRIEF_HEADING_STRAT = re.compile(
    r"^\s*(?:#{1,4}\s*)?(?:\*{1,2})?(?:strategist|strategies|routes?|brief)(?:\*{1,2})?\s*:?\s*$",
    re.IGNORECASE,
)
_BRIEF_LINE_VERIFY = re.compile(
    r"^\s*(?:[-*]\s*)?(?:@verifiers?\b|(?:verify(?:\s+rule)?|verifiers?)\s*:)\s*(.+)$",
    re.IGNORECASE,
)
_BRIEF_LINE_PROVE = re.compile(
    r"^\s*(?:[-*]\s*)?(?:@(?:provers?|decomposer|regulator)\b|(?:prove(?:rs?)?|guidance)\s*:)\s*(.+)$",
    re.IGNORECASE,
)


def split_brief_deterministic(text: str) -> dict[str, str]:
    """Deterministically route explicit verifier-rule and prover-guidance blocks/lines
    out of ``strategist_brief.md`` in pure Python (0 tokens)."""
    buckets: dict[str, list[str]] = {"STRATEGIST": [], "PROVE_GUIDANCE": [], "VERIFY_RULES": []}
    section = "STRATEGIST"
    for line in (text or "").splitlines():
        if _BRIEF_HEADING_VERIFY.match(line):
            section = "VERIFY_RULES"
            continue
        if _BRIEF_HEADING_PROVE.match(line):
            section = "PROVE_GUIDANCE"
            continue
        if _BRIEF_HEADING_STRAT.match(line):
            section = "STRATEGIST"
            continue
        mv = _BRIEF_LINE_VERIFY.match(line)
        if mv:
            buckets["VERIFY_RULES"].append(mv.group(1).strip())
            continue
        mp = _BRIEF_LINE_PROVE.match(line)
        if mp:
            buckets["PROVE_GUIDANCE"].append(mp.group(1).strip())
            continue
        buckets[section].append(line)
    return {k: "\n".join(v).strip() for k, v in buckets.items()}


async def route_brief(out: str, prompts_dir: str, config: dict, decomp_logger=None, tracker=None) -> None:
    """Deterministically route explicit prover guidance and verifier rules out of
    ``strategist_brief.md`` in pure Python (0 tokens, no LLM call).

    Runs before each strategist call and does nothing unless the brief changed since it was
    last routed (``human_help/brief_routed.json``). Each routing keeps the brief as written
    in ``human_help/history/``."""
    if not settings.strategist(config)["route_brief"]:
        return
    hh = os.path.join(out, "human_help")
    brief_path = os.path.join(hh, "strategist_brief.md")
    raw = read_file(brief_path)
    marker = os.path.join(hh, "brief_routed.json")
    import hashlib
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    try:
        done = json.loads(read_file(marker) or "{}").get("sha256")
    except ValueError:
        done = None
    text, _, files = raw.partition(BRIEF_FILES)
    if not text.strip() or digest == done:
        return
    parts = split_brief_deterministic(text)
    if not parts["PROVE_GUIDANCE"] and not parts["VERIFY_RULES"]:
        write_file(marker, json.dumps({"sha256": digest}))
        return
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    write_file(os.path.join(hh, "history", f"brief_{stamp}.md"), raw)
    moved = []
    for part, fname, kind, to in (("PROVE_GUIDANCE", "additional_prove_human_help_global.md", "prove guidance",
                                   ["decomposer", "provers", "regulator"]),
                                  ("VERIFY_RULES", "additional_verify_rule_global.md", "verify rules", ["verifiers"])):
        note = parts[part]
        if not note:
            continue
        path = os.path.join(hh, fname)
        old = read_file(path)
        if old.strip():
            write_file(os.path.join(hh, "history", f"{'prove' if part == 'PROVE_GUIDANCE' else 'verify'}_{stamp}.md"), old)
        write_file(path, (old.rstrip() + "\n\n" if old.strip() else "") + note + "\n")
        moved.append(kind)
        board.post(out, "orchestrator", f"From the human's brief, routed to {kind} ({fname}):\n\n{note}",
                   to=to, type="info", parse_mentions=False)
    core = parts["STRATEGIST"]
    new = (core + ("\n\n" if core and files else "") + (BRIEF_FILES + files if files else "")).rstrip() + "\n"
    write_file(brief_path, new)
    write_file(marker, json.dumps({"sha256": hashlib.sha256(new.encode("utf-8")).hexdigest()}))
    if decomp_logger:
        decomp_logger.log("Brief routed (Python): " + (", ".join(moved) + " moved out; the rest goes to the strategist"
                          if moved else "all of it is for the strategist"))


async def run_strategist(state, mode: str, problem_file: str, related_work_file: str,
                         prompts_dir: str, config: dict, claude_opts: dict,
                         decomp_logger=None, tracker=None) -> bool:
    """Only a validated result for this round can advance the portfolio."""
    import strategist_panel
    out = state.output_dir
    await safe_stop.checkpoint()
    if not strategies.pending_round(out) and await lightbulb.before_panel(
            state, mode, config, tracker, requested=bool(chair_control.requested_round(out))):
        raise _SwitchStrategy()
    strategies.snapshot(out, mode, state.attempt)
    tag = strategies.round_tag(out, mode, state.attempt)
    if not strategies.result_file(out, tag).is_file():
        await route_brief(out, prompts_dir, config, decomp_logger, tracker)
        if mode != "MAP":
            strategies.render(out)
        await _collect_strategy_map(state, mode, tag, problem_file, related_work_file,
                                    prompts_dir, config, claude_opts, decomp_logger, tracker)

    # No model calls or stop points between publishing and committing.
    new = strategist_panel.publish_result(out, tag, config)
    smap = strategies.load_map(out)
    strategies.add_pitfalls(out, [str(x) for x in smap.get("pitfalls") or []], f"strategist {mode.lower()}")
    for r in smap.get("reopen") or [] if mode != "MAP" else []:
        if isinstance(r, dict) and r.get("id") and r.get("mechanism"):
            strategies.reopen(out, str(r["id"]), str(r["mechanism"]))
            new += 1
    strategies.render(out)
    strategies.note_run(out, mode, state.attempt, new)
    if decomp_logger:
        decomp_logger.log_agent_result("strategist", f"{mode}: {new} new strategies")
        decomp_logger.board_event(f"Strategy map ({mode}): {new} new strategies, "
                                  f"{len(strategies.ordered_untried(out))} untried.", type="info")
    return True


async def _collect_strategy_map(state, mode, tag, problem_file, related_work_file,
                                prompts_dir, config, claude_opts, decomp_logger, tracker):
    import strategist_panel
    out = state.output_dir
    scfg = settings.strategist(config)
    role_cfg = roles.agent(config, "strategist")
    panel_count = settings.count(out, "strategists", scfg["count"])
    if panel_count >= 2:
        await strategist_panel.run_panel(
            defer_publish=True,
            out=out,
            mode=mode,
            count=panel_count,
            attempt=state.attempt,
            problem_file=problem_file,
            related_work_file=related_work_file,
            prompts_dir=prompts_dir,
            config=config,
            claude_opts=claude_opts,
            role_cfg=role_cfg,
            min_strategies=scfg["min_strategies"],
            max_strategies=scfg["max_strategies"],
            run_agent_fn=agent_runner.call,
            load_prompt_fn=load_prompt,
            instructions_fn=lambda o, role: agent_instructions(o, role, read_file(STRATEGIST_SKILL_PATH)),
            claude_opts_for_role_fn=get_claude_opts_for_role,
            decomp_logger=decomp_logger,
            tracker=tracker,
        )
    else:
        choices = chair_actions.portfolio(out, config) if mode != "MAP" else {}
        draft = strategist_panel.draft_path(out, tag)
        role_cfg = roles.seat(config, 1)
        prompt = load_prompt(
            prompts_dir, "decomposition-prover/strategist.md",
            mode=mode, problem_file=problem_file, related_work_file=related_work_file,
            human_help_file=os.path.join(out, "human_help", "additional_prove_human_help_global.md"),
            brief_file=os.path.join(out, "human_help", "strategist_brief.md"),
            plan_history_file=state.get_plan_history_file(),
            strategies_file=strategies.map_file(out) if mode != "MAP" else "",
            status_file=os.path.join(out, "strategies", "STRATEGIES.md") if mode != "MAP" else "",
            bank_file=strategist_panel.review_bank(out, state.attempt, mode, config),
            output_file=draft,
            min_strategies=scfg["min_strategies"], max_strategies=scfg["max_strategies"],
        )
        prompt += await knowledge.map_event(out, config, tracker, "before-" + tag,
            dict(brief=read_file(os.path.join(out, "human_help", "strategist_brief.md")),
                 survey=read_file(related_work_file) if related_work_file else ""))
        prior = draft + ".prior"
        if not os.path.isfile(prior) and mode == "MAP" and not strategies.map_ready(out):
            prior = strategies.map_file(out)  # incremental draft from an older runner
        if os.path.isfile(prior):
            prompt += (f"\nAn earlier draft is available at `{prior}`. Resume any usable work. "
                       f"Write the complete result to `{draft}`.\n")
        if decomp_logger:
            decomp_logger.log_agent_call("strategist", f"{mode} mode", role_cfg["provider"],
                                         {"attempt": state.attempt})
            decomp_logger.update_status(state="STRATEGIZING", attempt=state.attempt,
                                         recent_activity=f"Strategist ({mode})")
        response = await agent_runner.call(
            agent_role_cfg=role_cfg, prompt=prompt + chair_actions.instructions(out, choices),
            working_dir=out, config=config,
            claude_opts=get_claude_opts_for_role(config, role_cfg) if role_cfg["provider"] == "claude" else claude_opts,
            tracker=tracker, call_name=f"strategist_1_{mode.lower()}",
            instructions=agent_instructions(out, "strategist", read_file(STRATEGIST_SKILL_PATH)),
        )
        try:
            strategist_panel.save_synthesis(out, mode, tag, response, draft, choices)
        finally:
            if decomp_logger:
                decomp_logger.save_agent_output(
                    response, os.path.join(out, "strategies", f"strategist_{mode.lower()}_response.md"))


async def run_strategy_judge(state, sid: str, attempt: int, problem_file: str, prompts_dir: str,
                             config: dict, claude_opts: dict, decomp_logger=None, tracker=None) -> dict:
    """Judge what an ended attempt means for its strategy: REFUTED, BLOCKED or
    VIABLE (UNKNOWN if the judgment cannot be read)."""
    out = state.output_dir
    out_file = strategies.judgment_file(out, attempt, sid)
    if not read_file(out_file).strip():
        att_dir = attempt_store.attempt_dir(out, attempt)
        decisions = sorted(glob.glob(os.path.join(att_dir, "revision_*", "proof_*", "regulator_decision.md")),
                           key=os.path.getmtime)
        earlier = [strategies.judgment_file(out, a, sid) for a in strategies.statuses(out)[sid]["attempts"]
                   if a < attempt]
        role_cfg = roles.agent(config, "strategy_judge")
        prompt = load_prompt(
            prompts_dir, "decomposition-prover/strategy_judge.md",
            strategy_id=sid, problem_file=problem_file, strategies_file=strategies.map_file(out),
            plan_history_file=state.get_plan_history_file(attempt), attempt_dir=att_dir,
            regulator_file=decisions[-1] if decisions else "",
            previous_judgments=", ".join(earlier), output_file=out_file)
        if decomp_logger:
            decomp_logger.log_agent_call("strategy_judge", f"judge {sid} (attempt {attempt})",
                                         role_cfg["provider"], {"attempt": attempt})
        response = await agent_runner.call(
            agent_role_cfg=role_cfg, prompt=prompt, working_dir=out, config=config,
            claude_opts=get_claude_opts_for_role(config, role_cfg) if role_cfg["provider"] == "claude" else claude_opts,
            tracker=tracker, call_name=f"strategy_judge_a{attempt}_{sid}",
            instructions=agent_instructions(out, "strategy_judge"))
        if not read_file(out_file).strip() and response:
            write_file(out_file, response)
    j = strategies.parse_judgment(read_file(out_file))
    already = strategies.judged(out, sid, attempt) is not None
    strategies.record_judgment(out, sid, attempt, j)
    strategies.add_pitfalls(out, j["pitfalls"], f"judge, attempt {attempt}")
    if not already:
        judgment_to_bank(state, sid, attempt, j)
    if decomp_logger:
        decomp_logger.log_agent_result("strategy_judge", f"{sid}: {j['verdict']}")
        decomp_logger.board_event(f"Strategy {sid} after attempt {attempt}: {j['verdict']}"
                                  + (f". Gap: {j['gap']}" if j["gap"] else ""), type="info",
                                  sender="strategy_judge")
    return j


def judgment_to_bank(state, sid: str, attempt: int, j: dict) -> None:
    """Record a failure and a provisional result under the original route."""
    out = state.output_dir
    try:
        att_dir = attempt_store.attempt_dir(out, attempt)
        rev = _find_max_numbered_dir(att_dir, "revision_") or 1
        prf = _find_max_numbered_dir(os.path.join(att_dir, f"revision_{rev}"), "proof_") or 1
        s = strategies.get(out, sid) or {}
        if j["verdict"] in ("REFUTED", "BLOCKED"):
            lemma_bank.add(out, "strategy_judge",
                           f"Failed approach ({j['verdict'].lower()}): {sid} {s.get('name', '')}: "
                           f"{s.get('core_idea', '')} Gap: {j['gap'] or 'not stated'}",
                           attempt, rev, prf, scope="general", kind="failed_approach", status="verified")
        if j["strongest"] and j["strongest"].strip().lower() not in ("none", "none.", "-"):
            lemma_bank.add(out, "strategy_judge", j["strongest"],
                           attempt, rev, prf, scope="strategy", kind="partial")
        lemma_bank.bump_round(out)
    except Exception as exc:  # the bank must never break a run
        print(f"[DecompProver] judgment not added to the bank: {exc}")


async def review_blocker(out, sid, attempt, config, claude_opts, tracker):
    """One optional Chair decision after the judge retires an attempted route."""
    if not os.environ.get("QED_HARNESS") or not subprojects.enabled(out, config):
        return
    stat = strategies.statuses(out).get(sid, {})
    step = subprojects.blocker(stat)
    if not step or any(r["strategy"] == sid and r["attempt"] == attempt
                       for r in subprojects.requests(out)):
        return
    if not subprojects.delegable_step(stat):
        judgment = stat["judgments"][-1]
        reason = judgment.get("other_gaps") or ""
        if reason.upper() in ("NONE", "UNKNOWN", ""):
            reason = "The evidence does not show that proving it would nearly finish this route."
        revisit = judgment.get("reopen_if")
        board.post(out, "orchestrator", f"Moving on from {sid} {step} without a subproject. {reason}"
                   + (f" Revisit if {revisit}" if revisit else ""),
                   to=["human", "strategist"], parse_mentions=False)
        return
    role = roles.agent(config, "strategist")
    try:
        choices = chair_actions.portfolio(out, config)
        prompt = subprojects.review_prompt(out, sid, step) + chair_actions.instructions(out, choices)
        response = await agent_runner.call(
            agent_role_cfg=role, prompt=prompt, working_dir=out, config=config,
            claude_opts=get_claude_opts_for_role(config, role) if role["provider"] == "claude" else claude_opts,
            tracker=tracker, call_name=f"strategist_subproject_a{attempt}_{sid}",
            instructions=agent_instructions(out, "strategist"))
        if chair_actions.BLOCK.search(response or ""):
            chair_actions.autonomous(out, config, choices, response)
            return
        blocks = subprojects.BLOCK.findall(response or "")
        if not blocks:
            board.post(out, "strategist", f"Moving on from {sid} {step} without a subproject. "
                       + (response or "").strip(), to=["human"], parse_mentions=False)
            return
        if len(blocks) != 1:
            raise ValueError("Only one theorem can be delegated per blocker.")
        await family_chair.delegate(out, config, tracker, json.loads(blocks[0]), expected=(sid, step))
    except (ValueError, OSError, yaml.YAMLError) as exc:
        board.post(out, "orchestrator", f"Skipped subproject for {sid} {step}. {exc}",
                   to=["human", "strategist"], parse_mentions=False)


async def review_transfers(state, config, claude_opts, tracker, scfg, budget):
    """Compare mature blocked routes before expansion. Never grant more plans."""
    out = state.output_dir
    spare = 1 if budget["limit"] is None else budget["limit"] - budget["used"] - (budget["fresh"] if budget["active"] else 0)
    if spare <= 0:
        return
    batch = strategies.transfer_candidates(out, None if budget.get("quota_only") else scfg["attempts_per_strategy"], budget["fresh"])
    if batch:
        await safe_stop.checkpoint()
        routes = {r["id"]: r for r in strategies.ranked_routes(out)}
        role = roles.agent(config, "strategist")
        prompt = exchange.review_prompt(batch, routes, lambda sid, j: strategies.full_report(out, sid, j))
        reply = await agent_runner.call(
            agent_role_cfg=role, prompt=prompt, working_dir=out,
            config=config, claude_opts=get_claude_opts_for_role(config, role)
            if role["provider"] == "claude" else claude_opts, tracker=tracker,
            call_name=f"strategist_cross_pollinate_a{state.attempt}",
            instructions="Chair review of possible transfers between independently developed routes.")
        choice = exchange.decision(reply, batch)
        with subprojects.lock(out):
            if choice and subprojects.holds(out, choice["target"]):
                choice = None
            accepted = strategies.transfer_review(out, batch, choice)
        if accepted:
            board.post(out, "strategist", f"Proposed return to {choice['target']} using "
                       f"{choice['source']}. {choice['mechanism']} First test: {choice['test']}",
                       to=["human"], type="event", parse_mentions=False)

    # A pending transfer survives Safe Stop, including a mode change to HITL.
    for sid, entry in strategies.statuses(out).items():
        t = entry.get("transfer")
        if not (t and entry.get("revisit") and entry["status"] == "viable"):
            continue
        key = f"exchange-{sid}-{entry['attempts'][-1]}"
        if hitl.should_pause(out, config, "exchange", key):
            reason = f"Return to {sid} using {t['source']}? {t['mechanism']} First test: {t['test']}"
            if not hitl.active_gate(out):
                hitl.trigger_gate(out, "exchange", key, reason, attempt=state.attempt)
            raise _HitlGatePause(reason)


async def strategy_for_attempt(state, problem_file: str, related_work_file: str, prompts_dir: str,
                               config: dict, claude_opts: dict, decomp_logger=None, tracker=None) -> str:
    """Strategy section for this attempt's decomposer (idempotent, resume-safe).

    Rotate viable strategies between independent attempts. Compare developed
    routes before expanding the map and respect the live first-pass reserve."""
    # A brief edited mid-run is sorted at the start of the next attempt (no call if unchanged).
    await route_brief(state.output_dir, prompts_dir, config, decomp_logger, tracker)
    scfg = settings.strategist(config, state.output_dir)
    if not scfg["enabled"]:
        return ""
    out = state.output_dir
    share = exchange.enabled(config)
    grant = strategies.consume_continue(out)
    if grant and decomp_logger:
        decomp_logger.log(f"User granted more strategy budget: {grant}")
    pending = strategies.interrupted_round(out, state.attempt)
    if pending or not strategies.map_ready(out):
        await run_strategist(state, pending or "MAP", problem_file, related_work_file, prompts_dir,
                             config, claude_opts, decomp_logger, tracker)
        smap_after = strategies.load_map(out)
        if smap_after.get("strategies") and hitl.should_pause(out, config, "map", "map"):
            n_st = len(smap_after["strategies"])
            hitl.trigger_gate(out, "map", "map", f"Strategy map ready ({n_st} routes). Review or approve to begin planning.",
                              attempt=state.attempt)
            raise _HitlGatePause(f"Strategy map ready ({n_st} routes)")
    if strategies.assigned(out, state.attempt) is None:
        preferred = keep = None
        prev_attempt = branches.previous(out, state.attempt)
        prev = strategies.assigned(out, prev_attempt) if prev_attempt else None
        previous = strategies.statuses(out).get(prev, {}) if prev else {}
        if previous.get("status") == "active" and previous["attempts"][-1:] == [prev_attempt]:
            j = strategies.judged(out, prev, prev_attempt) or await run_strategy_judge(
                state, prev, prev_attempt, problem_file, prompts_dir, config, claude_opts,
                decomp_logger, tracker)
            # The judge may have added a new partial even if no prover used
            # the bank. Only literal proof passages can support promotion.
            if (exchange.concrete(j.get("strongest")) and settings.bank(config)["enabled"]
                    and settings.bank(config)["independent_verify"]):
                folder = Path(attempt_store.attempt_dir(out, prev_attempt))
                docs = {str(f.relative_to(folder)): read_file(str(f)) for f in folder.glob("revision_*/proof_*/*.md")
                        if f.name in ("key_steps.md", "proof.md")}
                await private_review.salvage(state, config, tracker, attempt=prev_attempt, documents=docs)
            await knowledge.debrief(out, config, tracker, prev, prev_attempt, j)
            earlier = [a for a in strategies.statuses(out)[prev]["attempts"] if a < prev_attempt]
            r = selection.observe(out, prev, prev_attempt, earlier, j.get("level"))
            strategies.record_reward(out, prev, prev_attempt, r)
            status = strategies.settle(out, prev, prev_attempt, j["verdict"], config)
            if status is None:
                keep = prev
            else:
                decisions = sorted(glob.glob(os.path.join(attempt_store.attempt_dir(out, prev_attempt), "revision_*", "proof_*",
                    "regulator_decision.md")), key=os.path.getmtime)
                preferred = strategies.preferred_from(read_file(decisions[-1]) if decisions else "")
                if status == "blocked":
                    await review_blocker(out, prev, prev_attempt, config, claude_opts, tracker)
        # Wait outside both the selection lock and the model semaphore. A resumed
        # branch may already have recorded the judgment before it was stopped.
        resumed = prev and await subprojects.await_result(out, prev, prev_attempt, state.attempt)
        # Unproved and refuted children also release the slot. Teach the Chair
        # before it decides what to fund, including when there is no proof.
        await family_chair.brief_children(out, config, tracker, state.branch)
        if resumed:
            selection.note_choice(out, state.attempt, strategies.assigned(out, state.attempt))
            return strategies.decomposer_section(out, state.attempt, independent=True, share=share)
        await lightbulb.review_paused(state, config, tracker, prev_attempt)
        if prev and state.branch:
            gate = await research.checkpoint(state, config, tracker, previous=prev_attempt)
            if gate:
                raise _HitlGatePause(gate)
        # The judge may have been in flight when the operator selected a route.
        # Use the reserved but still empty attempt before counting any other route.
        if state.branch and await chair_actions.checkpoint(out, state.branch, config):
            raise _SwitchStrategy()
        # Do not hold the selection lock while waiting for a delegated slot.
        async with subprojects.branch_slot(out, state.branch), _STRATEGY_LOCK:
            # A sibling may have failed while we waited for the writer lock.
            if strategies.pending_round(out):
                raise RuntimeError("Unfinished strategy round. Continue to finish it before selecting a route.")
            if share:
                await review_transfers(state, config, claude_opts, tracker, scfg,
                                       strategies.plan_budget(out, config))
                if state.branch in strategies.steering(out):
                    raise _SwitchStrategy()
            has_return = any(e["status"] == "viable" for e in strategies.statuses(out).values())
            # Stagnation protocol: no progress over the last few judged attempts ->
            # the strategist reviews what failed and questions shared assumptions.
            if (keep is None and not has_return and not strategies.completed_round(out, "REFRAME", state.attempt)
                    and strategies.reframe_due(out, scfg["stagnation_after"], 0 if settings.research(config)["quota_only"] else scfg["max_reframes"])):
                if decomp_logger:
                    decomp_logger.log("Stagnation: no progress in the last "
                                      f"{scfg['stagnation_after']} attempts; strategist reframes")
                    decomp_logger.board_event(
                        f"Stagnation: the last {scfg['stagnation_after']} attempts made no progress. "
                        "@strategist is reviewing the failed routes and the assumptions they share.",
                        to=["all"], type="info")
                await run_strategist(state, "REFRAME", problem_file, related_work_file, prompts_dir,
                                     config, claude_opts, decomp_logger, tracker)
            if state.branch in strategies.steering(out):
                raise _SwitchStrategy()
            def choose():
                # EXPAND may change the map and the user may edit limits while
                # the panel works. Reserve first attempts from the new map.
                budget = strategies.plan_budget(out, config)
                if budget["limit"] is not None and budget["used"] >= budget["limit"]:
                    raise StrategiesExhausted(f"Fresh plan limit reached ({budget['limit']})")
                reserve = budget["active"] and budget["used"] + budget["fresh"] >= budget["limit"]
                limit = strategies.route_cap(out, config)
                allow_new = (not limit or (budget["active"] and budget["fresh"] > 0)
                             or len(strategies.tried(out)) < limit)
                retain = budget.get("quota_only") and research.keep_current(state, keep)
                pick = strategies.assign(out, state.attempt, preferred, keep, rotate=not retain,
                                         allowance=None if budget.get("quota_only") else settings.strategist(config, out)["attempts_per_strategy"],
                                         allow_new=allow_new, first_attempt_only=reserve and budget["fresh"] > 0)
                if pick is None and not allow_new:
                    raise StrategiesExhausted(f"{len(strategies.tried(out))} strategies tried "
                                              f"(budget {limit})")
                return pick

            pick = choose()
            expansions = sum(1 for r in strategies.runs(out) if r["mode"] == "EXPAND")
            allowed = scfg["max_expansions"] + strategies.budget(out)["extra_expansions"]
            if (pick is None and scfg["expand_when_exhausted"] and (settings.research(config)["quota_only"] or expansions < allowed)
                    and not strategies.completed_round(out, "EXPAND", state.attempt)):
                if await run_strategist(state, "EXPAND", problem_file, related_work_file, prompts_dir,
                                        config, claude_opts, decomp_logger, tracker):
                    if state.branch in strategies.steering(out):
                        raise _SwitchStrategy()
                    pick = choose()
        if pick is None:
            raise StrategiesExhausted("every strategy in the map has been tried"
                                      + (f" ({expansions} expansion round(s) used)" if expansions else ""))
        selection.note_choice(out, state.attempt, pick["id"])
        if decomp_logger:
            again = " (returning for another round)" if len(strategies.statuses(out)[pick["id"]]["attempts"]) > 1 else ""
            decomp_logger.log(f"Attempt {state.attempt} pursues strategy {pick['id']}{again}: {pick.get('name', '')}")
            decomp_logger.board_event(f"Attempt {state.attempt} pursues {pick['id']} "
                                      f"({pick.get('name', '')}){again}.", type="info")
    return strategies.decomposer_section(out, state.attempt, independent=True, share=share)


def literature_for_agents(related_work_file: str, config: dict) -> str:
    """Path agents should read for the literature: the short digest the survey
    wrote (with a pointer to the full survey), or the full survey if none."""
    if not settings.economy(config)["literature_digest"] or not related_work_file:
        return related_work_file
    digest = os.path.join(os.path.dirname(related_work_file), "related_work_digest.md")
    text = read_file(digest)
    if not text.strip():
        return related_work_file
    pointer = f"Full survey: `{related_work_file}`"
    if pointer not in text:
        write_file(digest, text.rstrip() + f"\n\n> {pointer} (open it only if this digest "
                   "is not enough for a specific step).\n")
    return digest


def repeated_failure(state) -> list[str]:
    """Plan steps that the regulator flagged in both this proof and the
    previous one (pseudo-sections excluded); empty if the failures differ."""
    if state.proof < 2:
        return []
    rev = state.get_revision_dir()
    ids = {str(s.get("id")) for s in (state.load_decomposition() or {}).get("steps", [])
           if isinstance(s, dict)}
    cur = parse_failing_steps(read_file(os.path.join(rev, f"proof_{state.proof}", "regulator_decision.md")))
    prev = parse_failing_steps(read_file(os.path.join(rev, f"proof_{state.proof - 1}", "regulator_decision.md")))
    cur, prev = set(cur or []) & ids, set(prev or []) & ids
    return sorted(cur) if cur and cur == prev else []


def incremental_section(state, config: dict, proof_file: str) -> str:
    """Screening hint for a targeted revision: which sections changed since
    the previous proof and which steps depend on them. Empty when the proof
    is new or mostly rewritten (then the screens verify everything)."""
    if not settings.economy(config)["incremental_screens"]:
        return ""
    prev_dir = _previous_proof_dir(state)
    prev_proof = read_file(os.path.join(prev_dir, "proof.md")) if prev_dir else ""
    new_proof = read_file(proof_file)
    if not prev_proof or not new_proof:
        return ""
    changed = prechecks.changed_sections(prev_proof, new_proof)
    total = len(prechecks.sections(new_proof))
    if not changed or len(changed) > max(2, int(total * 0.6)):
        return ""
    deps = prechecks.dependents(state.load_decomposition() or {}, changed)
    report = _previous_verification_file(prev_dir)
    return (
        "## Incremental screening\n\n"
        f"This proof is a targeted revision of the previous attempt (`{os.path.join(prev_dir, 'proof.md')}`). "
        f"Sections changed: {', '.join(changed)}. Steps that depend on them: {', '.join(deps) or 'none'}. "
        + (f"The previous attempt's verification report is `{report}`. " if report else "")
        + "Concentrate on the changed sections, their dependents, the GOAL assembly and anything "
        "the previous report flagged; you may skim unchanged sections. A full, independent "
        "verification of the whole proof follows if you find no definite defect."
    )


def bank_after_verdict(state, config: dict, proof_file: str, passed: bool, decomp_logger=None) -> None:
    """Lemma-bank bookkeeping once a proof's fate is known (idempotent, so it is
    also safe on resume): apply the detailed verifier's lemma judgments and
    record which bank lemmas the proof cited."""
    b = settings.bank(config)
    if not b["enabled"]:
        return
    try:
        tag = lemma_bank.proof_tag(state.attempt, state.revision, state.proof)
        report = read_file(os.path.join(os.path.dirname(proof_file), "detailed_verification.md"))
        lemma_bank.apply_judgments(state.output_dir, report, tag)
        archived = lemma_bank.record_outcome(state.output_dir, read_file(proof_file), tag,
                                             passed=passed,
                                             archive_after_failures=b["archive_after_failures"])
        if archived and decomp_logger:
            decomp_logger.board_event(f"Lemma bank: archived {', '.join(archived)} "
                                      "(cited only by failed proofs)", type="info")
    except Exception as exc:  # the bank must never break a run
        print(f"[DecompProver] lemma bank bookkeeping failed: {exc}")


def bank_prompt(state, config: dict, handle: str, can_search: bool = True,
                can_add: bool = True) -> str:
    """Lemma-bank section for an agent's system prompt ("" when nothing to say)."""
    b = settings.bank(config)
    if not b["enabled"]:
        return ""
    try:
        return lemma_bank.prover_section(
            state.output_dir, instance(handle), state.attempt, state.revision, state.proof,
            can_search=can_search, can_add=can_add, max_adds=b["max_adds_per_call"],
            hide_on_rewrite=b["hide_on_rewrite"])
    except Exception as exc:  # the bank must never break a run
        print(f"[DecompProver] lemma bank unavailable for @{handle}: {exc}")
        return ""


def read_file(path: str) -> str:
    """Read file contents, return empty string if not found."""
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return ""


def write_file(path: str, content: str) -> None:
    """Write content to file, creating directories as needed."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def parse_decomposition(yaml_content: str) -> dict:
    """Parse decomposition YAML from agent response.

    Extracts the YAML block from markdown code fences if present.
    """
    # Try to extract YAML from code block
    if "```yaml" in yaml_content:
        start = yaml_content.find("```yaml") + 7
        end = yaml_content.find("```", start)
        yaml_content = yaml_content[start:end].strip()
    elif "```" in yaml_content:
        start = yaml_content.find("```") + 3
        end = yaml_content.find("```", start)
        yaml_content = yaml_content[start:end].strip()

    parsed = yaml.safe_load(yaml_content)
    if not isinstance(parsed, dict) or not isinstance(parsed.get("steps"), list) or not parsed["steps"]:
        raise ValueError(
            f"Parsed decomposition must be a YAML mapping with a non-empty 'steps' list (got {type(parsed).__name__})"
        )
    return parsed


def parse_verdict(response: str) -> str:
    """Extract PASS or FAIL from verifier response.

    NOTE: This function is currently unused. The main orchestration loop uses
    reports_pass() instead. Kept for potential
    future use or alternative parsing needs.
    """
    response_upper = response.upper()
    # Look for verdict in markdown header
    if "### VERDICT: PASS" in response_upper or "**VERDICT**: PASS" in response_upper:
        return "PASS"
    if "### VERDICT: FAIL" in response_upper or "**VERDICT**: FAIL" in response_upper:
        return "FAIL"
    # Look for standalone PASS/FAIL
    if "VERDICT: PASS" in response_upper:
        return "PASS"
    if "VERDICT: FAIL" in response_upper:
        return "FAIL"
    # Default to FAIL if unclear
    return "FAIL"


# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

class DecompositionLogger:
    """Logger for decomposition prover that writes structured logs."""

    def __init__(self, output_dir: str, branch: str | None = None):
        self.output_dir = output_dir
        self.branch = branch
        self.prefix = f"[{branch}] " if branch else ""
        self.decomp_dir = os.path.join(output_dir, "decomposition")
        os.makedirs(self.decomp_dir, exist_ok=True)

        # Main status and timeline log (top-level, not per-attempt)
        self.status_file = os.path.join(self.decomp_dir, "STATUS.md")
        self.main_log_file = os.path.join(self.decomp_dir, "log.txt")

        # Initialize status. A restart keeps the recorded attempt until resume
        # detection reports the real one; a fresh run starts from attempt 1.
        self.update_status(state="STARTING", recent_activity="")

    def _timestamp(self) -> str:
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def update_status(
        self,
        state: str = None,
        attempt: int = None,
        revision: int = None,
        proof: int = None,
        recent_activity: str = None,
    ) -> None:
        """Update the line's status record (unset fields keep their value)."""
        attempt_store.set_status(self.output_dir, state=state, attempt=attempt, revision=revision,
                                 proof=proof, recent_activity=recent_activity)

    def log(self, message: str, agent: str = None) -> None:
        """Log a message to the main timeline log."""
        timestamp = self._timestamp()
        log_line = f"[{timestamp}] {self.prefix}{message}\n"

        # Write to main log
        with open(self.main_log_file, "a", encoding="utf-8") as f:
            f.write(log_line)

        # Print to console
        print(f"[DecompProver] {message}")

    def log_agent_call(
        self,
        agent: str,
        action: str,
        model: str,
        details: dict = None,
    ) -> None:
        """Log an agent call with details."""
        details_str = ""
        if details:
            details_str = " | " + " | ".join(f"{k}={v}" for k, v in details.items())
        message = f"[{agent.upper()}] {action} (model={model}){details_str}"
        self.log(message)
        self.board_event(f"▶ @{agent}: {action}{details_str}")

    def log_agent_result(
        self,
        agent: str,
        result: str,
        elapsed: float = None,
        tokens_in: int = None,
        tokens_out: int = None,
    ) -> None:
        """Log an agent result."""
        parts = [f"[{agent.upper()}] Result: {result}"]
        if elapsed is not None:
            parts.append(f"elapsed={elapsed:.1f}s")
        if tokens_in is not None:
            parts.append(f"tokens_in={tokens_in}")
        if tokens_out is not None:
            parts.append(f"tokens_out={tokens_out}")
        self.log(" | ".join(parts))
        self.board_event(f"✔ @{agent}: {result}")

    def board_event(self, text: str, to=None, type: str = "event", refs=None, sender="orchestrator") -> None:
        """Post a Harness message (or one on behalf of ``sender``) on the shared agent board (never fatal)."""
        try:
            board.post(self.output_dir, sender, self.prefix + text, to=to, type=type, refs=refs,
                       parse_mentions=(type != "event"))
        except Exception as exc:  # the board must never break a run
            print(f"[DecompProver] board post failed: {exc}")

    def save_agent_output(
        self,
        output: str,
        path: str,
    ) -> None:
        """Save raw LLM response to a structured path."""
        write_file(path, output)


def parse_regulator_decision(response: str) -> str:
    """Extract decision from regulator response.

    Returns one of: REVISE_PROOF, REVISE_PLAN, REWRITE, GIVE_UP
    """
    m = re.search(
        r"(?:^|\n)\s*(?:#{1,4}\s*)?(?:\*{1,2})?DECISION(?:\*{1,2})?\s*:\s*(?:\*{1,2})?(REVISE_PROOF|REVISE_PLAN|REWRITE|GIVE_UP|REVISE)\b",
        response or "",
        re.IGNORECASE,
    )
    if m:
        dec = m.group(1).upper()
        return "REVISE_PROOF" if dec == "REVISE" else dec
    # Fallback substring check
    response_upper = (response or "").upper()
    for decision in ("GIVE_UP", "REVISE_PLAN", "REWRITE", "REVISE_PROOF"):
        if f"DECISION: {decision}" in response_upper:
            return decision
    return "REVISE_PROOF"


# Appended to the regulator's system prompt: localize failures so the next
# proof attempt can be a targeted patch instead of a full rewrite.
REGULATOR_EXTRA = """## Localizing the failure (required)

Besides your decision, write one line exactly of the form

    Failing steps: STEP_ID, STEP_ID

listing the decomposition step IDs whose proof text must change, or
`Failing steps: UNKNOWN` if the failure cannot be localized to specific steps.
Include a key step if the failure involves it. With REVISE_PROOF, only the
listed steps are rewritten; everything else is kept verbatim.

If the input is an escalation from a prover (verification phase
"escalation"), judge its evidence. An escalation with a counterexample or a
precise obstruction usually calls for REVISE_PLAN or REWRITE; an unsupported
one (the step is merely hard) calls for REVISE_PROOF, and you should say why.

Phase "integrity" means the detail prover altered the architect's key-step
blocks. The key steps themselves are not at fault: choose REVISE_PROOF and
list only the non-key steps whose sections must change (or UNKNOWN).

Phase "outcome" means the prover reported a counterexample or an incomplete
attempt (a `## Outcome` section) instead of a proof. Judge whether the
reported gap is real and which steps it affects.
"""


def parse_failing_steps(text: str) -> list[str] | None:
    """Step IDs from the regulator's ``Failing steps:`` line; None if unknown."""
    matches = re.findall(r"failing\s+steps\s*:\s*(.+)", text or "", re.IGNORECASE)
    if not matches:
        return None
    ids = [t.strip(" `*.") for t in re.split(r"[,\s]+", matches[-1]) if t.strip(" `*.")]
    if not ids or ids[0].upper() in ("UNKNOWN", "NONE", "N/A", "ALL"):
        return None
    return ids


_KEY_BLOCK = re.compile(r"<key-original-step\b[^>]*>(.*?)</key-original-step>", re.DOTALL)


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def check_key_step_integrity(key_steps_text: str, proof_text: str) -> list[str]:
    """Return the key-step blocks (shortened) missing verbatim from the proof.

    The architect's ``<key-original-step>`` blocks must appear in the worker's
    final proof unchanged (whitespace aside). This costs no tokens.
    """
    proof_norm = _normalize(proof_text)
    missing = []
    for block in _KEY_BLOCK.findall(key_steps_text or ""):
        norm = _normalize(block)
        if norm and norm not in proof_norm:
            missing.append(norm[:160] + ("..." if len(norm) > 160 else ""))
    return missing


# ---------------------------------------------------------------------------
# Decomposition state management
# ---------------------------------------------------------------------------

class DecompositionState:
    """Tracks the state of a decomposition-based proof attempt.

    Three-level hierarchy:
    - attempt: Complete decomposition strategy (REWRITE creates new attempt)
    - revision: Version of the decomposition within an attempt (REVISE_PLAN creates new revision)
    - proof: Proof attempt for a given decomposition (REVISE_PROOF creates new proof)

    Directory structure:
        attempt_1/
          revision_1/
            decomposition.yaml
            proof_1/
              proof.md, verification reports, regulator_decision.md
            proof_2/
              ...
          revision_2/
            decomposition.yaml  (revised plan)
            proof_1/
              ...
        attempt_2/  (new strategy)
          ...
    """

    def __init__(self, output_dir: str, branch: str | None = None):
        self.output_dir = output_dir
        self.branch = branch
        self.decomp_dir = os.path.join(output_dir, "decomposition")
        self.attempt = 1
        self.revision = 1
        self.proof = 1
        self.decomposition = None
        self.attempt_history = []  # list of failure info for rewrites

    def get_attempt_dir(self) -> str:
        """Get directory for current decomposition attempt."""
        return attempt_store.attempt_dir(self.output_dir, self.attempt)

    def get_revision_dir(self) -> str:
        """Get directory for current revision within attempt."""
        return os.path.join(self.get_attempt_dir(), f"revision_{self.revision}")

    def get_proof_dir(self) -> str:
        """Get directory for current proof attempt."""
        return os.path.join(self.get_revision_dir(), f"proof_{self.proof}")

    def get_plan_history_file(self, attempt=None) -> str:
        """Keep a route's history when it moves branches. Never use a model
        supplied strategy label as part of a filesystem path."""
        routes = strategies.assignments(self.output_dir)
        sid = routes.get(str(self.attempt if attempt is None else attempt))
        if sid:
            first = min(int(a) for a, route in routes.items() if route == sid)
            return os.path.join(self.decomp_dir, f"plan_history_route_a{first}.md")
        name = f"plan_history_{self.branch}.md" if self.branch else "plan_history.md"
        return os.path.join(self.decomp_dir, name)

    def ensure_plan_history(self) -> None:
        """Create plan_history.md with a brief preamble if it does not exist yet.

        The file is appended to by the regulator on REVISE_PLAN / REWRITE
        decisions; the decomposer reads it before proposing a new plan.
        """
        path = self.get_plan_history_file()
        if os.path.exists(path):
            return
        os.makedirs(self.decomp_dir, exist_ok=True)
        preamble = (
            "# Plan History\n\n"
            "Curated record of abandoned / revised decomposition plans. The "
            "**regulator** is the only agent permitted to append to this file, "
            "and it does so when its decision is REVISE_PLAN or REWRITE. The "
            "**decomposer** must read this file before producing a new plan.\n\n"
            "Format: each entry is a level-2 section identifying the attempt / "
            "revision, the strategy in one sentence, the key step statements "
            "verbatim, the regulator's diagnosis of why the plan failed, what "
            "NOT to try again, and what (if anything) might still be reused.\n\n"
            "Only consult prior plans belonging to your assigned strategy.\n\n"
            "---\n"
        )
        with open(path, "w", encoding="utf-8") as f:
            f.write(preamble)

    def save_decomposition(self, decomposition: dict) -> None:
        """Save decomposition to the current revision directory.

        Each revision has one decomposition.yaml that applies to all proofs within it.
        """
        if not isinstance(decomposition, dict) or not isinstance(decomposition.get("steps"), list) or not decomposition["steps"]:
            raise ValueError(f"Refusing to save invalid decomposition ({type(decomposition).__name__})")
        self.decomposition = decomposition
        revision_dir = self.get_revision_dir()
        os.makedirs(revision_dir, exist_ok=True)
        path = os.path.join(revision_dir, "decomposition.yaml")
        write_file(path, yaml.dump(decomposition, default_flow_style=False))

    def load_decomposition(self) -> dict | None:
        """Load decomposition from the current revision directory."""
        path = os.path.join(self.get_revision_dir(), "decomposition.yaml")
        content = read_file(path)
        if content:
            parsed = yaml.safe_load(content)
            if isinstance(parsed, dict) and isinstance(parsed.get("steps"), list) and parsed["steps"]:
                self.decomposition = parsed
                return self.decomposition
            self.decomposition = None
            return None
        return None

    def save_proof(self, proof: str) -> None:
        """Save proof to the current proof attempt directory."""
        proof_dir = self.get_proof_dir()
        os.makedirs(proof_dir, exist_ok=True)
        write_file(os.path.join(proof_dir, "proof.md"), proof)
        # Also save to top-level output for final result (parallel branches:
        # only the accepted proof is written there, by the coordinator)
        if not self.branch:
            write_file(os.path.join(self.output_dir, "proof.md"), proof)

    def save_regulator_decision(self, decision: str, response: str) -> None:
        """Save regulator decision."""
        path = os.path.join(self.get_proof_dir(), "regulator_decision.md")
        write_file(path, response)

    def new_proof(self) -> None:
        """Start a new proof attempt with the same decomposition (REVISE_PROOF)."""
        self.proof += 1
        os.makedirs(self.get_proof_dir(), exist_ok=True)

    def new_revision(self) -> None:
        """Start a new revision of the decomposition (REVISE_PLAN)."""
        self.revision += 1
        self.proof = 1
        os.makedirs(self.get_revision_dir(), exist_ok=True)
        os.makedirs(self.get_proof_dir(), exist_ok=True)

    def new_attempt(self) -> None:
        """Start a completely new decomposition attempt (REWRITE)."""
        # Save failure history
        if self.decomposition:
            self.attempt_history.append({
                "attempt": self.attempt,
                "revisions": self.revision,
                "proofs": self.proof,
                "decomposition": self.decomposition,
            })
        # Reset for new attempt (a branch takes the next global attempt number)
        self.attempt = branches.allocate(self.output_dir, self.branch) if self.branch else self.attempt + 1
        self.revision = 1
        self.proof = 1
        self.decomposition = None
        os.makedirs(self.get_attempt_dir(), exist_ok=True)
        os.makedirs(self.get_revision_dir(), exist_ok=True)
        os.makedirs(self.get_proof_dir(), exist_ok=True)

    def get_failure_history(self) -> str:
        """Get formatted failure history for rewrite mode."""
        if not self.attempt_history:
            return "No previous attempts."

        lines = ["# Previous Attempt Failures\n"]
        for hist in self.attempt_history:
            lines.append(f"## Attempt {hist['attempt']}\n")
            lines.append(f"Revisions tried: {hist['revisions']}\n")
            lines.append(f"Proofs in last revision: {hist['proofs']}\n")
            lines.append("\n")
        return "".join(lines)

    def get_revision_summary(self) -> str:
        """Get summary of proof attempts in current revision for regulator."""
        lines = []
        for i in range(1, self.proof):
            proof_dir = os.path.join(self.get_revision_dir(), f"proof_{i}")
            reg_decision = read_file(os.path.join(proof_dir, "regulator_decision.md"))
            if reg_decision:
                lines.append(f"## Proof Attempt {i}\n")
                lines.append(f"Regulator decision:\n{reg_decision[:500]}...\n\n")
        return "".join(lines) if lines else "This is the first proof attempt for this revision."

    def get_full_attempt_history(self) -> str:
        """Get comprehensive history of all attempts for FINAL mode failure analysis."""
        lines = ["# Complete Attempt History\n\n"]

        # Include saved history from previous attempts
        for hist in self.attempt_history:
            lines.append(f"## Attempt {hist['attempt']}\n")
            lines.append(f"- Total revisions: {hist['revisions']}\n")
            lines.append(f"- Proofs in last revision: {hist['proofs']}\n\n")

        # Include current attempt details
        lines.append(f"## Attempt {self.attempt} (current)\n")
        lines.append(f"- Total revisions: {self.revision}\n")
        lines.append(f"- Proofs in current revision: {self.proof}\n\n")

        # Scan all proof directories for verification reports and decisions
        lines.append("### Detailed Proof History\n\n")
        for a in range(1, self.attempt + 1):
            attempt_dir = os.path.join(self.decomp_dir, f"attempt_{a}")
            if not os.path.isdir(attempt_dir):
                continue
            max_rev = self.revision if a == self.attempt else _find_max_numbered_dir(attempt_dir, "revision_")
            for r in range(1, max_rev + 1):
                revision_dir = os.path.join(attempt_dir, f"revision_{r}")
                if not os.path.isdir(revision_dir):
                    continue
                max_proof = self.proof if (a == self.attempt and r == self.revision) else _find_max_numbered_dir(revision_dir, "proof_")
                for p in range(1, max_proof + 1):
                    proof_dir = os.path.join(revision_dir, f"proof_{p}")
                    lines.append(f"#### Attempt {a}, Revision {r}, Proof {p}\n")

                    # Check verification results
                    structural = read_file(os.path.join(proof_dir, "structural_verification.md"))
                    detailed = read_file(os.path.join(proof_dir, "detailed_verification.md"))
                    decision = read_file(os.path.join(proof_dir, "regulator_decision.md"))

                    if structural:
                        # Extract verdict summary (first few lines)
                        verdict_lines = structural.split('\n')[:5]
                        lines.append(f"Structural verification:\n```\n{chr(10).join(verdict_lines)}...\n```\n")
                    if detailed:
                        verdict_lines = detailed.split('\n')[:5]
                        lines.append(f"Detailed verification:\n```\n{chr(10).join(verdict_lines)}...\n```\n")
                    if decision:
                        lines.append(f"Regulator decision:\n```\n{decision[:300]}...\n```\n")
                    lines.append("\n")

        return "".join(lines)


# ---------------------------------------------------------------------------
# Resume detection
# ---------------------------------------------------------------------------

def _file_nonempty(path: str) -> bool:
    """Check if a file exists and is non-empty."""
    return os.path.isfile(path) and os.path.getsize(path) > 0


def _find_max_numbered_dir(parent_dir: str, prefix: str) -> int:
    """Find the highest numbered subdirectory with given prefix."""
    if not os.path.isdir(parent_dir):
        return 0
    nums = []
    for name in os.listdir(parent_dir):
        if name.startswith(prefix):
            try:
                nums.append(int(name.split("_", 1)[1]))
            except (ValueError, IndexError):
                continue
    return max(nums) if nums else 0


def detect_decomposition_resume(output_dir: str, attempt: int | None = None) -> dict:
    """Scan the output directory for decomposition progress from a previous run.

    Three-level hierarchy:
    - attempt_N/           (REWRITE creates new attempt)
      - revision_M/        (REVISE_PLAN creates new revision)
        - decomposition.yaml
        - proof_K/         (REVISE_PROOF creates new proof)
          - proof.md
          - structural_verification.md
          - detailed_verification.md
          - regulator_decision.md

    Returns a dict with resume information:
        {
            "has_progress": bool,
            "attempt": int,
            "revision": int,
            "proof": int,
            "decomposition": dict|None,
            "resume_point": str,        # "fresh", "decompose", "prove",
                                        # "verify_structural", "verify_detailed",
                                        # "regulator", "done"
            "attempt_history": list,
        }
    """
    decomp_dir = os.path.join(output_dir, "decomposition")
    result = {
        "has_progress": False,
        "attempt": 1,
        "revision": 1,
        "proof": 1,
        "decomposition": None,
        "resume_point": "fresh",
        "attempt_history": [],
    }

    if not os.path.isdir(decomp_dir):
        return result

    # Find the highest attempt directory
    latest_attempt = attempt if attempt is not None else _find_max_numbered_dir(decomp_dir, "attempt_")
    if latest_attempt == 0:
        return result

    # Build attempt history from previous (failed) attempts
    attempt_history = []
    br = branches.branch_of(output_dir, latest_attempt) if attempt is not None else None
    prior = [x for x in branches.attempts_of(output_dir, br) if x < latest_attempt] if br         else range(1, latest_attempt)   # a branch only learns from its own attempts
    for att_num in prior:
        att_dir = os.path.join(decomp_dir, f"attempt_{att_num}")
        last_rev = _find_max_numbered_dir(att_dir, "revision_")
        if last_rev > 0:
            rev_dir = os.path.join(att_dir, f"revision_{last_rev}")
            decomp_path = os.path.join(rev_dir, "decomposition.yaml")
            decomp_content = read_file(decomp_path)
            if decomp_content:
                last_proof = _find_max_numbered_dir(rev_dir, "proof_")
                try:
                    decomp = yaml.safe_load(decomp_content)
                except yaml.YAMLError:
                    decomp = None  # Skip invalid YAML in history
                attempt_history.append({
                    "attempt": att_num,
                    "revisions": last_rev,
                    "proofs": last_proof,
                    "decomposition": decomp,
                })

    result["attempt_history"] = attempt_history
    result["attempt"] = latest_attempt

    # Analyze the latest attempt
    att_dir = os.path.join(decomp_dir, f"attempt_{latest_attempt}")
    latest_revision = _find_max_numbered_dir(att_dir, "revision_")

    if latest_revision == 0:
        # No revision directories yet - need to start fresh decomposition
        result["has_progress"] = len(attempt_history) > 0
        result["resume_point"] = "decompose"
        return result

    result["revision"] = latest_revision
    rev_dir = os.path.join(att_dir, f"revision_{latest_revision}")

    # Check if decomposition exists in this revision
    decomp_path = os.path.join(rev_dir, "decomposition.yaml")
    decomp_content = read_file(decomp_path)
    if not decomp_content:
        # Revision directory exists but no decomposition - need decomposition
        result["has_progress"] = len(attempt_history) > 0 or latest_revision > 1
        # If revision > 1, we're in the middle of a REVISE operation
        # If revision == 1, we're starting fresh (CREATE or REWRITE)
        if latest_revision > 1:
            result["resume_point"] = "decompose_revise"
        else:
            result["resume_point"] = "decompose"
        return result

    try:
        decomposition = yaml.safe_load(decomp_content)
    except yaml.YAMLError:
        # Invalid YAML in current decomposition - need to re-decompose
        result["has_progress"] = len(attempt_history) > 0 or latest_revision > 1
        result["resume_point"] = "decompose" if latest_revision == 1 else "decompose_revise"
        return result
    result["decomposition"] = decomposition
    result["has_progress"] = True

    # Find the latest proof attempt
    latest_proof = _find_max_numbered_dir(rev_dir, "proof_")
    if latest_proof == 0:
        # No proof directories yet - need to start proving
        result["resume_point"] = "prove"
        return result

    result["proof"] = latest_proof
    proof_dir = os.path.join(rev_dir, f"proof_{latest_proof}")

    # Proof writing was interrupted (the marker is removed only once the
    # writers finished and a blocked proof, if any, was recorded). proof.md may
    # exist but be a patch-mode copy of the previous, already failed proof.
    if os.path.exists(os.path.join(proof_dir, WRITING_MARKER)):
        result["resume_point"] = "prove"
        return result

    # Check verification status
    detailed_path = os.path.join(proof_dir, "detailed_verification.md")
    structural_path = os.path.join(proof_dir, "structural_verification.md")
    proof_path = os.path.join(proof_dir, "proof.md")
    regulator_path = os.path.join(proof_dir, "regulator_decision.md")

    def _apply_reg_resume(reg_path: str) -> dict:
        dec = parse_regulator_decision(read_file(reg_path))
        if dec == "GIVE_UP":
            result["resume_point"] = "give_up"
        elif dec == "REWRITE":
            result["attempt"] = latest_attempt + 1
            result["revision"] = 1
            result["proof"] = 1
            result["resume_point"] = "decompose"
        elif dec == "REVISE_PLAN":
            result["revision"] = latest_revision + 1
            result["proof"] = 1
            result["resume_point"] = "decompose_revise"
        else:
            result["proof"] = latest_proof + 1
            result["resume_point"] = "prove"
        return result

    # Check if detailed verification (and any extra confirmation passes) exist and passed
    if _file_nonempty(detailed_path):
        content = read_file(detailed_path)
        confirm_files = sorted(
            os.path.join(proof_dir, fn)
            for fn in os.listdir(proof_dir)
            if fn.startswith("detailed_verification_confirm_") and fn.endswith(".md")
        )
        all_passed = parse_report_verdict(content) == "PASS" and all(
            parse_report_verdict(read_file(cf)) == "PASS" for cf in confirm_files if _file_nonempty(cf)
        )
        if all_passed:
            result["resume_point"] = "done"
            return result
        if _file_nonempty(regulator_path):
            return _apply_reg_resume(regulator_path)
        result["resume_point"] = "regulator"
        return result

    # Check if structural verification exists
    if _file_nonempty(structural_path):
        content = read_file(structural_path)
        if parse_report_verdict(content) == "PASS":
            # Structural passed, need detailed
            result["resume_point"] = "verify_detailed"
            return result
        if _file_nonempty(regulator_path):
            return _apply_reg_resume(regulator_path)
        result["resume_point"] = "regulator"
        return result

    # Check if proof exists
    if _file_nonempty(proof_path):
        result["resume_point"] = "verify_structural"
        return result

    # Have decomposition but no proof yet
    result["resume_point"] = "prove"
    return result


# ---------------------------------------------------------------------------
# Helper to get model for an agent
# ---------------------------------------------------------------------------

def get_agent_provider(role_cfg: dict) -> str:
    """Convenience: extract the provider string from a role config dict."""
    return role_cfg["provider"]


def get_claude_opts_for_role(config: dict, role_cfg: dict) -> dict:
    """Build claude_opts for a per-agent role config when the provider is Claude.

    Returns the standard claude_opts dict ({cli_path, model, env}). The
    agent-level ``model`` override (if any) takes precedence over the global
    ``claude.{subscription|api_key|bedrock}.model`` value.

    For non-Claude providers, returns an empty dict — the codex/gemini runners
    read their config directly from the (already-merged) provider section.
    """
    provider, section = resolve_agent_provider_config(config, role_cfg)
    return make_claude_options(section) if provider == "claude" else {}


# ---------------------------------------------------------------------------
# Agent runners
# ---------------------------------------------------------------------------

async def run_decomposer(
    state: DecompositionState,
    problem_file: str,
    related_work_file: str,
    prompts_dir: str,
    config: dict,
    claude_opts: dict,
    mode: str = "CREATE",
    verification_feedback: str = "",
    regulator_guidance: str = "",
    decomp_logger: DecompositionLogger = None,
    tracker=None,
) -> dict:
    """Run the decomposer agent to create/revise/rewrite a decomposition.

    Args:
        mode: "CREATE" for fresh decomposition, "REVISE" to modify plan based on
              verification feedback, "REWRITE" for completely new strategy.
        verification_feedback: Combined verification report (for REVISE mode).
        regulator_guidance: Regulator's suggestions for the decomposer (for REVISE/REWRITE).
    """

    try:
        strategy_section = await strategy_for_attempt(
            state, problem_file, related_work_file, prompts_dir, config, claude_opts, decomp_logger, tracker)
    except StrategiesExhausted:
        strategy_section = ""   # the main loop pauses before reaching here
    role_cfg = roles.agent(config, "decomposer")
    model_provider = role_cfg["provider"]

    state.ensure_plan_history()
    if mode == "REWRITE" and strategy_section:
        previous = branches.previous(state.output_dir, state.attempt)
        sid = strategies.assigned(state.output_dir, state.attempt)
        if not previous or strategies.assigned(state.output_dir, previous) != sid:
            regulator_guidance = ""
        if len(strategies.statuses(state.output_dir)[sid]["attempts"]) == 1:
            mode = "CREATE"

    # Resolve previous-revision paths for REVISE mode. In CREATE / REWRITE
    # these are empty — the decomposer prompt's Input Files section renders
    # those slots as empty strings.
    prev_proof_file = ""
    if mode == "REVISE":
        prev_rev_num = state.revision - 1
        prev_rev_dir = os.path.join(state.get_attempt_dir(), f"revision_{prev_rev_num}")
        last_proof = _find_max_numbered_dir(prev_rev_dir, "proof_")
        prev_proof_file = (
            os.path.join(prev_rev_dir, f"proof_{last_proof}", "proof.md")
            if last_proof > 0 else ""
        )

    # Resolve human help file from output_dir (run.sh copies the global files
    # there, and the UI edits them in-place).
    human_help_file = os.path.join(state.output_dir, "human_help", "additional_prove_human_help_global.md")

    # Ensure revision directory exists for output
    revision_dir = state.get_revision_dir()
    os.makedirs(revision_dir, exist_ok=True)
    decomposition_output_file = os.path.join(revision_dir, "decomposition.yaml")

    # For REVISE mode, point to previous revision's decomposition
    prev_rev_num = state.revision - 1 if mode == "REVISE" else state.revision
    prev_decomp_file = os.path.join(state.get_attempt_dir(), f"revision_{prev_rev_num}", "decomposition.yaml")

    prompt = load_prompt(
        prompts_dir,
        "decomposition-prover/decomposition.md",
        mode=mode,
        problem_file=problem_file,
        related_work_file=related_work_file,
        problem_id=os.path.basename(problem_file),
        attempt_number=state.attempt,
        revision_number=state.revision,
        timestamp=datetime.now().isoformat(),
        output_file=decomposition_output_file,
        current_decomposition_file=prev_decomp_file if mode == "REVISE" else "",
        verification_feedback=verification_feedback if mode == "REVISE" else "",
        regulator_guidance=regulator_guidance if mode in ("REVISE", "REWRITE") else "",
        previous_proof_file=prev_proof_file if mode == "REVISE" else "",
        human_help_file=human_help_file,
        plan_history_file=state.get_plan_history_file(),
    )

    if decomp_logger:
        decomp_logger.log_agent_call(
            "decomposer", f"{mode} mode",
            model_provider,
            {"attempt": state.attempt, "revision": state.revision, "proof": state.proof}
        )
        decomp_logger.update_status(
            state="DECOMPOSING",
            attempt=state.attempt,
            revision=state.revision,
            recent_activity=f"Running decomposer in {mode} mode"
        )

    # Run the model
    response = await agent_runner.call(
        agent_role_cfg=role_cfg,
        prompt=prompt,
        working_dir=state.output_dir,
        config=config,
        claude_opts=get_claude_opts_for_role(config, role_cfg) if model_provider == "claude" else claude_opts,
        tracker=tracker,
        call_name=f"decomposer_{mode.lower()}",
        instructions=agent_instructions(state.output_dir, "decomposer", read_file(MATH_SKILL_PATH),
                                        strategy_section,
                                        bank_prompt(state, config, "decomposer", can_add=False)),
    )

    # Save LLM response into structured path (in revision directory)
    if decomp_logger:
        resp_path = os.path.join(revision_dir, "decomposer_response.md")
        decomp_logger.save_agent_output(response, resp_path)
        decomp_logger.log_agent_result("decomposer", f"{mode} completed")

    # Read the file the agent wrote via tool call
    try:
        decomposition = state.load_decomposition()
        if decomposition:
            return decomposition
    except yaml.YAMLError as e:
        # Agent wrote invalid YAML to file - will try parsing response instead
        if decomp_logger:
            decomp_logger.log(f"Warning: Decomposition file has invalid YAML: {e}")

    # Agent failed to write the file or wrote invalid YAML — fall back to parsing response text
    try:
        decomposition = parse_decomposition(response)
    except (yaml.YAMLError, AttributeError, ValueError) as e:
        raise RuntimeError(
            f"Decomposer did not produce valid YAML and did not write to {decomposition_output_file}.\n"
            f"Parse error: {e}\nResponse preview: {response[:500]}"
        ) from e

    state.save_decomposition(decomposition)
    return decomposition


SPLIT_DETAIL_INSTRUCTIONS = """\
## Split mode: you are the detail prover (`@detail_prover`, worker)

The architect (`@key_prover`) has already proved the key steps in
`{key_steps_file}`. Your job:

1. Prove every step that is NOT a key step, rigorously, including every claim
   listed under "Relies on." in the key-step file, exactly as stated there.
2. Assemble the complete proof in the required output format. Insert each
   key step's `<key-original-step>` block **verbatim**: do not edit, shorten
   or "fix" it. A Python check compares them character for character
   (whitespace aside) and rejects the proof if they differ.
3. If you believe a key step is wrong, or a step you must prove is false or
   cannot be proved as stated, escalate on the board with your evidence (see
   below). Do not change the plan or the key steps yourself.

Spend your effort on the non-key steps; the key steps are done.
"""

PATCH_INSTRUCTIONS = """\
## Patch mode: targeted revision

The previous proof has been copied to the output file `{output_file}`. Edit it
in place with the Edit tool. Rewrite only the sections for these steps:
{patch_steps}. Keep every other section verbatim, then make sure the proof
still reads coherently (fix references and the assembly where the changed
steps are used). The verification feedback explains what failed.
`PROBLEM_STATEMENT` means the Problem Statement section (copy the problem
verbatim); `CITATIONS` means fix the `<cite>` tags wherever they occur.
{key_note}"""


WRITING_MARKER = ".writing"   # in a proof dir while its proof is being written
KEY_DONE_MARKER = ".key_done"  # key_steps.md of this proof is complete


def _role_call_name(role: str, state: DecompositionState) -> str:
    return f"{role}_a{state.attempt}_r{state.revision}_p{state.proof}"


def _previous_proof_dir(state: DecompositionState) -> str:
    return os.path.join(state.get_revision_dir(), f"proof_{state.proof - 1}") if state.proof > 1 else ""


def _previous_verification_file(prev_proof_dir: str) -> str:
    """The decisive report of the previous attempt: detailed if it exists, else structural."""
    if not prev_proof_dir:
        return ""
    for name in ("detailed_verification.md", "structural_verification.md"):
        path = os.path.join(prev_proof_dir, name)
        if os.path.exists(path):
            return path
    return ""


async def run_single_prover(
    state: DecompositionState,
    problem_file: str,
    related_work_file: str,
    prompts_dir: str,
    config: dict,
    claude_opts: dict,
    decomp_logger: DecompositionLogger = None,
    tracker=None,
    role: str = "single_prover",
    extra_instructions: str | None = None,
    patch_steps: list[str] | None = None,
    key_note: str = "",
    patch_source: str | None = None,
) -> str:
    """Write the proof for the current attempt.

    ``role`` is ``single_prover`` (original single-agent mode) or
    ``detail_prover`` (split mode: the worker who proves the non-key steps and
    assembles the proof). With ``patch_steps`` the previous proof is copied to
    the output file and only those steps are rewritten.
    """
    role_cfg = roles.agent(config, role)
    model_provider = role_cfg["provider"]

    human_help_file = os.path.join(state.output_dir, "human_help", "additional_prove_human_help_global.md")

    proof_dir = state.get_proof_dir()
    os.makedirs(proof_dir, exist_ok=True)
    output_file = os.path.join(proof_dir, "proof.md")
    decomposition_file = os.path.join(state.get_revision_dir(), "decomposition.yaml")

    # Previous proof context: only for REVISE_PROOF (same revision, proof > 1)
    prev_dir = _previous_proof_dir(state)
    previous_proof_file = os.path.join(prev_dir, "proof.md") if prev_dir else ""
    previous_verification_file = _previous_verification_file(prev_dir)

    # The worker gets only the bank lemmas the architect cited (passed in
    # extra_instructions), not the search command; both provers may add.
    instructions = [read_file(MATH_SKILL_PATH), extra_instructions,
                    bank_prompt(state, config, role, can_search=(role != "detail_prover"))]
    patch_source = patch_source or previous_proof_file
    if patch_steps and patch_source and os.path.exists(patch_source):
        if os.path.abspath(patch_source) != os.path.abspath(output_file):
            write_file(output_file, read_file(patch_source))
        instructions.append(PATCH_INSTRUCTIONS.format(
            output_file=output_file, patch_steps=", ".join(patch_steps), key_note=key_note))
    elif patch_steps:
        patch_steps = None  # nothing to patch: write the proof in full

    scratchpad_file = os.path.join(proof_dir, "scratchpad.md")

    prompt = load_prompt(
        prompts_dir,
        "decomposition-prover/single_prover.md",
        problem_file=problem_file,
        related_work_file=related_work_file,
        decomposition_file=decomposition_file,
        human_help_file=human_help_file,
        previous_proof_file=previous_proof_file,
        previous_verification_file=previous_verification_file,
        output_file=output_file,
        output_dir=state.output_dir,
        scratchpad_file=scratchpad_file,
    )

    action = (f"Patching steps {', '.join(patch_steps)}" if patch_steps
              else "Assembling the proof around the key steps" if role == "detail_prover" else "Writing complete proof")
    if decomp_logger:
        decomp_logger.log_agent_call(
            role, action, model_provider,
            {"attempt": state.attempt, "revision": state.revision, "proof": state.proof}
        )
        decomp_logger.update_status(
            state="PROVING",
            proof=state.proof,
            recent_activity=f"{action} (attempt {state.attempt}, revision {state.revision}, proof {state.proof})"
        )

    response = await agent_runner.call(
        agent_role_cfg=role_cfg,
        prompt=prompt,
        working_dir=state.output_dir,
        config=config,
        claude_opts=get_claude_opts_for_role(config, role_cfg) if model_provider == "claude" else claude_opts,
        tracker=tracker,
        call_name=_role_call_name(role, state), activity_task=action,
        instructions=agent_instructions(state.output_dir, role, *instructions),
    )

    if decomp_logger:
        # Preserve prover_response.md if the agent wrote structured FIXED/DISAGREE notes;
        # always log the raw final chat output separately to prover_raw_output.md.
        raw_path = os.path.join(proof_dir, "prover_raw_output.md")
        decomp_logger.save_agent_output(response, raw_path)
        resp_path = os.path.join(proof_dir, "prover_response.md")
        if not _file_nonempty(resp_path) and re.search(r"\b(FIXED|DISAGREE)\s*:", response or ""):
            decomp_logger.save_agent_output(response, resp_path)
        decomp_logger.log_agent_result(role, "Proof written")

    # Read the file the agent wrote via tool call
    content = read_file(output_file)
    if not content:
        # Agent failed to write the file — fall back to response text
        content = response
        if "# Proof" in content:
            proof_start = content.find("# Proof")
            if proof_start >= 0:
                content = content[proof_start:]

    state.save_proof(content)
    return content


async def run_key_prover(
    state: DecompositionState,
    problem_file: str,
    related_work_file: str,
    prompts_dir: str,
    config: dict,
    claude_opts: dict,
    decomp_logger: DecompositionLogger = None,
    tracker=None,
    revise_steps: list[str] | None = None,
) -> str:
    """Architect: prove the plan's key steps into ``key_steps.md``.

    CREATE mode proves every key step. REVISE mode (``revise_steps``) starts
    from a copy of the previous attempt's file and rewrites only those steps.
    Returns the path to the key-step file.
    """
    role_cfg = roles.agent(config, "key_prover")
    model_provider = role_cfg["provider"]
    proof_dir = state.get_proof_dir()
    os.makedirs(proof_dir, exist_ok=True)
    output_file = os.path.join(proof_dir, "key_steps.md")
    prev_dir = _previous_proof_dir(state)
    mode = "REVISE" if revise_steps else "CREATE"
    if revise_steps and prev_dir:
        write_file(output_file, read_file(os.path.join(prev_dir, "key_steps.md")))

    prompt = load_prompt(
        prompts_dir,
        "decomposition-prover/key_prover.md",
        mode=mode,
        revise_steps=", ".join(revise_steps or []) or "(all key steps)",
        problem_file=problem_file,
        decomposition_file=os.path.join(state.get_revision_dir(), "decomposition.yaml"),
        related_work_file=related_work_file,
        human_help_file=os.path.join(state.output_dir, "human_help", "additional_prove_human_help_global.md"),
        verification_feedback_file=_previous_verification_file(prev_dir) if revise_steps else "",
        output_file=output_file,
        output_dir=state.output_dir,
        scratchpad_file=os.path.join(proof_dir, "key_scratchpad.md"),
    )
    key_ids = revise_steps or (state.decomposition or {}).get("key_steps") or []
    action = ("Revising" if revise_steps else "Proving") + " key steps " + ", ".join(map(str, key_ids))
    if decomp_logger:
        decomp_logger.log_agent_call(
            "key_prover", action, model_provider,
            {"attempt": state.attempt, "revision": state.revision, "proof": state.proof}
        )
        decomp_logger.update_status(state="PROVING_KEY_STEPS", proof=state.proof, recent_activity=action)

    response = await agent_runner.call(
        agent_role_cfg=role_cfg,
        prompt=prompt,
        working_dir=state.output_dir,
        config=config,
        claude_opts=get_claude_opts_for_role(config, role_cfg) if model_provider == "claude" else claude_opts,
        tracker=tracker,
        call_name=_role_call_name("key_prover", state), activity_task=action,
        instructions=agent_instructions(state.output_dir, "key_prover", read_file(MATH_SKILL_PATH),
                                        bank_prompt(state, config, "key_prover")),
    )
    if not read_file(output_file).strip():
        write_file(output_file, response)
    if decomp_logger:
        decomp_logger.save_agent_output(response, os.path.join(proof_dir, "key_prover_response.md"))
        decomp_logger.log_agent_result("key_prover", "Key-step proofs written")
    return output_file


async def run_proof_writers(
    state: DecompositionState,
    problem_file: str,
    related_work_file: str,
    prompts_dir: str,
    config: dict,
    claude_opts: dict,
    decomp_logger: DecompositionLogger = None,
    tracker=None,
) -> list[dict]:
    """Produce ``proof.md`` for the current attempt; return board escalations.

    ``decomposition.prover_mode``:

    - ``single``: one prover writes the whole proof (original QED).
    - ``split``: the architect (``key_prover``) proves the key steps, then the
      worker (``detail_prover``) proves the rest and assembles the proof.

    On a REVISE_PROOF retry the regulator's ``Failing steps:`` line turns the
    attempt into a targeted patch: failing key steps go back to the
    architect, failing routine steps to the worker; the rest is kept verbatim.
    Returns ``{"escalations": [...], "integrity": [...]}``: board escalations
    posted by the provers, and (split mode) key-step blocks still missing
    verbatim from the proof after one repair pass. Either one means the
    caller should go to the regulator instead of verifying the proof.
    """
    decomp_config = config.get("decomposition", {}) or {}
    mode = settings.prover_mode(config)
    common = dict(state=state, problem_file=problem_file, related_work_file=related_work_file,
                  prompts_dir=prompts_dir, config=config, claude_opts=claude_opts,
                  decomp_logger=decomp_logger, tracker=tracker)
    since = board.last_id(state.output_dir)

    prev_dir = _previous_proof_dir(state)
    failing = (parse_failing_steps(read_file(os.path.join(prev_dir, "regulator_decision.md")))
               if prev_dir and decomp_config.get("patch_mode", True) else None)

    if mode != "split":
        await run_single_prover(**common, role="single_prover", patch_steps=failing)
        return {"escalations": board.escalations_since(state.output_dir, since, senders=["single_prover"]),
                "integrity": []}

    decomposition = state.load_decomposition() or {}
    key_ids = [str(k) for k in (decomposition.get("key_steps") or [])]
    key_file = os.path.join(state.get_proof_dir(), "key_steps.md")
    prev_key_file = os.path.join(prev_dir, "key_steps.md") if prev_dir else ""

    failing_keys = [f for f in (failing or []) if f in key_ids]
    key_done = os.path.join(state.get_proof_dir(), KEY_DONE_MARKER)
    if os.path.exists(key_done) and read_file(key_file).strip():
        if decomp_logger:  # resumed after the architect had finished
            decomp_logger.log("Key steps already complete for this proof; reusing them")
    elif not prev_dir or not os.path.exists(prev_key_file):
        await run_key_prover(**common)                       # first attempt of this plan
    elif failing_keys:
        await run_key_prover(**common, revise_steps=failing_keys)
    else:
        write_file(key_file, read_file(prev_key_file))       # key steps unchanged
        if decomp_logger:
            decomp_logger.log("Key steps unchanged; reusing the previous key_steps.md")

    escalations = board.escalations_since(state.output_dir, since, senders=["key_prover"])
    if escalations:
        # The architect says the plan is broken: do not spend the worker on it.
        return {"escalations": escalations, "integrity": []}
    write_file(key_done, "")
    if read_file(key_file).strip():
        await lightbulb.observe(state, config, tracker, {"key_steps.md": read_file(key_file)})
        if state.branch and await chair_actions.checkpoint(state.output_dir, state.branch, config):
            raise _SwitchStrategy()

    detail_extra = "\n\n".join(filter(None, [
        SPLIT_DETAIL_INSTRUCTIONS.format(key_steps_file=key_file),
        lemma_bank.cited_section(state.output_dir, read_file(key_file), attempt=state.attempt)
        if settings.bank(config)["enabled"] else "",
    ]))
    key_note = ""
    if failing_keys:
        key_note = (f"The key steps {', '.join(failing_keys)} were revised in {key_file}: "
                    f"replace their blocks in the proof with the new ones verbatim.")
    await run_single_prover(
        **common, role="detail_prover",
        extra_instructions=detail_extra,
        patch_steps=failing, key_note=key_note,
    )
    escalations = board.escalations_since(state.output_dir, since, senders=["key_prover", "detail_prover"])
    proof_file = os.path.join(state.get_proof_dir(), "proof.md")
    missing = check_key_step_integrity(read_file(key_file), read_file(proof_file))
    if missing and not escalations:
        # One cheap repair pass by the worker before giving up on this proof.
        if decomp_logger:
            decomp_logger.log(f"Key-step integrity: {len(missing)} block(s) altered; asking the worker to restore them")
            decomp_logger.board_event(
                f"{len(missing)} key-step block(s) were not inserted verbatim; @detail_prover restore them.",
                to=["detail_prover"], type="info")
        await run_single_prover(
            **common, role="detail_prover",
            extra_instructions=detail_extra,
            patch_steps=["(key-step blocks only)"], patch_source=proof_file,
            key_note=(f"The proof does not contain these key-step blocks verbatim. Copy each "
                      f"<key-original-step> block from {key_file} into the proof exactly, "
                      f"replacing your altered version:\n- " + "\n- ".join(missing)),
        )
        missing = check_key_step_integrity(read_file(key_file), read_file(proof_file))
        escalations = board.escalations_since(state.output_dir, since, senders=["key_prover", "detail_prover"])
    return {"escalations": escalations, "integrity": missing}


def blocked_report(writers: dict) -> tuple[str, str]:
    """(phase, report) for a proof that must skip verification, or ("", "")."""
    if writers.get("escalations"):
        body = board.format_messages(writers["escalations"])
        return "escalation", (
            "# Escalation from the provers\n\n"
            "Verification was skipped: a prover reported that the plan or a step cannot "
            "be carried out as given. Judge the evidence below.\n\n"
            f"{body}\n### Overall Verdict: FAIL\n")
    if writers.get("integrity"):
        items = "\n".join(f"- {m}" for m in writers["integrity"])
        return "integrity", (
            "# Key-step integrity failure\n\n"
            "Verification was skipped: the assembled proof does not contain these key-step "
            "blocks verbatim, even after a repair pass by the detail prover:\n\n"
            f"{items}\n\n### Overall Verdict: FAIL\n")
    return "", ""


async def run_regulator(
    state: DecompositionState,
    verification_report: str,
    proof_file: str,
    config: dict,
    prompts_dir: str,
    claude_opts: dict,
    decomp_logger: DecompositionLogger = None,
    tracker=None,
    mode: str = "DECIDE",
    verification_phase: str = "detailed",
) -> str:
    """Run the regulator agent to decide next action after verification failure.

    Args:
        mode: "DECIDE" for normal decision, "FINAL" for failure analysis when all limits exhausted.
        verification_phase: Which verifier produced the report this call is
            reacting to — "structural" (Phases 1–5; detailed verification did
            not run), "detailed" (Phase 6; structural passed but detailed
            failed), or "both" / "final" (FINAL mode and similar). This is
            surfaced to the regulator prompt as a hint, not a constraint.

    Returns:
        In DECIDE mode: one of REVISE_PROOF, REVISE_PLAN, REWRITE
        In FINAL mode: "FAILED" (failure analysis is written to file)
    """

    role_cfg = roles.agent(config, "regulator")
    model_provider = role_cfg["provider"]
    decomp_config = settings.limits(state.output_dir, config)

    untried_strats = 0
    if settings.strategist(config)["enabled"]:
        slist = strategies.load_map(state.output_dir).get("strategies") or []
        if slist:
            untried_strats = strategies.untried_count(state.output_dir)

    if mode != "FINAL" and state.branch:
        gate = await research.checkpoint(state, config, tracker, failure=verification_report)
        if gate:
            raise _HitlGatePause(gate)
        if await chair_actions.checkpoint(state.output_dir, state.branch, config):
            raise _SwitchStrategy()
    budget = strategies.plan_budget(state.output_dir, config)
    if budget.get("quota_only"):
        decomp_config = dict(decomp_config, max_proof_attempts="uncapped", max_revisions="uncapped")
    eff_max_decompositions = budget["limit"] if budget["limit"] is not None else "uncapped"

    # Build state file content
    state_content = f"""
attempt: {state.attempt}
revision: {state.revision}
proof: {state.proof}
max_proof_attempts: {decomp_config.get('max_proof_attempts', 3)}
max_revisions: {decomp_config.get('max_revisions', 2)}
max_decompositions: {eff_max_decompositions}
untried_strategies_remaining: {untried_strats}
"""

    state.ensure_plan_history()
    # Get attempt history (all attempts for FINAL mode, current revision for DECIDE mode)
    if mode == "FINAL":
        attempt_history = state.get_full_attempt_history()
        output_file = os.path.join(state.decomp_dir, "failure_analysis.md")
    else:
        attempt_history = state.get_revision_summary()
        output_file = os.path.join(state.get_proof_dir(), "regulator_decision.md")

    prompt = load_prompt(
        prompts_dir,
        "decomposition-prover/regulator.md",
        mode=mode,
        state_file=state_content,
        decomposition_file=os.path.join(state.get_revision_dir(), "decomposition.yaml"),
        proof_file=proof_file,
        verification_report=verification_report,
        attempt_history=attempt_history,
        max_proof_attempts=decomp_config.get('max_proof_attempts', 3),
        max_revisions=decomp_config.get('max_revisions', 2),
        max_decompositions=eff_max_decompositions,
        output_file=output_file,
        plan_history_file=state.get_plan_history_file(),
        verification_phase=verification_phase,
    )

    if budget.get("quota_only"):
        prompt += ("\nQuota-based research. Plans, revisions and proof attempts are history only. "
                   "Classify the mathematical failure. Never escalate or stop based on counts. "
                   "The Chair decides whether further research has a specific purpose.\n")
    if decomp_logger:
        if mode == "FINAL":
            decomp_logger.log_agent_call(
                "regulator", "Writing failure analysis",
                model_provider,
                {"mode": "FINAL", "attempt": state.attempt, "revision": state.revision, "proof": state.proof}
            )
            decomp_logger.update_status(
                state="ANALYZING_FAILURE",
                recent_activity="Regulator writing failure analysis (all limits exhausted)"
            )
        else:
            decomp_logger.log_agent_call(
                "regulator", "Evaluating verification failure",
                model_provider,
                {"attempt": state.attempt, "revision": state.revision, "proof": state.proof}
            )
            decomp_logger.update_status(
                state="REGULATING",
                recent_activity=f"Regulator evaluating after proof {state.proof} failed verification"
            )

    response = await agent_runner.call(
        agent_role_cfg=role_cfg,
        prompt=prompt,
        working_dir=state.output_dir,
        config=config,
        claude_opts=get_claude_opts_for_role(config, role_cfg) if model_provider == "claude" else claude_opts,
        tracker=tracker,
        call_name=f"regulator_{mode.lower()}_a{state.attempt}_r{state.revision}_p{state.proof}",
        instructions=agent_instructions(state.output_dir, "regulator", REGULATOR_EXTRA,
                                        strategies.regulator_section(state.output_dir, state.attempt)),
    )

    # Check if the agent wrote the file via tool call
    content = read_file(output_file)
    if not content:
        content = response
        # Save content to expected location
        write_file(output_file, content)

    if mode == "FINAL":
        if decomp_logger:
            decomp_logger.log_agent_result("regulator", "Failure analysis complete")
        return "FAILED"

    decision = parse_regulator_decision(content)
    if decision == "GIVE_UP":
        # Recheck after the call. Another branch may have claimed the last route.
        budget = strategies.plan_budget(state.output_dir, config)
        counterexample = re.search(r"(?im)^\s*verified theorem counterexample:\s*yes\b", content)
        latest = settings.limits(state.output_dir, config)
        if not counterexample:
            if state.branch and strategies.parked_routes(state.output_dir, state.branch):
                # Judging a detour restores its source, even at the plan limit.
                decision = "REWRITE"
            elif budget.get("quota_only"):
                decision = "REWRITE"
            elif latest["max_proof_attempts"] > max(state.proof, decomp_config["max_proof_attempts"]):
                decision = "REVISE_PROOF"
            elif latest["max_revisions"] > max(state.revision, decomp_config["max_revisions"]):
                decision = "REVISE_PLAN"
            elif (budget["active"] and budget["used"] < budget["limit"]
                  and any(e["status"] in ("viable", "blocked") for e in strategies.statuses(state.output_dir).values())):
                # The final first pass can be the evidence that unlocks an
                # earlier route. Run the judge before declaring exhaustion.
                decision = "REWRITE"
            elif (budget["active"] and budget["fresh"]) or budget["limit"] > max(eff_max_decompositions, budget["used"]):
                decision = "REWRITE"
            if decision != "GIVE_UP":
                content = (f"Decision: {decision}\n\nThe current portfolio or a saved attempt allows "
                           "more work. Original regulator response follows.\n\n" + content)
    state.save_regulator_decision(decision, content)

    if decomp_logger:
        decomp_logger.log_agent_result("regulator", f"Decision: {decision}")

    return decision


# ---------------------------------------------------------------------------
# Proof verification
# ---------------------------------------------------------------------------

async def run_structural_verification(
    state: DecompositionState,
    problem_file: str,
    proof_file: str,
    prompts_dir: str,
    config: dict,
    claude_opts: dict,
    decomp_logger: DecompositionLogger = None,
    tracker=None,
    output_name: str = "structural_verification.md",
    role_override: dict | None = None,
    instructions: str | None = None,
    call_suffix: str = "",
) -> str:
    """Run structural verification on the proof.

    Returns the path to the verification report file.
    The verdict is determined separately by reports_pass().
    ``output_name``/``role_override``/``instructions`` let the verification
    cascade run a cheaper screening pass into a separate report.
    """
    role_cfg = {**roles.agent(config, "structural_verifier"), **(role_override or {})}
    model_provider = role_cfg["provider"]

    # Use proof directory for verification outputs
    proof_dir = state.get_proof_dir()
    os.makedirs(proof_dir, exist_ok=True)

    output_file = os.path.join(proof_dir, output_name)
    error_file = os.path.join(proof_dir, "error_" + output_name)
    decomposition_file = os.path.join(state.get_revision_dir(), "decomposition.yaml")

    # Global verification rules from output_dir (run.sh copies the global files
    # there, and the UI edits them in-place).
    additional_verify_rule_global_file = os.path.join(
        state.output_dir, "human_help", "additional_verify_rule_global.md"
    )

    prompt = load_prompt(
        prompts_dir,
        "decomposition-prover/proof_verify_structural.md",
        problem_file=problem_file,
        proof_file=proof_file,
        decomposition_file=decomposition_file,
        output_file=output_file,
        error_file=error_file,
        output_dir=state.output_dir,
        additional_verify_rule_global_file=additional_verify_rule_global_file,
    )

    if decomp_logger:
        decomp_logger.log_agent_call(
            "structural_verifier", f"Structural verification ({output_name}{call_suffix})",
            model_provider,
            {}
        )
        decomp_logger.update_status(
            state="VERIFYING_PROOF_STRUCTURAL",
            recent_activity="Running structural verification on aggregated proof"
        )

    response = await agent_runner.call(
        agent_role_cfg=role_cfg,
        prompt=prompt,
        working_dir=state.output_dir,
        config=config,
        claude_opts=get_claude_opts_for_role(config, role_cfg) if model_provider == "claude" else claude_opts,
        tracker=tracker,
        call_name="proof_verify_structural" + call_suffix,
        instructions=agent_instructions(state.output_dir, "structural_verifier", instructions),
    )

    # Fall back to the agent's returned message if it did not write the file via tool call.
    if not read_file(output_file):
        write_file(output_file, response)

    if decomp_logger:
        decomp_logger.log_agent_result("structural_verifier", "Structural verification report generated")

    return output_file


async def run_detailed_verification(
    state: DecompositionState,
    problem_file: str,
    proof_file: str,
    structural_report_file: str,
    prompts_dir: str,
    config: dict,
    claude_opts: dict,
    decomp_logger: DecompositionLogger = None,
    tracker=None,
    output_name: str = "detailed_verification.md",
    role_override: dict | None = None,
    instructions: str | None = None,
    call_suffix: str = "",
) -> str:
    """Run detailed verification on the proof.

    Returns the path to the verification report file.
    The verdict is determined separately by reports_pass().
    See :func:`run_structural_verification` for the cascade parameters.
    """
    role_cfg = {**roles.agent(config, "detailed_verifier"), **(role_override or {})}
    model_provider = role_cfg["provider"]

    # Use proof directory for verification outputs
    proof_dir = state.get_proof_dir()
    os.makedirs(proof_dir, exist_ok=True)

    output_file = os.path.join(proof_dir, output_name)
    error_file = os.path.join(proof_dir, "error_" + output_name)
    decomposition_file = os.path.join(state.get_revision_dir(), "decomposition.yaml")
    additional_verify_rule_global_file = os.path.join(
        state.output_dir, "human_help", "additional_verify_rule_global.md"
    )
    os.makedirs(os.path.dirname(additional_verify_rule_global_file), exist_ok=True)
    if not os.path.exists(additional_verify_rule_global_file):
        write_file(additional_verify_rule_global_file, "")

    prompt = load_prompt(
        prompts_dir,
        "decomposition-prover/proof_verify_detailed.md",
        problem_file=problem_file,
        proof_file=proof_file,
        structural_report_file=structural_report_file,
        decomposition_file=decomposition_file,
        additional_verify_rule_global_file=additional_verify_rule_global_file,
        output_file=output_file,
        error_file=error_file,
        output_dir=state.output_dir,
    )

    if decomp_logger:
        decomp_logger.log_agent_call(
            "detailed_verifier", f"Detailed verification ({output_name}{call_suffix})",
            model_provider,
            {}
        )
        decomp_logger.update_status(
            state="VERIFYING_PROOF_DETAILED",
            recent_activity="Running detailed verification on aggregated proof"
        )

    response = await agent_runner.call(
        agent_role_cfg=role_cfg,
        prompt=prompt,
        working_dir=state.output_dir,
        config=config,
        claude_opts=get_claude_opts_for_role(config, role_cfg) if model_provider == "claude" else claude_opts,
        tracker=tracker,
        call_name="proof_verify_detailed" + call_suffix,
        instructions=agent_instructions(state.output_dir, "detailed_verifier", instructions),
    )

    # Fall back to the agent's returned message if it did not write the file via tool call.
    if not read_file(output_file):
        write_file(output_file, response)

    if decomp_logger:
        decomp_logger.log_agent_result("detailed_verifier", "Detailed verification report generated")

    return output_file


def reports_pass(*paths: str) -> bool:
    """Only explicit, consistent PASS reports can advance or accept a proof."""
    return bool(paths) and all(path and parse_report_verdict(read_file(path)) == "PASS" for path in paths)


# ---------------------------------------------------------------------------
# Verification cascade
# ---------------------------------------------------------------------------

SCREEN_INSTRUCTIONS = """\
You are the SCREENING pass of a two-stage verification cascade. A separate,
independent full-effort verifier decides acceptance; your job is to reject,
cheaply, proofs that contain a definite defect.

- Set the Overall Verdict to FAIL only if you found at least one definite
  defect. For each, quote its exact location and explain concretely why it is
  wrong (a false claim, a missing case, a misquoted or unverifiable citation,
  a changed problem statement, a gap the proof itself acknowledges).
- Doubt alone is not a defect. If a step is merely unverified or uncertain,
  do not fail the proof for it: list it under a heading
  "Items for the confirmation pass". In the Summary table, a phase whose only
  issues are uncertain items is PASS in this screening pass.
- Follow the report template, but be brief on phases that clearly pass.
"""


def _report_nonempty(path: str) -> bool:
    return bool(read_file(path).strip())


def _combined_feedback(structural_file: str, detailed_file: str) -> str:
    structural = read_file(structural_file)
    detailed = read_file(detailed_file)
    return (f"# Structural Verification\n\n{structural}\n\n---\n\n"
            f"# Detailed Verification\n\n{detailed}")


CANNOT_FOLLOW_INSTRUCTIONS = """## When you cannot follow a step

Distinguish "this step is wrong" from "I cannot follow this step". If you find
a definite error, report it as usual. If instead you lose the argument (a
step may well be correct but you cannot verify it), post a `cannot_follow`
message on the board with `--refs STEP_ID`, saying exactly where and why you
lost it. Then finish your report, listing those steps as UNVERIFIED. A
stronger verifier will re-run this pass; do not FAIL a step only because you
could not follow it.
"""


def _join(*parts: str | None) -> str:
    return "\n\n".join(p for p in parts if p)


def escalation_override(config: dict) -> dict | None:
    """Role override for re-running a verification pass at a stronger tier.

    ``verification_cascade.escalate_tier`` (default ``architect``) names an
    entry under ``tiers:``; returns None when it is unset or undefined.
    """
    cascade = (config.get("decomposition", {}) or {}).get("verification_cascade", {}) or {}
    custom = ((config.get("decomposition") or {}).get("models") or {}).get("escalated_verifier")
    if custom:
        return dict(roles.apply_tier(config, custom), tier_name=custom.get("tier", "escalated_verifier"))
    tier = cascade.get("escalate_tier", "architect")
    tiers = config.get("tiers", {}) or {}
    if not tier or tier not in tiers:
        return None
    return dict(tiers[tier] or {}) | {"tier_name": tier}


async def run_verification_cascade(
    state: DecompositionState,
    problem_file: str,
    proof_file: str,
    prompts_dir: str,
    config: dict,
    claude_opts: dict,
    decomp_logger: DecompositionLogger = None,
    tracker=None,
) -> dict:
    """Verify the current proof; return the verdict and what the regulator needs.

    With ``decomposition.verification_cascade.enabled``, cheap screening passes
    run first (structural, then detailed, at ``screen_effort``). A screen can
    only reject, and only for a definite defect; a proof that survives both
    screens is verified again at full effort, and only that confirmation can
    accept it. The confirmation never reads the screening reports, so it stays
    independent. A rejected screen report is copied to the canonical report
    name, so the regulator, prover, resume logic and UI work unchanged.

    Every step is skipped when its report already exists, which makes the
    function safe to call again on resume.

    Returns ``{"verdict": "DONE"|"CONTINUE", "phase": "structural"|"detailed",
    "feedback": str}``.
    """
    proof_dir = state.get_proof_dir()
    s_file = os.path.join(proof_dir, "structural_verification.md")
    d_file = os.path.join(proof_dir, "detailed_verification.md")
    common = dict(state=state, problem_file=problem_file, proof_file=proof_file,
                  prompts_dir=prompts_dir, config=config, claude_opts=claude_opts,
                  decomp_logger=decomp_logger, tracker=tracker)

    def log(msg: str) -> None:
        if decomp_logger:
            decomp_logger.log(msg)

    # Lemma bank: every verifier sees the bank lemmas the proof cites (and how
    # to treat them); only the full-effort detailed pass judges new lemmas.
    bank_on = settings.bank(config)["enabled"]
    tag = lemma_bank.proof_tag(state.attempt, state.revision, state.proof)
    cited = (lemma_bank.cited_section(state.output_dir, read_file(proof_file), "verifier",
                                      attempt=state.attempt) if bank_on else "")

    pitfalls = strategies.pitfalls_section(state.output_dir)

    def _with_cited(kw: dict) -> dict:
        return {**kw, "instructions": _join(cited, pitfalls, kw.get("instructions")) or None}

    async def structural(name: str, **kw) -> str:
        path = os.path.join(proof_dir, name)
        if _report_nonempty(path):
            log(f"Reusing existing {name}")
            return path
        if decomp_logger:
            decomp_logger.update_status(state="VERIFYING_STRUCTURAL",
                                        recent_activity=f"Structural verification ({name})")
        return await run_structural_verification(**common, output_name=name, **_with_cited(kw))

    async def detailed(name: str, structural_report: str, **kw) -> str:
        path = os.path.join(proof_dir, name)
        if _report_nonempty(path):
            log(f"Reusing existing {name}")
            return path
        if decomp_logger:
            decomp_logger.update_status(state="VERIFYING_DETAILED",
                                        recent_activity=f"Detailed verification ({name})")
        return await run_detailed_verification(**common, structural_report_file=structural_report,
                                               output_name=name, **_with_cited(kw))

    escalate = escalation_override(config)

    def _same_as_verifier(handle: str) -> bool:
        """Escalating to the model/effort the verifier already uses is pointless."""
        role_cfg = roles.agent(config, handle)
        esc_prov = escalate.get("provider", role_cfg.get("provider"))
        if role_cfg.get("provider") != esc_prov:
            return False
        if role_cfg.get("provider") == "claude":
            opts = get_claude_opts_for_role(config, role_cfg)
            return all(opts.get(k) == escalate.get(k) for k in ("model", "reasoning_effort") if k in escalate)
        return all(role_cfg.get(k) == escalate.get(k) for k in ("model", "reasoning_effort", "thinking_level") if k in escalate)

    async def confirm(kind: str, name: str, *args, extra: str = "") -> str:
        """Full-effort pass; if its verifier posts ``cannot_follow`` on the board,
        re-run it once at the escalation tier, whose report replaces it."""
        run = structural if kind == "structural" else detailed
        handle = f"{kind}_verifier"
        path = os.path.join(proof_dir, name)
        if not escalate or _report_nonempty(path) or _same_as_verifier(handle):
            return await run(name, *args, instructions=extra or None)
        since = board.last_id(state.output_dir)
        await run(name, *args, instructions=_join(extra, CANNOT_FOLLOW_INSTRUCTIONS))
        lost = board.escalations_since(state.output_dir, since, senders=[handle],
                                       types=("cannot_follow",))
        if not lost:
            return path
        tier = escalate.get("tier_name", "architect")
        log(f"{kind.capitalize()} verifier could not follow {len(lost)} step(s); "
            f"re-running at tier {tier}")
        if decomp_logger:
            decomp_logger.board_event(
                f"@{handle} could not follow board #{', #'.join(str(m['id']) for m in lost)}; "
                f"re-running the {kind} pass at tier {tier}.", type="info")
        os.replace(path, os.path.join(proof_dir, "unfollowed_" + name))
        override = {k: v for k, v in escalate.items() if k != "tier_name"}
        context = ("## Escalated verification\n\nThe previous verifier could not follow these "
                   "points and asked for a stronger verifier:\n\n" + board.format_messages(lost)
                   + "\nCheck them with particular care; verify the whole proof as usual.")
        return await run(name, *args, role_override=override, instructions=_join(extra, context),
                         call_suffix="_escalated")

    cascade = (config.get("decomposition", {}) or {}).get("verification_cascade", {}) or {}
    if cascade.get("enabled", False):
        screen_effort = cascade.get("screen_effort", "medium")
        gem_level = {"low": "LOW", "medium": "MEDIUM", "high": "HIGH", "xhigh": "HIGH", "max": "HIGH"}.get(
            str(screen_effort).lower(), "MEDIUM"
        )
        override = {"reasoning_effort": screen_effort, "thinking_level": gem_level}
        if cascade.get("screen_model"):
            override["model"] = cascade["screen_model"]
        screen = dict(role_override=override,
                      instructions=_join(SCREEN_INSTRUCTIONS, incremental_section(state, config, proof_file)),
                      call_suffix="_screen")
        note = (f"> **Screening pass** (effort: {screen_effort}) rejected this proof for a "
                f"definite defect. The full-effort confirmation was not run.\n\n")

        ss = await structural("screen_structural_verification.md", **screen)
        # An unparseable screen report escalates to the confirmation pass
        # instead of rejecting: the screen may only reject for a clear reason.
        if parse_report_verdict(read_file(ss)) == "FAIL":
            log("Screening structural pass: FAIL (confirmation skipped)")
            write_file(s_file, note + read_file(ss))
            return {"verdict": "CONTINUE", "phase": "structural",
                    "feedback": read_file(s_file)}

        sd = await detailed("screen_detailed_verification.md", ss, **screen)
        if parse_report_verdict(read_file(sd)) == "FAIL":
            log("Screening detailed pass: FAIL (confirmation skipped)")
            # Detailed first: resume logic checks the detailed report first.
            write_file(d_file, note + read_file(sd))
            if not _report_nonempty(s_file):
                write_file(s_file, (f"> Screening structural pass only (effort: {screen_effort}); "
                                    f"the full-effort structural pass was not run.\n\n")
                           + read_file(ss))
            return {"verdict": "CONTINUE", "phase": "detailed",
                    "feedback": _combined_feedback(s_file, d_file)}

        log("Both screening passes found no definite defect. Running full-effort confirmation...")

    # Full-effort verification: the only path that can accept a proof.
    s_path = await confirm("structural", "structural_verification.md")
    if not reports_pass(s_path):
        return {"verdict": "CONTINUE", "phase": "structural", "feedback": read_file(s_path)}

    judge = lemma_bank.judgment_section(state.output_dir, tag) if bank_on else ""
    d_path = await confirm("detailed", "detailed_verification.md", s_path, extra=judge)
    if judge:
        changed = lemma_bank.apply_judgments(state.output_dir, read_file(d_path), tag)
        if changed:
            log(f"Lemma bank: {changed}")
            if decomp_logger:
                decomp_logger.board_event("Lemma bank: " + ", ".join(
                    f"{k} {v}" for k, v in changed.items()), type="info")
    verdict = "DONE" if reports_pass(s_path, d_path) else "CONTINUE"
    # Acceptance needs K independent clean detailed passes (Huang & Yang accept
    # after several consecutive clean verifications). Each extra pass is a fresh
    # call that has not seen the others; any FAIL sends its report back.
    passes = int((config.get("decomposition", {}) or {}).get("verification_cascade", {}).get("confirm_passes", 1))
    for i in range(2, passes + 1) if verdict == "DONE" else ():
        log(f"Confirmation pass {i}/{passes}: an independent detailed verification...")
        extra_path = await detailed(f"detailed_verification_confirm_{i}.md", s_path)
        if parse_report_verdict(read_file(extra_path)) != "PASS":
            log(f"Confirmation pass {i} found a defect; the proof is not accepted yet")
            if decomp_logger:
                decomp_logger.board_event(f"Confirmation pass {i}/{passes} rejected a proof that passed "
                                          "the first detailed verification.", type="info")
            # Preserve pass 1 and update canonical detailed_verification.md so resume & UI
            # never mistakenly treat the rejected proof as accepted.
            pass1_backup = os.path.join(proof_dir, "detailed_verification_pass1.md")
            if not os.path.exists(pass1_backup) and os.path.exists(d_path):
                write_file(pass1_backup, read_file(d_path))
            write_file(
                d_path,
                f"> **Rejected by Confirmation Pass {i}/{passes}** (Pass 1 saved to `detailed_verification_pass1.md`).\n\n"
                + read_file(extra_path),
            )
            return {"verdict": "CONTINUE", "phase": "detailed",
                    "feedback": _combined_feedback(s_path, d_path)}
    return {"verdict": verdict, "phase": "detailed",
            "feedback": _combined_feedback(s_path, d_path)}


# ---------------------------------------------------------------------------
# Main orchestration
# ---------------------------------------------------------------------------

async def run_decomposition_prover(
    problem_file: str,
    related_work_file: str,
    output_dir: str,
    config: dict,
    prompts_dir: str,
    claude_opts: dict,
    logger=None,
    tracker=None,
) -> str:
    """Entry point: one proof line, or parallel branches (one strategy each)
    when ``decomposition.parallel.branches`` > 1 and the strategist is on."""
    configure_bank(output_dir, config)
    n = settings.parallel(config)["branches"]
    args = (problem_file, related_work_file, output_dir, config, prompts_dir, claude_opts, logger, tracker)
    recorded = with_ledger(agent_runner.current(), output_dir)

    async def guarded(*a, **kw):
        async with subprojects.branch_slot(output_dir, CURRENT_BRANCH.get()):
            return await recorded(*a, **kw)

    token = agent_runner.install(guarded)
    try:
        if subprojects.origin(output_dir):
            await research.resume_investment(output_dir, config, tracker)
        if not settings.strategist(config)["enabled"]:
            return await _run_line(*args)
        return await _run_branches(*args, n=n)
    finally:
        agent_runner.restore(token)


def _recover_pending_override(out, names):
    """Older servers created an empty attempt without moving the branch cursor."""
    reg = branches.registry(out)
    latest = _find_max_numbered_dir(os.path.join(out, "decomposition"), "attempt_")
    if not latest or latest < reg["next"] or branches.branch_of(out, latest):
        return
    pending = attempt_store.attempt_dir(out, latest)
    if not os.path.isdir(os.path.join(pending, "revision_1", "proof_1")):
        return
    if any(files for _, _, files in os.walk(pending)):
        return
    # A normal resume or a manually created directory must respect GIVE_UP.
    event = next((m for m in reversed(board.read_all(out))
                  if m.get("type") == "event" and "overrode GIVE_UP and granted" in m.get("text", "")), None)
    if not event or not re.search(rf"advancing to attempt {latest}\b", event["text"]):
        return
    heads = [(a, name) for name in names if (a := branches.current(out, name))
             and branches.status(out, name) != "done"
             and detect_decomposition_resume(out, a)["resume_point"] == "give_up"]
    if heads:
        previous, name = max(heads)
        # Otherwise Stage 2 reuses the failed run's summary even after success.
        summary = os.path.join(out, "proof_effort_summary.md")
        if os.path.isfile(summary):
            archive = os.path.join(attempt_store.attempt_dir(out, previous),
                                   f"summary_before_override_{latest}.md")
            if not os.path.exists(archive):
                os.rename(summary, archive)
        branches.restart_attempt(out, name, latest)


async def _run_branches(problem_file, related_work_file, output_dir, config, prompts_dir,
                        claude_opts, logger, tracker, n: int) -> str:
    """Run n proof lines concurrently. Each takes its own strategy and keeps
    its own attempts, plan history and board cursors; they share the strategy
    map, the bank (with independence and cross-pollination rules) and the
    board. The first accepted proof stops the others (their running calls
    are killed). If every branch runs out of strategies, the run pauses."""
    out = output_dir
    related = literature_for_agents(related_work_file, config)
    log = DecompositionLogger(out)
    # Resume the one shared writer on its original attempt before any branch
    # can consume a queued switch, request a second review or see a partial MAP.
    pending = strategies.pending_round(out)
    if pending or not strategies.map_ready(out):
        mode, attempt = pending or ("MAP", 1)
        owner = branches.branch_of(out, attempt) if mode != "MAP" else None
        seed = DecompositionState(out, owner)
        seed.attempt = attempt
        token = CURRENT_BRANCH.set(owner)
        try:
            async with subprojects.branch_slot(out, owner):
                await run_strategist(seed, mode, problem_file, related, prompts_dir, config, claude_opts, log, tracker)
        finally:
            CURRENT_BRANCH.reset(token)
    smap_now = strategies.load_map(out)
    if smap_now.get("strategies") and hitl.should_pause(out, config, "map", "map"):
        n_st = len(smap_now["strategies"])
        hitl.trigger_gate(out, "map", "map", f"Strategy map ready ({n_st} routes). Review or approve to start parallel branches.")
        log.log(f"HITL gate: strategy map ready ({n_st} routes); awaiting user approval")
        log.board_event(f"Strategy map ready ({n_st} routes). Review Strategies and approve to begin proving.",
                        to=["human"], type="question")
        log.update_status(state="AWAITING_USER", recent_activity="Awaiting approval of strategy map (HITL gate)")
        return ""
    if strategies.consume_continue(out) or strategies.resume_coverage(out, config):
        branches.reset_running(out)
    branches.adopt_serial_attempts(out)
    n = settings.count(out, "branches", n)
    names = branches.names(n)
    _recover_pending_override(out, names)
    for name in names:
        if branches.status(out, name) == "done":
            a = branches.current(out, name)
            proof = read_file(os.path.join(out, "proof.md"))
            if proof:
                log.log(f"Branch {name} already finished with a proof (attempt {a})")
                return proof

    # Global cap on concurrent agent calls (each branch makes one call at a time).
    original = agent_runner.current()
    sem = asyncio.Semaphore(settings.parallel(config)["max_concurrent_agents"])

    async def limited(*a, **kw):
        async with subprojects.branch_slot(out, CURRENT_BRANCH.get()), sem:
            return await original(*a, **kw)

    token = agent_runner.install(limited)
    stop = asyncio.Event()
    log.log(f"Starting {n} parallel branches: {', '.join(names)}")
    log.board_event(f"Starting {n} parallel branches ({', '.join(names)}), one strategy each.", type="info")
    async def run_branch(name):
        while True:
            await safe_stop.checkpoint()
            await chair_actions.checkpoint(out, name, config)
            try:
                result = await _run_line(problem_file, related_work_file, out, config, prompts_dir,
                                         claude_opts, logger, tracker, branch=name, stop=stop)
            except _SwitchStrategy:
                continue
            except _HitlGatePause as exc:
                log.board_event(str(exc), to=["human"], type="question")
                log.update_status(state="AWAITING_USER", recent_activity=str(exc))
                return ""
            if result or hitl.active_gate(out) or name not in strategies.steering(out):
                return result
            if not await chair_actions.checkpoint(out, name, config):
                return result

    def launch(slot):
        name = f"b{slot}"
        if branches.status(out, name) in ("running", "stopped") or name in strategies.steering(out):
            branches.set_status(out, name, "running")
            return asyncio.create_task(run_branch(name))

    def stopped(slot):
        name = f"b{slot}"
        if branches.status(out, name) == "running":
            branches.set_status(out, name, "stopped")

    pool = live_branches.Pool(out, n, launch, stopped)
    result = ""
    crashed = []
    limit = None
    try:
        await pool.start()
        while pool.pending and not result and not limit:
            for slot, t in await pool.next():
                name = f"b{slot}"
                try:
                    r = t.result()
                except UsageLimitError as exc:
                    # The account is out of usage: every branch would hit it. Stop them all,
                    # leaving them resumable, and let the pipeline stop cleanly.
                    log.log(f"Branch {name} hit the usage limit: {exc}")
                    limit = limit or exc
                    continue
                except Exception as exc:
                    log.log(f"Branch {name} crashed: {type(exc).__name__}: {exc}")
                    branches.set_status(out, name, "stopped")
                    crashed.append((name, exc))
                    continue
                if r and not result:
                    result = r
                    log.log(f"Branch {name} found a verified proof; stopping the other branches")
                    log.board_event(f"Branch {name} found a verified proof; stopping the others.", type="info")
    finally:
        names = branches.names(pool.size)
        agent_runner.restore(token)
        await pool.close()
    if not result and not crashed:
        pool.check_stop()
        await safe_stop.checkpoint()
    if limit and not result:
        raise limit
    if result:
        write_file(os.path.join(out, "proof.md"), result)
        log.update_status(state="COMPLETED", recent_activity="A branch's proof was verified")
        return result
    reg = branches.registry(out)["branches"]
    if crashed:
        # A failed sibling is resumable. Never report it as exhausted.
        name, exc = crashed[0]
        raise RuntimeError(f"branch {name} crashed ({type(exc).__name__}: {exc}); "
                           "the run stops here and Continue resumes it") from exc
    if hitl.active_gate(out):
        return ""
    if all(reg.get(name, {}).get("status") == "exhausted" for name in names):
        report = strategies.pause(out, max(branches.current(out, nm) or 0 for nm in names),
                                  "every branch ran out of strategies")
        log.log(f"All branches exhausted their strategies; pausing for the user. Report: {report}")
        log.board_event(f"Every branch ran out of strategies. Report: {report}. Continue with more "
                        "strategies, add guidance, or stop (Strategies tab).", to=["human"], type="question")
        log.update_status(state="AWAITING_USER",
                          recent_activity="No eligible strategy - see EXHAUSTION_REPORT.md")
    return ""


async def run_requested_round(state, problem_file, related_work_file, prompts_dir, config,
                              claude_opts, decomp_logger=None, tracker=None) -> bool:
    """Gather the strategist panel the operator asked for, outside caps and the stagnation count."""
    out = state.output_dir
    async with _STRATEGY_LOCK:
        req = chair_control.requested_round(out)
        if not req:
            return False
        pending = strategies.pending_round(out)
        if pending and pending != (req["mode"], state.attempt):
            return False   # finish the interrupted round through the normal route choice first
        if decomp_logger:
            decomp_logger.log(f"Operator requested a {req['mode']} round: {req['reason']}")
            decomp_logger.board_event(f"The operator asked the strategist panel to meet ({req['mode']}). "
                                      f"{req['reason']}", to=["all"], type="info")
        await run_strategist(state, req["mode"], problem_file, related_work_file, prompts_dir,
                             config, claude_opts, decomp_logger, tracker)
        chair_control.finish_round(out, req["id"])
        return True


def apply_jump(state, jump, resume_point, decomp_logger=None) -> str:
    """Set the state and resume point for ``jump``; keep ``resume_point`` if it cannot apply."""
    to = jump["to"]
    proof = os.path.join(state.get_proof_dir(), "proof.md")
    problem = ("there is no plan yet" if to in ("revise_plan", "prove") and not state.decomposition
               else "there is no proof to verify yet" if to == "verify" and not _file_nonempty(proof)
               else "")
    if problem:
        if decomp_logger:
            decomp_logger.board_event(f"{state.branch}: could not move to {to}: {problem}. "
                                      "The branch carries on where it was.", to=["human", "strategist"], type="event")
        return resume_point
    if to == "new_plan":
        state.new_attempt()
        point = "decompose"
    elif to == "revise_plan":
        state.new_revision()
        point = "decompose_revise"
    elif to == "prove":
        state.new_proof()
        point = "prove"
    else:   # verify: a fresh copy of the proof, without the earlier reports
        previous = state.get_proof_dir()
        state.new_proof()
        for name in ("proof.md", "key_steps.md"):
            if _file_nonempty(os.path.join(previous, name)):
                write_file(os.path.join(state.get_proof_dir(), name), read_file(os.path.join(previous, name)))
        point = "verify_structural"
    if decomp_logger:
        decomp_logger.log(f"Operator jump to {to}: attempt {state.attempt}, revision {state.revision}, "
                          f"proof {state.proof}. {jump.get('reason', '')}")
        decomp_logger.board_event(f"{state.branch} moved to {to.replace('_', ' ')} "
                                  f"(attempt {state.attempt}, revision {state.revision}, proof {state.proof}).",
                                  to=["human", "strategist"], type="event")
    return point


class _SwitchStrategy(Exception):
    """Reload the branch from its newly selected checkpoint."""


async def _run_line(
    problem_file: str,
    related_work_file: str,
    output_dir: str,
    config: dict,
    prompts_dir: str,
    claude_opts: dict,
    logger=None,
    tracker=None,
    branch: str | None = None,
    stop: asyncio.Event | None = None,
) -> str:
    """One proof line (the whole run, or one parallel branch).

    Simplified pipeline:
    1. Decomposer creates a proof plan (decomposition)
    2. Single prover writes a complete proof following the plan
    3. Structural verification (Phases 1-5)
    4. Detailed verification (Phase 6)
    5. If verification fails, regulator decides: REVISE_PROOF, REVISE_PLAN, or REWRITE

    Returns the content of the final proof.md.
    """
    # Agents read the survey's short digest by default (pointer to the full survey inside).
    related_work_file = literature_for_agents(related_work_file, config)
    decomp_config = settings.section(config, "decomposition")
    chair_managed = settings.research(config)["quota_only"]

    def limits():
        return settings.limits(output_dir, config)

    # Initialize state and logger
    CURRENT_BRANCH.set(branch)
    state = DecompositionState(output_dir, branch)
    CURRENT_STATE.set(state)
    decomp_logger = DecompositionLogger(output_dir, branch)
    if branch:
        await subprojects.wait_for_priority(output_dir, branch)
        await family_chair.brief_children(output_dir, config, tracker, branch)
        state.attempt = branches.current(output_dir, branch) or branches.allocate(output_dir, branch)

    async def check_switch():
        await safe_stop.checkpoint()
        if branch:
            await family_chair.brief_children(output_dir, config, tracker, branch)
        if branch and any(r.get("priority_from") and r["state"] == "returned"
                          and subprojects.slot(r) == branch for r in subprojects.requests(output_dir)):
            head = branches.current(output_dir, branch)
            await subprojects.wait_for_priority(output_dir, branch)
            if branches.current(output_dir, branch) != head:
                raise _SwitchStrategy()
        if branch and await chair_actions.checkpoint(output_dir, branch, config):
            raise _SwitchStrategy()
        if branch and chair_control.requested_round(output_dir):
            await run_requested_round(state, problem_file, related_work_file, prompts_dir,
                                      config, claude_opts, decomp_logger, tracker)
        if branch and chair_control.pending_jump(output_dir, branch):
            raise _SwitchStrategy()   # the next line applies it after resume detection

    def stopped() -> bool:
        return stop is not None and stop.is_set()

    # Log model configuration
    models = {name: roles.raw(config, name) for name in roles.AGENTS}
    decomp_logger.log(f"Model configuration: {redact_config(models)}")

    # --- Resume detection ---
    resume_info = detect_decomposition_resume(
        output_dir, branches.current(output_dir, branch) if branch else None)
    resume_point = resume_info["resume_point"]

    # Handle already-done case
    if resume_point == "done":
        decomp_logger.log("RESUMING: Proof already verified successfully, nothing to do.")
        if branch:
            return read_file(os.path.join(attempt_store.attempt_dir(output_dir, resume_info['attempt']),
                f"revision_{resume_info['revision']}", f"proof_{resume_info['proof']}", "proof.md"))
        proof_file = os.path.join(output_dir, "proof.md")
        return read_file(proof_file)

    if resume_point == "give_up":
        decomp_logger.log("RESUMING: Regulator previously decided GIVE_UP; returning without retrying.")
        return ""

    # Restore state from disk
    if resume_info["has_progress"]:
        # REWRITE resumes need a globally unique number even when another
        # branch (or a parked checkpoint) already owns current + 1.
        if branch and resume_info["attempt"] != state.attempt:
            resume_info["attempt"] = branches.allocate(output_dir, branch)
        state.attempt = resume_info["attempt"]
        state.revision = resume_info["revision"]
        state.proof = resume_info["proof"]
        state.attempt_history = resume_info["attempt_history"]
        if resume_info["decomposition"]:
            state.decomposition = resume_info["decomposition"]

        decomp_logger.log(
            f"RESUMING: attempt={state.attempt}, revision={state.revision}, proof={state.proof}, "
            f"resume_point={resume_point}"
        )
        decomp_logger.update_status(
            state="RESUMING",
            attempt=state.attempt,
            revision=state.revision,
            proof=state.proof,
            recent_activity=f"Resuming from {resume_point}"
        )
    else:
        decomp_logger.log("Starting decomposition-based proof (fresh)")
        decomp_logger.update_status(
            state="INITIALIZING",
            attempt=1,
            revision=1,
            proof=1,
            recent_activity="Initializing decomposition prover"
        )

    os.makedirs(state.get_attempt_dir(), exist_ok=True)
    os.makedirs(state.get_revision_dir(), exist_ok=True)
    os.makedirs(state.get_proof_dir(), exist_ok=True)
    state.ensure_plan_history()

    # An operator-requested jump moves this branch to another step of its attempt.
    jump = chair_control.take_jump(output_dir, branch) if branch else None
    if jump:
        resume_point = apply_jump(state, jump, resume_point, decomp_logger)

    # --- Handle mid-pipeline resume points ---
    verification_feedback = ""
    regulator_guidance = ""

    # Handle decompose_revise resume: restore context from previous revision
    if resume_point == "decompose_revise" and state.revision > 1:
        prev_rev_dir = os.path.join(state.get_attempt_dir(), f"revision_{state.revision - 1}")
        # Find the last proof in the previous revision
        last_proof = _find_max_numbered_dir(prev_rev_dir, "proof_")
        if last_proof > 0:
            prev_proof_dir = os.path.join(prev_rev_dir, f"proof_{last_proof}")
            # Restore verification feedback
            detailed = read_file(os.path.join(prev_proof_dir, "detailed_verification.md"))
            structural = read_file(os.path.join(prev_proof_dir, "structural_verification.md"))
            if detailed or structural:
                verification_feedback = f"# Structural Verification\n\n{structural}\n\n---\n\n# Detailed Verification\n\n{detailed}"
            # Restore regulator guidance
            regulator_guidance = read_file(os.path.join(prev_proof_dir, "regulator_decision.md"))
            decomp_logger.log(f"RESUMING: Restored context from revision {state.revision - 1}")

    if resume_point in ("verify_structural", "verify_detailed"):
        await lightbulb.observe(state, config, tracker, private_review.files_for(state))
        await check_switch()
        # Have a proof whose verification did not finish. The cascade reuses
        # every report already on disk and runs only the missing steps.
        proof_file = os.path.join(state.get_proof_dir(), "proof.md")
        decomp_logger.log("RESUMING: Running verification")

        result = await run_verification_cascade(
            state=state,
            problem_file=problem_file,
            proof_file=proof_file,
            prompts_dir=prompts_dir,
            config=config,
            claude_opts=claude_opts,
            decomp_logger=decomp_logger,
            tracker=tracker,
        )

        if result["verdict"] == "DONE":
            decomp_logger.log("Proof verification PASSED on resume. Done!")
            decomp_logger.update_status(
                state="COMPLETED",
                recent_activity="Proof completed and verified successfully (resumed)"
            )
            return read_file(proof_file)

        # Need regulator decision
        resume_point = "regulator"
        verification_feedback = result["feedback"]

    if resume_point == "regulator":
        # Need to call regulator
        proof_file = os.path.join(state.get_proof_dir(), "proof.md")
        decomp_logger.log("RESUMING: Calling regulator after verification failure")

        # If verification_feedback is empty (initial resume at "regulator"), read from files
        proof_dir = state.get_proof_dir()
        structural_report = read_file(os.path.join(proof_dir, "structural_verification.md"))
        detailed_report = read_file(os.path.join(proof_dir, "detailed_verification.md"))
        if not verification_feedback and (structural_report or detailed_report):
            verification_feedback = f"# Structural Verification\n\n{structural_report}\n\n---\n\n# Detailed Verification\n\n{detailed_report}"
        # Infer which phase produced the failure: detailed if its report
        # exists on disk, otherwise structural.
        resume_phase = "detailed" if detailed_report else "structural"
        if structural_report.startswith("# Escalation from the provers"):
            resume_phase = "escalation"
        elif structural_report.startswith("# Key-step integrity failure"):
            resume_phase = "integrity"
        elif structural_report.startswith("# Pre-check failure"):
            resume_phase = "precheck"
        elif structural_report.startswith("# Prover declared an outcome"):
            resume_phase = "outcome"

        await private_review.salvage(state, config, tracker)
        bank_after_verdict(state, config, proof_file, False, decomp_logger)
        decision = await run_regulator(
            state=state,
            verification_report=verification_feedback,
            proof_file=proof_file,
            config=config,
            prompts_dir=prompts_dir,
            claude_opts=claude_opts,
            decomp_logger=decomp_logger,
            tracker=tracker,
            verification_phase=resume_phase,
        )

        # Get regulator guidance from the decision file
        regulator_decision_file = os.path.join(state.get_proof_dir(), "regulator_decision.md")
        regulator_guidance = read_file(regulator_decision_file)

        if decision == "REVISE_PROOF":
            state.new_proof()
            resume_point = "prove"
        elif decision == "REVISE_PLAN":
            state.new_revision()
            resume_point = "decompose_revise"
        elif decision == "GIVE_UP":
            return ""
        else:  # REWRITE
            state.new_attempt()
            resume_point = "decompose"

    # --- Main loop ---
    def attempt_limit() -> int:
        # With a strategy map, attempts are bounded by the strategy budget instead.
        if settings.strategist(config)["enabled"] and strategies.load_map(state.output_dir).get("strategies"):
            return 10 ** 9
        return limits()["max_decompositions"]

    while chair_managed or state.attempt <= attempt_limit():
        if stopped():
            return ""
        await check_switch()
        if not chair_managed and resume_point == "decompose_revise" and state.revision > limits()["max_revisions"]:
            state.new_attempt()
            resume_point = "decompose"
        # === Step 1: Create/Revise/Rewrite decomposition ===
        if resume_point in ("fresh", "decompose") and settings.strategist(config)["enabled"]:
            try:
                await strategy_for_attempt(state, problem_file, related_work_file, prompts_dir,
                                           config, claude_opts, decomp_logger, tracker)
                await check_switch()
            except _HitlGatePause as exc:
                decomp_logger.log(f"HITL gate triggered ({exc}); awaiting user approval")
                decomp_logger.board_event(f"{exc}. Review and approve to continue.", to=["human"], type="question")
                decomp_logger.update_status(state="AWAITING_USER", recent_activity=f"Awaiting approval: {exc}")
                return ""
            except StrategiesExhausted as exc:
                os.makedirs(state.get_attempt_dir(), exist_ok=True)   # resume returns here
                if branch:   # the coordinator pauses once every branch is out
                    branches.set_status(output_dir, branch, "exhausted")
                    decomp_logger.log(f"Branch out of strategies ({exc})")
                    return ""
                report = strategies.pause(state.output_dir, state.attempt, str(exc))
                decomp_logger.log(f"Strategy budget exhausted ({exc}); pausing for the user. Report: {report}")
                decomp_logger.board_event(
                    f"Strategy budget exhausted: {exc}. Report: {report}. Continue with more "
                    "strategies, add guidance, or stop (Strategies tab).", to=["human"], type="question")
                decomp_logger.update_status(state="AWAITING_USER",
                                            recent_activity="No eligible strategy - see EXHAUSTION_REPORT.md")
                return ""
        if resume_point in ("fresh", "decompose"):
            if branch:   # a branch's first attempt with no plan yet starts from scratch
                plan_file = os.path.join(state.get_revision_dir(), "decomposition.yaml")
                first = branches.attempts_of(output_dir, branch)[:1] == [state.attempt] and \
                    not os.path.exists(plan_file)
            else:
                first = state.attempt == 1 and not resume_info["has_progress"]
            mode = "CREATE" if first else "REWRITE"
            decomp_logger.log(f"Running decomposer in {mode} mode (attempt {state.attempt})")

            decomposition = await run_decomposer(
                state=state,
                problem_file=problem_file,
                related_work_file=related_work_file,
                prompts_dir=prompts_dir,
                config=config,
                claude_opts=claude_opts,
                mode=mode,
                regulator_guidance=regulator_guidance,
                decomp_logger=decomp_logger,
                tracker=tracker,
            )
            regulator_guidance = ""  # Clear after use
        elif resume_point == "decompose_revise":
            decomp_logger.log(f"Running decomposer in REVISE mode (attempt {state.attempt})")

            decomposition = await run_decomposer(
                state=state,
                problem_file=problem_file,
                related_work_file=related_work_file,
                prompts_dir=prompts_dir,
                config=config,
                claude_opts=claude_opts,
                mode="REVISE",
                verification_feedback=verification_feedback,
                regulator_guidance=regulator_guidance,
                decomp_logger=decomp_logger,
                tracker=tracker,
            )
            verification_feedback = ""
            regulator_guidance = ""

        else:
            # Resuming with existing decomposition
            decomposition = state.decomposition
            if not decomposition:
                try:
                    decomposition = state.load_decomposition()
                except yaml.YAMLError as e:
                    decomp_logger.log(f"Warning: Decomposition file has invalid YAML: {e}")
                    decomposition = None
            if not decomposition:
                # Safety fallback: decomposition missing or corrupted, start fresh
                decomp_logger.log("Warning: Decomposition missing on resume, creating new one")
                state.proof = 1  # Reset proof counter since we're starting fresh
                decomposition = await run_decomposer(
                    state=state,
                    problem_file=problem_file,
                    related_work_file=related_work_file,
                    prompts_dir=prompts_dir,
                    config=config,
                    claude_opts=claude_opts,
                    mode="CREATE",
                    decomp_logger=decomp_logger,
                    tracker=tracker,
                )

        if decomposition and state.proof == 1 and settings.research(config)["quota_only"]:
            await knowledge.map_event(output_dir, config, tracker, f"plan-{state.attempt}",
                                      dict(route=strategies.assigned(output_dir,state.attempt),
                                           revision=state.revision, plan=decomposition))
        if decomposition and state.proof == 1 and resume_point in ("fresh", "decompose", "prove"):
            gid = f"plan:a{state.attempt}:r{state.revision}"
            if hitl.should_pause(output_dir, config, "plan", gid):
                # One project-wide gate file. Siblings recheck their own
                # saved plans on Continue instead of overwriting this one.
                if hitl.active_gate(output_dir):
                    return ""
                n_steps = len(decomposition.get("steps") or [])
                hitl.trigger_gate(
                    output_dir, "plan", gid,
                    f"Plan ready for Attempt {state.attempt} · Revision {state.revision} ({n_steps} steps). Approve to launch provers.",
                    attempt=state.attempt, revision=state.revision,
                )
                decomp_logger.log(f"HITL gate: plan ready ({gid}); awaiting user approval")
                decomp_logger.board_event(
                    f"Plan ready for Attempt {state.attempt}, Revision {state.revision} ({n_steps} steps). "
                    "Approve to begin proving.", to=["human"], type="question",
                )
                decomp_logger.update_status(state="AWAITING_USER", recent_activity=f"Awaiting approval of plan ({gid})")
                return ""

        key_steps = decomposition.get("key_steps", [])
        total_steps = len(decomposition.get("steps", []))
        decomp_logger.log(f"Decomposition: {total_steps} steps, {len(key_steps)} key steps")

        # === Step 2-5: Proof attempts loop ===
        while chair_managed or state.proof <= limits()["max_proof_attempts"]:
            if stopped():
                return ""
            proof_dir = state.get_proof_dir()
            os.makedirs(proof_dir, exist_ok=True)
            proof_file = os.path.join(proof_dir, "proof.md")

            await check_switch()
            # === Step 2: Run single prover ===
            if resume_point in ("fresh", "decompose", "decompose_revise", "prove"):
                decomp_logger.log(f"Running {'split' if decomp_config.get('prover_mode') == 'split' else 'single'} prover "
                                  f"(attempt {state.attempt}, revision {state.revision}, proof {state.proof})")
                decomp_logger.update_status(
                    state="PROVING",
                    attempt=state.attempt,
                    revision=state.revision,
                    proof=state.proof,
                    recent_activity=f"Writing proof (proof {state.proof})"
                )

                write_file(os.path.join(proof_dir, WRITING_MARKER), "")
                writers = await run_proof_writers(
                    state=state,
                    problem_file=problem_file,
                    related_work_file=related_work_file,
                    prompts_dir=prompts_dir,
                    config=config,
                    claude_opts=claude_opts,
                    decomp_logger=decomp_logger,
                    tracker=tracker,
                )
            else:
                writers = {}

            resume_point = "verify_structural"  # Normal flow continues to verification

            blocked_phase, blocked = blocked_report(writers)
            if blocked:
                # Escalation or altered key steps: go straight to the regulator.
                # The report is stored as the structural report so resume and
                # the next prover find it where they expect a failed verification.
                write_file(os.path.join(proof_dir, "structural_verification.md"), blocked)
                decomp_logger.log(f"Proof blocked ({blocked_phase}); skipping verification")
                decomp_logger.board_event(f"Proof blocked ({blocked_phase}); @regulator decides.",
                                          to=["regulator"], type="info")
                result = {"verdict": "CONTINUE", "phase": blocked_phase, "feedback": blocked}
            if os.path.exists(os.path.join(proof_dir, WRITING_MARKER)):
                os.remove(os.path.join(proof_dir, WRITING_MARKER))

            await lightbulb.observe(state, config, tracker, private_review.files_for(state))
            await check_switch()
            # Deterministic pre-checks (no tokens) before any verifier.
            not_verified_yet = not any(os.path.exists(os.path.join(proof_dir, n)) for n in (
                "screen_structural_verification.md", "structural_verification.md"))
            if not blocked and not_verified_yet and settings.economy(config)["prechecks"]:
                pre = prechecks.run(read_file(proof_file), read_file(problem_file),
                                    state.load_decomposition() or {}, state.output_dir,
                                    attempt=state.attempt)
                if not pre["passed"]:
                    write_file(os.path.join(proof_dir, "structural_verification.md"), pre["report"])
                    if pre["needs_regulator"]:
                        blocked_phase, blocked = "outcome", pre["report"]
                        result = {"verdict": "CONTINUE", "phase": "outcome", "feedback": blocked}
                        decomp_logger.board_event("The prover declared an outcome instead of a "
                                                  "proof; @regulator decides.", to=["regulator"], type="info")
                    else:
                        if chair_managed:
                            # Automatic local repairs also count toward the next review.
                            gate = await research.checkpoint(state, config, tracker, failure=pre["report"])
                            if gate:
                                raise _HitlGatePause(gate)
                            await check_switch()
                        failing = ", ".join(pre["failing"]) or "UNKNOWN"
                        write_file(os.path.join(proof_dir, "regulator_decision.md"),
                                   f"## DECISION: REVISE_PROOF\n\nFailing steps: {failing}\n\n"
                                   "Automatic decision from the deterministic pre-checks "
                                   "(no regulator call).\n\n" + pre["report"])
                        decomp_logger.log(f"Pre-checks failed ({len(pre['findings'])} finding(s)); "
                                          f"automatic REVISE_PROOF on {failing}")
                        decomp_logger.board_event(
                            f"Pre-checks rejected the proof before verification: "
                            + "; ".join(f[1] for f in pre["findings"][:3]), type="info")
                        await private_review.salvage(state, config, tracker)
                        bank_after_verdict(state, config, proof_file, False, decomp_logger)
                        state.new_proof()
                        resume_point = "prove"
                        continue

            if not blocked:
                # === Steps 3-5: verification (screening cascade + full-effort confirmation) ===
                result = await run_verification_cascade(
                    state=state,
                    problem_file=problem_file,
                    proof_file=proof_file,
                    prompts_dir=prompts_dir,
                    config=config,
                    claude_opts=claude_opts,
                    decomp_logger=decomp_logger,
                    tracker=tracker,
                )

            if result["verdict"] != "DONE":
                await private_review.salvage(state, config, tracker)
            bank_after_verdict(state, config, proof_file, result["verdict"] == "DONE", decomp_logger)

            if result["verdict"] == "DONE":
                # === Success! ===
                sid = strategies.assigned(state.output_dir, state.attempt)
                if sid:
                    earlier = [a for a in strategies.statuses(state.output_dir).get(sid, {}).get("attempts", []) if a < state.attempt]
                    r = selection.observe(state.output_dir, sid, state.attempt, earlier, 1)
                    strategies.record_reward(state.output_dir, sid, state.attempt, r)
                    strategies.mark(state.output_dir, sid, "succeeded", f"attempt {state.attempt}")
                if branch:
                    branches.set_status(output_dir, branch, "done")
                    if stop is not None:
                        stop.set()
                decomp_logger.log("Final verdict: DONE. Proof completed successfully!")
                decomp_logger.update_status(
                    state="COMPLETED",
                    recent_activity="Proof completed and verified successfully"
                )
                return read_file(proof_file)

            await check_switch()
            # === Step 6: Verification failed - consult regulator ===
            verification_feedback = result["feedback"]
            decomp_logger.log(f"Verification FAILED ({result['phase']}). Consulting regulator...")

            decision = await run_regulator(
                state=state,
                verification_report=verification_feedback,
                proof_file=proof_file,
                config=config,
                prompts_dir=prompts_dir,
                claude_opts=claude_opts,
                decomp_logger=decomp_logger,
                tracker=tracker,
                verification_phase=result["phase"],
            )

            await check_switch()
            regulator_decision_file = os.path.join(proof_dir, "regulator_decision.md")

            # Same steps failing twice in a row: another proof attempt on this
            # plan is unlikely to help, so revise the plan now (no tokens).
            if (not chair_managed and decision == "REVISE_PROOF" and settings.economy(config)["same_failure_cutoff"]
                    and state.revision < limits()["max_revisions"]):
                repeat = repeated_failure(state)
                if repeat:
                    decision = "REVISE_PLAN"
                    note = (f"\n\n## Automatic override: REVISE_PLAN\n\nSteps {', '.join(repeat)} failed "
                            "in two consecutive proofs, so the plan is revised instead of trying "
                            "another proof. The plan probably states these steps in a form that "
                            "cannot be proved, or they need intermediate claims.\n")
                    text = read_file(regulator_decision_file).replace(
                        "DECISION: REVISE_PROOF", "DECISION: REVISE_PLAN (overridden)")
                    write_file(regulator_decision_file, text + note)
                    decomp_logger.log(f"Same steps failed twice ({', '.join(repeat)}): REVISE_PLAN")
                    decomp_logger.board_event(
                        f"Steps {', '.join(repeat)} failed in two consecutive proofs; "
                        "revising the plan instead of another proof.", type="info")

            regulator_guidance = read_file(regulator_decision_file)

            if decision == "GIVE_UP":
                decomp_logger.log("Regulator: GIVE_UP — stopping proof search (counterexample or limits exhausted)")
                resume_point = "give_up"
                break

            elif decision == "REVISE_PROOF":
                decomp_logger.log("Regulator: REVISE_PROOF - trying new proof with same plan")
                state.new_proof()
                resume_point = "prove"
                continue  # Continue proof attempts loop

            elif decision == "REVISE_PLAN":
                decomp_logger.log("Regulator: REVISE_PLAN - revising decomposition")
                state.new_revision()
                resume_point = "decompose_revise"
                break  # Break to outer loop for decomposition revision

            else:  # REWRITE
                decomp_logger.log("Regulator: REWRITE - starting new decomposition attempt")
                state.new_attempt()
                resume_point = "decompose"
                break  # Break to outer loop for new attempt

        if resume_point == "give_up":
            break

        if chair_managed:
            continue

        # Check if we exhausted proof attempts without breaking for revision/rewrite
        current_limits = limits()
        max_proof_attempts = current_limits["max_proof_attempts"]
        max_revisions = current_limits["max_revisions"]
        if state.proof > max_proof_attempts:
            # Try to escalate: first to REVISE_PLAN, then to REWRITE
            # Clear stale regulator_guidance from REVISE_PROOF decisions and provide
            # appropriate guidance for the escalation type
            if state.revision < max_revisions:
                decomp_logger.log(f"Max proof attempts ({max_proof_attempts}) exhausted, triggering plan revision")
                state.new_revision()
                resume_point = "decompose_revise"
                # Provide synthetic guidance for plan revision (not stale REVISE_PROOF guidance)
                regulator_guidance = (
                    f"# Automatic Escalation to Plan Revision\n\n"
                    f"All {max_proof_attempts} proof attempts for the previous revision failed verification. "
                    f"The repeated failures suggest structural issues with the decomposition plan rather than "
                    f"execution errors. Please revise the plan to address the persistent verification failures "
                    f"shown in the verification feedback above."
                )
            else:
                decomp_logger.log(f"Max revisions ({max_revisions}) exhausted, triggering rewrite")
                state.new_attempt()
                resume_point = "decompose"
                # Provide synthetic guidance for rewrite
                regulator_guidance = (
                    f"# Automatic Escalation to Complete Rewrite\n\n"
                    f"All {max_revisions} plan revisions have been exhausted without success. "
                    f"The fundamental proof strategy appears to be flawed. Please design a "
                    f"completely different approach to prove this problem."
                )

        # If we broke out for REVISE_PLAN, check revision limit
        if resume_point == "decompose_revise":
            if state.revision > max_revisions:
                decomp_logger.log(f"Max revisions ({max_revisions}) exhausted, triggering rewrite")
                state.new_attempt()
                resume_point = "decompose"
                # Update guidance for rewrite (was set for plan revision)
                regulator_guidance = (
                    f"# Escalation from Plan Revision to Complete Rewrite\n\n"
                    f"The regulator suggested revising the plan, but all {max_revisions} revision slots "
                    f"have been used. A completely new proof strategy is needed. "
                    f"The previous plan revision guidance was:\n\n{regulator_guidance}"
                )
            else:
                continue  # Continue with same attempt, revised plan

        # Otherwise (REWRITE or exhausted), check if we have more attempts
        if state.attempt > attempt_limit():
            break

    decomp_logger.log("All decomposition attempts exhausted - running final failure analysis")

    # Find the last proof and verification for FINAL mode regulator
    # We need to step back since state may have incremented past the last valid proof
    last_proof_dir = None
    for a in range(state.attempt, 0, -1):
        attempt_dir = os.path.join(state.decomp_dir, f"attempt_{a}")
        if not os.path.isdir(attempt_dir):
            continue
        max_rev = _find_max_numbered_dir(attempt_dir, "revision_")
        for r in range(max_rev, 0, -1):
            revision_dir = os.path.join(attempt_dir, f"revision_{r}")
            max_p = _find_max_numbered_dir(revision_dir, "proof_")
            if max_p > 0:
                last_proof_dir = os.path.join(revision_dir, f"proof_{max_p}")
                break
        if last_proof_dir:
            break

    if last_proof_dir:
        last_proof_file = os.path.join(last_proof_dir, "proof.md")
        # Get the last verification report (prefer detailed over structural)
        last_verification = read_file(os.path.join(last_proof_dir, "detailed_verification.md"))
        if not last_verification:
            last_verification = read_file(os.path.join(last_proof_dir, "structural_verification.md"))
        if not last_verification:
            last_verification = "No verification report found for last attempt."

        # Call regulator in FINAL mode for failure analysis
        await run_regulator(
            state=state,
            verification_report=last_verification,
            proof_file=last_proof_file,
            config=config,
            prompts_dir=prompts_dir,
            claude_opts=claude_opts,
            decomp_logger=decomp_logger,
            tracker=tracker,
            mode="FINAL",
            verification_phase="final",
        )

    decomp_logger.update_status(
        state="FAILED",
        recent_activity="All decomposition attempts exhausted - failure analysis written"
    )

    return ""


# ---------------------------------------------------------------------------
# Entry point for testing
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import sys

    print("Decomposition prover module loaded.")
    print("Use run_decomposition_prover() from pipeline.py to run.")

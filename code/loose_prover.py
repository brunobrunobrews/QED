"""Loose Mode — unhobbled frontier mathematician prover ("working with the model").

Replaces rigid decomposition plans, split-prover XML locks, and cold-start
regulator retries with a lightweight 4-stage pipeline:
  Stage 0 (optional): 3-strategist brainstorm -> strategies/IDEAS.md (inspiration only)
  Stage 1: Persistent frontier prover session(s) with direct tools (Bash/Python,
           Read/Write/Edit, WebSearch, qed_tool.py verify / ask-human / checkpoint)
  Stage 1b: Independent fresh-context referee gate; critiques feed right back into
            the SAME warm resumed session (--resume) up to max_verify_rounds
  Stage 2/3: Handled by pipeline.py (Proof Writeup & Simplification + Summary)
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import time
import uuid
from typing import Any

import board
import hitl
import ledger
import proof_writeup
import qed_tool
import strategies
import strategist_panel
from model_runner import UsageLimitError, run_model_for_agent, set_stage
from proof_writeup import claude_opts_for_role, resolve_role_cfg

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOOSE_SKILL_PATH = os.path.join(REPO_ROOT, "skill", "loose_math_skill.md")


async def _run_logged(output_dir: str, author: str, snapshot_roots: list[str] | None = None, **kw) -> str:
    """Invoke run_model_for_agent and record provenance cleanly in ledger.jsonl."""
    call_name = str(kw.get("call_name") or author)
    roots = snapshot_roots or [os.path.join(output_dir, "loose")]
    before = ledger.snapshot(roots)
    started = time.time()
    ok = True
    try:
        return await run_model_for_agent(**kw)
    except Exception:
        ok = False
        raise
    finally:
        try:
            raw_files = ledger.changed(before, ledger.snapshot(roots))
            files = [
                f for f in raw_files
                if not f.endswith(("-wal", "-shm", "heartbeat.json", "token_usage.json", "board.jsonl", "state.json"))
            ]
            model = str((kw.get("agent_role_cfg") or {}).get("model") or "")
            ledger.record(output_dir, call_name, author, model, files, [], [], started, ok)
        except Exception:
            pass


def _read(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def _write(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _load_prompt(prompts_dir: str, rel: str, **kwargs: Any) -> str:
    with open(os.path.join(prompts_dir, rel), encoding="utf-8") as f:
        return f.read().format(**kwargs)


def _loose_dir(output_dir: str) -> str:
    return os.path.join(output_dir, "loose")


def _state_path(output_dir: str) -> str:
    return os.path.join(_loose_dir(output_dir), "state.json")


def _save_state(output_dir: str, data: dict) -> None:
    _write(_state_path(output_dir), json.dumps(data, indent=2))


def load_state(output_dir: str) -> dict:
    try:
        return json.loads(_read(_state_path(output_dir))) or {}
    except ValueError:
        return {}


async def _run_optional_brainstorm(
    *,
    output_dir: str,
    problem_file: str,
    prompts_dir: str,
    config: dict,
    claude_opts: dict,
    tracker=None,
) -> str:
    """Optionally run the N-strategist panel once to write strategies/IDEAS.md."""
    lcfg = config.get("loose") or {}
    if not lcfg.get("brainstorm", True):
        return ""
    ideas = strategist_panel.ideas_file(output_dir)
    if _read(ideas).strip():
        return ideas
    scfg = (config.get("decomposition") or {}).get("strategist") or {}
    count = max(1, min(5, int(scfg.get("count", 3))))
    role_cfg = resolve_role_cfg(config, ((config.get("decomposition") or {}).get("models") or {}).get("strategist") or {}, default_tier="strategist")

    set_stage("brainstorming")
    qed_tool.record_milestone(output_dir, "brainstorm", f"Launching {count}-strategist brainstorm (inspiration)")
    board.post(output_dir, "orchestrator", f"Loose Mode: running {count}-strategist inspiration brainstorm.", type="event", parse_mentions=False)

    if count >= 2:
        await strategist_panel.run_panel(
            out=output_dir,
            mode="MAP",
            count=count,
            attempt=1,
            problem_file=problem_file,
            related_work_file="",
            prompts_dir=prompts_dir,
            config=config,
            claude_opts=claude_opts,
            role_cfg=role_cfg,
            min_strategies=int(scfg.get("min_strategies", 6)),
            max_strategies=int(scfg.get("max_strategies", 15)),
            run_agent_fn=lambda **kw: _run_logged(output_dir, "strategist", **kw),
            load_prompt_fn=_load_prompt,
            instructions_fn=lambda o, role: "",
            claude_opts_for_role_fn=lambda c, r: claude_opts_for_role(c, r, output_dir),
            tracker=tracker,
        )
    else:
        # Single strategist fast inspiration note
        out_map = strategies.map_file(output_dir)
        opts = claude_opts_for_role(config, role_cfg, output_dir) if role_cfg.get("provider") == "claude" else claude_opts
        prompt = (
            f"Read the theorem in `{problem_file}` (and brief `{os.path.join(output_dir, 'human_help', 'strategist_brief.md')}` if present). "
            f"Write a concise 1-page menu of 3–6 diverse candidate proof ideas and known pitfalls to `{ideas}` (do not prove the theorem)."
        )
        reply = await _run_logged(
            output_dir, "strategist",
            agent_role_cfg=role_cfg, prompt=prompt, working_dir=output_dir,
            config=config, claude_opts=opts, tracker=tracker, call_name="strategist_ideas",
        )
        if not _read(ideas).strip() and (reply or "").strip():
            _write(ideas, reply)
        if not _read(out_map).strip() and _read(ideas).strip():
            pass

    if _read(ideas).strip():
        qed_tool.record_milestone(output_dir, "brainstorm_done", "Inspiration brief ready (strategies/IDEAS.md)")
        if hitl.should_pause(output_dir, config, "map", "map"):
            hitl.trigger_gate(output_dir, "map", "map", "Brainstorm ideas ready (strategies/IDEAS.md). Review or approve to begin Loose proving.")
            return "HITL_PAUSED"
        return ideas
    return ""


async def _run_branch(
    *,
    branch: str,
    branch_idx: int,
    output_dir: str,
    problem_file: str,
    ideas_path: str,
    prompts_dir: str,
    config: dict,
    claude_opts: dict,
    tracker=None,
    stop_event: asyncio.Event | None = None,
) -> str | None:
    """Run one persistent Loose Mode prover + independent verification loop."""
    lcfg = config.get("loose") or {}
    max_rounds = max(1, int(lcfg.get("max_verify_rounds", 5)))
    max_cost = float(lcfg.get("max_cost_usd", 0) or 0)

    prover_role = resolve_role_cfg(config, lcfg.get("prover") or {}, default_tier="strategist")
    verifier_role = resolve_role_cfg(config, lcfg.get("verifier") or {}, default_tier="architect")

    work_dir = os.path.join(_loose_dir(output_dir), branch)
    os.makedirs(work_dir, exist_ok=True)
    workspace_db = qed_tool.init_db(output_dir)
    proof_file = os.path.join(output_dir, "proof.md") if branch == "main" else os.path.join(work_dir, "proof.md")
    qed_tool_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "qed_tool.py")
    loose_skill = _read(LOOSE_SKILL_PATH)

    brief_path = os.path.join(output_dir, "human_help", "strategist_brief.md")
    brief_text = _read(brief_path).strip()
    brief_section = f"\nHuman brief (`{brief_path}`):\n{brief_text}\n" if brief_text else ""

    ideas_section = ""
    if ideas_path and os.path.isfile(ideas_path):
        branch_hint = f" (You are parallel explorer #{branch_idx + 1}; favor a distinct angle from siblings if exploring freely.)" if branch != "main" else ""
        ideas_section = (
            f"\nOptional brainstorming ideas (`{ideas_path}`): read for inspiration if helpful, "
            f"but you are completely free to combine, modify, or ignore them.{branch_hint}\n"
        )

    # Restore branch session & round progress on crash resume
    prev_state = load_state(output_dir)
    prev_branches = dict(prev_state.get("branch_state") or {})
    bstate = dict(prev_branches.get(branch) or {})
    if bstate.get("verified") and _read(proof_file).strip():
        return _read(proof_file)
    session_id = str(bstate.get("session_id") or uuid.uuid4())
    session_started = bool(bstate.get("session_started", False))
    start_round = max(1, int(bstate.get("last_completed_round", 0)) + 1)

    def _persist_branch(**patch: Any) -> None:
        st = load_state(output_dir)
        bs = dict(st.get("branch_state") or {})
        cur = dict(bs.get(branch) or {})
        cur.update(patch)
        bs[branch] = cur
        st["branch_state"] = bs
        _save_state(output_dir, st)

    _persist_branch(session_id=session_id, session_started=session_started, last_completed_round=start_round - 1)

    is_claude = prover_role.get("provider", "claude") == "claude"
    snap_roots = [work_dir]

    for rnd in range(start_round, max_rounds + 1):
        if stop_event and stop_event.is_set():
            return None
        cur_cost = float((getattr(tracker, "totals", {}) or {}).get("cost_usd", getattr(tracker, "total_cost_usd", 0.0))) if tracker else 0.0
        if max_cost > 0 and cur_cost >= max_cost:
            qed_tool.record_milestone(output_dir, "budget", f"Stopped at cost ceiling (${cur_cost:.2f} >= ${max_cost:.2f})", branch=branch)
            return None

        set_stage(f"loose proving (round {rnd})")
        qed_tool.record_milestone(output_dir, "proving", f"Round {rnd}: mathematician working", branch=branch)
        board.post(output_dir, f"prover@{branch}", f"Loose Mode round {rnd} started.", type="event", parse_mentions=False)

        use_warm = is_claude and session_started
        if rnd == 1:
            prompt = _load_prompt(
                prompts_dir,
                "loose_prover.md",
                problem_file=problem_file,
                workspace_dir=work_dir,
                workspace_db=workspace_db,
                proof_file=proof_file,
                brief_section=brief_section,
                ideas_section=ideas_section,
                qed_tool=qed_tool_path,
                output_dir=output_dir,
            )
        else:
            prev_report = os.path.join(work_dir, f"referee_round_{rnd - 1}.md")
            guidance_path = os.path.join(output_dir, "human_help", "additional_prove_human_help_global.md")
            extra_g = _read(guidance_path).strip()
            g_note = f"\nAdditional human guidance:\n{extra_g}\n" if extra_g else ""
            if use_warm:
                prompt = (
                    f"An independent referee reviewed `{proof_file}` and recorded concrete defects in `{prev_report}`.\n"
                    f"Read `{prev_report}`, fix every error or gap (or pivot to a cleaner approach if the current claim is false), "
                    f"and write the updated complete proof to `{proof_file}`.{g_note}"
                )
            else:
                # Non-Claude (or cold-start resume): provide full self-contained context + tools
                prompt = (
                    f"Problem statement: `{problem_file}`\n"
                    f"Current proof draft: `{proof_file}`\n"
                    f"Independent referee critique: `{prev_report}`\n"
                    f"Workspace: `{work_dir}` | SQLite DB: `{workspace_db}` | Helper: `python \"{qed_tool_path}\"`\n\n"
                    f"Read `{problem_file}`, `{proof_file}`, and `{prev_report}`. Fix every error or gap "
                    f"(or pivot to a cleaner approach if the current claim is false) and write the updated complete proof to `{proof_file}`.{g_note}"
                )

        base_opts = claude_opts_for_role(config, prover_role, output_dir) if is_claude else dict(claude_opts)
        round_opts = dict(base_opts)
        if is_claude:
            if session_started:
                round_opts["continue_session_id"] = session_id
            else:
                round_opts["fixed_session_id"] = session_id

        reply = await _run_logged(
            output_dir,
            f"prover@{branch}",
            snapshot_roots=snap_roots,
            agent_role_cfg=prover_role,
            prompt=prompt,
            working_dir=output_dir,
            config=config,
            claude_opts=round_opts,
            tracker=tracker,
            call_name=f"loose_prover_{branch}_r{rnd}",
            instructions=loose_skill if not use_warm else None,
        )
        session_started = True
        _persist_branch(session_started=True, current_round=rnd)

        if not _read(proof_file).strip() and (reply or "").strip():
            _write(proof_file, reply)

        if stop_event and stop_event.is_set():
            return None

        if not _read(proof_file).strip():
            qed_tool.record_milestone(output_dir, "verify_fail", f"Round {rnd}: no proof written", branch=branch)
            _persist_branch(last_completed_round=rnd)
            continue

        # --- Stage 1b: Independent Fresh-Context Referee Gate ---
        set_stage(f"verifying (round {rnd})")
        report_file = os.path.join(work_dir, f"referee_round_{rnd}.md")
        qed_tool.record_milestone(output_dir, "verifying", f"Round {rnd}: independent referee checking proof", branch=branch)

        passed, report_text = await proof_writeup.run_independent_verifier(
            output_dir=output_dir,
            problem_file=problem_file,
            proof_file=proof_file,
            report_file=report_file,
            prompts_dir=prompts_dir,
            config=config,
            claude_opts=claude_opts,
            role_cfg=verifier_role,
            tracker=tracker,
            call_name=f"loose_verifier_{branch}_r{rnd}",
        )

        if passed:
            _persist_branch(last_completed_round=rnd, verified=True)
            qed_tool.record_milestone(output_dir, "verified", f"Round {rnd}: proof verified (PASS)", report_file, branch=branch)
            board.post(output_dir, f"verifier@{branch}", f"Loose Mode proof verified on round {rnd}.", type="event", parse_mentions=False)
            if branch != "main":
                shutil.copy2(proof_file, os.path.join(output_dir, "proof.md"))
            if stop_event is not None:
                stop_event.set()
            return _read(proof_file)

        _persist_branch(last_completed_round=rnd, verified=False)
        first_line = next((ln.strip() for ln in report_text.splitlines() if ln.strip() and not ln.startswith("#")), "See referee report.")
        qed_tool.record_milestone(output_dir, "verify_fail", f"Round {rnd}: referee requested revisions", first_line[:200], branch=branch)
        board.post(output_dir, f"verifier@{branch}", f"Loose Mode round {rnd} FAIL — feeding critique back into warm session.", type="event", parse_mentions=False)

    return None


async def run_loose_prover(
    *,
    problem_file: str,
    output_dir: str,
    config: dict,
    prompts_dir: str,
    claude_opts: dict,
    tracker=None,
) -> str | None:
    """Entry point for Loose Mode proving (single persistent session or K parallel sessions)."""
    os.makedirs(_loose_dir(output_dir), exist_ok=True)
    n_branches = max(1, int(((config.get("decomposition") or {}).get("parallel") or {}).get("branches", 1)))
    prev = load_state(output_dir)
    _save_state(output_dir, {
        **prev,
        "mode": "loose",
        "branches": n_branches,
        "started_at": prev.get("started_at") or time.strftime("%Y-%m-%d %H:%M:%S"),
        "status": "running",
        "verified": False,
    })

    ideas_path = await _run_optional_brainstorm(
        output_dir=output_dir,
        problem_file=problem_file,
        prompts_dir=prompts_dir,
        config=config,
        claude_opts=claude_opts,
        tracker=tracker,
    )
    if ideas_path == "HITL_PAUSED":
        _save_state(output_dir, {**load_state(output_dir), "status": "awaiting_approval"})
        return None

    if n_branches == 1:
        verified = await _run_branch(
            branch="main",
            branch_idx=0,
            output_dir=output_dir,
            problem_file=problem_file,
            ideas_path=ideas_path,
            prompts_dir=prompts_dir,
            config=config,
            claude_opts=claude_opts,
            tracker=tracker,
        )
    else:
        stop_event = asyncio.Event()
        tasks = [
            asyncio.create_task(
                _run_branch(
                    branch=f"b{i + 1}",
                    branch_idx=i,
                    output_dir=output_dir,
                    problem_file=problem_file,
                    ideas_path=ideas_path,
                    prompts_dir=prompts_dir,
                    config=config,
                    claude_opts=claude_opts,
                    tracker=tracker,
                    stop_event=stop_event,
                )
            )
            for i in range(n_branches)
        ]
        verified = None
        limit_exc = None
        crashed: list[Exception] = []
        pending = set(tasks)
        try:
            while pending and not verified and not limit_exc:
                done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
                for t in done:
                    try:
                        res = t.result()
                    except UsageLimitError as exc:
                        limit_exc = limit_exc or exc
                        stop_event.set()
                        continue
                    except Exception as exc:
                        crashed.append(exc)
                        continue
                    if res and not verified:
                        verified = res
                        stop_event.set()
        finally:
            for p in pending:
                p.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)
        if limit_exc and not verified:
            raise limit_exc
        if crashed and not verified:
            raise crashed[0]

    _save_state(output_dir, {
        **load_state(output_dir),
        "status": "completed" if verified else "failed",
        "verified": bool(verified),
        "finished_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    })
    return verified

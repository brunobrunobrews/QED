"""Loose Mode — unhobbled frontier mathematician prover ("working with the model").

Replaces rigid decomposition plans, split-prover XML locks, and cold-start
regulator retries with a lightweight 4-stage pipeline:
  Stage 0 (optional): 3-strategist brainstorm -> strategies/IDEAS.md (inspiration only)
  Stage 1: One persistent Key Prover session with direct tools (Bash/Python,
           Read/Write/Edit, WebSearch, qed_tool.py verify / ask-human / checkpoint)
  Stage 1b: Independent fresh-context referee gate; critiques feed right back into
            the SAME warm resumed session (--resume) up to max_verify_rounds
  Stage 2/3: Handled by pipeline.py (Proof Writeup & Simplification + Summary)
"""

from __future__ import annotations

import prompt_text
import agent_runner
import loose_research
import model_runner
import safe_stop
import json
import os
from pathlib import Path
import time
from typing import Any

import board
import hitl
import ledger
import proof_writeup
import qed_tool
import strategies
import strategist_panel
from model_runner import set_stage
from proof_writeup import claude_opts_for_role
import roles
import settings

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOOSE_SKILL_PATH = os.path.join(REPO_ROOT, "prompts", "guides", "loose_math.md")


async def _run_logged(output_dir: str, author: str, snapshot_roots: list[str] | None = None, **kw) -> str:
    """Invoke the installed agent runner and record provenance cleanly in ledger.jsonl."""
    call_name = str(kw.get("call_name") or author)
    roots = snapshot_roots or [os.path.join(output_dir, "loose")]
    before = ledger.snapshot(roots)
    started = time.time()
    ok = True
    try:
        return await agent_runner.call(**kw)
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
            model = str((kw.get("loose_session") or {}).get("session_model") or (kw.get("agent_role_cfg") or {}).get("model") or "")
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
    scfg = settings.strategist(config)
    count = settings.count(output_dir, "strategists", scfg["count"])
    role_cfg = roles.agent(config, "strategist")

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
            min_strategies=scfg["min_strategies"],
            max_strategies=scfg["max_strategies"],
            run_agent_fn=lambda **kw: _run_logged(output_dir, "strategist", **kw),
            load_prompt_fn=_load_prompt,
            instructions_fn=lambda o, role: "",
            claude_opts_for_role_fn=lambda c, r: claude_opts_for_role(c, r, output_dir),
            tracker=tracker,
        )
    else:
        role_cfg = roles.seat(config, 1)
        # Single strategist fast inspiration note
        out_map = strategies.map_file(output_dir)
        opts = claude_opts_for_role(config, role_cfg, output_dir) if role_cfg.get("provider") == "claude" else claude_opts
        prompt = prompt_text.load("loose/strategist", problem_file=problem_file,
                                  brief=os.path.join(output_dir, "human_help", "strategist_brief.md"), ideas=ideas)
        reply = await _run_logged(
            output_dir, "strategist",
            agent_role_cfg=role_cfg, prompt=prompt, working_dir=output_dir,
            config=config, claude_opts=opts, tracker=tracker, call_name="strategist_1_ideas",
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


def revision_prompt(*, problem_file, proof_file, prev_report, work_dir, workspace_db, qed_tool_path,
                    g_note="", context="") -> str:
    """A live provider change can turn any revision into a cold start, so a
    revision repeats the human brief and ideas the first round gave."""
    return prompt_text.load(
        "loose/revisions#revision", problem_file=problem_file, proof_file=proof_file,
        prev_report=prev_report, work_dir=work_dir, workspace_db=workspace_db,
        qed_tool_path=qed_tool_path, g_note=g_note) + context


async def _run_branch(
    *,
    branch: str,
    output_dir: str,
    problem_file: str,
    ideas_path: str,
    prompts_dir: str,
    config: dict,
    claude_opts: dict,
    tracker=None,
) -> str | int | loose_research.Gate | None:
    """Run one persistent Loose Mode prover + independent verification loop."""
    lcfg = config.get("loose") or {}
    max_rounds = max(1, int(lcfg.get("max_verify_rounds", 5)))
    max_cost = float(lcfg.get("max_cost_usd", 0) or 0)

    prover_role = roles.agent(config, "key_prover")
    verifier_role = roles.apply_tier(config, lcfg.get("verifier") or {}, default_tier="architect")

    work_dir = os.path.join(_loose_dir(output_dir), branch)
    os.makedirs(work_dir, exist_ok=True)
    workspace_db = qed_tool.init_db(output_dir, "loose")
    proof_file = os.path.join(output_dir, "proof.md") if branch == "main" else os.path.join(work_dir, "proof.md")
    qed_tool_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "qed_tool.py")
    loose_skill = _read(LOOSE_SKILL_PATH)

    brief_path = os.path.join(output_dir, "human_help", "strategist_brief.md")
    brief_text = _read(brief_path).strip()
    brief_section = f"\nHuman brief (`{brief_path}`):\n{brief_text}\n" if brief_text else ""

    ideas_section = ""
    if ideas_path and os.path.isfile(ideas_path):
        ideas_section = (
            "\n" + prompt_text.load("loose/revisions#ideas", ideas_path=ideas_path) + "\n"
        )

    # Restore branch session & round progress on crash resume
    prev_state = load_state(output_dir)
    prev_branches = dict(prev_state.get("branch_state") or {})
    bstate = dict(prev_branches.get(branch) or {})
    import hashlib
    candidate = _read(proof_file)
    if bstate.get("verified") and candidate.strip():
        fingerprint = hashlib.sha256(candidate.encode()).hexdigest()
        if bstate.get("verified_digest") == fingerprint or (
                not bstate.get("verified_digest") and not Path(output_dir,"research","handoff.json").exists()):
            return candidate
        # A different mode can write proof.md. Never reuse a verdict for changed text.
        bstate["last_completed_round"] = max(0,int(bstate.get("last_completed_round",1))-1)
        bstate["pending_verification"] = bstate["last_completed_round"] + 1
        bstate["verified"] = False
    session = {key: bstate.get(key) for key in ("session_id", "session_model", "session_started")}
    start_round = max(1, int(bstate.get("last_completed_round", 0)) + 1)

    def _persist_branch(**patch: Any) -> None:
        st = load_state(output_dir)
        bs = dict(st.get("branch_state") or {})
        cur = dict(bs.get(branch) or {})
        cur.update(patch)
        bs[branch] = cur
        st["branch_state"] = bs
        _save_state(output_dir, st)

    renewal = Path(output_dir, "research", "renewal.json")
    generation = str(renewal.stat().st_mtime_ns) if renewal.is_file() else ""
    if generation and generation != bstate.get("renewal") and start_round > max_rounds:
        _persist_branch(renewal=generation, renewal_limit=start_round + max_rounds - 1)
        max_rounds += start_round - 1
    elif generation and generation == bstate.get("renewal"):
        max_rounds = max(max_rounds, bstate.get("renewal_limit", 0))
    _persist_branch(last_completed_round=start_round - 1,verified=False)

    is_claude = prover_role.get("provider", "claude") == "claude"
    snap_roots = [work_dir]

    for rnd in range(start_round, max_rounds + 1):
        cur_cost = float((getattr(tracker, "totals", {}) or {}).get("cost_usd", getattr(tracker, "total_cost_usd", 0.0))) if tracker else 0.0
        if max_cost > 0 and cur_cost >= max_cost:
            qed_tool.record_milestone(output_dir, "budget", f"Stopped at cost ceiling (${cur_cost:.2f} >= ${max_cost:.2f})", branch=branch)
            return None

        if rnd > 1 and hitl.should_pause(output_dir, config, "revision", f"loose_revision_{rnd}"):
            return rnd
        research_round = loose_research.Round(output_dir, branch, rnd)
        correction = ""
        # A safe stop between drafting and verification must not repeat the prover.
        while bstate.get("pending_verification") != rnd or not _read(proof_file).strip():
            gate = await research_round.execute(config, prompts_dir, claude_opts, tracker)
            if gate:
                return gate
            await safe_stop.checkpoint()
            set_stage(f"loose proving (round {rnd})")
            qed_tool.record_milestone(output_dir, "proving", f"Round {rnd}: mathematician working", branch=branch)
            board.post(output_dir, f"key_prover@{branch}", f"Loose Mode round {rnd} started.", type="event", parse_mentions=False)

            if rnd == 1:
                prompt = _load_prompt(
                    prompts_dir,
                    "loose/loose_prover.md",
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
                prompt = revision_prompt(
                    problem_file=problem_file, proof_file=proof_file,
                    prev_report=prev_report, work_dir=work_dir, workspace_db=workspace_db,
                    qed_tool_path=qed_tool_path, g_note=g_note,
                    context=brief_section + ideas_section)


            if bstate.get("progress_round") == rnd:
                note = _read(os.path.join(work_dir, f"progress_round_{rnd}.md"))
                if note:
                    prompt += ("\n\n" + prompt_text.load("loose/revisions#resume") + "\n" + note[:12000])
            prompt += "\n\n" + research_round.instructions() + "\n" + correction
            prompt += safe_stop.loose_instruction(branch)
            base_opts = claude_opts_for_role(config, prover_role, output_dir) if is_claude else dict(claude_opts)
            reply = await _run_logged(
                output_dir,
                f"key_prover@{branch}",
                snapshot_roots=snap_roots,
                agent_role_cfg=prover_role,
                prompt=prompt,
                working_dir=output_dir,
                config=config,
                claude_opts=base_opts,
                loose_session=session,
                tracker=tracker,
                call_name=f"loose_prover_{branch}_r{rnd}",
                instructions=loose_skill,
            )
            _persist_branch(**session, current_round=rnd)
            reply = (reply or "").strip()
            import research_projects
            if reply.startswith("qed-return:") and research_projects.is_research_child(output_dir):
                summary = reply.removeprefix("qed-return:").strip()
                if summary:
                    research_projects.report(output_dir,summary,"Loose research handoff")
            request = loose_research.parse(reply)
            if request is not None:
                correction = research_round.submit(request)
                await safe_stop.checkpoint()
                continue
            marked = reply.partition("\n")[0].strip() in (safe_stop.PAUSED, safe_stop.READY)
            if marked or safe_stop.requested(output_dir, model_runner.run_id()):
                set_stage("saving Loose Mode progress")
                note = reply if marked else await safe_stop.save_progress(
                    output_dir, branch, rnd, session, config, tracker, reply)
                ready = note.partition("\n")[0].strip() == safe_stop.READY
                # A checkpoint is never itself the proof. Preserve a completed
                # response separately when the prover returned it inline.
                if ready and not marked and reply and not _read(proof_file).strip():
                    _write(proof_file, reply)
                ready = ready and bool(_read(proof_file).strip())
                if not note:
                    note = "No model checkpoint available. Inspect the saved workspace before continuing."
                if not marked and not ready and reply:
                    note += "\n\nLast prover response:\n" + reply
                filename = safe_stop.write_progress(work_dir, rnd, note)
                _persist_branch(progress_round=rnd, pending_verification=rnd if ready else None)
                board.post(output_dir, f"key_prover@{branch}",
                           f"Safe Stop: round {rnd} checkpoint saved in loose/{branch}/{filename}.",
                           type="event", parse_mentions=False)
                # Abort may arrive while the model is still preparing its note.
                # Resume the same round without treating that note as a proof.
                await safe_stop.checkpoint()
                if ready:
                    break
                bstate.update(progress_round=rnd, pending_verification=None)
                continue
            _persist_branch(progress_round=None)

            if not _read(proof_file).strip() and (reply or "").strip():
                _write(proof_file, reply)

            if _read(proof_file).strip():
                _persist_branch(pending_verification=rnd)
            break


        if not _read(proof_file).strip():
            qed_tool.record_milestone(output_dir, "verify_fail", f"Round {rnd}: no proof written", branch=branch)
            _persist_branch(last_completed_round=rnd)
            continue

        # --- Stage 1b: Independent Fresh-Context Referee Gate ---
        set_stage(f"verifying (round {rnd})")
        report_file = os.path.join(work_dir, f"referee_round_{rnd}.md")
        qed_tool.record_milestone(output_dir, "verifying", f"Round {rnd}: independent referee checking proof", branch=branch)

        reviewed = _read(proof_file)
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

        if passed and reviewed == _read(proof_file):
            _persist_branch(last_completed_round=rnd, pending_verification=None, verified=True,
                            verified_digest=hashlib.sha256(reviewed.encode()).hexdigest())
            qed_tool.record_milestone(output_dir, "verified", f"Round {rnd}: proof verified (PASS)", report_file, branch=branch)
            board.post(output_dir, f"verifier@{branch}", f"Loose Mode proof verified on round {rnd}.", type="event", parse_mentions=False)
            return reviewed

        import research_landscape
        research_landscape.review_evidence(output_dir, f"loose-{branch}-{rnd}", report_text, "key_prover", branch)
        await research_landscape.refresh(output_dir, config, tracker)
        _persist_branch(last_completed_round=rnd, pending_verification=None, verified=False)
        first_line = next((ln.strip() for ln in report_text.splitlines() if ln.strip() and not ln.startswith("#")), "See referee report.")
        qed_tool.record_milestone(output_dir, "verify_fail", f"Round {rnd}: referee requested revisions", first_line, branch=branch)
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
    """Resume one lead, retaining the b1 checkpoint of older parallel projects."""
    os.makedirs(_loose_dir(output_dir), exist_ok=True)
    prev = load_state(output_dir)
    _save_state(output_dir, {
        **prev,
        "mode": "loose",
        "branches": 1,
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

    previous = prev.get("branch_state") or {}
    first = "b1" if "b1" in previous and "main" not in previous else "main"
    try:
        verified = await _run_branch(
            branch=first, output_dir=output_dir, problem_file=problem_file,
            ideas_path=ideas_path, prompts_dir=prompts_dir, config=config, claude_opts=claude_opts,
            tracker=tracker)
        if not verified:
            await safe_stop.checkpoint()
    except (safe_stop.SafeStop, Exception):
        _save_state(output_dir, {**load_state(output_dir), "status": "stopped"})
        raise
    if isinstance(verified, (int, loose_research.Gate)):
        review = verified if isinstance(verified, loose_research.Gate) else loose_research.Gate(
            "revision", f"loose_revision_{verified}",
            f"Review referee feedback before Loose Mode revision round {verified}.")
        hitl.trigger_gate(output_dir, review.kind, review.key, review.summary)
        _save_state(output_dir, {**load_state(output_dir), "status": "awaiting_approval"})
        return None
    if verified:
        _write(os.path.join(output_dir, "proof.md"), verified)

    _save_state(output_dir, {
        **load_state(output_dir),
        "status": "completed" if verified else "failed",
        "verified": bool(verified),
        "finished_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    })
    return verified

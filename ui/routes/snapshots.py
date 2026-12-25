"""Project snapshot, stage flow, routes, proof view, activity, and fork builders."""
from __future__ import annotations

import asyncio
import datetime
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import urllib.parse

import yaml
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response

import action_captions
import agents_panel
from shared import assignment_directory
from modes.tight import attempt_store
from shared import board
from modes.tight import branches
from modes.tight import chair_actions
from modes.tight import chair_control
import constellation
from shared import decision_inbox
import diff_view
from shared import family_chair
from shared import flow_events
import graphs
import guidance
from shared import hitl
from store import jobs as hybrid_store
from shared import interim_report
from shared import knowledge
from shared import lemma_bank
from shared import live_mail
from shared import locks
import methodologist
from shared import model_handoff
from shared import model_runner
from shared import private_review
from shared import prompt_text
import refutation_review
from shared import roles
import run_control
import run_watch
from shared import safe_stop
from modes.tight import selection
from shared import settings
from modes.tight import strategies
import subproject_manager
from shared import subprojects
import telemetry
import tex
from shared.model_runner import USAGE_LIMIT_FILE, clear_usage_limit, redact_config
from process_manager import clear_completion_markers, get_resume_options
from routes.progress_scan import parse_smoke_test_status, scan_progress
from utils import DEFAULT_OUTPUT_ROOT, list_attempt_dirs, read_file, write_file


def _s():
    return sys.modules["server"]


def _build_stage_flow(out_dir: str, scan: dict, hb: dict, running: bool, has_map: bool, cfg: dict) -> dict:
    """Graphical 6-stage flow: Survey -> Map Routes -> Plan -> Prove -> Verify -> Proved."""
    st_label = (scan["decomposition_state"].get("state_label") or "").upper()
    has_plans = bool(graphs.plans(out_dir))
    has_proofs = any(p["proof_md"] for a in scan["attempts"] for r in a["revisions"] for p in r["proofs"])
    has_verif = any(
        (p["structural_verification"] or p["detailed_verification"])
        for a in scan["attempts"] for r in a["revisions"] for p in r["proofs"]
    )
    proved = bool(scan["proof_succeeded"])

    active_key = ""
    if running:
        if hb.get("state") == "starting":
            active_key = "survey"
        elif st_label == "STRATEGIZING":
            active_key = "routes"
        elif st_label == "DECOMPOSING":
            active_key = "plan"
        elif st_label in ("PROVING", "PROVING_KEY_STEPS"):
            active_key = "prove"
        elif st_label.startswith(("VERIFYING", "VERDICT")) or st_label == "REGULATING":
            active_key = "verify"
        elif proved:
            active_key = "done"
        elif not scan["survey_complete"]:
            active_key = "survey"
        elif not has_plans:
            active_key = "plan"
        else:
            active_key = "prove"

    active_calls = hb.get("active") or []
    live_detail = ""
    if running and active_calls:
        first = active_calls[0]
        rname = agents_panel.title(agents_panel.role_of(first.get("call", "")), cfg, "Agent")
        elapsed = telemetry.fmt_duration(time.time() - float(first.get("started") or time.time()))
        live_detail = f"{rname} · {elapsed}" + (f" (+{len(active_calls) - 1})" if len(active_calls) > 1 else "")
    elif running and hb.get("state") == "starting":
        live_detail = "Checking models…"

    stages = [
        {"key": "survey", "label": "Survey", "done": bool(scan["survey_complete"] or has_map or has_plans), "active": active_key == "survey"},
        {"key": "routes", "label": "Map Routes", "done": bool(has_map), "active": active_key == "routes"},
        {"key": "plan", "label": "Plan", "done": bool(has_plans), "active": active_key == "plan"},
        {"key": "prove", "label": "Prove", "done": bool(has_proofs), "active": active_key == "prove"},
        {"key": "verify", "label": "Verify", "done": bool(proved or has_verif), "active": active_key == "verify"},
        {"key": "done", "label": "Proved", "done": bool(proved), "active": active_key == "done"},
    ]
    done_n = sum(1 for s in stages if s["done"])
    pct = 100 if proved else round(100 * done_n / len(stages))
    return {"stages": stages, "percent": pct, "proved": proved, "live_detail": live_detail}


def _current_routes(out_dir: str, cards: list[dict]) -> list[str]:
    """Strategies in progress: those a live branch is on, and those marked active
    or waiting for a child project. Smallest strategy number first."""
    known = {c["id"] for c in cards}
    current: list[str] = [c["id"] for c in cards if c["status"] in ("active", "waiting for child")]
    try:
        reg = branches.registry(out_dir)["branches"]
    except Exception:
        reg = {}
    for name in sorted(reg, key=lambda n: int(n[1:]) if n[1:].isdigit() else 0):
        b = reg[name]
        if b.get("status") == "done" or not b.get("attempts"):
            continue
        sid = subproject_manager.current_strategy(out_dir, b["attempts"][-1])
        if sid in known and sid not in current:
            current.append(sid)
    return sorted(current, key=_strategy_number)


def _strategy_number(sid: str) -> tuple[int, str]:
    """ST2 before ST10: order strategy ids by their number."""
    m = re.search(r"(\d+)$", sid)
    return (int(m.group(1)) if m else 1 << 30, sid)


def _build_routes(out_dir: str) -> dict:
    """Graphical route cards + per-route step DAG + lemma bank + under-the-hood data."""
    has_map = os.path.exists(strategies.map_file(out_dir))
    m = strategies.load_map(out_dir) if has_map else {}
    stat = strategies.statuses(out_dir) if has_map else {}
    avail = graphs.plans(out_dir)
    latest_rev: dict[int, int] = {}
    for a, r in avail:
        latest_rev[a] = max(r, latest_rev.get(a, 0))

    try:
        ctxs = selection.load(out_dir)["contexts"]
    except Exception:
        ctxs = {}

    level_name = {1: "Local repair", 2: "Lemma + support", 3: "Untested lemma",
                  4: "Open idea", 5: "Theorem-strength gap", 6: "False claim"}

    cards = []
    waiting = {r["strategy"] for r in subprojects.requests(out_dir) if r["state"] in subprojects.WAITING}
    for i, s in enumerate(m.get("strategies") or []):
        sid = s["id"]
        v = stat.get(sid, {"status": "untried", "attempts": [], "judgments": [], "rewards": [], "note": ""})
        status = "waiting for child" if sid in waiting else v.get("status", "untried")
        # Build step-dot strip & mini-DAG from the route's latest attempt plan
        steps_summary = []
        dag_nodes = []
        dag_edges = []
        att_list = v.get("attempts") or []
        if att_list:
            last_a = att_list[-1]
            if last_a in latest_rev:
                ps = graphs._plan_state(out_dir, last_a, latest_rev[last_a])
                plan = ps["plan"]
                raw_steps = [x for x in (plan.get("steps") or []) if isinstance(x, dict) and x.get("id") is not None]
                keys = {str(k) for k in (plan.get("key_steps") or [])} | {
                    str(x["id"]) for x in raw_steps if x.get("is_key_step")
                }
                for stp in raw_steps:
                    st_id = str(stp["id"])
                    if ps["accepted"]:
                        st_s = "verified"
                    elif st_id in ps["failing"]:
                        st_s = "failing"
                    elif st_id in ps["blocked"]:
                        st_s = "blocked"
                    elif st_id in ps["key_proved"]:
                        st_s = "proved"
                    else:
                        st_s = "pending"
                    steps_summary.append({"id": st_id, "status": st_s, "is_key": st_id in keys})
                    dag_nodes.append({
                        "id": st_id,
                        "statement": tex.auto(str(stp.get("statement") or "")),
                        "status": st_s,
                        "is_key": st_id in keys,
                        "inputs": [str(x) for x in (stp.get("inputs") or [])],
                    })
                    for inp in stp.get("inputs") or []:
                        dag_edges.append([str(inp), st_id])

        judgments = [strategies.full_report(out_dir, sid, j) for j in v.get("judgments") or []]
        last_j = judgments[-1] if judgments else {}
        rewards = [float(r.get("reward", 0.0)) for r in (v.get("rewards") or [])]
        best_reward = max(rewards) if rewards else 0.0
        pred = None

        cards.append({
            "id": sid,
            "color": constellation.PALETTE[i % len(constellation.PALETTE)],
            "name": _safe_tex(str(s.get("name") or sid)),
            "family": s.get("family") or "",
            "status": status,
            "known_failed": bool(s.get("known_failed")),
            "proposed_by": str(s.get("proposed_by") or ""),
            "endorsements": s.get("endorsements"),
            "dissent": _safe_tex(str(s.get("dissent") or "")),
            "promise": s.get("promise"),
            "cost": s.get("cost"),
            "core_idea": tex.auto(str(s.get("core_idea") or "")),
            "main_obstacle": tex.auto(str(s.get("main_obstacle") or "")),
            "prior_art": tex.auto(str(s.get("prior_art") or "")),
            "novelty": tex.auto(str(s.get("novelty") or "")),
            "kill_criteria": tex.auto(str(s.get("kill_criteria") or "")),
            "outline": [tex.auto(str(x)) for x in (s.get("outline") or [])],
            "attempts": att_list,
            "rewards": rewards,
            "progress_pct": 100 if status == "succeeded" else round(100 * best_reward),
            "predicted": pred,
            "gap_level": level_name.get((ctxs.get(sid) or {}).get("level"), ""),
            "last_verdict": last_j.get("verdict", ""),
            "blocker": tex.auto(str((v.get("note") if status == "paused" else last_j.get("gap"))
                                    or v.get("note") or "")),
            "strongest": tex.auto(str(last_j.get("strongest") or "")),
            "judgments": judgments,
            "steps": steps_summary,
            "dag": {"nodes": dag_nodes, "edges": dag_edges},
        })

    # Lemma bank (lives alongside mathematical Routes instead of hidden in Board)
    try:
        raw_bank = lemma_bank.load(out_dir)
    except Exception:
        raw_bank = []
    lemmas = [
        {
            "id": l["id"],
            "kind": lemma_bank.KIND_LABEL.get(l.get("kind", "lemma"), "lemma"),
            "status": l.get("status", "proposed"),
            "scope": l.get("scope", "general"),
            "author": l.get("author", ""),
            "source": l.get("source") or {},
            "address": f"qed:bank/{l['id']}",
            "statement": tex.auto(str(l.get("statement") or "")),
            "passing": len(l.get("used_in_passing") or []),
            "failing": len(l.get("used_in_failing") or []),
        }
        for l in raw_bank if l.get("status") != "archived"
    ]

    pit_raw = read_file(strategies.pitfalls_file(out_dir))
    pitfalls = [
        tex.auto(ln.lstrip("-* ").strip())
        for ln in pit_raw.splitlines() if re.match(r"^\s*[-*]\s+\S", ln)
    ]
    raw_assumptions = m.get("shared_assumptions") or []
    assumptions = [
        a if isinstance(a, dict) else {"assumption": str(a)}
        for a in raw_assumptions if isinstance(a, (dict, str)) and str(a).strip()
    ]
    families = [f for f in (m.get("families") or []) if isinstance(f, dict)]

    try:
        from shared import strategist_panel
        panel_info = strategist_panel.load_summary(out_dir)
    except Exception:
        panel_info = {}

    return {
        "has_map": has_map,
        "current": _current_routes(out_dir, cards) if has_map else [],
        "tried": sum(1 for c in cards if c["attempts"]),
        "total": len(cards),
        "cards": cards,
        "lemmas": lemmas,
        "pitfalls": pitfalls,
        "assumptions": assumptions,
        "families": families,
        "progress_log": strategies.progress_log(out_dir) if has_map else [],
        "panel": panel_info,
    }


def _repair_latex_ctrl(text: str) -> str:
    """Repair accidental Python string-escape control chars in saved problem.tex files."""
    if not text:
        return ""
    text = text.replace("\x08egin", r"\begin")
    text = text.replace("\x0crac", r"\frac")
    text = text.replace("\x0dight", r"\right")
    text = text.replace("\night", r"\right")
    text = re.sub(r"(?<=[\s}0-9])ight(?=[)\]])", r"\\right", text)
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)


def _safe_tex(text: str) -> str:
    """Render LaTeX safely without double-wrapping already delimited $...$ spans."""
    s = _repair_latex_ctrl(text or "")
    if not s:
        return ""
    return tex.md(s) if "$" in s else tex.auto(s)


def _parse_proof_steps(proof_dir: str, plan: dict | None, plan_state: dict | None) -> list[dict]:
    """Turn proof.md + verification reports + prover_response into scannable step cards."""
    proof_md = read_file(os.path.join(proof_dir, "proof.md"))
    secs = diff_view.split_sections(proof_md)
    detailed = diff_view.parse_verifier_findings(read_file(os.path.join(proof_dir, "detailed_verification.md")))
    structural = diff_view.parse_verifier_findings(read_file(os.path.join(proof_dir, "structural_verification.md")))
    responses = diff_view.parse_prover_responses(read_file(os.path.join(proof_dir, "prover_response.md")))

    plan_steps = {}
    keys: set[str] = set()
    if isinstance(plan, dict):
        keys = {str(k).upper() for k in (plan.get("key_steps") or [])}
        for s in plan.get("steps") or []:
            if isinstance(s, dict) and s.get("id") is not None:
                sid = diff_view.step_id(str(s["id"])) or str(s["id"]).upper()
                plan_steps[sid] = s
                if s.get("is_key_step"):
                    keys.add(sid)

    failing = {diff_view.step_id(x) or x.upper() for x in ((plan_state or {}).get("failing") or set())}
    blocked = {diff_view.step_id(x) or x.upper() for x in ((plan_state or {}).get("blocked") or set())}
    accepted = bool((plan_state or {}).get("accepted"))

    cards = []
    for title, body in secs:
        if title.strip().lower() in ("problem statement", "preamble"):
            continue
        sid = diff_view.step_id(title)
        fnd = detailed.get(sid) or structural.get(sid) or {}
        rsp = responses.get(sid)
        pstep = plan_steps.get(sid) or {}

        # Extract concise claim line if present
        claim_m = re.search(r"\*\*Claim:\*\*\s*(.+?)(?:\n\n|\n\*\*Proof|\Z)", body, re.S)
        claim = " ".join(claim_m.group(1).split()) if claim_m else (str(pstep.get("statement") or ""))
        if not claim:
            first_para = next((p.strip() for p in body.split("\n\n") if p.strip()), "")
            claim = first_para

        verdict_up = (fnd.get("verdict") or "").upper()
        if accepted or verdict_up == "PASS":
            status = "verified"
        elif sid and sid in failing or verdict_up == "FAIL" or fnd.get("kind") == "Critical Error":
            status = "failing"
        elif sid and sid in blocked or fnd.get("kind") == "Justification Gap":
            status = "gap"
        else:
            status = "pending"

        cards.append({
            "step_id": sid or title[:24],
            "title": _safe_tex(title),
            "claim": _safe_tex(claim),
            "body": _safe_tex(body),
            "status": status,
            "is_key": bool(sid and sid in keys),
            "deps": [str(x) for x in (pstep.get("inputs") or [])],
            "verifier_verdict": fnd.get("verdict") or "",
            "verifier_kind": fnd.get("kind") or "",
            "verifier_issues": _safe_tex(fnd.get("issues") or ""),
            "prover_response": rsp,
        })
    return cards


def _build_proof_view(out_dir: str, scan: dict) -> dict:
    """Structured Proof lens: stepper of attempts/proofs, visual step cards, final proof, raw files."""
    proofs_flat = []
    prev_rel: str | None = None
    prev_label: str | None = None

    for att in scan["attempts"]:
        a_num = att["num"]
        sid = strategies.assigned(out_dir, a_num) or ""
        for rev in att["revisions"]:
            r_num = rev["num"]
            ps = graphs._plan_state(out_dir, a_num, r_num)
            plan = ps["plan"]
            for prf in rev["proofs"]:
                p_num = prf["num"]
                pdir = prf["dir"]
                rel = os.path.relpath(pdir, out_dir).replace("\\", "/")
                tag = f"A{a_num}·R{r_num}·P{p_num}"
                steps = _parse_proof_steps(pdir, plan, ps) if prf["proof_md"] else []
                verified_cnt = sum(1 for x in steps if x["status"] == "verified")
                failing_cnt = sum(1 for x in steps if x["status"] == "failing")
                entry = {
                    "key": rel,
                    "tag": tag,
                    "attempt": a_num,
                    "revision": r_num,
                    "proof": p_num,
                    "strategy_id": sid,
                    "accepted": bool(ps["accepted"] and p_num == ps.get("proof")),
                    "checks": [
                        {"label": "Written", "done": bool(prf["proof_md"])},
                        {"label": "Structural", "done": bool(prf["structural_verification"])},
                        {"label": "Detailed", "done": bool(prf["detailed_verification"])},
                    ],
                    "verified_steps": verified_cnt,
                    "failing_steps": failing_cnt,
                    "total_steps": len(steps),
                    "steps": steps,
                    "prev_key": prev_rel if prf["proof_md"] else None,
                    "prev_tag": prev_label if prf["proof_md"] else None,
                    "raw_files": [
                        {"label": lbl, "rel": os.path.relpath(os.path.join(pdir, fn), out_dir).replace("\\", "/")}
                        for lbl, fn in (
                            ("proof.md", "proof.md"),
                            ("Structural report", "structural_verification.md"),
                            ("Detailed report", "detailed_verification.md"),
                            ("Regulator decision", "regulator_decision.md"),
                            ("Prover response", "prover_response.md"),
                            ("Scratchpad", "scratchpad.md"),
                        )
                        if os.path.exists(os.path.join(pdir, fn))
                    ],
                }
                proofs_flat.append(entry)
                if prf["proof_md"]:
                    prev_rel, prev_label = rel, tag

    # Project-level raw artifacts & logs (kept off the main math surface)
    project_raw = []
    for lbl, rel in (
        ("Config used", "config_used.yaml"),
        ("Status", "decomposition/STATUS.md"),
        ("Plan history", "decomposition/plan_history.md"),
        ("Decomposition log", "decomposition/log.txt"),
        ("Difficulty evaluation", "related_info/difficulty_evaluation.md"),
        ("Related work", "related_info/related_work.md"),
        ("Token usage report", "TOKEN_USAGE.md"),
        ("Pipeline stdout", "pipeline_stdout.log"),
    ):
        if os.path.exists(os.path.join(out_dir, rel)):
            project_raw.append({"label": lbl, "rel": rel})

    polished_raw = read_file(os.path.join(out_dir, "proof_polished.md"))
    verified_raw = read_file(os.path.join(out_dir, "proof_verified_raw.md"))
    proof_tex_raw = read_file(os.path.join(out_dir, "proof.tex"))
    writeup_status = {}
    try:
        ws_txt = read_file(os.path.join(out_dir, "writeup_log", "writeup_status.json"))
        if ws_txt.strip():
            writeup_status = json.loads(ws_txt)
    except ValueError:
        writeup_status = {}

    return {
        "proof_succeeded": bool(scan["proof_succeeded"]),
        "pipeline_complete": bool(scan["pipeline_complete"]),
        "difficulty": scan["difficulty"],
        "final_proof": tex.md(scan["final_proof"]) if scan["final_proof"].strip() else "",
        "polished_proof": tex.md(polished_raw) if polished_raw.strip() else "",
        "raw_verified_proof": tex.md(verified_raw) if verified_raw.strip() else "",
        "proof_tex": proof_tex_raw if proof_tex_raw.strip() else "",
        "writeup_status": writeup_status,
        "interim_reports": [dict(name=r["name"], text=tex.md(r["text"])) for r in interim_report.reports(out_dir)],
        "effort_summary": tex.md(read_file(os.path.join(out_dir, "proof_effort_summary.md"))) if os.path.exists(os.path.join(out_dir, "proof_effort_summary.md")) else "",
        "failure_analysis": tex.md(scan["failure_analysis"]) if scan["failure_analysis"].strip() else "",
        "smoke": parse_smoke_test_status(out_dir),
        "proofs": proofs_flat,
        "raw_files": project_raw,
    }


def _board_text(out_dir, message):
    """Restore old 160-character judge posts from their exact saved report."""
    text = message.get("text") or ""
    if (message.get("from") in ("strategy_judge", "orchestrator")
            and not (message.get("context") or {}).get("auto_summary")):
        m = re.fullmatch(r"(?:\[b\d+\] )?Strategy (ST\d+) after attempt (\d+): "
                         r"(VIABLE|BLOCKED|REFUTED|UNKNOWN)\. Gap: (.{1,160})", text, re.S)
        if m:
            sid, attempt, verdict, gap = m.groups()
            summary = dict(attempt=int(attempt), verdict=verdict, gap=gap)
            full = strategies.full_report(out_dir, sid, summary, board_post=True)
            text = text[:m.start(4)] + full["gap"]
    return tex.md(text)


def _assignment_mentions(out_dir):
    assigned = strategies.assignments(out_dir)
    labels = assignment_directory.describe(out_dir)
    for handle in reversed(labels):
        attempt = re.search(r"_a(\d+)_r", handle)
        yield {"name": handle, "desc": labels[handle], "kind": "agent",
               "strategy": assigned.get(attempt[1]) if attempt else None}


def _doing(job):
    """'mode / task', without repeating a mode the task already names ("Interview · @teacher")."""
    mode, task = job.get("mode") or "", job.get("task") or ""
    return task if not mode or task.lower().startswith(mode.lower()) else mode + " / " + task


def _flow_family(out_dir):
    """Follow reciprocal links only. Keep child events separate from parent accounting."""
    nodes, transfers, seen = [], {}, set()
    stack = [(str(out_dir), None)]
    while stack:
        root, parent = stack.pop()
        if root in seen:
            continue
        seen.add(root)
        history = board.read_all(root)
        if parent is not None:
            node = next(n for n in nodes if n["id"] == Path(root).name)
            node["messages"] = [dict(id=m.get("id"), at=agents_panel._ts(m), text=_s()._board_text(root, m),
                                     **{k:m.get(k) for k in ("from", "to", "type")}) for m in history]
        for msg in history:
            context = msg.get("context") or {}
            transfer = context.get("transfer")
            if (isinstance(transfer, dict) and isinstance(context.get("chair_dispatch"), str)
                    and all(isinstance(transfer.get(key), str) for key in ("source", "target"))):
                transfers[context["chair_dispatch"]] = dict(id=context["chair_dispatch"],
                    at=agents_panel._ts(msg), source=transfer["source"].split("/")[0],
                    target=transfer["target"].split("/")[0], test=transfer.get("test"))
        for row in subprojects.requests(root):
            if row["state"] == "released" or not subproject_manager.linked(row, root):
                continue
            path = subproject_manager.child_path(row)
            child = str(path)
            if child in seen:
                continue
            beat = _s().projects.heartbeat(child) or {}
            live = row["state"] == "started" and _s().projects.running(child) and not beat.get("ended")
            if not live or beat.get("state") == "quiet":
                beat = {**beat, "active": []}
            events = agents_panel.timeline_lanes(child, beat)["events"]
            from shared import research_projects
            nodes.append(dict(id=path.name, projectId=child, parent=parent, label=row["step"], mode=row.get("mode", "tight"),
                ephemeral=research_projects.ephemeral(row), state=row["state"], active=bool(live),
                created=row["created"], started=row.get("started"), owner=row.get("owner") or row["actor"],
                title=row["theorem"], returned=row["state"] == "returned" or (row["state"] == "parked" and bool(row.get("report"))),
                actions=flow_events.read(child),usage=agents_panel.flow_usage(child), events=events))
            stack.append((child, path.name))
    return dict(root=Path(out_dir).name, projects=nodes, transfers=list(transfers.values()))


def _build_activity(out_dir: str, cfg: dict, hb: dict, view: str | None = None) -> dict:
    """Graphical Activity lens: swimlanes, role grid, messages, comm edges, provenance calls.

    The action log and older messages are most of a long run's snapshot. A named view gets
    them only if it shows them; no view means everything.
    """
    if hb.get("state") == "quiet" or hb.get("ended"):
        hb = {**hb, "active": []}
    tl = agents_panel.timeline_lanes(out_dir, hb)
    for ev in tl["events"]:
        ev.update(agents_panel.assignment(ev, cfg))
        ev["color"] = graphs._role_color(ev["role"]) if ev["role"] != "summary" else graphs.H["mute"]
        if ev.get("active") and ev.get("waiting"):
            ev["active"] = False
            ev["waiting"] = True

    rows = agents_panel.agent_rows(out_dir, hb, cfg)
    work = []
    for row in rows:
        for active in row["active"]:
            work.append(dict(name=row["name"], mode=active["mode"], task=active["task"], subject=active["subject"],
                             waiting=bool(active.get("waiting_until")), elapsed=telemetry.fmt_duration(active["elapsed"]),
                             model=" ".join(v for v in (active.get("model"), active.get("effort")) if v)))
    for pending in _s()._PENDING_BOARD_CHATS.get(os.path.abspath(out_dir), []):
        role = pending["role"]
        label = pending.get("task") or f"Replying to Board message #{pending['id']}"
        work.append(dict(name=agents_panel.title(role, cfg), mode="BOARD", task=label,
                         elapsed=telemetry.fmt_duration(time.time() - pending["started"])))
    for r in rows:
        r["color"] = graphs._role_color(r["role"]) if r["role"] != "summary" else graphs.H["mute"]
        r["elapsed_text"] = telemetry.fmt_duration(r["seconds"]) if r["seconds"] else "—"
        if r["active"]:
            a0 = next((a for a in r["active"] if not a.get("waiting_until")), r["active"][0])
            r["mode"] = a0["mode"]
            all_waiting = all(bool(x.get("waiting_until")) for x in r["active"])
            w_ts = max((x.get("waiting_until") or 0 for x in r["active"]), default=0)
            w_hm = time.strftime("%H:%M", time.localtime(w_ts)) if w_ts else ""
            r["waiting"] = all_waiting
            r["waiting_until"] = w_hm
            if all_waiting:
                r["now_text"] = f"Quota limit — resumes at {w_hm}" if w_hm else "Waiting for quota reset"
                r["now_elapsed"] = ""
            else:
                r["now_text"] = _s()._doing(a0)
                r["now_elapsed"] = telemetry.fmt_duration(a0.get("elapsed", 0))
        elif r["last"]:
            r["now_text"] = _s()._doing(agents_panel.assignment(r["last"], cfg))
            r["now_elapsed"] = telemetry.fmt_duration(time.time() - r["last"]["ended"]) + " ago" if r["last"].get("ended") else ""
            r["waiting"] = False
            r["waiting_until"] = ""
        else:
            r["now_text"] = ""
            r["now_elapsed"] = ""
            r["waiting"] = False
            r["waiting_until"] = ""

    raw_msgs = board.read_all(out_dir)
    messages = []
    comm_counts: dict[tuple[str, str], dict] = {}
    for m in raw_msgs:
        mtype = "info" if interim_report.legacy_pause(m) else m.get("type", "info")
        frm = m.get("from", "agent")
        to_list = m.get("to") or []
        messages.append({
            "id": m.get("id"),
            "from": frm,
            "to": to_list,
            "type": mtype,
            "color": graphs._role_color(frm),
            "ts": (m.get("ts") or "")[11:],
            "at": agents_panel._ts(m),
            "refs": m.get("refs") or [],
            "reply_to": m.get("reply_to"),
            "text": _s()._board_text(out_dir, m),
            "context": dict(m.get("context") or {}),
        })
        if mtype != "event":
            for t in to_list or ["board"]:
                e = comm_counts.setdefault((frm, t), {"from": frm, "to": t, "count": 0, "types": set()})
                e["count"] += 1
                e["types"].add(mtype)

    comm_edges = [
        {"from": v["from"], "to": v["to"], "count": v["count"],
         "severity": "bad" if "escalation" in v["types"] else ("warn" if "cannot_follow" in v["types"] else "accent" if "question" in v["types"] else "neutral")}
        for v in comm_counts.values()
    ]
    comm_nodes = sorted({a for e in comm_edges for a in (e["from"], e["to"])})

    calls = [
        {
            "ts": (e.get("ts") or "")[11:],
            "author": "@" + (e.get("author") or ""),
            "role": agents_panel.call_role(e),
            "color": graphs._role_color(agents_panel.call_role(e)),
            "call": e.get("call", ""),
            "model": e.get("model", ""),
            "seconds": round(float(e.get("seconds") or 0.0), 1),
            "ok": bool(e.get("ok", True)),
            "artifacts": [a.get("address", "") for a in (e.get("artifacts") or []) if a.get("address")],
        }
        for e in reversed(_s().ledger.entries(out_dir))
    ]

    active_avatars = []
    for a in hb.get("active", []):
        if a.get("waiting_until"):
            continue
        role = agents_panel.call_role(a)
        rname = agents_panel.title(role, cfg)
        active_avatars.append({"initial": rname[:1].upper(), "name": rname, "color": graphs._role_color(role)})

    journal = hybrid_store.folder(out_dir)
    try:
        version = str(journal.stat().st_mtime_ns)
        # A resumed action can finish in place, and branch receipts live one level deeper.
        with os.scandir(journal) as entries:
            changed = max((e.stat().st_mtime_ns for e in entries if re.fullmatch(r"[1-9][0-9]{0,8}\.json",e.name)),
                          default=0)
        version += f":{changed}"
        receipts = journal / "branches"
        if receipts.is_dir():
            version += f":{receipts.stat().st_mtime_ns}"
    except OSError:
        version = "new" if settings.research(cfg)["chair_led"] else None

    return {
        "orchestrator": version,
        "methodologist": methodologist.snapshot(out_dir, cfg),
        "heartbeat": hb,
        "active_avatars": active_avatars,
        "work": work,
        "swimlane": tl,
        "familyFlow": _s()._flow_family(out_dir),
        "flowUsage": agents_panel.flow_usage(out_dir),
        **({"flowActions": flow_events.read(out_dir)} if view in (None, "activity") else {}),
        **({"flowHistory": [{k:m[k] for k in ("id","from","to","type","at","text")} for m in messages[:-160]]}
           if view in (None, "activity", "board") else {}),
        "agents": rows,
        "messages": list(reversed(messages[-160:])),
        "total_messages": len(raw_msgs),
        "queued_asks": [dict(item, sending=bool(item.get("sending") and _s().board_queue.starting(out_dir)
                                               and _s().projects.running(out_dir))) for item in _s().board_queue.pending(out_dir)],
        "can_ask_now": _s().board_queue.active(out_dir) and not _s().board_queue.starting(out_dir),
        "pending_replies": list(_s()._PENDING_BOARD_CHATS.get(os.path.abspath(out_dir), [])),
        "comm": {"nodes": [{"id": n, "color": graphs._role_color(n)} for n in comm_nodes], "edges": comm_edges},
        "calls": calls[:200],
    }


def _quick_controls(cfg: dict, out_dir=None) -> dict:
    q = _s().projects.quick(cfg)
    models = list(_s().projects.CATALOG)
    roles = []
    sc = int(q.get("strategist_count", 3))

    def _add_role(rid: str, label: str, desc: str) -> None:
        if q[rid] != "default" and q[rid] not in models:
            models.append(q[rid])
        prov = q[f"{rid}_provider"]
        model_id = q[f"{rid}_model_id"]
        effs = list(_s().projects.efforts(prov, model_id, cfg))
        if q[f"{rid}_effort"] not in effs and not model_id.endswith("-astra"):
            effs.append(q[f"{rid}_effort"])
        roles.append({
            "id": rid,
            "label": label,
            "model": q[rid],
            "model_id": q[f"{rid}_model_id"],
            "effort": q[f"{rid}_effort"],
            "efforts": [[e, _s().projects.effort_label(prov, e, model_id)] for e in effs],
            "help": desc,
        })

    loose = q["harness_mode"] == "loose"
    hybrid = q["harness_mode"] == "hybrid"
    category = _s().projects.HYBRID_CATEGORIES if hybrid else {}
    for role, description in _s().projects.ROLES.items():
        _add_role(role, *category.get(role, (role.capitalize(), description)))
    tiers = roles
    roles = []
    seats = ((cfg.get("decomposition") or {}).get("strategist") or {}).get("models") or []
    for i, lens in enumerate(_s().projects.strategist_lenses(sc), 1):
        pinned = i <= len(seats) and (seats[i-1] or {}).get("model")
        _add_role(f"strategist_{i}", f"Strategist {i}", lens)
        roles[-1].update(inherit="Strategist", source="Override" if pinned else "Strategist")

    for rid, (label, default) in _s().projects.AGENTS.items():
        if loose and rid == "loose_verifier":
            label = "Loose Referee / Writeup Verifier"
        if hybrid:
            label = agents_panel.HYBRID_NAME.get("strategist" if rid == "chair" else rid, label)
        tier = _s().projects.agent_tier(cfg, rid)
        named = lambda t: category.get(t, (t.capitalize(),))[0]
        desc = f"Follows {named(tier)}." if tier else "Independent model."
        if rid == "literature_survey":
            desc += " Surveys the literature before proof search."
        _add_role(rid, label, desc)
        roles[-1].update(agent=True, source=named(tier) if tier else "Override")
        if default:
            roles[-1]["inherit"] = named(default)

    used = list(dict.fromkeys(r["model"] for r in tiers + roles))
    summary = used[0] if len(used) == 1 else f"Models ({len(used)})"
    return {
        "roles": tiers,
        "agents": roles,
        "watcher_efforts": q["watcher_efforts"],
        "models": models,
        "summary": summary,
        "branches": q["branches"],
        "max_strategies_tried": q["max_strategies_tried"],
        "max_decompositions": q.get("max_decompositions", 3),
        "auto_plan_budget": q["auto_plan_budget"],
        "lightbulb": q["lightbulb"],
        **{k: q[k] for k in ("quota_only", "chair_led", "methodologist_auto", "communication_capacity", "opening_readings", "opening_peers", "methodologists", "method_watch", "method_review_every", *settings.LIVE_RESEARCH, "review_every", "seminar_chance")},
        "plan_budget": strategies.plan_budget(out_dir, cfg),
        "quota_brakes": _s().quota_brakes.snapshot(cfg, out_dir),
        "max_revisions": q.get("max_revisions", 2),
        "max_proof_attempts": q.get("max_proof_attempts", 3),
        "loose_verify_rounds": q.get("loose_verify_rounds", 5),
        "hitl_mode": q.get("hitl_mode", "auto"),
        "branch_capacity": q["branch_capacity"],
        "harness_mode": q.get("harness_mode", "tight"),
        "strategist_count": sc,
    }


def build_project_snapshot(out_dir: str, view: str | None = None) -> dict:
    cfg = _s().projects.config(out_dir)
    running = _s().projects.running(out_dir)
    status = _s().projects.status(out_dir)
    hb = _s().projects.heartbeat(out_dir, alive=running)
    scan = scan_progress(out_dir)
    started = (
        os.path.isdir(os.path.join(out_dir, "decomposition"))
        or os.path.isdir(os.path.join(out_dir, "related_info"))
        or os.path.isdir(os.path.join(out_dir, "loose"))
    )
    has_map = os.path.exists(os.path.join(out_dir, "strategies", "strategies.yaml"))
    raw_mode = str((cfg.get("prover") or {}).get("mode", "tight")).strip().lower()
    harness_mode = "loose" if raw_mode == "loose" else "hybrid" if settings.research(cfg)["chair_led"] else "tight"
    brief_raw = read_file(os.path.join(out_dir, "human_help", "strategist_brief.md"))

    try:
        from shared import qed_tool
        from modes.loose import prover as loose_prover
        from shared import strategist_panel
        loose_info = {
            "milestones": qed_tool.load_milestones(out_dir),
            "state": loose_prover.load_state(out_dir),
            "ideas": tex.md(read_file(strategist_panel.ideas_file(out_dir))) if os.path.isfile(strategist_panel.ideas_file(out_dir)) else "",
            "db": qed_tool.db_summary(out_dir),
        }
    except Exception:
        loose_info = {"milestones": [], "state": {}, "ideas": "", "db": {"exists": False, "tables": [], "total_rows": 0}}

    pause = strategies.paused(out_dir)
    if pause:
        pause = {**pause, "report_text": tex.md(read_file(pause.get("report", "")))}
    gate = hitl.active_gate(out_dir)
    if gate and gate.get("kind") == "plan" and gate.get("attempt") and gate.get("revision"):
        ppath = os.path.join(attempt_store.attempt_dir(out_dir, gate['attempt']), f"revision_{gate['revision']}", "decomposition.yaml"
        )
        gate = {**gate, "plan_yaml": read_file(ppath)}

    crash = None
    ended_str = str(hb.get("ended") or "")
    if not running and ended_str.startswith("crashed"):
        log_path = os.path.join(out_dir, "pipeline_stdout.log")
        tail = ""
        if os.path.isfile(log_path):
            try:
                lines = read_file(log_path).splitlines()
                tail = "\n".join(lines[-40:])
            except Exception:
                tail = ""
        crash = {"reason": ended_str, "stage": hb.get("stage", ""), "tail": tail}

    give_up = None
    if not running and not pause and not crash and status in ("No proof", "Failed") and harness_mode != "loose":
        attempts = list_attempt_dirs(out_dir)
        fa_path = os.path.join(out_dir, "decomposition", "failure_analysis.md")
        max_decomp = strategies.plan_budget(out_dir, cfg)["limit"]
        try:
            untried = strategies.untried_count(out_dir)
        except Exception:
            untried = 0
        give_up = {
            "attempts_used": len(attempts),
            "max_decompositions": max_decomp,
            "untried_strategies": untried,
            "reason": (
                f"{len(attempts)} fresh {'plan' if len(attempts) == 1 else 'plans'} completed without a verified proof"
                + (f" — {untried} mapped {'strategy' if untried == 1 else 'strategies'} still untried." if untried else ".")
            ),
            "failure_analysis": tex.md(read_file(fa_path)) if os.path.isfile(fa_path) else "",
        }

    institution = _s().hybrid_snapshot(out_dir,cfg)
    stage_flow = _s()._build_stage_flow(out_dir, scan, hb, running, has_map, cfg)
    if institution and harness_mode=="hybrid":
        import institution_panel
        stage_flow = institution_panel.stages(institution, stage_flow, running)
    return {
        "meta": {
            "id": os.path.abspath(out_dir),
            "name": _s().projects.name(out_dir),
            "folder": os.path.abspath(out_dir),
            "external": not _s()._local_project(out_dir),
            "status": status,
            "running": running,
            "started": started,
            "run_pid": _s().projects.pid(out_dir) if running else None,
            "loose_checkpoint": harness_mode == "loose" and hb.get("loose_checkpoint", False),
            **subproject_manager.stop_info(out_dir, hb),
            "stop_run": hb.get("switch_run") if hb.get("safe_stop") else None,
            "stopping": safe_stop.requested(out_dir, hb.get("switch_run")),
            "live_models": bool(hb.get("switch_run")),
            "live_plan_budget": bool(hb.get("live_plan_budget")),
            "live_strategy_controls": bool(hb.get("live_strategy_controls")),
            "live_agents": bool(hb.get("live_agents")),
            "live_timing": bool(hb.get("live_timing") and hb.get("switch_run")),
            "live_branches": bool(hb.get("live_branches")) and (
                harness_mode != "loose" and bool(((cfg.get("decomposition") or {}).get("strategist") or {}).get("enabled"))),
            "has_map": has_map,
            "harness_mode": harness_mode,
            "statement": _repair_latex_ctrl(
                re.sub(r"\\?(?:begin|end)\{[^}]*\}", " ", _repair_latex_ctrl(read_file(os.path.join(out_dir, "problem.tex")))).strip()
            ),
            "problem_tex": _repair_latex_ctrl(read_file(os.path.join(out_dir, "problem.tex"))),
            "can_reveal": os.name == "nt",
        },
        "stage_flow": stage_flow,
        "loose": loose_info,
        "graph": constellation.graph_data(out_dir),
        "routes": _s()._build_routes(out_dir),
        "proof": _s()._build_proof_view(out_dir, scan),
        "activity": _s()._build_activity(out_dir, cfg, hb, view),
        "telemetry": {
            "usage": telemetry.usage_summary(out_dir),
            "context": telemetry.active_context(out_dir),
            "quota": telemetry.quota_countdown(out_dir, alive=running),
            "inbox": telemetry.inbox_items(out_dir, running=running),
        },
        "controls": {
            "subprojects": subproject_manager.snapshot(out_dir, cfg),
            "steering": (subproject_manager.steering_controls(out_dir, cfg)
                         if has_map and status not in ("Complete", "Proof verified") else None),
            "quick": _s()._quick_controls(cfg, out_dir),
            "config": redact_config(cfg),
            "brief": _s()._brief_text(brief_raw),
            "attachments": _s()._attachments(out_dir),
            "prove_guidance": guidance.read(out_dir, "prove"),
            "verify_rules": guidance.read(out_dir, "verify"),
            "pause": pause if (pause and not running) else None,
            "give_up": give_up,
            "gate": gate if (gate and (not running or harness_mode=="hybrid")) else None,
            "institution": institution,
            "crash": crash,
            "resume_options": get_resume_options(out_dir) if started else [],
            "mentions": _s()._mentions(out_dir, cfg),
        },
    }


# ---------------------------------------------------------------------------
# Checkpoint forking (non-destructive Phase 3 capability)
# ---------------------------------------------------------------------------

def fork_project(out_dir: str, option: dict) -> str:
    """Copy a project up to a chosen checkpoint into a sibling folder, leaving the original intact."""
    orig_name = _s().projects.name(out_dir)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    base_slug = re.sub(r"_\d{8}-\d{6}$", "", os.path.basename(out_dir))
    dest = os.path.join(_s().projects.ROOT, f"{base_slug}_fork_{stamp}")
    shutil.copytree(
        out_dir,
        dest,
        ignore=shutil.ignore_patterns(".ui_pid", "heartbeat.json", USAGE_LIMIT_FILE,
                                     ".qed-stop", ".qed-stop-state", ".qed-stop.lock", ".qed-parallel.json",
                                     "methodology", "provider-sessions", "resumable_calls.json",
                                     "subprojects", "subproject_origin.json", "subproject_result.json"),
    )
    _s().prepare_resume(dest, option)
    # The attachment index uses absolute paths. Rebuild it for this copy.
    if _s()._attachments(dest):
        _s()._save_brief(dest, _s()._brief_text(read_file(os.path.join(dest, "human_help", "strategist_brief.md"))))
    src_tex = os.path.join(out_dir, "problem.tex")
    dst_tex = os.path.join(dest, "problem.tex")
    if os.path.isfile(src_tex) and not os.path.isfile(dst_tex):
        shutil.copy2(src_tex, dst_tex)
    label = option.get("label", "checkpoint").split("(")[0].strip()
    _s().projects.rename(dest, f"{orig_name} (fork · {label})")
    return dest


# ---------------------------------------------------------------------------
# WebSocket change hub (Watchdog filesystem watcher + live ticker)
# ---------------------------------------------------------------------------


"""QED Desktop Harness backend (Starlette + Uvicorn + Watchdog).

Exposes a fast, stateless JSON REST API + live WebSocket change stream over
QED's existing pure Python modules (projects, process_manager, constellation,
graphs, diff_view, telemetry, agents_panel, progress_monitor, hitl, board,
guidance, strategies, lemma_bank, ledger, selection), and serves the compiled
React 19 desktop UI from ``ui/web/dist``.

Launch with:  python ui/server.py   (or start_ui.ps1 / start_ui.cmd)
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import datetime
import json
import os
import re
import shutil
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any

UI_DIR = os.path.dirname(os.path.abspath(__file__))
CODE_DIR = os.path.join(os.path.dirname(UI_DIR), "code")
for _p in (UI_DIR, CODE_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import yaml
from starlette.applications import Starlette
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect
from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

import agents_panel
import board
import branches
import constellation
import diff_view
import graphs
import guidance
import hitl
import ledger
import lemma_bank
import projects
import selection
import strategies
import telemetry
import tex
from model_runner import redact_config
from process_manager import get_resume_options, prepare_resume, start_pipeline
from progress_monitor import parse_smoke_test_status, scan_progress
from utils import DEFAULT_OUTPUT_ROOT, read_file, write_file

WEB_DIST = os.path.join(UI_DIR, "web", "dist")
BRIEF_FILES = "## Attached files"

MENTION_HANDLES = [
    {"name": "all", "desc": "every agent"},
    {"name": "architect", "desc": "strategist, decomposer, key prover, regulator"},
    {"name": "provers", "desc": "key, detail, and single prover"},
    {"name": "verifiers", "desc": "structural and detailed verifier"},
    {"name": "worker", "desc": "detail and single prover"},
    {"name": "strategist", "desc": "maps proof routes (Chair)"},
    {"name": "strategist_1", "desc": "panelist 1 (Structural & Algebraic)"},
    {"name": "strategist_2", "desc": "panelist 2 (Analytic, Extremal & Combinatorial)"},
    {"name": "strategist_3", "desc": "panelist 3 (Obstruction, Reduction & Duality)"},
    {"name": "strategist_4", "desc": "panelist 4 (Geometric & Topological)"},
    {"name": "strategist_5", "desc": "panelist 5 (Computational & Constructive)"},
    {"name": "strategy_judge", "desc": "judges strategies after attempts"},
    {"name": "decomposer", "desc": "writes the step plan"},
    {"name": "key_prover", "desc": "proves key steps"},
    {"name": "detail_prover", "desc": "proves routine steps"},
    {"name": "single_prover", "desc": "writes whole proofs"},
    {"name": "regulator", "desc": "decides after failures"},
    {"name": "structural_verifier", "desc": "checks plan structure"},
    {"name": "detailed_verifier", "desc": "checks every step"},
    {"name": "literature_survey", "desc": "surveys related work"},
    {"name": "proof_summary", "desc": "writes final summary"},
    {"name": "manager", "desc": "the orchestrator"},
]


# ---------------------------------------------------------------------------
# Preferences (ui_scale, theme, motion)
# ---------------------------------------------------------------------------

def _load_prefs() -> dict:
    try:
        data = json.load(open(projects.PREFS_PATH, encoding="utf-8"))
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    return {
        "ui_scale": max(0.8, min(1.25, round(float(data.get("ui_scale", 1.0)), 2))),
        "theme": data.get("theme") if data.get("theme") in ("dark", "light") else "dark",
        "motion": data.get("motion") if data.get("motion") in ("on", "off") else "on",
    }


def _save_prefs(patch: dict) -> dict:
    cur = _load_prefs()
    if "ui_scale" in patch:
        cur["ui_scale"] = max(0.8, min(1.25, round(float(patch["ui_scale"]), 2)))
    if patch.get("theme") in ("dark", "light"):
        cur["theme"] = patch["theme"]
    if patch.get("motion") in ("on", "off"):
        cur["motion"] = patch["motion"]
    os.makedirs(projects.ROOT, exist_ok=True)
    with open(projects.PREFS_PATH, "w", encoding="utf-8") as f:
        json.dump(cur, f, indent=1)
    return cur


# ---------------------------------------------------------------------------
# Project resolution & safety
# ---------------------------------------------------------------------------

def _resolve_project(proj_id: str | None) -> str | None:
    if not proj_id:
        return None
    target = os.path.abspath(proj_id)
    for d in projects.all_dirs():
        if os.path.abspath(d) == target:
            return d
    return None


def _safe_rel_path(out_dir: str, rel: str) -> str | None:
    if not rel:
        return None
    base = os.path.abspath(out_dir)
    full = os.path.abspath(os.path.join(base, rel))
    if not (full == base or full.startswith(base + os.sep)):
        return None
    return full


def _brief_text(raw: str) -> str:
    return raw.split(BRIEF_FILES, 1)[0].rstrip()


def _attachments(out_dir: str) -> list[str]:
    d = os.path.join(out_dir, "human_help", "brief_files")
    return sorted(os.listdir(d)) if os.path.isdir(d) else []


def _save_brief(out_dir: str, text: str) -> bool:
    d = os.path.join(out_dir, "human_help", "brief_files")
    have = _attachments(out_dir)
    body = (text or "").strip()
    if have:
        body += (
            ("\n\n" if body else "")
            + BRIEF_FILES
            + "\n\nRead these files (in this project) before mapping the routes:\n\n"
            + "\n".join(f"- {os.path.join(d, h)}" for h in have)
        )
    path = os.path.join(out_dir, "human_help", "strategist_brief.md")
    new = body + "\n" if body else ""
    if new == read_file(path):
        return False
    write_file(path, new)
    return True


_PROCS: dict[str, Any] = {}
_LAUNCH_LOCKS: dict[str, asyncio.Lock] = {}


def _launch_lock(path: str) -> asyncio.Lock:
    key = os.path.abspath(path)
    lk = _LAUNCH_LOCKS.get(key)
    if lk is None:
        lk = asyncio.Lock()
        _LAUNCH_LOCKS[key] = lk
    return lk


def _reap_finished_procs() -> None:
    """Reap finished child Popen objects so POSIX never accumulates zombie processes."""
    for key, proc in list(_PROCS.items()):
        try:
            if proc.poll() is not None:
                _PROCS.pop(key, None)
        except Exception:
            _PROCS.pop(key, None)


def _start_run(path: str) -> int:
    _reap_finished_procs()
    try:
        os.remove(os.path.join(path, "usage_limit.json"))
    except OSError:
        pass
    cfg = projects.config(path)
    proc = start_pipeline(os.path.join(path, "problem.tex"), path, cfg)
    _PROCS[os.path.abspath(path)] = proc
    projects.save_pid(path, proc.pid)
    return proc.pid


_SECRET_KEYS = {"key", "api_key", "token", "secret"}
_REDACTED_CONFIG_FILES = {"config_used.yaml", "project_config.yaml", "ui_run_config.yaml", "defaults.yaml"}


def _merge_preserved_secrets(existing: Any, incoming: Any, *, lock_cli_paths: bool = True) -> Any:
    """Restore on-disk secrets whenever the UI posts back '[redacted]' placeholders,
    and prevent remote/UI payloads from injecting arbitrary cli_path executables."""
    if not isinstance(incoming, dict):
        return incoming
    old = existing if isinstance(existing, dict) else {}
    out: dict[str, Any] = {}
    for k, v in incoming.items():
        if k in _SECRET_KEYS and isinstance(v, str) and v.strip() in ("[redacted]", "***"):
            out[k] = old.get(k, "")
        elif lock_cli_paths and k == "cli_path" and k in old:
            out[k] = old[k]
        elif isinstance(v, dict):
            out[k] = _merge_preserved_secrets(old.get(k), v, lock_cli_paths=lock_cli_paths)
        else:
            out[k] = v
    return out


# ---------------------------------------------------------------------------
# Rich structured snapshot builders for the 4 graphical lenses
# ---------------------------------------------------------------------------

def _build_stage_flow(out_dir: str, scan: dict, hb: dict, running: bool, has_map: bool) -> dict:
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
        rname = agents_panel.NAME.get(agents_panel.role_of(first.get("call", "")), "Agent")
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
        sel_summary = selection.summary(out_dir)
    except Exception:
        ctxs, sel_summary = {}, {"mode": "llm", "n": 0, "weights": {}}

    level_name = {1: "Local repair", 2: "Lemma + support", 3: "Untested lemma",
                  4: "Open idea", 5: "Theorem-strength gap", 6: "False claim"}

    cards = []
    for i, s in enumerate(m.get("strategies") or []):
        sid = s["id"]
        v = stat.get(sid, {"status": "untried", "attempts": [], "judgments": [], "rewards": [], "note": ""})
        status = v.get("status", "untried")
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

        judgments = v.get("judgments") or []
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
            "blocker": tex.auto(str(last_j.get("gap") or v.get("note") or "")),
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
        import strategist_panel
        panel_info = strategist_panel.load_summary(out_dir)
    except Exception:
        panel_info = {}

    return {
        "has_map": has_map,
        "tried": sum(1 for c in cards if c["attempts"]),
        "total": len(cards),
        "cards": cards,
        "lemmas": lemmas,
        "pitfalls": pitfalls,
        "assumptions": assumptions,
        "families": families,
        "selection": {
            "n": sel_summary.get("n", 0),
            "weights": [{"feature": k, "weight": w, "unc": u} for k, (w, u) in (sel_summary.get("weights") or {}).items()],
        },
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
            claim = first_para[:220]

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
            "claim": _safe_tex(claim[:420]),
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
        "effort_summary": tex.md(read_file(os.path.join(out_dir, "proof_effort_summary.md"))) if os.path.exists(os.path.join(out_dir, "proof_effort_summary.md")) else "",
        "failure_analysis": tex.md(scan["failure_analysis"]) if scan["failure_analysis"].strip() else "",
        "smoke": parse_smoke_test_status(out_dir),
        "proofs": proofs_flat,
        "raw_files": project_raw,
    }


def _build_activity(out_dir: str, cfg: dict, hb: dict) -> dict:
    """Graphical Activity lens: swimlanes, role grid, messages, comm edges, provenance calls."""
    tl = agents_panel.timeline_lanes(out_dir, hb)
    waiting_calls = {a.get("call") for a in hb.get("active", []) if a.get("waiting_until")}
    for ev in tl["events"]:
        ev["color"] = graphs._role_color(ev["role"]) if ev["role"] != "summary" else graphs.H["mute"]
        if ev.get("active") and ev.get("call") in waiting_calls:
            ev["active"] = False
            ev["waiting"] = True

    rows = agents_panel.agent_rows(out_dir, hb, cfg)
    for r in rows:
        r["color"] = graphs._role_color(r["role"]) if r["role"] != "summary" else graphs.H["mute"]
        r["elapsed_text"] = telemetry.fmt_duration(r["seconds"]) if r["seconds"] else "—"
        if r["active"]:
            a0 = r["active"][0]
            all_waiting = all(bool(x.get("waiting_until")) for x in r["active"])
            w_ts = max((x.get("waiting_until") or 0 for x in r["active"]), default=0)
            w_hm = time.strftime("%H:%M", time.localtime(w_ts)) if w_ts else ""
            r["waiting"] = all_waiting
            r["waiting_until"] = w_hm
            if all_waiting:
                r["now_text"] = f"Quota limit — resumes at {w_hm}" if w_hm else "Waiting for quota reset"
                r["now_elapsed"] = ""
            else:
                r["now_text"] = agents_panel.doing(a0.get("call", ""), a0.get("branch", ""))
                r["now_elapsed"] = telemetry.fmt_duration(a0.get("elapsed", 0))
        elif r["last"]:
            r["now_text"] = agents_panel.doing(r["last"].get("call", ""), r["last"].get("branch", ""))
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
        mtype = m.get("type", "info")
        frm = m.get("from", "agent")
        to_list = m.get("to") or []
        messages.append({
            "id": m.get("id"),
            "from": frm,
            "to": to_list,
            "type": mtype,
            "color": graphs._role_color(frm),
            "ts": (m.get("ts") or "")[11:],
            "refs": m.get("refs") or [],
            "reply_to": m.get("reply_to"),
            "text": tex.md(m.get("text") or ""),
            "context": m.get("context") or {},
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
            "role": agents_panel.role_of(e.get("call", "")),
            "color": graphs._role_color(agents_panel.role_of(e.get("call", ""))),
            "call": e.get("call", ""),
            "model": e.get("model", ""),
            "seconds": round(float(e.get("seconds") or 0.0), 1),
            "ok": bool(e.get("ok", True)),
            "artifacts": [a.get("address", "") for a in (e.get("artifacts") or []) if a.get("address")],
        }
        for e in reversed(ledger.entries(out_dir))
    ]

    active_avatars = []
    for a in hb.get("active", []):
        if a.get("waiting_until"):
            continue
        role = agents_panel.role_of(a.get("call", ""))
        rname = agents_panel.NAME.get(role, role)
        active_avatars.append({"initial": rname[:1].upper(), "name": rname, "color": graphs._role_color(role)})

    return {
        "heartbeat": hb,
        "active_avatars": active_avatars,
        "swimlane": tl,
        "agents": rows,
        "messages": list(reversed(messages[-160:])),
        "total_messages": len(raw_msgs),
        "pending_replies": list(_PENDING_BOARD_CHATS.get(os.path.abspath(out_dir), [])),
        "comm": {"nodes": [{"id": n, "color": graphs._role_color(n)} for n in comm_nodes], "edges": comm_edges},
        "calls": calls[:200],
    }


def _quick_controls(cfg: dict) -> dict:
    q = projects.quick(cfg)
    models = list(projects.CATALOG)
    roles = []
    sc = int(q.get("strategist_count", 3))

    def _add_role(rid: str, label: str, desc: str) -> None:
        if q[rid] not in models:
            models.append(q[rid])
        prov = q[f"{rid}_provider"]
        effs = list(projects.efforts(prov, q[f"{rid}_model_id"], cfg))
        if q[f"{rid}_effort"] not in effs:
            effs.append(q[f"{rid}_effort"])
        roles.append({
            "id": rid,
            "label": label,
            "model": q[rid],
            "model_id": q[f"{rid}_model_id"],
            "effort": q[f"{rid}_effort"],
            "efforts": [[e, projects.effort_label(prov, e)] for e in effs],
            "help": desc,
        })

    _add_role("strategist", "Strategist (Chair)" if sc > 1 else "Strategist", projects.ROLES["strategist"])
    if sc > 1:
        seat_lenses = projects.strategist_lenses(sc)
        for i in range(1, sc + 1):
            lens = seat_lenses[i - 1]
            _add_role(
                f"strategist_{i}",
                f"Strategist {i}",
                f"Panelist #{i} ({lens}). Defaults to Chair unless customized — mix Claude, Gemini & Codex freely.",
            )
    for r in ("architect", "worker"):
        _add_role(r, r.capitalize(), projects.ROLES[r])

    used = [q[r] for r in projects.ROLES]
    if sc > 1:
        for i in range(1, sc + 1):
            m = q[f"strategist_{i}"]
            if m != q["strategist"] and m not in used:
                used.append(m)
    summary = " · ".join(f"{m} ×{used.count(m)}" if used.count(m) > 1 else m for m in dict.fromkeys(used))
    return {
        "roles": roles,
        "models": models,
        "summary": summary,
        "branches": q["branches"],
        "hitl_mode": q.get("hitl_mode", "auto"),
        "harness_mode": q.get("harness_mode", "tight"),
        "strategist_count": sc,
    }


def build_project_snapshot(out_dir: str) -> dict:
    cfg = projects.config(out_dir)
    running = projects.running(out_dir)
    status = projects.status(out_dir)
    hb = projects.heartbeat(out_dir, alive=running)
    scan = scan_progress(out_dir)
    started = (
        os.path.isdir(os.path.join(out_dir, "decomposition"))
        or os.path.isdir(os.path.join(out_dir, "related_info"))
        or os.path.isdir(os.path.join(out_dir, "loose"))
    )
    has_map = os.path.exists(os.path.join(out_dir, "strategies", "strategies.yaml"))
    raw_mode = str((cfg.get("prover") or {}).get("mode", "tight")).strip().lower()
    harness_mode = "loose" if raw_mode == "loose" else "tight"
    brief_raw = read_file(os.path.join(out_dir, "human_help", "strategist_brief.md"))

    try:
        import qed_tool
        import loose_prover
        import strategist_panel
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
        ppath = os.path.join(
            out_dir, "decomposition", f"attempt_{gate['attempt']}", f"revision_{gate['revision']}", "decomposition.yaml"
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

    return {
        "meta": {
            "id": os.path.abspath(out_dir),
            "name": projects.name(out_dir),
            "folder": os.path.abspath(out_dir),
            "status": status,
            "running": running,
            "started": started,
            "has_map": has_map,
            "harness_mode": harness_mode,
            "statement": _repair_latex_ctrl(
                re.sub(r"\\?(?:begin|end)\{[^}]*\}", " ", _repair_latex_ctrl(read_file(os.path.join(out_dir, "problem.tex")))).strip()
            ),
            "problem_tex": _repair_latex_ctrl(read_file(os.path.join(out_dir, "problem.tex"))),
            "can_reveal": os.name == "nt",
        },
        "stage_flow": _build_stage_flow(out_dir, scan, hb, running, has_map),
        "loose": loose_info,
        "graph": constellation.graph_data(out_dir),
        "routes": _build_routes(out_dir),
        "proof": _build_proof_view(out_dir, scan),
        "activity": _build_activity(out_dir, cfg, hb),
        "telemetry": {
            "usage": telemetry.usage_summary(out_dir),
            "context": telemetry.active_context(out_dir),
            "quota": telemetry.quota_countdown(out_dir, alive=running),
            "inbox": telemetry.inbox_items(out_dir, running=running),
        },
        "controls": {
            "quick": _quick_controls(cfg),
            "config": redact_config(cfg),
            "brief": _brief_text(brief_raw),
            "attachments": _attachments(out_dir),
            "prove_guidance": guidance.read(out_dir, "prove"),
            "verify_rules": guidance.read(out_dir, "verify"),
            "pause": pause if (pause and not running) else None,
            "gate": gate if (gate and not running) else None,
            "crash": crash,
            "resume_options": get_resume_options(out_dir) if started else [],
            "mentions": MENTION_HANDLES,
        },
    }


# ---------------------------------------------------------------------------
# Checkpoint forking (non-destructive Phase 3 capability)
# ---------------------------------------------------------------------------

def fork_project(out_dir: str, option: dict) -> str:
    """Copy a project up to a chosen checkpoint into a sibling folder, leaving the original intact."""
    orig_name = projects.name(out_dir)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    base_slug = re.sub(r"_\d{8}-\d{6}$", "", os.path.basename(out_dir))
    dest = os.path.join(projects.ROOT, f"{base_slug}_fork_{stamp}")
    shutil.copytree(
        out_dir,
        dest,
        ignore=shutil.ignore_patterns(".ui_pid", "heartbeat.json", "usage_limit.json"),
    )
    prepare_resume(dest, option)
    # prepare_resume("scratch") removes problem.tex; always preserve it on a fork so it remains a valid project.
    src_tex = os.path.join(out_dir, "problem.tex")
    dst_tex = os.path.join(dest, "problem.tex")
    if os.path.isfile(src_tex) and not os.path.isfile(dst_tex):
        shutil.copy2(src_tex, dst_tex)
    label = option.get("label", "checkpoint").split("(")[0].strip()
    projects.rename(dest, f"{orig_name} (fork · {label})")
    return dest


# ---------------------------------------------------------------------------
# WebSocket change hub (Watchdog filesystem watcher + live ticker)
# ---------------------------------------------------------------------------

class _Hub:
    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()
        self.loop: asyncio.AbstractEventLoop | None = None
        self._pending = False

    def notify_from_thread(self) -> None:
        if not self.loop or not self.clients or self._pending:
            return
        self._pending = True
        self.loop.call_soon_threadsafe(self._schedule_broadcast)

    def _schedule_broadcast(self) -> None:
        asyncio.create_task(self._debounced_send())

    async def _debounced_send(self) -> None:
        await asyncio.sleep(0.28)
        self._pending = False
        await self.broadcast({"type": "changed", "ts": time.time()})

    async def broadcast(self, msg: dict) -> None:
        dead: list[WebSocket] = []
        payload = json.dumps(msg)
        for ws in list(self.clients):
            try:
                await ws.send_text(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)


HUB = _Hub()


class _FsHandler(FileSystemEventHandler):
    def on_any_event(self, event) -> None:
        if event.is_directory:
            return
        HUB.notify_from_thread()


_OBSERVER: Observer | None = None


async def _startup() -> None:
    global _OBSERVER
    HUB.loop = asyncio.get_running_loop()
    os.makedirs(DEFAULT_OUTPUT_ROOT, exist_ok=True)
    obs = Observer()
    obs.schedule(_FsHandler(), DEFAULT_OUTPUT_ROOT, recursive=True)
    obs.daemon = True
    obs.start()
    _OBSERVER = obs
    asyncio.create_task(_ticker())


async def _shutdown() -> None:
    if _OBSERVER:
        _OBSERVER.stop()
        _OBSERVER.join(timeout=2)


_AUTO_RESUMED_UNTIL: dict[str, str] = {}


async def _check_quota_auto_resume() -> bool:
    """Auto-resume orphaned quota-waiting runs once their reset time has passed."""
    resumed_any = False
    now = time.time()
    for d in projects.all_dirs():
        key = os.path.abspath(d)
        if projects.running(d):
            continue
        note = projects.usage_limit(d)
        if not note or not note.get("waiting") or not note.get("until"):
            _AUTO_RESUMED_UNTIL.pop(key, None)
            continue
        until_str = str(note.get("until") or "")
        try:
            until_ts = datetime.datetime.fromisoformat(until_str).timestamp()
        except ValueError:
            continue
        if now < until_ts:
            continue
        if _AUTO_RESUMED_UNTIL.get(key) == until_str:
            continue
        _AUTO_RESUMED_UNTIL[key] = until_str
        async with _launch_lock(d):
            if projects.running(d):
                continue
            latest = projects.usage_limit(d)
            if not latest or not latest.get("waiting"):
                continue
            try:
                _start_run(d)
                resumed_any = True
                print(f"[quota-watchdog] Auto-resumed {os.path.basename(d)} (reset {until_str} passed)", flush=True)
            except Exception as exc:
                print(f"[quota-watchdog] Failed to auto-resume {os.path.basename(d)}: {exc}", flush=True)
    return resumed_any


async def _ticker() -> None:
    """Gentle 2s ticker while any project is running so timers stay live and children are reaped."""
    while True:
        await asyncio.sleep(2.0)
        _reap_finished_procs()
        try:
            resumed = not getattr(app.state, "disable_auto_resume", False) and await _check_quota_auto_resume()
        except Exception:
            resumed = False
        if resumed:
            await HUB.broadcast({"type": "changed", "ts": time.time()})
        elif HUB.clients and any(projects.running(d) for d in projects.all_dirs()):
            await HUB.broadcast({"type": "tick", "ts": time.time()})


# ---------------------------------------------------------------------------
# HTTP & WebSocket Route Handlers
# ---------------------------------------------------------------------------

async def api_projects(request: Request) -> JSONResponse:
    rows = []
    for d in projects.all_dirs():
        ts = projects.last_change(d)
        stt = projects.status(d)
        run = projects.running(d)
        hb = projects.heartbeat(d, alive=True) if run else None
        rows.append({
            "id": os.path.abspath(d),
            "name": projects.name(d),
            "status": stt,
            "group": projects.STATUS_GROUP.get(stt, "open"),
            "running": run,
            "active_count": len((hb or {}).get("active") or []),
            "last_change": ts,
            "ago": projects.ago(ts),
            "statement": projects.statement(d)[:200],
        })
    rows.sort(key=lambda r: r["last_change"], reverse=True)
    return JSONResponse({"projects": rows})


async def api_create_project(request: Request) -> JSONResponse:
    body = await request.json()
    thm = (body.get("theorem") or "").strip()
    if not thm:
        return JSONResponse({"error": "Write the theorem first."}, status_code=400)
    cfg = body.get("config") or projects.defaults()
    new_dir = projects.create(thm, title=body.get("title") or "", cfg=cfg)
    if (body.get("brief") or "").strip():
        _save_brief(new_dir, body["brief"])
    await HUB.broadcast({"type": "changed"})
    return JSONResponse({"id": os.path.abspath(new_dir)})


async def api_add_external(request: Request) -> JSONResponse:
    body = await request.json()
    path = (body.get("path") or "").strip()
    if not path or not projects.add_external(path):
        return JSONResponse({"error": "No problem.tex found in that folder."}, status_code=400)
    await HUB.broadcast({"type": "changed"})
    return JSONResponse({"id": os.path.abspath(path)})


async def api_get_prefs(request: Request) -> JSONResponse:
    return JSONResponse(_load_prefs())


async def api_put_prefs(request: Request) -> JSONResponse:
    return JSONResponse(_save_prefs(await request.json()))


async def api_get_defaults(request: Request) -> JSONResponse:
    cfg = projects.defaults()
    return JSONResponse({"config": redact_config(cfg), "quick": _quick_controls(cfg)})


async def api_put_defaults(request: Request) -> JSONResponse:
    body = await request.json()
    existing = projects.defaults()
    if "quick" in body:
        cfg = projects.apply_quick(existing, **body["quick"])
    else:
        cfg = _merge_preserved_secrets(existing, body.get("config") or {})
    projects.save_defaults(cfg)
    return JSONResponse({"config": redact_config(cfg), "quick": _quick_controls(cfg)})


async def api_project_snapshot(request: Request) -> JSONResponse:
    out_dir = _resolve_project(request.query_params.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    return JSONResponse(build_project_snapshot(out_dir))


async def api_diff(request: Request) -> JSONResponse:
    out_dir = _resolve_project(request.query_params.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    old_dir = _safe_rel_path(out_dir, request.query_params.get("old") or "")
    new_dir = _safe_rel_path(out_dir, request.query_params.get("new") or "")
    if not old_dir or not new_dir:
        return JSONResponse({"error": "Invalid proof path."}, status_code=400)
    old_md = read_file(os.path.join(old_dir, "proof.md"))
    new_md = read_file(os.path.join(new_dir, "proof.md"))
    secs = diff_view.section_diffs(old_md, new_md)
    findings = diff_view.parse_verifier_findings(read_file(os.path.join(old_dir, "detailed_verification.md")))
    if not findings:
        findings = diff_view.parse_verifier_findings(read_file(os.path.join(old_dir, "structural_verification.md")))
    responses = diff_view.parse_prover_responses(read_file(os.path.join(new_dir, "prover_response.md")))
    for s in secs:
        sid = s.get("step_id") or ""
        s["finding"] = findings.get(sid) if sid else None
        s["response"] = responses.get(sid) if sid else None
    return JSONResponse({"sections": secs})


async def api_file(request: Request) -> JSONResponse:
    out_dir = _resolve_project(request.query_params.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    full = _safe_rel_path(out_dir, request.query_params.get("rel") or "")
    if not full or not os.path.isfile(full):
        return JSONResponse({"error": "File not found."}, status_code=404)
    if os.path.basename(full) in _REDACTED_CONFIG_FILES:
        try:
            content = yaml.safe_dump(redact_config(yaml.safe_load(read_file(full)) or {}), sort_keys=False)
        except Exception:
            content = "(redacted config file)"
    else:
        content = read_file(full)
    if len(content) > 120_000:
        content = content[-120_000:]
    return JSONResponse({"rel": request.query_params.get("rel"), "content": content})


async def api_ledger_lookup(request: Request) -> JSONResponse:
    out_dir = _resolve_project(request.query_params.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    addr = (request.query_params.get("addr") or "").strip()
    made = ledger.who_made(out_dir, addr) if addr else []
    path = ledger.resolve(out_dir, addr) if addr else None
    return JSONResponse({
        "address": addr,
        "makers": [{"author": e["author"], "call": e["call"], "ts": e["ts"]} for e in made],
        "path": os.path.abspath(path) if (path and os.path.exists(path)) else None,
    })


async def api_rename(request: Request) -> JSONResponse:
    body = await request.json()
    out_dir = _resolve_project(body.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    nm = (body.get("name") or "").strip()
    if not nm:
        return JSONResponse({"error": "Name cannot be empty."}, status_code=400)
    projects.rename(out_dir, nm)
    await HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True, "name": nm})


async def api_update_theorem(request: Request) -> JSONResponse:
    body = await request.json()
    out_dir = _resolve_project(body.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    thm = (body.get("theorem") or "").strip()
    if not thm:
        return JSONResponse({"error": "Theorem cannot be empty."}, status_code=400)
    text = thm if "\\begin{" in thm else f"\\begin{{theorem}}\n{thm}\n\\end{{theorem}}\n"
    write_file(os.path.join(out_dir, "problem.tex"), text)
    await HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True})


async def api_update_config(request: Request) -> JSONResponse:
    body = await request.json()
    out_dir = _resolve_project(body.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    try:
        existing = projects.config(out_dir)
        if "quick" in body:
            cfg = projects.apply_quick(existing, **body["quick"])
        else:
            cfg = _merge_preserved_secrets(existing, body.get("config") or {})
        projects.save_config(out_dir, cfg)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    await HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True, "quick": _quick_controls(cfg)})


async def api_update_guidance(request: Request) -> JSONResponse:
    body = await request.json()
    out_dir = _resolve_project(body.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    changed = []
    if "brief" in body and _save_brief(out_dir, body["brief"]):
        changed.append("brief")
    if "prove_guidance" in body and guidance.save(out_dir, "prove", body["prove_guidance"]):
        changed.append("prove guidance")
    if "verify_rules" in body and guidance.save(out_dir, "verify", body["verify_rules"]):
        changed.append("verify rules")
    await HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True, "changed": changed})


async def api_upload_attachments(request: Request) -> JSONResponse:
    form = await request.form()
    out_dir = _resolve_project(str(form.get("id") or ""))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    dest = os.path.join(out_dir, "human_help", "brief_files")
    os.makedirs(dest, exist_ok=True)
    saved = []
    for f in form.getlist("files"):
        if hasattr(f, "filename") and f.filename:
            name = os.path.basename(f.filename).replace("..", "_")
            data = await f.read()
            with open(os.path.join(dest, name), "wb") as fh:
                fh.write(data)
            saved.append(name)
    brief_path = os.path.join(out_dir, "human_help", "strategist_brief.md")
    _save_brief(out_dir, _brief_text(read_file(brief_path)))
    await HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True, "saved": saved, "attachments": _attachments(out_dir)})


_PENDING_BOARD_CHATS: dict[str, list[dict]] = {}


def _resolve_chat_role_cfg(cfg: dict, target: str) -> dict:
    """Resolve a board handle to a read-only, responsive model role config."""
    tiers = cfg.get("tiers") or {}
    decomp_models = (cfg.get("decomposition") or {}).get("models") or {}
    pipe_cfg = cfg.get("pipeline") or {}
    loose_cfg = cfg.get("loose") or {}

    raw: dict | None = None
    if re.match(r"^strategist_[1-5]$", target):
        seat_idx = int(target.split("_")[1]) - 1
        panel_models = ((cfg.get("decomposition") or {}).get("strategist") or {}).get("panel_models") or []
        if seat_idx < len(panel_models) and isinstance(panel_models[seat_idx], dict):
            raw = dict(panel_models[seat_idx])
        else:
            raw = dict(decomp_models.get("strategist") or {"tier": "strategist"})
    elif target in decomp_models and isinstance(decomp_models[target], dict):
        raw = dict(decomp_models[target])
    elif target == "literature_survey" and isinstance(pipe_cfg.get("literature_survey"), dict):
        raw = dict(pipe_cfg["literature_survey"])
    elif target == "proof_summary" and isinstance(pipe_cfg.get("proof_summary"), dict):
        raw = dict(pipe_cfg["proof_summary"])
    elif target == "proof_writeup" and isinstance(pipe_cfg.get("proof_writeup"), dict):
        raw = dict(pipe_cfg["proof_writeup"])
    elif target == "loose_prover" and isinstance(loose_cfg.get("prover"), dict):
        raw = dict(loose_cfg["prover"])
    elif target == "loose_verifier" and isinstance(loose_cfg.get("verifier"), dict):
        raw = dict(loose_cfg["verifier"])
    else:
        raw = dict(decomp_models.get("strategist") or {"tier": "strategist"})

    tier_name = raw.get("tier")
    resolved = dict(tiers.get(tier_name) or {}) if tier_name else {}
    resolved.update({k: v for k, v in raw.items() if k != "tier"})
    if "provider" not in resolved:
        resolved["provider"] = (tiers.get("strategist") or {}).get("provider", "claude")

    # Keep direct board chat read-only and snappy
    prov = resolved["provider"]
    if prov == "claude":
        resolved["permission_mode"] = "plan"
        resolved["reasoning_effort"] = "medium"
        resolved["tools"] = ["Read", "Glob", "Grep"]
    elif prov == "codex":
        resolved["reasoning_effort"] = "medium"
    elif prov == "gemini":
        resolved["approval_mode"] = "plan"
        resolved["thinking_level"] = "LOW"
    return resolved


def _chat_context_snapshot(out_dir: str, target: str) -> str:
    """Gather concise workspace context for a live Agent Board reply."""
    parts = []
    prob = read_file(os.path.join(out_dir, "problem.tex")).strip()
    if prob:
        parts.append(f"## Theorem (`problem.tex`)\n{prob[:2000]}")
    parts.append(f"## Current Run Status\nStatus: {projects.status(out_dir)} (running={projects.running(out_dir)})")

    for label, rel, cap in (
        ("Decomposition Status", os.path.join("decomposition", "STATUS.md"), 900),
        ("Literature Digest", os.path.join("related_info", "related_work_digest.md"), 1500),
        ("Strategy Map", os.path.join("strategies", "STRATEGIES.md"), 1800),
        ("Human Brief", os.path.join("human_help", "strategist_brief.md"), 900),
        ("Prove Guidance", os.path.join("human_help", "additional_prove_human_help_global.md"), 900),
    ):
        txt = read_file(os.path.join(out_dir, rel)).strip()
        if txt:
            parts.append(f"## {label}\n{txt[:cap]}")

    # Latest decomposition plan if present
    plans = graphs.plans(out_dir)
    if plans:
        a, r = plans[-1]
        p_txt = read_file(os.path.join(out_dir, "decomposition", f"attempt_{a}", f"revision_{r}", "decomposition.yaml")).strip()
        if p_txt:
            parts.append(f"## Latest Plan (Attempt {a}, Revision {r})\n```yaml\n{p_txt[:1800]}\n```")

    recent = [m for m in board.read_all(out_dir) if m.get("type") != "event"][-16:]
    if recent:
        parts.append("## Recent Agent Board Conversation\n" + board.format_messages(recent))
    return "\n\n".join(parts)


async def _run_board_chat(out_dir: str, target: str, msg_id: int, question_text: str) -> None:
    key = os.path.abspath(out_dir)
    entry = {"id": msg_id, "role": target, "started": time.time()}
    _PENDING_BOARD_CHATS.setdefault(key, []).append(entry)
    await HUB.broadcast({"type": "changed"})
    try:
        import model_runner as mr
        cfg = projects.config(out_dir)
        role_cfg = _resolve_chat_role_cfg(cfg, target)
        provider, merged = mr.resolve_agent_provider_config(cfg, role_cfg)
        merged["call_timeout_seconds"] = 120
        eff_cfg = dict(cfg)
        eff_cfg[provider] = merged
        claude_opts = mr.make_claude_options(merged, out_dir) if provider == "claude" else None
        if claude_opts:
            claude_opts["call_timeout_seconds"] = 120

        ctx_text = _chat_context_snapshot(out_dir, target)
        prompt = (
            f"You are `@{target}` on the QED Mathematical Proof Harness Agent Board.\n"
            f"The human operator (`@human`) just sent message #{msg_id} directly to you:\n\n"
            f"> {question_text}\n\n"
            f"Reply directly, clearly, and concisely in plain Markdown/LaTeX (1-3 short paragraphs or "
            f"a focused bullet list). Stay grounded in the current workspace files and conversation below. "
            f"Do NOT modify or write any project files — just reply with your answer text.\n\n"
            f"{ctx_text}"
        )
        reply = await mr.run_model(
            provider,
            prompt,
            out_dir,
            eff_cfg,
            claude_opts=claude_opts,
            call_name=f"board_chat_{target}_{msg_id}",
        )
        board.post(
            out_dir,
            target,
            (reply or "").strip() or "(empty response)",
            to=["human"],
            type="answer",
            reply_to=msg_id,
            context={"live_chat": True, "provider": provider, "model": merged.get("model", "")},
            parse_mentions=False,
        )
    except Exception as exc:
        board.post(
            out_dir,
            "orchestrator",
            f"`@{target}` could not reply right now: {type(exc).__name__}: {str(exc)[:300]}",
            to=["human"],
            type="info",
            reply_to=msg_id,
            context={"live_chat_error": True},
            parse_mentions=False,
        )
    finally:
        lst = _PENDING_BOARD_CHATS.get(key)
        if lst:
            _PENDING_BOARD_CHATS[key] = [x for x in lst if x.get("id") != msg_id]
            if not _PENDING_BOARD_CHATS[key]:
                _PENDING_BOARD_CHATS.pop(key, None)
        await HUB.broadcast({"type": "changed"})


async def api_board_post(request: Request) -> JSONResponse:
    body = await request.json()
    out_dir = _resolve_project(body.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    text = (body.get("text") or "").strip()
    if not text:
        return JSONResponse({"error": "Message is empty."}, status_code=400)
    to = body.get("to")
    mtype = body.get("type") or "info"
    reply_to = body.get("reply_to")
    if to or board.mentions(text) or body.get("force_board"):
        msg = board.post(out_dir, "human", text, to=to, type=mtype, reply_to=reply_to)
        await HUB.broadcast({"type": "changed"})
        return JSONResponse({"ok": True, "mode": "board", "id": msg["id"], "to": msg.get("to") or []})
    old = guidance.read(out_dir, "prove")
    guidance.save(out_dir, "prove", (old.rstrip() + "\n\n" if old.strip() else "") + text + "\n")
    await HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True, "mode": "guidance"})


async def api_board_ask(request: Request) -> JSONResponse:
    """Post a human message to the board and immediately invoke the target agent to reply."""
    body = await request.json()
    out_dir = _resolve_project(body.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    text = (body.get("text") or "").strip()
    if not text:
        return JSONResponse({"error": "Message is empty."}, status_code=400)
    raw_to = body.get("to")
    to_list = [raw_to] if isinstance(raw_to, str) else list(raw_to or [])
    resolved = board.resolve_handles(to_list) or board.mentions(text)
    # Pick one concrete responder role (default to strategist for @all or untargeted asks)
    target = next((r for r in resolved if r not in ("all", "human", "orchestrator")), "strategist")
    reply_to = body.get("reply_to")
    msg = board.post(out_dir, "human", text, to=to_list or [target], type="question", reply_to=reply_to)
    asyncio.create_task(_run_board_chat(out_dir, target, msg["id"], text))
    return JSONResponse({"ok": True, "mode": "ask", "id": msg["id"], "target": target, "to": msg.get("to") or [target]})


async def api_start(request: Request) -> JSONResponse:
    body = await request.json()
    out_dir = _resolve_project(body.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    async with _launch_lock(out_dir):
        if not projects.running(out_dir):
            _start_run(out_dir)
    await HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True})


async def api_stop(request: Request) -> JSONResponse:
    body = await request.json()
    out_dir = _resolve_project(body.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    projects.kill(out_dir)
    _reap_finished_procs()
    await HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True})


async def api_pause_action(request: Request) -> JSONResponse:
    body = await request.json()
    out_dir = _resolve_project(body.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    action = body.get("action")
    async with _launch_lock(out_dir):
        if action == "continue":
            strategies.request_continue(out_dir, int(body.get("extra", 3)), bool(body.get("expand", True)))
            if not projects.running(out_dir):
                _start_run(out_dir)
        elif action == "stop":
            pf = strategies.pause_file(out_dir)
            if os.path.exists(pf):
                os.remove(pf)
    await HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True})


async def api_gate_action(request: Request) -> JSONResponse:
    body = await request.json()
    out_dir = _resolve_project(body.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    action = body.get("action")
    async with _launch_lock(out_dir):
        gate = hitl.active_gate(out_dir)
        gid = gate.get("gate_id") if gate else None
        if action == "approve":
            hitl.approve(out_dir, gid)
            if not projects.running(out_dir):
                _start_run(out_dir)
        elif action == "auto":
            projects.save_config(out_dir, projects.apply_quick(projects.config(out_dir), hitl_mode="auto"))
            hitl.approve(out_dir, gid)
            if not projects.running(out_dir):
                _start_run(out_dir)
        elif action == "dismiss":
            hitl.clear(out_dir)
    await HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True})


async def api_resume(request: Request) -> JSONResponse:
    body = await request.json()
    out_dir = _resolve_project(body.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    async with _launch_lock(out_dir):
        if projects.running(out_dir):
            return JSONResponse({"error": "Stop the run first."}, status_code=400)
        opt = body.get("option") or {}
        ptex_path = os.path.join(out_dir, "problem.tex")
        saved_tex = read_file(ptex_path) if os.path.isfile(ptex_path) else None
        prepare_resume(out_dir, opt)
        if saved_tex is not None and not os.path.isfile(ptex_path):
            with open(ptex_path, "w", encoding="utf-8") as fh:
                fh.write(saved_tex)
        if body.get("start", True):
            _start_run(out_dir)
    await HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True})


async def api_fork(request: Request) -> JSONResponse:
    body = await request.json()
    out_dir = _resolve_project(body.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    opt = body.get("option") or {}
    new_dir = fork_project(out_dir, opt)
    await HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True, "id": os.path.abspath(new_dir), "name": projects.name(new_dir)})


async def api_reveal(request: Request) -> JSONResponse:
    body = await request.json()
    out_dir = _resolve_project(body.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    if os.name == "nt":
        os.startfile(os.path.abspath(out_dir))
    return JSONResponse({"ok": True})


async def api_project_db(request: Request) -> JSONResponse:
    out_dir = _resolve_project(request.query_params.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    import qed_tool
    table = request.query_params.get("table") or ""
    q = request.query_params.get("q") or ""
    try:
        limit = int(request.query_params.get("limit") or 80)
    except ValueError:
        limit = 80
    return JSONResponse(qed_tool.db_inspect(out_dir, table=table, limit=limit, search=q))


async def ws_endpoint(ws: WebSocket) -> None:
    await ws.accept()
    HUB.clients.add(ws)
    try:
        while True:
            await ws.receive_text()
    except (WebSocketDisconnect, Exception):
        HUB.clients.discard(ws)


async def spa_fallback(request: Request) -> Response:
    req_path = request.path_params.get("path", "").lstrip("/")
    if req_path:
        cand = os.path.abspath(os.path.join(WEB_DIST, req_path))
        base = os.path.abspath(WEB_DIST)
        if cand.startswith(base + os.sep) and os.path.isfile(cand):
            return FileResponse(cand)
    idx = os.path.join(WEB_DIST, "index.html")
    if os.path.isfile(idx):
        return FileResponse(idx)
    return JSONResponse(
        {"message": "QED UI bundle not built yet. Run `npm.cmd run build` inside `ui/web`."},
        status_code=503,
    )


routes = [
    Route("/api/projects", api_projects, methods=["GET"]),
    Route("/api/projects", api_create_project, methods=["POST"]),
    Route("/api/projects/external", api_add_external, methods=["POST"]),
    Route("/api/prefs", api_get_prefs, methods=["GET"]),
    Route("/api/prefs", api_put_prefs, methods=["PUT"]),
    Route("/api/defaults", api_get_defaults, methods=["GET"]),
    Route("/api/defaults", api_put_defaults, methods=["PUT"]),
    Route("/api/project", api_project_snapshot, methods=["GET"]),
    Route("/api/project/db", api_project_db, methods=["GET"]),
    Route("/api/diff", api_diff, methods=["GET"]),
    Route("/api/file", api_file, methods=["GET"]),
    Route("/api/ledger/lookup", api_ledger_lookup, methods=["GET"]),
    Route("/api/project/rename", api_rename, methods=["PUT"]),
    Route("/api/project/theorem", api_update_theorem, methods=["PUT"]),
    Route("/api/project/config", api_update_config, methods=["PUT"]),
    Route("/api/project/guidance", api_update_guidance, methods=["PUT"]),
    Route("/api/project/attachments", api_upload_attachments, methods=["POST"]),
    Route("/api/project/board", api_board_post, methods=["POST"]),
    Route("/api/project/board/ask", api_board_ask, methods=["POST"]),
    Route("/api/project/start", api_start, methods=["POST"]),
    Route("/api/project/stop", api_stop, methods=["POST"]),
    Route("/api/project/pause", api_pause_action, methods=["POST"]),
    Route("/api/project/gate", api_gate_action, methods=["POST"]),
    Route("/api/project/resume", api_resume, methods=["POST"]),
    Route("/api/project/fork", api_fork, methods=["POST"]),
    Route("/api/project/reveal", api_reveal, methods=["POST"]),
    WebSocketRoute("/ws", ws_endpoint),
    Route("/{path:path}", spa_fallback, methods=["GET"]),
]

@contextlib.asynccontextmanager
async def _lifespan(app):
    await _startup()
    try:
        yield
    finally:
        await _shutdown()


app = Starlette(routes=routes, lifespan=_lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:8501", "http://127.0.0.1:8501"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def main() -> None:
    parser = argparse.ArgumentParser(description="QED Desktop Harness Server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8501)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    url = f"http://localhost:{args.port}"
    if not args.no_browser:
        threading.Timer(0.9, lambda: webbrowser.open(url)).start()
    import uvicorn
    print(f"  QED Harness running at {url}")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()

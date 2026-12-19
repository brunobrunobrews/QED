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
import copy
import tempfile
import datetime
import json
import os
import re
import shutil
import sys
import threading
import time
import urllib.parse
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
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect
from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

import prompt_text
import assignment_directory
import agents_panel
import board
import locks
import board_queue
import live_mail
import branches
import constellation
import diff_view
import graphs
import guidance
import hitl
import hybrid_store
import ledger
import lemma_bank
import projects
import safe_stop
import quota_brakes
import selection
import attempt_store
import strategies
import settings
import chair_actions
import chair_control
import run_control
import decision_inbox
import run_watch
import subprojects
import knowledge
import subproject_manager
import family_chair
import interim_report
import methodologist
import refutation_review
import telemetry
import tex
from model_runner import USAGE_LIMIT_FILE, clear_usage_limit, redact_config
from process_manager import clear_completion_markers, get_resume_options, prepare_resume, start_pipeline
from progress_monitor import parse_smoke_test_status, scan_progress
from utils import DEFAULT_OUTPUT_ROOT, list_attempt_dirs, read_file, write_file

WEB_DIST = os.path.join(UI_DIR, "web", "dist")
BRIEF_FILES = "## Attached files"

MENTION_HANDLES = [
    {"name": "all", "desc": "every agent"},
    {"name": "architect", "desc": "Orchestrator, Decomposer, Regulator"},
    {"name": "provers", "desc": "Key, Detail and Single Prover"},
    {"name": "verifiers", "desc": "Structural and Detailed Verifier"},
    {"name": "worker", "desc": "Detail and Single Prover"},
    {"name": "orchestrator", "desc": "Orchestrator: leads the strategist panel, maps routes, steers the run"},
    {"name": "strategist_1", "desc": "Strategist 1 (Structural & Algebraic)"},
    {"name": "strategist_2", "desc": "Strategist 2 (Analytic, Extremal & Combinatorial)"},
    {"name": "strategist_3", "desc": "Strategist 3 (Obstruction, Reduction & Duality)"},
    {"name": "strategist_4", "desc": "Strategist 4 (Geometric & Topological)"},
    {"name": "strategist_5", "desc": "Strategist 5 (Computational & Constructive)"},
    {"name": "network", "desc": "Messenger · map queries, reminders or a direct referral"},
    {"name": "teacher", "desc": "Teacher / family Knowledge Bank"},
    {"name": "cartographer", "desc": "Cartographer / shared dependencies"},
    {"name": "connector", "desc": "Connector / timely links"},
    {"name": "loose_verifier", "desc": "Loose verifier"},
    {"name": "proof_writeup", "desc": "Proof writeup"},
    {"name": "strategy_judge", "desc": "Strategy Judge: rules on a strategy after each attempt"},
    {"name": "decomposer", "desc": "Decomposer: writes the step plan"},
    {"name": "key_prover", "desc": "Key Prover: proves the key steps"},
    {"name": "detail_prover", "desc": "Detail Prover: proves the routine steps"},
    {"name": "single_prover", "desc": "Single Prover: writes whole proofs"},
    {"name": "regulator", "desc": "Regulator: decides what to do after a failed verification"},
    {"name": "structural_verifier", "desc": "Structural Verifier: checks the proof's structure"},
    {"name": "detailed_verifier", "desc": "Detailed Verifier: checks every step"},
    {"name": "literature_survey", "desc": "Literature Survey: surveys related work"},
    {"name": "adversarial", "desc": "Adversarial: searches for counterexamples"},
    {"name": "lemma_verifier", "desc": "Lemma Verifier: checks one lemma and its dependencies"},
    {"name": "escalated_verifier", "desc": "Escalated Verifier: rechecks disputed verdicts"},
    {"name": "extractor", "desc": "Extractor: recovers reusable claims from proofs"},
    {"name": "researcher", "desc": "Researcher: investigates open questions and reports findings"},
    {"name": "proof_summary", "desc": "Proof Summary: writes the final summary"},
    {"name": "harness", "desc": "Harness: QED itself, posts events and routes escalations"},
]
# A group reaches several roles; a role reaches whoever next fills it; an agent is one exact assignment.
MENTION_GROUPS = {"all", "architect", "provers", "verifiers", "worker"}
for _m in MENTION_HANDLES:
    _m["kind"] = "group" if _m["name"] in MENTION_GROUPS else "role"


def _mentions(out_dir, cfg):
    count = settings.strategist_count(out_dir, cfg)
    roles = [m for m in MENTION_HANDLES if not re.fullmatch(r"strategist_(\d)", m["name"])
             or int(m["name"][-1]) <= count]
    agents = {m["name"]:m for m in _assignment_mentions(out_dir)}
    if settings.research(cfg)["chair_led"]:
        roles = [r for r in roles if r["name"] != "lemma_verifier"]
    for seat in hybrid_store.rows(out_dir, "roster"):
        key = seat["address"]
        if board.address(key):
            agents[key] = dict(name=key, kind="agent", desc=seat.get("question") or seat["seat"])
    return roles + list(agents.values())


# ---------------------------------------------------------------------------
# Preferences (ui_scale, theme, motion, sounds, notify)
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
        "sounds": data.get("sounds") if data.get("sounds") in ("on", "off") else "on",
        "notify": data.get("notify") if data.get("notify") in ("on", "off") else "off",
    }


def _save_prefs(patch: dict) -> dict:
    cur = _load_prefs()
    if "ui_scale" in patch:
        cur["ui_scale"] = max(0.8, min(1.25, round(float(patch["ui_scale"]), 2)))
    if patch.get("theme") in ("dark", "light"):
        cur["theme"] = patch["theme"]
    if patch.get("motion") in ("on", "off"):
        cur["motion"] = patch["motion"]
    if patch.get("sounds") in ("on", "off"):
        cur["sounds"] = patch["sounds"]
    if patch.get("notify") in ("on", "off"):
        cur["notify"] = patch["notify"]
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
            + "\n\n" + prompt_text.load("shared/attachments") + "\n\n"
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


def _project_conflict(path, *, destructive=False, launching=True, resuming=()):
    if launching and (reason := subproject_manager.launch_blocker(path, resuming=resuming)):
        return JSONResponse({"error": reason}, status_code=409)
    if launching and (reason := quota_brakes.reason(path)):
        return JSONResponse({"error": reason}, status_code=409)
    if subproject_manager.stopping(path):
        return JSONResponse({"error": "The project tree is stopping. Wait for it to finish or abort at the initiating project."},
                            status_code=409)
    if destructive:
        if methodologist.busy(path):
            return JSONResponse({"error": "Wait for the Methodologist to finish before replacing project history."}, status_code=409)
        child = subproject_manager.busy_descendant(path)
        if child:
            return JSONResponse({"error": f"Stop or release the active subproject {projects.name(child)} first."},
                                status_code=409)
        if _PENDING_BOARD_CHATS.get(os.path.abspath(path)):
            return JSONResponse({"error": "Wait for pending Board replies before replacing project history."},
                                status_code=409)


def _start_run(path: str) -> int:
    if reason := quota_brakes.reason(path):
        raise RuntimeError(reason)
    if subproject_manager.stopping(path):
        raise RuntimeError("The project tree is stopping.")
    _reap_finished_procs()
    chain = subproject_manager.parent_chain(path, launching=True)
    parents = [entry[0] for entry in chain]

    def launch(token):
        clear_usage_limit(path)
        proc = start_pipeline(os.path.join(path, "problem.tex"), path, projects.config(path),
                              board_gate=token, parents=chain)
        _PROCS[os.path.abspath(path)] = proc
        projects.save_pid(path, proc.pid)
        run_watch.track(path)
        return proc.pid

    pid, token = board_queue.launch(path, launch, wait_parent=any(board_queue.starting(p) for p in parents))
    if token:
        asyncio.create_task(_finish_launch(path, pid, token, parents))
    return pid


async def _finish_launch(root, pid, token, parents):
    """The proof subprocess waits in run.sh, before any calls or smoke tests."""
    success = False
    try:
        while any(board_queue.starting(p) for p in parents):
            if not projects.running(root) or projects.pid(root) != pid:
                return
            await asyncio.sleep(.15)
        while board_queue.active(root, pid):
            if not await _dispatch_queued_asks(root, pid):
                return
            if not board_queue.active(root, pid):
                return
            if board_queue.finish_start(root, pid, token, True):
                success = True
                return
    finally:
        if not success:
            board_queue.finish_start(root, pid, token, False)
            if projects.running(root) and projects.pid(root) == pid:
                board.post(root, "orchestrator", "Startup paused before proof work. Check queued messages and "
                           "Continue to retry or cancel the pending request.", to=["human"],
                           type="event", parse_mentions=False)
        await HUB.broadcast({"type": "changed"})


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
        elif lock_cli_paths and k == "cli_path":
            # A section without a cli_path (e.g. a role) must not gain one from a payload.
            if k in old:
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
        import strategist_panel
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
            node["messages"] = [dict(id=m.get("id"), at=agents_panel._ts(m), text=_board_text(root, m),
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
            beat = projects.heartbeat(child) or {}
            live = row["state"] == "started" and projects.running(child) and not beat.get("ended")
            if not live or beat.get("state") == "quiet":
                beat = {**beat, "active": []}
            events = agents_panel.timeline_lanes(child, beat)["events"]
            import research_projects
            nodes.append(dict(id=path.name, projectId=child, parent=parent, label=row["step"], mode=row.get("mode", "tight"),
                ephemeral=research_projects.ephemeral(row), state=row["state"], active=bool(live),
                created=row["created"], started=row.get("started"), owner=row.get("owner") or row["actor"],
                title=row["theorem"], returned=row["state"] == "returned" or (row["state"] == "parked" and bool(row.get("report"))),
                usage=agents_panel.flow_usage(child), events=events))
            stack.append((child, path.name))
    return dict(root=Path(out_dir).name, projects=nodes, transfers=list(transfers.values()))


def _build_activity(out_dir: str, cfg: dict, hb: dict) -> dict:
    """Graphical Activity lens: swimlanes, role grid, messages, comm edges, provenance calls."""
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
    for pending in _PENDING_BOARD_CHATS.get(os.path.abspath(out_dir), []):
        role = pending["role"]
        label = pending.get("task") or f"Replying to Board message #{pending['id']}"
        work.append(dict(name=agents_panel.NAME.get(role, role), mode="BOARD", task=label,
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
                r["now_text"] = _doing(a0)
                r["now_elapsed"] = telemetry.fmt_duration(a0.get("elapsed", 0))
        elif r["last"]:
            r["now_text"] = _doing(agents_panel.assignment(r["last"], cfg))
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
            "text": _board_text(out_dir, m),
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
            "role": agents_panel.call_role(e),
            "color": graphs._role_color(agents_panel.call_role(e)),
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
        role = agents_panel.call_role(a)
        rname = agents_panel.NAME.get(role, role)
        active_avatars.append({"initial": rname[:1].upper(), "name": rname, "color": graphs._role_color(role)})

    journal = hybrid_store.folder(out_dir)
    try:
        version = str(journal.stat().st_mtime_ns)
        # A resumed action can finish in place, and branch receipts live one level deeper.
        latest = max((p for p in journal.glob("*.json") if re.fullmatch(r"[1-9][0-9]{0,8}", p.stem)),
                     key=lambda p: int(p.stem), default=None)
        if latest:
            version += f":{latest.stem}:{latest.stat().st_mtime_ns}"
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
        "familyFlow": _flow_family(out_dir),
        "flowUsage": agents_panel.flow_usage(out_dir),
        "flowHistory": [{k:m[k] for k in ("id","from","to","type","at","text")} for m in messages[:-160]],
        "agents": rows,
        "messages": list(reversed(messages[-160:])),
        "total_messages": len(raw_msgs),
        "queued_asks": [dict(item, sending=bool(item.get("sending") and board_queue.starting(out_dir)
                                               and projects.running(out_dir))) for item in board_queue.pending(out_dir)],
        "can_ask_now": board_queue.active(out_dir) and not board_queue.starting(out_dir),
        "pending_replies": list(_PENDING_BOARD_CHATS.get(os.path.abspath(out_dir), [])),
        "comm": {"nodes": [{"id": n, "color": graphs._role_color(n)} for n in comm_nodes], "edges": comm_edges},
        "calls": calls[:200],
    }


def _quick_controls(cfg: dict, out_dir=None) -> dict:
    q = projects.quick(cfg)
    models = list(projects.CATALOG)
    roles = []
    sc = int(q.get("strategist_count", 3))

    def _add_role(rid: str, label: str, desc: str) -> None:
        if q[rid] != "default" and q[rid] not in models:
            models.append(q[rid])
        prov = q[f"{rid}_provider"]
        model_id = q[f"{rid}_model_id"]
        effs = list(projects.efforts(prov, model_id, cfg))
        if q[f"{rid}_effort"] not in effs and not model_id.endswith("-astra"):
            effs.append(q[f"{rid}_effort"])
        roles.append({
            "id": rid,
            "label": label,
            "model": q[rid],
            "model_id": q[f"{rid}_model_id"],
            "effort": q[f"{rid}_effort"],
            "efforts": [[e, projects.effort_label(prov, e, model_id)] for e in effs],
            "help": desc,
        })

    loose = q["harness_mode"] == "loose"
    for role, description in projects.ROLES.items():
        _add_role(role, role.capitalize(), description)
    tiers = roles
    roles = []
    seats = ((cfg.get("decomposition") or {}).get("strategist") or {}).get("models") or []
    for i, lens in enumerate(projects.strategist_lenses(sc), 1):
        pinned = i <= len(seats) and (seats[i-1] or {}).get("model")
        _add_role(f"strategist_{i}", f"Strategist {i}", lens)
        roles[-1].update(inherit="Strategist", source="Override" if pinned else "Strategist")

    for rid, (label, default) in projects.AGENTS.items():
        if loose and rid == "loose_verifier":
            label = "Loose Referee / Writeup Verifier"
        tier = projects.agent_tier(cfg, rid)
        desc = f"Follows {tier.capitalize()}." if tier else "Independent model."
        if rid == "literature_survey":
            desc += " Surveys the literature before proof search."
        _add_role(rid, label, desc)
        roles[-1].update(agent=True, source=tier.capitalize() if tier else "Override")
        if default:
            roles[-1]["inherit"] = default.capitalize()

    used = list(dict.fromkeys(r["model"] for r in tiers + roles))
    summary = used[0] if len(used) == 1 else f"Models ({len(used)})"
    return {
        "roles": tiers,
        "agents": roles,
        "models": models,
        "summary": summary,
        "branches": q["branches"],
        "max_strategies_tried": q["max_strategies_tried"],
        "max_decompositions": q.get("max_decompositions", 3),
        "auto_plan_budget": q["auto_plan_budget"],
        "lightbulb": q["lightbulb"],
        **{k: q[k] for k in ("quota_only", "chair_led", "methodologist_auto", "communication_capacity", "opening_readings", *settings.LIVE_RESEARCH, "review_every", "seminar_chance")},
        "plan_budget": strategies.plan_budget(out_dir, cfg),
        "quota_brakes": quota_brakes.snapshot(cfg, out_dir),
        "max_revisions": q.get("max_revisions", 2),
        "max_proof_attempts": q.get("max_proof_attempts", 3),
        "loose_verify_rounds": q.get("loose_verify_rounds", 5),
        "hitl_mode": q.get("hitl_mode", "auto"),
        "branch_capacity": q["branch_capacity"],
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
    harness_mode = "loose" if raw_mode == "loose" else "hybrid" if settings.research(cfg)["chair_led"] else "tight"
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

    institution = hybrid_snapshot(out_dir,cfg)
    stage_flow = _build_stage_flow(out_dir, scan, hb, running, has_map)
    if institution and harness_mode=="hybrid":
        import institution_panel
        stage_flow = institution_panel.stages(institution, stage_flow, running)
    return {
        "meta": {
            "id": os.path.abspath(out_dir),
            "name": projects.name(out_dir),
            "folder": os.path.abspath(out_dir),
            "external": not _local_project(out_dir),
            "status": status,
            "running": running,
            "started": started,
            "run_pid": projects.pid(out_dir) if running else None,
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
            "subprojects": subproject_manager.snapshot(out_dir, cfg),
            "steering": (subproject_manager.steering_controls(out_dir, cfg)
                         if has_map and status not in ("Complete", "Proof verified") else None),
            "quick": _quick_controls(cfg, out_dir),
            "config": redact_config(cfg),
            "brief": _brief_text(brief_raw),
            "attachments": _attachments(out_dir),
            "prove_guidance": guidance.read(out_dir, "prove"),
            "verify_rules": guidance.read(out_dir, "verify"),
            "pause": pause if (pause and not running) else None,
            "give_up": give_up,
            "gate": gate if (gate and (not running or harness_mode=="hybrid")) else None,
            "institution": institution,
            "crash": crash,
            "resume_options": get_resume_options(out_dir) if started else [],
            "mentions": _mentions(out_dir, cfg),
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
        ignore=shutil.ignore_patterns(".ui_pid", "heartbeat.json", USAGE_LIMIT_FILE,
                                     ".qed-stop", ".qed-stop-state", ".qed-stop.lock", ".qed-parallel.json",
                                     "methodology", "provider-sessions", "resumable_calls.json",
                                     "subprojects", "subproject_origin.json", "subproject_result.json"),
    )
    prepare_resume(dest, option)
    # The attachment index uses absolute paths. Rebuild it for this copy.
    if _attachments(dest):
        _save_brief(dest, _brief_text(read_file(os.path.join(dest, "human_help", "strategist_brief.md"))))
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
    await methodologist.shutdown()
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
        if (subproject_manager.launch_blocker(d) or quota_brakes.reason(d) or subproject_manager.stopping(d)
                or _AUTO_RESUMED_UNTIL.get(key) == until_str):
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


async def _check_brakes():
    """Runs without a connected browser, including when only a child is active."""
    seen = set()
    for path in projects.all_dirs():
        try:
            if not projects.running(path):
                continue
            root = quota_brakes.tree_root(path)
            if root in seen:
                continue
            seen.add(root)
            if not await asyncio.to_thread(quota_brakes.reason, root):
                continue
            async with contextlib.AsyncExitStack() as held:
                for member in [root, *subproject_manager.descendants(root)]:
                    await held.enter_async_context(_launch_lock(member))
                if await asyncio.to_thread(run_control.stop_tree, root, {}, "safe_now", brake=True):
                    await HUB.broadcast({"type": "changed"})
        except Exception as exc:
            print(f"[quota brake] {path}: {exc}", flush=True)


def _crash_stop(path, reason):
    root = quota_brakes.tree_root(path)
    run_control.stop_tree(root, {}, "safe", crash=True)
    for member in dict.fromkeys([path, root]):
        board.post(member, "orchestrator", f"Crash in {projects.name(path)}. Safe Stop requested "
                   f"for the project tree. Continue from saved work after review. {reason}",
                   to=["human", "strategist"], type="event", parse_mentions=False)


def _stop_orphan(path):
    if (not Path(path, "subproject_origin.json").exists() or not projects.running(path)
            or subproject_manager.stopping(path)):
        return
    if reason := subproject_manager.launch_blocker(path):
        beat = projects.heartbeat(path)
        mode = "safe" if beat.get("safe_stop") and beat.get("switch_run") else "immediate"
        run_control.stop_tree(path, {"pid": projects.pid(path)}, mode, crash=True)
        board.post(path, "orchestrator", "Child stopped. " + reason, to=["human", "strategist"],
                   type="event", parse_mentions=False)


async def _ticker() -> None:
    """Gentle 2s ticker while any project is running so timers stay live and children are reaped."""
    next_review = 0
    while True:
        await asyncio.sleep(2.0)
        _reap_finished_procs()
        for path in projects.all_dirs():
            try:
                async with _launch_lock(path):
                    run_watch.inspect_launch(path, _crash_stop, _continue_project)
                    _stop_orphan(path)
            except Exception as exc:
                print(f"[run watcher] {path}: {exc}", flush=True)
        await _check_brakes()
        if time.monotonic() >= next_review:
            next_review = time.monotonic() + 15
            for out in projects.all_dirs():
                if not subprojects.read_object(Path(out, "heartbeat.json")).get("methodologist_auto"):
                    continue
                try:
                    async with _launch_lock(out):
                        if methodologist.start(out, _review_changed, automatic=True):
                            await _review_changed()
                except ValueError:
                    pass  # Active family, waiting for quota or changed settings.
                except Exception as exc:
                    print(f"[methodologist] {out}: {exc}", flush=True)
        for root in projects.all_dirs():
            if not Path(root, "subprojects").is_dir():
                continue
            try:
                if board_queue.starting(root):
                    continue
                if projects.running(root):
                    refutation_review.schedule(root, _review_obstruction)
                if not subproject_manager.needs_sync(root):
                    continue
                async with _launch_lock(root):
                    if _resolve_project(root):
                        subproject_manager.sync(root, _start_run)
                        await HUB.broadcast({"type": "changed"})
            except Exception as exc:
                print(f"[subprojects] {root}: {exc}", flush=True)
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
    return JSONResponse({"projects": subproject_manager.indent(rows)})


async def api_create_project(request: Request) -> JSONResponse:
    body = await request.json()
    thm = (body.get("theorem") or "").strip()
    if not thm:
        return JSONResponse({"error": "Write the theorem first."}, status_code=400)
    cfg = body.get("config") or projects.defaults()
    try:
        quota_brakes.rules(cfg)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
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
    try:
        if "quick" in body:
            cfg = projects.apply_quick(existing, **body["quick"])
        else:
            cfg = _merge_preserved_secrets(existing, body.get("config") or {})
        quota_brakes.rules(cfg)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    projects.save_defaults(cfg)
    return JSONResponse({"config": redact_config(cfg), "quick": _quick_controls(cfg)})


_snapshot_tasks: dict[str, asyncio.Task] = {}


async def _project_response(out_dir: str) -> JSONResponse:
    try:
        # Keep the event loop free for WebSockets, static assets and stop requests.
        return await asyncio.to_thread(lambda: JSONResponse(build_project_snapshot(out_dir)))
    finally:
        _snapshot_tasks.pop(out_dir, None)


async def api_project_snapshot(request: Request) -> JSONResponse:
    out_dir = _resolve_project(request.query_params.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    task = _snapshot_tasks.get(out_dir)
    if task is None:
        task = asyncio.create_task(_project_response(out_dir))
        _snapshot_tasks[out_dir] = task
    return await asyncio.shield(task)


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
    rel = None
    if path and Path(path).resolve().is_relative_to(Path(out_dir).resolve()) and Path(path).is_file():
        rel = Path(path).resolve().relative_to(Path(out_dir).resolve()).as_posix()
    else:
        path = None
    note = None
    if made and (match := re.fullmatch(r"qed:board/(\d+)", addr)):
        note = next((_board_text(out_dir, m) for m in board.read_all(out_dir)
                     if str(m.get("id")) == match[1]), None)
    if made and (match := re.fullmatch(r"qed:bank/(L\d+)", addr)):
        note = (lemma_bank.get(out_dir, match[1]) or {}).get("statement")
    return JSONResponse({
        "address": addr, "rel": rel, "note": note,
        "makers": [{"author": e["author"], "call": e["call"], "ts": e["ts"]} for e in made],
        "path": os.path.abspath(path) if (path and os.path.exists(path)) else None,
    })


def _local_project(path: str) -> bool:
    folder = Path(path).absolute()
    root = Path(projects.ROOT).absolute()
    return (folder.parent == root and folder.name != ".trash" and not folder.is_symlink()
            and folder.resolve() == root.resolve() / folder.name)


async def api_delete_project(request: Request) -> JSONResponse:
    body = await request.json()
    path = _resolve_project(body.get("id"))
    if not path:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    async with _launch_lock(path):
        if (blocked := _project_conflict(path, destructive=True, launching=False)):
            return blocked
        if not _resolve_project(path) or body.get("confirmed") is not True or body.get("name") != projects.name(path):
            return JSONResponse({"error": "Confirm the current project before deleting."}, status_code=409)
        if projects.running(path) or _PENDING_BOARD_CHATS.get(os.path.abspath(path)):
            return JSONResponse({"error": "Wait for the project to stop first."}, status_code=409)
        external = not _local_project(path)
        if body.get("external") is not external:
            return JSONResponse({"error": "Project location changed. Refresh first."}, status_code=409)
        try:
            if not external:
                trash = Path(projects.ROOT) / ".trash"
                trash.mkdir(exist_ok=True)
                if trash.is_symlink() or trash.resolve() != Path(projects.ROOT).resolve() / ".trash":
                    raise OSError("Invalid trash folder")
                stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
                Path(path).rename(trash / (stamp + "-" + Path(path).name))
            elif path in projects._external():
                projects.remove_external(path)
            else:
                return JSONResponse({"error": "Cannot delete a linked project folder."}, status_code=409)
        except OSError:
            return JSONResponse({"error": "Could not remove this project. Check folder permissions and open files."}, status_code=409)
        _AUTO_RESUMED_UNTIL.pop(os.path.abspath(path), None)
    await HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True})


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


def _recent_proof_context(path):
    root = Path(path).resolve()
    files = []
    for pattern in ("proof.md", "loose/*/proof.md", "loose/*/referee_round_*.md",
                    "decomposition/attempt_*/revision_*/proof_*/proof.md"):
        for item in root.glob(pattern):
            with contextlib.suppress(OSError):
                if item.resolve().is_relative_to(root) and item.is_file():
                    files.append((item.stat().st_mtime, item))
    excerpts = []
    for _, item in sorted(files, reverse=True)[:4]:
        with contextlib.suppress(OSError):
            with item.open("rb") as stream:
                stream.seek(max(0, item.stat().st_size - 1800))
                excerpts.append(str(item.relative_to(root)) + "\n" + stream.read(1800).decode("utf8", "replace"))
    return "\n".join(excerpts)


async def _summarize_run(path, cfg, role, provider, model):
    import model_runner as mr
    _, options = mr.resolve_agent_provider_config(cfg, {"provider": provider, "model": model})
    options.update(call_timeout_seconds=60, permission_mode="plan", tools=["Read"])
    active = projects.heartbeat(path).get("active", [])
    prompt = (
        prompt_text.load("shared/handoff#outgoing", role=role) + "\n"
        + str(active)[:2000] + "\n" + _chat_context_snapshot(path, role)[:18000]
        + "\nRecent proof excerpts (file endings)\n" + _recent_proof_context(path)
    )
    with tempfile.TemporaryDirectory() as scratch:
        opts = mr.make_claude_options(options, scratch) if provider == "claude" else None
        if opts:
            opts["call_timeout_seconds"] = 60
        try:
            reply = await asyncio.wait_for(mr.run_model(
                provider, prompt, scratch, {**cfg, provider: options},
                claude_opts=opts, call_name="handoff_" + role,
            ), timeout=65)
        except mr.ModelRunnerError as exc:
            if isinstance(exc, mr.UsageLimitError) or mr.is_usage_limit(exc, exc.stderr, exc.stdout):
                return ""
            raise
    if not reply or not reply.strip() or mr.is_usage_limit(reply):
        raise ValueError("No usable handoff")
    return reply.strip()


def _publish_effort_settings(path, beat, quick, changed):
    import model_handoff
    run = beat.get("switch_run")
    if not run:
        return "resume"
    if beat.get("live_effort"):
        assignments = {key.removesuffix("_effort"): (
            quick[key.removesuffix("_effort") + "_provider"],
            quick[key.removesuffix("_effort") + "_model_id"], value)
            for key, value in quick.items() if key.endswith("_effort")}
        model_handoff.publish_efforts(path, run, assignments)
        return "next"
    # Runners predating effort snapshots can schedule same-model changes
    # only for roles they already understand.
    if len(changed) == 1 and beat.get("live_timing"):
        role = changed[0]
        if beat.get("live_agents") or role in ("orchestrator", "strategist", "architect", "worker") or role.startswith("strategist_"):
            model_handoff.publish(path, run, role, quick[role + "_provider"],
                                  quick[role + "_model_id"], quick[role + "_effort"], "next")
            return "next"
    return "resume"


async def api_switch_model(request: Request) -> JSONResponse:
    import model_handoff
    body = await request.json()
    path = _resolve_project(body.get("id"))
    if not path:
        return JSONResponse({"error": "Project not found."}, status_code=404)

    def conflict(message):
        return JSONResponse({"error": message}, status_code=409)

    lock = _launch_lock(path)
    if lock.locked():
        return conflict("Another run change is in progress.")
    async with lock:
        cfg = projects.config(path)
        role, target = body.get("role"), body.get("target")
        controls = _quick_controls(cfg)
        if (body.get("confirmed") is not True or not isinstance(target, str)
                or not target.strip() or role not in [r["id"] for r in controls["roles"] + controls["agents"]]):
            return conflict("Confirm a valid model change.")
        q = projects.quick(cfg)
        provider, model = q[role + "_provider"], q[role + "_model_id"]
        try:
            dest, new_model = projects.resolve(target)
            if not re.fullmatch(r"[a-zA-Z0-9_.:/-]{1,160}", new_model):
                raise ValueError("Invalid model ID.")
            updated = projects.apply_quick(copy.deepcopy(cfg), **{role: target})
        except ValueError as exc:
            return conflict(str(exc))
        pid = projects.pid(path) if projects.running(path) else None
        note = projects.usage_limit(path) or {}
        if (body.get("fromModel") != model or pid != body.get("pid")
                or (provider, model) == (dest, new_model)
                or (not pid and not note)):
            return conflict("Run or model changed. Refresh and choose again.")

        beat = projects.heartbeat(path) if pid else {}
        run_id = beat.get("switch_run")
        if pid and (role in projects.AGENTS or role == "librarian") and not beat.get("live_agents"):
            return conflict("This runner needs a resume before switching individual agents.")
        if subproject_manager.stopping(path):
            return conflict("Wait for the project tree to stop before switching models.")
        timing = body.get("timing", "immediate")
        if timing not in ("next", "immediate"):
            return conflict("Choose a valid switch time.")
        if timing == "next" and not (run_id and beat.get("live_timing")):
            return conflict("This runner does not support next-step switching. No changes made.")
        if pid and not run_id:
            return conflict("Live switching requires a runner launched with this update. "
                            "If the run is starting, try again shortly. No branches were stopped.")
        summary = ""
        limited = bool(note and note.get("provider", provider) == provider)
        if limited and note.get("until"):
            with contextlib.suppress(ValueError, TypeError):
                limited = datetime.datetime.fromisoformat(note["until"]).timestamp() > time.time()
        if reason := quota_brakes.snapshot(updated, path, monitor=True).get("hit"):
            return conflict(reason)
        if timing == "immediate" and not limited and body.get("skip") is not True:
            try:
                summary = await _summarize_run(path, cfg, role, provider, model)
            except Exception:
                return JSONResponse({"needsConfirmation": True})

        if (projects.config(path) != cfg or (projects.pid(path) if projects.running(path) else None) != pid
                or (not pid and projects.usage_limit(path) != note)):
            return conflict("Run changed during handoff. Refresh and choose again.")
        try:
            if pid and projects.heartbeat(path).get("switch_run") != run_id:
                return conflict("Run changed during handoff. Refresh and choose again.")
            if timing == "immediate":
                model_handoff.save(path, role, dest, new_model, summary)
            projects.save_config(path, updated)
            if pid:
                try:
                    if beat.get("live_effort"):
                        _publish_effort_settings(path, beat, projects.quick(updated), [])
                    model_handoff.publish(path, run_id, role, dest, new_model,
                                          projects.quick(updated)[role + "_effort"], timing)
                except OSError:
                    projects.save_config(path, cfg)
                    raise
            else:
                _start_run(path)
        except Exception:
            await HUB.broadcast({"type": "changed"})
            return conflict("Switch interrupted. Check the selected model and run status before continuing.")
    await HUB.broadcast({"type": "changed"})
    return JSONResponse({"saved": bool(summary)})


async def api_update_config(request: Request) -> JSONResponse:
    body = await request.json()
    out_dir = _resolve_project(body.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    if _launch_lock(out_dir).locked():
        return JSONResponse({"error": "Use the model picker to switch during a run."}, status_code=409)
    with locks.FileLock(str(Path(out_dir, ".qed-config.lock"))):
        response = _save_settings(out_dir, body)
    if response.status_code == 200:
        await HUB.broadcast({"type": "changed"})
    return response


def _save_settings(out_dir, body):
    """Serialize read/modify/publish across the default and EVA listeners."""
    try:
        existing = projects.config(out_dir)
        before = projects.quick(existing)
        reviewed = {k: settings.strategist(existing)[k] for k in settings.REVIEW_KEYS}
        if "quick" in body:
            cfg = projects.apply_quick(copy.deepcopy(existing), **body["quick"])
        else:
            cfg = _merge_preserved_secrets(existing, body.get("config") or {})
        quota_brakes.rules(cfg)
        after = projects.quick(cfg)
        if projects.running(out_dir) and before["chair_led"] != after["chair_led"]:
            raise ValueError("Safe Stop before changing Orchestrator control.")
        transition = before["harness_mode"] != after["harness_mode"]
        if transition and (projects.running(out_dir) or subproject_manager.busy_descendant(out_dir)
                           or hitl.active_gate(out_dir) or projects.usage_limit(out_dir)
                           or any(r["state"] in subprojects.WAITING for r in subprojects.requests(out_dir))):
            raise ValueError("Finish pending decisions and Safe Stop before changing execution mode.")
        if projects.running(out_dir) and before["quota_only"] != after["quota_only"]:
            raise ValueError("Stop the project before changing the proof mode or strategy map.")
        if any(row["state"] in subprojects.WAITING and (not subprojects.research_enabled(out_dir,cfg)
               or (not row.get("research") and (not after["quota_only"] or not subprojects.enabled(out_dir,cfg))))
               for row in subprojects.requests(out_dir)):
            raise ValueError("Resolve pending subprojects before disabling the parent strategy map.")
        if before["branches"] != after["branches"]:
            if after["branches"] < 1:
                raise ValueError("Choose at least one strategy branch.")
            parent, linked = subproject_manager.parent_request(out_dir)
            if linked and after["branches"] > 1:
                return JSONResponse({"error": "An attached subproject shares one parent slot. "
                                     "Increase parallelism on the parent instead."}, status_code=409)
            permitted = branches.names(after["branches"])
            if set(strategies.steering(out_dir)) - set(permitted):
                raise ValueError("Finish the pending strategy change before removing that branch.")
            for row in subprojects.requests(out_dir):
                if row["state"] in subprojects.WAITING and not row.get("execution") and subprojects.slot(row) not in permitted:
                    return JSONResponse({"error": f"{subprojects.slot(row)} is reserved for "
                                         f"{row['strategy']} {row['step']}. Finish or release the delegation "
                                         "before removing that slot."}, status_code=409)
        beat = projects.heartbeat(out_dir)
        deferred = (body.get("deferModel") is True and "quick" in body and
                    (not beat.get("switch_run") or (not beat.get("live_agents")
                     and set(body["quick"]).issubset(set(projects.AGENTS) | {"librarian"}))))
        if not deferred and any(after[k] != v for k, v in before.items()
                                if k.endswith("_model_id") and k in after) and (
                projects.running(out_dir) or projects.usage_limit(out_dir)):
            return JSONResponse({"error": "Use the model picker to switch during a run."}, status_code=409)
        effort_roles = [key.removesuffix("_effort") for key in body.get("quick", {})
                        if key.endswith("_effort") and key in after]
        effort_timing = None
        if transition:
            import research_projects
            research_projects.record_transition(out_dir, before["harness_mode"], after["harness_mode"],
                                                "Operator changed mode at a stopped checkpoint.")
        projects.save_config(out_dir, cfg)
        if effort_roles and projects.running(out_dir):
            try:
                effort_timing = _publish_effort_settings(out_dir, beat, after, effort_roles)
            except OSError:
                projects.save_config(out_dir, existing)
                return JSONResponse({"error": "Could not send effort settings to the runner."}, status_code=409)
        if before["hitl_mode"]!=after["hitl_mode"] and after["hitl_mode"]=="auto" and hybrid_store.read(out_dir,"human"):
            hybrid_store.write(out_dir,"human",dict(joined=False,available=False))
        limits = {k: after[k] for k in (*settings.PLAN_KEYS, "max_strategies_tried")}
        review_changed = reviewed != {k: settings.strategist(cfg)[k] for k in settings.REVIEW_KEYS}
        if review_changed or any(after[k] != before[k] for k in ("branches", "strategist_count", "hitl_mode", "lightbulb", *settings.LIVE_RESEARCH, *limits)):
            beat = projects.heartbeat(out_dir)
            if beat.get("live_branches") and beat.get("switch_run"):
                try:
                    run_watch.publish_settings(out_dir, beat["switch_run"], cfg)
                except OSError:
                    projects.save_config(out_dir, existing)
                    return JSONResponse({"error": "Could not publish the new limits."}, status_code=409)
                if (any(after[k] != before[k] for k in limits) or after["branches"] > 4
                        or before["strategist_count"] != after["strategist_count"]):
                    run_watch.upgrade(out_dir, beat)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "quick": _quick_controls(cfg, out_dir), "effortTiming": effort_timing})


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
            name = re.sub(r'[<>:"/\\|?*@\x00-\x1f]', '_', os.path.basename(f.filename)).strip(" .")
            if not name or Path(name).is_reserved():
                name = "attachment"
            stem, ext = os.path.splitext(name)
            index = 1
            while True:
                try:
                    with open(os.path.join(dest, name), "xb") as fh:
                        shutil.copyfileobj(f.file, fh)
                    break
                except FileExistsError:
                    index += 1
                    name = f"{stem} ({index}){ext}"
            saved.append(name)
    await form.close()
    brief_path = os.path.join(out_dir, "human_help", "strategist_brief.md")
    _save_brief(out_dir, _brief_text(read_file(brief_path)))
    await HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True, "saved": saved, "attachments": _attachments(out_dir)})


_PENDING_BOARD_CHATS: dict[str, list[dict]] = {}


def _resolve_chat_role_cfg(cfg: dict, target: str, *, review=False) -> dict:
    """Resolve a board handle to a read-only, responsive model role config."""
    import roles
    target = roles.model_role(board.base_handle(target))
    tiers = cfg.get("tiers") or {}
    decomp_models = (cfg.get("decomposition") or {}).get("models") or {}
    pipe_cfg = cfg.get("pipeline") or {}
    loose_cfg = cfg.get("loose") or {}

    raw: dict | None = None
    if target in roles.SPECIALISTS or target == "key_prover":
        raw = roles.agent(cfg, target)
    elif re.match(r"^strategist_[1-5]$", target):
        raw = roles.seat(cfg, int(target[-1]))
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
        resolved["tools"] = ["Read", "Glob", "Grep"]
    elif prov == "gemini":
        resolved["approval_mode"] = "plan"
    if not review and target not in roles.SPECIALISTS and target != "strategist":
        if prov in ("claude", "codex"):
            resolved["reasoning_effort"] = "medium"
        elif prov == "gemini":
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
        ("Failure Analysis", os.path.join("decomposition", "failure_analysis.md"), 2000),
        ("Literature Digest", os.path.join("related_info", "related_work_digest.md"), 1500),
        ("Strategy Map", os.path.join("strategies", "STRATEGIES.md"), 1800),
        ("Human Brief", os.path.join("human_help", "strategist_brief.md"), 900),
        ("Prove Guidance", os.path.join("human_help", "additional_prove_human_help_global.md"), 900),
    ):
        if target == "strategist" and label in ("Human Brief", "Prove Guidance"):
            continue  # The Orchestrator gets the entire current Brief with dispatch instructions.
        txt = read_file(os.path.join(out_dir, rel)).strip()
        if txt:
            parts.append(f"## {label}\n{txt[:cap]}")

    # Latest decomposition plan if present
    plans = graphs.plans(out_dir)
    if plans:
        a, r = plans[-1]
        p_txt = read_file(os.path.join(attempt_store.attempt_dir(out_dir, a), f"revision_{r}", "decomposition.yaml")).strip()
        if p_txt:
            parts.append(f"## Latest Plan (Attempt {a}, Revision {r})\n```yaml\n{p_txt[:1800]}\n```")

    recent = [m for m in board.read_all(out_dir) if m.get("type") != "event"][-16:]
    if recent:
        parts.append("## Recent Agent Board Conversation\n" + board.format_messages(recent))
    return "\n\n".join(parts)


def _continue_project(root):
    """Recheck deferred delegations only after the parent launch succeeds."""
    pid = _start_run(root)
    subproject_manager.continued(root, pid)


async def _dispatch_queued_asks(root, pid):
    while (claimed := board_queue.claim(root, pid)):
        item, msg = claimed
        delivered = False
        try:
            if item.get("post_type") or item.get("answered"):
                delivered = True
            else:
                delivered = await _run_board_chat(root, item["target"], msg["id"], msg["text"],
                                                  pid=pid, review=item["review"]) is not False
        finally:
            board_queue.acknowledge(root, item, pid, delivered=delivered)
        if not delivered:
            return False
    return not board_queue.pending(root)


async def _perform_override_give_up(
    out_dir: str,
    extra: int = 3,
    *,
    actor: str = "human",
    reason: str = "",
    strategy: str = "",
    guidance_note: str = "",
) -> dict:
    """Override a GIVE_UP / failed-proof state, preserve prior attempts, grant +extra attempts, and launch."""
    extra = max(1, min(50, int(extra)))
    async with _launch_lock(out_dir):
        if reason := subproject_manager.launch_blocker(out_dir):
            raise RuntimeError(reason)
        if reason := quota_brakes.reason(out_dir):
            raise RuntimeError(reason)
        if subproject_manager.stopping(out_dir):
            raise RuntimeError("The project tree is stopping.")
        if projects.running(out_dir):
            raise RuntimeError("Project is already running.")
        attempts = list_attempt_dirs(out_dir)
        latest = max(attempts) if attempts else 0
        cfg = projects.config(out_dir)
        decomp_cfg = dict(cfg.get("decomposition") or {})
        next_attempt = latest + 1
        previous = [latest] if latest else []
        # Even a single strategy branch resumes its own registry cursor.
        # Advance each terminal line, leaving unrelated checkpoints alone.
        registry = branches.registry(out_dir)["branches"]
        if registry:
            from decomposition_prover import detect_decomposition_resume
            names = branches.names(settings.parallel(cfg)["branches"])
            heads = sorted(
                ((registry[name]["attempts"][-1], name) for name in names
                 if registry.get(name, {}).get("attempts") and registry[name]["status"] != "done"),
                reverse=True,
            )
            failed = [(a, name) for a, name in heads
                      if detect_decomposition_resume(out_dir, a)["resume_point"] == "give_up"]
            targets = failed or heads[:1]
            if targets:
                previous = [a for a, _ in targets]
                fresh = [branches.restart_attempt(out_dir, name, latest) for _, name in targets]
                next_attempt = fresh[0]

        managed = settings.research(cfg)["quota_only"]
        if managed:
            new_max = None
            extra = 0
        else:
            cur_max = strategies.plan_budget(out_dir, cfg)["limit"]
            new_max = max(cur_max, latest, next_attempt - 1) + extra
            decomp_cfg["max_decompositions"] = new_max
            cfg["decomposition"] = decomp_cfg
            projects.save_config(out_dir, cfg)

        closed = [strategies.close_active_attempt(
            out_dir, a, note=f"attempt {a}: GIVE_UP (overridden by @{board.public_handle(actor)})"
        ) for a in previous]
        closed_sid = ", ".join(filter(None, closed))

        assigned_sid = None
        req_sid = (strategy or "").strip().upper()
        if req_sid and strategies.get(out_dir, req_sid):
            st_entry = (strategies.statuses(out_dir).get(req_sid) or {})
            if st_entry.get("status") in ("blocked", "exhausted"):
                strategies.reopen(out_dir, req_sid, reason or f"overridden by @{board.public_handle(actor)}")
            picked = strategies.assign(out_dir, next_attempt, preferred=req_sid)
            if picked:
                assigned_sid = picked["id"]

        strategies.request_continue(out_dir, extra_strategies=extra,
                                    expand=not assigned_sid and strategies.untried_count(out_dir) == 0)

        extra_guidance = (guidance_note or "").strip() or (reason.strip() if actor != "human" else "")
        if extra_guidance:
            old_g = guidance.read(out_dir, "prove")
            header = f"\n\n## Override direction from @{board.public_handle(actor)} (Attempt {next_attempt})\n"
            guidance.save(out_dir, "prove", (old_g.rstrip() + header + extra_guidance + "\n").lstrip())

        clear_completion_markers(out_dir)
        os.makedirs(
            os.path.join(attempt_store.attempt_dir(out_dir, next_attempt), "revision_1", "proof_1"),
            exist_ok=True,
        )
        actor_label = "Human" if actor == "human" else f"@{board.public_handle(actor)}"
        note = (f"{actor_label} overrode GIVE_UP. Continuing at attempt {next_attempt} under Orchestrator review." if managed else
            f"{actor_label} overrode GIVE_UP and granted +{extra} attempts "
            f"(budget now {new_max}; advancing to attempt {next_attempt}"
            + (f", assigned {assigned_sid}" if assigned_sid else "")
            + (f", marked {closed_sid} blocked" if closed_sid else "")
            + ")."
        )
        try:
            board.post(out_dir, actor, note, type="event", parse_mentions=False)
        except Exception:
            pass
        _continue_project(out_dir)
    await HUB.broadcast({"type": "changed"})
    return {
        "ok": True,
        "next_attempt": next_attempt,
        "max_decompositions": new_max,
        "extra": extra,
        "strategy": assigned_sid,
    }


async def _board_agent(out_dir, cfg, role, prompt, call_name):
    """Give Board replies research tools without joining the pipeline heartbeat."""
    import agent_runner
    import model_runner as mr

    async def answer(agent_role_cfg, prompt, call_name, instructions=None, **kwargs):
        provider, merged = mr.resolve_agent_provider_config(cfg, agent_role_cfg)
        merged = dict(merged, call_timeout_seconds=600)
        opts = mr.make_claude_options(merged, out_dir) if provider == "claude" else None
        return await mr.run_model(provider, prompt, out_dir, {**cfg, provider: merged},
                                  claude_opts=opts, call_name=call_name, instructions=instructions)

    named = dict(agent_role_cfg=role, prompt=prompt, working_dir=out_dir, config=cfg, call_name=call_name)
    return await agent_runner.with_tools(answer, (), named, read_only=True)


def _apply_chair_controls(out_dir, actions, reason, choices) -> str:
    """Carry out the Orchestrator's validated qed-control actions for the operator; report each."""
    done = []
    if settings.research(projects.config(out_dir))["quota_only"]:
        allowed = [a for a in actions if a["do"] != "grant_plans"
                   and not (a["do"] == "set" and a["key"] in chair_control.LEGACY_LIMITS)]
        if len(allowed) != len(actions):
            done.extend(f"Skipped {a.get('key', a['do'])}. The Orchestrator reviews further work without a count limit."
                        for a in actions if a not in allowed)
        actions = allowed
    quick = {a["key"]: a["value"] for a in actions if a["do"] == "set" and a["key"] in chair_control.QUICK}
    review = {a["key"]: a["value"] for a in actions if a["do"] == "set" and a["key"] not in chair_control.QUICK}
    if quick or review:
        if _launch_lock(out_dir).locked():
            done.append("Settings not changed: the project is starting or stopping. Ask again in a moment.")
        else:
            with locks.FileLock(str(Path(out_dir, ".qed-config.lock"))):
                for body in ([{"quick": quick}] if quick else []) + ([{"review": review}] if review else []):
                    if "review" in body:
                        cfg = copy.deepcopy(projects.config(out_dir))
                        section = cfg.setdefault("decomposition", {}).setdefault("strategist", {})
                        section.update(body.pop("review"))
                        body = {"config": cfg}
                    response = _save_settings(out_dir, body)
                    changed = ", ".join(f"{k} = {v}" for k, v in (quick if "quick" in body else review).items())
                    if response.status_code == 200:
                        done.append(f"Set {changed}.")
                    else:
                        done.append(f"Not set ({changed}): {json.loads(response.body).get('error', 'rejected')}")
    for a in actions:
        try:
            if a["do"] == "convene":
                chair_control.request_round(out_dir, a["mode"], reason)
                done.append(f"The panel will meet for {a['mode']} at the next branch checkpoint.")
            elif a["do"] == "jump":
                chair_control.request_jump(out_dir, a["branch"], a["to"], reason)
                done.append(f"{a['branch']} will move to {a['to'].replace('_', ' ')} after its current agent call.")
            elif a["do"] == "grant_plans":
                slot = choices[a["branch"]]
                if not slot.get("current"):
                    raise ValueError(f"{a['branch']} has no current strategy to extend.")
                with subprojects.lock(out_dir):
                    strategies.steer(out_dir, a["branch"], slot["current"], slot["attempt"],
                                     extra=a["plans"], config=projects.config(out_dir))
                if projects.running(out_dir):
                    run_watch.upgrade(out_dir, projects.heartbeat(out_dir))
                done.append(f"{slot['current']} on {a['branch']} gets {a['plans']} more plans.")
        except (ValueError, OSError, KeyError) as exc:
            done.append(f"Not applied ({a['do']}): {exc}")
    if not projects.running(out_dir) and any(a["do"] in ("convene", "jump") for a in actions):
        done.append("The project is not running: these take effect when you Continue.")
    note = "**Orchestrator actions.** " + " ".join(done)
    board.post(out_dir, "orchestrator", note + "\n" + reason, to=["human", "strategist"], type="event",
               parse_mentions=False)
    return note


async def _run_board_chat(out_dir: str, target: str, msg_id: int, question_text: str, *, pid=None, review=False) -> bool | None:
    key = os.path.abspath(out_dir)
    entry = {"id": msg_id, "role": target, "started": time.time()}
    _PENDING_BOARD_CHATS.setdefault(key, []).append(entry)
    await HUB.broadcast({"type": "changed"})
    try:
        import model_runner as mr
        import dialogue
        cfg = projects.config(out_dir)
        conversation = dialogue.command(question_text)
        if conversation:
            kind, payload = conversation
            async def participant(**kwargs):
                if not board_queue.active(out_dir, pid):
                    raise ValueError("Discussion paused. The project is stopping or waiting.")
                entry["task"] = kind.upper() + " · " + (payload["question"] or "Open exchange")
                return await mr.run_model_for_agent(**kwargs)

            if kind == "seminar":
                import agent_runner
                import research
                with agent_runner.use(participant):
                    agenda = research.session_plan(out_dir, cfg, f"human/{msg_id}")
                    if payload.get("agents"):
                        import seminar
                        agenda = seminar.select(out_dir, agenda, payload["agents"])
                    await research.hold_seminar(out_dir, cfg, None, payload["question"], agenda, f"human/{msg_id}")
                return True
            await dialogue.discuss(out_dir, cfg, None, "strategist", kind, payload, f"human/{msg_id}",
                                   runner=participant)
            return True
        role_cfg = _resolve_chat_role_cfg(cfg, target)
        provider, merged = mr.resolve_agent_provider_config(cfg, role_cfg)
        command = subprojects.COMMAND.match(question_text)
        delegation = ""
        expected, direct = None, False
        if target == "strategist" and subprojects.enabled(out_dir, cfg):
            expected, direct = subprojects.delegation_target(out_dir, question_text)
        elif command:
            raise ValueError("Ask the Orchestrator (@orchestrator) in a tight-mode parent project.")
        if expected:
            try:
                delegation = (subprojects.review_prompt(out_dir, *expected, config=cfg)
                              + "\n" + prompt_text.load("orchestrator/delegation#chat"))
            except (ValueError, yaml.YAMLError) as exc:
                if direct:
                    board.post(out_dir, "orchestrator", f"No child launched. {exc}", to=["human"],
                               type="answer", reply_to=msg_id, parse_mentions=False)
                    return
                # Still answer questions about a route that cannot be delegated.
                delegation = ""
        choices = (chair_actions.portfolio(out_dir, cfg)
                   if target == "strategist" and not delegation and not command else {})
        controls = (chair_control.instructions(out_dir, cfg, sorted(choices))
                    if target == "strategist" and not delegation and not command else "")
        ctx_text = _chat_context_snapshot(out_dir, target)
        if board.address(target):
            ctx_text += assignment_directory.render(out_dir, extra=[target], only={target})
        ctx_text += "\n" + board.for_instance(out_dir, target)
        prompt = (
            prompt_text.load("collaboration/board#reply", handle=board.public_handle(target), msg_id=msg_id, question_text=question_text, context=ctx_text, delegation=delegation) + chair_actions.instructions(out_dir, choices, chat=True) + controls
        )
        if target == "strategist":
            if not delegation:
                prompt += "\n" + family_chair.orientation(cfg, out_dir)
            prompt += "\n" + board.chair_guidance(out_dir)
        if target == "strategist":
            prompt = family_chair.without_meters(prompt)
        reply = await _board_agent(out_dir, cfg, role_cfg, prompt, f"board_chat_{target}_{msg_id}")
        reply_text = (reply or "").strip() or "(empty response)"
        if target == "strategist" and board.parse_response_posts(reply_text):
            sent = board.dispatch(out_dir, board.parse_response_posts(reply_text), f"chat/{msg_id}")
            reply_text = board.strip_posts(reply_text)
            reply_text += ("\n\nGuidance queued for " + ", ".join("@" + h for h in dict.fromkeys(sent))
                           if sent else "\n\nNo agent guidance was queued.")
        if controls and chair_control.BLOCK.search(reply_text):
            original = reply_text
            reply_text = chair_control.BLOCK.sub("", reply_text).strip()
            try:
                actions, reason = chair_control.parse(original, sorted(choices))
                reply_text += "\n\n" + _apply_chair_controls(out_dir, actions, reason, choices)
            except ValueError as exc:
                reply_text += f"\n\nNo control action. {exc}"
        proposals = subprojects.BLOCK.findall(reply_text)
        if chair_actions.BLOCK.search(reply_text):
            original = reply_text
            reply_text = chair_actions.BLOCK.sub("", reply_text).strip()
            try:
                if not choices or not board_queue.active(out_dir, pid):
                    raise ValueError("Only the active project's Orchestrator can change a free strategy branch.")
                explicit = bool(chair_actions.DIRECT.search(question_text)) and "?" not in question_text
                note = chair_actions.propose(out_dir, projects.config(out_dir), choices, original,
                                             review=review or not explicit, operator=True)
                reply_text += "\n\n" + note
                run_watch.upgrade(out_dir, projects.heartbeat(out_dir))
            except (OSError, ValueError) as exc:
                reply_text += f"\n\nNo strategy change. {exc}"
        elif proposals and delegation:
            reply_text = subprojects.BLOCK.sub("", reply_text).strip()
            try:
                if len(proposals) != 1:
                    raise ValueError("Request only one theorem at a time.")
                payload = json.loads(proposals[0])
                latest = projects.config(out_dir)
                row, created = await family_chair.delegate(
                    out_dir, latest, None, payload, expected=expected, direct=direct,
                    parent_pid=pid, review=review or not direct or settings.hitl(cfg)["mode"] == "hitl",
                    defer=not board_queue.active(out_dir, pid))
                if created:
                    note = {"pending": "Awaiting your approval.", "deferred": "Queued until you continue this project."}.get(
                        row["state"], "Submitted for launch.")
                else:
                    note = "Already requested. See the existing subproject."
                reply_text += f"\n\n**{row['strategy']} {row['step']} subproject.** {note}"
            except (ValueError, OSError, yaml.YAMLError) as exc:
                reply_text += f"\n\n**No child launched.** {exc}"
        elif command:
            reply_text += "\n\nNo subproject request was returned. No child was launched."
        board.post(
            out_dir,
            target,
            reply_text,
            to=["human"],
            type="answer",
            reply_to=msg_id,
            context={
                "live_chat": True,
                "provider": provider,
                "model": merged.get("model", ""),
            },
            parse_mentions=False,
        )
    except Exception as exc:
        board.post(
            out_dir,
            "orchestrator",
            f"`@{board.public_handle(target)}` could not reply right now: {type(exc).__name__}: {exc}",
            to=["human"],
            type="info",
            reply_to=msg_id,
            context={"live_chat_error": True},
            parse_mentions=False,
        )
        return False
    finally:
        lst = _PENDING_BOARD_CHATS.get(key)
        if lst:
            _PENDING_BOARD_CHATS[key] = [x for x in lst if x is not entry]
            if not _PENDING_BOARD_CHATS[key]:
                _PENDING_BOARD_CHATS.pop(key, None)
        await HUB.broadcast({"type": "changed"})


def api_board_message(request: Request) -> JSONResponse:
    out_dir = _resolve_project(request.query_params.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    try:
        message_id = int(request.query_params.get("message", ""))
    except ValueError:
        return JSONResponse({"error": "Invalid message number."}, status_code=400)
    text = board.full_response(out_dir, message_id)
    if text is None:
        return JSONResponse({"error": "Only the preview is available for this update."}, status_code=404)
    return JSONResponse({"text": tex.md(text)})


async def _idle_board_reply(root, target, file, pid, msg_id, text, review):
    token = live_mail.CHAT.set(file)
    try:
        if board_queue.active(root,pid):
            await _run_board_chat(root,target,msg_id,text,pid=pid,review=review)
    finally:
        live_mail.CHAT.reset(token)
        live_mail.close(root,file)


async def _send_board_message(root, tags, text, reply_to):
    async with _launch_lock(root):
        review = settings.approval(root, projects.config(root))["mode"] == "hitl"
        try:
            if "network" in board.resolve_handles(tags) and len(board.resolve_handles(tags))>1:
                raise ValueError("Address Messenger separately.")
            if "network" in board.resolve_handles(tags) or (hybrid_store.read(root,"sitting") and settings.research(projects.config(root))["chair_led"]):
                import hybrid_actions
                recipients=hybrid_actions.targets(root,projects.config(root),tags)
                msg=board.post(root,"human",text,to=recipients,type="question",
                               reply_to=reply_to,parse_mentions=False,context={"director":True,"request":True})
                result,chats=dict(mode="board" if projects.running(root) else "queued",id=msg["id"],to=recipients),[]
            else:
                result, chats = board_queue.route(root,tags,text,reply_to,review)
        except ValueError as exc:
            return JSONResponse({"error":str(exc)},status_code=400)
        for target,file,pid in chats:
            asyncio.create_task(_idle_board_reply(root,target,file,pid,result["id"],text,review))
    await HUB.broadcast({"type":"changed"})
    return JSONResponse({"ok":True,**result})


def _discussion_command(text):
    # These explicit actions have their own dispatcher. Their @names are participants.
    return re.match(r"^\s*(?:@(?:chair|orchestrator|strategist)\s+)?/(?:seminar|conference|interview|pollinate|subproject)\b",
                    text,re.I)


async def _submit_ask(root, target, text, recipients, reply_to, *, post_type=None):
    async with _launch_lock(root):
        review = settings.hitl(projects.config(root))["mode"] == "hitl"
        msg, pid = board_queue.submit(root, target, text, recipients, reply_to, review, post_type=post_type)
        if msg and not post_type:
            asyncio.create_task(_run_board_chat(root, target, msg["id"], text, pid=pid, review=review))
    await HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True, "mode": ("board" if post_type else "ask") if msg else "queued",
                         "id": msg["id"] if msg else None, "target": target, "to": recipients})


async def api_cancel_ask(request: Request) -> JSONResponse:
    body = await request.json()
    root = _resolve_project(body.get("id"))
    if not root:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    if not board_queue.cancel(root, body.get("key")):
        return JSONResponse({"error": "Request is no longer queued."}, status_code=409)
    await HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True})


def hybrid_snapshot(out,cfg):
    try:
        overview=hybrid_store.overview(out,cfg)
        pending={w["id"] for w in overview["work"]}
        mail=board.read_all(out)
        answered={m.get("reply_to") for m in mail if m["from"]=="human" and not m["context"].get("progress")}
        decisions=[dict(id=m["id"],text=m["text"],sender=m["from"]) for m in mail
                   if m["context"].get("decision") and "human" in m["to"] and m["id"] not in answered
                   and not hybrid_store.read(out,"cancelled/"+str(m["id"]))]
        return dict(overview,hitl=family_chair.human_review(out,cfg),decisions=decisions,
                    invitations=[dict(id=m["id"],sender=board.public_handle(m["from"]),text=m["text"],
                         canWait=m["context"].get("execution") in pending and m["from"]!="strategist",
                         waiting=hybrid_store.read(out,"human_waits/"+str(m["id"])).get("active"))
                         for m in mail if "human" in m["to"] and m["context"].get("request")
                         and m["id"] not in answered and not hybrid_store.read(out,"cancelled/"+str(m["id"]))],
                    personal=hybrid_store.rows(out,"personal"))
    except ValueError:
        return None  # A detached child is available only as a record.


async def api_research(request: Request) -> JSONResponse:
    import institution_panel as panel
    args = request.query_params
    out = _resolve_project(args.get("id"))
    if not out:
        return JSONResponse({"error":"Unknown project."}, status_code=404)
    cfg = projects.config(out)
    try:
        if "page" in args:
            result = panel.read_page(out, args["page"])
        elif "thread" in args:
            result = panel.thread(out, args["thread"])
        else:
            result = await asyncio.to_thread(panel.details, out, cfg)
        return JSONResponse(result, headers={"Cache-Control":"no-store"})
    except (ValueError, OSError) as exc:
        return JSONResponse({"error":str(exc)}, status_code=409)


async def api_institution(request: Request) -> JSONResponse:
    body=await request.json()
    out=_resolve_project(body.get("id"))
    if not out:
        return JSONResponse({"error":"Unknown project."},status_code=404)
    cfg=projects.config(out)
    try:
        async with _launch_lock(out):
            if body.get("action")=="withdraw-acceptance":
                import research_network
                if projects.running(out) or research_network.acceptance(out)!="Acceptance under review":
                    raise ValueError("Only a disputed acceptance on a stopped project can be withdrawn.")
                reason=str(body.get("reason") or "").strip()
                if not reason:
                    raise ValueError("Supply the reason for withdrawal.")
                execution=hybrid_store.read(out,"closure")["execution"]
                hybrid_store.write(out,"acceptance-review",dict(execution=execution,reason=reason))
                board.post(out,"human","Acceptance withdrawn · "+reason,type="event",parse_mentions=False,
                           context={"chair_dispatch":"withdraw/"+execution})
                return JSONResponse({"ok":True})
            if body.get("action")=="network":
                import research_network as network
                import hybrid_commands
                verb,d=hybrid_commands.parse(str(body.get("query") or "network"))
                if verb not in network.QUERIES:
                    raise ValueError("Choose a read-only Research Map query.")
                result=await asyncio.to_thread(network.query,out,verb,d["args"],d.get("exploratory",False),d.get("all-active-succeed",False))
                return JSONResponse(result)
            if body.get("action")=="migrate-network":
                import migrate_hybrid
                import knowledge
                if any(projects.running(str(p)) for p in knowledge.family(out)):
                    raise ValueError("Stop the family before migrating.")
                result=await asyncio.to_thread(migrate_hybrid.migrate,out,apply=body.get("apply") is True,
                                                retrospective=body.get("retrospective") is True)
                return JSONResponse(result)
            if body.get("action")=="generalize":
                closure=hybrid_store.read(out,"closure")
                if closure.get("state")!="complete":
                    raise ValueError("Only closed research can provide an accepted proof.")
                import research_network
                if research_network.acceptance(out)!="Accepted":
                    raise ValueError("This proof has a changed prerequisite.")
                previous=hybrid_store.job(out,closure["execution"])
                theorem=Path(out,"problem.tex").read_text("utf8").strip()
                proof=previous.get("verified")
                question=str(body.get("text") or "").strip()
                if not question or not proof or question==theorem:
                    raise ValueError("Supply a distinct generalization of the theorem.")
                import subprojects as sp
                if hybrid_store.read(out,"goal").get("digest")!=sp.lineage(out)[-1]:
                    raise ValueError("The original theorem has changed.")
                child=projects.create(question,cfg=cfg)
                _save_brief(child,f"Earlier project {Path(out).name}. Its proof applies only under the following hypotheses.\n\n{theorem}\n\n{proof}")
                hybrid_store.write(child,"prior",dict(project=Path(out).name,theorem=theorem,proof=proof,
                                                      execution=closure["execution"]))
            elif body.get("action")=="decide":
                if not family_chair.human_review(out,cfg):
                    raise ValueError("Review is no longer enabled.")
                hybrid_store.decisions(out,body.get("choices"))
            elif body.get("action")=="hold":
                hybrid_store.hold_conversation(out,cfg,body.get("message"),bool(body.get("active")))
            elif body.get("action")=="participate":
                hybrid_store.participant(out,cfg,body)
            elif body.get("action") in ("contribute","direct","note"):
                text=str(body.get("text","")).strip()
                if not text:
                    raise ValueError("Supply a message.")
                direct=body["action"]=="direct"
                if not direct and not hybrid_store.profile(out,cfg)["joined"]:
                    raise ValueError("Join as a researcher first.")
                if body["action"]=="note":
                    import uuid
                    hybrid_store.write(out,"personal/"+uuid.uuid4().hex,dict(text=text,created=time.time()))
                else:
                    import hybrid_actions
                    names=[*(body.get("to") or []),*board.tags(text)]
                    targets=hybrid_actions.targets(out,cfg,names)
                    opening=body.get("thread")=="discussion"
                    if opening:
                        if body.get("reply_to") is not None:
                            raise ValueError("Start a new thread separately from a reply.")
                        if not targets or "human" in targets:
                            raise ValueError("Choose at least one colleague to invite.")
                    if body.get("reply_to") is not None and not any(
                            m["id"]==body["reply_to"] for m in board.read_all(out)):
                        raise ValueError("Choose a message from this project.")
                    board.post(out,"human",text,to=targets,reply_to=body.get("reply_to"),
                               type="question" if targets else "info",parse_mentions=False,
                               context=dict(director=direct,contribute=not direct,research=not direct,
                                            **({"thread":"discussion","request":True} if opening else {})))
            else:
                raise ValueError("Unknown institution action.")
    except (ValueError,TypeError,KeyError) as exc:
        return JSONResponse({"error":str(exc)},status_code=409)
    await HUB.broadcast({"type":"changed"})
    return JSONResponse({"ok":True})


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
    recipients = [to] if isinstance(to, str) else list(to or [])
    tags = board.tags(text) or recipients
    resolved = board.resolve_handles(tags)
    if "network" in resolved and len(resolved)>1:
        return JSONResponse({"error":"Address Messenger separately."},status_code=400)
    if not body.get("force_board") and _discussion_command(text):
        return await _submit_ask(out_dir,"strategist",text,["strategist"],reply_to)
    if not resolved and (recipients or re.match(r"^@\w+", text)):
        return JSONResponse({"error": "Unknown Board recipient. Choose a role or agent."}, status_code=400)
    if resolved and not body.get("force_board"):
        return await _send_board_message(out_dir,tags,text,reply_to)
    if (resolved or body.get("force_board")) and (not board_queue.active(out_dir) or board_queue.starting(out_dir)):
        target = next((r for r in resolved if r not in ("all", "human", "orchestrator")), None)
        post_type = mtype if body.get("force_board") or not target else None
        return await _submit_ask(out_dir, target or "all", text, resolved or ["all"], reply_to, post_type=post_type)
    if to or resolved or body.get("force_board"):
        msg = board.post(out_dir, "human", text, to=resolved or ["all"], type=mtype, reply_to=reply_to, parse_mentions=False)
        await HUB.broadcast({"type": "changed"})
        return JSONResponse({"ok": True, "mode": "board", "id": msg["id"], "to": msg.get("to") or []})
    old = guidance.read(out_dir, "prove")
    guidance.save(out_dir, "prove", (old.rstrip() + "\n\n" if old.strip() else "") + text + "\n")
    await HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True, "mode": "guidance"})


async def api_board_ask(request: Request) -> JSONResponse:
    """Ask a live agent or hold the request for the next launch."""
    body = await request.json()
    out_dir = _resolve_project(body.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    text = (body.get("text") or "").strip()
    if not text:
        return JSONResponse({"error": "Message is empty."}, status_code=400)
    raw_to = body.get("to")
    to_list = [raw_to] if isinstance(raw_to, str) else list(raw_to or [])
    reply_to = body.get("reply_to")
    if _discussion_command(text):
        return await _submit_ask(out_dir,"strategist",text,["strategist"],reply_to)
    addressed = board.tags(text)
    if not addressed and re.match(r"^@\w+", text):
        return JSONResponse({"error": "Unknown Board recipient. Choose a role or agent."}, status_code=400)
    return await _send_board_message(out_dir, addressed or to_list or ["strategist"], text, reply_to)


async def api_chair_decision(request: Request) -> JSONResponse:
    body = await request.json()
    root = _resolve_project(body.get("id"))
    if not root or not isinstance(body.get("branch"), str) or type(body.get("approve")) is not bool:
        return JSONResponse({"error": "Invalid Orchestrator decision."}, status_code=400)
    async with _launch_lock(root):
        if subproject_manager.stopping(root):
            return JSONResponse({"error": "Wait for Safe Stop to finish."}, status_code=409)
        try:
            chair_actions.decide(root, body["branch"], body.get("decision"), body["approve"])
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=409)
    await HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True})


async def api_steer(request: Request) -> JSONResponse:
    body = await request.json()
    root = _resolve_project(body.get("id"))
    if not root:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    sid, branch = body.get("strategy"), body.get("branch")
    attempt, extra = body.get("attempt"), body.get("extra", 0)
    child_request = body.get("request")
    if (not isinstance(sid, str) or type(attempt) is not int or type(extra) is not int
            or not 0 <= extra <= 50):
        return JSONResponse({"error": "Check the assignment and number of attempts."}, status_code=400)
    async with _launch_lock(root):
        try:
            if blocked := _project_conflict(root, launching=bool(child_request)):
                return blocked
            if projects.status(root) in ("Complete", "Proof verified") or hitl.active_gate(root):
                raise ValueError("Finish the active approval or select an unfinished project.")
            if child_request:
                subproject_manager.grant_child(root, child_request, sid, attempt, extra, _start_run)
            else:
                cfg = projects.config(root)
                choices = subproject_manager.steering_controls(root, cfg)
                if not choices or not any(s["branch"] == branch and s["attempt"] == attempt
                                          for s in choices["slots"]):
                    raise ValueError("Refresh the active branch before steering.")
                beat = projects.heartbeat(root)
                if projects.running(root) and beat["stage"] != "proof search":
                    raise ValueError("Wait for proof search before steering.")
                with subprojects.lock(root):
                    strategies.steer(root, branch, sid, attempt, extra=extra, config=cfg)
                if not projects.running(root):
                    if strategies.paused(root):
                        strategies.request_continue(root, 0, False)
                    if projects.status(root) in ("No proof", "Failed"):
                        clear_completion_markers(root)
                else:
                    run_watch.upgrade(root, beat)
                board.post(root, "orchestrator", f"Operator selected {sid} for {branch} at the next checkpoint.",
                           to=["human", "strategist", "decomposer"], type="event", parse_mentions=False)
        except (RuntimeError, ValueError, OSError, yaml.YAMLError) as exc:
            return JSONResponse({"error": str(exc)}, status_code=409)
    await HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True})


async def api_subproject(request: Request) -> JSONResponse:
    body = await request.json()
    root = _resolve_project(body.get("id"))
    if not root:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    if body.get("action") not in ("approve", "decline", "reopen", "release", "restore", "propose", "park", "promote", "dismiss", "keep", "promote_assignment"):
        return JSONResponse({"error": "Invalid action."}, status_code=400)
    async with _launch_lock(root):
        try:
            if body["action"] == "promote_assignment":
                child = subproject_manager.promote_assignment(root, body)
                await HUB.broadcast({"type": "changed"})
                return JSONResponse({"ok": True, "child": child})
            if body["action"] == "propose":
                import research_projects
                if not subprojects.research_enabled(root,projects.config(root)):
                    raise ValueError("Subprojects disabled.")
                proposal = research_projects.propose(root,"human",body)
                if settings.research(projects.config(root))["chair_led"]:
                    board.post(root,"human","Please consider this "+proposal["mode"]+" subproject.\n"+
                               proposal["theorem"]+"\n"+proposal["context"]+"\nSuccess condition · "+proposal["success"],
                               to=["strategist"],type="question",parse_mentions=False,
                               context=dict(director=True,request=True,chair_dispatch="proposal/"+proposal["id"]))
            else:
                subproject_manager.sync(root, _start_run, request_id=body.get("request"),
                                        action=body["action"], mode=body.get("mode"),
                                        confirmed=body.get("confirmed"), review_source=body.get("review_source"))
        except (ValueError, OSError) as exc:
            return JSONResponse({"error": str(exc)}, status_code=409)
    await HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True})


async def api_start(request: Request) -> JSONResponse:
    body = await request.json()
    out_dir = _resolve_project(body.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    async with _launch_lock(out_dir):
        if (blocked := _project_conflict(out_dir)):
            return blocked
        if body.get("prioritize"):
            try:
                subproject_manager.prioritize_return(out_dir, body["prioritize"])
            except (ValueError, yaml.YAMLError) as exc:
                return JSONResponse({"error": str(exc)}, status_code=409)
        try:
            with locks.FileLock(str(Path(quota_brakes.tree_root(out_dir), ".qed-continue.lock"))):
                if not projects.running(out_dir):
                    paths = [out_dir, *subproject_manager.stopped_together(out_dir)]
                    for member in paths[1:]:
                        if blocked := _project_conflict(member, resuming=paths):
                            return blocked
                    for member in paths:
                        if not projects.running(member):
                            try:
                                _continue_project(member)
                            except (RuntimeError, ValueError, OSError) as exc:
                                if member == out_dir:
                                    raise
                                reason = (f"Could not resume {projects.name(member)}. Its slot remains reserved. "
                                          f"Continue it from its project entry. {exc}")
                                board.post(out_dir, "orchestrator", reason, to=["human"],
                                           type="event", parse_mentions=False)
                                raise RuntimeError(reason) from exc
        except (ValueError, RuntimeError, OSError) as exc:
            return JSONResponse({"error": str(exc)}, status_code=409)
    await HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True})


async def api_retry_quota(request: Request) -> JSONResponse:
    from model_runner import request_quota_retry
    body = await request.json()
    path = _resolve_project(body.get("id"))
    if not path:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    async with _launch_lock(path):
        if (blocked := _project_conflict(path)):
            return blocked
        alive = projects.running(path)
        pid = projects.pid(path) if alive else None
        stale = JSONResponse({"error": "The quota wait changed. Refresh and try again."}, status_code=409)
        if body.get("pid") != pid:
            return stale
        if alive:
            beat = projects.heartbeat(path)
            if safe_stop.requested(path, beat.get("switch_run")):
                return JSONResponse({"error": "Safe Stop is pending."}, status_code=409)
            tokens = [c["quota_token"] for c in beat.get("active", [])
                      if c.get("waiting_until") and c.get("quota_token")]
            if not tokens or tokens != body.get("tokens"):
                return stale
            request_quota_retry(path, tokens)
        else:
            note = projects.usage_limit(path)
            if not note or not note.get("at") or note["at"] != body.get("at"):
                return stale
            _continue_project(path)
    await HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True})


async def api_abort_safe_stop(request: Request) -> JSONResponse:
    body = await request.json()
    path = _resolve_project(body.get("id"))
    if not path:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    async with _launch_lock(path):
        beat = projects.heartbeat(path)
        run = beat.get("switch_run")
        if reason := quota_brakes.reason(path):
            return JSONResponse({"error": reason + " Change the brake first."}, status_code=409)
        members = {d: projects.heartbeat(d).get("switch_run") for d in subproject_manager.descendants(path)}
        members[path] = run
        withdrawn = {}
        if not (beat.get("abort_safe_stop") and run and run == body.get("run")
                and projects.running(path) and projects.pid(path) == body.get("pid")
                and safe_stop.abort_tree(path, run, body.get("token"), members, withdrawn=withdrawn)):
            return JSONResponse({"error": "A run changed or committed its stop. Check the project tree."},
                                status_code=409)
        for d, group in withdrawn.items():
            if safe_stop.wrap_cancelled(d, members[d]):
                run_control.broadcast_wrap(d, group, cancelled=True)
    await HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True})


async def api_safe_stop(request: Request) -> JSONResponse:
    return await api_stop(request, safe=True)


async def _review_obstruction(root, rid):
    if quota_brakes.reason(root):
        return
    async def ask(child, prompt, report_id):
        import model_runner as mr
        cfg = projects.config(child)
        role = _resolve_chat_role_cfg(cfg, "strategist", review=True)
        key = os.path.abspath(child)
        entry = {"id": report_id, "role": "strategist", "task": "Reviewing a child obstruction report", "started": time.time()}
        _PENDING_BOARD_CHATS.setdefault(key, []).append(entry)
        try:
            return await asyncio.wait_for(
                _board_agent(child, cfg, role, prompt, f"strategist_refutation_{report_id}"), timeout=610)
        finally:
            _PENDING_BOARD_CHATS[key].remove(entry)
            if not _PENDING_BOARD_CHATS[key]:
                _PENDING_BOARD_CHATS.pop(key, None)

    def stop(child, pid, run):
        run_control.stop_tree(child, {"pid": pid, "run": run}, "safe", chair=True)

    try:
        await refutation_review.review(root, rid, ask, stop)
    except Exception as exc:
        print(f"[subprojects] Orchestrator review failed for {rid}: {exc}", flush=True)
    finally:
        await HUB.broadcast({"type": "changed"})


async def api_stop(request: Request, *, safe=False) -> JSONResponse:
    body = await request.json()
    out_dir = _resolve_project(body.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    mode = "safe" if safe else body.get("mode", "immediate")
    if mode not in ("safe", "safe_now", "immediate"):
        return JSONResponse({"error": "Unknown stop option."}, status_code=400)
    async with contextlib.AsyncExitStack() as held:
        for d in [out_dir, *subproject_manager.descendants(out_dir)]:
            lock = _launch_lock(d)
            if lock.locked():
                return JSONResponse({"error": "Run change in progress."}, status_code=409)
            await held.enter_async_context(lock)
        try:
            pending = await asyncio.to_thread(run_control.stop_tree, out_dir, body, mode)
        except (OSError, ValueError) as exc:
            return JSONResponse({"error": str(exc)}, status_code=409)
        finally:
            _reap_finished_procs()
    await HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True, "pending": pending})


async def api_pause_action(request: Request) -> JSONResponse:
    body = await request.json()
    out_dir = _resolve_project(body.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    action = body.get("action")
    async with _launch_lock(out_dir):
        if action not in ("continue", "stop"):
            return JSONResponse({"error": "Unknown pause action."}, status_code=400)
        if blocked := _project_conflict(out_dir, launching=action == "continue"):
            return blocked
        if projects.running(out_dir) or not strategies.paused(out_dir):
            return JSONResponse({"error": "The strategy pause changed. Refresh the project."}, status_code=409)
        if action == "continue":
            managed = settings.research(projects.config(out_dir))["quota_only"]
            strategies.request_continue(out_dir, 0 if managed else int(body.get("extra", 3)),
                                        not managed and bool(body.get("expand", True)))
            _continue_project(out_dir)
        else:
            subproject_manager.mark_direct_stop(out_dir)
            Path(strategies.pause_file(out_dir)).unlink(missing_ok=True)
    await HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True})


async def api_override_give_up(request: Request) -> JSONResponse:
    """Override a GIVE_UP / No proof finish, preserve all prior attempts, grant +N attempts, and continue."""
    body = await request.json()
    out_dir = _resolve_project(body.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    try:
        extra = max(1, min(50, int(body.get("extra", 3))))
    except (TypeError, ValueError):
        extra = 3
    try:
        res = await _perform_override_give_up(
            out_dir,
            extra=extra,
            actor="human",
            reason=str(body.get("reason") or ""),
            strategy=str(body.get("strategy") or ""),
            guidance_note=str(body.get("guidance") or ""),
        )
    except RuntimeError as exc:
        return JSONResponse({"error": str(exc)}, status_code=409)
    return JSONResponse(res)


async def api_gate_action(request: Request) -> JSONResponse:
    body = await request.json()
    out_dir = _resolve_project(body.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    action = body.get("action")
    async with _launch_lock(out_dir):
        if action in ("approve", "auto") and (blocked := _project_conflict(out_dir)):
            return blocked
        gate = hitl.active_gate(out_dir)
        gid = gate.get("gate_id") if gate else None
        if action == "approve":
            hitl.approve(out_dir, gid)
            if not projects.running(out_dir):
                _continue_project(out_dir)
        elif action == "auto":
            projects.save_config(out_dir, projects.apply_quick(projects.config(out_dir), hitl_mode="auto"))
            hitl.approve(out_dir, gid)
            if not projects.running(out_dir):
                _continue_project(out_dir)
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
        if (blocked := _project_conflict(out_dir, destructive=True, launching=body.get("start", True))):
            return blocked
        if projects.running(out_dir):
            return JSONResponse({"error": "Stop the run first."}, status_code=400)
        opt = body.get("option") or {}
        ptex_path = os.path.join(out_dir, "problem.tex")
        saved_tex = read_file(ptex_path) if os.path.isfile(ptex_path) else None
        prepare_resume(out_dir, opt)
        subproject_manager.retire_rewound(out_dir, opt)
        if saved_tex is not None and not os.path.isfile(ptex_path):
            with open(ptex_path, "w", encoding="utf-8") as fh:
                fh.write(saved_tex)
        if body.get("start", True):
            _continue_project(out_dir)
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


def _orchestrator_action(out, selected=None):
    """Read the saved action even when a checkpoint preceded its execution."""
    root = Path(out).resolve()
    folder = hybrid_store.folder(root)
    numbers = sorted((int(p.stem) for p in folder.glob("*.json")
                      if re.fullmatch(r"[1-9][0-9]{0,8}", p.stem)), reverse=True)
    if not numbers:
        return {"numbers": [], "steps": [], "action": None}
    n = selected if selected in numbers else numbers[0]
    path = folder / f"{n}.json"
    row = subprojects.read_object(path) if path.resolve().is_relative_to(root) else {}
    if not isinstance(row.get("action"), str):
        raise ValueError("Could not read the saved Orchestrator action.")
    action = {k: row[k] for k in ("action", "reason", "memo", "question") if isinstance(row.get(k), str)}
    action.update(number=n, done=row.get("done") is True)
    if row["action"] in ("summon", "propose", "pipeline") and isinstance(row.get("result"), str):
        action["result"] = row["result"]
    # Offer only existing, project-local notes. Never interpret a model's text as a command.
    files = []
    for key in ("memo", "reason", "question"):
        for rel in re.findall(r"(?<![\w./-])(?:[\w-]+/)+[\w.-]+\.md\b", action.get(key, "")):
            note = root / rel
            if rel not in files and note.is_file() and note.resolve().is_relative_to(root):
                files.append(rel)
    return {"numbers": numbers, "steps": _orchestrator_steps(folder, numbers), "action": action, "files": files}


def _orchestrator_steps(folder, numbers):
    """Every saved decision in brief, newest first, for the Activity journal."""
    steps = []
    for n in numbers:
        row = subprojects.read_object(folder / f"{n}.json")
        if isinstance(row.get("action"), str):
            reason = row.get("reason") if isinstance(row.get("reason"), str) else ""
            steps.append({"number": n, "action": row["action"], "done": row.get("done") is True,
                          "reason": reason[:400]})
            jobs = row.get("jobs")
            if (row["action"] == "branches" and isinstance(jobs, list) and jobs
                    and all(isinstance(j, dict) and "investigation" not in j for j in jobs)):
                if not steps[-1]["done"]:
                    count = sum(subprojects.read_object(p).get("done") is True
                                for p in (folder / "branches").glob(f"{n}-*.json"))
                elif isinstance(row.get("result"), list):
                    count = len(row["result"])
                else:
                    continue
                steps[-1].update(received=count, expected=len(jobs))
    return steps


async def api_orchestrator(request: Request) -> JSONResponse:
    out = _resolve_project(request.query_params.get("id"))
    if not out:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    try:
        selected = int(request.query_params.get("number") or 0)
        data = {} if selected == -1 else await asyncio.to_thread(_orchestrator_action, out, selected)
        if data.get("action"):
            data["guidance"] = decision_inbox.view(out, data["action"]["number"])
            row = subprojects.read_object(hybrid_store.folder(out) / (str(data["action"]["number"])+".json"))
            if row.get("action") == "independent":
                data["action"]["result"] = json.dumps(row.get("result"), ensure_ascii=False, indent=2) if row.get("done") else ""
            if row.get("action") in ("investigate","branches"):
                data["action"]["assignment"] = row.get("orders") or row.get("jobs")
                data["action"]["reports"] = row.get("result")
            if row.get("done"):
                items = row.get("result") if row.get("action") == "branches" else []
                if row["action"] == "summon" and row.get("agent"):
                    items = [dict(address=row["agent"], question=row.get("question"), result=row.get("result"))]
                data["action"]["assignments"] = [dict(address=r["address"], question=r["question"])
                    for r in items if isinstance(r,dict) and r.get("address") and r.get("question")
                    and isinstance(r.get("result"),str)] if isinstance(items,list) else []
        data["current"] = decision_inbox.active(out, projects.heartbeat(out) or {}) if projects.running(out) else None
        return JSONResponse(data)
    except (ValueError, OSError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=409)


async def api_orchestrator_request(request: Request) -> JSONResponse:
    body = await request.json()
    out = _resolve_project(body.get("id"))
    if not out:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    async with _launch_lock(out):
        try:
            current = decision_inbox.active(out, projects.heartbeat(out) or {}) if projects.running(out) else None
            if (not current or (current["number"],current["run"]) != (body.get("number"),body.get("run"))
                    or safe_stop.requested(out, current["run"]) or quota_brakes.reason(out)):
                raise ValueError("This decision ended or the run is stopping. Refresh Activity.")
            row = decision_inbox.send(out, current["number"], current["run"], body.get("kind"), body.get("text",""))
        except (ValueError,OSError) as exc:
            return JSONResponse({"error":str(exc)}, status_code=409)
    await HUB.broadcast({"type":"changed"})
    return JSONResponse({"ok":True, "message":row["messages"][-1]})


async def _review_changed():
    await HUB.broadcast({"type": "changed"})


async def api_methodologist(request: Request) -> JSONResponse:
    data = await request.json() if request.method == "POST" else request.query_params
    out = _resolve_project(data.get("id"))
    if not out:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    if request.method == "GET":
        return JSONResponse(await asyncio.to_thread(methodologist.history, out, data.get("review")))
    try:
        async with _launch_lock(out):
            if not methodologist.start(out, _review_changed):
                raise ValueError("A review is already running.")
        await _review_changed()
        return JSONResponse({"ok": True}, status_code=202)
    except (OSError, ValueError, TimeoutError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=409)


async def api_project_knowledge(request: Request) -> JSONResponse:
    out = _resolve_project(request.query_params.get("id"))
    if not out:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    # Read the same live family projection as the Teacher, outside the heartbeat poll.
    def bank():
        links = knowledge.linked_tests(out)
        entries = list(knowledge.records(out))
        for entry in entries:
            if entry["kind"] == "question":
                entry["tests"] = links.get(entry["id"], [])
                entry["revisit"] = bool(knowledge.outstanding(entry["tests"]))
        return entries
    items = await asyncio.to_thread(bank)
    # Surface cross-attempt lessons before individual ledger entries in large families.
    items.sort(key=lambda item: ("/teacher-retrospective-" not in item["id"], "/teacher-child-" not in item["id"]))
    data = {"local": Path(out).resolve().name, "entries": items}
    if request.query_params.get("links") == "1":
        import investigations
        data["graph"] = await asyncio.to_thread(investigations.graph, out)
    return JSONResponse(data)


async def api_project_seminar_roster(request: Request) -> JSONResponse:
    """The seats a seminar could hear now, for choosing its participants."""
    out = _resolve_project(request.query_params.get("id"))
    if not out:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    import seminar
    cfg = projects.config(out)
    seats = await asyncio.to_thread(seminar.roster, out, cfg)
    return JSONResponse({"local": Path(out).resolve().name, "seats": seats})


async def api_project_agent_map(request: Request) -> JSONResponse:
    """Which agents worked on each route, for choosing participants on the strategy map."""
    out = _resolve_project(request.query_params.get("id"))
    if not out:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    import agent_map
    return JSONResponse(await asyncio.to_thread(agent_map.agents, out))


async def api_project_subagents(request: Request) -> JSONResponse:
    out_dir = _resolve_project(request.query_params.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    import subagents
    return JSONResponse({"subagents": subagents.records(out_dir)[:200]})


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
        # The page names the hashed bundle; a cached copy would keep loading
        # the previous build after a rebuild.
        return FileResponse(idx, headers={"Cache-Control": "no-cache"})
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
    Route("/api/project/knowledge", api_project_knowledge, methods=["GET"]),
    Route("/api/project/seminar/roster", api_project_seminar_roster, methods=["GET"]),
    Route("/api/project/agent-map", api_project_agent_map, methods=["GET"]),
    Route("/api/project/methodologist", api_methodologist, methods=["GET", "POST"]),
    Route("/api/project/orchestrator", api_orchestrator, methods=["GET"]),
    Route("/api/project/orchestrator/request", api_orchestrator_request, methods=["POST"]),
    Route("/api/project/db", api_project_db, methods=["GET"]),
    Route("/api/project/subagents", api_project_subagents, methods=["GET"]),
    Route("/api/diff", api_diff, methods=["GET"]),
    Route("/api/file", api_file, methods=["GET"]),
    Route("/api/ledger/lookup", api_ledger_lookup, methods=["GET"]),
    Route("/api/project/rename", api_rename, methods=["PUT"]),
    Route("/api/project", api_delete_project, methods=["DELETE"]),
    Route("/api/project/theorem", api_update_theorem, methods=["PUT"]),
    Route("/api/project/config", api_update_config, methods=["PUT"]),
    Route("/api/project/guidance", api_update_guidance, methods=["PUT"]),
    Route("/api/project/attachments", api_upload_attachments, methods=["POST"]),
    Route("/api/project/board", api_board_post, methods=["POST"]),
    Route("/api/project/subproject", api_subproject, methods=["POST"]),
    Route("/api/project/chair-decision", api_chair_decision, methods=["POST"]),
    Route("/api/project/steer", api_steer, methods=["POST"]),
    Route("/api/project/board/message", api_board_message, methods=["GET"]),
    Route("/api/project/board/cancel", api_cancel_ask, methods=["POST"]),
    Route("/api/project/board/ask", api_board_ask, methods=["POST"]),
    Route("/api/project/switch-role-model", api_switch_model, methods=["POST"]),
    Route("/api/project/start", api_start, methods=["POST"]),
    Route("/api/project/stop", api_stop, methods=["POST"]),
    Route("/api/project/retry-quota", api_retry_quota, methods=["POST"]),
    Route("/api/project/abort-safe-stop", api_abort_safe_stop, methods=["POST"]),
    Route("/api/project/safe-stop", api_safe_stop, methods=["POST"]),
    Route("/api/project/pause", api_pause_action, methods=["POST"]),
    Route("/api/project/override-give-up", api_override_give_up, methods=["POST"]),
    Route("/api/project/gate", api_gate_action, methods=["POST"]),
    Route("/api/project/research",api_research,methods=["GET"]),
    Route("/api/project/institution",api_institution,methods=["POST"]),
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


_LOCAL_HOSTS = ("127.0.0.1", "localhost")


class LocalOriginOnly:
    """Refuse writes and the live socket from other sites' pages.

    CORS does not stop a plain cross-site POST, and request.json() ignores the
    content type, so any page could otherwise start runs or edit config."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            origin = dict(scope.get("headers") or []).get(b"origin")
            writes = scope["type"] == "websocket" or scope.get("method") not in ("GET", "HEAD", "OPTIONS")
            if origin is not None and writes and urllib.parse.urlsplit(origin.decode("latin-1")).hostname not in _LOCAL_HOSTS:
                if scope["type"] == "websocket":
                    await send({"type": "websocket.close", "code": 1008})
                else:
                    await JSONResponse({"error": "Cross-site request refused."}, status_code=403)(scope, receive, send)
                return
        await self.app(scope, receive, send)


app = Starlette(routes=routes, lifespan=_lifespan)
app.add_middleware(LocalOriginOnly)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:8501", "http://127.0.0.1:8501"],
    allow_methods=["*"],
    allow_headers=["*"],
)
# DNS rebinding points a foreign name at 127.0.0.1; only local Host names may reach the API.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(_LOCAL_HOSTS))


def main(default_theme: str | None = None) -> None:
    parser = argparse.ArgumentParser(description="QED Desktop Harness Server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8501)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--theme", choices=("default", "eva"), default=default_theme,
                        help="Open the harness in a specific theme")
    parser.add_argument("--no-auto-resume", action="store_true",
                        help="Leave quota resumption to another running server")
    args = parser.parse_args()
    app.state.disable_auto_resume = args.no_auto_resume
    url = f"http://127.0.0.1:{args.port}/"
    if args.theme:
        url += f"?theme={args.theme}"
    if not args.no_browser:
        threading.Timer(0.9, lambda: webbrowser.open(url)).start()
    import uvicorn
    print(f"  QED Harness running at {url}")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()

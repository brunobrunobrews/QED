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

from shared import prompt_text
from shared import assignment_directory
import agents_panel
from shared import flow_events
from shared import board
from shared import locks
import board_queue
from shared import live_mail
from modes.tight import branches
import constellation
import diff_view
import graphs
import guidance
from shared import hitl
from store import jobs as hybrid_store
from shared import ledger
from shared import lemma_bank
import projects
from shared import safe_stop
import quota_brakes
from modes.tight import selection
from modes.tight import attempt_store
from modes.tight import strategies
from shared import settings
from modes.tight import chair_actions
from modes.tight import chair_control
import run_control
from shared import decision_inbox
import run_watch
from shared import subprojects
from shared import knowledge
import subproject_manager
from shared import family_chair
from shared import interim_report
import methodologist
import refutation_review
import telemetry
import tex
from shared.model_runner import USAGE_LIMIT_FILE, clear_usage_limit, redact_config
from process_manager import clear_completion_markers, get_resume_options, prepare_resume, start_pipeline
from routes.progress_scan import parse_smoke_test_status, scan_progress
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
    {"name": "methodologist", "desc": "Methodologist / research efficiency"},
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
# Hybrid offers its organs and helpers, by the names shown everywhere else.
HYBRID_KEPT = {"all", "network", "methodologist", "literature_survey", "proof_writeup", "proof_summary", "harness"}
HYBRID_MENTIONS = [
    {"name": "orchestrator", "kind": "role", "desc": "Attention Allocator: sets priorities and commissions research"},
    {"name": "researcher", "kind": "role", "desc": "Explorer: investigates open questions and reports findings"},
    {"name": "synthesizer", "kind": "role", "desc": "Field Synthesizer: keeps the shared picture current"},
    {"name": "immune", "kind": "role", "desc": "Immune System: hunts for counterexamples and hidden assumptions"},
    {"name": "structural_verifier", "kind": "role", "desc": "Blind Referee: checks the proof's structure"},
    {"name": "detailed_verifier", "kind": "role", "desc": "Blind Referee: checks every step"},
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
        roles = HYBRID_MENTIONS + [r for r in roles if r["name"] in HYBRID_KEPT]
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




_PROCS: dict[str, Any] = {}
_LAUNCH_LOCKS: dict[str, asyncio.Lock] = {}
_AUTO_RESUMED_UNTIL: dict[str, str] = {}
_PENDING_BOARD_CHATS: dict[str, list[dict]] = {}

# ---------------------------------------------------------------------------
# Route modules (split from server.py by domain)
# ---------------------------------------------------------------------------
from routes.snapshots import (  # noqa: E402,F401
    _assignment_mentions,
    _board_text,
    _build_activity,
    _build_proof_view,
    _build_routes,
    _build_stage_flow,
    _current_routes,
    _doing,
    _flow_family,
    _parse_proof_steps,
    _quick_controls,
    _repair_latex_ctrl,
    _safe_tex,
    _strategy_number,
    build_project_snapshot,
    fork_project,
)
# Routes look this module up by name, and start_ui runs it as a script.
sys.modules.setdefault("server", sys.modules[__name__])
from routes.runs import (  # noqa: E402,F401
    _REDACTED_CONFIG_FILES,
    _SECRET_KEYS,
    _check_brakes,
    _check_quota_auto_resume,
    _crash_stop,
    _finish_launch,
    _launch_lock,
    _project_conflict,
    _reap_finished_procs,
    _review_obstruction,
    _start_run,
    _stop_orphan,
    _ticker,
    api_abort_safe_stop,
    api_fork,
    api_gate_action,
    api_override_give_up,
    api_pause_action,
    api_resume,
    api_retry_quota,
    api_reveal,
    api_safe_stop,
    api_start,
    api_steer,
    api_stop,
    api_subproject,
)
from routes.projects_api import (  # noqa: E402,F401
    _local_project,
    _project_response,
    _publish_effort_settings,
    _recent_proof_context,
    _save_settings,
    _snapshot_tasks,
    _summarize_run,
    api_add_external,
    api_create_project,
    api_delete_project,
    api_diff,
    api_file,
    api_get_defaults,
    api_get_prefs,
    api_ledger_lookup,
    api_project_snapshot,
    api_projects,
    api_put_defaults,
    api_put_prefs,
    api_rename,
    api_switch_model,
    api_update_config,
    api_update_guidance,
    api_update_theorem,
    api_upload_attachments,
)
from routes.board_chat import (  # noqa: E402,F401
    _apply_chair_controls,
    _board_agent,
    _chat_context_snapshot,
    _continue_project,
    _discussion_command,
    _dispatch_queued_asks,
    _idle_board_reply,
    _perform_override_give_up,
    _resolve_chat_role_cfg,
    _run_board_chat,
    _send_board_message,
    _submit_ask,
    api_board_ask,
    api_board_message,
    api_board_post,
    api_cancel_ask,
    api_chair_decision,
)
from routes.research import (  # noqa: E402,F401
    _orchestrator_action,
    _orchestrator_steps,
    _review_changed,
    api_institution,
    api_methodologist,
    api_orchestrator,
    api_orchestrator_request,
    api_project_agent_map,
    api_project_db,
    api_project_knowledge,
    api_project_seminar_roster,
    api_project_subagents,
    api_research,
    hybrid_snapshot,
)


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

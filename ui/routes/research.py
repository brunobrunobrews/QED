"""Hybrid institution, Research Map, Orchestrator, Methodologist, Knowledge, and DB routes."""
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
    out = _s()._resolve_project(args.get("id"))
    if not out:
        return JSONResponse({"error":"Unknown project."}, status_code=404)
    cfg = _s().projects.config(out)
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
    out=_s()._resolve_project(body.get("id"))
    if not out:
        return JSONResponse({"error":"Unknown project."},status_code=404)
    cfg=_s().projects.config(out)
    try:
        async with _s()._launch_lock(out):
            if body.get("action")=="reset-circuit":
                seat = str(body.get("seat") or "").strip()
                if not seat:
                    raise ValueError("Supply a seat to reset.")
                with hybrid_store.lock(out):
                    circuit = dict(hybrid_store.read(out, "circuit") or {})
                    circuit[seat] = dict(failures=0, open=False, last_error="", updated=time.time())
                    hybrid_store.write(out, "circuit", circuit)
                return JSONResponse({"ok": True, "seat": seat})
            if body.get("action")=="flag-state-stale":
                from store import questions as question_queue
                reason = str(body.get("reason") or "Flagged stale by operator").strip()
                field = question_queue.flag_state_stale(out, "human", reason)
                return JSONResponse({"ok": True, "field": field})
            if body.get("action")=="workspace-file":
                seat_dir = str(body.get("workspace") or "").strip()
                rel_path = str(body.get("path") or "").strip()
                if not seat_dir or not rel_path or "/" in seat_dir or "\\" in seat_dir or ".." in seat_dir:
                    raise ValueError("Invalid workspace path.")
                base = (hybrid_store.folder(out) / "workspaces" / seat_dir).resolve()
                target = (base / rel_path).resolve()
                if not target.is_relative_to(base) or not target.is_file() or target.is_symlink():
                    raise ValueError("Workspace file not found.")
                content = target.read_text("utf-8", errors="replace")
                return JSONResponse({"path": rel_path, "content": content[:65536], "truncated": len(content) > 65536})
            if body.get("action")=="track-action":
                from store import tracks as track_store
                sub = str(body.get("sub") or "").strip().lower()
                if sub == "open":
                    entry = track_store.open_track(
                        out,
                        "human",
                        title=str(body.get("title") or ""),
                        target=str(body.get("target") or ""),
                        leverage=str(body.get("leverage") or ""),
                        bridge=str(body.get("bridge") or ""),
                        kill_condition=str(body.get("kill") or ""),
                        cfg=cfg,
                        source="human",
                    )
                    return JSONResponse({"ok": True, "track": entry})
                if sub == "retire":
                    entry = track_store.verdict(
                        out,
                        "human",
                        "strategist",
                        str(body.get("tid") or ""),
                        "retire",
                        reason=str(body.get("reason") or "Retired by director"),
                        cfg=cfg,
                    )
                    return JSONResponse({"ok": True, "track": entry})
                if sub == "bridge":
                    entry = track_store.update_bridge(
                        out,
                        "human",
                        "strategist",
                        str(body.get("tid") or ""),
                        status=str(body.get("status") or ""),
                        bridge_text=str(body.get("bridge") or ""),
                        reason=str(body.get("reason") or "Updated by director"),
                    )
                    return JSONResponse({"ok": True, "track": entry})
                raise ValueError("Choose track-action sub: open, bridge, or retire.")
            if body.get("action")=="immune-probe":
                from store import immune as immune_store
                target_id = str(body.get("target") or "").strip()
                res = await asyncio.to_thread(immune_store.force_probe, out, target_id, actor="human")
                await _s().HUB.broadcast({"type": "changed"})
                return JSONResponse({"ok": True, "probe": res})
            if body.get("action")=="personal-listener":
                from hybrid import events as network_events
                from hybrid import commands as hybrid_commands
                import uuid
                verb,data=hybrid_commands.parse(str(body.get("command","")))
                if verb not in ("listen","unlisten") or data.get("wake") or hybrid_store.read(out,"closure"):
                    raise ValueError("Only passive reminders in open projects are available.")
                if verb=="listen" and data["args"][:1]==["claim"] and (len(data["args"])!=2 or not lemma_bank.get(out,data["args"][1])):
                    raise ValueError("Choose a local claim.")
                item=await asyncio.to_thread(network_events.record,out,dict(target="human"),verb,data,"human/"+uuid.uuid4().hex)
                return JSONResponse(item)
            if body.get("action")=="withdraw-acceptance":
                from hybrid import opening as research_network
                if _s().projects.running(out) or research_network.acceptance(out)!="Acceptance under review":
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
                from hybrid import opening as network
                from hybrid import commands as hybrid_commands
                verb,d=hybrid_commands.parse(str(body.get("query") or "network"))
                if verb not in network.QUERIES:
                    raise ValueError("Choose a read-only Research Map query.")
                if verb=="network":
                    return JSONResponse(await asyncio.to_thread(network.playback,out,body.get("frame","")))
                result=await asyncio.to_thread(network.query,out,verb,d["args"],d.get("exploratory",False),d.get("all-active-succeed",False))
                return JSONResponse(result)
            if body.get("action")=="migrate-network":
                from hybrid import migrate as migrate_hybrid
                from shared import knowledge
                if any(_s().projects.running(str(p)) for p in knowledge.family(out)):
                    raise ValueError("Stop the family before migrating.")
                result=await asyncio.to_thread(migrate_hybrid.migrate,out,apply=body.get("apply") is True,
                                                retrospective=body.get("retrospective") is True)
                return JSONResponse(result)
            if body.get("action")=="generalize":
                closure=hybrid_store.read(out,"closure")
                if closure.get("state")!="complete":
                    raise ValueError("Only closed research can provide an accepted proof.")
                from hybrid import opening as research_network
                if research_network.acceptance(out)!="Accepted":
                    raise ValueError("This proof has a changed prerequisite.")
                previous=hybrid_store.job(out,closure["execution"])
                theorem=Path(out,"problem.tex").read_text("utf8").strip()
                proof=previous.get("verified")
                question=str(body.get("text") or "").strip()
                if not question or not proof or question==theorem:
                    raise ValueError("Supply a distinct generalization of the theorem.")
                from shared import subprojects as sp
                if hybrid_store.read(out,"goal").get("digest")!=sp.lineage(out)[-1]:
                    raise ValueError("The original theorem has changed.")
                child=_s().projects.create(question,cfg=cfg)
                _s()._save_brief(child,f"Earlier project {Path(out).name}. Its proof applies only under the following hypotheses.\n\n{theorem}\n\n{proof}")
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
                    from hybrid import actions as hybrid_actions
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
    await _s().HUB.broadcast({"type":"changed"})
    return JSONResponse({"ok":True})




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
    import action_captions
    action.update(action_captions.describe(folder, row))
    if row["action"] in ("turn","investigation"):
        if action.get("reason") in ("turn", "investigation", "Programme update", "Opening sitting", "idle"):
            action.pop("reason")
        if action.get("question") in ("Programme update","Opening sitting","idle"):
            action.pop("question")
        if isinstance(row.get("result"),str):
            action["result"] = row["result"]
        if not any(action.get(k) for k in ("reason","choices","result","question")):
            action["reason"] = action.get("preview") or action.get("caption")
    if row["action"] in ("summon", "propose", "pipeline") and isinstance(row.get("result"), str):
        action["result"] = row["result"]
    # Offer only existing, project-local notes. Never interpret a model's text as a command.
    files = []
    for key in ("memo", "reason", "question"):
        for rel in re.findall(r"(?<![\w./-])(?:[\w-]+/)+[\w.-]+\.md\b", action.get(key, "")):
            note = root / rel
            if rel not in files and note.is_file() and note.resolve().is_relative_to(root):
                files.append(rel)
    return {"numbers": numbers, "steps": _s()._orchestrator_steps(folder, numbers), "action": action, "files": files}


def _orchestrator_steps(folder, numbers):
    """Every saved decision in brief, newest first, for the Activity journal."""
    steps = []
    for n in numbers:
        row = subprojects.read_object(folder / f"{n}.json")
        if isinstance(row.get("action"), str):
            reason = row.get("reason") if isinstance(row.get("reason"), str) else ""
            import action_captions
            display = action_captions.describe(folder, row)
            display.pop("choices",None)
            steps.append({"number": n, "action": row["action"], "done": row.get("done") is True,
                          "reason": display.pop("preview",reason)[:400], **display})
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
    out = _s()._resolve_project(request.query_params.get("id"))
    if not out:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    try:
        selected = int(request.query_params.get("number") or 0)
        data = {} if selected == -1 else await asyncio.to_thread(_s()._orchestrator_action, out, selected)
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
        data["current"] = decision_inbox.active(out, _s().projects.heartbeat(out) or {}) if _s().projects.running(out) else None
        return JSONResponse(data)
    except (ValueError, OSError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=409)


async def api_orchestrator_request(request: Request) -> JSONResponse:
    body = await request.json()
    out = _s()._resolve_project(body.get("id"))
    if not out:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    async with _s()._launch_lock(out):
        try:
            current = decision_inbox.active(out, _s().projects.heartbeat(out) or {}) if _s().projects.running(out) else None
            if (not current or (current["number"],current["run"]) != (body.get("number"),body.get("run"))
                    or safe_stop.requested(out, current["run"]) or _s().quota_brakes.reason(out)):
                raise ValueError("This decision ended or the run is stopping. Refresh Activity.")
            row = decision_inbox.send(out, current["number"], current["run"], body.get("kind"), body.get("text",""))
        except (ValueError,OSError) as exc:
            return JSONResponse({"error":str(exc)}, status_code=409)
    await _s().HUB.broadcast({"type":"changed"})
    return JSONResponse({"ok":True, "message":row["messages"][-1]})


async def _review_changed():
    await _s().HUB.broadcast({"type": "changed"})


async def api_methodologist(request: Request) -> JSONResponse:
    data = await request.json() if request.method == "POST" else request.query_params
    out = _s()._resolve_project(data.get("id"))
    if not out:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    if request.method == "GET":
        return JSONResponse(await asyncio.to_thread(methodologist.history, out, data.get("review")))
    try:
        async with _s()._launch_lock(out):
            if not methodologist.start(out, _s()._review_changed):
                raise ValueError("A review is already running.")
        await _s()._review_changed()
        return JSONResponse({"ok": True}, status_code=202)
    except (OSError, ValueError, TimeoutError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=409)


async def api_project_knowledge(request: Request) -> JSONResponse:
    out = _s()._resolve_project(request.query_params.get("id"))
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
        from modes.tight import investigations
        data["graph"] = await asyncio.to_thread(investigations.graph, out)
    return JSONResponse(data)


async def api_project_seminar_roster(request: Request) -> JSONResponse:
    """The seats a seminar could hear now, for choosing its participants."""
    out = _s()._resolve_project(request.query_params.get("id"))
    if not out:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    from shared import seminar
    cfg = _s().projects.config(out)
    seats = await asyncio.to_thread(seminar.roster, out, cfg)
    return JSONResponse({"local": Path(out).resolve().name, "seats": seats})


async def api_project_agent_map(request: Request) -> JSONResponse:
    """Which agents worked on each route, for choosing participants on the strategy map."""
    out = _s()._resolve_project(request.query_params.get("id"))
    if not out:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    import agent_map
    return JSONResponse(await asyncio.to_thread(agent_map.agents, out))


async def api_project_subagents(request: Request) -> JSONResponse:
    out_dir = _s()._resolve_project(request.query_params.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    from shared import subagents
    return JSONResponse({"subagents": subagents.records(out_dir)[:200]})


async def api_project_db(request: Request) -> JSONResponse:
    out_dir = _s()._resolve_project(request.query_params.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    from shared import qed_tool
    table = request.query_params.get("table") or ""
    q = request.query_params.get("q") or ""
    try:
        limit = int(request.query_params.get("limit") or 80)
    except ValueError:
        limit = 80
    return JSONResponse(qed_tool.db_inspect(out_dir, table=table, limit=limit, search=q))



"""Project CRUD, preferences, defaults, settings, diff/file/ledger, and attachment routes."""
from __future__ import annotations

import asyncio
import contextlib
import copy
import tempfile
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


async def api_projects(request: Request) -> JSONResponse:
    rows = []
    for d in _s().projects.all_dirs():
        ts = _s().projects.last_change(d)
        stt = _s().projects.status(d)
        run = _s().projects.running(d)
        hb = _s().projects.heartbeat(d, alive=True) if run else None
        rows.append({
            "id": os.path.abspath(d),
            "name": _s().projects.name(d),
            "status": stt,
            "group": _s().projects.STATUS_GROUP.get(stt, "open"),
            "running": run,
            "active_count": len((hb or {}).get("active") or []),
            "last_change": ts,
            "ago": _s().projects.ago(ts),
            "statement": _s().projects.statement(d)[:200],
        })
    rows.sort(key=lambda r: r["last_change"], reverse=True)
    return JSONResponse({"projects": subproject_manager.indent(rows)})


async def api_create_project(request: Request) -> JSONResponse:
    body = await request.json()
    thm = (body.get("theorem") or "").strip()
    if not thm:
        return JSONResponse({"error": "Write the theorem first."}, status_code=400)
    cfg = body.get("config") or _s().projects.defaults()
    try:
        _s().quota_brakes.rules(cfg)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    new_dir = _s().projects.create(thm, title=body.get("title") or "", cfg=cfg)
    if (body.get("brief") or "").strip():
        _s()._save_brief(new_dir, body["brief"])
    await _s().HUB.broadcast({"type": "changed"})
    return JSONResponse({"id": os.path.abspath(new_dir)})


async def api_add_external(request: Request) -> JSONResponse:
    body = await request.json()
    path = (body.get("path") or "").strip()
    if not path or not _s().projects.add_external(path):
        return JSONResponse({"error": "No problem.tex found in that folder."}, status_code=400)
    await _s().HUB.broadcast({"type": "changed"})
    return JSONResponse({"id": os.path.abspath(path)})


async def api_get_prefs(request: Request) -> JSONResponse:
    return JSONResponse(_s()._load_prefs())


async def api_put_prefs(request: Request) -> JSONResponse:
    return JSONResponse(_s()._save_prefs(await request.json()))


async def api_get_defaults(request: Request) -> JSONResponse:
    cfg = _s().projects.defaults()
    return JSONResponse({"config": redact_config(cfg), "quick": _s()._quick_controls(cfg)})


async def api_put_defaults(request: Request) -> JSONResponse:
    body = await request.json()
    existing = _s().projects.defaults()
    try:
        if "quick" in body:
            cfg = _s().projects.apply_quick(existing, **body["quick"])
        else:
            cfg = _s()._merge_preserved_secrets(existing, body.get("config") or {})
        _s().quota_brakes.rules(cfg)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    _s().projects.save_defaults(cfg)
    return JSONResponse({"config": redact_config(cfg), "quick": _s()._quick_controls(cfg)})


_snapshot_tasks: dict[tuple[str, str | None], asyncio.Task] = {}


async def _project_response(out_dir: str, view: str | None) -> JSONResponse:
    try:
        # Keep the event loop free for WebSockets, static assets and stop requests.
        return await asyncio.to_thread(lambda: JSONResponse(_s().build_project_snapshot(out_dir, view)))
    finally:
        _snapshot_tasks.pop((out_dir, view), None)


async def api_project_snapshot(request: Request) -> JSONResponse:
    out_dir = _s()._resolve_project(request.query_params.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    view = request.query_params.get("view")
    task = _snapshot_tasks.get((out_dir, view))
    if task is None:
        task = asyncio.create_task(_s()._project_response(out_dir, view))
        _snapshot_tasks[out_dir, view] = task
    return await asyncio.shield(task)


async def api_diff(request: Request) -> JSONResponse:
    out_dir = _s()._resolve_project(request.query_params.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    old_dir = _s()._safe_rel_path(out_dir, request.query_params.get("old") or "")
    new_dir = _s()._safe_rel_path(out_dir, request.query_params.get("new") or "")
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
    out_dir = _s()._resolve_project(request.query_params.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    full = _s()._safe_rel_path(out_dir, request.query_params.get("rel") or "")
    if not full or not os.path.isfile(full):
        return JSONResponse({"error": "File not found."}, status_code=404)
    if os.path.basename(full) in _s()._REDACTED_CONFIG_FILES:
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
    out_dir = _s()._resolve_project(request.query_params.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    addr = (request.query_params.get("addr") or "").strip()
    made = _s().ledger.who_made(out_dir, addr) if addr else []
    path = _s().ledger.resolve(out_dir, addr) if addr else None
    rel = None
    if path and Path(path).resolve().is_relative_to(Path(out_dir).resolve()) and Path(path).is_file():
        rel = Path(path).resolve().relative_to(Path(out_dir).resolve()).as_posix()
    else:
        path = None
    note = None
    if made and (match := re.fullmatch(r"qed:board/(\d+)", addr)):
        note = next((_s()._board_text(out_dir, m) for m in board.read_all(out_dir)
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
    root = Path(_s().projects.ROOT).absolute()
    return (folder.parent == root and folder.name != ".trash" and not folder.is_symlink()
            and folder.resolve() == root.resolve() / folder.name)


async def api_delete_project(request: Request) -> JSONResponse:
    body = await request.json()
    path = _s()._resolve_project(body.get("id"))
    if not path:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    async with _s()._launch_lock(path):
        if (blocked := _s()._project_conflict(path, destructive=True, launching=False)):
            return blocked
        if not _s()._resolve_project(path) or body.get("confirmed") is not True or body.get("name") != _s().projects.name(path):
            return JSONResponse({"error": "Confirm the current project before deleting."}, status_code=409)
        if _s().projects.running(path) or _s()._PENDING_BOARD_CHATS.get(os.path.abspath(path)):
            return JSONResponse({"error": "Wait for the project to stop first."}, status_code=409)
        external = not _s()._local_project(path)
        if body.get("external") is not external:
            return JSONResponse({"error": "Project location changed. Refresh first."}, status_code=409)
        try:
            if not external:
                trash = Path(_s().projects.ROOT) / ".trash"
                trash.mkdir(exist_ok=True)
                if trash.is_symlink() or trash.resolve() != Path(_s().projects.ROOT).resolve() / ".trash":
                    raise OSError("Invalid trash folder")
                stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
                Path(path).rename(trash / (stamp + "-" + Path(path).name))
            elif path in _s().projects._external():
                _s().projects.remove_external(path)
            else:
                return JSONResponse({"error": "Cannot delete a linked project folder."}, status_code=409)
        except OSError:
            return JSONResponse({"error": "Could not remove this project. Check folder permissions and open files."}, status_code=409)
        _s()._AUTO_RESUMED_UNTIL.pop(os.path.abspath(path), None)
    await _s().HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True})


async def api_rename(request: Request) -> JSONResponse:
    body = await request.json()
    out_dir = _s()._resolve_project(body.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    nm = (body.get("name") or "").strip()
    if not nm:
        return JSONResponse({"error": "Name cannot be empty."}, status_code=400)
    _s().projects.rename(out_dir, nm)
    await _s().HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True, "name": nm})


async def api_update_theorem(request: Request) -> JSONResponse:
    body = await request.json()
    out_dir = _s()._resolve_project(body.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    thm = (body.get("theorem") or "").strip()
    if not thm:
        return JSONResponse({"error": "Theorem cannot be empty."}, status_code=400)
    text = thm if "\\begin{" in thm else f"\\begin{{theorem}}\n{thm}\n\\end{{theorem}}\n"
    write_file(os.path.join(out_dir, "problem.tex"), text)
    await _s().HUB.broadcast({"type": "changed"})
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
    from shared import model_runner as mr
    _, options = mr.resolve_agent_provider_config(cfg, {"provider": provider, "model": model})
    options.update(call_timeout_seconds=60, permission_mode="plan", tools=["Read"])
    active = _s().projects.heartbeat(path).get("active", [])
    prompt = (
        prompt_text.load("shared/handoff#outgoing", role=role) + "\n"
        + str(active)[:2000] + "\n" + _s()._chat_context_snapshot(path, role)[:18000]
        + "\nRecent proof excerpts (file endings)\n" + _s()._recent_proof_context(path)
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
    from shared import model_handoff
    run = beat.get("switch_run")
    if not run:
        return "resume"
    if beat.get("live_effort"):
        assignments = {key.removesuffix("_effort"): (
            quick[key.removesuffix("_effort") + "_provider"],
            quick[key.removesuffix("_effort") + "_model_id"], value)
            for key, value in quick.items() if key.endswith("_effort")}
        for role, rule in quick.get("watcher_efforts", {}).items():
            for level in ("routine", "deep"):
                assignments[f"watch/{role}/{level}"] = (
                    quick[role+"_provider"], quick[role+"_model_id"], rule[level] if rule["dynamic"] else "fixed")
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
    from shared import model_handoff
    body = await request.json()
    path = _s()._resolve_project(body.get("id"))
    if not path:
        return JSONResponse({"error": "Project not found."}, status_code=404)

    def conflict(message):
        return JSONResponse({"error": message}, status_code=409)

    lock = _s()._launch_lock(path)
    if lock.locked():
        return conflict("Another run change is in progress.")
    async with lock:
        cfg = _s().projects.config(path)
        role, target = body.get("role"), body.get("target")
        controls = _s()._quick_controls(cfg)
        if (body.get("confirmed") is not True or not isinstance(target, str)
                or not target.strip() or role not in [r["id"] for r in controls["roles"] + controls["agents"]]):
            return conflict("Confirm a valid model change.")
        q = _s().projects.quick(cfg)
        provider, model = q[role + "_provider"], q[role + "_model_id"]
        try:
            dest, new_model = _s().projects.resolve(target)
            if not re.fullmatch(r"[a-zA-Z0-9_.:/-]{1,160}", new_model):
                raise ValueError("Invalid model ID.")
            updated = _s().projects.apply_quick(copy.deepcopy(cfg), **{role: target})
        except ValueError as exc:
            return conflict(str(exc))
        pid = _s().projects.pid(path) if _s().projects.running(path) else None
        note = _s().projects.usage_limit(path) or {}
        if (body.get("fromModel") != model or pid != body.get("pid")
                or (provider, model) == (dest, new_model)
                or (not pid and not note)):
            return conflict("Run or model changed. Refresh and choose again.")

        beat = _s().projects.heartbeat(path) if pid else {}
        run_id = beat.get("switch_run")
        if pid and (role in _s().projects.AGENTS or role == "librarian") and not beat.get("live_agents"):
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
        if reason := _s().quota_brakes.snapshot(updated, path, monitor=True).get("hit"):
            return conflict(reason)
        if timing == "immediate" and not limited and body.get("skip") is not True:
            try:
                summary = await _s()._summarize_run(path, cfg, role, provider, model)
            except Exception:
                return JSONResponse({"needsConfirmation": True})

        if (_s().projects.config(path) != cfg or (_s().projects.pid(path) if _s().projects.running(path) else None) != pid
                or (not pid and _s().projects.usage_limit(path) != note)):
            return conflict("Run changed during handoff. Refresh and choose again.")
        try:
            if pid and _s().projects.heartbeat(path).get("switch_run") != run_id:
                return conflict("Run changed during handoff. Refresh and choose again.")
            if timing == "immediate":
                model_handoff.save(path, role, dest, new_model, summary)
            _s().projects.save_config(path, updated)
            if pid:
                try:
                    if beat.get("live_effort"):
                        _s()._publish_effort_settings(path, beat, _s().projects.quick(updated), [])
                    model_handoff.publish(path, run_id, role, dest, new_model,
                                          _s().projects.quick(updated)[role + "_effort"], timing)
                except OSError:
                    _s().projects.save_config(path, cfg)
                    raise
            else:
                _s()._start_run(path)
        except Exception:
            await _s().HUB.broadcast({"type": "changed"})
            return conflict("Switch interrupted. Check the selected model and run status before continuing.")
    await _s().HUB.broadcast({"type": "changed"})
    return JSONResponse({"saved": bool(summary)})


async def api_update_config(request: Request) -> JSONResponse:
    body = await request.json()
    out_dir = _s()._resolve_project(body.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    if _s()._launch_lock(out_dir).locked():
        return JSONResponse({"error": "Use the model picker to switch during a run."}, status_code=409)
    with locks.FileLock(str(Path(out_dir, ".qed-config.lock"))):
        response = _s()._save_settings(out_dir, body)
    if response.status_code == 200:
        await _s().HUB.broadcast({"type": "changed"})
    return response


def _save_settings(out_dir, body):
    """Serialize read/modify/publish across the default and EVA listeners."""
    try:
        existing = _s().projects.config(out_dir)
        before = _s().projects.quick(existing)
        reviewed = {k: settings.strategist(existing)[k] for k in settings.REVIEW_KEYS}
        if "quick" in body:
            cfg = _s().projects.apply_quick(copy.deepcopy(existing), **body["quick"])
        else:
            cfg = _s()._merge_preserved_secrets(existing, body.get("config") or {})
        _s().quota_brakes.rules(cfg)
        after = _s().projects.quick(cfg)
        if _s().projects.running(out_dir) and before["chair_led"] != after["chair_led"]:
            raise ValueError("Safe Stop before changing Orchestrator control.")
        transition = before["harness_mode"] != after["harness_mode"]
        if transition and (_s().projects.running(out_dir) or subproject_manager.busy_descendant(out_dir)
                           or hitl.active_gate(out_dir) or _s().projects.usage_limit(out_dir)
                           or any(r["state"] in subprojects.WAITING for r in subprojects.requests(out_dir))):
            raise ValueError("Finish pending decisions and Safe Stop before changing execution mode.")
        if _s().projects.running(out_dir) and before["quota_only"] != after["quota_only"]:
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
        beat = _s().projects.heartbeat(out_dir)
        deferred = (body.get("deferModel") is True and "quick" in body and
                    (not beat.get("switch_run") or (not beat.get("live_agents")
                     and set(body["quick"]).issubset(set(_s().projects.AGENTS) | {"librarian"}))))
        if not deferred and any(after[k] != v for k, v in before.items()
                                if k.endswith("_model_id") and k in after) and (
                _s().projects.running(out_dir) or _s().projects.usage_limit(out_dir)):
            return JSONResponse({"error": "Use the model picker to switch during a run."}, status_code=409)
        effort_roles = [key.removesuffix("_effort") for key in body.get("quick", {})
                        if key.endswith("_effort") and key in after]
        dynamic_changed = before["watcher_efforts"] != after["watcher_efforts"]
        effort_timing = None
        if transition:
            from shared import research_projects
            research_projects.record_transition(out_dir, before["harness_mode"], after["harness_mode"],
                                                "Operator changed mode at a stopped checkpoint.")
        _s().projects.save_config(out_dir, cfg)
        if (effort_roles or dynamic_changed) and _s().projects.running(out_dir):
            try:
                effort_timing = _s()._publish_effort_settings(out_dir, beat, after, effort_roles)
                if dynamic_changed and not beat.get("watcher_effort"):
                    effort_timing = "resume"
            except OSError:
                _s().projects.save_config(out_dir, existing)
                return JSONResponse({"error": "Could not send effort settings to the runner."}, status_code=409)
        if before["hitl_mode"]!=after["hitl_mode"] and after["hitl_mode"]=="auto" and hybrid_store.read(out_dir,"human"):
            hybrid_store.write(out_dir,"human",dict(joined=False,available=False))
        limits = {k: after[k] for k in (*settings.PLAN_KEYS, "max_strategies_tried")}
        review_changed = reviewed != {k: settings.strategist(cfg)[k] for k in settings.REVIEW_KEYS}
        if review_changed or any(after[k] != before[k] for k in ("branches", "strategist_count", "hitl_mode", "lightbulb", *settings.LIVE_RESEARCH, *limits)):
            beat = _s().projects.heartbeat(out_dir)
            if beat.get("live_branches") and beat.get("switch_run"):
                try:
                    run_watch.publish_settings(out_dir, beat["switch_run"], cfg)
                except OSError:
                    _s().projects.save_config(out_dir, existing)
                    return JSONResponse({"error": "Could not publish the new limits."}, status_code=409)
                if (any(after[k] != before[k] for k in limits) or after["branches"] > 4
                        or before["strategist_count"] != after["strategist_count"]):
                    run_watch.upgrade(out_dir, beat)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "quick": _s()._quick_controls(cfg, out_dir), "effortTiming": effort_timing})


async def api_update_guidance(request: Request) -> JSONResponse:
    body = await request.json()
    out_dir = _s()._resolve_project(body.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    changed = []
    if "brief" in body and _s()._save_brief(out_dir, body["brief"]):
        changed.append("brief")
    if "prove_guidance" in body and guidance.save(out_dir, "prove", body["prove_guidance"]):
        changed.append("prove guidance")
    if "verify_rules" in body and guidance.save(out_dir, "verify", body["verify_rules"]):
        changed.append("verify rules")
    await _s().HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True, "changed": changed})


async def api_upload_attachments(request: Request) -> JSONResponse:
    form = await request.form()
    out_dir = _s()._resolve_project(str(form.get("id") or ""))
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
    _s()._save_brief(out_dir, _s()._brief_text(read_file(brief_path)))
    await _s().HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True, "saved": saved, "attachments": _s()._attachments(out_dir)})


_s()._PENDING_BOARD_CHATS: dict[str, list[dict]] = {}



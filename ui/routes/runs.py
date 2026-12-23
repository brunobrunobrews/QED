"""Run launch/stop/resume, quota watchdog, weekly brake checks, gates, steering, and subprojects."""
from __future__ import annotations

import asyncio
import contextlib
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


def _launch_lock(path: str) -> asyncio.Lock:
    key = os.path.abspath(path)
    lk = _s()._LAUNCH_LOCKS.get(key)
    if lk is None:
        lk = asyncio.Lock()
        _s()._LAUNCH_LOCKS[key] = lk
    return lk


def _reap_finished_procs() -> None:
    """Reap finished child Popen objects so POSIX never accumulates zombie processes."""
    for key, proc in list(_s()._PROCS.items()):
        try:
            code = proc.poll()
            if code is not None:
                run_watch.record_exit(key, proc.pid, code)
                _s()._PROCS.pop(key, None)
        except Exception:
            _s()._PROCS.pop(key, None)


def _project_conflict(path, *, destructive=False, launching=True, resuming=()):
    if launching and (reason := subproject_manager.launch_blocker(path, resuming=resuming)):
        return JSONResponse({"error": reason}, status_code=409)
    if launching and (reason := _s().quota_brakes.reason(path)):
        return JSONResponse({"error": reason}, status_code=409)
    if subproject_manager.stopping(path):
        return JSONResponse({"error": "The project tree is stopping. Wait for it to finish or abort at the initiating project."},
                            status_code=409)
    if destructive:
        if methodologist.busy(path):
            return JSONResponse({"error": "Wait for the Methodologist to finish before replacing project history."}, status_code=409)
        child = subproject_manager.busy_descendant(path)
        if child:
            return JSONResponse({"error": f"Stop or release the active subproject {_s().projects.name(child)} first."},
                                status_code=409)
        if _s()._PENDING_BOARD_CHATS.get(os.path.abspath(path)):
            return JSONResponse({"error": "Wait for pending Board replies before replacing project history."},
                                status_code=409)


def _start_run(path: str) -> int:
    if reason := _s().quota_brakes.reason(path):
        raise RuntimeError(reason)
    if subproject_manager.stopping(path):
        raise RuntimeError("The project tree is stopping.")
    _s()._reap_finished_procs()
    chain = subproject_manager.parent_chain(path, launching=True)
    parents = [entry[0] for entry in chain]

    def launch(token):
        clear_usage_limit(path)
        proc = _s().start_pipeline(os.path.join(path, "problem.tex"), path, _s().projects.config(path),
                              board_gate=token, parents=chain)
        _s()._PROCS[os.path.abspath(path)] = proc
        _s().projects.save_pid(path, proc.pid)
        run_watch.track(path)
        return proc.pid

    pid, token = _s().board_queue.launch(path, launch, wait_parent=any(_s().board_queue.starting(p) for p in parents))
    if token:
        asyncio.create_task(_s()._finish_launch(path, pid, token, parents))
    return pid


async def _finish_launch(root, pid, token, parents):
    """The proof subprocess waits in run.sh, before any calls or smoke tests."""
    success = False
    try:
        while any(_s().board_queue.starting(p) for p in parents):
            if not _s().projects.running(root) or _s().projects.pid(root) != pid:
                return
            await asyncio.sleep(.15)
        while _s().board_queue.active(root, pid):
            if not await _s()._dispatch_queued_asks(root, pid):
                return
            if not _s().board_queue.active(root, pid):
                return
            if _s().board_queue.finish_start(root, pid, token, True):
                success = True
                return
    finally:
        if not success:
            _s().board_queue.finish_start(root, pid, token, False)
            if _s().projects.running(root) and _s().projects.pid(root) == pid:
                board.post(root, "orchestrator", "Startup paused before proof work. Check queued messages and "
                           "Continue to retry or cancel the pending request.", to=["human"],
                           type="event", parse_mentions=False)
        await _s().HUB.broadcast({"type": "changed"})


_SECRET_KEYS = {"key", "api_key", "token", "secret"}
_REDACTED_CONFIG_FILES = {"config_used.yaml", "project_config.yaml", "ui_run_config.yaml", "defaults.yaml"}




async def _check_quota_auto_resume() -> bool:
    """Auto-resume orphaned quota-waiting runs once their reset time has passed."""
    resumed_any = False
    now = time.time()
    for d in _s().projects.all_dirs():
        key = os.path.abspath(d)
        if _s().projects.running(d):
            continue
        note = _s().projects.usage_limit(d)
        if not note or not note.get("waiting") or not note.get("until"):
            _s()._AUTO_RESUMED_UNTIL.pop(key, None)
            continue
        until_str = str(note.get("until") or "")
        try:
            until_ts = datetime.datetime.fromisoformat(until_str).timestamp()
        except ValueError:
            continue
        if now < until_ts:
            continue
        if (subproject_manager.launch_blocker(d) or _s().quota_brakes.reason(d) or subproject_manager.stopping(d)
                or _s()._AUTO_RESUMED_UNTIL.get(key) == until_str):
            continue
        _s()._AUTO_RESUMED_UNTIL[key] = until_str
        async with _launch_lock(d):
            if _s().projects.running(d):
                continue
            latest = _s().projects.usage_limit(d)
            if not latest or not latest.get("waiting"):
                continue
            try:
                _s()._start_run(d)
                resumed_any = True
                print(f"[quota-watchdog] Auto-resumed {os.path.basename(d)} (reset {until_str} passed)", flush=True)
            except Exception as exc:
                print(f"[quota-watchdog] Failed to auto-resume {os.path.basename(d)}: {exc}", flush=True)
    return resumed_any


async def _check_brakes():
    """Runs without a connected browser, including when only a child is active."""
    seen = set()
    for path in _s().projects.all_dirs():
        try:
            if not _s().projects.running(path):
                continue
            root = _s().quota_brakes.tree_root(path)
            if root in seen:
                continue
            seen.add(root)
            if not await asyncio.to_thread(_s().quota_brakes.reason, root):
                continue
            async with contextlib.AsyncExitStack() as held:
                for member in [root, *subproject_manager.descendants(root)]:
                    await held.enter_async_context(_launch_lock(member))
                if await asyncio.to_thread(run_control.stop_tree, root, {}, "safe_now", brake=True):
                    await _s().HUB.broadcast({"type": "changed"})
        except Exception as exc:
            print(f"[quota brake] {path}: {exc}", flush=True)


def _crash_stop(path, reason):
    root = _s().quota_brakes.tree_root(path)
    run_control.stop_tree(root, {}, "safe", crash=True)
    for member in dict.fromkeys([path, root]):
        board.post(member, "orchestrator", f"Crash in {_s().projects.name(path)}. Safe Stop requested "
                   f"for the project tree. Continue from saved work after review. {reason}",
                   to=["human", "strategist"], type="event", parse_mentions=False)


def _stop_orphan(path):
    if (not Path(path, "subproject_origin.json").exists() or not _s().projects.running(path)
            or subproject_manager.stopping(path)):
        return
    if reason := subproject_manager.launch_blocker(path):
        beat = _s().projects.heartbeat(path)
        mode = "safe" if beat.get("safe_stop") and beat.get("switch_run") else "immediate"
        run_control.stop_tree(path, {"pid": _s().projects.pid(path)}, mode, crash=True)
        board.post(path, "orchestrator", "Child stopped. " + reason, to=["human", "strategist"],
                   type="event", parse_mentions=False)


async def _ticker() -> None:
    """Gentle 2s ticker while any project is running so timers stay live and children are reaped."""
    next_review = 0
    while True:
        await asyncio.sleep(2.0)
        _s()._reap_finished_procs()
        for path in _s().projects.all_dirs():
            try:
                async with _launch_lock(path):
                    run_watch.inspect_launch(path, _crash_stop, _s()._continue_project)
                    _stop_orphan(path)
            except Exception as exc:
                print(f"[run watcher] {path}: {exc}", flush=True)
        await _check_brakes()
        if time.monotonic() >= next_review:
            next_review = time.monotonic() + 15
            for out in _s().projects.all_dirs():
                if not subprojects.read_object(Path(out, "heartbeat.json")).get("methodologist_auto"):
                    continue
                try:
                    async with _launch_lock(out):
                        if methodologist.start(out, _s()._review_changed, automatic=True):
                            await _s()._review_changed()
                except ValueError:
                    pass  # Active family, waiting for quota or changed settings.
                except Exception as exc:
                    print(f"[methodologist] {out}: {exc}", flush=True)
        for root in _s().projects.all_dirs():
            if not Path(root, "subprojects").is_dir():
                continue
            try:
                if _s().board_queue.starting(root):
                    continue
                if _s().projects.running(root):
                    refutation_review.schedule(root, _s()._review_obstruction)
                if not subproject_manager.needs_sync(root):
                    continue
                async with _launch_lock(root):
                    if _s()._resolve_project(root):
                        subproject_manager.sync(root, _s()._start_run)
                        await _s().HUB.broadcast({"type": "changed"})
            except Exception as exc:
                print(f"[subprojects] {root}: {exc}", flush=True)
        try:
            resumed = not getattr(_s().app.state, "disable_auto_resume", False) and await _check_quota_auto_resume()
        except Exception:
            resumed = False
        if resumed:
            await _s().HUB.broadcast({"type": "changed", "ts": time.time()})
        elif _s().HUB.clients and any(_s().projects.running(d) for d in _s().projects.all_dirs()):
            await _s().HUB.broadcast({"type": "tick", "ts": time.time()})


# ---------------------------------------------------------------------------
# HTTP & WebSocket Route Handlers
# ---------------------------------------------------------------------------



async def api_steer(request: Request) -> JSONResponse:
    body = await request.json()
    root = _s()._resolve_project(body.get("id"))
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
            if blocked := _s()._project_conflict(root, launching=bool(child_request)):
                return blocked
            if _s().projects.status(root) in ("Complete", "Proof verified") or hitl.active_gate(root):
                raise ValueError("Finish the active approval or select an unfinished project.")
            if child_request:
                subproject_manager.grant_child(root, child_request, sid, attempt, extra, _s()._start_run)
            else:
                cfg = _s().projects.config(root)
                choices = subproject_manager.steering_controls(root, cfg)
                if not choices or not any(s["branch"] == branch and s["attempt"] == attempt
                                          for s in choices["slots"]):
                    raise ValueError("Refresh the active branch before steering.")
                beat = _s().projects.heartbeat(root)
                if _s().projects.running(root) and beat["stage"] != "proof search":
                    raise ValueError("Wait for proof search before steering.")
                with subprojects.lock(root):
                    strategies.steer(root, branch, sid, attempt, extra=extra, config=cfg)
                if not _s().projects.running(root):
                    if strategies.paused(root):
                        strategies.request_continue(root, 0, False)
                    if _s().projects.status(root) in ("No proof", "Failed"):
                        clear_completion_markers(root)
                else:
                    run_watch.upgrade(root, beat)
                board.post(root, "orchestrator", f"Operator selected {sid} for {branch} at the next checkpoint.",
                           to=["human", "strategist", "decomposer"], type="event", parse_mentions=False)
        except (RuntimeError, ValueError, OSError, yaml.YAMLError) as exc:
            return JSONResponse({"error": str(exc)}, status_code=409)
    await _s().HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True})


async def api_subproject(request: Request) -> JSONResponse:
    body = await request.json()
    root = _s()._resolve_project(body.get("id"))
    if not root:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    if body.get("action") not in ("approve", "decline", "reopen", "release", "restore", "propose", "park", "promote", "dismiss", "keep", "promote_assignment"):
        return JSONResponse({"error": "Invalid action."}, status_code=400)
    async with _launch_lock(root):
        try:
            if body["action"] == "promote_assignment":
                child = subproject_manager.promote_assignment(root, body)
                await _s().HUB.broadcast({"type": "changed"})
                return JSONResponse({"ok": True, "child": child})
            if body["action"] == "propose":
                from shared import research_projects
                if not subprojects.research_enabled(root,_s().projects.config(root)):
                    raise ValueError("Subprojects disabled.")
                proposal = research_projects.propose(root,"human",body)
                if settings.research(_s().projects.config(root))["chair_led"]:
                    board.post(root,"human","Please consider this "+proposal["mode"]+" subproject.\n"+
                               proposal["theorem"]+"\n"+proposal["context"]+"\nSuccess condition · "+proposal["success"],
                               to=["strategist"],type="question",parse_mentions=False,
                               context=dict(director=True,request=True,chair_dispatch="proposal/"+proposal["id"]))
            else:
                subproject_manager.sync(root, _s()._start_run, request_id=body.get("request"),
                                        action=body["action"], mode=body.get("mode"),
                                        confirmed=body.get("confirmed"), review_source=body.get("review_source"))
        except (ValueError, OSError) as exc:
            return JSONResponse({"error": str(exc)}, status_code=409)
    await _s().HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True})


async def api_start(request: Request) -> JSONResponse:
    body = await request.json()
    out_dir = _s()._resolve_project(body.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    async with _launch_lock(out_dir):
        if (blocked := _s()._project_conflict(out_dir)):
            return blocked
        if body.get("prioritize"):
            try:
                subproject_manager.prioritize_return(out_dir, body["prioritize"])
            except (ValueError, yaml.YAMLError) as exc:
                return JSONResponse({"error": str(exc)}, status_code=409)
        try:
            with locks.FileLock(str(Path(_s().quota_brakes.tree_root(out_dir), ".qed-continue.lock"))):
                if not _s().projects.running(out_dir):
                    paths = [out_dir, *subproject_manager.stopped_together(out_dir)]
                    for member in paths[1:]:
                        if blocked := _s()._project_conflict(member, resuming=paths):
                            return blocked
                    for member in paths:
                        if not _s().projects.running(member):
                            try:
                                _s()._continue_project(member)
                            except (RuntimeError, ValueError, OSError) as exc:
                                if member == out_dir:
                                    raise
                                reason = (f"Could not resume {_s().projects.name(member)}. Its slot remains reserved. "
                                          f"Continue it from its project entry. {exc}")
                                board.post(out_dir, "orchestrator", reason, to=["human"],
                                           type="event", parse_mentions=False)
                                raise RuntimeError(reason) from exc
        except (ValueError, RuntimeError, OSError) as exc:
            return JSONResponse({"error": str(exc)}, status_code=409)
    await _s().HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True})


async def api_retry_quota(request: Request) -> JSONResponse:
    from shared.model_runner import request_quota_retry
    body = await request.json()
    path = _s()._resolve_project(body.get("id"))
    if not path:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    async with _launch_lock(path):
        if (blocked := _s()._project_conflict(path)):
            return blocked
        alive = _s().projects.running(path)
        pid = _s().projects.pid(path) if alive else None
        stale = JSONResponse({"error": "The quota wait changed. Refresh and try again."}, status_code=409)
        if body.get("pid") != pid:
            return stale
        if alive:
            beat = _s().projects.heartbeat(path)
            if safe_stop.requested(path, beat.get("switch_run")):
                return JSONResponse({"error": "Safe Stop is pending."}, status_code=409)
            tokens = [c["quota_token"] for c in beat.get("active", [])
                      if c.get("waiting_until") and c.get("quota_token")]
            if not tokens or tokens != body.get("tokens"):
                return stale
            request_quota_retry(path, tokens)
        else:
            note = _s().projects.usage_limit(path)
            if not note or not note.get("at") or note["at"] != body.get("at"):
                return stale
            _s()._continue_project(path)
    await _s().HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True})


async def api_abort_safe_stop(request: Request) -> JSONResponse:
    body = await request.json()
    path = _s()._resolve_project(body.get("id"))
    if not path:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    async with _launch_lock(path):
        beat = _s().projects.heartbeat(path)
        run = beat.get("switch_run")
        if reason := _s().quota_brakes.reason(path):
            return JSONResponse({"error": reason + " Change the brake first."}, status_code=409)
        members = {d: _s().projects.heartbeat(d).get("switch_run") for d in subproject_manager.descendants(path)}
        members[path] = run
        withdrawn = {}
        if not (beat.get("abort_safe_stop") and run and run == body.get("run")
                and _s().projects.running(path) and _s().projects.pid(path) == body.get("pid")
                and safe_stop.abort_tree(path, run, body.get("token"), members, withdrawn=withdrawn)):
            return JSONResponse({"error": "A run changed or committed its stop. Check the project tree."},
                                status_code=409)
        for d, group in withdrawn.items():
            if safe_stop.wrap_cancelled(d, members[d]):
                run_control.broadcast_wrap(d, group, cancelled=True)
    await _s().HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True})


async def api_safe_stop(request: Request) -> JSONResponse:
    return await api_stop(request, safe=True)


async def _review_obstruction(root, rid):
    if _s().quota_brakes.reason(root):
        return
    async def ask(child, prompt, report_id):
        from shared import model_runner as mr
        cfg = _s().projects.config(child)
        role = _s()._resolve_chat_role_cfg(cfg, "strategist", review=True)
        key = os.path.abspath(child)
        entry = {"id": report_id, "role": "strategist", "task": "Reviewing a child obstruction report", "started": time.time()}
        _s()._PENDING_BOARD_CHATS.setdefault(key, []).append(entry)
        try:
            return await asyncio.wait_for(
                _s()._board_agent(child, cfg, role, prompt, f"strategist_refutation_{report_id}"), timeout=610)
        finally:
            _s()._PENDING_BOARD_CHATS[key].remove(entry)
            if not _s()._PENDING_BOARD_CHATS[key]:
                _s()._PENDING_BOARD_CHATS.pop(key, None)

    def stop(child, pid, run):
        run_control.stop_tree(child, {"pid": pid, "run": run}, "safe", chair=True)

    try:
        await refutation_review.review(root, rid, ask, stop)
    except Exception as exc:
        print(f"[subprojects] Orchestrator review failed for {rid}: {exc}", flush=True)
    finally:
        await _s().HUB.broadcast({"type": "changed"})


async def api_stop(request: Request, *, safe=False) -> JSONResponse:
    body = await request.json()
    out_dir = _s()._resolve_project(body.get("id"))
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
            _s()._reap_finished_procs()
    await _s().HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True, "pending": pending})


async def api_pause_action(request: Request) -> JSONResponse:
    body = await request.json()
    out_dir = _s()._resolve_project(body.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    action = body.get("action")
    async with _launch_lock(out_dir):
        if action not in ("continue", "stop"):
            return JSONResponse({"error": "Unknown pause action."}, status_code=400)
        if blocked := _s()._project_conflict(out_dir, launching=action == "continue"):
            return blocked
        if _s().projects.running(out_dir) or not strategies.paused(out_dir):
            return JSONResponse({"error": "The strategy pause changed. Refresh the project."}, status_code=409)
        if action == "continue":
            managed = settings.research(_s().projects.config(out_dir))["quota_only"]
            strategies.request_continue(out_dir, 0 if managed else int(body.get("extra", 3)),
                                        not managed and bool(body.get("expand", True)))
            _s()._continue_project(out_dir)
        else:
            subproject_manager.mark_direct_stop(out_dir)
            Path(strategies.pause_file(out_dir)).unlink(missing_ok=True)
    await _s().HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True})


async def api_override_give_up(request: Request) -> JSONResponse:
    """Override a GIVE_UP / No proof finish, preserve all prior attempts, grant +N attempts, and continue."""
    body = await request.json()
    out_dir = _s()._resolve_project(body.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    try:
        extra = max(1, min(50, int(body.get("extra", 3))))
    except (TypeError, ValueError):
        extra = 3
    try:
        res = await _s()._perform_override_give_up(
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
    out_dir = _s()._resolve_project(body.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    action = body.get("action")
    async with _launch_lock(out_dir):
        if action in ("approve", "auto") and (blocked := _s()._project_conflict(out_dir)):
            return blocked
        gate = hitl.active_gate(out_dir)
        gid = gate.get("gate_id") if gate else None
        if action == "approve":
            hitl.approve(out_dir, gid)
            if not _s().projects.running(out_dir):
                _s()._continue_project(out_dir)
        elif action == "auto":
            _s().projects.save_config(out_dir, _s().projects.apply_quick(_s().projects.config(out_dir), hitl_mode="auto"))
            hitl.approve(out_dir, gid)
            if not _s().projects.running(out_dir):
                _s()._continue_project(out_dir)
        elif action == "dismiss":
            hitl.clear(out_dir)
    await _s().HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True})


async def api_resume(request: Request) -> JSONResponse:
    body = await request.json()
    out_dir = _s()._resolve_project(body.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    async with _launch_lock(out_dir):
        if (blocked := _s()._project_conflict(out_dir, destructive=True, launching=body.get("start", True))):
            return blocked
        if _s().projects.running(out_dir):
            return JSONResponse({"error": "Stop the run first."}, status_code=400)
        opt = body.get("option") or {}
        ptex_path = os.path.join(out_dir, "problem.tex")
        saved_tex = read_file(ptex_path) if os.path.isfile(ptex_path) else None
        _s().prepare_resume(out_dir, opt)
        subproject_manager.retire_rewound(out_dir, opt)
        if saved_tex is not None and not os.path.isfile(ptex_path):
            with open(ptex_path, "w", encoding="utf-8") as fh:
                fh.write(saved_tex)
        if body.get("start", True):
            _s()._continue_project(out_dir)
    await _s().HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True})


async def api_fork(request: Request) -> JSONResponse:
    body = await request.json()
    out_dir = _s()._resolve_project(body.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    opt = body.get("option") or {}
    new_dir = _s().fork_project(out_dir, opt)
    await _s().HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True, "id": os.path.abspath(new_dir), "name": _s().projects.name(new_dir)})


async def api_reveal(request: Request) -> JSONResponse:
    body = await request.json()
    out_dir = _s()._resolve_project(body.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    if os.name == "nt":
        os.startfile(os.path.abspath(out_dir))
    return JSONResponse({"ok": True})



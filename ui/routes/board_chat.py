"""Live Board chat, mentions, queued asks, chair decisions, and Board posting routes."""
from __future__ import annotations

import asyncio
import copy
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


def _resolve_chat_role_cfg(cfg: dict, target: str, *, review=False) -> dict:
    """Resolve a board handle to a read-only, responsive model role config."""
    from shared import roles
    target = roles.model_role(board.base_handle(target))
    tiers = cfg.get("tiers") or {}
    decomp_models = (cfg.get("decomposition") or {}).get("models") or {}
    pipe_cfg = cfg.get("pipeline") or {}
    loose_cfg = cfg.get("loose") or {}

    raw: dict | None = None
    if target in roles.SPECIALISTS or target in ("key_prover","methodologist"):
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
    parts.append(f"## Current Run Status\nStatus: {_s().projects.status(out_dir)} (running={_s().projects.running(out_dir)})")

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
    pid = _s()._start_run(root)
    subproject_manager.continued(root, pid)


async def _dispatch_queued_asks(root, pid):
    while (claimed := _s().board_queue.claim(root, pid)):
        item, msg = claimed
        delivered = False
        try:
            if item.get("post_type") or item.get("answered"):
                delivered = True
            else:
                delivered = await _s()._run_board_chat(root, item["target"], msg["id"], msg["text"],
                                                  pid=pid, review=item["review"]) is not False
        finally:
            _s().board_queue.acknowledge(root, item, pid, delivered=delivered)
        if not delivered:
            return False
    return not _s().board_queue.pending(root)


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
    async with _s()._launch_lock(out_dir):
        if reason := subproject_manager.launch_blocker(out_dir):
            raise RuntimeError(reason)
        if reason := _s().quota_brakes.reason(out_dir):
            raise RuntimeError(reason)
        if subproject_manager.stopping(out_dir):
            raise RuntimeError("The project tree is stopping.")
        if _s().projects.running(out_dir):
            raise RuntimeError("Project is already running.")
        attempts = list_attempt_dirs(out_dir)
        latest = max(attempts) if attempts else 0
        cfg = _s().projects.config(out_dir)
        decomp_cfg = dict(cfg.get("decomposition") or {})
        next_attempt = latest + 1
        previous = [latest] if latest else []
        # Even a single strategy branch resumes its own registry cursor.
        # Advance each terminal line, leaving unrelated checkpoints alone.
        registry = branches.registry(out_dir)["branches"]
        if registry:
            from modes.tight.prover import detect_decomposition_resume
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
            _s().projects.save_config(out_dir, cfg)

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
        _s()._continue_project(out_dir)
    await _s().HUB.broadcast({"type": "changed"})
    return {
        "ok": True,
        "next_attempt": next_attempt,
        "max_decompositions": new_max,
        "extra": extra,
        "strategy": assigned_sid,
    }


async def _board_agent(out_dir, cfg, role, prompt, call_name):
    """Give Board replies research tools without joining the pipeline heartbeat."""
    from shared import agent_runner
    from shared import model_runner as mr

    async def answer(agent_role_cfg, prompt, call_name, instructions=None, **kwargs):
        import kernel
        provider, merged = mr.resolve_agent_provider_config(cfg, agent_role_cfg)
        if reason := _s().quota_brakes.reason(out_dir):
            raise ValueError(reason)
        merged = dict(merged, call_timeout_seconds=600)
        opts = mr.make_claude_options(merged, out_dir) if provider == "claude" else None
        return await kernel.invoke(provider, prompt, out_dir, {**cfg, provider: merged},
                                   claude_opts=opts, call_name=call_name, instructions=instructions,
                                   project_dir=out_dir)

    named = dict(agent_role_cfg=role, prompt=prompt, working_dir=out_dir, config=cfg, call_name=call_name)
    return await agent_runner.with_tools(answer, (), named, read_only=True)


def _apply_chair_controls(out_dir, actions, reason, choices) -> str:
    """Carry out the Orchestrator's validated qed-control actions for the operator; report each."""
    done = []
    if settings.research(_s().projects.config(out_dir))["quota_only"]:
        allowed = [a for a in actions if a["do"] != "grant_plans"
                   and not (a["do"] == "set" and a["key"] in chair_control.LEGACY_LIMITS)]
        if len(allowed) != len(actions):
            done.extend(f"Skipped {a.get('key', a['do'])}. The Orchestrator reviews further work without a count limit."
                        for a in actions if a not in allowed)
        actions = allowed
    quick = {a["key"]: a["value"] for a in actions if a["do"] == "set" and a["key"] in chair_control.QUICK}
    review = {a["key"]: a["value"] for a in actions if a["do"] == "set" and a["key"] not in chair_control.QUICK}
    if quick or review:
        if _s()._launch_lock(out_dir).locked():
            done.append("Settings not changed: the project is starting or stopping. Ask again in a moment.")
        else:
            with locks.FileLock(str(Path(out_dir, ".qed-config.lock"))):
                for body in ([{"quick": quick}] if quick else []) + ([{"review": review}] if review else []):
                    if "review" in body:
                        cfg = copy.deepcopy(_s().projects.config(out_dir))
                        section = cfg.setdefault("decomposition", {}).setdefault("strategist", {})
                        section.update(body.pop("review"))
                        body = {"config": cfg}
                    response = _s()._save_settings(out_dir, body)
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
                                     extra=a["plans"], config=_s().projects.config(out_dir))
                if _s().projects.running(out_dir):
                    run_watch.upgrade(out_dir, _s().projects.heartbeat(out_dir))
                done.append(f"{slot['current']} on {a['branch']} gets {a['plans']} more plans.")
        except (ValueError, OSError, KeyError) as exc:
            done.append(f"Not applied ({a['do']}): {exc}")
    if not _s().projects.running(out_dir) and any(a["do"] in ("convene", "jump") for a in actions):
        done.append("The project is not running: these take effect when you Continue.")
    note = "**Orchestrator actions.** " + " ".join(done)
    board.post(out_dir, "orchestrator", note + "\n" + reason, to=["human", "strategist"], type="event",
               parse_mentions=False)
    return note


async def _run_board_chat(out_dir: str, target: str, msg_id: int, question_text: str, *, pid=None, review=False) -> bool | None:
    key = os.path.abspath(out_dir)
    entry = {"id": msg_id, "role": target, "started": time.time()}
    _s()._PENDING_BOARD_CHATS.setdefault(key, []).append(entry)
    await _s().HUB.broadcast({"type": "changed"})
    try:
        if reason := _s().quota_brakes.reason(out_dir):
            raise ValueError(reason)
        from shared import model_runner as mr
        from shared import dialogue
        cfg = _s().projects.config(out_dir)
        prompt_text.organ_names.set(settings.research_mode(cfg) == "hybrid")
        conversation = dialogue.command(question_text)
        if conversation:
            kind, payload = conversation
            async def participant(**kwargs):
                if not _s().board_queue.active(out_dir, pid):
                    raise ValueError("Discussion paused. The project is stopping or waiting.")
                entry["task"] = kind.upper() + " · " + (payload["question"] or "Open exchange")
                return await mr.run_model_for_agent(**kwargs)

            if kind == "seminar":
                from shared import agent_runner
                from modes.tight import research
                with agent_runner.use(participant):
                    agenda = research.session_plan(out_dir, cfg, f"human/{msg_id}")
                    if payload.get("agents"):
                        from shared import seminar
                        agenda = seminar.select(out_dir, agenda, payload["agents"])
                    await research.hold_seminar(out_dir, cfg, None, payload["question"], agenda, f"human/{msg_id}")
                return True
            await dialogue.discuss(out_dir, cfg, None, "strategist", kind, payload, f"human/{msg_id}",
                                   runner=participant)
            return True
        role_cfg = _s()._resolve_chat_role_cfg(cfg, target)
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
                              + "\n" + prompt_text.load("tight/orchestrator/delegation#chat"))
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
        ctx_text = _s()._chat_context_snapshot(out_dir, target)
        if board.address(target):
            ctx_text += assignment_directory.render(out_dir, extra=[target], only={target})
        ctx_text += "\n" + board.for_instance(out_dir, target)
        prompt = (
            prompt_text.load("shared/board#reply", handle=board.public_handle(target), msg_id=msg_id, question_text=question_text, context=ctx_text, delegation=delegation) + chair_actions.instructions(out_dir, choices, chat=True) + controls
        )
        if target == "strategist":
            if not delegation:
                prompt += "\n" + family_chair.orientation(cfg, out_dir)
            prompt += "\n" + board.chair_guidance(out_dir)
        if target == "strategist":
            prompt = family_chair.without_meters(prompt)
        reply = await _s()._board_agent(out_dir, cfg, role_cfg, prompt, f"board_chat_{target}_{msg_id}")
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
                reply_text += "\n\n" + _s()._apply_chair_controls(out_dir, actions, reason, choices)
            except ValueError as exc:
                reply_text += f"\n\nNo control action. {exc}"
        proposals = subprojects.BLOCK.findall(reply_text)
        if chair_actions.BLOCK.search(reply_text):
            original = reply_text
            reply_text = chair_actions.BLOCK.sub("", reply_text).strip()
            try:
                if not choices or not _s().board_queue.active(out_dir, pid):
                    raise ValueError("Only the active project's Orchestrator can change a free strategy branch.")
                explicit = bool(chair_actions.DIRECT.search(question_text)) and "?" not in question_text
                note = chair_actions.propose(out_dir, _s().projects.config(out_dir), choices, original,
                                             review=review or not explicit, operator=True)
                reply_text += "\n\n" + note
                run_watch.upgrade(out_dir, _s().projects.heartbeat(out_dir))
            except (OSError, ValueError) as exc:
                reply_text += f"\n\nNo strategy change. {exc}"
        elif proposals and delegation:
            reply_text = subprojects.BLOCK.sub("", reply_text).strip()
            try:
                if len(proposals) != 1:
                    raise ValueError("Request only one theorem at a time.")
                payload = json.loads(proposals[0])
                latest = _s().projects.config(out_dir)
                row, created = await family_chair.delegate(
                    out_dir, latest, None, payload, expected=expected, direct=direct,
                    parent_pid=pid, review=review or not direct or settings.hitl(cfg)["mode"] == "hitl",
                    defer=not _s().board_queue.active(out_dir, pid))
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
        lst = _s()._PENDING_BOARD_CHATS.get(key)
        if lst:
            _s()._PENDING_BOARD_CHATS[key] = [x for x in lst if x is not entry]
            if not _s()._PENDING_BOARD_CHATS[key]:
                _s()._PENDING_BOARD_CHATS.pop(key, None)
        await _s().HUB.broadcast({"type": "changed"})


def api_board_message(request: Request) -> JSONResponse:
    out_dir = _s()._resolve_project(request.query_params.get("id"))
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
        if _s().board_queue.active(root,pid):
            await _s()._run_board_chat(root,target,msg_id,text,pid=pid,review=review)
    finally:
        live_mail.CHAT.reset(token)
        live_mail.close(root,file)


async def _send_board_message(root, tags, text, reply_to):
    async with _s()._launch_lock(root):
        review = settings.approval(root, _s().projects.config(root))["mode"] == "hitl"
        try:
            if "network" in board.resolve_handles(tags) and len(board.resolve_handles(tags))>1:
                raise ValueError("Address Messenger separately.")
            if "network" in board.resolve_handles(tags) or (hybrid_store.read(root,"sitting") and settings.research(_s().projects.config(root))["chair_led"]):
                from hybrid import actions as hybrid_actions
                recipients=hybrid_actions.targets(root,_s().projects.config(root),tags)
                msg=board.post(root,"human",text,to=recipients,type="question",
                               reply_to=reply_to,parse_mentions=False,context={"director":True,"request":True})
                result,chats=dict(mode="board" if _s().projects.running(root) else "queued",id=msg["id"],to=recipients),[]
            else:
                result, chats = _s().board_queue.route(root,tags,text,reply_to,review)
        except ValueError as exc:
            return JSONResponse({"error":str(exc)},status_code=400)
        for target,file,pid in chats:
            asyncio.create_task(_s()._idle_board_reply(root,target,file,pid,result["id"],text,review))
    await _s().HUB.broadcast({"type":"changed"})
    return JSONResponse({"ok":True,**result})


def _discussion_command(text):
    # These explicit actions have their own dispatcher. Their @names are participants.
    return re.match(r"^\s*(?:@(?:chair|orchestrator|strategist)\s+)?/(?:seminar|conference|interview|pollinate|subproject)\b",
                    text,re.I)


async def _submit_ask(root, target, text, recipients, reply_to, *, post_type=None):
    async with _s()._launch_lock(root):
        if not post_type and (reason := _s().quota_brakes.reason(root)):
            return JSONResponse({"error": reason}, status_code=409)
        review = settings.hitl(_s().projects.config(root))["mode"] == "hitl"
        msg, pid = _s().board_queue.submit(root, target, text, recipients, reply_to, review, post_type=post_type)
        if msg and not post_type:
            asyncio.create_task(_s()._run_board_chat(root, target, msg["id"], text, pid=pid, review=review))
    await _s().HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True, "mode": ("board" if post_type else "ask") if msg else "queued",
                         "id": msg["id"] if msg else None, "target": target, "to": recipients})


async def api_cancel_ask(request: Request) -> JSONResponse:
    body = await request.json()
    root = _s()._resolve_project(body.get("id"))
    if not root:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    if not _s().board_queue.cancel(root, body.get("key")):
        return JSONResponse({"error": "Request is no longer queued."}, status_code=409)
    await _s().HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True})




async def api_board_post(request: Request) -> JSONResponse:
    body = await request.json()
    out_dir = _s()._resolve_project(body.get("id"))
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
    if not body.get("force_board") and _s()._discussion_command(text):
        return await _s()._submit_ask(out_dir,"strategist",text,["strategist"],reply_to)
    if not resolved and (recipients or re.match(r"^@\w+", text)):
        return JSONResponse({"error": "Unknown Board recipient. Choose a role or agent."}, status_code=400)
    if resolved and not body.get("force_board"):
        return await _s()._send_board_message(out_dir,tags,text,reply_to)
    if (resolved or body.get("force_board")) and (not _s().board_queue.active(out_dir) or _s().board_queue.starting(out_dir)):
        target = next((r for r in resolved if r not in ("all", "human", "orchestrator")), None)
        post_type = mtype if body.get("force_board") or not target else None
        return await _s()._submit_ask(out_dir, target or "all", text, resolved or ["all"], reply_to, post_type=post_type)
    if to or resolved or body.get("force_board"):
        msg = board.post(out_dir, "human", text, to=resolved or ["all"], type=mtype, reply_to=reply_to, parse_mentions=False)
        await _s().HUB.broadcast({"type": "changed"})
        return JSONResponse({"ok": True, "mode": "board", "id": msg["id"], "to": msg.get("to") or []})
    old = guidance.read(out_dir, "prove")
    guidance.save(out_dir, "prove", (old.rstrip() + "\n\n" if old.strip() else "") + text + "\n")
    await _s().HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True, "mode": "guidance"})


async def api_board_ask(request: Request) -> JSONResponse:
    """Ask a live agent or hold the request for the next launch."""
    body = await request.json()
    out_dir = _s()._resolve_project(body.get("id"))
    if not out_dir:
        return JSONResponse({"error": "Project not found."}, status_code=404)
    text = (body.get("text") or "").strip()
    if not text:
        return JSONResponse({"error": "Message is empty."}, status_code=400)
    raw_to = body.get("to")
    to_list = [raw_to] if isinstance(raw_to, str) else list(raw_to or [])
    reply_to = body.get("reply_to")
    if _s()._discussion_command(text):
        return await _s()._submit_ask(out_dir,"strategist",text,["strategist"],reply_to)
    addressed = board.tags(text)
    if not addressed and re.match(r"^@\w+", text):
        return JSONResponse({"error": "Unknown Board recipient. Choose a role or agent."}, status_code=400)
    return await _s()._send_board_message(out_dir, addressed or to_list or ["strategist"], text, reply_to)


async def api_chair_decision(request: Request) -> JSONResponse:
    body = await request.json()
    root = _s()._resolve_project(body.get("id"))
    if not root or not isinstance(body.get("branch"), str) or type(body.get("approve")) is not bool:
        return JSONResponse({"error": "Invalid Orchestrator decision."}, status_code=400)
    async with _s()._launch_lock(root):
        if subproject_manager.stopping(root):
            return JSONResponse({"error": "Wait for Safe Stop to finish."}, status_code=409)
        try:
            chair_actions.decide(root, body["branch"], body.get("decision"), body["approve"])
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=409)
    await _s().HUB.broadcast({"type": "changed"})
    return JSONResponse({"ok": True})



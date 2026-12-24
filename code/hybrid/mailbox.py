"""Live worker mailbox: agents write .qed requests into their turn folder and read answers
plus fresh Board mail from inbox.json during the same turn.

Layer 2 (hybrid): imports store/*, hybrid.review, hybrid.commands (strictly acyclic).
"""
from __future__ import annotations

import asyncio
from contextvars import ContextVar
import json
import os
from pathlib import Path
import re
import shlex
import sys
import tempfile
import time
import uuid

from shared import agent_runner
from shared import agent_workspace
from shared import board
from shared import decision_inbox
from shared import family_chair
from shared import flow_events
from hybrid import commands as cmd
from hybrid import review as review_mod
from shared import knowledge
from shared import lemma_bank
from shared import method_observations
from shared import private_review
from shared import prompt_text
from shared import qed_tool
from shared import research_projects
from shared import safe_stop
from shared import settings
from store import jobs as db
from shared import subprojects as sp

# Compact turns and retries keep everything from this marker on, so the current path survives both.
INBOX = "\nThe live inbox is "
LEADER = ContextVar("mailbox_leader", default=None)
ACTIVE = ContextVar("mailbox_active", default=False)
WORKING = (
    "loose_prover_", "key_prover", "detail_prover", "single_prover",
    "decomposer", "strategist", "literature_survey", "turn_", "investigation_", "hybrid_",
)
NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")
SENDS = {
    "thread", "start", "propose", "assume", "volunteer", "ask", "invite", "post", "reply",
    "ack", "note", "finding", "observe", "checkpoint", "python", "sql", "paper", "milestone",
}
RECORDS = {"finding", "checkpoint", "observe", "start"}
PROPOSAL = {
    "question": "claim", "context": "assumptions", "test": "test", "why": "why",
    "success": "success", "failure": "failure", "stop_if": "stop_if",
}

_TOOL_SCRIPT = str(Path(__file__).resolve())


def _model_runner():
    from shared import model_runner
    return model_runner


def covers(name):
    mr = _model_runner()
    return (
        not ACTIVE.get()
        and name.startswith(WORKING)
        and not name.endswith("_subagent")
        and bool(mr._board_handle_for_call(name))
    )


def attached(params):
    """Whether equip gives this call a mailbox; its prompt then teaches requests instead of fences."""
    mr = _model_runner()
    return bool(params.get("working_dir") and (LEADER.get() or mr.run_dir()) and covers(params.get("call_name") or ""))


def main():
    """Shell access to the same requests: qed_mailbox.py FOLDER verb [arguments] < body."""
    if len(sys.argv) < 3:
        raise SystemExit("Usage: qed_mailbox.py mailbox verb [arguments] < body")
    folder = Path(sys.argv[1])
    if not (folder / "open").is_file():
        raise SystemExit("This turn has ended.")
    name = uuid.uuid4().hex
    read_only = sys.argv[2] in cmd.READS | {"ack"} and sys.argv[2:4] != ["petri", "add"]
    body = "" if read_only or sys.stdin.isatty() else sys.stdin.read()
    path = folder / "requests" / (name + ".tmp")
    path.write_text(shlex.join(sys.argv[2:]) + "\n" + body, "utf8")
    path.replace(path.with_suffix(".qed"))
    start = time.monotonic()
    while True:
        try:
            ans = json.loads((folder / "inbox.json").read_text("utf8"))["answers"].get(name)
        except (OSError, ValueError, KeyError):
            ans = None
        if ans:
            print(json.dumps(ans, ensure_ascii=False))
            return
        if not (folder / "open").exists() or time.monotonic() - start > 60:
            raise SystemExit("Receipt unresolved. Check Board history before retrying.")
        time.sleep(0.1)


def equip(runner):
    """Give a working call its mailbox without changing the call's answer format."""
    start = []

    async def equipped(*args, **kwargs):
        mr = _model_runner()
        params = agent_runner.arguments(args, kwargs)
        name = params.get("call_name") or ""
        leader = LEADER.get()
        out = leader[0] if leader else mr.run_dir()
        if not attached(params) or len(args) > 4:
            return await runner(*args, **kwargs)
        role = mr._board_handle_for_call(name)
        target = board.address(name) or agent_runner.current_activity().get("address") or role
        seat = "pipeline/" + target
        if leader:
            db.write(
                out,
                "roster/" + db.key(seat),
                dict(
                    seat=seat,
                    address=target,
                    role=role,
                    identity=db.key(Path(out).name, seat),
                    question=leader[2]["data"]["question"],
                    last=leader[2]["id"],
                    created=leader[2]["created"],
                ),
            )
            row = dict(leader[2], role=role, target=target, seat=seat, guided=True)
        else:
            row = dict(id=name, number=0, data={}, role=role, target=target, seat=seat, guided=True)
        if not start:
            start.append(max((m["id"] for m in board.read_all(out)), default=0))
        return await call(out, params.get("config") or {}, row, params, runner, since=start[0])

    return equipped


async def check(out, cfg, row, params, verb, data, *, ask_fn=None):
    """A slow request. A Hybrid turn uses the institution's checks, a pipeline stage its private ones."""
    tracker = params.get("tracker")
    if verb == "verify" and (row.get("data") or {}).get("track"):
        data = {"track": row["data"]["track"], **data}
    if verb == "literature" or (not row.get("guided") and not (verb == "verify" and data.get("draft"))):
        loop_mod = sys.modules.get("hybrid.loop")
        if loop_mod is not None and hasattr(loop_mod, "private"):
            return await loop_mod.private(out, cfg, tracker, row["number"], verb, data)
        return await review_mod.private_check(
            out, cfg, tracker, row["number"], verb, data, ask_fn=ask_fn, assemble_fn=cmd.assemble
        )
    if verb == "ask":
        return await knowledge.consult(out, cfg, tracker, data["body"])
    if verb == "verify" and data.get("draft"):
        return await referee(out, cfg, params, data["draft"])
    if verb == "verify":
        if not settings.bank(cfg)["independent_verify"]:
            return dict(verdict="DISABLED")
        depends = [d.strip().upper() for d in data.get("depends", "").split(",") if d.strip()]
        return await private_review.consult(
            params, dict(statement=data.get("statement"), proof=data.get("proof"), depends=depends)
        )
    if verb == "adversarial":
        if not settings.research(cfg, out)["adversarial"]:
            raise ValueError("Adversarial review disabled.")
        return await private_review.challenge(params, data)
    if verb in ("decompose", "strategize"):
        return await private_review.plan(out, cfg, tracker, verb, data)
    raise ValueError(verb + " is available in Hybrid turns.")


def record(params, row, verb, data):
    """A guided pipeline stage's record, kept in the stage's workspace."""
    work, call_name, actor = params["working_dir"], params.get("call_name") or "", row["target"]
    route = agent_runner.current_activity().get("route") or ""
    fields = {k: v for k, v in data.items() if k not in ("args", "body")}
    if verb == "observe":
        method_observations.record(work, actor, data["body"], call_name)
    elif verb == "finding":
        if not all(fields.get(k) for k in ("claim", "conditions", "evidence", "next")):
            raise ValueError("A finding needs claim:, conditions:, evidence: and next:.")
        state = private_review.CURRENT_STATE.get()
        knowledge.save_note(work, actor, fields, state=state, address=actor, call=call_name, route=route)
        entry = knowledge.bank_entry(work, actor, fields, params.get("config") or {}, state)
        if entry:
            return dict(recorded=True, bank=entry["id"], status=entry["status"])
    elif verb == "checkpoint":
        if not all(fields.get(k) for k in ("established", "obstruction", "next")):
            raise ValueError("A checkpoint needs established:, obstruction: and next:.")
        research_projects.collect(work, actor, "```qed-checkpoint\n" + json.dumps(fields) + "\n```", route)
    elif data["args"] == ["investigation"]:
        missing = [k for k in PROPOSAL if not fields.get(k)]
        if missing:
            raise ValueError("start investigation needs " + ", ".join(k + ":" for k in missing) + ".")
        from store import questions as question_queue
        entry = question_queue.add(
            work,
            actor,
            fields["question"],
            why=fields.get("test", ""),
            conditions=fields.get("failure", ""),
            source=call_name or "proposal",
        )
        return dict(id=entry["id"], state="proposed")
    elif data["args"] == ["project"]:
        return dict(id=research_projects.propose(work, actor, fields, route)["id"], state="proposed")
    else:
        raise ValueError("Use start investigation or start project.")
    return "Recorded"


async def live_check(out, cfg, row, params, verb, data, name):
    """Transfer a checkpointed Hybrid verification to the normal durable queue."""
    can_defer = verb == "verify" and not row.get("guided") and not data.get("draft")
    token = safe_stop.defer_mailbox_verify.set(can_defer)
    try:
        known = {c["id"] for c in lemma_bank.load(str(out)) if c["status"] == "verified"} if can_defer else set()
        result = await check(out, cfg, row, params, verb, data)
        # The Bank names the referee as author. Only the turn knows who proved the claim.
        if can_defer and result.get("verdict") == "VERIFIED" and result.get("bank_id") and result["bank_id"] not in known:
            row.setdefault("banked", []).append(result["bank_id"])
        return result
    except safe_stop.SafeStop:
        if not can_defer:
            raise
        source = "mailbox-verify/" + db.key(
            row["id"], params.get("call_name"), len(row.get("conversation", [])), name, data
        )
        job = db.enqueue(out, source, verb, row["target"], dict(data, mailbox_key=name, track=(row.get("data") or {}).get("track")), rank=1)
        return dict(
            state=job["state"],
            execution=job["id"],
            notice="Verification queued for separate delivery on the Board. Finish independently without waiting or resubmitting.",
        )
    finally:
        safe_stop.defer_mailbox_verify.reset(token)


async def answer(out, cfg, row, params, text, name, slow, *, ask_fn=None):
    from hybrid import actions

    verb, data = cmd.parse(text)
    if row.get("role") == "strategist" and verb == "verify" and not row.get("guided"):
        raise ValueError("Explorers verify individual lemmas. Use submit for a complete proof or start investigation.")
    if row.get("role") == "immune" and verb == "verify" and not data.get("against"):
        raise ValueError("Self-tolerance: only Blind Referees certify lemmas. Use verify L5 --against L9 for two verified results that conflict, or antibody challenge L7 for a counterexample to an assumed statement.")
    if row.get("role") == "methodologist" and verb not in cmd.READS | {"reply", "ack", "post", "listen", "unlisten"}:
        raise ValueError("The Methodologist advises colleagues. Use a reply or post.")
    if row.get("watch") == "methodologist" and verb not in cmd.READS | {"listen", "unlisten"}:
        raise ValueError("Only read-only lookups during an efficiency review.")
    teacher = row.get("guided") and verb == "ask" and [a.lstrip("@") for a in data["args"]] == ["teacher"]
    if verb in cmd.PRIVATE or teacher:
        slow[name] = asyncio.create_task(live_check(out, cfg, row, params, verb, data, name))
        return dict(state="running")
    if verb == "milestone":
        if not data["body"].strip():
            raise ValueError("milestone needs a short note.")
        qed_tool.record_milestone(out, "checkpoint", data["body"].strip(), branch=model_runner_branch())
        board.post(out, row["target"], data["body"].strip(), type="event", parse_mentions=False)
        return dict(result="Recorded")
    if row.get("guided") and verb in RECORDS and not (verb == "start" and data["args"] == ["project"]):
        return dict(result=record(params, row, verb, data))
    if (
        verb not in cmd.READS | cmd.network.ACTIONS | SENDS
        or data.get("wait")
        or (verb == "checkpoint" and data["args"])
    ):
        raise ValueError("Use a fenced command at the end of this turn.")
    if row.get("guided") and verb in ("python", "sql"):
        return dict(result=await asyncio.to_thread(agent_workspace.compute, params["working_dir"], verb, data["body"]))
    if row.get("guided") and verb == "help" and data["args"][:1] and data["args"][0] not in cmd.VERBS:
        return dict(
            result=agent_workspace.help_text(params["working_dir"], database(params, cfg), False, data["args"][0], cfg)
        )
    turn = len(row.get("conversation", []))
    if row.get("guided"):
        source = row["id"] + "/stage/" + db.key(params.get("call_name"), row["target"], name)
    else:
        source = row["id"] + "/" + name if not turn else row["id"] + "/mail/" + str(turn) + "/" + name
    result, _ = await actions.execute(out, cfg, row, verb, data, source)
    return dict(result=result)


async def call(out, cfg, row, params, runner, since=None, *, ask_fn=None):
    if knowledge.independent(out):
        return await runner(**params)
    mr = _model_runner()
    chair = row["role"] == "strategist" and not row.get("guided")
    n = row["number"]
    run = mr.run_id(out)
    if chair and run:
        decision_inbox.start(out, n, run)
    active = ACTIVE.set(True)
    with tempfile.TemporaryDirectory(
        prefix="qed-turn-", dir=params.get("working_dir") or out, ignore_cleanup_errors=True
    ) as scratch:
        path = Path(scratch).resolve()
        (path / "requests").mkdir()
        (path / "open").touch()
        mailbox_dir = path.as_posix()
        if since is None:
            since = max((m["id"] for m in board.read_all(out)), default=0)
        params["prompt"] += "\n" + prompt_text.load("hybrid/network#inbox")
        params["prompt"] += INBOX + f"`{mailbox_dir}/inbox.json`. " + prompt_text.load(
            "hybrid/help#guided" if row.get("guided") else "hybrid/help#live",
            python=sys.executable,
            tool=_TOOL_SCRIPT,
            mailbox=mailbox_dir,
            database=database(params, cfg),
        )
        provider = str((params.get("agent_role_cfg") or {}).get("provider", "")).lower()
        if provider == "codex" and os.name == "nt":
            script = Path(__file__).with_name("qed.ps1").read_text("utf8")
            (path / "qed.ps1").write_text(script.replace("<<mailbox>>", mailbox_dir.replace("'", "''")), "utf8")
            params["prompt"] += "\n" + prompt_text.load("hybrid/help#powershell", mailbox=mailbox_dir)
        elif provider in ("codex", "gemini"):
            params["prompt"] += "\n" + prompt_text.load(
                "hybrid/help#shell", python=sys.executable, tool=_TOOL_SCRIPT, mailbox=mailbox_dir
            )
        answers, slow, asked = {}, {}, {}
        task = asyncio.create_task(runner(**params))

        def publish(previous):
            inbox = cmd.mailbox(out, row, since=since)
            if chair and run:
                inbox["new"] += decision_inbox.view(out, n).get("messages", [])
            state = db.read(out, "jobs/" + row["id"])
            notice = state.get("yield")
            if db.read(out, "closure"):
                notice = "Save progress and finish. The theorem was accepted."
            context = dict(
                **inbox, answers=dict(answers), checkpoint=notice, interventions=state.get("interventions", [])
            )
            if context != previous:
                sp.write(
                    path / "inbox.json",
                    json.loads(family_chair.without_meters(json.dumps(
                        {**context, **{k: [cmd.signed(m) for m in inbox[k]] for k in ("mail", "new")}}, ensure_ascii=False, default=str))),
                )
                for m in inbox["mail"] + inbox["new"]:
                    if m.get("id") and row["target"] in m.get("to", []):
                        db.advance(out, db.receipt(m["id"], row["target"]), "delivered")
            return context

        try:
            previous = None
            while True:
                final_scan = task.done()
                if final_scan and (task.cancelled() or task.exception()):
                    break
                for request in (path / "requests").glob("*.qed"):
                    key = request.stem
                    if key in answers or request.is_symlink() or not NAME.fullmatch(key):
                        continue
                    try:
                        text = request.read_text("utf-8-sig")  # Windows PowerShell marks its UTF-8 files
                        asked[key] = text
                        flow_events.command(out, row["target"], text, "requested", params.get("call_name", ""))
                        answers[key] = await answer(out, cfg, row, params, text, key, slow, ask_fn=ask_fn)
                    except (ValueError, TypeError, IndexError, KeyError, OSError) as exc:
                        answers[key] = dict(error=str(exc))
                    if key in asked and key in answers and key not in slow:
                        flow_events.command(
                            out,
                            row["target"],
                            asked[key],
                            "failed" if "error" in answers[key] else "processed",
                            params.get("call_name", ""),
                        )
                if final_scan:
                    break
                for key, job in list(slow.items()):
                    if job.done():
                        del slow[key]
                        answers[key] = outcome(job)
                        flow_events.command(
                            out,
                            row["target"],
                            asked[key],
                            "failed" if "error" in answers[key] else "processed",
                            params.get("call_name", ""),
                        )
                previous = publish(previous)
                await asyncio.wait([task], timeout=0.65)
            for key, job in slow.items():
                await asyncio.wait([job])
                flow_events.command(
                    out,
                    row["target"],
                    asked[key],
                    "failed" if "error" in outcome(job) else "processed",
                    params.get("call_name", ""),
                )
                board.post(
                    out,
                    "orchestrator",
                    f"Answer to your request {key}:\n" + ("" if job.cancelled() or job.exception() else asked[key] + "\n")
                    + json.dumps(outcome(job), ensure_ascii=False, default=str),
                    to=[row["target"]],
                    parse_mentions=False,
                    context=dict(
                        mailbox=key,
                        late=True,
                        chair_dispatch=db.key(
                            row["id"], params.get("call_name"), len(row.get("conversation", [])), key, asked[key]
                        ),
                    ),
                )
            return task.result()
        finally:
            ACTIVE.reset(active)
            if chair and run:
                decision_inbox.finish(out, n)
            (path / "open").unlink(missing_ok=True)
            for job in slow.values():
                job.cancel()
            await asyncio.gather(task, *slow.values(), return_exceptions=True)


def model_runner_branch():
    return _model_runner().branch() or "main"


async def referee(out, cfg, params, draft):
    """verify --draft FILE: the fresh-context referee on a draft inside the caller's workspace."""
    work = Path(params["working_dir"]).resolve()
    path = (work / draft).resolve()
    if not path.is_relative_to(work) or not path.is_file():
        raise ValueError("verify --draft needs a file inside your workspace.")
    return await qed_tool.referee(out, str(path), cfg, branch=model_runner_branch())


def database(params, cfg):
    return Path(qed_tool.db_path(params.get("working_dir") or ".", settings.harness_mode(cfg))).as_posix()


def outcome(job):
    if job.cancelled():
        return dict(error="Cancelled.")
    if job.exception():
        if isinstance(job.exception(), _model_runner().UsageLimitError):
            raise job.exception()
        if isinstance(job.exception(), _model_runner().ModelRunnerError) and job.exception().policy_refusal:
            return dict(error="Provider declined this request. Review your original task for compliance. "
                              "Write a new self-contained request only if appropriate. No verdict was issued.")
        if isinstance(job.exception(), safe_stop.SafeStop):
            return dict(error="Review deferred at the checkpoint. No verdict was issued.")
        return dict(error=str(job.exception()))
    return dict(result=job.result())


if __name__ == "__main__":
    _code_dir = str(Path(__file__).resolve().parents[1])
    if _code_dir not in sys.path:
        sys.path.insert(0, _code_dir)
    main()

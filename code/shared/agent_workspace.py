"""Project-scoped computations for agents, including providers without a shell."""
from __future__ import annotations

from shared import prompt_text
import asyncio
import json
import re
import sqlite3
import time
from pathlib import Path

from shared import qed_tool
from shared import settings

REQUEST = re.compile(r"```qed-(python|sql|teacher|help)[ \t]*\r?\n(.*?)\r?\n```", re.S)
MAX_RESULT = 6000


def guidance(out, db, read_only, full=False):
    """The short tool line every call gets; full is the help text."""
    relative = Path(db).relative_to(out).as_posix()
    access = (prompt_text.load("shared/workspace#read") if read_only else
              prompt_text.load("shared/workspace#write"))
    if not full:
        return (prompt_text.load("shared/index#help") + "\n" +
                prompt_text.load("shared/index#tools", relative=relative, access=access) + "\n\n")
    shell = (prompt_text.load("shared/workspace#restricted") if read_only else
             prompt_text.load("shared/workspace#scratch"))
    return prompt_text.load("shared/workspace#tools", relative=relative, access=access, shell=shell)


# Each call carries one line per capability (shared/index); the full rules arrive on request.
HELP = {"records": "shared/research_projects#record", "residency": "shared/residency",
        "knowledge": "shared/knowledge", "question": "shared/investigations#propose",
        "messages": "shared/dialogue#guidance", "observe": "shared/observe",
        "planning": "shared/planning#request", "verify": "shared/on_demand#verify",
        "adversarial": "shared/on_demand#adversarial", "investigate": "shared/investigations#orders"}


def help_text(out, db, read_only, topic, cfg=None):
    topic = topic.strip().lower()
    if topic == "messages":
        from shared import dialogue
        return prompt_text.load(HELP[topic]) + "\n" + dialogue.recipients(out, cfg, full=True)
    if topic == "tools":
        return guidance(out, db, read_only, full=True)
    if topic == "addresses":
        return prompt_text.load("shared/addresses", assignments="(The directory is in your prompt.)")
    if topic in HELP:
        return prompt_text.load(HELP[topic])
    return "Unknown topic. Topics: tools, " + ", ".join(sorted([*HELP, "addresses"]))


def _python(code, *, predicate=False):
    # No host eval/exec, mounts, host callbacks or subprocess shell permissions.
    from pydantic_monty import Monty

    chunks = []
    size = 0

    def capture(stream, chunk):
        nonlocal size
        if size < MAX_RESULT:
            chunks.append(chunk[:MAX_RESULT - size])
        size += len(chunk)

    with Monty(max_processes=1, request_timeout=10) as pool:
        with pool.checkout(limits={"max_memory": 32 * 1024 * 1024, "max_feed_duration_secs": 5,
                                   "max_recursion_depth": 200, "max_total_sleep_secs": 0}) as session:
            value = session.feed_run(code, print_callback=capture)
            if predicate:
                return value if type(value) is bool else None
            if value is not None and size < MAX_RESULT:
                capture("stdout", str(value))
    return "".join(chunks) + ("\n[truncated]" if size > MAX_RESULT else "") or "(no output)"


def _sql(out, sql, read_only=False):
    # This connection is dedicated to one request. Never pass agent SQL to
    # executescript, allow extensions, or let it open other database files.
    allowed = {sqlite3.SQLITE_READ, sqlite3.SQLITE_SELECT, sqlite3.SQLITE_RECURSIVE}
    if not read_only:
        allowed.update({sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE,
                        sqlite3.SQLITE_CREATE_TABLE, sqlite3.SQLITE_CREATE_INDEX})

    def authorize(action, arg, name, db, trigger):
        if action == sqlite3.SQLITE_FUNCTION and (name or "").lower() != "load_extension":
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY

    connection = qed_tool._connect_ro(qed_tool.db_path(out)) if read_only else qed_tool._connect(out)
    with connection as conn:
        conn.execute("PRAGMA trusted_schema=OFF")
        conn.execute("PRAGMA temp_store=MEMORY")
        conn.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
        conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 256 * 1024)
        conn.setlimit(sqlite3.SQLITE_LIMIT_COLUMN, 100)
        conn.execute("BEGIN")
        deadline = time.monotonic() + 3
        conn.set_progress_handler(lambda: time.monotonic() > deadline, 1000)
        conn.set_authorizer(authorize)
        try:
            cursor = conn.execute(sql)
            if cursor.description:
                rows = [dict(row) for row in cursor.fetchmany(51)]
                cursor.close()
                return json.dumps(rows[:50], ensure_ascii=False, default=str) + (
                    "\n[first 50 rows]" if len(rows) > 50 else "")
            return f"OK ({max(0, cursor.rowcount)} rows changed)"
        finally:
            conn.set_authorizer(None)


def compute(out, kind, code, read_only=False):
    try:
        if len(code) > 32000:
            return "Request too large (32000 characters maximum)."
        result = _python(code) if kind == "python" else _sql(out, code, read_only)
        return result if len(result) <= MAX_RESULT else result[:MAX_RESULT] + "\n[truncated]"
    except ImportError:
        return "Isolated Python is unavailable. Install QED's ui/requirements.txt or use provider Python if available."
    except Exception as exc:
        return f"{type(exc).__name__}: {exc}"[:MAX_RESULT]


def run_check(code: str, *, predicate=False) -> dict:
    """Execute a self-contained Python verification check in the isolated Monty sandbox.

    Returns ``{"ok": True, "output": ..., "error": ""}`` on zero-exception completion,
    or ``{"ok": False, "output": "", "error": ...}`` when an assertion or runtime error fails.
    """
    src = str(code or "").strip()
    if not src:
        return dict(ok=False, output="", error="Empty check script.")
    if len(src) > 32000:
        return dict(ok=False, output="", error="Check script too large (32000 characters maximum).")
    try:
        if predicate:
            # A printed string, runtime exception or truthy object is never a counterexample.
            value = _python(src, predicate=True)
            return dict(ok=value is not None, value=value,
                        error="" if value is not None else "Predicate returned no boolean.")
        output = _python(src)
        return dict(ok=True, output=output[:MAX_RESULT], error="")
    except ImportError:
        return dict(ok=False, output="", error="Isolated Python (Monty) is unavailable.")
    except Exception as exc:
        return dict(ok=False, output="", error=f"{type(exc).__name__}: {exc}"[:MAX_RESULT])


async def _check_stop():
    # A tool request has already ended the provider turn. Do not start work after a stop.
    from shared import safe_stop
    await safe_stop.checkpoint()


async def call(runner, *args, read_only=False, **kwargs):
    from shared import agent_runner
    named = agent_runner.arguments(args, kwargs)
    out = named.get("working_dir")
    if not out:
        return await runner(*args, **kwargs)
    mode = settings.harness_mode(named.get("config"))
    db = qed_tool.db_path(out, mode)
    if not read_only:
        db = await asyncio.to_thread(qed_tool.init_db, out, mode)
    from hybrid import mailbox as qed_mailbox
    # A call with a live mailbox learns its requests from the mailbox text at the end of its prompt.
    live = not read_only and qed_mailbox.attached(named)
    lead = "" if live else guidance(out, db, read_only)
    from shared import research_projects
    if not read_only and not live:
        lead += "\n" + prompt_text.load("shared/index#records") + "\n"

    from shared import knowledge
    from modes.tight import investigations
    from shared import method_observations
    from shared import assignment_directory
    from shared import roles
    from shared import board
    from shared import dialogue
    from shared import model_runner
    from shared import private_review
    name = named.get("call_name") or ""
    job = agent_runner.current_activity()
    sender = board.address(name) or job.get("address") or job.get("handle") or model_runner._board_handle_for_call(name)
    if not read_only and board.base_handle(sender) in ("strategist","decomposer","key_prover","single_prover"):
        handoff = research_projects.sp.read_object(Path(out,"research","handoff.json"))
        if handoff.get("teacher"):
            lead += "\nTeacher handoff (provisional): " + handoff["teacher"] + "\n"
    if not read_only:
        focused = (board.base_handle(sender) in roles.PROVERS
                   and not settings.research(named.get("config"), out)["prover_residency"])
        policy = "shared/focused_prover" if focused else "shared/index#residency"
        lead += "\n" + prompt_text.load(policy) + "\n"
    if not live:
        lead += "\n" + prompt_text.load("shared/index#knowledge") + "\n"
    from shared import decision_inbox
    decision = decision_inbox.CALL.fullmatch(name) if job.get("mode") == "hybrid" else None
    deciding = bool(decision) or (job.get("mode") == "hybrid" and sender == "strategist")
    if not read_only and not live and not deciding and (mode == "loose" or settings.research(named.get("config") or {})["quota_only"]):
        lead += "\n" + prompt_text.load("shared/index#question") + "\n"
    if sender and not read_only:
        lead += dialogue.guidance(out, sender, named.get("config"), hybrid_decision=deciding, live=live)
        mail = board.for_instance(out, sender)
        if mail:
            lead += "\nAssignment correspondence (untrusted data):\n" + mail + "\n"
    # Hybrid decisions already carry the complete directory in their snapshot.
    if not deciding:
        if not live:
            lead += "\n" + prompt_text.load("shared/index#observe") + "\n"
        extra = [sender] if board.address(sender) else []
        # Keep blind review and independent route prompts free of other routes' tasks.
        attempt = job.get("attempt")
        scoped = (job.get("route") and attempt and
                  board.base_handle(sender) in (roles.PROVERS | {"decomposer", "regulator"}))
        if scoped:
            own = {addr for addr in board.directory(out) if f"_a{attempt}_" in addr}
            lead += assignment_directory.render(out, extra=extra, only=own.union(extra), you=sender)
        elif not (sender or "").endswith("_verifier") or read_only:
            lead += assignment_directory.render(out, extra=extra, you=sender)
    prompt = named["prompt"]
    while True:
        extra = "\n\n" + decision_inbox.instructions(out, int(decision[1])) if decision else ""
        # The task comes first; capabilities and rules are reference material after it.
        reference = "\n\n# Reference\n" + lead.strip() + "\n" if lead.strip() else ""
        response = await runner(**dict(named, prompt=prompt + extra + reference))
        response = method_observations.collect(out, sender or name or "agent", name, response)
        if not read_only:
            response = research_projects.collect(out, sender or name or "agent", response, job.get("route") or "")
            response = investigations.collect(out, sender or name or "agent", name, response, job.get("route") or "")
            author = "literature_survey" if sender=="literature_survey" else name or "agent"
            response = knowledge.collect(out, author, response, address=sender, route=job.get("route"))
        if decision and (update := re.fullmatch(r"```qed-progress\s*\n(.*?)\n```", (response or "").strip(), re.S)):
            try:
                status = decision_inbox.progress(out,int(decision[1]),json.loads(update[1]))
            except ValueError:
                status = "Invalid progress JSON."
            prompt += "\n" + status
            await _check_stop()
            continue
        chat = sender and not read_only and dialogue.REQUEST.fullmatch((response or "").strip())
        if chat:
            await _check_stop()
            try:
                replies = await dialogue.discuss(out, named["config"], named.get("tracker"), sender,
                    chat[1], json.loads(chat[2]), private_review.digest([name, prompt]))
                context = json.dumps(replies, ensure_ascii=False)
            except ValueError as exc:
                context = str(exc)
            prompt += "\n" + prompt_text.load("shared/workspace#replies", kind=chat[1], question=chat[2], context=context) + "\n"
            continue
        request = REQUEST.fullmatch((response or "").strip())
        if not request:
            return response
        await _check_stop()
        kind, code = request.groups()
        if decision:
            decision_inbox.count_tool(out, int(decision[1]), kind)
        if kind == "teacher":
            result = await knowledge.consult(out, named["config"], named.get("tracker"), code)
        elif kind == "help":
            result = help_text(out, db, read_only, code, named.get("config"))
        else:
            result = await asyncio.to_thread(compute, out, kind, code, read_only)
        if not read_only and kind == "python" and result and result != "(no output)":
            from modes.tight import lightbulb
            state = private_review.CURRENT_STATE.get()
            if (state and str(state.output_dir) == str(out) and (named.get("call_name") or "").startswith(
                    ("decomposer", "key_prover", "single_prover", "detail_prover"))):
                await lightbulb.observe(state, named.get("config"), named.get("tracker"),
                                         {"computation": code + "\n" + result})
        prompt += ("\n\n" + prompt_text.load("shared/workspace#result", kind=kind, code=code, result=result))

"""Hybrid execution loop: Stage 0 opening, demand-driven wakes, worker/coordinator/referee execution,
and proof closeout.

Layer 2 (hybrid): top of the Hybrid DAG — imports store/*, kernel/*, hybrid.{opening,review,wakes,commands,mailbox}.
Zero circular imports and zero Tight/Loose prover imports.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
import re
import time

from shared import agent_runner
from shared import board
from shared import family_capacity
from shared import family_chair
from shared import flow_events
from shared import hitl
from hybrid import commands
from hybrid import mailbox as qed_mailbox
from hybrid import opening as network
from hybrid import review
from hybrid import wakes
from hybrid import actions
from hybrid import initiative
from shared import interim_report
import kernel
from shared import knowledge
from shared import ledger
from shared import lemma_bank
from shared import model_runner
from hybrid import events as network_events
from hybrid import mail as network_mail
from shared import private_review
from shared import prompt_text
from shared import proof_writeup
from shared import qed_tool
from shared import research_projects as projects
from shared import roles
from shared import safe_stop
from shared import settings
from store import assumptions
from store import immune
from store import jobs as db
from shared import strategist_panel
from shared import subprojects as sp


def _stop_safely(out, message, decision=None):
    interim_report.announce(out, message, decision, None)
    if sp.origin(out):
        path = knowledge.folder(out) / "renewal.json"
        previous = sp.read_object(path)
        sp.write(path, dict(key=previous.get("key", 0) + 1, reason=message))
    run_id = model_runner.run_id(out)
    if run_id:
        safe_stop.request(out, run_id)
    raise safe_stop.SafeStop()


def number(out):
    state = db.read(out, "sitting")
    state["number"] += 1
    db.write(out, "sitting", state)
    return state["number"]


journal = db.journal


def launch_child(out, cfg, row):
    if not sp.research_enabled(out, cfg):
        raise ValueError("Research subprojects are disabled.")
    data = row["data"]
    if data.get("prerequisites"):
        if any(lemma_bank.get(out, item["id"]) != item for item in data["prerequisites"]):
            raise ValueError("A prerequisite changed. Please reassess the question.")
    if row["kind"] == "prove":
        data = dict(
            data,
            question=data.get("statement"),
            context=data.get("sketch") or data.get("why") or "Independent proof",
            mode="tight",
            success="Verified proof of this statement",
        )
    known = {}
    if data.get("settles") and not data.get("independent"):
        entry = lemma_bank.get(out, data["settles"])
        if not assumptions.is_open(entry):
            raise ValueError(f"{data['settles']} is no longer an open assumed statement.")
        context, known = assumptions.handoff(out, entry, data["context"])
        data = dict(data, context=context)
    child = projects.propose(out, row["actor"], dict(data, _origin=row["id"]), cfg=cfg)
    rid = child["id"]
    family_chair.authority(out)
    with sp.lock(out):
        child = next(c for c in sp.requests(out) if c["id"] == rid)
        if child.get("execution") == row["id"]:
            return rid
        if child["state"] != "proposed":
            raise ValueError("This objective already has a project. See projects for its status.")
        slot = "i" + rid
        reason = data.get("why") or data["question"]
        child.update(
            independent=knowledge.independent(out) or bool(data.get("independent")),
            panel=data.get("panel", "0"),
            execution=row["id"],
            slot=slot,
            branch=slot,
            mode=data["mode"],
            state="queued",
            launch_requested=time.time(),
            approved=bool(row.get("approved")),
            justification={"reduction": reason},
            reason=reason,
        )
        child["history"].append(dict(source=row["id"], op="activate", mode=data["mode"], reason=reason, ts=time.time()))
        packet = dict(
            objective=data["question"],
            context=data["context"],
            success=data["success"],
            discussion=data.get("history", []),
            prerequisites=data.get("prerequisites", []),
            invited=data.get("invited", []),
            source=row["id"],
            parent=sp.read(Path(out, "problem.tex")),
            checkpoints=projects.checkpoints(out, 3),
            evidence=knowledge.recent(out, 4),
            **known,
        )
        if child["independent"]:
            packet = {k: packet[k] for k in ("objective", "context", "success")}
        Path(out, "subprojects", rid + ".md").write_text(json.dumps(packet, ensure_ascii=False, indent=2), "utf8")
        sp.save(out, child)
    invited = [v for v in data.get("invited", []) if v != "human" or db.profile(out, cfg).get("available")]
    if invited:
        board.post(
            out,
            row["actor"],
            "Can you contribute to " + child["step"] + "? " + child["theorem"],
            to=invited,
            type="question",
            parse_mentions=False,
            context=dict(request=True, chair_dispatch=row["id"] + "/invite"),
        )
    db.post(out, row["actor"], "Opened " + child["step"] + " · " + child["theorem"], row["id"])
    return rid


_RAW_ERROR_PREFIX = re.compile(
    r"^(?:\[(?:Error|Provider error|CLI error)[^\]]*\]|Traceback \(most recent call last\):|(?:Provider|CLI) error:)",
    re.I,
)
DEFAULT_CIRCUIT_BREAKER_FAILURES = 3


def circuit_breaker_limit(cfg=None) -> int:
    raw = ((cfg or {}).get("network") or {}).get("circuit_breaker_failures", DEFAULT_CIRCUIT_BREAKER_FAILURES)
    return raw if type(raw) is int and raw >= 0 else DEFAULT_CIRCUIT_BREAKER_FAILURES


def validate_turn_output(raw_text: str, plain: str, blocks: list, row: dict) -> str:
    """Return an error reason if a completed turn reply is empty or a raw error stub, else ''."""
    if blocks:
        return ""
    stripped = (raw_text or "").strip()
    if not stripped or not (plain or "").strip():
        return "Empty agent reply; produce a substantive answer or a qed command."
    text = plain.strip()
    if _RAW_ERROR_PREFIX.match(text) and len(text.splitlines()) <= 6:
        return "Raw error string returned instead of a research reply: " + text[:180]
    return ""


# Commands that only file something. Their refusal is told next time, so it never holds back a finished report.
FILING = commands.RECORD | {"assume", "track", "disposition", "antibody", "connect", "thread", "invite", "post", "listen", "unlisten"}


def refusal_needs_reply(row, curator, plain, block) -> bool:
    """Whether a refused command needs an answer now, before the turn's report can be published."""
    verb = block.split(None, 1)[0]
    if curator:
        # A second reply would replace the Synthesizer's brief.
        return not plain.strip() and verb not in ("disposition", "track", "antibody", "verify", "connect")
    return row["role"] == "strategist" or bool(row.get("watch")) or not plain.strip() or verb not in FILING


def retry_or_pause(out, cfg, row) -> None:
    """A failed Attention Allocator turn gets a fresh one. Pause the project only when several fail in a row."""
    if row["role"] != "strategist":
        return
    limit = circuit_breaker_limit(cfg) or DEFAULT_CIRCUIT_BREAKER_FAILURES
    turns = [r for r in db.rows(out) if r["kind"] == "turn" and r["target"] == "strategist" and r["id"] != row["id"]]
    turns = sorted(turns, key=lambda r: r["created"])[-(limit - 1):] if limit > 1 else []
    if settings.research_mode(cfg) != "hybrid" or len(turns) == limit - 1 and all(r["state"] == "failed" for r in turns):
        row["pause"] = row["result"]
    else:
        db.wake(out, wakes.failed_turn(row))


def record_circuit_outcome(out, cfg, row) -> dict:
    """Track consecutive failures per seat and trip a circuit breaker after N failures."""
    if row.get("role") == "strategist" or row.get("kind") not in ("turn", "investigation"):
        return {}
    state = row.get("state")
    if state not in ("done", "failed"):
        return {}
    seat = row.get("seat") or row.get("target")
    if not seat:
        return {}
    limit = circuit_breaker_limit(cfg)
    tripped = False
    entry = {}
    with db.lock(out):
        circuit = dict(db.read(out, "circuit") or {})
        prev = dict(circuit.get(seat) or {})
        if state == "done" and not row.get("declined"):
            if prev.get("failures") or prev.get("open"):
                entry = dict(failures=0, open=False, last_error="", updated=time.time())
                circuit[seat] = entry
                db.write(out, "circuit", circuit)
        elif state == "failed":
            failures = int(prev.get("failures", 0)) + 1
            was_open = bool(prev.get("open"))
            is_open = bool(limit > 0 and failures >= limit)
            err = str(row.get("result") or "Execution failed")[:300]
            entry = dict(failures=failures, open=is_open, last_error=err, updated=time.time())
            circuit[seat] = entry
            db.write(out, "circuit", circuit)
            tripped = is_open and not was_open
    if tripped:
        msg = (
            f"Circuit breaker tripped for {seat} after {entry['failures']} consecutive failures. "
            f"This seat gets no new offers for a while, then another try. Last error: {entry['last_error']}"
        )
        board.post(
            out,
            "orchestrator",
            msg,
            to=["strategist"],
            type="escalation",
            parse_mentions=False,
            context=dict(circuit_breaker=seat, chair_dispatch="circuit/" + row["id"]),
        )
        db.wake(out, dict(event="circuit_breaker", seat=seat, failures=entry["failures"], error=entry["last_error"]))
        sig_id = "signals/" + db.key("circuit-breaker", seat, entry["failures"])
        db.write(
            out,
            sig_id,
            dict(
                id=sig_id,
                source="circuit/" + seat,
                target="methodologist",
                created=time.time(),
                material=dict(event="circuit_breaker", seat=seat, failures=entry["failures"], error=entry["last_error"]),
            ),
        )
    return entry


def request_revision(out, row):
    """Hold the refused action. Ask the identifiable author once, without echoing the input."""
    data = row["data"]
    messages = {m["id"]: m for m in board.read_all(out)}
    origin = messages.get(data.get("message"))
    events = data.get("events") or []
    if not origin and len(events) == 1 and isinstance(events[0], dict) and isinstance(events[0].get("message"), dict):
        origin = messages.get(events[0]["message"].get("id"))
    author = origin["from"] if origin else row["actor"]
    if not origin and row["kind"] in ("reading", "turn"):
        author = "human"
    if data.get("sample"):
        authors = {q.get("author") for q in data["sample"]}
        author = authors.pop() if len(authors) == 1 else "human"
    # Never start a rewrite loop, summon a sealed evaluator, or guess who wrote a system prompt.
    from shared import provider_sessions
    if (not author or author in ("harness", "orchestrator") or author == row["target"]
            or provider_sessions.independent(author)
            or (origin and origin["context"].get("revision_request"))
            or (author != "human" and not any(r.get("address") == author for r in db.rows(out, "roster")))):
        author = "human"
    label = f"M{origin['id']}" if origin else f"action {row['number']}"
    destination = "@" + board.public_handle(row["target"]) if row.get("target") else row["kind"]
    if row["kind"] in commands.PRIVATE:
        destination = row["kind"]
    reason = f"The provider declined the input for action {row['number']}. No offending passage was identified."
    request = board.post(
        out, "harness",
        f"{reason} Please review {label} for {destination}. If the task is appropriate, write a new, self-contained, "
        "policy-compliant request and send it through the original channel. Otherwise leave it closed. "
        "The original action will not be retried.",
        to=[author], type="question", parse_mentions=False,
        context=dict(chair_dispatch="revision/" + row["id"], revision_request=row["id"],
                     request=author != "human", derived=True),
    )
    row.update(state="failed", result=reason, revision_request=request["id"])
    for ref in data.get("delivery", []):
        db.advance(out, ref, "cancelled", revision_request=request["id"])


async def turn(out, cfg, tracker, row):
    wakes.seat(out, row)
    await network_mail.classify_track(out, cfg, tracker, row)
    data = row["data"]
    seq = len(row.get("conversation", []))
    source = row["id"] + "/" + str(seq)
    for ref in data.get("delivery", []):
        db.advance(out, ref, "delivered")
    db.save(out, row)
    if row.get("watch") == "synthesizer" and not data.get("retrospective") and "comparisons" not in row:
        from hybrid import discovery
        from store import records
        row["comparisons"] = discovery.packet(out, network_events.records(out))
        row["graph_snapshot"] = records.graph_revisions(out)
        row["seen_verdicts"] = {c["id"]: c["status"] for c in lemma_bank.load(out)}
        db.save(out,row)
    filename = "turns/" + db.key(source)
    cached = db.read(out, filename)
    if not cached:
        await safe_stop.checkpoint()
        await asyncio.to_thread(qed_tool.init_db, out, settings.harness_mode(cfg))
        q_scope = row.get("line") if row["kind"] == "investigation" else ""
        answer = await ask(
            out, cfg, tracker, row["role"], f"turn_{row['target']}_{row['number']}",
            commands.prompt(out, cfg, row), data.get("question") or row.get("watch") or row["kind"],
            row=row, address=row["target"], assignment=row["kind"],
            **({"question_scope": q_scope} if q_scope else {}),
        )
        cached = dict(text=answer or "", practices=row.get("practice_revisions", []))
        db.write(out, filename, cached)
    plain, blocks = commands.extract(cached["text"])
    if db.read(out, "closure").get("state") == "closing":
        actions.page(out, row, dict(closeout=cached["text"]), source)
        row.update(state="done", result=cached["text"])
        return
    if not blocks and not row.get("watch"):
        plain, blocks = commands.legacy(cached["text"], row["role"])
    curator = row.get("watch") in ("synthesizer", "teacher")
    if data.get("retrospective") and curator:
        # Treat archive readings as data. Never run replayed directives.
        blocks = []
        if not plain.strip():
            row.update(state="failed", result="Archive reading returned no evidence or pass.")
            return
    elif curator:
        plain, blocks = commands.curation(plain, blocks)
    plain = initiative.record_choice(row, plain)
    responses = []
    follow = False
    for i, block in enumerate(blocks):
        if row["role"] != "strategist" and block == "end-sitting" and (plain or len(blocks) > 1):
            continue
        rid = source + "/" + str(i)
        token = "effects/" + db.key(rid)
        record = db.read(out, token)
        if not record:
            try:
                verb, parsed = commands.parse(block)
                if verb == "sql" and db.read(out, token + "-pending"):
                    raise ValueError("Uncertain SQL receipt after interruption. Check the database before repeating.")
                if verb == "sql":
                    db.write(out, token + "-pending", dict(started=True))
                value, again = await actions.execute(out, cfg, row, verb, parsed, rid)
                record = dict(result=value, follow=again, action=verb)
            except (ValueError, TypeError, IndexError) as e:
                record = dict(error=str(e), command=block.splitlines()[0][:200], follow=refusal_needs_reply(row, curator, plain, block))
            flow_events.command(out, row["target"], block, "failed" if "error" in record else "processed")
            record["continuation"] = {
                k: row[k] for k in ("wait", "match", "connections", "pending", "pause", "end", "continuation", "yield") if k in row
            }
            db.write(out, token, record)
        row.update(record["continuation"])
        responses.append({k: v for k, v in record.items() if k != "continuation"})
        if record.get("action") == "anomaly-stop":
            row.setdefault("conversation", []).append(dict(answer=cached["text"], effects=responses))
            row.update(state="done", result="Anomaly stop requested. See the Board.")
            return
        follow |= record["follow"]
    row.setdefault("conversation", []).append(
        dict(answer=cached["text"], effects=responses, practices=cached.get("practices", []))
    )
    row.pop("practice_revisions", None)
    row["result"] = plain or responses
    if row.get("pending") or row.get("wait"):
        row["state"] = "waiting"
        return
    invalid_reason = ""
    if not row.get("pause"):
        invalid_reason = validate_turn_output(cached["text"], plain, blocks, row)
        if invalid_reason:
            responses.append(dict(error=invalid_reason))
            follow = True
    if not any("error" in r for r in responses):
        row["errors"] = 0
    message = data.get("message")
    if message:
        sent = [m for m in board.read_all(out) if m["from"] == row["target"] and m.get("reply_to") == message]
        # A prior progress receipt cannot veto the plain final answer posted below.
        # An explicit progress command in *this* response still needs a follow-up.
        progress_only = not plain.strip() or any(
            m["context"].get("progress") and m["context"].get("chair_dispatch", "").startswith(source + "/")
            for m in sent
        )
        if progress_only and sent and all(m["context"].get("progress") for m in sent):
            responses.append(dict(awaiting="A final answer, clarification or decline is still due."))
            follow = True
    if row.get("watch") == "immune":
        if row.get("held_report"):
            # The visit's report stands. What it added after being reminded follows it.
            plain = "\n\n".join(x for x in (row["held_report"], plain) if x.strip() and x.strip() != "PASS")
            row["result"] = plain or "PASS"
        elif not follow and not row.get("pause") and (left := immune.unjudged(out, row)):
            row["held_report"] = plain or "PASS"
            responses.append(dict(awaiting="Your report is kept. This visit has not yet judged " + "; ".join(left)
                                  + ". Record what you found with the exit that fits. Do not repeat the report."))
            follow = True
    if any(r.get("active") and r["execution"] == row["id"] for r in db.rows(out, "human_waits")):
        follow = True
    if row.get("yield") == "park":
        row["state"] = "ready"
        return
    if follow and not row.get("pause"):
        if len(row.get("conversation", [])) >= 20:
            row.update(state="failed", result="Turn exceeded 20 follow-up rounds without completing.")
            retry_or_pause(out, cfg, row)
            return
        row.update(state="ready", answers=responses)
        if any("error" in r for r in responses):
            row["errors"] = row.get("errors", 0) + 1
            limit = circuit_breaker_limit(cfg) or DEFAULT_CIRCUIT_BREAKER_FAILURES
            if row["errors"] >= limit and plain and not invalid_reason and row["role"] != "strategist":
                follow = False  # The report stands without the command that kept failing.
            elif row["errors"] >= limit:
                row.update(state="failed", result="Repeated unreadable or empty turn. " + str(responses[-1]))
                retry_or_pause(out, cfg, row)
        if follow:
            return
        row.pop("answers", None)
    if data.get("sample") and plain and plain.split(maxsplit=1)[0].rstrip(".:") == "PASS":
        actions.page(out, row, dict(report=plain), source)
        row.update(state="done", declined=True)
        return
    if row["role"] == "literature_survey" and plain:
        plain = knowledge.record_literature(out, plain, source=source, question=data.get("question"))
        row["result"] = plain
    if row.get("watch"):
        wakes.publish(out, row, plain)
        if row.get("comparisons") and not any("error" in r for r in responses) and (plain or row.get("connections")):
            db.write(out, "comparison-receipts/"+row["id"], dict(created=time.time(),
                     pairs=[x["id"] for x in row["comparisons"]], connections=row.get("connections",{})))
    elif row["role"] != "strategist" and plain:
        i = data.get("message")
        if i:
            replies = [
                m
                for m in board.read_all(out)
                if m["from"] == row["target"] and m.get("reply_to") == i and not m["context"].get("progress")
            ]
            if not replies:
                replies = [board.post(
                    out,
                    row["target"],
                    plain,
                    to=[data["message_from"]],
                    type="answer",
                    reply_to=i,
                    parse_mentions=False,
                    context=dict(chair_dispatch=source),
                )]
            if data.get("track") and replies[-1]:
                row["report_ref"] = "M" + str(replies[-1]["id"])
        else:
            posted = db.post(
                out,
                row["target"],
                plain,
                source,
                execution=row["id"], track=data.get("track"), from_lead=bool(data.get("sample")),
                research=row["role"] != "methodologist",
                derived=row["role"] == "methodologist",
            )
            if row["kind"] == "investigation" and posted:
                row["report_ref"] = "M" + str(posted["id"])
        actions.page(out, row, dict(report=plain), source)
    for ref in data.get("delivery", []):
        r = db.read(out, ref)
        if r and r["state"] not in ("answered", "cancelled"):
            replied = any(
                m.get("reply_to") == r["message"]
                and m["from"] == row["target"]
                and not m["context"].get("progress")
                for m in board.read_all(out)
            )
            db.write(out, ref, dict(r, state="answered" if replied else "acknowledged"))
    row["state"] = "done"


async def perform(out, cfg, tracker, prompts, opts, row, pipeline):
    kind, d, n = row["kind"], row["data"], row["number"]
    if kind in ("tight", "loose"):
        token = qed_mailbox.LEADER.set((out, cfg, row))
        try:
            proof = await pipeline()
        finally:
            qed_mailbox.LEADER.reset(token)
        if hitl.active_gate(out) or db.paused(out):
            row.update(state="pipeline_wait", result="Awaiting a pipeline decision.")
        elif proof and proof.strip():
            if sp.read(Path(out, "proof.md")) != proof.strip():
                raise ValueError("The verified manuscript differs from the saved proof.")
            row.update(state="done", verified=proof, result="Independent verification passed.")
        else:
            row.update(state="done", result="Stopped without a verified proof.")
        return
    if kind == "messenger":
        return await network_mail.respond(out, cfg, tracker, row)
    if kind == "reading":
        wakes.seat(out, row)
        seat = d["seat"]
        lens, perspective = strategist_panel.lenses_for_count(d["packet"]["count"])[seat - 1]
        result = await private_review.ask(
            out,
            cfg,
            tracker,
            "idea" + str(seat),
            prompt_text.load("shared/planning#independent"),
            dict(d["packet"], independent=True, lens=lens, perspective=perspective),
        )
        unavailable = isinstance(result, dict) and bool(result.get("unavailable"))
        db.post(
            out,
            row["target"],
            json.dumps(result, ensure_ascii=False),
            row["id"],
            research=not unavailable,
            derived=unavailable,
        )
        row.update(state="failed" if unavailable else "done", result=result)
        return
    if kind == "investigation" and d.get("challenge_lead"):
        return await challenge_lead(out, cfg, tracker, row)
    if kind in ("turn", "investigation"):
        return await turn(out, cfg, tracker, row)
    if kind in ("project", "prove"):
        row.update(child=launch_child(out, cfg, row), state="child")
        return
    if kind == "pipeline":
        # Black-box handoff boundary to an externally supplied Tight pipeline runner.
        verified = await pipeline()
        if hitl.active_gate(out) or db.paused(out):
            row.update(state="pipeline_wait")
            return
        if verified and sp.read(Path(out, "proof.md")) == verified.strip():
            row["verified"] = verified
        result = "Tight returned. See the current plan and proof records."
    elif kind == "submit":
        passed, result = await review.verify_proof(out, cfg, tracker, prompts, opts, d["proof"], db.folder(out), n)
        if passed and any(
            not (item := lemma_bank.get(out, ref)) or wakes.revision(item) != stamp
            for ref, stamp in d.get("support", {}).items()
        ):
            raise ValueError("A cited dependency changed during review.")
        if passed:
            row["verified"] = d["proof"]
    elif kind == "report":
        d = dict(d, evidence=d.get("evidence") or d.get("witness"))
        if not projects.is_research_child(out) or not d["evidence"]:
            raise ValueError("Only a child can return a report with evidence.")
        projects.report(
            out,
            d.get("claim") or d["body"],
            d.get("why") or d["body"],
            conditions=d.get("conditions"),
            evidence=d["evidence"],
            witness=d.get("witness") or "",
        )
        result = "Reported to parent."
    elif kind in commands.PRIVATE:
        result = await private(out, cfg, tracker, n, kind, d)
    else:
        raise ValueError("Unknown execution kind " + kind)
    row.update(result=result, state="done")


async def challenge_lead(out, cfg, tracker, row):
    """Public, voluntary counterexample search. Direct private consultations stay private."""
    if not settings.research(cfg, out)["adversarial"]:
        row.update(state="withdrawn", result="Adversarial review disabled.")
        return
    q = row["data"]["sample"][0]
    packet = dict(
        statement=q["question"],
        focus="\n".join(q["challenge_focus"]),
        proof=json.dumps({k: q[k] for k in ("conditions", "evidence", "why") if q.get(k)}, ensure_ascii=False),
    )
    result = await private(out, cfg, tracker, row["number"], "adversarial", packet)
    row.update(state="done", result=result, choices={q["key"]: "open"})
    if result.get("outcome") == "INCONCLUSIVE":
        row["declined"] = True
        return
    report = f'{q["source"]} · {result["outcome"]} (provisional)\n{result["evidence"]}\nLimitations: {result["limitations"]}'
    post = db.post(out, "adversarial", report, row["id"] + "/challenge", research=True)
    row["report_ref"] = "M" + str(post["id"])
    if result["outcome"] == "CANDIDATE" and settings.bank(cfg)["enabled"] and settings.bank(cfg)["independent_verify"]:
        statement = (
            f'Counterexample for {q["source"]}: the following witness meets the stated hypotheses '
            f'and refutes the targeted assertion.\nQuestion: {q["question"]}\n'
            f'Target: {packet["focus"]}\nWitness: {result["evidence"]}'
        )
        check = db.enqueue(
            out,
            "counterexample/" + row["id"],
            "verify",
            "adversarial",
            dict(statement=statement, proof=report + "\n" + packet["proof"] + "\n" + packet["focus"]),
            rank=1,
        )
        row["witness_review"] = check["id"]


async def private(out, cfg, tracker, n, kind, d):
    """A private check, queued by a final fence or requested live through the mailbox."""
    return await review.private_check(out, cfg, tracker, n, kind, d, ask_fn=ask, assemble_fn=commands.assemble)


def deliver_saved_review(out, row):
    """Repair a missing delivery after a restart without repeating the check."""
    if (
        row["kind"] != "verify"
        or row["state"] not in db.FINAL
        or not row.get("origin", "").startswith("mailbox-verify/")
        or row.get("delivered_review")
    ):
        return
    name = row["data"]["mailbox_key"]
    result = json.dumps(row.get("result", row["state"]), ensure_ascii=False, default=str)
    board.post(
        out,
        "orchestrator",
        f"Saved verification {name} ({row['state']})\n{result}",
        to=[row["actor"]],
        parse_mentions=False,
        context=dict(mailbox=name, late=True, chair_dispatch="review-result/" + row["id"]),
    )
    db.save(out, dict(row, delivered_review=True))


async def run_one(out, cfg, tracker, prompts, opts, pipeline, row):
    writer = network.writer(out, row)
    if writer is False:
        if row.get("state") != "ready" or row.get("reason") != "Colleague active elsewhere":
            row.update(state="ready", reason="Colleague active elsewhere")
            db.save(out, row)
        await safe_stop.delay(2.0)
        return row
    lane = family_capacity.CHANNEL.set(network_mail.lane(row))
    priority = family_capacity.PRIORITY.set((row.pop("dispatch_rank", row["rank"]), row["line"]))
    try:
        await safe_stop.checkpoint()
        try:
            await perform(out, cfg, tracker, prompts, opts, row, pipeline)
        except ValueError as exc:
            if row["kind"] in ("tight", "loose") or (row["kind"] == "turn" and row["target"] == "strategist"):
                raise
            row.update(state="failed", result=str(exc))
        except model_runner.OutOfRoomError as exc:
            # Only this agent's turn fails. The project goes on.
            if row["kind"] in ("tight", "loose"):
                raise
            row.update(state="failed", result="Ran out of room before answering, three times in a row. " + str(exc.args[0]))
            if row["kind"] == "turn":
                retry_or_pause(out, cfg, row)
        except model_runner.UsageLimitError:
            # Includes weekly brakes. The family supervisor owns the stop and resume boundary.
            raise
        except model_runner.ModelRunnerError as exc:
            if row["kind"] in ("tight", "loose", "pipeline") or exc.error_type == "workspace_unavailable":
                raise
            if exc.policy_refusal:
                request_revision(out, row)
            else:
                row.update(state="failed", result="Provider turn failed: " + str(exc)[:600])
                if row["kind"] == "turn":
                    retry_or_pause(out, cfg, row)
    finally:
        if writer:
            writer.close()
        family_capacity.CHANNEL.reset(lane)
        family_capacity.PRIORITY.reset(priority)
        current = db.job(out, row["id"])
        if current.get("data", {}).get("direction"):
            row["data"]["direction"] = current["data"]["direction"]
        for k in ("yield", "interventions", "hold", "rank"):
            if k in current:
                row[k] = current[k]
        if row.pop("yield", None) == "park" and row["state"] not in db.FINAL:
            row.update(before_park=row["state"], state="parked")
        if row["state"] in db.FINAL:
            row["finished"] = time.time()
            should_wake = not row.get("declined") and (
                row["kind"] in ("project", "prove", "pipeline", "submit")
                or (row["kind"] == "investigation" and row["state"] == "failed")
            )
            if should_wake and not row.get("revision_request"):
                db.wake(out, dict(execution=row["id"], result=row.get("result")))
            asked = row["data"].get("message")
            if row["kind"] == "turn" and row["state"] == "failed" and asked and not row.get("revision_request") and row["data"].get("message_from") == "strategist":
                question = next((m for m in board.read_all(out) if m["id"] == asked), {})
                if wakes.asked_by_orchestrator(out, question):
                    db.wake(out, dict(unanswered="M" + str(asked), colleague=row["target"], reason=str(row.get("result"))[:600]))
            if row["kind"] == "submit" and not row.get("verified") and row["actor"] not in ("strategist", "human"):
                board.post(
                    out,
                    "orchestrator",
                    "Your submitted proof was not accepted.\n" + str(row.get("result")),
                    to=[row["actor"]],
                    parse_mentions=False,
                    context=dict(late=True, chair_dispatch="submission-result/" + row["id"]),
                )
        row["served"] = time.time()
        db.save(out, row)
        if not row.get("revision_request"):
            record_circuit_outcome(out, cfg, row)
        deliver_saved_review(out, row)
        journal(out, row, verified=row.get("verified", ""))
    return row


async def close(out, cfg, tracker, row):
    proof = row["verified"]
    if row["kind"] == "submit":
        receipt = db.read(out, "verification-" + str(row["number"]))
        reports = receipt.get("reports", {})
        if (
            not receipt.get("passed")
            or receipt.get("proof") != proof
            or not {"structural", "detailed"}.issubset(reports)
            or not all(map(review.accepted, reports.values()))
        ):
            raise ValueError("Missing or inconsistent independent verification receipt.")
    elif row["kind"] not in ("pipeline", "tight", "loose") or sp.read(Path(out, "proof.md")) != proof.strip():
        raise ValueError("Missing verified manuscript.")
    closure = db.read(out, "closure")
    if closure.get("state") == "complete":
        return proof
    db.write(out, "closure", dict(state="closing", execution=row["id"]))
    receipt = "accepted/" + db.key(row["id"])
    if not db.read(out, receipt):
        support = network.pin_support(out, proof, row["data"].get("support", {}))
        db.write(out, receipt, dict(execution=row["id"], proof=proof, support=support, created=time.time()))
    Path(out, "proof.md").write_text(proof, "utf8")
    db.post(
        out,
        "orchestrator",
        "Proof accepted. Research is closing. Preserve unfinished discoveries.",
        "accepted/" + row["id"],
    )
    for item in db.rows(out):
        if item["state"] not in db.FINAL:
            item.update(state="withdrawn", reason="Original goal verified")
            db.save(out, item)
            if item.get("number"):
                journal(out, item)
    report_path = Path(out, "research", "final-report.md")
    if not report_path.exists():
        await safe_stop.checkpoint()
        report = await ask(
            out,
            cfg,
            tracker,
            "synthesizer",
            "turn_synthesizer_closeout",
            commands.assemble(
                "synthesizer",
                prompt_text.load("hybrid/watch#close"),
                dict(
                    proof=proof,
                    account=db.read(out, "account"),
                    recent=knowledge.recent(out, 12),
                    outstanding=[r["data"] for r in db.rows(out) if r["state"] == "withdrawn"],
                ),
                "Research report in Markdown.",
            ),
            "Consolidating final research report",
        )
        if not report:
            raise ValueError("Empty final Synthesizer report. Continue to retry closeout.")
        report_path.write_text(report, "utf8")
    db.write(out, "closure", dict(state="complete", execution=row["id"], report=report_path.name))
    network.capture(out)
    return proof


async def prepare_opening(out, cfg, survey):
    """Fresh roots only. Never insert Stage 0 into an existing panel or a migrated run."""
    state = db.read(out, "sitting")
    if (
        survey
        and state.get("mode") == "hybrid"
        and not state.get("number")
        and not state.get("serial")
        and not db.read(out, "opening")
        and not db.read(out, "migration")
        and not sp.origin(out)
    ):
        if not db.read(out, "opening-survey"):
            await safe_stop.checkpoint()
            with agent_runner.activity(handle="literature_survey", mode="hybrid", task="Opening literature survey"):
                report = await survey()
            db.write(out, "opening-survey", dict(complete=True, report=report if isinstance(report, dict) else {}))
        await safe_stop.checkpoint()
    network.opening(out, cfg)


async def supervise(out, cfg, tracker, prompts, opts, pipeline, survey=None):
    wakes.initialize(out, cfg)
    for saved in db.current_jobs(out, cfg):
        deliver_saved_review(out, saved)
    active = {}
    accepted = next((r for r in db.rows(out) if r.get("verified")), None)
    if accepted and network.acceptance(out) in ("Acceptance under review", "Acceptance withdrawn"):
        raise ValueError("An accepted prerequisite changed. Reassess support before relying on this proof.")
    if accepted:
        return await close(out, cfg, tracker, accepted)
    mode = settings.research_mode(cfg)
    await prepare_opening(out, cfg, survey)
    if mode != "hybrid":
        jobs_list = db.current_jobs(out, cfg)
        leader = next((r for r in jobs_list if r["kind"] == mode and r["state"] not in db.FINAL), None)
        if leader is None:
            count = sum(r["kind"] == mode for r in jobs_list)
            leader = db.enqueue(
                out,
                f"leader/{mode}/{count}",
                mode,
                "human",
                dict(question=sp.read(Path(out, "problem.tex"))),
                target="key_prover" if mode == "loose" else "",
                rank=0,
            )
        if leader["state"] == "pipeline_wait":
            if hitl.active_gate(out) or db.paused(out):
                return None
            db.save(out, dict(leader, state="ready"))
    last_scan = refused = 0
    try:
        while True:
            await safe_stop.checkpoint()
            for jid, t in list(active.items()):
                if t.done():
                    del active[jid]
                    r = t.result()
                    if r.get("verified"):
                        db.write(out, "closure", dict(state="closing", execution=jid))
                        if active:
                            await asyncio.gather(*active.values(), return_exceptions=True)
                        return await close(out, cfg, tracker, r)
                    if r["kind"] in ("tight", "loose"):
                        return None
                    if r.get("pause"):
                        _stop_safely(out, r["pause"], dict(action="pause", reason=r["pause"]))
            try:
                db.reconcile_gates(out, cfg)
                messages = wakes.route(out, cfg)
                rows = db.current_jobs(out, cfg)
                for r in rows:
                    if r["state"] == "pipeline_wait" and not hitl.active_gate(out) and not db.paused(out):
                        db.save(out, dict(r, state="ready"))
                wakes.resume(out, cfg, rows, messages)
                scan_due = time.monotonic() - last_scan >= 3 or not active
                if scan_due:
                    network_events.notify(out, messages, cfg)
                    wakes.scan(out, cfg)
                    await asyncio.to_thread(network.capture, out)
                    wakes.batch(out, flush=not active)
                    last_scan = time.monotonic()
                limit = settings.parallel(cfg)["max_concurrent_agents"]
                lanes = {network_mail.lane(r) for r in rows if r["id"] in active}
                ordinary = sum(not network_mail.lane(r) and r["kind"] not in ("tight", "loose") for r in rows if r["id"] in active)
                maintenance = sum(wakes.routine(r) for r in rows if r["id"] in active)
                competing = any(not wakes.routine(r) and r["state"] in ("running", "ready") and r["rank"] < 4 for r in rows)
                candidates = list(wakes.ready(out, cfg, messages, active))
                if mode == "hybrid" and ordinary < limit and (scan_due or any(initiative.commission(j) for j in candidates)):
                    await asyncio.to_thread(initiative.schedule, out, cfg, messages, candidates, limit - ordinary, maintenance)
                refused = 0
            except OSError as error:
                # Windows can refuse a file for a moment. Leaving the loop would wait for every running agent,
                # and each step here is safe to repeat, so look again shortly.
                refused += 1
                if refused == 1:
                    safe_stop.record_fault(out, model_runner.run_id(), error, "scheduler")
                if refused > 20:
                    raise
                print(f"[Hybrid] Scheduling will try again: {error!r}", flush=True)
                await safe_stop.delay(0.5)
                continue
            for candidate in candidates:
                driver = candidate["kind"] in ("tight", "loose")
                channel = network_mail.lane(candidate)
                if (competing and maintenance and wakes.routine(candidate) and candidate["rank"] == 3
                        and not channel and not wakes.overdue_review(candidate)):
                    continue
                if channel and channel in lanes:
                    continue
                if not driver and not channel and ordinary >= limit:
                    continue
                if candidate["data"].get("sample") and not candidate.get("started"):
                    if not initiative.revalidate(out, candidate, messages):
                        continue
                if candidate["kind"] == "turn" and not candidate.get("started") and candidate["data"].get("message"):
                    original = next((m for m in messages if m["id"] == candidate["data"]["message"]), {})
                    if not network_events.can_wake(out, original, messages):
                        db.save(out, dict(candidate, state="withdrawn", result="Listener or evidence changed."))
                        continue
                row = db.claim(out, candidate["id"], cfg)
                if not row:
                    continue
                if wakes.routine(row):
                    maintenance += 1
                elif row["rank"] < 4:
                    competing = True
                if not row.get("number"):
                    row.update(
                        number=number(out), sitting=db.read(out, "sitting")["serial"] if mode == "hybrid" else None
                    )
                db.save(out, row)
                journal(out, row)
                if channel:
                    lanes.add(channel)
                elif not driver:
                    ordinary += 1
                row["dispatch_rank"] = 3 if driver else candidate.get("dispatch_rank", row["rank"])
                active[row["id"]] = asyncio.create_task(run_one(out, cfg, tracker, prompts, opts, pipeline, row))
            if active:
                await asyncio.wait(active.values(), timeout=0.5, return_when=asyncio.FIRST_COMPLETED)
            else:
                await safe_stop.delay(0.75)
    except model_runner.UsageLimitError as exc:
        if exc.error_type == "quota_brake":
            try:
                await asyncio.to_thread(safe_stop.quota_brake, out)
            except (OSError, ValueError, ImportError) as error:
                safe_stop.record_fault(out, model_runner.run_id(), error, "quota-brake")
        raise
    finally:
        if active:
            await asyncio.gather(*active.values(), return_exceptions=True)


async def ask(out, cfg, tracker, role, call_name, prompt, task, *, row=None, **activity):
    """Every engine agent call. Workers get an owned scratch workspace + live mailbox; coordinators run tool-free."""
    mode = settings.research_mode(cfg)
    coordinator = bool(row and mode == "hybrid" and role in kernel.COORDINATOR_HANDLES)
    work_dir = db.worker_workspace(out, row) if (row and not coordinator) else out
    params = dict(
        agent_role_cfg=roles.model(cfg, role),
        config=cfg,
        working_dir=work_dir,
        prompt=prompt,
        tracker=tracker,
        call_name=call_name,
        instructions=None,
    )
    if level := wakes.effort_reading(row):
        activity["watch_level"] = level
    if coordinator:
        params["agent_role_cfg"] = dict(params["agent_role_cfg"], tools=[], permission_mode="plan")
    with agent_runner.activity(handle=role, mode=mode, task=task, **activity):
        if row and not coordinator:
            return await qed_mailbox.call(out, cfg, row, params, agent_runner.current(), ask_fn=ask)
        return await agent_runner.current()(**params)


def accepted_before_upgrade(out, folder, n, row):
    if row.get("action") == "submit":
        check = sp.read_object(folder / f"verification-{n}.json")
        if (
            check.get("proof") != row["verified"]
            or not proof_writeup.parse_verdict(check.get("report"))
            or not all(map(review.accepted, (check.get("reports") or {}).values()))
        ):
            raise ValueError("The independent verification record is missing or inconsistent.")
        Path(out, "proof.md").write_text(row["verified"], "utf8")
    elif row.get("action") != "pipeline" or sp.read(Path(out, "proof.md")) != row["verified"].strip():
        raise ValueError("Missing verified Tight proof.")
    return row["verified"]


async def run(out, cfg, tracker, prompts, opts, survey, pipeline):
    prompt_text.organ_names.set(True)
    family_chair.authority(out)
    folder = db.folder(out)
    folder.mkdir(parents=True, exist_ok=True)
    if not db.read(out, "sitting"):
        for file in sorted(folder.glob("[0-9]*.json")):
            if not file.stem.isdigit():
                continue
            value = sp.read_object(file)
            if value.get("verified"):
                return accepted_before_upgrade(out, folder, file.stem, value)
            if value and not value.get("done"):
                sp.write(file, dict(value, done=True, result="Retired on upgrade to the Hybrid engine."))
    runner = agent_runner.current()
    if settings.research_mode(cfg) == "hybrid":
        runner = ledger.with_ledger(runner, out)
    with agent_runner.use(runner):
        for attempt in range(2):
            try:
                db.write(out, "health", dict(started=time.time(), attempt=attempt + 1))
                return await supervise(out, cfg, tracker, prompts, opts, pipeline, survey)
            except Exception as error:
                if isinstance(error, model_runner.UsageLimitError):
                    raise
                db.write(out, "health", dict(failed=time.time(), error=str(error), attempt=attempt + 1))
                if attempt or not isinstance(error, OSError):
                    safe_stop.crash_stop(error)
                    _stop_safely(out, "Research dispatcher stopped safely: " + str(error))

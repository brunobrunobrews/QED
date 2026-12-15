"""Private matching and Chair checkpoints for Tight portfolios.

Gap registry = latest judgment of each eligible strategy. The router never
asks a prover to search other routes. Only the chosen recipient sees a lead.
"""
from __future__ import annotations

from pathlib import Path

import attempt_store
import board
import branches
import chair_actions
import cross_pollination as exchange
import private_review as review
import settings
import strategies
import subprojects


MATCH = """You are a private observer. Compare the supplied work to the exact gaps.
Report only a concrete bridge, never a similarity of topics. State all hypotheses,
identify any mismatch and supply a falsifiable test. Return {} if none is strong.
Otherwise return the single best match as JSON:
{"target":"ST1","statement":"precise result","evidence":"verbatim passage from one work item",
"mechanism":"why it addresses the exact gap","test":"what to check first"}."""
DECIDE = """You are the Chair. Keep productive work running unless the lead plausibly
discharges the precise missing step and dominates the cost of switching. Treat it as
unproved. Decide dismiss, bookmark for the next portfolio review, investigate with a
fresh verifier, or return to the named route. If the target is active a return sends
it a private lead instead of switching. Never request more budget. Prefer delivery or a bookmark over interrupting productive work. Explain the cost of waiting when returning. Return JSON
{"action":"dismiss|bookmark|investigate|return","reason":"mathematical justification"}."""
PORTFOLIO = """Chair checkpoint before adding routes. Review unresolved gaps and saved
leads. Prefer returning to an existing route ONLY with a materially new mechanism
and a concrete first test. Do not repeat a failed test. Respect explicit operator
requests to convene the panel. Return {"action":"proceed","reason":"..."} or
{"action":"return","target":"ST1","mechanism":"...","test":"...","reason":"...",
"bookmark":"optional supplied bookmark id"}. Choose only from the supplied targets."""


def enabled(config, out=None):
    """The live switch controls new alerts only, never the Chair checkpoints."""
    review_settings = settings.live(out).get("review") or {}
    alerts = review_settings.get("lightbulb", settings.parallel(config)["lightbulb"])
    return alerts and settings.strategist(config)["enabled"]


def gaps(out, *, exclude=None):
    result = {}
    for sid, entry in strategies.statuses(out).items():
        if sid == exclude or entry["status"] not in ("blocked", "viable", "active", "exhausted", "paused"):
            continue
        judgments = entry.get("judgments")
        if not judgments or subprojects.holds(out, sid):
            continue
        report = strategies.full_report(out, sid, judgments[-1])
        if report["verdict"] == "REFUTED" or not exchange.concrete(report.get("gap")):
            continue
        result[sid] = {k: report.get(k) for k in (
            "attempt", "gap", "strongest", "reopen_if", "if_proved", "other_gaps", "dependence")}
        result[sid]["status"] = entry["status"]
    return result


def records(out):
    return strategies._load_status(out).get("lightbulbs", {})


def save(out, key, value):
    strategies._update(out, lambda st: st.setdefault("lightbulbs", {}).update({key: value}))


def instructions(out, attempt):
    st = strategies._load_status(out)
    sid = st["assignments"].get(str(attempt))
    if not sid:
        return ""
    leads = [b for b in st.get("lightbulbs", {}).values() if b["target"] == sid
             and b.get("delivered") == attempt and b["state"] == "delivered"]
    if not leads:
        return ""
    rows = ["## Chair handoff for this route",
            "Test the following leads independently. They are not certified lemmas. "
            "Recheck the hypotheses and include any argument in full."]
    for b in leads:
        rows += [b.get("statement", ""), b.get("evidence", ""), b["mechanism"], b["test"]]
    return "\n".join(filter(None, rows))


def spare(out, config, sid, entry):
    plans = strategies.plan_budget(out, config)
    if plans["limit"] is None:
        return not subprojects.holds(out, sid)
    reserve = plans["fresh"] if plans["active"] else 0
    cap = max(settings.strategist(config, out)["attempts_per_strategy"], entry.get("manual_until", 0))
    return (len(entry["attempts"]) < cap and plans["used"] + reserve < plans["limit"]
            and not subprojects.holds(out, sid))


def publish(state, config, key, lead):
    """Request a switch through the existing branch/HITL path. Never grant a plan."""
    out, branch = state.output_dir, state.branch
    target = lead["target"]
    entry = strategies.statuses(out).get(target, {})
    status = entry.get("status")
    if (not entry.get("judgments") or entry["judgments"][-1]["attempt"] != lead["gap_attempt"]
            or subprojects.holds(out, target) or status not in ("active", "blocked", "viable", "paused")):
        return False
    if status == "active":
        def deliver(st):
            live = st["strategies"][target]
            if live["status"] == "active" and live["attempts"] == entry["attempts"]:
                st.setdefault("lightbulbs", {})[key] = dict(lead, state="delivered", delivered=live["attempts"][-1])
        strategies._update(out, deliver)
        return False
    if not branch or (status != "paused" and not spare(out, config, target, entry)):
        return False
    if branches.current(out, branch) != state.attempt:
        return False
    old = strategies.chair_source(out, state.attempt)
    if old == target and strategies.assigned(out, state.attempt):
        return False
    pending = chair_actions.needs_review(out, config)
    reason = f"Connector lead for {target}. {lead['mechanism']} First test: {lead['test']}"
    decision = dict(id=key, action="switch", previous=old, operator=False, pending=pending,
                    reason=reason, lightbulb=lead)
    try:
        strategies.steer(out, branch, target, state.attempt, config=config, chair=decision)
    except ValueError:
        return False
    board.post(out, "strategist", f"{branch} | {reason} " +
               ("Waiting for approval." if pending else "Queued at the saved checkpoint."),
               to=["human"], type="event", parse_mentions=False)
    return True


async def observe(state, config, tracker, documents):
    """Run after a saved finding, outside the model semaphore and strategy lock."""
    if not documents or not enabled(config, state.output_dir):
        return
    out = state.output_dir
    source = strategies.assigned(out, state.attempt)
    if not source:
        return
    registry = gaps(out, exclude=source)
    if not registry:
        return
    hit = await review.ask(out, config, tracker, "monitor", MATCH,
                           dict(work=documents, gaps=registry))
    if not enabled(config, out):
        return
    target = hit.get("target")
    fields = ("statement", "evidence", "mechanism", "test")
    if (not isinstance(target, str) or target not in registry or
            not all(exchange.concrete(hit.get(k)) for k in fields)
            or not any(hit["evidence"] in text for text in documents.values())):
        return
    lead = {k: hit[k] for k in fields}
    gap = registry[target]
    lead.update(source=source, source_attempt=state.attempt, target=target, gap_attempt=gap["attempt"])
    key = review.digest([target, gap["attempt"], " ".join(hit["evidence"].split())])
    if key in records(out) or any((req.get("chair") or {}).get("id") == key
                                  for req in strategies.steering(out).values()):
        return
    packet = dict(lead=lead, gap=gap)
    if settings.research(config)["quota_only"]:
        import knowledge
        packet["family"] = knowledge.overview(out)
    task = DECIDE
    if not settings.bank(config)["independent_verify"]:
        task += " Independent checks are disabled. Choose dismiss, bookmark or return."
    choice = await review.ask(out, config, tracker, "chair", task, packet)
    if choice.get("action") == "investigate" and settings.bank(config)["independent_verify"]:
        verdict, reason = await review.check_claim(out, config, tracker, hit["statement"], hit["evidence"], {})
        lead.update(check=verdict, review=reason)
        if verdict == "REFUTED":
            choice = dict(action="dismiss", reason=reason)
        else:
            choice = await review.ask(out, config, tracker, "chair",
                                      DECIDE + " Investigation complete. Decide now.", packet)
    if not enabled(config, out):
        return
    action = choice.get("action")
    if action not in ("bookmark", "return") or not exchange.concrete(choice.get("reason")):
        save(out, key, dict(lead, state="dismissed", reason=choice.get("reason", "")))
        return
    lead.update(reason=choice["reason"], state="bookmark")
    if action == "return" and publish(state, config, key, lead):
        return
    if key not in records(out):
        save(out, key, lead)
    status = records(out)[key]["state"]
    board.post(out, "strategist", f"Connector | {source} to {target} | {status}. {lead['reason']}",
               to=["human"], type="event", parse_mentions=False)


RESUME = """Chair checkpoint before assigning another strategy to this branch.
An interruption is not a failed proof. Prefer resuming productive unfinished work
at its saved step, especially after a detour. Resume costs no fresh plan and needs
no new mechanism. Defer only for a concrete mathematical reason or an explicit
operator priority. Other branches keep running. Choose one supplied paused ID.
Return {"action":"resume","target":"ST2","reason":"..."} or
{"action":"defer","reason":"why another direction should come first"}."""


async def review_paused(state, config, tracker, finished):
    """Give the Chair first refusal on this branch's unfinished work, even at the plan cap."""
    out, branch, head = state.output_dir, state.branch, state.attempt
    if not branch or not finished or branch in strategies.steering(out):
        return
    parked = strategies.parked_routes(out, branch)
    if not parked or branches.current(out, branch) != head:
        return
    sid = strategies.assigned(out, finished)
    # An explicit pause without a destination needs a chance to take effect.
    if sid in parked or strategies.assigned(out, head):
        return
    options = {}
    for route, entry in parked.items():
        a = entry["attempts"][-1]
        folder = Path(attempt_store.attempt_dir(out, a))
        files = [f for f in folder.glob("revision_*/**/*")
                 if f.name in ("decomposition.yaml", "key_steps.md", "proof.md", "regulator_decision.md")]
        # Give the Chair a concrete account of the work even before a first judgment.
        latest = max(files, key=lambda f: f.stat().st_mtime_ns, default=None)
        progress = {str(latest.relative_to(folder)): review.read(latest)} if latest else {}
        options[route] = dict(attempt=a, route=strategies.get(out, route), saved=progress,
                              reason=entry.get("note"), prior=strategies.last_judgment(out, route))
    alternatives = {r["id"]: r.get("name", "") for r in strategies.ordered_untried(out)}
    payload = dict(branch=branch, head=head, finished=sid, outcome=strategies.judged(out, sid, finished),
                   untried=alternatives,
                   paused=options, budget=strategies.plan_budget(out, config))
    decision_id = review.digest(["resume", branch, head])
    if strategies._load_status(out).get("pause_reviews", {}).get(decision_id):
        return
    if settings.research(config)["quota_only"]:
        import knowledge
        payload["family"] = knowledge.overview(out)
    answer = await review.ask(out, config, tracker, "chair", RESUME, payload)
    reason = answer.get("reason")
    if answer.get("action") == "defer" and exchange.concrete(reason):
        strategies._update(out, lambda st: st.setdefault("pause_reviews", {}).update({decision_id: "deferred"}))
        board.post(out, "strategist", f"{branch} keeps {', '.join(options)} paused. {reason}",
                   to=["human"], type="event", parse_mentions=False)
        return
    target = answer.get("target")
    if (answer.get("action") != "resume" or not isinstance(target, str)
            or target not in options or not exchange.concrete(reason)):
        # A malformed answer must not strand a saved attempt.
        target = max(options, key=lambda k: options[k]["attempt"])
        reason = "Resume the most recently interrupted attempt."
    pending = chair_actions.needs_review(out, config)
    choice = dict(id=decision_id, action="switch", operator=False, pending=pending,
                  previous=strategies.chair_source(out, head), reason=reason,
                  resume=options[target]["attempt"])
    try:
        strategies.steer(out, branch, target, head, config=config, chair=choice)
    except ValueError:
        return  # A live change or delegation won the branch.
    board.post(out, "strategist", f"{branch} | Resume {target} at its saved step. {reason}" +
               (" Awaiting approval." if pending else ""), to=["human"], type="event", parse_mentions=False)


async def before_panel(state, mode, config, tracker, *, requested=False):
    """A single policy for both REFRAME and EXPAND. Recoveries replay their
    saved round. An explicit operator instruction to convene takes precedence."""
    if mode == "MAP" or not settings.strategist(config)["enabled"]:
        return False
    out = state.output_dir
    registry = gaps(out)
    old = records(out)
    bookmarks = {key: b for key, b in old.items() if b["state"] == "bookmark"
                 and registry.get(b["target"], {}).get("attempt") == b["gap_attempt"]}
    if not registry:
        return False
    statuses = strategies.statuses(out)
    targets = [s for s in registry if statuses[s]["status"] in ("blocked", "viable")
               and spare(out, config, s, statuses[s])]
    data = dict(mode=mode, requested=requested, gaps=registry, bookmarks=bookmarks, targets=targets,
                previous_tests=[b["test"] for b in old.values() if b["state"] != "bookmark"])
    if settings.research(config)["quota_only"]:
        import knowledge
        data["family"] = knowledge.overview(out)
    answer = await review.ask(out, config, tracker, "chair", PORTFOLIO, data)
    target = answer.get("target")
    if (requested or answer.get("action") != "return" or target not in targets
            or not all(exchange.concrete(answer.get(k)) for k in ("mechanism", "test", "reason"))
            or answer["test"] in data["previous_tests"]):
        return False
    saved = answer.get("bookmark")
    if not isinstance(saved, str) or saved not in bookmarks or bookmarks[saved]["target"] != target:
        saved = None
    lead = dict(bookmarks.get(saved, {}), target=target, gap_attempt=registry[target]["attempt"],
                mechanism=answer["mechanism"], test=answer["test"], reason=answer["reason"],
                state="bookmark")
    key = saved or review.digest([target, lead["gap_attempt"], lead["test"]])
    if old.get(key, {}).get("state") in ("declined", "dismissed"):
        return False
    return publish(state, config, key, lead)

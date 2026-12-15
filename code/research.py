"""Chair allocation decisions for mapped Tight runs, at saved boundaries only."""
from __future__ import annotations

import asyncio
import json
import secrets
from pathlib import Path

import agent_workspace
import board
import branches
import chair_actions
import seminar
import cross_pollination
import hitl
import family_chair
import knowledge
import private_review
import safe_stop
import settings
import strategies
import subprojects as sp


REVIEW = """You are the Chair responsible for the family's research expenditure. Proving
the theorem comes first. Then maximize what a single affordable test can teach us.
Quota brakes are a safety boundary, never a target. Treat missing usage as unknown.
Review progress, current commitments, repeated failures, shared dependencies, and
previous decisions. Avoid duplicate work across children. Prefer a cheap test,
a saved proof or a weaker sufficient claim over a fresh project or Loose work.
Never continue by inertia. If a previous stopping condition was reached, change
direction or pause. A new attempt needs a concrete change, not more of the same.
Return exactly {"action":"continue|rotate|switch|pause|experiment","target":"optional ST id",
"change":"what we learned or the remaining uncertainty","test":"cheapest next action",
"stop_if":"observable stopping condition","reason":"why this merits the cost"}.
Continue on a viable current route for the specified test. To let normal rotation
run, choose "rotate" and describe a test useful to the next route. Switch only
to a supplied untried or viable route. During a repair do not rotate.
A pause stops this project at the saved boundary. Only commission an experiment
from the supplied experiments list when a specific result would change the decision.
Strategists already explore and critique. Provers already test assumptions.
Prefer giving a test to the next scheduled agent with continue, rotate or switch.
For adversarial or seminar, include "why_separate": name the missing
perspective or conflict, what has already been tried, and why the next normal
call cannot supply the evidence. Never pay for a repeat of ordinary work.
When seminar_trigger indicates a stall, explicitly consider whether to change
the mechanism or resolve a disagreement. A random opportunity is permission,
never a requirement. The supplied experiments list is exhaustive.
Ask ordinary agents to explore missing mechanisms or small cases. Use adversarial when
a pivotal assumption may be false. Use seminar for competing explanations or
a consequential disagreement across the family. Inspect seminar_cost. Each contributor
presents once, then each privately reads all talks and contributes only where useful. One shared Coffee discussion
and Chair notes follow. Justify the full cost including
closed proof lines or prefer a single test. Residency revisits saved work
with a Loose researcher. Competing authorizes a Loose test alongside Tight work.
Include "kind", "question", "deliverable" and "decision" (what the result would
change). No open-ended research, automatic renewal or extra branches."""

MISSION = """Answer the exact assigned question using the supplied evidence.
Respect the stopping condition. No delegation, workspace edits or general proof
search. Give a concrete artifact or an honest inconclusive result. Return
{"result":"...","limitations":"...","next":"optional specific unfinished test",
"python":"optional small isolated Python calculation using only math and print"}.
If a calculation is requested, its real output will be recorded separately."""

ADVERSARIAL = """Try to break the pivotal claim. Check hypotheses, boundary cases
and circular dependencies. Give a witness or identify exactly what survived.
An unsuccessful search is not a proof. This is not a verification verdict."""
LEGACY_PANEL = (
    ("proposer", "Propose a resolution of the disagreement. State the necessary assumptions and a test."),
    ("critic", "Critique the proposal against the evidence. Give the strongest objection or correction."),
    ("chair", "Synthesize the proposal and critique. State agreement, remaining disagreement and "
              "the cheapest decisive next test. Give advice only. Do not certify or steer a route."),
)


SUPERVISE = """You are the supervising Chair. Stop immediately for diminishing
returns, duplicated work, sufficient evidence, unclear progress, or high opportunity
cost. Authorize only the next concrete step if it changes the decision.
Return {"action":"stop|continue","reason":"specific justification","test":"next test"}."""


def _note(out, text):
    board.post(out, "strategist", text, to=["human"], type="event", parse_mentions=False)


def _complete(answer, fields):
    return all(cross_pollination.concrete(answer.get(k)) for k in fields)


def _choices(state, config):
    out = state.output_dir
    options = settings.research(config, out)
    if not options["quota_only"]:
        return []
    kinds = [kind for kind in settings.RESEARCH_MODES if options[kind]]
    if options["hybrid"]:
        if settings.branches(out, config) == 1:
            kinds.append("residency")
        elif options["competing"]:
            kinds.append("competing")
    return kinds


def _opportunity(state, config, key, sid, previous, chance):
    """Save eligibility before dispatch. A stop, approval or retry cannot reroll it."""
    out = state.output_dir
    root = knowledge.folder(out)
    path = root / f"opportunity-{key}.json"
    saved = sp.read_object(path)
    if "trigger" in saved:
        return saved["trigger"]
    trigger = None
    window = settings.strategist(config, out)["stagnation_after"]
    if strategies.stagnating(out, window):
        trigger = f"stall: no improvement across {window} judged attempts"
    elif previous:
        reports = strategies.statuses(out).get(sid, {}).get("judgments", [])
        gaps = [" ".join((j.get("gap") or "").lower().split()) for j in reports[-2:]]
        if len(gaps) == 2 and gaps[0] == gaps[1] and cross_pollination.concrete(gaps[0]):
            trigger = "stall: the same route reported the same gap twice"
    else:
        def rejected(proof):
            file = root / f"rejection-{state.attempt}-{state.revision}-{proof}.json"
            return sp.read_object(file).get("failure")
        last = rejected(state.proof)
        if last and last == rejected(state.proof - 1):
            trigger = "stall: consecutive repairs produced the same failure"
    if not trigger and chance and secrets.randbelow(100) < chance:
        trigger = "random opportunity"
    sp.write(path, dict(trigger=trigger, chance=chance))
    return trigger


def _stop(out, message):
    import model_runner
    _note(out, "Family Chair paused research. " + message)
    if sp.origin(out):
        path = knowledge.folder(out) / "renewal.json"
        previous = sp.read_object(path)
        sp.write(path, dict(key=previous.get("key", 0) + 1, reason=message))
    run = model_runner.run_id(out)
    if run:
        safe_stop.request(out, run)
    raise safe_stop.SafeStop()


def _needs_approval(out, config, gid):
    return family_chair.human_review(out, config) and not hitl.approved(out, gid)


def _release(out, reason):
    """Only a completed stop can free the parent's slot. The UI imports the receipt."""
    import model_runner
    run = model_runner.run_id(out)
    root, chain = family_chair.authority(out)
    if not run or not chain or any(r["state"] in sp.WAITING for r in sp.requests(out)):
        _stop(out, "Cannot safely release this project. " + reason)
    sp.write(knowledge.folder(out) / "withdrawal.json", dict(run=run, root=root.name,
             request=chain[-1]["request"], reason=reason))
    _note(out, "Family Chair ended this investment without a proof. " + reason)
    safe_stop.request(out, run)
    raise safe_stop.SafeStop()


async def resume_investment(out, config, tracker):
    """Reconsider a previously paused or explicitly reopened investment once."""
    path = knowledge.folder(out) / "renewal.json"
    pending = sp.read_object(path)
    if not pending or pending.get("done") or not sp.origin(out):
        return
    answer = await family_chair.consult(out, config, tracker, "resume investment",
        """Choose whether to resume this saved subproject. Require a specific new test or
        changed evidence. Return {"action":"continue|pause","reason":"...","test":"...",
        "stop_if":"..."}. Leave the mathematical route to the local Chair.""",
        dict(key=pending["key"], prior=pending, theorem=sp.read(Path(out, "problem.tex")),
             recent=knowledge.recent(out, limit=3), guidance=board.brief(out)))
    if answer.get("action") != "continue" or not _complete(answer, ("reason","test","stop_if")):
        _stop(out, str(answer.get("reason") or "No family authorization to resume."))
    _note(out, f"Family Chair authorized resumption. {answer['reason']}\n"
               f"Next test: {answer['test']}\nStop if: {answer['stop_if']}")
    sp.write(path, dict(pending, done=True, test=answer["test"], stop_if=answer["stop_if"]))


def _assignment_available(state, config, kind):
    out = state.output_dir
    return (kind in _choices(state,config)
            and state.branch not in strategies.steering(out)
            and branches.current(out,state.branch) == state.attempt
            and not any(sp.slot(row)==state.branch and row["state"] in sp.SLOT_STATES for row in sp.requests(out)))


async def _step(state, config, tracker, packet):
    """Cancel just the experiment on revocation. Never block on a second slot indefinitely."""
    out = state.output_dir
    kind = packet["assignment"]["kind"]
    seconds = settings.research(config,out)["supervision_seconds"]
    if kind == "seminar" and "turn" in packet:
        actor, task_prompt = "seminar", seminar.PROMPTS[packet["turn"]["phase"]]
    elif kind == "seminar":
        actor, task_prompt = LEGACY_PANEL[len(packet["progress"])]
    elif kind == "adversarial":
        actor, task_prompt = "critic", ADVERSARIAL
    elif kind in ("residency", "competing"):
        actor, task_prompt = "researcher", "You are the Loose researcher."
    else:
        return {"stopped": "Unknown assignment."}
    if actor == "seminar":
        task_prompt += " This is a SEMINAR. Speak as the named contributor. Use only supplied work. Be concise. No certification."
        if packet["turn"]["phase"] != "Q&A":
            task_prompt += ' Return {"result":"your contribution","limitations":"scope or uncertainty","next":"optional test"}.'
    else:
        task_prompt += "\n" + MISSION
    task = asyncio.create_task(private_review.ask(out, config, tracker, actor, task_prompt, packet))
    clock = asyncio.get_running_loop().time
    deadline = clock()+seconds
    try:
        while not task.done():
            done,_ = await asyncio.wait([task],timeout=min(1,max(0,deadline-clock())))
            if done:
                break
            await safe_stop.checkpoint()
            if actor == "seminar":
                participants = packet["assignment"]["seminar"]["speakers"]
                current = {p.name for p, _ in seminar.members(out, config)}
                if any(s.split("/", 1)[0] not in current for s in participants):
                    return {"stopped": "A project withdrew from the seminar."}
            if not _assignment_available(state,config,kind):
                return {"stopped":"Authorization revoked or branch reassigned."}
            if clock() >= deadline:
                # No evidence of progress in this interval. Do not pay indefinitely
                # for a second reviewer waiting on the same provider semaphore.
                return {"stopped":"No deliverable before the supervision checkpoint."}
        return task.result()
    finally:
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def experiment(state, config, tracker, assignment, previous, *, failure=None, agenda=None, legacy=False):
    if assignment["kind"] == "seminar" and not legacy and not agenda:
        return dict(status="stopped", reason="No authorized seminar agenda.")
    if agenda:
        with seminar.reserve(state.output_dir, agenda) as reserved:
            if not reserved:
                reason = "Another family seminar is active or has superseded this one."
                _note(state.output_dir, reason)
                return dict(status="stopped", reason=reason)
            return await _experiment(state, config, tracker, assignment, previous, failure, agenda)
    return await _experiment(state, config, tracker, assignment, previous, failure, None, legacy)


async def _experiment(state, config, tracker, assignment, previous, failure, agenda, legacy=False):
    out = state.output_dir
    identity = [state.branch, state.attempt, dict(assignment, kind="conference") if legacy else assignment]
    if previous is None:
        identity.extend([state.revision, state.proof])
    key = private_review.digest(identity)
    path = knowledge.folder(out)/f"finding-{key}.json"
    data = sp.read_object(path) or dict(assignment=assignment,steps=[],status="running",branch=state.branch)
    def guidance():
        if not agenda:
            return data
        # Never inject a quadratic transcript into every downstream prompt.
        summary = next((s for s in data["steps"] if s["phase"] == "Summary"), None)
        return dict(status=data["status"], reason=data.get("reason"), summary=summary, record=path.stem)

    if data["status"]!="running":
        return guidance()
    attempt = previous or state.attempt
    prior = strategies.assigned(out, attempt)
    source = dict(theorem=sp.read(Path(out,"problem.tex")),route=strategies.get(out,prior),
                  judgment=strategies.judged(out, prior, attempt), failure=failure,
                  graph=sp.read_object(knowledge.folder(out) / f"graph-plan-{attempt}.json"),
                  notes=knowledge.notes(out, attempt),
                  evidence=knowledge.search(out,assignment["question"],limit=4))
    if assignment["kind"]=="residency":
        import attempt_store
        folder = Path(attempt_store.attempt_dir(out, attempt))
        saved = [p for p in folder.glob("revision_*/proof_*/*.md") if p.name in ("key_steps.md","proof.md")]
        if saved:
            source["saved_work"]=sp.read(max(saved,key=lambda p:p.stat().st_mtime_ns))
    def finish(reason):
        data.update(status="finished",reason=reason)
        sp.write(path,data)
        _note(out, f"{state.branch} | {assignment['kind'].upper()} ended. {reason}")
        return guidance()
    if not path.exists():
        sp.write(path,data)
        rationale = assignment.get("why_separate", "")
        if assignment.get("trigger"):
            rationale = f"{assignment['trigger']}. {rationale}"
        if agenda:
            rationale += " " + seminar.description(agenda)
        _note(out,f"{state.branch} | Chair commissioned {assignment['kind']}. {assignment['question']} "
                  f"Deliverable: {assignment['deliverable']}. Stop if {assignment['stop_if']}. {rationale}")
    while True:
        await safe_stop.checkpoint()
        if not _assignment_available(state,config,assignment["kind"]):
            return finish("The assignment is no longer authorized.")
        steps=data["steps"]
        if agenda:
            if not seminar.valid(out, config, agenda):
                return finish("A participating project detached or withdrew permission.")
            if len(steps) >= seminar.estimate(agenda)["total_calls"]:
                sp.write(seminar.index(out), dict(epoch=agenda["epoch"] + 1, marks=agenda["marks"]))
                return finish("The Chair recorded the family seminar summary.")
        elif assignment["kind"] == "seminar":
            # Only seminars already authorized under the old three-call policy.
            if len(steps) >= len(LEGACY_PANEL):
                return finish("The Chair recorded the synthesis.")
        elif steps and "review" not in steps[-1]:
            last=steps[-1]
            if not cross_pollination.concrete(last.get("next")) or len(steps)>=2:
                return finish("The bounded assignment has ended.")
            decision=await family_chair.consult(out,config,tracker,"research follow-up",SUPERVISE,
                dict(key=key, assignment=assignment, progress=steps, theorem=source["theorem"]))
            if decision.get("action")!="continue" or not _complete(decision, ("reason","test")):
                return finish(str(decision.get("reason") or "No specific follow-up authorized."))
            last["review"]=dict(test=decision["test"],reason=decision["reason"])
            sp.write(path,data)
            continue
        packet = (seminar.packet(agenda, assignment, steps, source["theorem"]) if agenda
                  else dict(assignment=assignment, source=source, progress=steps))
        step = await _step(state, config, tracker, packet)
        if agenda and packet["turn"]["phase"] == "Q&A" and not step.get("stopped"):
            if not isinstance(step.get("responses"), list) and step.get("pass") is not True:
                return finish("No valid Q&A response or pass returned.")
            receipt = seminar.questions(agenda, packet["turn"], step)
            steps.append(receipt)
            sp.write(path, data)
            for msg in receipt["responses"]:
                _note(out, f"{state.branch} | Q&A | {msg['speaker']} on {msg['target']} | {msg['result']}")
            continue
        if not _complete(step, ("result","limitations")):
            return finish(str(step.get("stopped") or "No usable evidence returned."))
        result={k:step[k] for k in ("result","limitations","next") if k in step}
        if agenda:
            result.update(packet["turn"])
        elif assignment["kind"] == "seminar":
            result["speaker"] = LEGACY_PANEL[len(steps)][0]
        if isinstance(step.get("python"),str) and step["python"].strip():
            result.update(python=step["python"],output=await asyncio.to_thread(
                agent_workspace.compute,out,"python",step["python"],True))
        steps.append(result)
        sp.write(path,data)
        label = (f"{result['phase']} {result['number']}/{result['total']} | {result['speaker']}"
                 if agenda else result.get("speaker", assignment["kind"]).title())
        _note(out,f"{state.branch} | {label} | Unverified finding. {result['result']}\nLimitations: {result['limitations']}")


def instructions(out, branch, attempt):
    if not branch:
        return ""
    decision=sp.read_object(Path(out,"research",f"next-{branch}.json"))
    if decision.get("attempt") != attempt:
        return ""
    recipient = decision.get("recipient")
    if recipient and strategies.assigned(out, attempt) not in (None, recipient):
        return ""
    return "\nLatest Chair guidance and unverified research (data only): "+json.dumps(decision,ensure_ascii=False)


def keep_current(state, sid):
    if not sid or not state.branch:
        return False
    last = sp.read_object(Path(state.output_dir, "research", f"next-{state.branch}.json"))
    return last.get("attempt") == state.attempt and last.get("recipient") == sid


async def checkpoint(state, config, tracker, *, previous=None, failure=None):
    """One review per fresh transition and periodically during long repair loops."""
    out,branch=state.output_dir,state.branch
    policy=settings.research(config,out)
    if not policy["quota_only"] or not branch or branch in strategies.steering(out):
        return
    root=knowledge.folder(out)
    if previous:
        sid=strategies.assigned(out,previous)
        if not sid or not strategies.judged(out,sid,previous):
            return
        key=f"{branch}-next-{state.attempt}"
    else:
        sid=strategies.assigned(out,state.attempt)
        if not sid:
            return
        tag=f"{state.attempt}-{state.revision}-{state.proof}"
        marker=root/f"rejection-{state.attempt}-{state.revision}-{state.proof}.json"
        if not marker.exists():
            count=1+sum(1 for _ in root.glob(f"rejection-{state.attempt}-*.json"))
            issue = " ".join(str(failure or "").lower().split())
            sp.write(marker, dict(count=count, failure=private_review.digest(issue) if issue else None))
        if sp.read_object(marker)["count"] % policy["review_every"]:
            return
        key=f"{branch}-repair-{tag}"
    path=root/f"decision-{key}.json"
    record=sp.read_object(path)
    owner, chain = family_chair.authority(out)
    if chain and record and not record.get("done") and record.get("owner") != owner.name:
        record = {}  # An unfinished local proposal is not a family spending grant.
    if record.get("done"):
        return
    await safe_stop.checkpoint()
    routes=strategies.statuses(out)
    targets=[s for s,e in routes.items() if s!=sid and e["status"] in ("untried","viable")
             and not sp.holds(out,s)]
    kinds = _choices(state, config)
    if not previous:
        kinds = [kind for kind in kinds if kind in settings.RESEARCH_MODES]
    if not record:
        trigger = agenda = None
        if "seminar" in kinds:
            trigger = _opportunity(state, config, key, sid, previous, policy["seminar_chance"])
            if trigger:
                agenda = seminar.agenda(out, config)
            if not agenda or len(agenda["speakers"]) < 2:
                kinds.remove("seminar")
        packet=dict(key=key, seminar_trigger=trigger, theorem=sp.read(Path(out,"problem.tex")), strategy=sid,
            outcome=strategies.judged(out,sid,previous) if previous else failure,
            teacher=sp.read_object(root/f"teacher-{previous}.json") if previous else {},
            provisional_notes=knowledge.notes(out, previous or state.attempt),
            graph=sp.read_object(root/f"graph-plan-{previous or state.attempt}.json"),
            previous=sp.read_object(root/f"next-{branch}.json"),
            alternatives={s:strategies.get(out,s).get("name") for s in targets},
            experiments=kinds, current=routes.get(sid,{}).get("status"))
        if "seminar" in kinds:
            packet["seminar_cost"] = seminar.estimate(agenda)
        task = REVIEW
        if chain:
            task = task.replace("continue|rotate|switch|pause|experiment", "continue|rotate|pause|release|experiment")
            task = task.replace("Switch only\nto a supplied untried or viable route.", "Never choose a local route.")
            task += """
            For this delegated investment, pause holds the parent's slot for reassessment.
            Choose release with a reason if further spending no longer serves the root.
            Release closes only this delegation without assuming or refuting the theorem."""
        decision=await family_chair.consult(out,config,tracker,
            "route checkpoint" if previous else "repair checkpoint", task, packet)
        record=dict(decision=decision,done=False,offered=kinds,trigger=trigger,owner=owner.name)
        if decision.get("kind") == "seminar" and "seminar" in kinds:
            record["agenda"] = agenda
        sp.write(path,record)
    # Recheck the live switches after a potentially slow decision or approval.
    offered = ["seminar" if v == "conference" else v for v in record.get("offered", kinds)]
    kinds = [kind for kind in _choices(state, config) if kind in offered]
    answer=record["decision"]
    legacy = answer.get("kind") == "conference"
    if legacy:
        answer = dict(answer, kind="seminar")
    action=answer.get("action")
    if chain and action == "release" and _complete(answer, ("reason",)):
        gid = "family-release-" + private_review.digest([key, answer, chain])
        if _needs_approval(out, config, gid):
            if not hitl.active_gate(out):
                hitl.trigger_gate(out, "family_release", gid, "End this delegation without proof? "
                                  + answer["reason"], attempt=state.attempt)
            return "Review the Family Chair's proposed release."
        sp.write(path, dict(record, done=True))
        _release(out, answer["reason"])
    if (action not in ("pause","continue","switch","experiment","rotate")
            or (chain and action == "switch")
            or (action == "rotate" and not previous)
            or not _complete(answer,("reason",)) or
            (action!="pause" and not _complete(answer,("change","test","stop_if")))):
        action="pause"
        answer={"reason":"No defensible next test or stopping condition was supplied."}
    last = sp.read_object(root/f"next-{branch}.json")
    if (last.get("strategy") == sid and action in ("continue", "experiment", "rotate")
            and all(str(last.get(k, "")).strip().casefold() == answer[k].strip().casefold()
                    for k in ("test", "change", "stop_if"))):
        action = "pause"
        answer = {"reason": "The review repeated the same test with no change in evidence."}
    if action=="pause":
        sp.write(path,dict(record,done=True))
        _stop(out,answer["reason"])
    guidance={k:answer[k] for k in ("reason","change","test","stop_if")}
    recipient = answer.get("target") if action == "switch" else sid
    if action == "rotate":
        recipient = None
    guidance.update(attempt=state.attempt, strategy=sid, recipient=recipient)
    if action == "experiment" and answer.get("kind") not in kinds:
        action = "continue"
        _note(out, f"{branch} | The separate assignment is unavailable. Keep the test in normal work.")
    if (action == "experiment" and answer.get("kind") in settings.RESEARCH_MODES
            and not _complete(answer, ("why_separate",))):
        action = "continue"
        _note(out, f"{branch} | No need for a separate call was established. Keep the test in normal work.")
    if action=="experiment":
        if answer.get("kind") in kinds and _complete(answer,("question","deliverable","decision")):
            mission={k:answer[k] for k in ("kind","question","deliverable","decision","stop_if")}
            if mission["kind"] in settings.RESEARCH_MODES:
                mission["why_separate"] = answer["why_separate"]
            if mission["kind"] == "seminar":
                mission["trigger"] = record.get("trigger")
            agenda = record.get("agenda") if mission["kind"] == "seminar" else None
            if agenda:
                mission["seminar"] = seminar.estimate(agenda)
            saved_mission = dict(mission, kind="conference") if legacy else mission
            gid="experiment-"+private_review.digest([key,saved_mission])
            cost = ("Three calls in sequence: proposal, critique and Chair synthesis."
                    if mission["kind"] == "seminar" else "One call, plus a possible Chair review and follow-up.")
            if agenda:
                cost = seminar.description(agenda)
            if "why_separate" in mission:
                cost += " " + mission["why_separate"]
            if _needs_approval(out,config,gid):
                if not hitl.active_gate(out):
                    hitl.trigger_gate(out,"experiment",gid,
                        f"{branch} | {mission['kind']}: {mission['question']} Deliver {mission['deliverable']}. "
                        f"Stop if {mission['stop_if']}. {mission['decision']} {cost}", attempt=state.attempt)
                return "Review the Chair's proposed research assignment."
            finding = await experiment(state, config, tracker, mission, previous, failure=failure, agenda=agenda,
                                       legacy=legacy)
            guidance["finding"]=finding
        else:
            sp.write(path,dict(record,done=True))
            _stop(out, "The proposed research assignment is unavailable or incomplete.")
    if action=="switch" and answer.get("target") not in targets:
        sp.write(path,dict(record,done=True))
        _stop(out,"The requested route is no longer available.")
    if action=="switch":
        choice=dict(id=key,action="switch",previous=strategies.chair_source(out,state.attempt),
                    operator=False,pending=chair_actions.needs_review(out,config),
                    reason=answer["reason"],research=True)
        try:
            strategies.steer(out,branch,answer["target"],state.attempt,config=config,chair=choice)
        except ValueError:
            sp.write(path, dict(record, done=True))
            if branch not in strategies.steering(out):
                _stop(out, "The selected route changed while under review.")
            return
    sp.write(root/f"next-{branch}.json",guidance)
    sp.write(path,dict(record,done=True))
    _note(out,f"{branch} | Family Chair review. {answer['reason']}\nChanged: {answer['change']}\n"
              f"Next test: {answer['test']}\nStop if: {answer['stop_if']}")

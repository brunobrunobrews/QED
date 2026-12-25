"""Orchestrator allocation decisions for mapped Tight runs, at saved boundaries only."""
from __future__ import annotations

from shared import prompt_text
import asyncio
import json
import os
import secrets
from pathlib import Path

from shared import agent_workspace
from shared import board
from shared import dialogue
from shared import interim_report
from modes.tight import branches
from modes.tight import chair_actions
from shared import seminar
from modes.tight import cross_pollination
from shared import hitl
from shared import family_chair
from shared import knowledge
from shared import private_review
from shared import safe_stop
from shared import settings
from modes.tight import strategies
from shared import subprojects as sp


LEGACY_PANEL = (
    ("proposer", "shared/seminar#legacy_proposal"),
    ("critic", "shared/seminar#legacy_critique"),
    ("chair", "shared/seminar#legacy_synthesis"),
)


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


def _stop(out, message, decision=None, recovery=None):
    from shared import model_runner
    interim_report.announce(out, message, decision, recovery)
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


def _release(out, reason, *, report=False, witness=""):
    """Only a completed stop can free the parent's slot. The UI imports the receipt."""
    from shared import model_runner
    run = model_runner.run_id(out)
    root, chain = family_chair.authority(out)
    if not run or not chain or any(r["state"] in sp.WAITING for r in sp.requests(out)):
        _stop(out, "Cannot safely release this project. " + reason)
    sp.write(knowledge.folder(out) / "withdrawal.json", dict(run=run, root=root.name,
             request=chain[-1]["request"], reason=reason, report=report, witness=witness))
    _note(out, ("Returning provisional evidence. " if report else "Family Orchestrator ended this investment without a proof. ") + reason)
    safe_stop.request(out, run)
    raise safe_stop.SafeStop()


async def resume_investment(out, config, tracker):
    """Reconsider a previously paused or explicitly reopened investment once."""
    path = knowledge.folder(out) / "renewal.json"
    pending = sp.read_object(path)
    if not pending or pending.get("done") or not sp.origin(out):
        return
    answer = await family_chair.consult(out, config, tracker, "resume investment",
        prompt_text.load("tight/orchestrator/renewal"),
        dict(key=pending["key"], prior=pending, theorem=sp.read(Path(out, "problem.tex")),
             recent=knowledge.recent(out, limit=3), guidance=board.brief(out)))
    if answer.get("action") != "continue" or not _complete(answer, ("reason","test","stop_if")):
        _stop(out, str(answer.get("reason") or "No family authorization to resume."))
    _note(out, f"Family Orchestrator authorized resumption. {answer['reason']}\n"
               f"Next test: {answer['test']}\nStop if: {answer['stop_if']}")
    sp.write(path, dict(pending, done=True, test=answer["test"], stop_if=answer["stop_if"]))


def _assignment_available(state, config, kind):
    out = state.output_dir
    if kind == "seminar" and getattr(state, "family_session", False):
        return settings.research(config, out)["seminar"]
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
        actor, task_prompt = "seminar", prompt_text.load(seminar.PHASE_PROMPTS[packet["turn"]["phase"]])
    elif kind == "seminar":
        actor, key = LEGACY_PANEL[len(packet["progress"])]
        task_prompt = prompt_text.load(key)
    elif kind == "adversarial":
        actor, task_prompt = "critic", prompt_text.load("roles/adversarial_reviewer#research")
    elif kind in ("residency", "competing"):
        actor, task_prompt = "researcher", prompt_text.load("roles/loose_researcher")
    else:
        return {"stopped": "Unknown assignment."}
    if actor == "seminar":
        task_prompt += " " + prompt_text.load("shared/seminar#participant")
        if packet["turn"]["phase"] != "Q&A":
            task_prompt += " " + prompt_text.load("shared/seminar#reply")
    else:
        task_prompt += "\n" + prompt_text.load("shared/research_assignment")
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


def session_plan(out, config, source, *, request=None, offered=None):
    """Keep the same roster across HITL, provider interruptions and Continue."""
    path = knowledge.folder(out) / ("agenda-" + private_review.digest(source) + ".json")
    saved = sp.read_object(path)
    plan = saved or offered or seminar.agenda(out, config)
    if request and "agents" in request:
        plan = seminar.select(out, plan, request["agents"])
    if plan is not saved:
        sp.write(path, plan)
    return plan


async def hold_seminar(out, config, tracker, question, agenda, source):
    """Use the regular family seminar in Hybrid and for explicit Board requests."""
    from types import SimpleNamespace
    if not settings.research(config, out)["seminar"]:
        raise ValueError("Seminar is disabled for this project.")
    if not isinstance(question, str) or not question.strip():
        raise ValueError("Supply a focused topic for the seminar.")
    if len(agenda["speakers"]) < 2:
        raise ValueError("A seminar needs at least two contributors with work to present.")
    mission = dict(kind="seminar", question=question, seminar=seminar.estimate(agenda),
                   deliverable="A synthesis and a test that changes the search",
                   stop_if="The shared Coffee and summary are complete", source=source)
    state = SimpleNamespace(output_dir=out, branch="family", attempt=0, revision=0,
                            proof=0, family_session=True)
    receipt = knowledge.folder(out) / ("seminar-result-" + private_review.digest(source) + ".json")
    result = sp.read_object(receipt)
    if not result:
        result = await experiment(state, config, tracker, mission, None, agenda=agenda)
        sp.write(receipt, result)
    summary = result.get("summary") or {}
    text = "\n".join(str(t) for t in (summary.get("result") or result.get("reason"),
                                        summary.get("limitations"), summary.get("next")) if t)
    board.post(out, "strategist", "Seminar · " + question + "\n" + text, to=["human"],
               parse_mentions=False, context={"chair_dispatch": source + "/summary"})
    return result


def rescue_action(out, config, reason, tried, source, *, hybrid=False):
    """Escalate an impasse once per mechanism. The next decision sees the actual result."""
    question = (prompt_text.load("tight/orchestrator/reconsider#challenge") + " " + reason)
    if "interview" not in tried:
        return dict(action="interview", agents=["teacher", "key_prover"], question=question)
    if "pollinate" not in tried:
        return dict(action="pollinate", n=3, question=question)
    if hybrid and "branches" not in tried:
        jobs = [dict(to="decomposer", question=prompt_text.load("tight/orchestrator/reconsider#reduction") + " " + question),
                dict(to="detail_prover", question=prompt_text.load("tight/orchestrator/reconsider#counterexample") + " " + question)]
        return dict(action="branches", jobs=jobs[:settings.parallel(config)["max_concurrent_agents"]])
    if "seminar" not in tried and settings.research(config, out)["seminar"]:
        agenda = session_plan(out, config, source)
        if len(agenda["speakers"]) >= 2:
            return dict(action="seminar", question=question)
    return None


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
        from modes.tight import attempt_store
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
        _note(out,f"{state.branch} | Orchestrator commissioned {assignment['kind']}. {assignment['question']} "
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
                return finish("The Orchestrator recorded the family seminar summary.")
        elif assignment["kind"] == "seminar":
            # Only seminars already authorized under the old three-call policy.
            if len(steps) >= len(LEGACY_PANEL):
                return finish("The Orchestrator recorded the synthesis.")
        elif steps and "review" not in steps[-1]:
            last=steps[-1]
            if not cross_pollination.concrete(last.get("next")) or len(steps)>=2:
                return finish("The bounded assignment has ended.")
            decision=await family_chair.consult(out,config,tracker,"research follow-up",prompt_text.load("tight/orchestrator/supervise"),
                dict(key=key, assignment=assignment, progress=steps, theorem=source["theorem"]))
            if decision.get("action")!="continue" or not _complete(decision, ("reason","test")):
                return finish(str(decision.get("reason") or "No specific follow-up authorized."))
            last["review"]=dict(test=decision["test"],reason=decision["reason"])
            sp.write(path,data)
            continue
        packet = (seminar.packet(agenda, assignment, steps, source["theorem"]) if agenda
                  else dict(assignment=assignment, source=source, progress=steps))
        if agenda and agenda.get("human_thread"):
            packet["human_contributions"]=[m["text"] for m in board.read_all(out)
                  if m["from"]=="human" and m.get("reply_to")==agenda["human_thread"] and m["context"].get("contribute")]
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


def review_task(chain, experiments=()):
    """The decision rules that apply now: experiment rules only when experiments are offered."""
    options = "tight/orchestrator/review_options#"
    actions = "child_actions" if chain else "root_actions"
    switch = "child_switch" if chain else "root_switch"
    text = prompt_text.load("tight/orchestrator/research_review#review",
                            actions=prompt_text.load(options + actions),
                            switch=prompt_text.load(options + switch))
    return text + ("\n" + prompt_text.load("tight/orchestrator/research_review#experiments") if experiments else "")


def orders(out):
    """Investigation order rules only when a proposal or an open question could be funded."""
    from modes.tight import investigations
    brief = knowledge.question_brief(out)
    if investigations.portfolio(out) or brief["unassigned"] or brief["still_open"]:
        return prompt_text.load("shared/investigations#orders")
    return prompt_text.load("tight/orchestrator/research_review#no_orders")


def instructions(out, branch, attempt):
    if not branch:
        return ""
    decision=sp.read_object(Path(out,"research",f"next-{branch}.json"))
    if decision.get("attempt") != attempt:
        return ""
    recipient = decision.get("recipient")
    if recipient and strategies.assigned(out, attempt) not in (None, recipient):
        return ""
    return "\nLatest Orchestrator guidance and unverified research (data only): "+json.dumps(decision,ensure_ascii=False)


def keep_current(state, sid):
    if not sid or not state.branch:
        return False
    last = sp.read_object(Path(state.output_dir, "research", f"next-{state.branch}.json"))
    return last.get("attempt") == state.attempt and last.get("recipient") == sid


async def _challenge(state, config, tracker, previous, failure, key, sid, path, record, answer, targets, chain):
    """Re-enter normal decision validation after each new result, including on Continue."""
    out, branch = state.output_dir, state.branch
    history = record.setdefault("recovery", [])
    reason = answer["reason"]
    source = "reconsider/" + key
    # A new first attempt is already authorized by normal route selection.
    current = strategies.statuses(out)
    if previous and not chain and any(current.get(s, {}).get("status") == "untried" for s in targets):
        record["try_untried"] = True
        decision = dict(action="rotate", reason="An untried route remains. " + reason,
                        change="The last approach stalled on " + sid,
                        test=prompt_text.load("tight/orchestrator/reconsider#test"),
                        stop_if=prompt_text.load("tight/orchestrator/reconsider#stop_if"))
    else:
        alternative = rescue_action(out, config, reason, {h["kind"] for h in history}, source)
        if not alternative:
            sp.write(path, dict(record, done=True))
            _stop(out, reason, answer, history)
        kind = alternative["action"]
        question = alternative["question"]
        agenda = session_plan(out, config, source) if kind == "seminar" else None
        details = seminar.description(agenda) if agenda else (
            "Teacher and Key Prover" if kind == "interview" else "Three random contributors and one closing turn")
        gid = "reconsider-" + private_review.digest([source, alternative, details])
        if _needs_approval(out, config, gid):
            if not hitl.active_gate(out):
                hitl.trigger_gate(out, "experiment", gid, f"{branch} · {kind.upper()} · {details}\n{question}",
                                  attempt=state.attempt)
            return "Review the proposed discussion before pausing."
        if agenda:
            result = await hold_seminar(out, config, tracker, question, agenda, source)
        else:
            result = await dialogue.discuss(out, config, tracker, "strategist", kind, alternative, source)
        history.append(dict(kind=kind, result=result))
        await safe_stop.checkpoint()
        if branch in strategies.steering(out) or family_chair.authority(out)[1] != chain:
            return
        offered = [k for k in record.get("offered", []) if k != "seminar"]
        task = review_task(chain, offered) + "\n" + orders(out)
        task += "\n" + prompt_text.load("shared/investigations#tight") + "\n" + prompt_text.load("shared/research_projects#tight") + "\n" + prompt_text.load("tight/orchestrator/reconsider#review")
        if chain:
            task += " " + prompt_text.load("tight/orchestrator/reconsider#delegated")
        decision = await family_chair.consult(out, config, tracker, "pause challenge", task,
            dict(key=key, strategy=sid, prior=answer, discussions=history, alternatives=targets,
                 experiments=[k for k in record.get("offered", []) if k != "seminar"],
                 outcome=failure, repair=not previous))
        # A meeting that just finished cannot be commissioned again at the same boundary.
        record["offered"] = [k for k in record.get("offered", []) if k != "seminar"]
    sp.write(path, dict(record, decision=decision))
    return await checkpoint(state, config, tracker, previous=previous, failure=failure)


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
    from modes.tight import investigations
    from shared import research_projects as rp
    if not record:
        investigations.reconcile(out)
        trigger = agenda = None
        if "seminar" in kinds:
            trigger = _opportunity(state, config, key, sid, previous, policy["seminar_chance"])
            if trigger:
                agenda = seminar.agenda(out, config)
            if not agenda or len(agenda["speakers"]) < 2:
                kinds.remove("seminar")
        await rp.reconnect(out,config,tracker)
        packet=dict(key=key, projects=rp.portfolio(out), investigations=investigations.portfolio(out), seminar_trigger=trigger, theorem=sp.read(Path(out,"problem.tex")), strategy=sid,
            outcome=strategies.judged(out,sid,previous) if previous else failure,
            teacher=sp.read_object(root/f"teacher-{previous}.json") if previous else {},
            provisional_notes=knowledge.notes(out, previous or state.attempt),
            graph=sp.read_object(root/f"graph-plan-{previous or state.attempt}.json"),
            previous=sp.read_object(root/f"next-{branch}.json"),
            alternatives={s:strategies.get(out,s).get("name") for s in targets},
            experiments=kinds, current=routes.get(sid,{}).get("status"))
        if "seminar" in kinds:
            packet["seminar_cost"] = seminar.estimate(agenda)
        task = review_task(chain, kinds) + "\n" + orders(out)
        task += "\n" + prompt_text.load("shared/investigations#tight") + "\n" + prompt_text.load("shared/research_projects#tight")
        if chain:
            task += "\n" + prompt_text.load("tight/orchestrator/review_options#delegated")
        if "seminar" in kinds:
            task += "\n" + prompt_text.load("shared/seminar#selection")
        decision=await family_chair.consult(out,config,tracker,
            "route checkpoint" if previous else "repair checkpoint", task, packet)
        record=dict(decision=decision,done=False,offered=kinds,trigger=trigger,owner=owner.name)
        if decision.get("kind") == "seminar" and "seminar" in kinds:
            try:
                record["agenda"] = (seminar.select(out, agenda, decision["agents"])
                                    if "agents" in decision else agenda)
            except ValueError as exc:
                record["seminar_error"] = str(exc)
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
            return "Review the Family Orchestrator's proposed release."
        sp.write(path, dict(record, done=True))
        _release(out, answer["reason"])
    if (action not in ("pause","continue","switch","experiment","rotate")
            or (chain and action == "switch")
            or (action == "rotate" and not previous)
            or not _complete(answer,("reason",)) or
            (action!="pause" and not _complete(answer,("change","test","stop_if")))):
        # Malformed output or a request to exceed family authority is a control error.
        # Never interpret it as authorization for additional model spending.
        sp.write(path, dict(record, done=True))
        _stop(out, "No defensible next test or stopping condition was supplied.", answer, record.get("recovery"))
    last = sp.read_object(root/f"next-{branch}.json")
    if (last.get("strategy") == sid and action in ("continue", "experiment", "rotate")
            and not record.get("try_untried")
            and all(str(last.get(k, "")).strip().casefold() == answer[k].strip().casefold()
                    for k in ("test", "change", "stop_if"))):
        action = "pause"
        answer = {"reason": "The review repeated the same test with no change in evidence."}
    async def challenge(proposal):
        return await _challenge(state, config, tracker, previous, failure, key, sid, path,
                                record, proposal, targets, chain)
    if action == "pause":
        return await challenge(answer)
    guidance={k:answer[k] for k in ("reason","change","test","stop_if")}
    recipient = answer.get("target") if action == "switch" else sid
    if action == "rotate":
        recipient = None
    guidance.update(attempt=state.attempt, strategy=sid, recipient=recipient)
    if action == "experiment" and record.get("seminar_error"):
        action = "continue"
        _note(out, f"{branch} | Seminar skipped. " + record["seminar_error"])
    if action == "experiment" and answer.get("kind") not in kinds:
        action = "continue"
        _note(out, f"{branch} | The separate assignment is unavailable. Keep the test in normal work.")
    if (action == "experiment" and answer.get("kind") in settings.RESEARCH_MODES
            and not _complete(answer, ("why_separate",))):
        action = "continue"
        _note(out, f"{branch} | No need for a separate call was established. Keep the test in normal work.")
    if action == "continue" and answer.get("project"):
        guidance["project"] = await rp.commission(out, config, tracker, answer["project"], "tight/"+key,
                                                  branch or "b1", family_decision=True)
    elif action == "continue" and answer.get("orders"):
        gid = "investigations-" + private_review.digest([key, answer["orders"]])
        if _needs_approval(out, config, gid):
            if not hitl.active_gate(out):
                hitl.trigger_gate(out, "investigations", gid, json.dumps(answer["orders"],ensure_ascii=False),
                                  attempt=state.attempt)
            return "Review proposed investigations."
        reports = await investigations.run(out, config, tracker, "tight/"+key, answer["orders"], branch)
        guidance["investigations"] = reports
        if isinstance(reports, dict) and reports.get("error"):
            _note(out, "Investigation declined. " + reports["error"])
        else:
            board.post(out, "strategist", json.dumps(reports, ensure_ascii=False),
                       to=["decomposer","provers","regulator"], parse_mentions=False,
                       context={"chair_dispatch":gid+"/reports"})
    if action=="experiment":
        if answer.get("kind") in kinds and _complete(answer,("question","deliverable","decision")):
            mission={k:answer[k] for k in ("kind","question","deliverable","decision","stop_if")}
            if mission["kind"] in ("residency", "competing") and os.environ.get("QED_HARNESS"):
                # Legacy switches fund a real Loose child in the originating slot.
                order = dict(question=mission["question"], context=mission["decision"],
                             success=mission["deliverable"]+" · "+mission["stop_if"],
                             mode="loose", owner="key_prover", consumers=[sid], reason=answer["reason"])
                guidance["project"] = await rp.commission(out,config,tracker,order,"tight/"+key,
                                                          branch,family_decision=True)
                sp.write(root/f"next-{branch}.json",guidance)
                sp.write(path,dict(record,done=True))
                return
            if mission["kind"] in settings.RESEARCH_MODES:
                mission["why_separate"] = answer["why_separate"]
            if mission["kind"] == "seminar":
                mission["trigger"] = record.get("trigger")
            agenda = record.get("agenda") if mission["kind"] == "seminar" else None
            if agenda:
                mission["seminar"] = seminar.estimate(agenda)
            saved_mission = dict(mission, kind="conference") if legacy else mission
            gid="experiment-"+private_review.digest([key,saved_mission])
            cost = ("Three calls in sequence: proposal, critique and Orchestrator synthesis."
                    if mission["kind"] == "seminar" else "One call, plus a possible Orchestrator review and follow-up.")
            if agenda:
                cost = seminar.description(agenda)
            if "why_separate" in mission:
                cost += " " + mission["why_separate"]
            if _needs_approval(out,config,gid):
                if not hitl.active_gate(out):
                    hitl.trigger_gate(out,"experiment",gid,
                        f"{branch} | {mission['kind']}: {mission['question']} Deliver {mission['deliverable']}. "
                        f"Stop if {mission['stop_if']}. {mission['decision']} {cost}", attempt=state.attempt)
                return "Review the Orchestrator's proposed research assignment."
            finding = await experiment(state, config, tracker, mission, previous, failure=failure, agenda=agenda,
                                       legacy=legacy)
            guidance["finding"]=finding
        else:
            return await challenge(dict(answer, reason="The proposed research assignment is incomplete."))
    if action=="switch" and answer.get("target") not in targets:
        return await challenge(dict(answer, reason="The requested route is no longer available."))
    if action=="switch":
        choice=dict(id=key,action="switch",previous=strategies.chair_source(out,state.attempt),
                    operator=False,pending=chair_actions.needs_review(out,config),
                    reason=answer["reason"],research=True)
        try:
            strategies.steer(out,branch,answer["target"],state.attempt,config=config,chair=choice)
        except ValueError:
            if branch not in strategies.steering(out):
                return await challenge(dict(answer, reason="The selected route changed while under review."))
            sp.write(path, dict(record, done=True))
            return
    sp.write(root/f"next-{branch}.json",guidance)
    sp.write(path,dict(record,done=True))
    _note(out,f"{branch} | Family Orchestrator review. {answer['reason']}\nChanged: {answer['change']}\n"
              f"Next test: {answer['test']}\nStop if: {answer['stop_if']}")

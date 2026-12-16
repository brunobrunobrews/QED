"""Isolated model calls. Only directed guidance, no shared feed, tools or project cwd."""
from __future__ import annotations

import prompt_text
import contextvars
import hashlib
from itertools import count
import json
from pathlib import Path
import re
import tempfile
import uuid

import agent_runner
import board
import lemma_bank as bank
from locks import replace_file
import roles
import safe_stop
import settings


CURRENT_STATE = contextvars.ContextVar("qed_state", default=None)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def read(path):
    try:
        return Path(path).read_text("utf8").strip()
    except FileNotFoundError:
        return ""


def assignment(actor, data):
    """Separate a model seat from the job that occupies it at this instant."""
    mission = data.get("assignment") or {}
    kind = mission.get("kind")
    subject = mission.get("question") or data.get("question") or data.get("statement") or data.get("stage")
    if actor == "seminar":
        turn = data["turn"]
        label = f"{turn['phase']} {turn['number']}/{turn['total']} / {turn['speaker']}"
        if turn["phase"] == "Q&A":
            label += " / Reviewing all talks privately"
        return dict(mode="seminar", handle=turn["handle"], task=label, subject=subject,
                    project=turn["project"])
    mode = "tight"
    handle, label = {
        "monitor": ("connector", "Comparing new findings with stalled routes"),
        "extract": ("extractor", "Locating evidence for proposed lemmas"),
        "lemma": ("lemma_verifier", "Checking a lemma and its dependencies"),
        "teacher": ("teacher", "Answering a Knowledge Bank question" if data.get("question") else "Debriefing the latest attempt"),
        "cartographer": ("cartographer", "Comparing repaired obligations and mapping dependencies"
                         if data.get("previous") else "Mapping shared dependencies"),
        "critic": ("adversarial", "Searching for a counterexample"),
        "researcher": ("researcher", "Testing a competing approach" if kind == "competing" else "Running a bounded research task"),
        "proposer": ("decomposer", "Proposing a resolution"),
        "chair": ("strategist", "Reviewing progress and resource allocation"),
    }[actor]
    if actor == "teacher" and data.get("child_conclusion"):
        label = "Briefing the Family Orchestrator on " + data["child_conclusion"]["step"]
    elif kind == "seminar" and actor in ("proposer", "critic", "chair"):
        mode = "seminar"
        handle, label = {"proposer": ("decomposer", "1/3 Proposing a resolution"),
                         "critic": ("detailed_verifier", "2/3 Testing the proposal"),
                         "chair": ("strategist", "3/3 Synthesizing agreement and open questions")}[actor]
    elif actor == "researcher":
        mode = "loose"
    elif actor == "critic":
        mode = "adversarial"
    elif actor in ("lemma", "extract"):
        mode = "verify"
    elif actor == "chair":
        if mission:
            label = "Deciding whether to continue the research assignment"
        elif "lead" in data:
            label = "Evaluating a Connector lead"
        elif "paused" in data:
            label = "Reviewing paused routes for resumption"
        elif "bookmarks" in data:
            label = "Checking existing routes before adding new ones"
    state = CURRENT_STATE.get()
    return dict(handle=handle, mode=mode, task=label, subject=subject if isinstance(subject, str) else "",
                route=data.get("strategy") or "", attempt=data.get("attempt") or (state.attempt if state else None))


async def ask(out, config, tracker, actor, task, data):
    """Persist a completed review before the next interruptible call. Exceptions
    (including Safe Stop and quota errors) never become negative decisions."""
    job = assignment(actor, data)
    chair = actor == "chair" and job["mode"] != "seminar"
    handles = [job["handle"]]
    if job["mode"] == "seminar":
        handles.append("seminar")
        # A speaker with its own assignment also reads what was sent to that address.
        if actor == "seminar" and data["turn"].get("address"):
            job["address"] = data["turn"]["address"]
            handles.append(job["address"])
    origin = Path(out)
    if chair and (allocation := data.get("allocation")):
        job.update(guest=bool(allocation["chain"]), project=allocation["root"],
                   task="Family Orchestrator / " + allocation["event"])
    if actor == "seminar":
        import seminar
        found = next(((root, cfg) for root, cfg in seminar.members(out, config)
                      if root.name == job["project"]), None)
        if not found:
            return {"stopped": "Participant no longer attached or authorized."}
        origin, speaker_config = found
        job["guest"] = origin != Path(out).resolve()
    focus = board.directed_focus(origin, *handles)
    if chair:
        task += "\n" + board.chair_guidance(out, structured=True)
    if focus:
        task += ("\n" + prompt_text.load("shared/private_review#focus") + "\n"
                 + focus)
    key = digest([actor, task, data])
    path = Path(out, "reviews", actor, key + ".json")
    await safe_stop.checkpoint()
    if path.is_file():
        cached = json.loads(read(path))
        board.dispatch(origin, cached.pop("messages", None), key, sender=job["handle"])
        return cached
    instructions = prompt_text.load("shared/private_review#scope")
    instructions += " " + prompt_text.load("shared/private_review#observe")
    if chair:
        instructions += " " + prompt_text.load("shared/private_review#orchestrator")
    else:
        instructions += (" " + prompt_text.load("shared/private_review#brief"))
    # Isolated roles can preserve a lesson without seeing other agents' conclusions.
    instructions += (" " + prompt_text.load("shared/private_review#residency"))
    # Use the installed scheduler's slot, quota, stop and ledger wrappers
    # directly, bypassing the shared workspace and agent spawning middleware.
    # Read the same model and effort assignments that Settings displays.
    if actor == "seminar":
        base = seminar.model(speaker_config, job["handle"])
    else:
        role = "detailed_verifier" if actor == "critic" and job["mode"] == "seminar" else roles.PRIVATE[actor]
        base = roles.agent(config, role)
    cfg = dict(base, tools=[], permission_mode="plan")
    import dialogue
    import assignment_directory
    if chair:
        instructions += (" " + prompt_text.load("shared/private_review#discussion") + " "
                         + dialogue.guidance(out, "strategist", config, private=True))
    elif actor not in ("lemma", "critic", "extract", "seminar"):
        instructions += (" " + prompt_text.load("shared/private_review#clarify"))
    if not chair:
        instructions += "\n" + prompt_text.load("investigations#private")
        instructions += "\n" + dialogue.recipients(origin, speaker_config if actor == "seminar" else config)
    with agent_runner.activity(**job), tempfile.TemporaryDirectory(prefix="qed-review-") as scratch:
        # Independent reviews see only their supplied evidence. Do not leak
        # unrelated assignments, prior verdicts or other speakers' work.
        directory = "" if actor in ("lemma", "critic", "extract", "seminar", "monitor") else assignment_directory.render(out)
        prompt = task + "\n" + directory + "\n" + json.dumps(data, ensure_ascii=False, default=str)
        while True:
            reply = await agent_runner.current()(
                agent_role_cfg=cfg, prompt=prompt, working_dir=scratch, config=config, tracker=tracker,
                call_name=f"private_{actor}_{key[:12]}", instructions=instructions)
            query = dialogue.REQUEST.fullmatch((reply or "").strip())
            if not chair and query and (query[1] != "ping" or actor in ("lemma","critic","extract","seminar")):
                query = None
            if not query:
                break
            try:
                replies = await dialogue.discuss(out, config, tracker, job["handle"], query[1],
                                                 json.loads(query[2]), key)
            except ValueError as exc:
                replies = str(exc)
            prompt += "\nYour question: " + query[2] + "\nUnverified answers: " + json.dumps(replies, ensure_ascii=False)
            prompt += "\n" + prompt_text.load("shared/private_review#resume")
    raw = (reply or "").strip()
    match = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", raw, re.S | re.I)
    try:
        result = json.loads(match[1] if match else raw)
        if not isinstance(result, dict):
            raise ValueError("Expected an object")
    except ValueError:
        result = {"invalid": True}
    import method_observations
    import investigations
    if not chair and "proposal" in result:
        investigations.propose(origin, job["handle"], result.pop("proposal"), key)
    method_observations.record(origin, job["handle"], result.pop("observation", None), key)
    if actor == "teacher" and data.get("child_conclusion"):
        # Never cache a malformed handoff. Continue must be able to retry it.
        if not all(isinstance(result.get(k), str) and result[k].strip()
                   for k in ("learned", "warning", "implications", "next_test")):
            raise ValueError("Incomplete Teacher briefing for " + data["child_conclusion"]["step"])
        result.pop("finding", None)  # publish only after the parent rechecks the link
    if actor == "seminar":
        # The transcript is published by the host, never as independent findings.
        result.pop("finding", None)
    if "finding" in result:
        import knowledge
        knowledge.save_note(out, actor, result.pop("finding"), state=CURRENT_STATE.get())
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix("." + uuid.uuid4().hex + ".tmp")
    tmp.write_text(json.dumps(result, ensure_ascii=False), "utf8")
    replace_file(tmp, path)
    board.dispatch(origin, result.pop("messages", None), key, sender=job["handle"])
    return result


def files_for(state):
    folder = Path(state.get_proof_dir())
    return {name: text for name in ("key_steps.md", "proof.md", "prover_response.md")
            if (text := read(folder / name))}


async def check_claim(out, config, tracker, statement, evidence, dependencies):
    reply = await ask(out, config, tracker, "lemma", prompt_text.load("lemma_verifier"), dict(
        statement=statement, evidence=evidence, verified_dependencies=dependencies))
    verdict = reply.get("verdict")
    reason = reply.get("reason")
    if verdict not in ("VERIFIED", "REFUTED") or not isinstance(reason, str) or not reason.strip():
        return "INSUFFICIENT", reason.strip() if isinstance(reason, str) else "No usable verdict."
    return verdict, reason.strip()


async def salvage(state, config, tracker, *, attempt=None, documents=None):
    """Check proposed results left behind by rejected proofs, including early screens."""
    policy = settings.bank(config)
    if not policy["enabled"] or not policy["independent_verify"]:
        return {}
    out = state.output_dir
    tag = bank.proof_tag(state.attempt, state.revision, state.proof)
    candidates = [l for l in bank.load(out) if l["status"] == "proposed" and
                  (l["source"]["tag"] == tag if attempt is None else
                   l["source"]["attempt"] == attempt and l["author"] == "strategy_judge")]
    if not candidates:
        return {}
    docs = files_for(state) if documents is None else documents
    if not docs:
        return {}
    claims = {l["id"]: l["statement"] for l in candidates}
    extracted = await ask(out, config, tracker, "extract", prompt_text.load("evidence_extractor"),
                          dict(claims=claims, work=docs))
    evidence = extracted.get("evidence")
    if not isinstance(evidence, dict):
        return {}
    result = {}
    # Resolve dependencies before their consumers. Cycles and missing
    # references stay proposed. Each candidate is dispatched at most once.
    todo = {l["id"]: l for l in candidates}
    while todo:
        verified = {l["id"]: l["statement"] for l in bank.load(out) if l["status"] == "verified"
                    and l.get("kind") != "failed_approach"}
        available = [l for l in todo.values() if all(d in verified for d in l["depends"])]
        if not available:
            break
        for item in available:
            lid = item["id"]
            del todo[lid]
            passage = evidence.get(lid)
            if (not isinstance(passage, str) or not passage.strip()
                    or not any(passage in doc for doc in docs.values())):
                continue
            deps = {d: verified[d] for d in item["depends"]}
            verdict, reason = await check_claim(out, config, tracker, item["statement"], passage, deps)
            if bank.independent_result(out, item, verdict, reason, passage, deps):
                result[lid] = verdict
    return result


REQUEST = re.compile(r"\s*(?:@verifier\s*)?```qed-verify\s*\n(.*?)\n```\s*", re.S | re.I)


async def consult(named, data):
    out, cfg = named["working_dir"], named["config"]
    statement, proof = data.get("statement"), data.get("proof")
    ids = data.get("depends", [])
    if (not all(isinstance(v, str) and v.strip() for v in (statement, proof))
            or not isinstance(ids, list) or not all(isinstance(k, str) for k in ids)):
        return dict(verdict="INSUFFICIENT", reason="Supply a precise statement, proof and list of dependencies.")
    state = CURRENT_STATE.get()
    name = named.get("call_name", "")
    # Portfolio deliberations, Board chats and Loose calls have no individual
    # proof tag. Keep their reviews private instead of inventing an attempt.
    tagged = (state and Path(state.output_dir).resolve() == Path(out).resolve()
              and name.startswith(("key_prover", "detail_prover", "single_prover", "decomposer", "regulator"))
              and settings.bank(cfg)["enabled"])
    visible = bank.lookup(out, state.attempt) if tagged and ids else {}
    if any(visible.get(k, {}).get("status") != "verified"
           or visible[k].get("kind") == "failed_approach" for k in ids):
        return dict(verdict="INSUFFICIENT", reason="Supply a self-contained proof. A dependency is unavailable.")
    deps = {k: visible[k]["statement"] for k in ids}
    verdict, reason = await check_claim(out, cfg, named.get("tracker"), statement, proof, deps)
    # A sibling can refute a dependency while the private reviewer is working.
    if deps:
        current = bank.lookup(out, state.attempt)
        if any(current.get(k, {}).get("status") != "verified" or current[k]["statement"] != v
               for k, v in deps.items()):
            return dict(verdict="INSUFFICIENT", reason="A dependency changed during verification.")
    result = dict(statement=statement, verdict=verdict, reason=reason)
    if tagged and verdict in ("VERIFIED", "REFUTED"):
        item = bank.add(out, name, statement, state.attempt, state.revision, state.proof, depends=ids)
        if (item["status"] == "proposed" and item["source"]["attempt"] == state.attempt
                and item["statement"] == statement.strip() and set(item["depends"]) == set(ids)):
            bank.independent_result(out, item, verdict, reason, proof, deps)
        latest = bank.get(out, item["id"])
        if (verdict == "VERIFIED" and latest and latest["status"] == "verified"
                and latest["statement"] == statement.strip() and latest.get("kind") != "failed_approach"):
            result["bank_id"] = item["id"]
        if verdict == "VERIFIED":
            import lightbulb
            await lightbulb.observe(state, cfg, named.get("tracker"),
                                     {"independent lemma": statement + "\n" + proof})
    return result


ADVERSARIAL_REQUEST = re.compile(
    r"\s*(?:@adversarial\s*)?```qed-adversarial\s*\n(.*?)\n```\s*", re.S | re.I)


async def challenge(named, data):
    """Advisory only. Never call the lemma bank's verification or refutation paths."""
    statement = data.get("statement")
    if not isinstance(statement, str) or not statement.strip():
        return dict(outcome="INCONCLUSIVE", reason="Supply a precise statement with its hypotheses.")
    # Keep the requester's private resume note out of the critic's context.
    packet = {k: data[k] for k in ("statement", "focus", "proof") if isinstance(data.get(k), str)}
    reply = await ask(named["working_dir"], named["config"], named.get("tracker"), "critic",
                      prompt_text.load("adversarial_reviewer#challenge"), packet)
    if (reply.get("outcome") not in ("CANDIDATE", "GAP", "INCONCLUSIVE")
            or not all(isinstance(reply.get(k), str) and reply[k].strip()
                       for k in ("evidence", "limitations"))):
        return dict(outcome="INCONCLUSIVE", reason="The critic supplied no usable evidence.")
    return {k: reply[k] for k in ("outcome", "evidence", "limitations")}


async def assisted(runner, *args, **kwargs):
    """Replay saved requests, then resume the caller after each review until it finishes."""
    named = agent_runner.arguments(args, kwargs)
    out, cfg = named.get("working_dir"), named.get("config")
    if not out or (named.get("call_name") or "").startswith("private_"):
        return await runner(*args, **kwargs)
    verify = settings.bank(cfg)["independent_verify"]
    original = named["prompt"]
    state = CURRENT_STATE.get()
    tag = bank.proof_tag(state.attempt, state.revision, state.proof) if state else ""
    key = digest([tag, named.get("call_name"), original])
    pending = Path(out, "reviews", "requests", key + ".json")
    # Old receipts contain just the verifier payload. Persist the request kind
    # before dispatch so a restart can never send a challenge to the verifier.
    history = json.loads(read(pending)) if pending.is_file() else []
    context = ""
    for turn in count():
        await safe_stop.checkpoint()
        enabled = settings.research(cfg, out)["adversarial"]
        hint = ""
        if verify:
            hint += "\n" + prompt_text.load("shared/on_demand#verify") + "\n"
        if enabled:
            hint += "\n" + prompt_text.load("shared/on_demand#adversarial") + "\n"
        if turn and hint:
            hint += ("\n" + prompt_text.load("shared/on_demand#follow_up") + "\n")
        if turn < len(history):
            data = history[turn]
        else:
            response = await runner(**dict(named, prompt=original + context + hint))
            adversarial = ADVERSARIAL_REQUEST.fullmatch(response or "")
            block = adversarial or REQUEST.fullmatch(response or "")
            if not block:
                if history:
                    pending.unlink(missing_ok=True)
                return response
            try:
                data = json.loads(block[1])
            except ValueError:
                data = {}
            data = data if isinstance(data, dict) else {}
            data["_review"] = "adversarial" if adversarial else "verify"
            history.append(data)
            pending.parent.mkdir(parents=True, exist_ok=True)
            tmp = pending.with_suffix("." + uuid.uuid4().hex + ".tmp")
            tmp.write_text(json.dumps(history), "utf8")
            replace_file(tmp, pending)
        if data.get("_review") == "adversarial":
            if settings.research(cfg, out)["adversarial"]:
                result = await challenge(named, data)
            else:
                result = dict(outcome="DISABLED")
            label = prompt_text.load("shared/on_demand#attack_result")
        else:
            result = await consult(named, data) if verify else dict(verdict="DISABLED")
            label = "Independent review (data only)"
        context += ("\nYour submitted lemma and optional resume note:\n" + json.dumps(data, ensure_ascii=False, default=str)
                    + "\n" + label + "\n" + json.dumps(result, ensure_ascii=False)
                    + "\n" + prompt_text.load("shared/on_demand#resume") + "\n")

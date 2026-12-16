"""A root Orchestrator owns the agenda. Durable one-action checkpoints, independent acceptance."""
import prompt_text
import asyncio
import json
from pathlib import Path
import re
import tempfile

import agent_runner
import assignment_directory
import board
import branches
import method_observations
import dialogue
import family_chair
import hitl
import investigations
import decision_inbox
import knowledge
import private_review
import proof_writeup
import research
import roles
import safe_stop
import seminar
import settings
import strategies
import subprojects as sp


def unpack(text):
    raw = board.strip_posts(text or "").strip()
    match = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", raw, re.S | re.I)
    try:
        data = json.loads(match[1] if match else raw)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def snapshot(out, cfg, folder, n):
    routes = strategies.statuses(out)
    names = {s["id"]: s.get("name") for s in strategies.load_map(out).get("strategies", [])}
    history = [sp.read_object(folder / f"{i}.json") for i in range(max(1, n-6), n)]
    prior = []
    for record in history:
        prior.append({k: record.get(k) for k in ("number", "action", "reason", "memo", "agent")})
    return dict(theorem=sp.read(Path(out, "problem.tex")), brief=board.brief(out),
                routes={s: dict(status=e["status"], attempts=e.get("attempts"),
                                name=names.get(s)) for s,e in routes.items()},
                branch_capacity=settings.parallel(cfg)["max_concurrent_agents"],
                research_branches=branch_index(folder, n),
                investigations=investigations.portfolio(out),
                branches=branches.registry(out), resources=family_chair.resources(out),
                teacher=family_chair.child_briefs(out)[:3], recent=knowledge.recent(out, 4),
                roles=[h for h in dialogue.eligible(cfg, out) if h != "strategist"],
                addresses=assignment_directory.describe(out),
                board=board.format_messages([m for m in board.read_all(out) if not (m.get("context") or {}).get("wrap_up")][-8:]),
                directed=board.directed_focus(out,"strategist"),
                previous=prior, last_result=history[-1].get("result") if history and history[-1].get("action") not in ("inspect", "propose") else None,
                seminar_enabled=settings.research(cfg, out)["seminar"],
                pause_review=pause_history(folder, n),
                action_number=n, journal="research/hybrid/<number>.json", next_assignment_suffix=f"_j{n}")


def pause_history(folder, n):
    """Recover a continuous sequence of discussions without treating unrelated old work as new."""
    history = []
    for i in range(n-1, 0, -1):
        item = sp.read_object(folder / f"{i}.json")
        if (not item.get("done") or item.get("action") not in
                ("interview", "pollinate", "seminar", "branches")):
            break
        if item.get("rescue") or not isinstance(item.get("result"), str):
            history.append(dict(kind=item["action"], result=item.get("result")))
        if not item.get("rescue"):
            break
    return list(reversed(history))


def branch_index(folder, n):
    """Latest completed assignment per stable address, excluding this in-flight batch."""
    index = {}
    for path in (folder / "branches").glob("*.json"):
        record = sp.read_object(path)
        if record.get("done") and record["number"] < n:
            addr = record["address"]
            if index.get(addr, {}).get("number", 0) < record["number"]:
                index[addr] = dict(number=record["number"], question=record["question"], file=path.name)
    return index


async def run_branches(out, cfg, tracker, folder, n, jobs):
    import decomposition_prover as dp
    limit = settings.parallel(cfg)["max_concurrent_agents"]
    if not isinstance(jobs, list) or not 1 <= len(jobs) <= limit:
        return f"Supply between 1 and {limit} jobs."
    if any(isinstance(job, dict) and "investigation" in job for job in jobs):
        if not all(isinstance(job, dict) and isinstance(job.get("investigation"), str)
                   and job["investigation"].strip() for job in jobs):
            return "Keep owned investigations separate from ad hoc jobs."
        orders = [dict(job, id=job["investigation"], op="authorize",
                       owner=job.get("to") or job.get("resume")) for job in jobs]
        return await investigations.run(out, cfg, tracker, f"hybrid/{n}", orders)
    index = branch_index(folder, n)
    batch = {}
    specialties = dialogue.specialties(cfg, out)
    for k, job in enumerate(jobs, 1):
        if not isinstance(job, dict):
            return "Each branch needs a role and a bounded question."
        role, question = job.get("to"), job.get("question")
        if (not isinstance(role, str) or role not in specialties
                or not isinstance(question, str) or not question.strip()):
            return "Use an available specialist role and a nonempty question for each branch."
        addr = job.get("resume", f"{role}_j{n}_b{k}")
        if (not isinstance(addr, str) or addr in batch or board.base_handle(addr) != role
                or ("resume" in job and addr not in index)):
            return "Resume each known address at most once with its original role."
        batch[addr] = (role, question)

    receipts = folder / "branches"
    receipts.mkdir(exist_ok=True)
    async def execute(addr, role, question):
        path = receipts / f"{n}-{addr}.json"
        record = sp.read_object(path)
        if not record.get("done"):
            await safe_stop.checkpoint()
            prior = sp.read_object(receipts / index[addr]["file"]) if addr in index else None
            scratch = "tmp/" + addr
            Path(out, scratch).mkdir(parents=True, exist_ok=True)
            packet = dict(role=role, specialty=specialties[role],
                          address=addr, question=question, scratch=scratch,
                          theorem=sp.read(Path(out, "problem.tex")), brief=board.brief(out),
                          guidance=dialogue.context(out, addr), prior=prior)
            token = dp.CURRENT_BRANCH.set(addr)
            try:
                answer = await work(out, cfg, tracker, role, addr, n,
                    prompt_text.load("orchestrator/assignments#branch") + "\n"
                    + json.dumps(packet, ensure_ascii=False), question, assignment="research_branch")
            finally:
                dp.CURRENT_BRANCH.reset(token)
            record = dict(number=n, address=addr, question=question, result=answer, done=True)
            sp.write(path, record)
            board.ingest_response_posts(out, addr, answer, call_name=addr)
        sp.write(knowledge.folder(out) / f"finding-hybrid-{n}-{addr}.json",
                 dict(assignment=dict(kind="branch", agent=addr, question=question),
                      status="done", result=record["result"]))
        return record

    # Drain siblings before propagating a stop or failure. Continue reuses completed receipts.
    results = await asyncio.gather(*(execute(addr, *job) for addr, job in batch.items()),
                                   return_exceptions=True)
    for result in results:
        if isinstance(result, BaseException):
            raise result
    return results


async def work(out, cfg, tracker, role, address, number, prompt, task, *, assignment=None):
    name = f"hybrid_{address}_{number}"
    params = dict(agent_role_cfg=seminar.model(cfg, role), config=cfg, working_dir=out,
                  prompt=prompt, tracker=tracker, call_name=name,
                  instructions=prompt_text.load("orchestrator/assignments#scope"))
    mode = "loose" if settings.harness_mode(cfg) == "loose" else "hybrid"
    with agent_runner.activity(handle=role, address=address, mode=mode, task=task, assignment=assignment):
        return await agent_runner.with_tools(agent_runner.current(), (), params)


async def verify(out, cfg, tracker, prompts, opts, proof, folder, number):
    """Only a fresh verifier can accept the literal submitted proof."""
    if not isinstance(proof, str) or not proof.strip():
        return False, "Supply a complete standalone proof."
    with tempfile.TemporaryDirectory(prefix="qed-candidate-") as tmp:
        root = Path(tmp)
        for rel in ("problem.tex", "human_help/additional_verify_rule_global.md", "strategies/pitfalls.md"):
            text = sp.read(Path(out, rel))
            if text:
                (root/rel).parent.mkdir(exist_ok=True)
                (root/rel).write_text(text, "utf8")
        candidate = root/"candidate.md"
        candidate.write_text(proof, "utf8")
        ok, report = await proof_writeup.run_independent_verifier(
            output_dir=tmp, problem_file=str(root/"problem.tex"), proof_file=str(candidate),
            report_file=str(root/"report.md"), prompts_dir=prompts, config=cfg, claude_opts=opts,
            role_cfg=roles.agent(cfg, "detailed_verifier"), tracker=tracker, call_name="easy_path_verify")
        if candidate.read_text("utf8") != proof or sp.read(root/"problem.tex") != sp.read(Path(out,"problem.tex")):
            return False, "Verification inputs changed. Submit again."
    sp.write(folder/f"verification-{number}.json", dict(proof=proof, report=report, passed=ok))
    return ok, report


async def run(out, cfg, tracker, prompts, opts, survey, pipeline):
    import decomposition_prover as dp
    if sp.origin(out):
        raise ValueError("Hybrid Orchestrator requires a root project.")
    folder = knowledge.folder(out)/"hybrid"
    folder.mkdir(exist_ok=True)
    goal = sp.lineage(out)[-1]
    if sp.read_object(folder/"goal.json").get("digest", goal) != goal:
        raise ValueError("The theorem changed. Use a fresh project for the new Hybrid agenda.")
    sp.write(folder/"goal.json", dict(digest=goal))
    n = 1
    while True:
        path = folder / f"{n}.json"
        row = sp.read_object(path)
        if row.get("verified"):
            if row.get("action") == "submit":
                check = sp.read_object(folder / f"verification-{n}.json")
                if check.get("proof") != row["verified"] or not proof_writeup.parse_verdict(check.get("report")):
                    raise ValueError("The independent verification record is missing or inconsistent.")
                Path(out,"proof.md").write_text(row["verified"], "utf8")
            elif row.get("action") != "pipeline" or sp.read(Path(out,"proof.md")) != row["verified"].strip():
                raise ValueError("Missing verified Tight proof.")
            return row["verified"]
        if row.get("done"):
            n += 1
            continue
        await safe_stop.checkpoint()
        if hitl.active_gate(out):
            return ""
        # A running child owns its parent slot. Return control through the native handoff.
        if any(r["state"] in sp.WAITING for r in sp.requests(out)):
            result = await pipeline()
            if result or hitl.active_gate(out) or strategies.paused(out):
                return result
            continue
        with agent_runner.use(dp.with_ledger(agent_runner.current(), out)):
            for b in branches.names(settings.parallel(cfg)["branches"]):
                await family_chair.brief_children(out, cfg, tracker, b)
            if not row:
                investigations.reconcile(out)
                task = prompt_text.load("orchestrator") + "\n" + prompt_text.load("investigations#orders")
                task += "\n" + prompt_text.load("investigations#hybrid")
                task += "\n\n" + family_chair.orientation(cfg, out) + "\n\nCurrent project data:"
                payload = snapshot(out, cfg, folder, n)
                import model_runner
                decision_inbox.start(out, n, model_runner.run_id())
                raw = await work(out, cfg, tracker, "strategist", "strategist", n,
                                 task + "\n" + family_chair.without_meters(json.dumps(payload, ensure_ascii=False)),
                                 f"Hybrid Orchestrator · choosing action {n}")
                row = unpack(raw)
                decision_inbox.finish(out, n, row.get("acknowledged"))
                if (row.get("action") not in ("brief","interview","pollinate","seminar","summon","branches","survey","pipeline",
                                               "submit","pause","observe","investigate")
                        or not isinstance(row.get("reason"), str) or not row["reason"].strip()):
                    row = dict(action="invalid", reason="Return one JSON action with a nonempty reason.")
                # Never accept model-supplied state, verdicts, receipts or checkpoint identifiers.
                row = {k: row[k] for k in ("action","reason","question","to","agents","n","text","memo",
                                           "proof","job","jobs","orders","observation","change","gap","resume_when","test") if k in row}
                row.update(number=n)
                sp.write(path, row)
            source = f"hybrid/{n}"
            observation = method_observations.record(out, "orchestrator",
                row.get("observation") or (row.get("text") if row["action"] == "observe" else None), source)
            if row["action"] == "pause":
                history = pause_history(folder, n)
                alternative = research.rescue_action(out, cfg, row["reason"],
                    {step["kind"] for step in history}, source, hybrid=True)
                if alternative:
                    row = dict(alternative, number=n, rescue=True,
                               reason="Testing alternatives before pausing. " + row["reason"])
                    sp.write(path, row)
            action = row["action"]
            reason = row["reason"]
            receipt = private_review.digest([n, row])
            gid = "hybrid-" + receipt
            if action not in ("pause","observe","inspect","propose","invalid") and research._needs_approval(out, cfg, gid):
                details = {k: row[k] for k in ("to","agents","n","question","text","job","jobs","orders") if k in row}
                if action == "seminar":
                    details["agenda"] = seminar.description(research.session_plan(out, cfg, source))
                hitl.trigger_gate(out, "hybrid", gid, f"Hybrid Orchestrator · {action}\n{reason}\n" +
                                  json.dumps(details, ensure_ascii=False))
                return ""
            if action != "pause":
                board.post(out, "strategist", f"Hybrid Orchestrator · {action.upper()} #{n}\n{reason}",
                           to=["human"], parse_mentions=False, context={"chair_dispatch":receipt})
            await safe_stop.checkpoint()
            result = None
            verified = ""
            if action == "pause":
                sp.write(path, dict(row, done=True, result=reason))
                research._stop(out, reason, row, history)
            elif action == "seminar":
                try:
                    result = await research.hold_seminar(out, cfg, tracker, row.get("question"),
                        research.session_plan(out, cfg, source), source)
                except ValueError as exc:
                    result = str(exc)
            elif action == "investigate":
                result = await investigations.run(out, cfg, tracker, source, row.get("orders"))
            elif action == "branches":
                result = await run_branches(out, cfg, tracker, folder, n, row.get("jobs"))
            elif action == "summon":
                targets = board.resolve_handles([row.get("to")])
                specialties = dialogue.specialties(cfg, out)
                if (len(targets) != 1 or board.base_handle(targets[0]) not in specialties
                        or not isinstance(row.get("question"), str) or not row["question"].strip()):
                    result = "Name one available agent and a specific question."
                else:
                    target = targets[0]
                    role = board.base_handle(target)
                    address = target if board.address(target) else f"{role}_j{n}"
                    row["agent"] = address
                    prompt = dict(task=row["question"], requester="Family Orchestrator", role=role,
                                  specialty=specialties[role],
                                  theorem=sp.read(Path(out,"problem.tex")), brief=board.brief(out),
                                  guidance=dialogue.context(out, address))
                    result = await work(out, cfg, tracker, role, address, n,
                        prompt_text.load("orchestrator/assignments#summon") + "\n"
                        + json.dumps(prompt, ensure_ascii=False), row["question"], assignment="consultation")
                    board.ingest_response_posts(out, address, result, call_name=address)
                    sp.write(knowledge.folder(out)/f"finding-hybrid-{n}.json",
                             dict(assignment=dict(kind="summon", agent=address, question=row["question"]),
                                  status="done", result=result))
            elif action in ("pollinate","interview"):
                try:
                    result = await dialogue.discuss(out, cfg, tracker, "strategist", action, row, receipt)
                except ValueError as exc:
                    result = str(exc)
            elif action == "brief":
                targets = board.resolve_handles([row.get("to")])
                if not targets or not isinstance(row.get("text"), str):
                    result = "Name an agent and provide text."
                else:
                    result = board.post(out, "strategist", row["text"], to=targets, parse_mentions=False,
                                        context={"chair_dispatch": receipt + "/brief"})
            elif action == "survey":
                await survey()
                result = "Read related_info for the survey."
            elif action == "submit":
                proof = row.get("proof")
                job = row.get("job")
                if type(job) is int and 0 < job < n:
                    source = sp.read_object(folder / f"{job}.json")
                    if source.get("action") == "summon":
                        proof = source.get("result")
                passed, result = await verify(out, cfg, tracker, prompts, opts, proof, folder, n)
                if passed:
                    verified = proof
            elif action == "observe":
                result = "Observation recorded." if observation else "Supply a concrete observation."
            elif action in ("inspect", "propose"):
                # Retire unfinished journal records from earlier versions without executing them.
                result = "Architecture review has moved to the Methodologist."
            elif action != "pipeline":
                result = "Unknown or disabled action. " + reason
        if action == "pipeline":
            if isinstance(row.get("text"), str):
                board.post(out, "strategist", row["text"], to=["decomposer","regulator","provers"],
                           parse_mentions=False, context={"chair_dispatch":receipt + "/pipeline"})
            verified = await pipeline()
            if hitl.active_gate(out) or strategies.paused(out):
                return ""
            result = "Tight pipeline checkpoint. Review the latest Board events and proof files."
        sp.write(path, dict(row, result=result, done=True, verified=verified or ""))
        if verified:
            Path(out,"proof.md").write_text(verified, "utf8")
            return verified
        if action == "invalid" and sp.read_object(folder / f"{n-1}.json").get("action") == "invalid":
            research._stop(out, "Two unreadable Hybrid Orchestrator responses. Check model output before Continue.")
        n += 1

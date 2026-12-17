"""Hybrid helpers the engine uses: the programme snapshot, single calls, independent readings and proof acceptance."""
import prompt_text
import json
from pathlib import Path
import re
import tempfile

import agent_runner
import assignment_directory
import board
import branches
import dialogue
import family_chair
import investigations
import research_projects as rp
import knowledge
import institution
import lemma_bank
import private_review
import pipeline_advice
import research_landscape
import proof_writeup
import roles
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


def snapshot(out, cfg, folder, n, *, agenda=None):
    routes = strategies.statuses(out)
    names = {s["id"]: s.get("name") for s in strategies.load_map(out).get("strategies", [])}
    history = [sp.read_object(folder / f"{i}.json") for i in range(max(1, n-6), n)]
    prior = []
    for record in history:
        prior.append({k: record.get(k) for k in ("number", "action", "reason", "memo", "agent", "return_when", "panel")})
    return dict(theorem=sp.read(Path(out, "problem.tex")), brief=board.brief(out),
                portfolio=research_landscape.portfolio(out),
                history_matches=institution.recall(out, [prior[-2:], board.brief(out), board.directed_focus(out,"strategist")],
                                                   exclude=range(max(1, n-6), n)),
                tight={**pipeline_advice.snapshot(out, cfg), **pipeline_advice.history(folder, n)},
                routes={s: dict(status=e["status"], attempts=e.get("attempts"),
                                name=names.get(s)) for s,e in routes.items()},
                branch_capacity=settings.parallel(cfg)["max_concurrent_agents"],
                research_branches=branch_index(folder, n),
                investigations=investigations.portfolio(out), projects=rp.portfolio(out),
                checkpoints=rp.checkpoints(out),
                branches=branches.registry(out), resources=family_chair.resources(out),
                teacher=family_chair.child_briefs(out)[:3], recent=knowledge.recent(out, 4),
                roles=[h for h in dialogue.eligible(cfg, out) if h != "strategist"],
                addresses=assignment_directory.describe(out),
                board=board.format_messages([m for m in board.read_all(out) if not (m.get("context") or {}).get("wrap_up")][-8:]),
                directed=board.directed_focus(out,"strategist"),
                previous=prior, last_result=history[-1].get("result") if history and history[-1].get("action") not in ("inspect", "propose", "pipeline") else None,
                seminar_enabled=settings.research(cfg, out)["seminar"],
                seminar_cost=seminar.estimate(agenda) if agenda else None,
                action_number=n, journal="research/hybrid/<number>.json", next_assignment_suffix=f"_j{n}")


def branch_index(folder, n):
    """Latest completed assignment per stable address, excluding this in-flight batch."""
    index = {}
    for path in (folder / "branches").glob("*.json"):
        record = sp.read_object(path)
        if record.get("done") and record["number"] < n:
            addr = record["address"]
            if index.get(addr, {}).get("number", 0) < record["number"]:
                index[addr] = dict(number=record["number"], question=record["question"], file=path.name, custom=record.get("custom"), state=record.get("state"), events=record.get("events", []))
    return index


async def work(out, cfg, tracker, role, address, number, prompt, task, *, assignment=None):
    name = f"{'investigation' if assignment == 'investigation' else 'turn'}_{address}_{number}"
    params = dict(agent_role_cfg=seminar.model(cfg, role), config=cfg, working_dir=out,
                  prompt=prompt, tracker=tracker, call_name=name,
                  instructions=prompt_text.load("orchestrator/assignments#scope"))
    mode = "loose" if settings.harness_mode(cfg) == "loose" else "hybrid"
    with agent_runner.activity(handle=role, address=address, mode=mode, task=task, assignment=assignment):
        return await agent_runner.with_tools(agent_runner.current(), (), params)


async def independent(out, cfg, tracker, number, seat):
    """An independent reading uses a Harness-built packet, never an Orchestrator-written brief."""
    import strategist_panel
    lenses = strategist_panel.lenses_for_count(settings.strategist_count(out, cfg))
    if type(seat) is not int or not 1 <= seat <= len(lenses):
        return {"error": f"Choose one enabled Strategist seat, 1 to {len(lenses)}."}
    lens, perspective = lenses[seat - 1]
    # Do not transfer the surrounding proof, origin route, opinions or author names.
    facts = []
    for entry in lemma_bank.load(str(out)):
        if entry.get("status") != "verified" or entry.get("kind") not in ("lemma", "partial", "counterexample"):
            continue
        facts.append(dict(kind=entry["kind"], scope=entry.get("scope"), statement=entry["statement"]))
    packet = dict(independent=True, theorem=sp.read(Path(out, "problem.tex")),
                  lens=lens, perspective=perspective, established=facts)
    result = await private_review.ask(out, cfg, tracker, f"idea{seat}",
                                      prompt_text.load("shared/planning#independent"), packet)
    if "phenomenon" in result:
        # Publish only after the independent response is complete. Replay is idempotent.
        record = dict(assignment=dict(kind="independent", agent=f"strategist_{seat}",
                                      question=result["phenomenon"]), status="done", result=result)
        sp.write(knowledge.folder(out) / f"finding-independent-{number}.json", record)
    return result


UNFOLLOWED = re.compile(r"^[ \t>*-]*CANNOT FOLLOW:.*$", re.M)


def accepted(report):
    """A pass accepts only with an explicit PASS and no step left unfollowed."""
    return proof_writeup.parse_verdict(report) and not UNFOLLOWED.search(report or "")


async def verify(out, cfg, tracker, prompts, opts, proof, folder, number):
    """Accept the literal submitted proof on Tight's terms: a structural pass, a detailed pass,
    one escalated re-run when a verifier cannot follow a step, and any extra confirmation passes."""
    if not isinstance(proof, str) or not proof.strip():
        return False, "Supply a complete standalone proof."
    import decomposition_prover as dp
    escalate = dp.escalation_override(cfg)
    stronger = {k: v for k, v in (escalate or {}).items() if k != "tier_name"}
    cascade = (cfg.get("decomposition") or {}).get("verification_cascade") or {}
    passes = max(1, int(cascade.get("confirm_passes", 1) or 1))
    reports = {}
    with tempfile.TemporaryDirectory(prefix="qed-candidate-") as tmp:
        root = Path(tmp)
        for rel in ("problem.tex", "human_help/additional_verify_rule_global.md"):
            text = sp.read(Path(out, rel))
            if text:
                (root/rel).parent.mkdir(exist_ok=True)
                (root/rel).write_text(text, "utf8")
        candidate = root/"candidate.md"
        candidate.write_text(proof, "utf8")
        problem = sp.read(root/"problem.tex")
        rules = sp.read(root/"human_help/additional_verify_rule_global.md") or ""

        async def structural(name, role_extra, instructions):
            role = {**roles.agent(cfg, "structural_verifier"), **role_extra}
            prompt = re.sub(r"\{(problem|proof)\}", lambda m: problem if m[1] == "problem" else proof,
                            prompt_text.load("standalone/structural_verifier"))
            run_opts = (proof_writeup.claude_opts_for_role(cfg, role, tmp)
                        if role.get("provider") == "claude" else opts)
            return await agent_runner.call(agent_role_cfg=role, prompt=prompt, working_dir=tmp, config=cfg,
                                           claude_opts=run_opts, tracker=tracker, call_name=name,
                                           instructions="\n\n".join(t for t in (rules, instructions) if t) or None) or ""

        async def detailed(name, role_extra, instructions):
            _, report = await proof_writeup.run_independent_verifier(
                output_dir=tmp, problem_file=str(root/"problem.tex"), proof_file=str(candidate),
                report_file=str(root/f"{name}.md"), prompts_dir=prompts, config=cfg, claude_opts=opts,
                role_cfg={**roles.agent(cfg, "detailed_verifier"), **role_extra}, tracker=tracker,
                call_name=name, instructions=instructions or None)
            return report

        async def confirm(run, name):
            report = await run(name, {}, prompt_text.load("standalone/verification#unclear") if escalate else "")
            sp.write(folder/f"review-{number}-{name}.json", dict(stage=name, report=report, proof=proof))
            lost = UNFOLLOWED.findall(report or "")
            if escalate and lost:
                report = await run(name + "_escalated", stronger,
                                   prompt_text.load("tight/escalation_verifier", messages="\n".join(lost)))
            return report

        reports["structural"] = await confirm(structural, "easy_path_structural")
        ok = accepted(reports["structural"])
        if ok:
            reports["detailed"] = await confirm(detailed, "easy_path_verify")
            ok = accepted(reports["detailed"])
        for i in range(2, passes + 1) if ok else ():
            reports[f"confirm_{i}"] = await confirm(detailed, f"easy_path_confirm_{i}")
            ok = accepted(reports[f"confirm_{i}"])
            if not ok:
                break
        if candidate.read_text("utf8") != proof or sp.read(root/"problem.tex") != sp.read(Path(out,"problem.tex")):
            return False, "Verification inputs changed. Submit again."
    report = list(reports.values())[-1]
    import hybrid_evidence
    for stage, content in reports.items():
        hybrid_evidence.record_review(out,problem,proof,{}, "PASS" if accepted(content) else "UNRESOLVED",
                                      content,scope=stage)
    sp.write(folder/f"verification-{number}.json", dict(proof=proof, report=report, passed=ok, reports=reports))
    if ok:
        return ok, report
    return ok, "\n\n---\n\n".join(f"# {kind.replace('_', ' ').capitalize()} verification\n\n{text}"
                                     for kind, text in reports.items())

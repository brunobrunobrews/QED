"""Hybrid helpers the engine uses: the programme snapshot, single calls, independent readings and proof acceptance."""
from shared import prompt_text
import json
from pathlib import Path
import re
import tempfile

from shared import agent_runner
from shared import assignment_directory
from shared import board
from modes.tight import branches
from shared import dialogue
from shared import family_chair
from modes.tight import investigations
from shared import research_projects as rp
from shared import knowledge
from modes.tight import institution
from shared import lemma_bank
from shared import private_review
from modes.tight import pipeline_advice
from modes.tight import research_landscape
from shared import proof_writeup
from shared import roles
from shared import seminar
from shared import settings
from modes.tight import strategies
from shared import subprojects as sp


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
                  instructions=prompt_text.load("tight/orchestrator/assignments#scope"))
    mode = "loose" if settings.harness_mode(cfg) == "loose" else "hybrid"
    with agent_runner.activity(handle=role, address=address, mode=mode, task=task, assignment=assignment):
        return await agent_runner.with_tools(agent_runner.current(), (), params)


from hybrid.review import UNFOLLOWED, accepted, independent, verify_proof as verify  # noqa: F401

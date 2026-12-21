"""Tight's live state for Hybrid decisions and the structural half of REFRAME."""
from contextlib import contextmanager
from contextvars import ContextVar
import json
from pathlib import Path

from shared import board
from modes.tight import branches
from modes.tight import chair_control
from shared import knowledge
from shared import private_review
from shared import prompt_text
from shared import settings
from modes.tight import strategies
from shared import subprojects as sp


_handoff = ContextVar("tight_handoff", default=None)


@contextmanager
def handoff(out, action):
    # Rebuild from the durable action on Continue. Never leak into another project.
    fields = {k: action[k] for k in ("number", "text", "reason", "panel") if k in action}
    token = _handoff.set((Path(out).resolve(), fields))
    try:
        yield
    finally:
        _handoff.reset(token)


def instructions(out, handle):
    current = _handoff.get()
    if not current or current[0] != Path(out).resolve():
        return ""
    if handle not in ("decomposer", "regulator", "key_prover", "detail_prover", "single_prover",
                      "strategist") and not handle.startswith("strategist_"):
        return ""
    return prompt_text.load("shared/planning#handoff") + "\n" + json.dumps(current[1], ensure_ascii=False)


def _head(out, attempt, *, details=False):
    from modes.tight.prover import detect_decomposition_resume
    info = detect_decomposition_resume(str(out), attempt, include_history=False)
    a, r, p = info["attempt"], info["revision"], info["proof"]
    a, r, p = info.get("saved_cursor", (a, r, p))
    base = Path("decomposition", f"attempt_{a}", f"revision_{r}")
    files = [base / "decomposition.yaml"]
    files.extend(base / f"proof_{p}" / name for name in (
        "key_steps.md", "proof.md", "structural_verification.md", "detailed_verification.md",
        "regulator_decision.md"))
    plan = info.get("decomposition") or {}
    if not isinstance(plan, dict):
        plan = {}
    # Escalations have the structural report's filename but no verifier verdict.
    structural = sp.read(Path(out) / base / f"proof_{p}" / "structural_verification.md")
    escalation = structural if structural.startswith("# Escalation from the provers") else None
    keys = plan.get("key_steps") or []
    fields = ("id", "title", "inputs", "statement") if details else ("id", "title", "inputs")
    steps = plan.get("steps")
    return dict(attempt=a, revision=r, proof=p, strategy=strategies.assigned(out, a),
                resume_point=info["resume_point"], key_steps=keys, escalation=escalation,
                obligations=[{k: step.get(k) for k in fields}
                             for step in (steps if isinstance(steps, list) else [])
                             if isinstance(step, dict) and (details or step.get("is_key_step")
                                or (isinstance(keys, list) and step.get("id") in keys))],
                files=[f.as_posix() for f in files if (Path(out) / f).is_file()])


def snapshot(out, cfg):
    policy = settings.strategist(cfg)
    mapped = strategies.map_ready(out)
    slots = {}
    if policy["enabled"]:
        for name in branches.names(settings.branches(out, cfg)):
            a = branches.current(out, name)
            head = _head(out, a) if a else dict(resume_point="select" if mapped else "map")
            slots[name] = dict(head, status=branches.status(out, name) if a else "new",
                               pending_jump=chair_control.pending_jump(out, name))
    else:
        slots["single"] = _head(out, None)
    pending = strategies.pending_round(out)
    requested = chair_control.requested_round(out)
    window = policy["stagnation_after"]
    return dict(slots=slots, map_ready=mapped, strategists=settings.strategist_count(out, cfg)
                if policy["enabled"] else 0, panel_in_progress=pending, requested_panel=requested,
                can_request_reframe=bool(policy["enabled"] and mapped and not pending and not requested),
                waiting_for=[dict(slot=sp.slot(r), question=r.get("question"), id=r["id"])
                             for r in sp.requests(out) if r["state"] in sp.WAITING],
                stagnation_window=window, stagnating=strategies.stagnating(out, window),
                last_judgments=strategies.progress_log(out)[-max(1, window):])


def history(folder, n):
    """Track the question still keeping us outside Tight, even across discussions."""
    rounds = 0
    detour = None
    for i in range(n - 1, 0, -1):
        row = sp.read_object(folder / f"{i}.json")
        if not row.get("done"):
            continue
        if row.get("action") == "pipeline":
            return dict(last_pipeline=i, research_actions_since=rounds, detour=detour)
        if row.get("action") in ("branches", "investigate", "summon", "subproject"):
            rounds += 1
        if not detour and row.get("return_when"):
            detour = dict(number=i, obstacle=row.get("reason"), return_when=row["return_when"])
    return dict(last_pipeline=None, research_actions_since=rounds, detour=detour)


async def challenge(out, cfg, tracker, tag, problem_file):
    """Audit the whole implication independently of the panel's proposed mechanisms."""
    theorem = sp.read(problem_file)
    key = private_review.digest([tag, theorem])
    path = knowledge.folder(out) / f"finding-program-{key}.json"
    report = sp.read_object(path).get("result")
    if not report:
        routes = []
        statuses = strategies.statuses(out)
        for s in strategies.load_map(out).get("strategies", []):
            sid = s["id"]
            route = {k: s.get(k) for k in ("id", "name", "core_idea", "main_obstacle")}
            judgments = statuses.get(sid, {}).get("judgments") or []
            if judgments:
                route["last_judgment"] = strategies.full_report(out, sid, judgments[-1])
            routes.append(route)
        window = max(1, settings.strategist(cfg)["stagnation_after"])
        attempts = {row["attempt"] for row in strategies.progress_log(out)[-window:]}
        attempts.update(a for b in branches.registry(out)["branches"]
                        if (a := branches.current(out, b)))
        data = dict(program=True, question=theorem, brief=board.brief(out), routes=routes,
                    plans=[_head(out, a, details=True) for a in sorted(attempts)],
                    handoff=instructions(out, "decomposer"))
        report = await private_review.ask(out, cfg, tracker, "structure",
            prompt_text.load("shared/planning#structure") + "\n" + prompt_text.load("shared/planning#program"), data)
        if "unavailable" not in report:
            sp.write(path, dict(assignment=dict(kind="program_decomposition", question=theorem, round=tag),
                                status="done", result=report))
    body = "\n".join(f"{k.capitalize()} — {v}" for k, v in report.items())
    board.post(out, "decomposer", "REFRAME · Program decomposition (advisory)\n" + body,
               to=["human", "strategist"], parse_mentions=False, context={"chair_dispatch": "program/" + key})
    return "\n\n" + prompt_text.load("shared/planning#synthesis") + "\n" + body

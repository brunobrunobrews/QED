"""Tight-mode lemma requests. Only the Harness can allocate a child or run it."""
from shared import prompt_text
from contextlib import asynccontextmanager
from contextvars import ContextVar
from graphlib import CycleError, TopologicalSorter
import hashlib
import json
import os
from pathlib import Path
import re
import time
import uuid

import yaml

from shared import board
from shared import locks
from modes.tight import branches
from shared import safe_stop
from modes.tight import strategies

READERS = {"strategist", "decomposer", "key_prover", "detail_prover", "single_prover",
          *(f"strategist_{n}" for n in range(1, 6))}
BLOCK = re.compile(r"^```qed-subproject[ \t]*\r?\n(.*?)^```[ \t]*\r?$", re.M | re.S)
COMMAND = re.compile(r"^\s*(?:@[\w_]+\s+)?/subproject\s+(ST\d+)\s+(STEP\d+)\b", re.I)
# Discussion, negation and conditional suggestions must not authorize a launch.
DIRECT_REQUEST = re.compile(
    r"(?:^|[.!]\s+)\s*(?:@(?:chair|orchestrator|strategist)[, ]+\s*)?(?:please\s+)?"
    r"(?:(?:return to|go back to|revisit)\s+ST\d+\s*(?:,|and)\s*)?"
    r"(?:spawn|start|open|create|launch)\s+(?:(?:a|the|one)\s+)?(?:tight[- ]mode\s+)?sub[- ]?project\b", re.I)


def delegation_target(root, text):
    command = COMMAND.match(text)
    if command:
        return (command[1].upper(), command[2].upper()), True
    if not re.search(r"\bsub[- ]?project\b", text, re.I):
        return None, False
    routes = set(re.findall(r"\bST\d+\b", text.upper()))
    steps = set(re.findall(r"\bSTEP\d+\b", text.upper()))
    if len(routes) != 1 or len(steps) > 1:
        return None, False
    sid = routes.pop()
    step = steps.pop() if steps else blocker(strategies.statuses(root).get(sid, {}))
    direct = bool(DIRECT_REQUEST.search(text)) and not re.search(
        r"\?|\b(?:not|never|unless|if|don't|avoid|instead)\b", text, re.I)
    return ((sid, step), direct) if step else (None, False)


def read(path):
    try:
        return Path(path).read_text("utf8").strip()
    except FileNotFoundError:
        return ""


def read_object(path):
    """Incomplete handoff files must never prevent other projects from loading."""
    try:
        value = locks.read_json(path)
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def origin(root):
    data = read_object(Path(root, "subproject_origin.json"))
    if (isinstance(data.get("parent"), str) and isinstance(data.get("request"), str)
            and re.fullmatch("[a-f0-9]{16}", data["request"])
            and isinstance(data.get("ancestors", []), list)
            and all(isinstance(x, str) for x in data.get("ancestors", []))):
        return data
    return {}


def write(path, data):
    path = Path(path)
    tmp = path.with_suffix("." + uuid.uuid4().hex + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), "utf8")
    locks.replace_file(tmp, path)


def research_enabled(root, cfg):
    return (not (Path(root, "subproject_origin.json").exists() and not origin(root))
            and ((cfg.get("decomposition") or {}).get("subprojects") or {}).get("enabled", True))


def enabled(root, cfg):
    if Path(root, "subproject_origin.json").is_file() and not origin(root):
        return False
    return ((cfg.get("prover") or {}).get("mode", "tight") in ("hybrid", "tight", "decomposition")
            and ((cfg.get("decomposition") or {}).get("subprojects") or {}).get("enabled", True))


def requests(root):
    rows = []
    for file in Path(root, "subprojects").glob("*.json"):
        if not re.fullmatch("[a-f0-9]{16}", file.stem):
            continue
        row = read_object(file)
        if (row.get("id") == file.stem and row.get("actor") == "strategist"
                and isinstance(row.get("created"), (float, int))
                and isinstance(row.get("attempt"), int) and isinstance(row.get("revision"), int)
                and isinstance(row.get("direct"), bool)
                and all(isinstance(row.get(k), str) for k in
                        ("state", "theorem", "digest", "strategy", "step", "context", "branch"))):
            rows.append(row)
    return sorted(rows, key=lambda r: r["created"])


def save(root, row):
    write(Path(root, "subprojects", row["id"] + ".json"), row)


def lock(root):
    folder = Path(root, "subprojects")
    folder.mkdir(exist_ok=True)
    return locks.FileLock(str(folder / ".lock"))


WAITING = {"deferred", "pending", "queued", "launching", "started"}


# A historical request can own a slot even after the branch changed strategy.
# Keep the assignment and the slot separate. Never rewind an unrelated attempt.
SLOT_STATES = {"queued", "launching", "started"}
_held_slot = ContextVar("qed_strategy_slot", default=None)


def slot(row):
    return row.get("slot") or row.get("branch") or "b1"


def _claims(root, branch):
    if not re.fullmatch(r"b[1-9][0-9]*", branch):
        raise ValueError("Invalid strategy slot.")
    return Path(root, "subprojects", f"slot-{branch}.json")


def busy(root, branch, run):
    """Checked by the launcher while holding the same short lock as the runner."""
    marker = read_object(_claims(root, branch))
    return bool(run and marker.get("run") == run and marker.get("calls"))


@asynccontextmanager
async def branch_slot(root, branch):
    """Drain active calls before handing their slot to a child. No lock across awaits."""
    from shared.model_runner import run_id
    run = run_id(root)
    branch = branch or "b1"
    owner = (str(root), branch, run)
    if not run or _held_slot.get() == owner:
        yield
        return
    path = _claims(root, branch)
    while True:
        await safe_stop.checkpoint()
        async with lock(root):
            if not any(slot(r) == branch and r["state"] in SLOT_STATES for r in requests(root)):
                marker = read_object(path)
                count = marker.get("calls", 0) if marker.get("run") == run else 0
                write(path, {"run": run, "calls": count + 1})
                break
        await safe_stop.delay(1)
    token = _held_slot.set(owner)
    try:
        yield
    finally:
        _held_slot.reset(token)
        async with lock(root):
            marker = read_object(path)
            if marker.get("run") == run:
                if marker["calls"] > 1:
                    write(path, {"run": run, "calls": marker["calls"] - 1})
                else:
                    path.unlink(missing_ok=True)


def blocker(stat):
    attempts = stat.get("attempts") or []
    judgment = (stat.get("judgments") or [{}])[-1]
    gap = judgment.get("gap") or ""
    if (stat.get("status") != "blocked" or not attempts or
            judgment.get("attempt") != max(attempts) or judgment.get("verdict") != "BLOCKED"
            or gap.strip().lower() in ("", "none", "none.", "-")):
        return None
    match = re.search(r"\bSTEP\d+\b", gap, re.I)
    return match.group().upper() if match else ""


def delegable_step(stat):
    """A difficult blocker alone does not warrant spending a project on it."""
    step = blocker(stat)
    if not step:
        return None
    judgment = stat["judgments"][-1]
    if (judgment.get("theorem_strength") is True and judgment.get("level") == 5
            and judgment.get("dependence") == "DOMINANT"
            and isinstance(judgment.get("other_gaps"), str) and judgment["other_gaps"].upper() == "NONE"
            and _traces_goal(judgment.get("if_proved"), step)):
        return step
    return None


def _traces_goal(text, step):
    return bool(isinstance(text, str) and re.search(rf"\b{step}\b", text, re.I)
                and re.search(r"\bGOAL\b", text, re.I))


def _feeds_goal(steps, target):
    """Check the actual plan, allowing a theorem used through intermediate steps."""
    graph = {s["id"]: s.get("inputs", []) for s in steps
             if isinstance(s, dict) and isinstance(s.get("id"), str)}
    if len(graph) != len(steps):
        return False
    if any(not isinstance(inputs, list) or
           any(not isinstance(v, str) or v not in graph for v in inputs)
           for inputs in graph.values()):
        return False
    reachable = {target}
    try:
        for sid in TopologicalSorter(graph).static_order():
            if reachable.intersection(graph[sid]):
                reachable.add(sid)
    except CycleError:
        return False
    return "GOAL" in reachable


def chair_case(payload, step):
    """Required before reserving a slot, including direct Board requests."""
    if not isinstance(payload, dict):
        raise ValueError("Missing Orchestrator assessment.")
    fields = ("dependence", "reduction", "remaining_work", "alternatives")
    case = {k: payload[k].strip() for k in fields if isinstance(payload.get(k), str)}
    if (case.get("dependence", "").upper() != "DOMINANT"
            or not _traces_goal(case.get("reduction"), step)
            or any(case.get(k, "").lower().strip(" .") in ("", "-", "none", "n/a", "unknown", "tbd")
                   for k in ("remaining_work", "alternatives"))):
        raise ValueError("The Orchestrator must justify the reduction to this step, explain the remaining "
                         "routine work and rule out cheaper alternatives. Keep the strategy for later.")
    return case


def packet(root, sid, step, *, for_delegation=False):
    """Resolve the named strategy's own attempt, even when another branch is active."""
    root = Path(root)
    stat = strategies.statuses(root).get(sid, {})
    required = blocker(stat)
    if required is None or not re.fullmatch(r"ST\d+", sid, re.ASCII):
        raise ValueError("Select a strategy with a saved BLOCKED judgment on its latest attempt.")
    if not re.fullmatch(r"STEP\d+", step, re.ASCII) or required and step != required:
        raise ValueError(f"Select the blocked step ({required or 'STEP number'}).")
    if for_delegation and delegable_step(stat) != step:
        raise ValueError("The Judge has not established that this theorem would nearly finish the "
                         "strategy with no other major gaps. Try another route and revisit it later.")
    attempt = max(stat["attempts"])
    parts = ["Parent theorem (background only)", read(root / "problem.tex"),
             "Parent constraints", read(root / "human_help/strategist_brief.md").split("## Attached files")[0]]
    parts += [f"Strategy {sid}", yaml.safe_dump(strategies.get(root, sid), allow_unicode=True),
              "Judge's gap", stat["judgments"][-1]["gap"]]
    selected = None
    revision = None
    base = root / "decomposition" / f"attempt_{int(attempt)}"
    dirs = sorted((p for p in base.glob("revision_*") if p.name[9:].isdigit()),
                  key=lambda p: int(p.name[9:]), reverse=True)
    for rev in dirs:
        plan = read(rev / "decomposition.yaml")
        if not plan:
            continue
        parsed = yaml.safe_load(plan)
        steps = parsed.get("steps") if isinstance(parsed, dict) else []
        if not isinstance(steps, list):
            break
        selected = next((s for s in steps if isinstance(s, dict) and s.get("id") == step), None)
        if not selected:
            break
        if for_delegation and not _feeds_goal(steps, step):
            raise ValueError(f"The saved plan does not show a dependency from {step} to GOAL.")
        revision = int(rev.name[9:])
        parts += [f"Attempt {attempt}, revision {revision}. Prior work is unverified.", plan]
        proofs = sorted((p for p in rev.glob("proof_*") if p.name[6:].isdigit()),
                        key=lambda p: int(p.name[6:]), reverse=True)
        if proofs:
            for name in ("regulator_decision.md", "key_prover_response.md", "key_steps.md",
                         "structural_verification.md", "detailed_verification.md", "prover_raw_output.md"):
                text = read(proofs[0] / name)
                if text:
                    parts += [name, text if len(text) <= 24000 else text[:12000] + "\n[excerpt]\n" + text[-12000:]]
        break
    parts.append(read(root / "strategies/judgments" / f"attempt_{attempt}_{sid}.md"))
    if not selected:
        raise ValueError(f"No saved {step} in the selected attempt. Check the strategy and step.")
    return "\n\n".join(filter(None, parts)), selected, attempt, revision


def canonical(text):
    return " ".join(text.replace("\\begin{theorem}", "").replace("\\end{theorem}", "").split()).rstrip(".")


DEFAULT_MAX_DEPTH = 2


def max_depth(root, cfg=None) -> int:
    """Maximum subproject nesting depth (0 disables)."""
    decomp = (cfg or {}).get("decomposition") or {}
    sub = decomp.get("subprojects") or {}
    res = decomp.get("research") or {}
    raw = sub.get("max_depth", res.get("max_subproject_depth", DEFAULT_MAX_DEPTH))
    if type(raw) is int and raw >= 0:
        return raw
    return DEFAULT_MAX_DEPTH


def depth(root) -> int:
    """Current nesting depth of ``root`` (0 for a root project, 1 for its child, etc.)."""
    orig = origin(root)
    if not orig:
        return 0
    ancestors = orig.get("ancestors")
    return max(1, len(ancestors)) if isinstance(ancestors, list) else 1


def check_depth(root, cfg=None) -> None:
    """Enforce hard subproject nesting depth cap."""
    limit = max_depth(root, cfg)
    if limit > 0 and depth(root) >= limit:
        raise ValueError(
            f"Subproject nesting depth limit ({limit}) reached. "
            "Investigate or prove this step inside the current project."
        )


def lineage(root):
    """Hashes only. Never follow an arbitrary parent path from the model workspace."""
    goal = canonical(read(Path(root, "problem.tex")))
    return [*origin(root).get("ancestors", []), hashlib.sha256(goal.encode()).hexdigest()]


def propose(root, cfg, actor, payload, *, expected=None, direct=False, review=False, parent_pid=None, defer=False, funding=None):
    if actor != "strategist" or not enabled(root, cfg):
        raise ValueError("Only the Orchestrator (@orchestrator) in a tight-mode parent can request a subproject.")
    check_depth(root, cfg)
    if not isinstance(payload, dict) or not all(isinstance(v, str) for v in payload.values()):
        raise ValueError("Expected a JSON object with text fields.")
    theorem = payload.get("theorem", "").strip()
    context = payload.get("context", "").strip()
    if not 10 <= len(theorem) <= 12000 or not 5 <= len(context) <= 16000:
        raise ValueError("Supply a precise theorem and a concise mathematical context.")
    digest = hashlib.sha256(canonical(theorem).encode()).hexdigest()
    if not canonical(theorem) or digest in lineage(root):
        raise ValueError("A child cannot repeat its own or an ancestor's theorem.")
    sid = payload.get("strategy", "").strip().upper()
    step = payload.get("step", "").strip().upper()
    if expected and (sid, step) != expected:
        raise ValueError("The Orchestrator named a different strategy or step.")
    material, _, attempt, revision = packet(root, sid, step, for_delegation=True)
    from shared import research_projects
    selected_mode = research_projects.mode(payload.get("mode", "tight"))
    case = chair_case(payload, step)
    from modes.tight import investigations
    promotion = investigations.promotion(root, payload, sid, step)
    if promotion:
        material += "\n\n## Prior investigation (advisory evidence)\n" + json.dumps(promotion,ensure_ascii=False)
    if origin(root):
        from shared import family_chair
        owner, chain = family_chair.authority(root)
        if not funding or (funding.get("root"), funding.get("request"), funding.get("attempt"),
                           funding.get("revision")) != (owner.name, chain[-1]["request"], attempt, revision):
            raise ValueError("A nested project needs authorization from the Family Orchestrator.")
    branch = branches.branch_of(root, attempt) or "b1"
    with lock(root):
        existing = requests(root)
        for other in existing:
            same = (sid, attempt) == (other["strategy"], other["attempt"])
            if (same and other["state"] in WAITING | {"returned", "reopened"}) or (
                    other["digest"] == digest and other["state"] in WAITING | {"returned", "reopened"}):
                return other, False
        if sum(r["state"] in ("deferred", "queued", "pending") for r in existing) >= 6:
            raise ValueError("Review the pending subprojects before adding more.")
        from shared import settings
        approval = settings.approval(root, cfg)
        needs_review = review or approval["mode"] == "hitl" or any(
            r["strategy"] == sid or r["digest"] == digest for r in existing)
        row = dict(id=uuid.uuid4().hex[:16], actor=actor, created=time.time(), theorem=theorem,
                   justification=case, mode=selected_mode, owner=actor,
                   parent_digest=lineage(root)[-1], context=context, strategy=sid, step=step, attempt=attempt, revision=revision, branch=branch,
                   state="pending" if needs_review else "deferred" if defer else "queued", digest=digest, direct=direct)
        limit = settings.branches(root, cfg)
        if branch and branch not in branches.names(limit):
            raise ValueError(f"Restore parent branch {branch} before delegating its theorem.")
        if funding:
            row["funding"] = funding
        row.update(promotion)
        row["slot"] = branch or "b1"
        if parent_pid is not None:
            row["parent_pid"] = parent_pid
        Path(root, "subprojects", row["id"] + ".md").write_text(material, "utf8")
        save(root, row)
    board.post(root, "orchestrator", f"@{board.public_handle(actor)} requested a subproject for {sid} {step}.\n\n"
               f"{case['reduction']}\n\n{case['remaining_work']}\n\n{case['alternatives']}\n\n{theorem}",
               to=["human"], parse_mentions=False)
    return row, True


def review_prompt(root, sid, step, config=None):
    from shared import family_chair
    material, selected, attempt, _ = packet(root, sid, step, for_delegation=True)
    if origin(root):
        scope = prompt_text.load("tight/orchestrator/delegation#local")
    else:
        # The top-level local Orchestrator is already the Family Orchestrator. Include the
        # spending evidence on its existing call instead of billing it twice.
        evidence = dict(resources=family_chair.resources(root),
                        teacher=read_object(Path(root, "research", f"teacher-{attempt}.json")),
                        graph=read_object(Path(root, "research", f"graph-plan-{attempt}.json")))
        scope = family_chair.mandate(config or {}, root) + "\n" + json.dumps(evidence, ensure_ascii=False)
    from modes.tight import investigations
    scope += "\n" + prompt_text.load("shared/investigations#promotion") + "\n" + json.dumps(
        investigations.portfolio(root), ensure_ascii=False)
    return (prompt_text.load("tight/orchestrator/delegation#proposal") + "\n\n" + scope + "\n"
            + prompt_text.load("tight/orchestrator/delegation#target", sid=sid, step=step) + "\n"
            + yaml.safe_dump(selected, allow_unicode=True)
            + "\n" + prompt_text.load("tight/orchestrator/delegation#evidence") + "\n"
            + material[:65000])


def validate_launch(root, row, *, new_child=False):
    if row["digest"] in lineage(root):
        raise ValueError("The requested theorem already occurs in this project chain.")
    if row.get("research") and row.get("execution"):
        from store import jobs as hybrid_store
        action = hybrid_store.job(root, row["execution"])
        if (action.get("kind") not in ("project", "prove") or action.get("state") not in ("running","child")
                or row["slot"] != "i" + row["id"] or row.get("parent_digest") != lineage(root)[-1]
                or row["digest"] != hashlib.sha256(canonical(row["theorem"]).encode()).hexdigest()
                or canonical(row["theorem"]) != canonical(action["data"].get("question") or action["data"].get("statement",""))):
            raise ValueError("Research handoff changed or withdrawn.")
        from shared import family_chair
        family_chair.authority(root)
        return
    if row.get("actor") != "strategist":
        raise ValueError("Only the Orchestrator can delegate.")
    if row.get("research"):
        from shared import research_projects
        research_projects.mode(row["mode"])
        grant = row.get("funding") or {}
        if (row.get("parent_digest") != lineage(root)[-1]
                or hashlib.sha256(canonical(row["theorem"]).encode()).hexdigest() != row["digest"]
                or not grant.get("reason") or not grant.get("stop_if")):
            raise ValueError("Changed research objective or missing authorization.")
        if origin(root):
            from shared import family_chair
            owner, chain = family_chair.authority(root)
            if (grant.get("root"), grant.get("request")) != (owner.name, chain[-1]["request"]):
                raise ValueError("Stale Family Orchestrator authorization.")
        return
    # In-flight children still need their original handoff checked on return.
    if new_child:
        if origin(root):
            from shared import family_chair
            owner, chain = family_chair.authority(root)
            grant = row.get("funding") or {}
            if (grant.get("root"), grant.get("request"), grant.get("attempt"), grant.get("revision")) != (
                    owner.name, chain[-1]["request"], row["attempt"], row["revision"]):
                raise ValueError("Missing or stale Family Orchestrator authorization.")
        chair_case(row.get("justification") or {}, row["step"])
    material, _, attempt, revision = packet(root, row["strategy"], row["step"], for_delegation=new_child)
    saved = read(Path(root, "subprojects", row["id"] + ".md"))
    if row.get("investigation"):
        saved = saved.partition("\n\n## Prior investigation (advisory evidence)")[0].strip()
    if material.strip() != saved or hashlib.sha256(canonical(row["theorem"]).encode()).hexdigest() != row["digest"]:
        raise ValueError("The theorem or supporting evidence changed. Ask the Orchestrator to reassess.")
    if (attempt, revision) != (row["attempt"], row["revision"]):
        raise ValueError("The blocked attempt changed. Ask the Orchestrator to reassess.")


def holds(root, sid):
    return any(r["strategy"] == sid and (r["state"] in WAITING or
               (r["state"] in ("returned", "stopped") and r.get("resume"))) for r in requests(root))


def current_handoff(root, row):
    if row.get("parent_digest") and row["parent_digest"] != lineage(root)[-1]:
        return False
    if row.get("stopped_by_user"):
        return True
    return bool(read(Path(root, "subprojects", row["id"] + "-proof.md")))


async def wait_for_priority(root, branch):
    """Before resuming a saved branch, honor a requested historical proof handoff."""
    def priority():
        return next((r for r in requests(root) if slot(r) == branch and r.get("priority_from")
                     and r["state"] in {"started", "returned"}), None)

    if not priority():
        return
    async with branch_slot(root, branch):
        # The launcher and child importer also hold this lock. A stop, release,
        # refutation or failed child leaves the original branch cursor intact.
        with lock(root):
            row = priority()
            if not row or row["state"] != "returned" or not current_handoff(root, row):
                return
            parked = row["priority_from"]
            head = branches.current(root, branch)
            sid = row["strategy"]
            if head != parked and head and strategies.assigned(root, head) == sid:
                # Recovery after assignment but before the request was updated.
                if branches.previous(root, head) == parked:
                    row.update(state="reopened", resume=head)
                    save(root, row)
                return
            if head != parked and (not head or branches.previous(root, head) != parked
                                   or strategies.assigned(root, head)):
                return
            try:
                validate_launch(root, row)
            except (ValueError, yaml.YAMLError) as exc:
                row.pop("priority_from", None)
                save(root, row)
                board.post(root, "orchestrator", f"Skipped automatic return to {sid}. {exc}",
                           to=["human", "strategist"], parse_mentions=False)
                return
            attempt = branches.allocate(root, branch) if head == parked else head
            if not strategies.resume_delegated(root, sid, row["attempt"], attempt, row["id"], parked=parked):
                raise ValueError("The interrupted assignment changed during the priority handoff.")
            row.update(state="reopened", resume=attempt)
            save(root, row)
            board.post(root, "orchestrator",
                       f"{row['step']} returned. {branch} resumes {sid} on attempt {attempt}. "
                       f"Check subprojects/{row['id']}-proof.md independently. Attempt {parked} is preserved.",
                       to=["human", "strategist", "decomposer"], type="event", parse_mentions=False)


async def await_result(root, sid, previous, attempt):
    """Reserve only the still-unassigned successor on this line, across restarts."""
    eligible = WAITING | {"returned", "stopped"}
    rows = [r for r in requests(root) if r["state"] in eligible]
    restored = next((r for r in rows if r.get("restore_to") == attempt), None)
    if restored:
        sid, previous = restored["strategy"], restored["attempt"]
    else:
        if not any(r["strategy"] == sid and r["attempt"] == previous for r in rows):
            return False

    def match():
        for r in requests(root):
            if r["strategy"] != sid or r["attempt"] != previous or r["state"] not in eligible:
                continue
            if restored and (r["id"] != restored["id"] or r.get("restore_to") != attempt
                             or branches.current(root, slot(r)) != attempt
                             or branches.branch_of(root, previous) != slot(r)
                             or slot(r) in strategies.steering(root)):
                continue
            return r

    with lock(root):
        row = match()
        if not row or strategies.assigned(root, attempt):
            return False
        row["resume"] = attempt
        save(root, row)
    while row["state"] in WAITING:
        await safe_stop.delay(1)
        row = match()
        if not row:
            return False
    with lock(root):
        row = match()
        if not row or row["state"] not in ("returned", "stopped"):
            return False
        if not current_handoff(root, row):
            row.update(state="unproved", error="The parent theorem changed or the returned proof is missing.")
            save(root, row)
            board.post(root, "orchestrator", f"{sid} {row['step']} released. {row['error']}",
                       to=["human", "strategist"], parse_mentions=False)
            return False
        if restored:
            try:
                validate_launch(root, row)
            except (ValueError, yaml.YAMLError) as exc:
                row.update(state="unproved", error=str(exc))
                save(root, row)
                board.post(root, "orchestrator", f"Skipped stale handoff for {sid}. {exc}",
                           to=["human", "strategist"], parse_mentions=False)
                return False
        proof = row["id"] if row["state"] == "returned" else None
        if not strategies.resume_delegated(root, sid, previous, attempt, proof):
            row.pop("resume", None)
            save(root, row)
            return False
        row["state"] = "reopened"
        save(root, row)
    return True


REPORT_REF = "parent-refutation"


def result_note(root):
    message = ""
    if Path(root, "subproject_origin.json").is_file():
        message = ("\n" + prompt_text.load("shared/subprojects#child"))
    notes = []
    for r in requests(root):
        if r["state"] == "unproved" and r.get("funding_ended") and r.get("parent_digest") == lineage(root)[-1]:
            notes.append(f"{r['strategy']} {r['step']} remains open. {r.get('error', '')} "
                         "Consult the Teacher for partial results. Do not assume the claim or its negation.")
            continue
        if (r["state"] == "unproved" and r.get("budget_report") == r["id"] + "-exhaustion.md"
                and r.get("parent_digest") == lineage(root)[-1]):
            notes.append(f"{r['strategy']} {r['step']} exhausted its child strategy budget without "
                         f"a proof. Read subprojects/{r['id']}-exhaustion.md for partial results. "
                         "Neither assume the lemma nor infer it is false. Try a different route.")
            continue
        if r["state"] == "refuted" and r.get("parent_digest") == lineage(root)[-1]:
            notes.append(f"{r['strategy']} {r['step']} was refuted by the child Orchestrator. "
                         f"Do not reuse that route. Check subprojects/{r['id']}-refutation.md. "
                         "This finding is scoped to the named strategy, not the parent theorem.")
            continue
        if r["state"] not in ("returned", "stopped", "reopened") or not current_handoff(root, r):
            continue
        if r.get("stopped_by_user"):
            notes.append(f"{r['strategy']} {r['step']} was stopped by the operator. "
                         f"No proof was returned. Continue from attempt {r['attempt']} without "
                         f"assuming this lemma or automatically delegating it again: {r['theorem'][:400]}")
        else:
            notes.append(f"{r['strategy']} {r['step']}: {r['theorem'][:400]} — see subprojects/{r['id']}-proof.md")
    return message + (("\n" + prompt_text.load("shared/subprojects#result") + "\n" + "\n".join(notes)) if notes else "")

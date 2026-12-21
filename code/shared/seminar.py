"""Family seminars. Freeze the agenda before authorization, then run one turn at a time."""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import re
import sqlite3

import yaml

from modes.tight import attempt_store
from shared import board
from modes.tight import branches
from shared import knowledge
from shared import ledger
from shared import roles
from shared import settings
from modes.tight import strategies
from shared import subprojects as sp


PROVERS = roles.PROVERS
ACTORS = {"monitor": "connector", "extract": "extractor", "lemma": "lemma_verifier",
          "chair": "strategist", "critic": "adversarial", "proposer": "decomposer"}
CLOSED = {"exhausted", "blocked", "failed", "refuted", "abandoned"}


def config_for(root, host_config):
    path = root / "project_config.yaml"
    if not path.exists():
        return host_config
    try:
        cfg = yaml.safe_load(path.read_text("utf8"))
        return cfg if isinstance(cfg, dict) else {}
    except (OSError, yaml.YAMLError):
        return {}


def members(out, config):
    for root in knowledge.visible(out):
        cfg = config if root == Path(out).resolve() else config_for(root, config)
        if settings.research(cfg, str(root))["seminar"]:
            yield root, cfg


def model(config, handle):
    name = roles.model_role(handle)
    if re.fullmatch(r"strategist_[1-5]", name):
        return roles.seat(config, int(name[-1]))
    if name in ("loose_prover", "loose_verifier"):
        return roles.apply_tier(config, (config.get("loose") or {}).get(name[6:]), "strategist")
    if name in ("literature_survey", "proof_summary", "proof_writeup"):
        return roles.apply_tier(config, (config.get("pipeline") or {}).get(name),
                                "architect" if name == "proof_writeup" else "librarian")
    models = (config.get("decomposition") or {}).get("models") or {}
    if name == "escalated_verifier" and not models.get(name):
        name = "detailed_verifier"
    return roles.agent(config, name)


def _identity(call):
    from shared import model_runner
    if call.startswith("private_"):
        actor = call.split("_")[1]
        return ACTORS.get(actor, actor)
    if re.fullmatch(r"strategist_1_(map|expand|reframe)", call):
        return "strategist"
    return model_runner._board_handle_for_call(call)


def _work(root, previous):
    """A role has one seat per project. Provers retain their branch and route identity."""
    out = str(root)
    routes = strategies.statuses(out)
    assigned = strategies.assignments(out)
    registry = branches.registry(out).get("branches", {})
    owners = {a: b for b, row in registry.items() for a in row.get("attempts", [])}
    seats = {}

    def add(handle, call, branch="", attempt=None, **details):
        if handle not in board.ROLES or handle in ("human", "orchestrator", "seminar", "subagent"):
            return
        match = re.search(r"_a(\d+)", call)
        attempt = int(match[1]) if match else attempt
        sid = assigned.get(str(attempt), "")
        branch = owners.get(attempt, branch)
        key = f"{root.name}/{handle}"
        if handle in PROVERS:
            key += "/" + (branch or "main") + ("/" + sid if sid else "")
        seat = seats.setdefault(key, dict(id=key, role=handle, project=root.name))
        if not seat.get("call") or details:
            seat.update(call=call, branch=branch, strategy=sid, attempt=attempt, **details)
        return seat

    calls, feed = ledger.entries(out), board.read_all(out)
    for entry in calls[previous.get("ledger", 0):]:
        call = entry.get("call", "")
        job = entry.get("activity") or {}
        if (not entry.get("ok", True) or job.get("mode") == "seminar"
                or call.endswith("_subagent") or call.startswith("private_seminar")):
            continue
        seat = add(job.get("handle") or _identity(call), call, entry.get("author", "").partition("@")[2],
            job.get("attempt"), task=job.get("task"), subject=job.get("subject"))
        if seat and (match := re.fullmatch(r"(?:turn|hybrid)_(\w+_j\d+(?:_b\d+)?)_(\d+)", call)):
            address, n = match.groups()
            name = f"finding-hybrid-{n}" + ("-" + address if "_b" in address else "")
            report = sp.read_object(root / "research" / (name + ".json"))
            if report.get("result"):
                seat["report"] = report["result"]
    for msg in feed:
        call = (msg.get("context") or {}).get("call", "")
        if msg["id"] <= previous.get("board", 0) or not call or call.endswith("_subagent"):
            continue
        seat = add(msg["from"], call)
        if seat:
            seat["report"] = msg["text"]

    # Recover old closed proof lines even if their calls predate the activity metadata.
    closed = set(previous.get("closed", []))
    for sid, row in routes.items():
        for attempt in reversed(row.get("attempts", [])):
            branch = owners.get(attempt, "")
            if (row["status"] not in CLOSED and registry.get(branch, {}).get("status") not in CLOSED):
                continue
            tag = f"{branch}/{sid}/{attempt}"
            if tag in closed:
                continue
            closed.add(tag)
            directory = Path(attempt_store.attempt_dir(out, attempt))
            split = any(directory.glob("revision_*/proof_*/key_steps.md"))
            for role, filename in (("key_prover", "key_steps.md"),
                                   ("detail_prover" if split else "single_prover", "proof.md")):
                if not any(directory.glob("revision_*/proof_*/" + filename)):
                    continue
                existing = seats.get(f"{root.name}/{role}/{branch or 'main'}/{sid}", {})
                if (existing.get("attempt") or 0) < attempt:
                    add(role, f"{role}_a{attempt}", branch, attempt, recovered=True)

    from shared import assignment_directory
    labels = assignment_directory.describe(root)
    theorem = sp.read(root / "problem.tex")
    for seat in seats.values():
        match = re.fullmatch(r"(?:turn|hybrid)_(\w+_j\d+(?:_b\d+)?)_\d+", seat["call"])
        address = match[1] if match else seat["call"]
        if board.address(address):
            seat["address"] = address
        if address in labels:
            seat["assignment"] = labels[address]
        seat["theorem"] = theorem
        review = re.fullmatch(r"private_([a-z]+)_([a-f0-9]{12})", seat["call"])
        if review:
            receipt = next((root / "reviews" / review[1]).glob(review[2] + "*.json"), None)
            if receipt and not receipt.is_symlink():
                result = sp.read_object(receipt)
                seat["report"] = {k: v for k, v in result.items() if k not in ("messages", "python")}
        row = routes.get(seat["strategy"], {})
        seat["closed"] = (row.get("status") in CLOSED or
                          registry.get(seat["branch"], {}).get("status") in CLOSED)
        if seat["role"] not in PROVERS or not seat["attempt"]:
            continue
        seat["judgment"] = strategies.judged(out, seat["strategy"], seat["attempt"])
        name = "key_steps.md" if seat["role"] == "key_prover" else "proof.md"
        base = Path(attempt_store.attempt_dir(out, seat["attempt"]))
        files = [f for f in base.glob("revision_*/proof_*/" + name)
                 if not f.is_symlink() and f.resolve().is_relative_to(base.resolve())]
        if files:
            seat["work"] = sp.read(max(files, key=lambda f: f.stat().st_mtime_ns))
    return seats, dict(ledger=len(calls), board=feed[-1]["id"] if feed else 0, closed=sorted(closed))


def index(out):
    return knowledge.folder(next(knowledge.visible(out))) / "seminar-index.json"


def agenda(out, config):
    previous = sp.read_object(index(out))
    marks, seats = {}, {}
    for root, _ in members(out, config):
        entries, marks[root.name] = _work(root, previous.get("marks", {}).get(root.name, {}))
        seats.update(entries)
    ordered = sorted(seats, key=lambda k: (not (seats[k]["closed"] and seats[k]["role"] in PROVERS), k))
    return dict(speakers=ordered, seats=seats, marks=marks, epoch=previous.get("epoch", 0),
                root=next(knowledge.visible(out)).name, host=Path(out).resolve().name)


def select(out, plan, picks):
    """Keep only the chosen participants, in roster order. A pick is a seat id or a
    role, which selects every seat of that role. Work of seats left out is not marked
    as presented, so a later seminar can still hear it."""
    if not isinstance(picks, list) or not picks or not all(isinstance(p, str) and p.strip() for p in picks):
        raise ValueError("Provide a list of eligible Seminar seat IDs or roles. Omit agents for everyone.")
    eligible = set(plan["speakers"]) | {s["role"] for s in plan["seats"].values()}
    chosen = set()
    for raw in picks:
        name = raw.strip().removeprefix("@")
        if "/" not in name:
            name = "strategist" if name.lower() == "orchestrator" else board.ALIASES.get(name.lower(), name.lower())
        if name not in eligible:
            raise ValueError(f"Unknown or unavailable Seminar participant: {raw}. Choose from seminar_cost.speakers.")
        chosen.add(name)
    picks = chosen
    kept = [k for k in plan["speakers"] if k in picks or plan["seats"][k]["role"] in picks]
    if len(kept) < 2:
        raise ValueError("Choose at least two participants with work to present.")
    if len(kept) == len(plan["speakers"]):
        return plan
    previous = sp.read_object(index(out)).get("marks", {})
    return dict(plan, speakers=kept, seats={k: plan["seats"][k] for k in kept},
                marks={root: previous.get(root, {}) for root in plan["marks"]})


def roster(out, config):
    """Who could speak now: every seat with work to present, closed routes' provers first."""
    plan = agenda(out, config)
    return [dict(id=k, role=s["role"], project=s["project"], branch=s.get("branch") or "",
                 strategy=s.get("strategy") or "", closed=bool(s.get("closed")))
            for k, s in ((k, plan["seats"][k]) for k in plan["speakers"])]


def estimate(plan):
    n = len(plan["speakers"])
    return dict(speakers=plan["speakers"], talks=n, peer_reviews=n,
                coffee_sessions=1, coffee_turns=n, total_calls=3*n+1)


@contextmanager
def reserve(out, plan):
    """One family session at a time. The OS releases this lock even after a crash."""
    path = index(out)
    db = sqlite3.connect(path.with_suffix(".sqlite"), timeout=0)
    try:
        try:
            db.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError:
            yield False
            return
        yield (path.parent.parent.name == plan["root"]
               and sp.read_object(path).get("epoch", 0) == plan["epoch"])
    finally:
        db.close()


def turns(plan):
    speakers = plan["speakers"]
    for presenter in speakers:
        yield "Presentation", presenter, presenter
    for peer in speakers:
        yield "Q&A", peer, ""
    # One common room for the whole family, after the very last Q&A.
    for speaker in speakers:
        yield "Coffee", speaker, ""
    yield "Summary", plan["host"] + "/strategist", ""


PHASE_PROMPTS = {
    "Presentation": "shared/seminar#presentation",
    "Q&A": "shared/seminar#questions",
    "Coffee": "shared/seminar#coffee",
    "Summary": "shared/seminar#summary",
}


def questions(plan, turn, answer):
    """One private ballot per peer. Only addressed contributions are public."""
    replies = []
    seen = set()
    for item in answer.get("responses", []) if isinstance(answer.get("responses"), list) else []:
        if not isinstance(item, dict):
            continue
        number, text = item.get("talk"), item.get("text")
        if type(number) is not int or not 1 <= number <= len(plan["speakers"]) or number in seen:
            continue
        target = plan["speakers"][number - 1]
        if target == turn["speaker"] or not isinstance(text, str) or not text.strip():
            continue
        if text.strip().lower().rstrip(".") in ("pass", "none", "no comment", "no questions", "n/a"):
            continue
        seen.add(number)
        replies.append(dict(turn, talk=number, target=target, result=text.strip()))
    return dict(turn, responses=replies)


def contributions(steps):
    """Public transcript in talk order within Q&A. Hidden passes still count for resume."""
    talks, replies, rest = [], [], []
    for step in steps:
        if step.get("phase") == "Presentation":
            talks.append(step)
        elif step.get("phase") == "Q&A":
            replies.extend(step.get("responses", []))
        elif not step.get("passed"):
            rest.append(step)
    return talks + sorted(replies, key=lambda r: r["talk"]) + rest


def packet(plan, mission, steps, theorem):
    phase, who, target = list(turns(plan))[len(steps)]
    seat = plan["seats"].get(who, dict(role="strategist", project=plan["host"]))
    public = contributions(steps)
    if phase == "Presentation":
        visible = []
    elif phase == "Q&A":
        visible = [s for s in public if s["phase"] == "Presentation"]
    else:
        visible = public
    turn = dict(phase=phase, speaker=who, target=target, handle=seat["role"], project=seat["project"],
                number=len(steps)+1, total=estimate(plan)["total_calls"])
    if seat.get("assignment"):
        turn["speaker_assignment"] = seat["assignment"]
    if seat.get("address"):
        turn["address"] = seat["address"]
    # Coffee asks each speaker to connect its own work with others', so it needs that work again.
    return dict(assignment=mission, turn=turn, theorem=theorem, progress=visible,
                own_work=seat if phase in ("Presentation", "Coffee") else None)


def valid(out, config, plan):
    current = {root.name for root, _ in members(out, config)}
    return (next(knowledge.visible(out)).name == plan["root"]
            and all(s["project"] in current for s in plan["seats"].values()))


def description(plan):
    cost = estimate(plan)
    return (f"Up to {cost['total_calls']} calls: {cost['talks']} presentations, {cost['peer_reviews']} peer "
            f"reviews with optional replies, one shared Coffee with {cost['coffee_turns']} turns and an Orchestrator summary. "
            "Participants: " + ", ".join(cost["speakers"]))

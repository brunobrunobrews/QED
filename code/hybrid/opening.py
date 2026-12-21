"""Stage 0 opening, colleague identity/roster, summoning, and peer locking.

Layer 2 (hybrid): imports store/* only (strictly acyclic).
"""
from __future__ import annotations

from pathlib import Path
import time

from shared import board
from shared import family_capacity
from shared import family_chair
from shared import knowledge
from shared import lemma_bank as bank
from shared import prompt_text
from shared import settings
from store import jobs as db
from store import map as research_map
from store import records as evidence
from shared import subprojects as sp

QUERIES = research_map.QUERIES
ACTIONS = {"disposition", "refer", "withdraw", "revise", "summon", "listen", "unlisten"}
PRESETS = {"key_prover", "detail_prover", "researcher", "decomposer", "single_prover", "literature_survey"}
DESIGNATED = {
    "orchestrator", "strategist", "messenger", "network", "synthesizer", "immune",
    "teacher", "connector", "extractor", "evidence_extractor", "cartographer", "methodologist",
}

# Re-export pure store views so callers have one clean surface
family_roster = evidence.family_roster
pin_support = evidence.pin_support
support_changes = evidence.support_changes
assessment = evidence.assessment
acceptance = evidence.acceptance
graph = research_map.graph
topology = research_map.topology
capture = research_map.capture
_capture = research_map._capture
playback = research_map.playback
unresolved_cycles = research_map.unresolved_cycles
query = research_map.query


def migrate(out, apply=True):
    roster = db.rows(out, "roster")
    if not db.read(out, "network-version"):
        # Only recover addresses that actually spoke. A mention is not a person.
        seen = {r["address"] for r in roster}
        for m in board.read_all(out):
            address = m["from"]
            role = board.base_handle(address)
            if role not in PRESETS or not board.address(address) or address in seen:
                continue
            seen.add(address)
            roster.append(
                dict(
                    seat="legacy/" + address,
                    address=address,
                    role=role,
                    created=0,
                    source="M" + str(m["id"]),
                    historical=True,
                )
            )
    if apply:
        for r in roster:
            if not r.get("identity"):
                r["identity"] = db.key(Path(out).name, r["seat"])
                db.write(out, "roster/" + db.key(r["seat"]), r)
        if not db.read(out, "network-version"):
            db.write(out, "network-version", dict(schema=2, created=time.time()))
    return len(roster)


def started(out, state):
    """Whether research began. Reviewing the survey's own proof comes before the opening."""
    reviewed = db.job(out, "I" + db.key("survey-proof")).get("number")
    return bool(state.get("serial") or state.get("number", 0) > bool(reviewed))


def opening(out, cfg):
    """Freeze all reading packets before scheduling. An existing run never gets a new panel."""
    state = db.read(out, "sitting")
    if state.get("mode") != "hybrid" or started(out, state) or db.read(out, "migration"):
        return
    spec = db.read(out, "opening")
    if not spec:
        child = sp.origin(out)
        count = settings.strategist_count(out, cfg)
        selection = db.read(out, "exposure").get("panel", 0) if child else cfg.get("network", {}).get("opening", count)
        n = count if selection == "inherit" else min(count, max(0, int(selection)))
        peers = 0 if child else (cfg.get("network") or {}).get("opening_peers", 2 if n else 0)
        if type(peers) is not int or not 0 <= peers <= 5:
            raise ValueError("Choose 0 to 5 opening researchers.")
        attachments = {}
        folder = Path(out, "human_help", "brief_files")
        if (n or peers) and not folder.is_symlink():
            for p in sorted(folder.glob("*")):
                if p.is_file() and not p.is_symlink():
                    try:
                        attachments[p.name] = p.read_text("utf8")
                    except (UnicodeError, OSError):
                        attachments[p.name] = "[Unavailable in this reading. No conclusion about its contents.]"
        spec = dict(
            count=n,
            peers=peers,
            survey=db.read(out, "opening-survey").get("report", {}),
            theorem=sp.read(Path(out, "problem.tex")),
            brief=board.brief(out),
            attachments=attachments,
            readings=cfg.get("network", {}).get("readings", []),
        )
        spec["knowledge_bank"] = knowledge.strategy_reading(out, history=not child)
        exposures = [s.get("exposure", "original") if isinstance(s, dict) else s for s in spec["readings"]]
        if "evidence" in exposures or "history" in exposures:
            spec["facts"] = [r["statement"] for r in bank.load(str(out)) if r["status"] == "verified"]
        if "history" in exposures:
            spec["attempts"] = [m["text"] for m in board.read_all(out) if not m["context"].get("opening")]
        db.write(out, "opening", spec)
    for seat in range(1, spec["count"] + 1):
        selections = spec.get("readings", [])
        exposure = selections[seat - 1] if seat <= len(selections) else "original"
        custom = exposure if isinstance(exposure, dict) else {}
        exposure = custom.get("exposure", "original") if custom else exposure
        if exposure not in ("original", "evidence", "history"):
            raise ValueError("Unknown opening exposure.")
        packet = {k: spec[k] for k in ("count", "theorem", "brief", "attachments", "survey", "knowledge_bank") if k in spec}
        if custom.get("specialty"):
            packet["specialty"] = str(custom["specialty"])
        if exposure in ("evidence", "history"):
            packet["established"] = spec.get("facts", [])
        if exposure == "history":
            packet["prior_work"] = spec.get("attempts", [])
        db.enqueue(
            out,
            "opening/reader/" + str(seat),
            "reading",
            "harness",
            dict(seat=seat, exposure=exposure, packet=packet),
            target="strategist_" + str(seat),
        )


def release_opening(out, cfg, jobs_list):
    """Only a newly frozen opening has peers. Return False while readers are still working."""
    spec = db.read(out, "opening")
    if "peers" not in spec or db.read(out, "opening-released") or db.read(out, "closure"):
        return True
    readers = {r["origin"]: r for r in jobs_list if r["kind"] == "reading"}
    panel = []
    for i in range(1, spec["count"] + 1):
        r = readers.get("opening/reader/" + str(i))
        if not r or r["state"] not in db.FINAL:
            return False
        panel.append(
            dict(
                author=r["target"],
                exposure=r["data"]["exposure"],
                state=r["state"],
                reading=r.get("result") if r["state"] == "done" else None,
            )
        )
    after = sp.read(Path(out, "human_help", "after_opening.md"))
    if after:
        board.post(
            out,
            "human",
            after,
            parse_mentions=False,
            context=dict(opening=True, chair_dispatch="opening/after_readings"),
        )
    for index in range(spec["peers"]):
        origin = "opening/peer/" + str(index + 1)
        identity = db.key(Path(out).name, origin)
        address = "researcher_j" + str(int(identity[:14], 16) + 1)
        data = dict(
            identity=identity,
            opening_peer=index + 1,
            panel=panel,
            survey=spec.get("survey"),
            handoff=after,
            attachments=spec.get("attachments", {}),
            question=prompt_text.load("hybrid/opening#peer"),
        )
        db.enqueue(
            out,
            origin,
            "investigation",
            "harness",
            data,
            target=address,
            rank=2,
            gated=family_chair.human_review(out, cfg),
        )
    db.write(
        out,
        "opening-released",
        dict(panel=panel, peers=spec["peers"], survey=spec.get("survey"), handoff=after, created=time.time()),
    )
    return True


def recall(out, identity):
    """Attach a colleague to a second roster without copying their session or old authority."""
    prior = next((r for r in family_roster(out) if r["identity"] == identity), None)
    if not prior or prior["role"] not in PRESETS:
        raise ValueError("Expected a visible family researcher identity from who.")
    with db.lock(out):
        peers = db.rows(out, "roster")
        existing = next((r for r in peers if r.get("identity") == identity), None)
        if existing:
            return existing["address"]
        role = prior["role"]
        address = role + "_j" + str(int(identity[:14], 16) + 1)
        seat = role + "#" + str(1 + sum(r["role"] == role for r in peers))
        db.write(
            out,
            "roster/" + db.key(seat),
            dict(
                address=address,
                seat=seat,
                identity=identity,
                role=role,
                created=time.time(),
                specialty=prior.get("specialty", role),
                origin=prior["project"],
            ),
        )
        return address


def writer(out, row):
    if not row.get("target") or row["kind"] not in ("turn", "investigation"):
        return None
    person = next((r for r in db.rows(out, "roster") if r["address"] == row["target"]), {})
    identity = person.get("identity") or row["data"].get("identity")
    if not identity:
        return None
    lock = family_capacity.reserve(db.root(out) / "research" / ".writers" / db.key(identity), 1)
    return lock if lock else False


def _norm(text):
    return " ".join(str(text or "").split())


def related(out, job):
    question = _norm(job["data"].get("question"))
    return [
        dict(id=j["id"], target=j["target"], state=j["state"])
        for j in db.rows(out)
        if question
        and j["id"] != job["id"]
        and j["state"] not in db.FINAL
        and j["kind"] == "investigation"
        and _norm(j["data"].get("question")) == question
    ]


def _methodologist_seats(cfg):
    n = (cfg.get("network") or {}).get("methodologists", 1)
    count = max(1, min(n, 5)) if type(n) is int else 1
    return ["methodologist", *[f"methodologist_j{i}" for i in range(2, count + 1)]]


def summon(out, cfg, row, d, source):
    preset = next(iter(d["args"]), "researcher").lower()
    local = d.get("scope", "")
    if (board.base_handle(preset) in DESIGNATED or preset.startswith("strategist_")) and not local:
        role = board.base_handle(preset)
        addresses = (
            _methodologist_seats(cfg)
            if role == "methodologist"
            else [{"strategist": "orchestrator", "evidence_extractor": "extractor", "messenger": "network"}.get(role, role)]
        )
        raise ValueError(
            "Designated role. Ask or invite "
            + " ".join("@" + a for a in addresses)
            + " or supply --scope with a local community ID."
        )
    if local and not any(x["id"] == local and x["kind"] == "community" for x in db.rows(out, "network")):
        raise ValueError("Unknown community. See network.")
    if not d.get("question") or (preset not in PRESETS | DESIGNATED and not d.get("specialty")):
        raise ValueError("Supply question: and a known preset or specialty:.")
    role = preset if preset in PRESETS else "researcher"
    identity = db.key(Path(out).name, source)
    address = role + "_j" + str(int(identity[:14], 16) + 1)
    data = dict(d, identity=identity, specialty=d.get("specialty") or preset)
    job = db.enqueue(
        out,
        source,
        "investigation",
        row["target"],
        data,
        parent=row,
        target=address,
        gated=family_chair.human_review(out, cfg),
    )
    return dict(id=job["id"], address=address, state=job["state"], similar=related(out, job))


def argument(out, row, d, source):
    ids = d["args"]
    items = [bank.get(out, i) for i in ids]
    if len(ids) < 2 or not all(items) or not d.get("proof") or not d.get("conditions"):
        raise ValueError("argument L1 L2 ... Ltarget requires local IDs, conditions: and proof:.")
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate premise or self-reference.")
    entry = dict(
        id="R" + db.key(source),
        premises=ids[:-1],
        conclusion=ids[-1],
        revisions={i: evidence.revision(v) for i, v in zip(ids, items)},
        author=row["target"],
        conditions=d["conditions"],
        proof=d["proof"],
        confidence=d.get("confidence", "unknown"),
    )
    statement = "Under " + entry["conditions"] + ", the following premises jointly imply the conclusion.\n"
    entry["statement"] = statement + "\n".join(
        ["Premise: " + v["statement"] for v in items[:-1]] + ["Conclusion: " + items[-1]["statement"]]
    )
    path = "arguments/" + entry["id"]
    if not db.read(out, path):
        db.write(out, path, dict(entry, created=time.time()))
    return entry["id"]

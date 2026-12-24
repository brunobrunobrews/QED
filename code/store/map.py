"""Read-only Research Map graph, topology, frame playback, and scenario queries.

Layer 0 (store): pure on-disk projections with zero model calls.
"""
from __future__ import annotations

from graphlib import CycleError, TopologicalSorter
from pathlib import Path
import re
import time

from shared import board
from shared import lemma_bank as bank
from store import immune as immune_store
from store import jobs as db
from store import questions as question_queue
from store import records as evidence
from store import tracks as track_store
from shared import subprojects as sp

_CHECK_RE = re.compile(
    r"\[HARNESS-EXECUTED PYTHON CHECK — PASSED IN ISOLATED SANDBOX\]\s*```python\s*\n(.*?)\n```\s*Observed output:\s*\n(.*?)\n\[Note to blind Referee:",
    re.S,
)


def _extract_check_witness(record: dict) -> dict | None:
    ind = record.get("independent") or {}
    ev = str(ind.get("evidence") or "")
    if not ev or "HARNESS-EXECUTED PYTHON CHECK" not in ev:
        return None
    m = _CHECK_RE.search(ev)
    if not m:
        return None
    return dict(code=m.group(1).strip()[:4000], output=m.group(2).strip()[:3000])


def _cached_papers(out) -> list[dict]:
    folder = db.folder(out) / "papers"
    if not folder.is_dir():
        return []
    items = []
    for p in sorted(folder.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True):
        if p.is_symlink():
            continue
        data = sp.read_object(p)
        if not data:
            continue
        text = str(data.get("text") or "")
        items.append(
            dict(
                id=p.stem,
                ref=str(data.get("ref") or data.get("arxiv_id") or data.get("url") or p.stem),
                title=str(data.get("title") or data.get("ref") or p.stem)[:160],
                url=str(data.get("url") or ""),
                source_kind=str(data.get("kind") or data.get("source") or ""),
                chars=len(text),
                fetched=float(data.get("fetched") or data.get("ts") or p.stat().st_mtime),
            )
        )
    return items[:24]


def _worker_workspaces(out) -> dict[str, list[dict]]:
    root = db.folder(out) / "workspaces"
    if not root.is_dir():
        return {}
    result: dict[str, list[dict]] = {}
    for d in sorted(root.iterdir()):
        if d.is_symlink() or not d.is_dir():
            continue
        files = []
        for f in sorted(d.rglob("*")):
            if f.is_symlink() or not f.is_file():
                continue
            rel = f.relative_to(d).as_posix()
            if rel.startswith(".") or "/__pycache__/" in ("/" + rel):
                continue
            try:
                st = f.stat()
                files.append(dict(path=rel, size=st.st_size, mtime=st.st_mtime))
            except OSError:
                continue
        if files:
            files.sort(key=lambda x: x["mtime"], reverse=True)
            result[d.name] = files[:12]
    return result


def _session_contexts(out) -> dict[str, dict]:
    root = Path(out, "research", "provider-sessions")
    if not root.is_dir():
        return {}
    contexts: dict[str, dict] = {}
    for p in root.glob("*/current.json"):
        if p.is_symlink():
            continue
        data = sp.read_object(p)
        agent = str(data.get("agent") or "")
        if not agent:
            continue
        # Map research/<address> (or research/<address>/<scope>) to <address> keeping largest live context.
        parts = agent.split("/")
        key = parts[1] if len(parts) >= 2 and parts[0] in ("research", "discussion", "board") else agent
        ctx = int(data.get("context_tokens") or 0)
        cap = int(data.get("max_context_tokens") or 0)
        turns = int(data.get("turns") or 0)
        prev = contexts.get(key)
        if not prev or ctx >= prev["context_tokens"]:
            contexts[key] = dict(
                agent=agent,
                turns=turns,
                context_tokens=ctx,
                max_context_tokens=cap,
                cumulative_tokens=int(data.get("cumulative_tokens") or 0),
            )
    return contexts

QUERIES = {"network", "what-if", "without", "affects", "requires", "gaps", "alternatives", "why", "changed", "compare"}


def _network_records(out) -> list[dict]:
    return list({r["id"]: r for r in db.rows(out, "network")}.values())


def _discussions(messages) -> dict:
    """Read-only discussion threads for legacy community playback."""
    topics, links = {}, {}
    for m in messages:
        ctx = m["context"]
        if m["to"] or m["type"] == "event":
            continue
        parent = links.get(m.get("reply_to"))
        if parent and ctx.get("verb") == "thread" and parent["author"] == m["from"]:
            parent["open"] = m["text"].splitlines()[0] != "close"
        elif parent and parent["open"] and ctx.get("verb") == "reply" and not ctx.get("progress"):
            links[m["id"]] = parent
            parent["replies"].append("M" + str(m["id"]))
            if m["from"] not in parent["participants"]:
                parent["participants"].append(m["from"])
        elif not m.get("reply_to") and (
            ctx.get("thread") == "discussion"
            or ctx.get("work_update")
            or ctx.get("research")
            or ctx.get("verb") == "post"
            or m["type"] == "question"
        ):
            links[m["id"]] = topics[m["id"]] = dict(
                author=m["from"], text=m["text"], replies=[], participants=[], open=True
            )
    return topics


def graph(out) -> dict:
    claims = {
        r["id"]: dict(
            id=r["id"],
            text=r["statement"],
            status=r["status"],
            revision=evidence.revision(r),
            depends=r.get("depends") or [],
            **({"given": r["given"]} if r.get("given") else {}),
            **({"check_witness": w} if (w := _extract_check_witness(r)) else {}),
        )
        for r in bank.load(str(out))
    }
    edges = []
    for r in db.rows(out, "arguments"):
        current = all(claims.get(k, {}).get("revision") == v for k, v in r["revisions"].items())
        review = db.read(out, "argument-checks/" + db.key(r["id"]))
        edges.append(dict(r, current=current, checked=current and review.get("verdict") == "VERIFIED", review=review))
    advisory = []
    live = evidence.graph_revisions(out)
    for file in sorted(Path(out, "research").glob("graph-*.json")):
        if file.is_symlink():
            continue
        doc = sp.read_object(file)
        for edge in doc.get("edges") or []:
            if not isinstance(edge, dict) or not all(isinstance(edge.get(k), str) for k in ("from", "to", "why", "relation")):
                continue
            advisory.append(dict(edge, origin=file.stem, sources=doc.get("sources", []),
                                 current=evidence.edge_current(edge, live), unpinned=not edge.get("pins")))
    return dict(claims=claims, arguments=edges, links=advisory, revision=db.key(claims, edges, advisory))


def _live_throngs(out, all_jobs: list[dict]) -> list[dict]:
    """Group currently active Explorers sharing a Thread or Track locus (chemotactic throngs)."""
    by_locus: dict[str, dict] = {}
    for j in all_jobs:
        if j.get("kind") != "investigation" or j.get("state") in db.FINAL:
            continue
        data = j.get("data") or {}
        thread = data.get("thread") or ""
        track = data.get("track") or ""
        q = " ".join(str(data.get("question") or "").split())
        key = thread or (f"track:{track}" if track else f"q:{q[:80]}")
        if not key:
            continue
        grp = by_locus.setdefault(
            key,
            dict(
                locus=key,
                thread=thread,
                track=track,
                question=q[:160],
                occupants=[],
            ),
        )
        addr = j.get("target") or ""
        if addr and addr not in grp["occupants"]:
            grp["occupants"].append(addr)
    rows = []
    for grp in by_locus.values():
        k = len(grp["occupants"])
        if k >= 1:
            rows.append(dict(grp, size=k, crowding_divisor=1 + k * k))
    rows.sort(key=lambda r: (-r["size"], r["locus"]))
    return rows


def topology(out, view=None) -> dict:
    review = evidence.assessment(out)
    all_jobs = db.rows(out)
    circuits_raw = db.read(out, "circuit") or {}
    circuits = {
        seat: dict(entry, open=db.circuit_open(out, seat))
        for seat, entry in circuits_raw.items()
        if isinstance(entry, dict) and (entry.get("open") or int(entry.get("failures") or 0) > 0)
    }
    data = dict(
        view or graph(out),
        roster=db.rows(out, "roster"),
        records=_network_records(out),
        tracks=track_store.views(out),
        immune=immune_store.danger_scan(out),
        throngs=_live_throngs(out, all_jobs),
        field_homeostasis=question_queue.curation_delta(out, {}),
        state_markdown=question_queue.read_state(out),
        circuits=circuits,
        papers=_cached_papers(out),
        workspaces=_worker_workspaces(out),
        session_contexts=_session_contexts(out),
        acceptance=review["status"],
        assessment=review,
        work=[
            dict(
                id=j["id"],
                state=j["state"],
                target=j["target"],
                track=(j.get("data") or {}).get("track") or "",
                thread=(j.get("data") or {}).get("thread") or "",
                question=j["data"].get("question"),
                objective=j["data"].get("objective"),
                scope=j["data"].get("scope"),
            )
            for j in all_jobs
            if j["kind"] in ("investigation", "project", "reading", "prove")
        ],
        in_progress=[],
    )
    if any(r["kind"] == "community" and re.fullmatch(r"M\d+", r.get("thread") or "") for r in data["records"]):
        topics = _discussions(board.read_all(out))
        for r in data["records"]:
            if r["kind"] == "community" and re.fullmatch(r"M\d+", r.get("thread") or ""):
                topic = topics.get(int(r["thread"][1:]))
                if topic:
                    r.update(participants=topic["participants"], replies=topic["replies"], active=topic["open"])
    data["revision"] = db.key(data)
    return data


def capture(out) -> None:
    """Store changed layers once, keeping chronological references even after a reversion."""
    try:
        _capture(out)
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(f"[Research Map] Snapshot deferred: {error}")


def _capture(out) -> None:
    data = topology(out)
    last = db.read(out, "map-head")
    visibility = db.key(db.read(out, "exposure"))
    if last.get("revision") == data["revision"] and last.get("visibility") == visibility:
        return
    layers = {}
    for name, value in data.items():
        stamp = db.key(name, value)
        if last.get("layers", {}).get(name) != stamp:
            db.write(out, "map-data/" + stamp, dict(value=value))
        layers[name] = stamp
    frame = dict(created=time.time(), revision=data["revision"], layers=layers, visibility=visibility)
    db.write(out, "frames/" + db.key(frame), frame)
    db.write(out, "map-head", frame)


def playback(out, frame="") -> dict:
    visibility = db.key(db.read(out, "exposure"))
    frames = [r for r in db.rows(out, "frames") if r.get("visibility") == visibility]
    index = [dict(created=r["created"], revision=r["revision"]) for r in frames]
    if not frame:
        return dict(query(out, "network", []), timeline=index)
    record = next((r for r in frames if str(r["created"]) == str(frame)), None)
    if not record:
        raise ValueError("This snapshot is unavailable.")
    data = {}
    for key_name, stamp in record["layers"].items():
        if not re.fullmatch(r"[a-f0-9]{24}", stamp):
            raise ValueError("Invalid layer.")
        value = db.read(out, "map-data/" + stamp).get("value")
        if db.key(key_name, value) != stamp:
            raise ValueError("Snapshot layer unavailable.")
        data[key_name] = value
    return dict(data, timeline=index)


def unresolved_cycles(rules, missing) -> list:
    """Find mutually dependent gaps without using circular support to reach a claim."""
    edges = {}
    for r in rules:
        if r["current"] and r["conclusion"] in missing and r.get("review", {}).get("verdict") != "REFUTED":
            edges.setdefault(r["conclusion"], set()).update(missing.intersection(r["premises"]))
    cycles = []
    while edges:
        try:
            TopologicalSorter(edges).prepare()
            break
        except CycleError as error:
            path = error.args[1]
            cycles.append(path)
            for claim in path:
                edges.pop(claim, None)
    return cycles


def query(out, verb, args, exploratory=False, active=False) -> dict:
    view = graph(out)
    if verb == "network":
        return dict(
            topology(out, view),
            family=evidence.family_roster(out),
            revisions=db.rows(out, "network"),
            history=db.rows(out, "versions"),
        )
    claims = view["claims"]
    args = list(args)
    unmapped = []
    if active:
        for j in db.rows(out):
            if j["kind"] in ("investigation", "project", "prove") and j["state"] not in db.FINAL:
                target = j["data"].get("objective")
                if target in claims:
                    args.append(target)
                else:
                    unmapped.append(j["id"])
    edges = view["arguments"]
    known = set(claims) | {r["id"] for r in edges}
    if set(args) - known:
        raise ValueError("Unknown references: " + ", ".join(sorted(set(args) - known)))
    excluded = set(args) if verb == "without" else set()
    assume = set(args) if verb == "what-if" else set()
    conflicts = [i for i in assume if i not in claims or claims[i]["status"] == "refuted"]
    if conflicts:
        raise ValueError("Conflicting or invalid assumptions: " + ", ".join(conflicts))
    known_conflicts = [e for e in view["links"] if e["current"] and e["relation"] == "contradicts" and {e["from"], e["to"]} <= assume]
    if known_conflicts:
        return dict(scenario=verb, revision=view["revision"], conflicts=known_conflicts, reachable=[], assumed=sorted(assume))
    support = set(assume)
    rules = [
        dict(id="bank/" + i, premises=c["depends"], conclusion=i, checked=True, current=True)
        for i, c in claims.items()
        if c["status"] == "verified"
    ] + edges
    if exploratory:
        for edge in view["links"]:
            if not edge["current"]:
                continue
            a, b = edge["from"], edge["to"]
            if a in claims and b in claims and edge["relation"] in ("sufficient", "equivalent"):
                for x, y in ([(a, b), (b, a)] if edge["relation"] == "equivalent" else [(a, b)]):
                    rules.append(dict(id=db.key(edge, x), premises=[x], conclusion=y, checked=False, current=True, advisory=edge))
    reached = set()
    while True:
        before = len(support)
        for r in rules:
            c = r["conclusion"]
            if not r["current"] or r["id"] in excluded or c in excluded or claims[c]["status"] == "refuted":
                continue
            if r.get("review", {}).get("verdict") == "REFUTED":
                continue
            if r.get("conditions", "none").strip().casefold() != "none" and not exploratory:
                continue
            if (r["checked"] or exploratory) and set(r["premises"]) <= support:
                support.add(c)
                reached.add(r["id"])
        if len(support) == before:
            break
    focus = set(args)
    if verb in ("requires", "affects", "why", "alternatives", "compare"):
        while True:
            before = len(focus)
            for r in rules:
                if verb == "affects":
                    if focus.intersection(r["premises"]):
                        focus.add(r["conclusion"])
                elif r["conclusion"] in focus:
                    focus.update(r["premises"])
            if len(focus) == before:
                break
        rules = [r for r in rules if r["conclusion"] in focus]
    else:
        focus = set(claims)
    grounded = set()
    while True:
        before = len(grounded)
        for r in rules:
            if (
                r["id"] in reached
                and r["checked"]
                and r.get("conditions", "none").strip().casefold() == "none"
                and set(r["premises"]) <= grounded
            ):
                grounded.add(r["conclusion"])
        if len(grounded) == before:
            break
    relevant = [e for e in view["links"] if {e["from"], e["to"]} & focus]
    return dict(
        links=relevant,
        conditional=sorted((support - grounded) & focus),
        # What was checked under an assumption, once this scenario supplies all of it.
        follows=[dict(id=i, given=c["given"], text=c["text"]) for i, c in claims.items()
                 if verb == "what-if" and c["status"] == "verified" and c.get("given") and set(c["given"]) <= support],
        revision=view["revision"],
        scenario=verb,
        exploratory=exploratory,
        assumed=sorted(assume),
        excluded=sorted(excluded),
        unmapped=unmapped,
        reachable=sorted(support & focus),
        cycles=unresolved_cycles([r for r in rules if r["id"] not in excluded], focus - support - excluded),
        gaps=sorted(focus - support),
        paths=[dict(r, used=r["id"] in reached, missing=sorted(set(r["premises"]) - support)) for r in rules],
        history=db.rows(out, "versions") if verb == "changed" else [],
    )

"""Versioned Bank records, support pins, acceptance assessments, and watcher signals.

Layer 0 (store): pure on-disk state with zero model calls and zero imports of kernel/hybrid.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import time

from shared import knowledge
from shared import lemma_bank as bank
from shared import settings
from store import jobs as db


def revision(item: dict) -> str:
    return db.key({k: item.get(k) for k in ("statement", "status", "source", "depends", "independent")})


def graph_revisions(out):
    """Only public local records may support a visible advisory edge."""
    from shared import board
    pins = {c["id"]: revision(c) for c in bank.load(out) if c["status"] != "archived"}
    pins.update({"M"+str(m["id"]): db.key(m) for m in board.read_all(out)
                 if not m["to"] and not m["context"].get("withdrawn")})
    for group in ("tracks", "questions"):
        pins.update({x["id"]: db.key(x) for x in db.rows(out, group)})
    return pins


def pin_edges(out, edges, snapshot=None):
    pins = graph_revisions(out) if snapshot is None else snapshot
    for edge in edges:
        support = [edge["why"],edge.get("sources"),edge.get("evidence"),edge.get("depends")]
        refs = {edge["from"], edge["to"], *re.findall(r"\b[MLQT]\d+\b", str(support))}
        edge["pins"] = {k: pins.get(k) for k in sorted(refs)}
    return edges


def edge_current(edge, live):
    pins = edge.get("pins")
    return (isinstance(pins, dict) and edge.get("from") in pins and edge.get("to") in pins
            and all(v and live.get(k) == v for k, v in pins.items()))


def archive(out, entry: dict) -> str:
    stamp = revision(entry)
    name = "versions/" + db.key(entry["id"], stamp)
    if not db.read(out, name):
        db.write(out, name, dict(entry, revision=stamp, created=time.time()))
    return stamp


def record_review(out, claim, proof, deps, verdict, reason, scope="claim") -> None:
    # Reviewer scratch, routing metadata and private motivations stay out.
    data = dict(statement=claim, evidence=proof, dependencies=deps, scope=scope, verdict=verdict, reason=reason)
    name = "verdicts/" + db.key(data)
    if not db.read(out, name):
        db.write(out, name, dict(data, created=time.time()))


def copy_record(out, source: str):
    """Import exact conditions and evidence, retaining provenance across corrections."""
    project, sep, lid = source.partition("/")
    other = next((p for p in knowledge.visible(out) if p.name == project), None)
    if not sep or not other or not re.fullmatch("L[0-9]+", lid):
        raise ValueError("Unknown family source.")
    item = bank.get(str(other), lid)
    if not item or item["status"] != "verified" or not item.get("independent"):
        raise ValueError("A family source needs verified evidence.")
    proof = item["independent"]["evidence"]
    prerequisites = item["independent"].get("dependencies", {})
    statement = item["statement"]
    if prerequisites:
        statement = "Assuming " + json.dumps(prerequisites, ensure_ascii=False) + " — " + statement
    return other, item, dict(statement=statement, proof=proof)


def reconcile_copies(out) -> None:
    family = {p.name: p for p in knowledge.visible(out)}
    for ref in db.rows(out, "copies"):
        if ref.get("stale"):
            continue
        project, lid = ref["source"].split("/", 1)
        item = bank.get(str(family[project]), lid) if project in family else None
        if item and revision(item) == ref["revision"]:
            continue
        with bank._lock(out):
            entries = bank.load(out)
            for entry in entries:
                if entry["id"] == ref["local"] and revision(entry) == ref["local_revision"]:
                    entry.update(status="proposed", note="Source revision changed. Reassess before reuse.")
                    bank._demote_dependents(entries, entry["id"])
                    bank._save(out, entries)
                    break
        db.write(out, "copies/" + ref["key"], dict(ref, stale=True))


def compact_bank_material(item: dict, changed: bool = False) -> dict:
    """Keep mathematical statement, metadata and verdict reason without multi-page proof dumps."""
    compact = {
        k: item[k]
        for k in ("id", "statement", "status", "kind", "scope", "depends", "author", "note")
        if k in item and item[k] not in (None, "", [])
    }
    ind = item.get("independent")
    if isinstance(ind, dict):
        summary = {k: ind[k] for k in ("reason", "dependencies") if ind.get(k)}
        ev = ind.get("evidence")
        if isinstance(ev, str) and ev.strip():
            ev_s = ev.strip()
            summary["evidence"] = (
                ev_s[:600] + f"… [truncated; use knowledge history {item['id']}]" if len(ev_s) > 600 else ev_s
            )
        if summary:
            compact["independent"] = summary
    if changed:
        compact["changed_prerequisite"] = True
    return compact


_compact_bank_material = compact_bank_material


def watch(out, cfg, event: str, material, targets) -> bool:
    """Dedup by event revision and recipient even across dispatcher restarts."""
    created = False
    for role in targets:
        if role == "connector" and not settings.parallel(cfg)["lightbulb"]:
            continue
        target_root = (
            db.root(out)
            if not knowledge.independent(out) and role in ("synthesizer", "immune", "connector", "teacher")
            else Path(out)
        )
        if target_root != Path(out).resolve() and not db.read(target_root, "sitting"):
            target_root = Path(out)
        source = Path(out).name + "/" + event
        ident = "signals/" + db.key(source, role)
        if not db.read(target_root, ident):
            db.write(target_root, ident, dict(id=ident, source=source, target=role, created=time.time(), material=material))
            created = True
    return created


def routine(row: dict) -> bool:
    return row["kind"] == "turn" and row.get("origin", "").startswith("watch/") and bool(row["data"].get("watch"))


def untouched(row: dict) -> bool:
    return (
        routine(row)
        and row["state"] == "ready"
        and not row.get("started")
        and not row.get("number")
        and not row.get("conversation")
        and not row.get("hold")
        and not row.get("interventions")
        and not row["data"].get("direction")
        and row["rank"] == 3
    )


def family_roster(out) -> list[dict]:
    return [dict(r, project=p.name) for p in knowledge.visible(out) for r in db.rows(p, "roster") if r.get("identity")]


def pin_support(out, proof: str, support: dict) -> dict:
    pins = dict(support)
    for ref in set(re.findall(r"(?<!\w)L[1-9]\d*(?!\w)", proof)):
        item = bank.get(out, ref)
        if item:
            pins.setdefault(ref, revision(item))
    return pins


def support_changes(out, support: dict, visited=frozenset()) -> list[str]:
    changes = []
    for ref, stamp in support.items():
        ident = (str(Path(out).resolve()), ref)
        item = bank.get(out, ref)
        if ident in visited or not item or revision(item) != stamp or item["status"] != "verified":
            changes.append(ref + " · " + stamp + " -> " + (revision(item) if item else "missing"))
            continue
        for copy in db.rows(out, "copies"):
            if copy.get("local") != ref or copy.get("local_revision") != stamp:
                continue
            project, _, source = copy["source"].partition("/")
            other = next((p for p in knowledge.visible(out) if p.name == project), None)
            if copy.get("stale") or other is None or support_changes(other, {source: copy["revision"]}, visited | {ident}):
                changes.append(ref + " · source changed · " + copy["source"])
    return changes


def assessment(out) -> dict:
    closure = db.read(out, "closure")
    if closure.get("state") != "complete":
        return dict(status="", changes=[])
    review = db.read(out, "acceptance-review")
    results = []
    for job in db.rows(out):
        if not job.get("verified") and job["id"] != closure["execution"]:
            continue
        receipt = db.read(out, "accepted/" + db.key(job["id"]))
        if not receipt and job["id"] != closure["execution"]:
            continue
        support = receipt.get("support", job["data"].get("support", {}))
        results.append(dict(execution=job["id"], support=support, changes=support_changes(out, support)))
    changes = [c for r in results for c in r["changes"]]
    status = "Accepted" if any(not r["changes"] for r in results) else "Acceptance under review"
    if review.get("execution") == closure["execution"] and not any(
        r["execution"] != closure["execution"] and not r["changes"] for r in results
    ):
        status = "Acceptance withdrawn"
    return dict(status=status, changes=changes, arguments=results, reason=review.get("reason", ""))


def acceptance(out) -> str:
    return assessment(out)["status"]

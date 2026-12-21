"""Family memory. Derived records retain their source identity and confer no proof authority."""
from pathlib import Path
import re

from shared import private_review
from shared import subprojects as sp
from modes.tight import strategies


def text(row, *fields):
    return {k:row[k].strip() for k in fields if isinstance(row.get(k), str) and row[k].strip()}


def decisions(root):
    """Derive the whole history from committed actions, including decisions outside the recent window."""
    from shared import knowledge
    family = {p.name for p in knowledge.visible(root)}
    for file in sorted((root / "research" / "allocations").glob("*.json")):
        if file.is_symlink():
            continue
        row = sp.read_object(file)
        if row.get("project") not in family or not row.get("action"):
            continue
        info = text(row, "project", "event", "action", "reason", "test", "stop_if", "survived",
                    "obstacle", "resume_when")
        info["receipt"] = f"research/allocations/{file.name}"
        yield dict(id=f"{root.name}/allocation-{file.stem}", kind="decision", status="recorded",
                   author="strategist", statement=info)
    folder = root / "research" / "hybrid"
    for file in sorted(folder.glob("*.json"), key=lambda p: (len(p.name), p.name)):
        if file.is_symlink() or not re.fullmatch(r"[1-9]\d*", file.stem):
            continue
        row = sp.read_object(file)
        if not row.get("done") or not row.get("action"):
            continue
        info = text(row, "action", "reason", "question", "memo", "return_when", "survived",
                    "obstacle", "resume_when", "change", "gap", "test", "verification_source")
        jobs = row.get("jobs")
        if isinstance(jobs, list):
            info["jobs"] = [text(job, "question", "to", "resume") for job in jobs if isinstance(job, dict)]
        info["receipt"] = f"research/hybrid/{file.name}"
        info["outcome"] = row.get("result")
        yield dict(id=f"{root.name}/decision-{file.stem}", kind="decision", status="recorded",
                   author=row.get("agent") or "strategist", statement=info)


def closeouts(root, routes):
    # Keep an explicit return condition discoverable after the original batch leaves the window.
    folder = root / "research" / "hybrid" / "events"
    for path in sorted(folder.glob("*.json")):
        if path.is_symlink():
            continue
        record = sp.read_object(path)
        event = record.get("event") or {}
        if event.get("kind") == "blocked":
            yield dict(id=f"{root.name}/close-{path.stem}", kind="closeout", status="advisory",
                       statement=dict(event, assignment=record.get("source"), review=record.get("reason")))
    for sid, entry in routes.items():
        for report in entry.get("judgments", []):
            j = strategies.full_report(str(root), sid, report)
            attempt = j.get("attempt")
            if type(attempt) is not int:
                continue
            lesson = sp.read_object(root / "research" / f"teacher-{attempt}.json")
            yield dict(id=f"{root.name}/close-{sid}-{attempt}", kind="closeout", status="advisory",
                       statement=dict(route=sid, disposition=j.get("verdict"),
                                      survived=lesson.get("learned") or j.get("strongest"),
                                      obstacle=j.get("gap"), warning=lesson.get("warning"),
                                      resume_when=j.get("reopen_if") or lesson.get("resume_when") or lesson.get("next_test"),
                                      judgment=f"{root.name}/{sid}/attempt-{attempt}"))


def index(root):
    data = sp.read_object(Path(root, "research", "retrospective.json"))
    return data if data.get("schema") == 1 and data.get("project") == Path(root).name else {}


def enrich(data, key, note):
    """Materialize candidate questions only while their original evidence is unchanged."""
    item = data.get("notes", {}).get(key)
    if item and item["version"] == private_review.digest(note) and "question" not in note:
        return dict(note, **item["inquiry"], retrospective=True, status="advisory")
    return note


def consolidate(out):
    """Local replay, no provider calls, journal edits or synthetic proof judgments."""
    from shared import knowledge
    result = {}
    for root in knowledge.visible(out):
        directory = knowledge.folder(root)
        notes = {}
        for file in sorted(directory.glob("note-*.json")):
            if file.is_symlink():
                continue
            note = sp.read_object(file)
            fields = text(note, "claim", "conditions", "evidence", "next")
            if note.get("question") or len(fields) != 4:
                continue
            inquiry = dict(question="Does this proposed next step still address the original finding? " + fields["next"],
                           test=fields["next"], why="Reassess the recorded result under its original conditions. "
                           + fields["claim"])
            notes[file.stem] = dict(version=private_review.digest(note), inquiry=inquiry)
        rows = list(knowledge.records(root, local=True))
        # References rather than copied facts. The live view always reads the underlying receipt.
        refs = {kind:sorted(r["id"] for r in rows if r["kind"] == kind)
                for kind in ("decision", "closeout", "partial", "assignment", "debrief", "failed_approach")}
        data = dict(schema=1, project=root.name, notes=notes, sources=refs)
        if index(root) != data:
            sp.write(directory / "retrospective.json", data)
        result[root.name] = dict(recovered=len(notes), **{k:len(v) for k,v in refs.items()})
    return result


def recall(out, query, limit=5, *, exclude=()):
    """Return concise decision context and stable IDs for complete evidence via the Teacher."""
    from shared import knowledge
    docs = {}
    excluded = {f"{Path(out).name}/decision-{n}" for n in exclude}
    for root in knowledge.visible(out):
        routes = strategies.statuses(str(root)) if (root / "strategies").is_dir() else {}
        for record in (*decisions(root), *closeouts(root, routes)):
            data = record["statement"]
            if record["id"] in excluded or data.get("action") == "invalid":
                continue
            docs[record["id"]] = {k:v for k,v in data.items() if k not in ("outcome", "receipt") and v}
            if data.get("outcome"):
                docs[record["id"]]["outcome"] = data["outcome"]
    keys = knowledge.related(query, docs, len(docs))
    # Reserve room for a matching obstacle even if many old assignments share the same vocabulary.
    chosen = keys[:limit]
    if chosen and not any("/close-" in key for key in chosen):
        chosen[-1] = next((k for k in keys if "/close-" in k), chosen[-1])
    def excerpt(value):
        s = str(value)
        return s if len(s) <= 450 else s[:450] + " [excerpt]"
    return [dict(id=k, context={field:excerpt(value) for field,value in docs[k].items()})
            for k in chosen]


def nominations(answer, sources):
    selected = []
    items = answer.get("nominate")
    for row in items if isinstance(items, list) else []:
        if not isinstance(row, dict) or len(text(row, "source", "why")) != 2:
            continue
        key = row["source"]
        src = sources.get(key, {})
        if (src.get("kind") in ("finding", "partial", "lemma", "counterexample", "observation", "conjecture", "technique", "negative_result")
                and src.get("status") in ("proposed", "provisional")
                and not any(x["source"] == key for x in selected)):
            selected.append(dict(source=key, why=row["why"], version=private_review.digest(src)))
    return selected


async def verify(out, cfg, tracker, source):
    """One scoped check, using the same independent verifier as on-demand VERIFY."""
    from shared import knowledge
    from shared import lemma_bank as bank
    from shared import settings
    if not settings.bank(cfg)["enabled"] or not settings.bank(cfg)["independent_verify"]:
        return {"error":"Independent lemma verification is disabled."}
    root = Path(out).resolve()
    if not isinstance(source, str) or not source.startswith(root.name + "/"):
        return {"error":"Check a local record. Restate sibling results locally first."}
    def current():
        return next((r for r in knowledge.records(root, local=True) if r["id"] == source), None)
    entry = current()
    if not entry:
        return {"error":"Unknown source."}
    deps = {}
    candidate = None
    if entry["kind"] in ("question", "finding", "observation", "conjecture", "technique", "negative_result", "counterexample") and "/note-" in source:
        note = entry["statement"]
        if len(text(note, "conditions", "claim", "evidence")) != 3:
            return {"error":"Supply a precise claim with assumptions and evidence."}
        statement = note["conditions"] + "\n" + note["claim"]
        proof = note["evidence"]
        for existing in bank.load(str(root)):
            if (existing["source"].get("step") == source and existing["statement"] == statement
                    and existing.get("independent", {}).get("evidence") == proof
                    and existing["status"] in ("verified", "refuted")):
                return dict(source=source, verdict=existing["status"].upper(), bank_id=existing["id"],
                            reason=existing["independent"]["reason"])
    elif entry["kind"] in ("partial", "lemma", "counterexample") and entry["status"] == "proposed":
        candidate = bank.get(str(root), source.split("/", 1)[1])
        if not candidate:
            return {"error":"Candidate withdrawn."}
        statement = candidate["statement"]
        for lid in candidate.get("depends", []):
            dep = bank.get(str(root), lid)
            if not dep or dep["status"] != "verified":
                return {"error":"Unverified dependency."}
            deps[lid] = dep["statement"]
        path = bank.source_file(str(root), candidate)
        if not path or not Path(path).is_file() or not Path(path).resolve().is_relative_to(root):
            return {"error":"No local evidence file. Request a self-contained finding."}
        proof = sp.read(Path(path))
    else:
        return {"error":"This record is not a proposed mathematical result."}
    if not proof:
        return {"error":"Missing evidence."}
    verdict, reason = await private_review.check_claim(str(root), cfg, tracker, statement, proof, deps)
    if current() != entry or (candidate is not None and sp.read(Path(path)) != proof):
        return {"error":"The source changed. Reassess before checking again."}
    result = dict(source=source, verdict=verdict, reason=reason)
    if verdict in ("VERIFIED", "REFUTED"):
        if candidate is None:
            candidate = bank.add(str(root), "teacher", statement, 0, 0, 0, step=source, scope="general",
                                 kind="counterexample" if note.get("category") == "counterexample" else "lemma")
        if candidate["statement"] != statement or not bank.independent_result(
                str(root), candidate, verdict, reason, proof, deps):
            return {"error":"Existing decision or dependency changed. Inspect the current Bank."}
        result["bank_id"] = candidate["id"]
    return result

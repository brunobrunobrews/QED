"""Read-only evidence for decisions, plus advisory family memory and transfer leads."""
import asyncio
from collections import Counter, defaultdict, deque
from weakref import WeakValueDictionary
import json
from pathlib import Path
import re

from shared import board
from store import jobs as hybrid_store
from modes.tight import investigations
from modes.tight import institution
from shared import knowledge
from modes.tight import lightbulb
from shared import private_review
from shared import prompt_text
from shared import settings
from modes.tight import strategies
from shared import subprojects as sp


def review_evidence(out, key, feedback, owner, route=""):
    """Record a failed draft or escalation without giving it proof status."""
    if feedback:
        path = knowledge.folder(out) / f"finding-review-{private_review.digest([key, route])}.json"
        if not path.exists():
            sp.write(path, dict(assignment=dict(kind="failed check", agent=owner, route=route, question=key),
                                status="provisional", result=feedback))


def concentration(out):
    """Count observed assignments, never infer mathematical independence from a role."""
    folder = hybrid_store.folder(out)
    numbers = sorted(int(p.stem) for p in folder.glob("*.json") if re.fullmatch(r"[1-9]\d{0,8}", p.stem))
    actions, owners, recent = Counter(), Counter(), []
    for n in numbers[-12:]:
        row = sp.read_object(folder / f"{n}.json")
        if not row.get("done"):
            continue
        action = row.get("action", "")
        actions[action] += 1
        team = []
        if action == "branches" and isinstance(row.get("result"), list):
            team = [r["address"] for r in row["result"]
                    if isinstance(r, dict) and isinstance(r.get("address"), str)]
        elif action == "independent" and isinstance(row.get("result"), dict) and row["result"].get("phenomenon"):
            team = [f"strategist_{row.get('seat', 1)}"]
        elif action == "summon" and row.get("agent"):
            team = [row["agent"]]
        owners.update(team)
        recent.append(dict(number=n, action=action, team=sorted(team)))
    streak = 0
    for item in reversed(recent):
        if not item["team"] or item["team"] != recent[-1]["team"]:
            break
        streak += 1
    return dict(sample=[x["number"] for x in recent], actions=dict(actions), assignments=dict(owners),
                consecutive_same_team=streak, last_team=recent[-1]["team"] if recent else [])


def portfolio(out):
    routes = strategies.statuses(out) if Path(out, "strategies").is_dir() else {}
    saved = sp.read_object(Path(out, "research", "continuity.json"))
    members = {p.name for p in knowledge.visible(out)}
    if set(saved.get("members", [])) != members:
        saved = {}
    return dict(activity=concentration(out), questions=knowledge.question_brief(out),
                untried=[sid for sid, item in routes.items() if item["status"] == "untried"],
                blocked={sid: entry.get("gap") for sid, entry in (lightbulb.gaps(out) if routes else {}).items()},
                teacher=saved.get("memory"), nominations=saved.get("nominations", []), connections=saved.get("connections", []),
                related_sources=saved.get("recalled", []))


def _excerpt(text, size=1400):
    value = text if isinstance(text, str) else json.dumps(text, ensure_ascii=False, default=str)
    return value if len(value) <= size else value[:size] + " [excerpt]"


def inputs(out):
    """Scoped, stable references. Only the harness picks recipients and project roots."""
    targets, evidence, recipients = {}, {}, {}
    linked = knowledge.linked_tests(out)
    for root in knowledge.visible(out):
        def target(key, gap, owner="strategist"):
            ref = f"{root.name}/{key}"
            targets[ref] = dict(gap=_excerpt(gap, 700), owner=owner)
            recipients[ref] = (root, owner)

        for sid, item in (lightbulb.gaps(str(root)) if (root / "strategies").is_dir() else {}).items():
            target(sid, item["gap"])
        for row in sp.requests(root):
            if row["state"] == "parked" and not row.get("dismiss_request"):
                target(row["id"], dict(question=row["theorem"], obstacle=row.get("resume_when")), row.get("owner", "strategist"))
            if row["state"] == "returned":
                evidence[f"{root.name}/return-{row['id']}"] = dict(kind="child proof", text=row["theorem"])
        for task in investigations.portfolio(root):
            target(task["id"], task.get("unresolved") or task.get("test") or task.get("claim"), task.get("owner"))
        # Keep the newest actual obstacle per contributor and route. Older evidence
        # is still available through Bank search.
        seen = set()
        paths = list((root / "research").glob("checkpoint-*.json"))
        for path in sorted(paths, key=_modified, reverse=True):
            if path.is_symlink():
                continue
            note = sp.read_object(path)
            key = (note.get("actor"), note.get("route"))
            if key in seen:
                continue
            seen.add(key)
            if note.get("obstruction"):
                target(path.stem, note["obstruction"], note.get("actor"))
        checks = {}
        for record in knowledge.records(root, local=True):
            if record["kind"] in ("dependencies", "debrief", "claim"):
                continue
            statement = record.get("statement")
            if record["kind"] in ("closeout", "decision") or ("/note-" in record["id"] and record["kind"] != "question"):
                if statement.get("resume_when"):
                    target(record["id"].partition("/")[2], dict(
                        resume_when=statement["resume_when"], obstacle=statement.get("obstacle")))
            if record["kind"] in ("closeout","decision"):
                # A reason to revisit is a target, never new evidence for the very same gap.
                continue
            if record["kind"] == "question":
                pending = knowledge.outstanding(linked.get(record["id"], []))
                if record["id"] not in linked or pending:
                    gap = {k:statement[k] for k in ("question","conditions","why","challenge","test","evidence","retrospective","resume_when") if k in statement}
                    if pending:
                        gap = dict(question=statement["question"], open_tests=pending, context=gap)
                    target(record["id"].partition("/")[2], gap, statement.get("address") or statement.get("actor"))
                    if statement.get("retrospective"):
                        targets[record["id"]]["retrospective"] = True
                # Only an actual reported finding can also be a source.
                if statement.get("claim"):
                    finding = {k:statement[k] for k in ("claim","conditions","evidence") if k in statement}
                    evidence[record["id"]] = dict(kind="finding", status="provisional", text=_excerpt(finding))
                continue
            if record["kind"] == "assignment" and isinstance(statement, dict):
                mission = statement.get("assignment") or {}
                if mission.get("kind") == "failed check":
                    name = record["id"].split("/", 1)[1]
                    owner = mission.get("agent")
                    stamp = _modified(root / "research" / (name + ".json"))
                    slot = (owner, mission.get("route", ""))
                    if slot not in checks or stamp > checks[slot][0]:
                        checks[slot] = (stamp, name, statement.get("result"))
                statement = dict(assignment=statement.get("assignment"), result=statement.get("result"),
                                 discussion=statement.get("steps"))
            evidence[record["id"]] = dict(kind=record["kind"], status=record.get("status"),
                text=_excerpt(statement), gap=_excerpt(record.get("gap", "")))
        for (owner, _), (_, name, gap) in checks.items():
            target(name, gap, owner)
    return evidence, targets, recipients


def _modified(path):
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return 0


def _sample(evidence, keys, roots):
    """Interleave kinds and projects so a prolific contributor cannot bury another project."""
    groups = defaultdict(deque)
    def recency(key):
        project, name = key.split("/", 1)
        if name.startswith(("note-", "finding-")) and "/" not in name and "\\" not in name:
            return _modified(roots[project] / "research" / (name + ".json"))
        return 0
    # Reserve up to a third of the packet for the latest set of sibling reports.
    # Otherwise one recent contrary result can be lost among many older kinds.
    ordered = sorted(keys, key=recency, reverse=True)
    newest = {}
    reserved = 0
    for key in ordered:
        project, _, name = key.partition("/")
        match = re.match(r"finding-hybrid-(\d+)(?:-|$)", name)
        if match and reserved < 8 and newest.setdefault(project, match[1]) == match[1]:
            reserved += 1
            yield key
        else:
            groups[project, evidence[key]["kind"]].append(key)
    while groups:
        for group, items in list(groups.items()):
            yield items.popleft()
            if not items:
                del groups[group]


def recall_sources(evidence, targets, pointers, limit=6):
    """Prefer map references, then interleave kinds. Copied gap text is not a discovery."""
    selected = list(dict.fromkeys(p["note"] for p in pointers if p["note"] in evidence))[:limit]
    docs = {}
    for key, row in evidence.items():
        if key in selected:
            continue
        text = row["text"]
        if row["kind"] == "failed_approach":
            text = text.partition("Gap:")[0]
        docs[key] = text
    groups = defaultdict(deque)
    for key in knowledge.related([t["gap"] for t in targets.values()], docs, limit=len(docs)):
        groups[evidence[key]["kind"]].append(key)
    while groups and len(selected) < limit:
        for kind, items in list(groups.items()):
            selected.append(items.popleft())
            if len(selected) == limit:
                break
            if not items:
                del groups[kind]
    return selected


_locks = WeakValueDictionary()


async def refresh(out, cfg, tracker):
    key = (asyncio.get_running_loop(), Path(out).resolve())
    lock = _locks.setdefault(key, asyncio.Lock())
    async with lock:
        await _refresh(out, cfg, tracker)


async def _refresh(out, cfg, tracker):
    """One batch per changed body of evidence, regardless of the number of agents."""
    family = list(knowledge.visible(out))
    evidence, targets, recipients = inputs(out)
    path = knowledge.folder(out) / "continuity.json"
    old = sp.read_object(path)
    if set(family) != set(knowledge.visible(out)):
        return
    roots = {p.name: p for p in family}
    members = sorted(roots)
    if old.get("members") != members:
        old = {}
    fingerprints = {k: private_review.digest(v) for k, v in evidence.items()}
    changed = [k for k in evidence if old.get("seen", {}).get(k) != fingerprints[k]]
    removed = set(old.get("seen", {})) - set(evidence)
    enabled = settings.live(out).get("review", {}).get("lightbulb", settings.parallel(cfg)["lightbulb"])
    goal = sp.read(Path(out, "problem.tex"))
    pointers = []
    for root in family:
        for file in (root / "research").glob("graph-*.json"):
            if file.is_symlink():
                continue
            for edge in sp.read_object(file).get("edges") or []:
                if not isinstance(edge, dict) or edge.get("relation") != "suggests":
                    continue
                for k in ("from", "to"):
                    key = edge.get(k)
                    if isinstance(key, str) and "/note-" in key and (key in evidence or key in targets):
                        pointers.append(dict(project=root.name, map=file.stem, note=key, edge=edge))
    pointers = sorted(pointers, key=private_review.digest)[:12]
    target_key = private_review.digest([goal, targets, enabled, pointers])
    if not changed and not removed and old.get("target_key") == target_key:
        return
    # A route judgment already gets its own debrief. Multiple Hybrid receipts
    # can warrant synthesis even before anyone records an explicit gap.
    has_work = any(v["kind"] not in ("judgment", "investigation") for v in evidence.values())
    if not has_work or (not targets and sum("/finding-hybrid-" in k for k in evidence) < 2):
        if old:
            sp.write(path, {})
        return
    # New work leads each batch. Keep a small cross-section for the first visit
    # to a long-running family. Explicit lookups can still read full records.
    supplied = old.get("supplied", {})
    pending = [key for key in evidence if supplied.get(key) != fingerprints[key]]
    # Reserve space for evidence that predates a newly relevant question. A chart
    # can point to an older note even when the two routes use different vocabulary.
    recall = recall_sources(evidence, targets, pointers)
    batch = list(recall)
    for group in (changed, pending, evidence):
        for key in _sample(evidence, group, roots):
            if len(batch) >= 24:
                break
            if key not in batch:
                batch.append(key)
    sources = {k: evidence[k] for k in batch}
    # Historical proposals are searchable, but do not flood a fresh family prompt.
    shown = {k:v for k,v in targets.items() if not v.get("retrospective") or k in sources}
    packet = dict(theorem=goal, evidence=sources, questions=shown,
                  cartographer=[p for p in pointers if p["note"] in sources or p["note"] in targets],
                  sample=dict(supplied=len(batch), total=len(evidence)))
    target_versions = {k:private_review.digest(v) for k,v in targets.items()}
    result = dict(members=members, seen=fingerprints, target_key=target_key, target_versions=target_versions,
                  recalled=recall,
                  supplied={k:v for k,v in fingerprints.items() if k in sources or supplied.get(k) == v},
                  connections=[item for item in old.get("connections", [])
                               if item["source"] in evidence and item["source"] not in changed
                               and enabled and item["target"] in targets
                               and old.get("target_versions", {}).get(item["target"]) == target_versions[item["target"]]])
    if old.get("memory") and not removed and not any(k in old.get("seen", {}) for k in changed):
        result["memory"] = old["memory"]
    if changed or removed or old.get("target_key") != target_key or "memory" not in result:
        answer = await private_review.ask(out, cfg, tracker, "teacher",
            prompt_text.load("roles/teacher#continuity"), dict(packet, continuity=True, previous=result.get("memory")))
        result["nominations"] = institution.nominations(answer, sources)
        fields = ("established", "provisional", "refuted", "open", "unused", "owners")
        if all(isinstance(answer.get(k), str) and answer[k].strip() for k in fields):
            result["memory"] = {k: answer[k] for k in fields}
    if enabled and any(src != dst for src in sources for dst in shown):
        hit = await private_review.ask(out, cfg, tracker, "monitor",
            prompt_text.load("shared/research_projects#transfer"), dict(packet, transfer=True))
        leads = hit.get("leads", [])
        # Work may have changed while the private review was in flight.
        if leads:
            current, open_now, _ = inputs(out)
        for lead in leads if isinstance(leads, list) else []:
            if not isinstance(lead, dict) or not all(isinstance(lead.get(k), str) and lead[k].strip()
                    for k in ("source", "target", "test", "conditions")):
                continue
            src, dst = lead["source"], lead["target"]
            if (src not in sources or dst not in shown or src == dst
                    or current.get(src) != sources[src] or open_now.get(dst) != targets[dst]):
                continue
            item = {k: lead[k] for k in ("source", "target", "conditions", "test")}
            if item in result["connections"]:
                continue
            root, owner = recipients[dst]
            if set(family) != set(knowledge.visible(out)):
                return
            result["connections"].append(item)
            key = private_review.digest(item)
            message = (f"Possible transfer · {src} → {dst}\n{item['conditions']}\n"
                       f"Test · {item['test']}\nAdvisory only. Check the source before use.")
            handles = board.resolve_handles([owner]) if isinstance(owner, str) else []
            route = dst.split("/", 1)[1]
            if re.fullmatch("[0-9a-f]{16}", route):
                with sp.lock(root):
                    row = next((r for r in sp.requests(root) if r["id"] == route), None)
                    if row and row["state"] == "parked":
                        row["connection"] = item
                        sp.save(root, row)
            board.post(str(root), "connector", message, to=list(dict.fromkeys(["strategist", *handles])),
                       parse_mentions=False, context={"chair_dispatch": key, "transfer": item})
            for audience in {family[0], Path(out).resolve()} - {root}:
                if audience not in knowledge.visible(out):
                    continue
                board.post(str(audience), "connector", message, to=["strategist"], parse_mentions=False,
                           context={"chair_dispatch": key, "transfer": item})
    if set(family) == set(knowledge.visible(out)):
        sp.write(path, result)

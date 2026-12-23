"""Knowledge Bank shared by one attached project family. Local lemma IDs never cross a proof boundary."""
from __future__ import annotations

from collections import Counter
from shared import prompt_text
import json
from pathlib import Path
from itertools import islice, zip_longest
import re

from modes.tight import institution
from shared import lemma_bank
from modes.tight import repair_comparison
from modes.tight import investigations
from shared import private_review as review
from shared import settings
from modes.tight import strategies
from shared import subprojects as sp


def _attached(parent, row):
    child = parent.parent / ("subproject-" + row["id"])
    if (row["state"] == "released" or child.is_symlink() or child.resolve() != child
            or not (child / "problem.tex").is_file()):
        return None
    info = sp.origin(child)
    if (info.get("request") == row["id"] and Path(info["parent"]) == parent
            and (not row.get("parent_digest") or row["parent_digest"] == sp.lineage(parent)[-1])):
        return child


def family(out):
    """Only registered sibling folders with reciprocal, current handoffs."""
    root = Path(out).resolve()
    seen = set()
    while root not in seen:
        seen.add(root)
        info = sp.origin(root)
        if not info or root.name != "subproject-" + info["request"]:
            break
        parent = Path(info["parent"])
        if (parent.parent != root.parent or parent.is_symlink() or parent.resolve() != parent
                or not (parent / "problem.tex").is_file()):
            break
        if not any(r["id"] == info["request"] and _attached(parent, r) == root for r in sp.requests(parent)):
            break
        root = parent
    stack, seen = [root], set()
    while stack:
        p = stack.pop()
        if p in seen:
            continue
        seen.add(p)
        yield p
        for row in sp.requests(p):
            child = _attached(p, row)
            if child:
                stack.append(child)


def independent(out):
    return bool(sp.read_object(Path(out,"research","hybrid","exposure.json")).get("independent"))


def visible(out):
    # The administrative family is still used for stops, quota and admission.
    if independent(out):
        yield Path(out).resolve()
    else:
        yield from (p for p in family(out) if not independent(p))


def folder(out):
    path = Path(out, "research")
    path.mkdir(parents=True, exist_ok=True)
    return path


def records(out, *, local=False):
    """Read at consultation time, so refutations, releases and revisions take effect."""
    for root in ([Path(out)] if local else visible(out)):
        pid = root.name
        for path in (root/"research"/"hybrid"/"verdicts").glob("*.json"):
            if not path.is_symlink() and (review_record:=sp.read_object(path)):
                yield dict(id=pid+"/review-"+path.stem,kind="review",status="recorded",
                           statement=review_record)
        yield from investigations.records(root)
        replay = institution.index(root)
        for item in lemma_bank.load(str(root)):
            if item["status"] == "archived":
                continue
            yield dict(id=f'{pid}/{item["id"]}', kind=item["kind"], status=item["status"],
                       scope=item.get("scope"), author=item.get("author"),
                       statement=item["statement"], source=item.get("source"), depends=item.get("depends", []),
                       evidence=(item.get("independent") or {}).get("evidence",""))
        routes = strategies.statuses(str(root)) if (root / "strategies").is_dir() else {}
        yield from institution.closeouts(root, routes)
        for sid, e in routes.items():
            for report in reversed(e.get("judgments") or []):
                j = strategies.full_report(str(root), sid, report)
                yield dict(id=f'{pid}/{sid}/attempt-{j.get("attempt")}', kind="judgment", status=j["verdict"],
                           statement=j.get("strongest"), gap=j.get("gap"), source=j.get("attempt"))
        for path in sorted((root / "research").glob("*.json")):
            if path.is_symlink() or path.stem.split("-")[0] not in ("teacher","graph","finding","note","checkpoint"):
                continue
            value = sp.read_object(path)
            if value:
                if path.stem.startswith("teacher-child-") and not current_brief(root, value):
                    continue
                kind = {"checkpoint":"checkpoint", "teacher": "debrief", "graph": "dependencies", "note": "finding",
                        "finding": "assignment"}[path.stem.split("-")[0]]
                if kind == "finding":
                    value = institution.enrich(replay, path.stem, value)
                    if value.get("category") in ("observation","technique","conjecture","negative_result","counterexample") and not value.get("question"):
                        kind = value["category"]
                if kind == "finding" and value.get("question"):
                    kind = "question"
                if kind == "assignment" and (value.get("assignment") or {}).get("kind") in ("seminar", "conference"):
                    value["assignment"]["kind"] = "seminar"
                    from shared import seminar
                    value["steps"] = seminar.contributions(value.get("steps", []))
                yield dict(id=f"{pid}/{path.stem}", kind=kind,
                           status="provisional" if kind in ("assignment","checkpoint") or (path.stem.startswith("note-") and kind != "question") else "advisory",
                           statement=value)
        # Keep narrative maps and transfers discoverable even without structured edges.
        for path in sorted((root/"research"/"hybrid"/"insights").glob("*.json")):
            if path.is_symlink():
                continue
            value=sp.read_object(path)
            if value.get("statement") and value.get("role") in ("connector","strategy","cartographer"):
                yield dict(id=f"{pid}/insight-{path.stem}",kind="advisory",status="advisory",
                           source=value.get("sources",[]),statement=value["statement"])
        yield from institution.decisions(root)


def related(query, documents, limit=6):
    """Rank candidate references by shared terms. This cannot establish a mathematical link."""
    def terms(value):
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        return {w for w in re.findall(r"[^\W_]+", text.casefold()) if len(w) >= 3 and w not in {
            "the", "and", "for", "are", "with", "from", "this", "that", "which", "test",
            "question", "claim", "gap", "proof", "what", "why", "how", "conditions", "evidence"}}
    words = terms(query)
    matches = {key: terms(doc) & words for key, doc in documents.items()}
    counts = Counter(w for group in matches.values() for w in group)
    scores = {key:sum(1 / counts[w] for w in sorted(group)) for key, group in matches.items() if group}
    return sorted(scores, key=lambda k: (-scores[k], k))[:limit]


def search(out, question, limit=6, *, evidence=True):
    words = set(re.findall(r"[\w-]+",question.casefold()))
    ranked = []
    for item in records(out):
        if not evidence:
            item.pop("evidence", None)
        # JSON escapes turn a word after a newline into "nWord". Index the actual text.
        text = json.dumps(item, ensure_ascii=False, default=str).replace("\\\\"," ").replace("\\n"," ").replace("\\r"," ").replace("\\t"," ")
        terms = set(re.findall(r"[\w-]+",text.casefold()))
        score = len(terms & words) + 50 * (item["id"].casefold() in question.casefold())
        if score:
            # The family view retains the full public transcript. Retrieve just
            # the relevant contributions and Orchestrator summary for model prompts.
            if item["kind"] == "assignment" and len(item["statement"].get("steps", [])) > 5:
                data = item["statement"]
                turns = data["steps"]
                def relevance(turn):
                    return len(words.intersection(re.findall(r"[\w-]+", json.dumps(turn, ensure_ascii=False).casefold())))
                selected = sorted((s for s in turns if s.get("phase") != "Summary"), key=relevance, reverse=True)[:4]
                data["steps"] = [s for s in turns if s in selected or s.get("phase") == "Summary"]
                data["total_contributions"] = len(turns)
            ranked.append((score,item))
    ranked.sort(key=lambda pair: -pair[0])
    return [item for _,item in ranked[:limit]]


def overview(out):
    digest = {}
    for p in visible(out):
        cfg = sp.read_object(p / "token_usage.json")
        calls = cfg.get("calls") or []
        open_tests = {}
        for path in (p / "research").glob("next-*.json"):
            entry = sp.read_object(path)
            open_tests[path.stem[5:]] = {k: entry.get(k) for k in ("strategy", "attempt", "test", "stop_if")}
        assignments = [r.get("assignment") for path in (p / "research").glob("finding-*.json")
                       if (r := sp.read_object(path)).get("status") == "running"]
        objectives = [{k:r[k] for k in ("id", "claim_id", "test", "owner", "state", "routes")}
                      for r in investigations.portfolio(p)]
        digest[p.name] = dict(calls=len(calls), investigations=objectives, input=cfg.get("total_input_tokens"),
            latest_tests=open_tests, loose_assignments=assignments, estimated_usd=cfg.get("total_cost_usd"),
            last_update=cfg.get("last_updated"),
            output=cfg.get("total_output_tokens"), cache_reads=cfg.get("total_cache_read_tokens"),
            missing_usage=sum(not (c.get("input_tokens") or c.get("output_tokens")) for c in calls),
            active_children=[r["step"] for r in sp.requests(p) if r["state"] in sp.SLOT_STATES],
            routes={s:e["status"] for s,e in strategies.statuses(str(p)).items()})
    return digest


NOTE = re.compile(r"^```qed-finding[ \t]*\r?\n(.*?)^```[ \t]*\r?$", re.M | re.S)


def questions(out, *, local=False):
    """Read only the attached family's actual notes. A bank ID is never a path supplied by a model."""
    for root in ([Path(out).resolve()] if local else visible(out)):
        replay = institution.index(root)
        for path in (root / "research").glob("note-*.json"):
            if path.is_symlink():
                continue
            try:
                stamp = path.stat().st_mtime_ns
            except OSError:
                continue
            data = institution.enrich(replay, path.stem, sp.read_object(path))
            if data.get("question"):
                yield f"{root.name}/{path.stem}", data, stamp


def linked_tests(out):
    """Match source IDs to tests in any currently attached workspace, including closed tests."""
    links = {}
    for root in visible(out):
        for row in investigations.read(root)["tasks"].values():
            if not row.get("questions"):
                continue
            latest = next((r for r in reversed(row["returns"]) if not r["superseded"]), {})
            for q in row["questions"]:
                links.setdefault(q, []).append(dict(id=f"{root.name}/{row['id']}", state=row["state"],
                    test=row["test"], unresolved=latest.get("unresolved", [])))
    return links


def outstanding(tests):
    """A completed test can leave premises open. Active work already has a destination."""
    if any(t["state"] in ("active", "authorized", "waiting") for t in tests):
        return []
    return [t for t in tests if t["unresolved"] or t["state"] in ("blocked", "paused")]


def question_brief(out, limit=6):
    """The newest unanswered questions, interleaved so a busy project cannot crowd out siblings."""
    by_project, revisit = {}, []
    links = linked_tests(out)
    for key, note, _ in sorted(questions(out), key=lambda item: (-item[2], item[0])):
        if key in links:
            pending = outstanding(links[key])
            if pending:
                revisit.append(dict(id=key, question=note["question"], tests=pending))
            continue
        summary = {k:note[k] for k in ("actor","address","question","conditions","why","challenge","test","interested","retrospective")
                   if k in note}
        by_project.setdefault(key.partition("/")[0], []).append(dict(id=key, **summary))
    total = sum(map(len, by_project.values()))
    interleaved = (item for group in zip_longest(*by_project.values()) for item in group if item)
    return dict(unassigned=total, recent=list(islice(interleaved, limit)),
                still_open=len(revisit), revisit=revisit[:limit])


def bank_entry(out, actor, data, cfg, state=None):
    """A finding with proof: is a proposed bank lemma; only verification makes it verified.
    Returns the entry, which is the existing one (with its own status) when the claim is already banked."""
    from shared import settings
    policy = settings.bank(cfg)
    if not (isinstance(data.get("proof"), str) and data["proof"].strip()) or not policy["enabled"]:
        return None
    root, tag = (state.output_dir, (state.attempt, state.revision, state.proof)) if state else (out, (0, 0, 0))
    return lemma_bank.add(root, actor, data["claim"], *tag, step=data.get("step") or "",
                          scope=data.get("scope") or ("strategy" if state else "general"),
                          max_per_call=policy["max_adds_per_call"], kind=data.get("kind") or "lemma",
                          depends=(data.get("depends") or "").split(","))


def remember_checkpoint(out, actor, data, source, route="", *, created=None, cursor=None):
    """Use the same record for mailbox and fenced checkpoints, including historical imports."""
    if not all(isinstance(data.get(k), str) and data[k].strip() for k in ("established", "obstruction", "next")):
        raise ValueError("A checkpoint needs established:, obstruction: and next:.")
    note = {k: data[k] for k in ("established", "obstruction", "next", "artifacts", "resume_when") if data.get(k)}
    note.update(actor=actor, route=route, source=source)
    path = folder(out) / ("checkpoint-" + review.digest([actor, source]) + ".json")
    if not path.exists():
        import time
        from shared import board
        sp.write(path, dict(note, ts=created or time.time(),
                            cursor=board.last_id(out) if cursor is None else cursor))
    return path.stem


def save_note(out, actor, data, *, state=None, address=None, call=None, route=None):
    """Only the harness sets identity, scope and status. A note grants no authority."""
    if not isinstance(data, dict):
        return
    def present(key):
        return isinstance(data.get(key), str) and bool(data[key].strip())
    keys = ("claim", "conditions", "evidence", "next")
    inquiry = ("question", "conditions", "evidence", "why")
    if all(map(present, inquiry)):
        note = {k:data[k].strip() for k in (*keys, "question", "why", "challenge", "test") if present(k)}
        if type(data.get("interested")) is bool:
            note["interested"] = data["interested"]
    elif all(map(present, keys)):
        note = {k: data[k].strip() for k in keys}
    else:
        return
    categories = ("observation", "technique", "conjecture", "negative_result", "counterexample")
    if data.get("category") in categories:
        note["category"] = data["category"]
    note.update(institution.text(data, "survived", "obstacle", "resume_when"))
    for k, value in (("address", address), ("call", call), ("route", route)):
        if value:
            note[k] = value
    note.update(actor=actor, status="advisory" if "question" in note else "provisional")
    if state and Path(state.output_dir).resolve() == Path(out).resolve():
        note.update(attempt=state.attempt, revision=state.revision, proof=state.proof,
                    branch=state.branch, strategy=strategies.assigned(out, state.attempt))
    # Repeated public reports can add provenance without changing the finding.
    if call and address and "question" not in note and not state:
        from shared.locks import FileLock
        import time
        if data.get("depends"):
            note["depends"] = data["depends"]
        core = {k:v for k,v in note.items() if k not in ("actor","address","call","route")}
        path = folder(out) / ("note-" + review.digest(core) + ".json")
        with FileLock(path.with_suffix(".lock")):
            record = sp.read_object(path) or dict(note, ts=time.time())
            refs = record.setdefault("reports", {})
            if call not in refs:
                refs[call] = dict(actor=actor, address=address, route=route)
                sp.write(path, record)
        return record
    # A legacy replay without address metadata must resolve to the same original observation.
    identity = note if "question" in note else {k:v for k,v in note.items() if k not in ("address","call","route")}
    path = folder(out) / ("note-" + review.digest(identity) + ".json")
    if not path.exists():
        sp.write(path, note)
    return note


def import_handoff(out, source, label):
    """Import a selected stopped project's Bank as attributed, searchable notes only."""
    source=Path(source).resolve()
    if source==Path(out).resolve() or independent(out):
        raise ValueError("A handoff needs a distinct, non-blind destination.")
    saved=[]
    for item in lemma_bank.load(str(source)):
        if item.get("status")=="archived" or not re.fullmatch(r"L[1-9]\d*",item["id"]):
            continue
        ref=item["id"]
        origin=source.name+"/"+ref
        status=item["status"]
        audit=item.get("independent") or {}
        evidence="\n\n".join(dict.fromkeys(v for v in
            [item.get("note"),audit.get("reason"),audit.get("evidence")] if isinstance(v,str) and v.strip()))
        note=dict(actor="handoff",status="provisional",category="observation",
                  claim=f"{label} · {ref} · {status} in source\n\n"+item["statement"],
                  conditions="Historical evidence. Source IDs and review status refer only to the original project.",
                  evidence=evidence or "Only the source statement was available.",
                  next="Check hypotheses and dependencies before reuse. Request local verification for proof support.",
                  source=origin,source_status=status,source_kind=item.get("kind"),
                  source_author=item.get("author"),source_scope=item.get("scope"),
                  source_dependencies=item.get("depends",[]),source_revision=review.digest(item))
        path=folder(out)/f"note-handoff-{review.digest(source.name)[:12]}-{int(ref[1:]):06d}.json"
        if not path.exists():
            sp.write(path,note)
        elif sp.read_object(path)!=note:
            raise ValueError("Source changed since this handoff. Preserve the original snapshot.")
        saved.append(path.stem)
    return saved


def record_literature(out, text, *, source, question=""):
    """Keep individual source notes and a traceable fallback when only prose is returned."""
    if not isinstance(text,str) or not text.strip():
        return text
    reply=collect(out,"literature_survey",text,address="literature_survey")
    if reply and not reply.startswith("## Outcome\nIncomplete.") and reply.strip().upper()!="PASS":
        save_note(out,"literature_survey",dict(category="observation",
            claim=question or "Literature survey of the original problem",
            conditions="Provisional literature report. Check which sources were actually opened and all hypotheses.",
            evidence=source+"\n"+reply.strip(),
            next="Verify the relevant implication independently before using it as a premise."),
            address="literature_survey",call=source)
    return reply


def strategy_reading(out, *, history=False):
    """Public facts and survey references only. Never copy private reviews or peer proposals."""
    result=[]
    for entry in records(out):
        s=entry["statement"]
        if (isinstance(s,dict) and (s.get("actor") in ("literature_survey","Literature Survey")
                or s.get("address")=="literature_survey") and "/note-" in entry["id"]):
            result.append(dict(id=entry["id"],status="provisional",
                               **{k:s[k] for k in ("claim","conditions","evidence","next") if k in s}))
        elif history and isinstance(s,dict) and s.get("actor")=="handoff" and s.get("source"):
            result.append(dict(id=entry["id"],source=s["source"],source_status=s.get("source_status"),
                               status="historical",statement=s.get("claim"),conditions=s.get("conditions"),
                               dependencies=s.get("source_dependencies",[])))
        elif history and entry.get("status")=="verified" and isinstance(s,str):
            result.append(dict(id=entry["id"],status="verified",statement=s,scope=entry.get("scope")))
    return sorted(result,key=lambda v:v["id"])


def collect(out, actor, response, *, address=None, route=None):
    """Separate optional notes from required proof, map, tool or verdict syntax."""
    if "```qed-finding" not in (response or ""):
        return response
    for block in NOTE.finditer(response):
        try:
            save_note(out, actor, json.loads(block[1]), state=review.CURRENT_STATE.get(),
                      address=address, call=actor, route=route)
        except (ValueError, OSError):
            continue
    body = NOTE.sub("", response).strip()
    if not body:
        # A finding on its own cannot count as a proof or a passing verdict.
        return "## Outcome\nIncomplete. No proof or verdict was provided."
    return body


def recent(out, limit=12):
    """Recent project evidence for the Routes view. Never promote a note to a lemma."""
    paths = []
    for path in Path(out, "research").glob("*.json"):
        if not path.name.startswith(("note-", "graph-", "teacher-")) or path.is_symlink():
            continue
        try:
            paths.append((path.stat().st_mtime_ns, path))
        except OSError:
            continue
    entries = []
    for _, path in sorted(paths, reverse=True):
        value = sp.read_object(path)
        if not value:
            continue
        if path.stem.startswith("teacher-child-") and not current_brief(Path(out).resolve(), value):
            continue
        if path.name.startswith("graph-") and not (value.get("edges") or value.get("test") or value.get("repairs")):
            continue
        entries.append(dict(id=path.stem, data=value))
        if len(entries) == limit:
            break
    return entries


def notes(out, attempt, limit=4):
    rows = []
    for path in Path(out, "research").glob("note-*.json"):
        if not path.is_symlink() and (row := sp.read_object(path)).get("attempt") == attempt:
            rows.append((path.stat().st_mtime_ns, row))
    return [row for _, row in sorted(rows, key=lambda pair: -pair[0])[:limit]]


async def consult(out, config, tracker, question):
    from modes.tight import research_landscape
    hits = search(out, question)
    if not hits:
        return "No matching family records. This is not evidence that the claim is open."
    # A request by exact Bank ID should retrieve the other end of a handoff as well.
    links = linked_tests(out)
    related_ids = set()
    for hit in hits:
        if hit["kind"] == "question":
            related_ids.update(t["id"] for t in links.get(hit["id"], []))
        elif hit["kind"] == "investigation":
            related_ids.update(hit["statement"].get("questions", []))
    related_ids.difference_update(h["id"] for h in hits)
    if related_ids:
        hits.extend(islice((r for r in records(out) if r["id"] in related_ids), 6))
    reply = await review.ask(out, config, tracker, "teacher",
        prompt_text.load("roles/teacher#question")+"\n"+prompt_text.load("shared/investigations#teacher"),
        dict(question=question, records=hits, family_overview=research_landscape.portfolio(out)["teacher"]))
    return json.dumps(dict(answer=reply.get("answer"), sources=hits),ensure_ascii=False)


async def map_event(out, config, tracker, key, work):
    if not settings.research(config)["quota_only"]:
        return ""
    path = folder(out) / f"graph-{key}.json"
    prior = repair_comparison.previous(out, key, work)
    fingerprint = review.digest([work, prior] if prior else work)
    saved = sp.read_object(path)
    if saved.get("fingerprint") != fingerprint:
        goal = sp.read(Path(out,"problem.tex"))
        references = [row for row in search(out,goal+" "+str(work)[:2000],evidence=False)
                      if "/note-" not in row["id"] and row["kind"] != "decision" and row["id"] != f"{Path(out).name}/{path.stem}" and (row["kind"] not in ("debrief", "finding", "assignment", "question"))]
        notes = {r["id"]:r["statement"] for r in records(out) if "/note-" in r["id"]}
        matches = related([goal, work], notes)
        task = prompt_text.load("roles/cartographer")+"\n"+prompt_text.load("shared/investigations#map")
        claims = investigations.map_claims(out,key,work)
        packet = dict(goal=goal, stage=key, work=work, knowledge=references, claims=claims,
                      advisory_notes={k:notes[k] for k in matches}, investigations=investigations.portfolio(out))
        if prior:
            packet["previous"] = prior
            task += "\n\n" + prompt_text.load("roles/cartographer_repairs")
        answer = await review.ask(out, config, tracker, "cartographer", task, packet)
        edges = answer.get("edges")
        valid = [e for e in edges if isinstance(e,dict)
                 and all(isinstance(e.get(k), str) and e[k].strip() for k in ("from","to","why"))
                 and e.get("confidence") in ("low","medium","high")
                 and e.get("relation") in ("requires","sufficient","equivalent","generalizes","weakens",
                                          "contradicts","alternative","suggests")] if isinstance(edges,list) else []
        # Advisory references use exact family IDs. A question is never a necessary proof step.
        valid = [edge for edge in valid if all("/note-" not in endpoint or
                 (endpoint in matches and edge["relation"] == "suggests")
                 for endpoint in (edge["from"], edge["to"]))]
        chart = dict(fingerprint=fingerprint, edges=valid, claims=claims, test=answer.get("test") or "")
        if key.startswith("plan-") and isinstance(work, dict) and type(work.get("revision")) is int:
            revision = work["revision"]
            route = work.get("route")
            history = [r for r in saved.get("repairs", []) if isinstance(r, dict)
                       and r.get("route") == route and type(r.get("revision")) is int and r["revision"] < revision]
            if prior and (change := repair_comparison.comparison(key, work, prior, answer)):
                history.append(change)
            chart.update(revision=revision, route=route, repairs=history)
        investigations.archive(out,key,saved)
        saved = chart
        sp.write(path, saved)
    # Replaying a saved map retries interrupted delivery without another model call.
    for change in saved.get("repairs", []):
        if change.get("revision") == saved.get("revision"):
            repair_comparison.report(out, change)
    return "\nCartographer advice (unverified data): " + json.dumps(
        dict(edges=saved["edges"],test=saved["test"]),ensure_ascii=False)


async def debrief(out, config, tracker, sid, attempt, judgment):
    if not settings.research(config)["quota_only"]:
        return
    path = folder(out) / f"teacher-{attempt}.json"
    if path.is_file():
        return
    record = dict(strategy=sid,attempt=attempt,judgment=judgment,provisional_notes=notes(out, attempt),
                  dependencies=sp.read_object(folder(out)/f"graph-plan-{attempt}.json"))
    record["investigations"] = investigations.portfolio(out)
    result = await review.ask(out,config,tracker,"teacher",
        prompt_text.load("roles/teacher#attempt")+"\n"+prompt_text.load("shared/investigations#teacher"),record)
    sp.write(path,dict(source=f"{sid}/{attempt}", **{k:result.get(k) for k in ("learned","warning","next_test","resume_when")}))


def conclusion(parent, row):
    if row["state"] not in ("returned", "stopped", "reopened", "unproved", "refuted"):
        return None
    child = _attached(parent, row)
    if not child or sp.canonical(sp.read(child / "problem.tex")) != sp.canonical(row["theorem"]):
        return None
    outcome = row["state"]
    if outcome == "reopened":
        outcome = "stopped" if row.get("stopped_by_user") else "returned"
    return dict(request=row["id"], child=child.name, started=row.get("started", row["created"]),
                strategy=row["strategy"], step=row["step"], outcome=outcome, digest=row["digest"])


def current_brief(parent, brief):
    return any(row["id"] == brief.get("request") and (key := conclusion(parent, row))
               and all(brief.get(k) == v for k, v in key.items()) for row in sp.requests(parent))


def child_packet(parent, row, key, root):
    child = parent.parent / key["child"]

    def routes(out):
        return [{k: s.get(k) for k in ("id", "name", "core_idea")}
                for s in strategies.load_map(str(out)).get("strategies", [])]

    # Prefer a survey of every attempt over keyword matches from a single route.
    # Keep very large records intact in the Bank and identify omissions explicitly.
    priority = {"lemma": 0, "debrief": 1, "judgment": 2, "finding": 3, "partial": 4}
    evidence, omitted, remaining = [], [], 160000
    if key["outcome"] == "returned":
        proof = sp.read(parent / "subprojects" / (row["id"] + "-proof.md"))
        if proof and len(proof) <= remaining // 2:
            evidence.append(dict(id=key["child"] + "/returned-proof", kind="child proof", statement=proof))
            remaining -= len(proof)
        else:
            omitted.append(key["child"] + "/returned-proof")
    for item in sorted(records(child, local=True), key=lambda x: priority.get(x["kind"], 5)):
        size = len(json.dumps(item, ensure_ascii=False))
        if size <= remaining:
            evidence.append(item)
            remaining -= size
        else:
            omitted.append(item["id"])
    return dict(child_conclusion=key, statement=row["theorem"], reduction=row["context"],
                reason=row.get("error") or (row.get("refutation") or {}).get("reason"),
                original_goal=sp.read(root / "problem.tex"), parent_goal=sp.read(parent / "problem.tex"),
                parent_routes=routes(parent), child_routes=routes(child), records=evidence, omitted=omitted)

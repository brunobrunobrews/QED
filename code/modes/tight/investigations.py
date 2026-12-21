"""Durable research ownership. A proposal is data, only a reviewed order grants work.

Claims identify mathematics. Investigations identify tests, including independent
tests of one claim. The Knowledge Bank reads both without copying proof verdicts.
"""
from __future__ import annotations

import asyncio
from contextlib import contextmanager
from contextvars import ContextVar
import json
from pathlib import Path
import re
import time
import uuid

from shared import board
from shared import locks
from shared import private_review
from shared import prompt_text
from shared import safe_stop
from shared import settings
from modes.tight import strategies
from shared import subprojects as sp

CURRENT = ContextVar("investigation", default=None)
FIELDS = ("claim", "assumptions", "test", "why", "success", "failure", "stop_if")
LEVELS = ("direct", "delegated", "autonomous")
RETIRED = ("abandoned", "failed")
TERMINAL = ("resolved", "obsolete")
QUESTION = re.compile(r"^\x60{3}qed-question[ \t]*\r?\n(.*?)^\x60{3}[ \t]*\r?$", re.M | re.S)


def _key(*parts):
    return private_review.digest(list(parts))[:20]


def _text(row, k):
    v = row.get(k)
    return v.strip() if isinstance(v, str) else ""


class Withdrawn(Exception):
    """An owner lost its lease. Do not stop unrelated research."""


def identity(claim, assumptions):
    # Keep case, punctuation, LaTeX and quantifiers. Similar wording is never a merge.
    return "C" + _key(claim.strip(), assumptions.strip())


def path(out):
    return Path(out, "research", "investigations.json")


def read(out):
    file = path(out)
    if not file.exists():
        return dict(tasks={}, receipts={})
    if file.is_symlink():
        raise ValueError("Invalid investigation store")
    return json.loads(file.read_text("utf8"))


@contextmanager
def transaction(out):
    file = path(out)
    file.parent.mkdir(parents=True, exist_ok=True)
    with locks.FileLock(str(file) + ".lock"):
        db = read(out)
        yield db
        if db != read(out):
            sp.write(file, db)


def _event(row, state, reason):
    row.update(state=state, updated=time.time())
    row["history"].append(dict(state=state, reason=reason, at=row["updated"], owner=row["owner"]))
    if state != "active":
        row.pop("lease", None)


def _proposal(tasks, data, creator, route="", source="", parent=None):
    if not isinstance(data, dict) or not all(_text(data, k) for k in FIELDS):
        raise ValueError("Supply claim, assumptions, test, why, success, failure and stop_if.")
    info = {k: _text(data, k) for k in FIELDS}
    claim = identity(info["claim"], info["assumptions"])
    test = " ".join(info["test"].split())
    qid = "Q" + _key(claim, test, parent or "")
    if qid not in tasks:
        tasks[qid] = dict(id=qid, claim_id=claim, **info, parent=parent, creator=creator,
                          owner=creator, routes=[], sources=[], history=[], returns=[],
                          authority="direct", created=time.time())
        _event(tasks[qid], "proposed", info["why"])
    row = tasks[qid]
    for field, value in (("routes", route), ("sources", source)):
        if value and value not in row[field]:
            row[field].append(value)
    return row


def propose(out, actor, data, source="", route=""):
    if not out or not isinstance(data, dict):
        return
    if not all(_text(data, k) for k in FIELDS):
        return
    with transaction(out) as db:
        return _proposal(db["tasks"], data, actor, route, source)["id"]


def collect(out, actor, call, response, route=""):
    def save(match):
        try:
            data = json.loads(match[1])
        except ValueError:
            return ""
        propose(out, actor, data, call, route)
        return ""
    return QUESTION.sub(save, response or "") if "qed-question" in (response or "") else response


def _lineage(tasks, row):
    result = []
    while row:
        result.append(row)
        row = tasks[row["parent"]] if row.get("parent") else None
    return result


def portfolio(out):
    rows = []
    for task in read(out)["tasks"].values():
        if task["state"] in TERMINAL:
            continue
        data = {k: v for k, v in task.items() if k not in ("history", "returns", "lease", "batch")}
        data.update(last_decision=task["history"][-1]["reason"], reports=len(task["returns"]))
        latest = next((s for s in reversed(task["returns"]) if not s["superseded"]), None)
        if latest:
            data["latest"] = latest["report"]
            data["unresolved"] = latest.get("unresolved", [])
        rows.append(data)
    return rows


def records(root):
    """Present one scoped claim and all tests. Work status is never proof status."""
    tasks = read(root)["tasks"]
    claims = {}
    for row in tasks.values():
        cid = row["claim_id"]
        c = claims.setdefault(cid, dict(claim=row["claim"], assumptions=row["assumptions"],
                                        investigations=[], routes=[]))
        c["investigations"].append(row["id"])
        latest = next((s for s in reversed(row["returns"]) if not s["superseded"]), None)
        if latest and latest.get("unresolved"):
            c.setdefault("unresolved_by_test", {})[row["id"]] = latest["unresolved"]
        c["routes"] = sorted(set(c["routes"] + row["routes"]))
        yield dict(id=f"{root.name}/{row['id']}", kind="investigation", status="advisory",
                   author=row["owner"], statement={k:v for k,v in row.items() if k!="lease"})
    for cid, value in claims.items():
        yield dict(id=f"{root.name}/{cid}", kind="claim",
                   status="conditional" if value.get("unresolved_by_test") else "open", statement=value)


def _freeze(tasks, row, state, reason):
    _event(row, state, reason)
    for child in tasks.values():
        if child["parent"] == row["id"] and child["state"] not in TERMINAL:
            _freeze(tasks, child, "paused", "Review inherited purpose. " + reason)


def reconcile(out):
    """Freeze spending, never discard evidence or infer falsity from an abandoned route."""
    if not path(out).exists():
        return
    statuses = strategies.statuses(str(out))
    with transaction(out) as db:
        for row in db["tasks"].values():
            if row["state"] in (*TERMINAL, "paused", "proposed") or not row["routes"]:
                continue
            if all(statuses.get(s, {}).get("status") in RETIRED for s in row["routes"]):
                _freeze(db["tasks"], row, "paused", "All supporting routes retired. Reassess relevance.")


def _owner(name, available):
    name = name.lstrip("@")
    if board.base_handle(name) not in available:
        raise ValueError("Choose an available specialist as owner.")
    return name


def _authorize(tasks, order, batch, available, routes):
    if not isinstance(order, dict) or not _text(order, "reason"):
        raise ValueError("Each order needs a reason.")
    op = _text(order, "op")
    row = tasks.get(_text(order, "id"))
    if not row and op == "authorize" and not order.get("id"):
        owner = _owner(_text(order, "owner") or ("key_prover" if _text(order,"custom") else ""), available)
        row = _proposal(tasks, order, owner, source=batch)
    if not row:
        raise ValueError("Unknown local investigation.")
    reason = order["reason"].strip()
    if op in ("pause", "obsolete", "resolve"):
        if op == "resolve" and not any(not s["superseded"] for s in row["returns"]):
            raise ValueError("No result to integrate.")
        _freeze(tasks, row, {"pause":"paused", "resolve":"resolved", "obsolete":"obsolete"}[op], reason)
        return row
    if op not in ("authorize", "reassign"):
        raise ValueError("Unknown investigation decision.")
    if row["state"] in ("active", "authorized", "waiting"):
        raise ValueError("Pause the existing assignment before redirecting it.")
    if row["parent"]:
        # Explicit new funding detaches a question from inherited authority. Keep provenance.
        parent = tasks[row["parent"]]
        if parent["state"] in ("active","waiting","authorized"):
            raise ValueError("Integrate or suspend the parent investigation first.")
        row["origin"] = row["parent"]
        row["parent"] = None
    owner = _owner(_text(order, "owner") or row["owner"], available)
    level = order.get("authority", "direct")
    scope = _text(order, "scope")
    if level not in LEVELS or not scope:
        raise ValueError("Supply a scope and valid authority.")
    if any(not r["superseded"] for r in row["returns"]):
        change = _text(order, "change")
        if not change or any(change == r["basis"] for r in row["returns"]):
            raise ValueError("Integrate the previous results and identify new evidence before reopening.")
    extra = order.get("routes", [])
    if not isinstance(extra, list) or any(not isinstance(s, str) or s not in routes for s in extra):
        raise ValueError("Only actual local routes may support work.")
    row["routes"] = sorted(set(row["routes"] + extra))
    if row["routes"] and all(routes.get(s, {}).get("status") in RETIRED for s in row["routes"]):
        raise ValueError("Supply a live justification for a retired route.")
    for other in tasks.values():
        if (other["id"] != row["id"] and other["state"] in ("active", "authorized", "waiting")
                and other["claim_id"] == row["claim_id"] and other["test"] == row["test"]):
            raise ValueError("Identical test already funded.")
    if "custom" in order:
        specialty = _text(order,"custom")
        if not specialty or len(specialty) > 4000:
            raise ValueError("Supply a concise mathematical specialty.")
        row["custom"] = specialty
    elif owner != row["owner"]:
        row.pop("custom",None)
    row.update(owner=owner, scope=scope, authority=level, batch=batch, requires=order.get("requires", []),
               integrating=False, waiting_for=[], basis=_text(order, "change") or reason, priority=order.get("priority") if
               order.get("priority") in ("high", "normal", "low") else "normal")
    _event(row, "authorized", reason)
    return row


def decide(out, cfg, batch, orders):
    from shared import dialogue
    if not isinstance(orders, list) or not orders:
        raise ValueError("Supply at least one investigation order.")
    available = dialogue.specialties(cfg, out)
    routes = strategies.statuses(str(out))
    with transaction(out) as db:
        receipt = db["receipts"].get(batch)
        if receipt:
            if receipt["digest"] != _key(orders):
                raise ValueError("Decision changed after commitment.")
            return receipt["ids"]
        ids = []
        for order in orders:
            origin = order.get("from_question") if isinstance(order, dict) else None
            if isinstance(order, dict) and "from_question" in order:
                from shared import knowledge
                if (order.get("op") != "authorize" or order.get("id") or not isinstance(origin, str)
                        or not any(key == origin for key, _, _ in knowledge.questions(out))):
                    raise ValueError("A new test must cite an existing question in the attached family.")
            row = _authorize(db["tasks"], order, batch, available, routes)
            if origin and origin not in row.setdefault("questions", []):
                row["questions"].append(origin)
            ids.append(row["id"])
        db["receipts"][batch] = dict(ids=ids, digest=_key(orders))
        return ids


def _claim(out, batch, session):
    """A batch is tied to one journal entry. A new launch fences unfinished old calls."""
    with transaction(out) as db:
        tasks = db["tasks"]
        rows = sorted((r for r in tasks.values() if r.get("batch") == batch),
                      key=lambda r: ("high", "normal", "low").index(r["priority"]))
        for row in rows:
            if row["state"] == "active" and row["lease"]["session"] != session:
                _event(row, "authorized", "Resuming interrupted assignment.")
            if row["state"] == "waiting":
                children = [tasks[q] for q in row["waiting_for"]]
                if not all(c["state"] in ("review", "blocked", "paused", *TERMINAL) for c in children):
                    continue
                _event(row, "authorized", "Integrate returned work.")
                row["integrating"] = True
            if row["state"] != "authorized":
                continue
            if any(parent["state"] != "waiting" for parent in _lineage(tasks,row)[1:]):
                _freeze(tasks, row, "paused", "Parent authorization withdrawn.")
                continue
            row["lease"] = dict(session=session, token=uuid.uuid4().hex)
            _event(row, "active", "Claimed by owner.")
            return row


def _finish(out, row, answer, available, review_every=3):
    from modes.tight.hybrid_chair import unpack
    result = unpack(answer)
    report = _text(result, "report") or answer.strip()
    if not report:
        raise ValueError("Empty investigation result.")
    with transaction(out) as db:
        tasks = db["tasks"]
        live = tasks[row["id"]]
        valid = live.get("lease") == row["lease"] and live["state"] == "active"
        unresolved = result.get("unresolved")
        premises = [p.strip() for p in unresolved if isinstance(p,str) and p.strip()] if isinstance(unresolved,list) else []
        live["returns"].append(dict(report=report, raw=answer, unresolved=premises,
                                    basis=row["basis"], at=time.time(),
                                    owner=row["owner"], superseded=not valid))
        if not valid:
            return
        children = [] if result.get("blocked") is True else result.get("children")
        waiting = []
        integration = _text(result, "integration")
        lineage = _lineage(tasks, live)
        if isinstance(children, list):
            for spec in children:
                if not isinstance(spec, dict) or not all(_text(spec, k) for k in FIELDS):
                    continue
                # A suggestion can never increase authority, add a route or change the mandate.
                creator = row["owner"]
                child = _proposal(tasks, spec, creator, source=row["id"], parent=row["id"])
                if (row["authority"] != "autonomous" or row.get("integrating")
                        or child["state"] != "proposed" or not integration
                        or spec.get("support_for") != row["id"] or not _text(spec,"dependency")
                        or spec.get("scope") != row["scope"] or spec.get("speculative") is not False):
                    continue
                try:
                    owner = _owner(_text(spec, "owner"), available)
                except ValueError:
                    continue
                if any(o is not child and o["claim_id"] == child["claim_id"] and
                       o["test"] == child["test"] and o["state"] not in ("obsolete", "proposed")
                       for o in tasks.values()):
                    continue
                # Family review cadence bounds inherited authority, never the mathematical tree.
                level = "autonomous" if spec.get("authority") == "autonomous" and len(lineage) < review_every else "delegated"
                child.update(owner=owner, authority=level, scope=row["scope"],
                             batch=row["batch"], basis=integration, priority=row["priority"],
                             routes=list(row["routes"]))
                _event(child, "authorized", _text(spec,"dependency"))
                waiting.append(child["id"])
        live["integrating"] = False
        if waiting:
            live["waiting_for"] = waiting
            _event(live, "waiting", integration)
        else:
            _event(live, "blocked" if result.get("blocked") is True else "review",
                   integration or "Owner report ready for review.")


async def run(out, cfg, tracker, batch, orders, branch=None):
    """Only invoked from an approved Orchestrator journal/checkpoint. No background workers."""
    from shared import dialogue
    from modes.tight import hybrid_chair
    from shared import model_runner
    from shared import family_chair
    from modes.tight import prover as dp
    from contextlib import nullcontext
    await safe_stop.checkpoint()
    authority = family_chair.authority(out)
    try:
        ids = decide(out, cfg, batch, orders)
    except ValueError as exc:
        return dict(error=str(exc))
    available = dialogue.specialties(cfg, out)
    session = model_runner.run_id() or uuid.uuid4().hex
    limit = settings.parallel(cfg)["max_concurrent_agents"]
    pending = set()

    async def execute(row):
        role = board.base_handle(row["owner"])
        if role not in available:
            with transaction(out) as db:
                live = db["tasks"][row["id"]]
                if live.get("lease") == row["lease"]:
                    _freeze(db["tasks"], live, "paused", "Owner unavailable.")
            return
        tasks = read(out)["tasks"]
        origins = {}
        if row.get("questions"):
            from shared import knowledge
            origins = {key:note for key, note, _ in knowledge.questions(out) if key in row["questions"]}
        packet = dict(original_questions=origins, theorem=sp.read(Path(out,"problem.tex")), brief=board.brief(out),
                      assignment={k:v for k,v in row.items() if k not in ("lease", "history", "returns")},
                      previous=[s["report"] for s in row["returns"] if not s["superseded"]],
                      previous_conditions=[s.get("unresolved",[]) for s in row["returns"] if not s["superseded"]],
                      purpose=[{k:p[k] for k in ("id","claim","why","scope")} for p in _lineage(tasks,row)[1:]],
                      children=[dict(id=q, test=tasks[q]["test"], state=tasks[q]["state"],
                                     reports=[dict(report=s["report"],unresolved=s.get("unresolved",[]))
                                              for s in tasks[q]["returns"] if not s["superseded"]])
                                for q in row.get("waiting_for", [])],
                      guidance=dialogue.context(out,row["owner"]), specialty=available[role],
                      custom_specialty=row.get("custom"),
                      available=list(available))
        address = row["owner"]
        token = CURRENT.set(row)
        route = dp.CURRENT_BRANCH.set(branch or row["id"])
        try:
            prompt = prompt_text.load("shared/investigations#owner") + "\n" + json.dumps(packet,ensure_ascii=False)
            async with (sp.branch_slot(out, branch) if branch else nullcontext()):
                answer = await hybrid_chair.work(out, cfg, tracker, role, address,
                    f"{row['id']}_{len(row['returns'])}", prompt, f"{row['id']} · {row['test']}",
                    assignment="investigation")
            if family_chair.authority(out) != authority:
                raise ValueError("Family delegation changed.")
            reconcile(out)
            _finish(out, row, answer, available, settings.research(cfg,out)["review_every"])
        except Withdrawn:
            return
        finally:
            CURRENT.reset(token)
            dp.CURRENT_BRANCH.reset(route)

    try:
        while True:
            await safe_stop.checkpoint()
            if family_chair.authority(out) != authority:
                raise ValueError("Family delegation changed.")
            reconcile(out)
            while len(pending) < limit:
                row = _claim(out, batch, session)
                if not row:
                    break
                pending.add(asyncio.create_task(execute(row)))
            if not pending:
                break
            done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
            errors = await asyncio.gather(*done, return_exceptions=True)
            for err in errors:
                if isinstance(err, BaseException):
                    raise err
    finally:
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        with transaction(out) as db:
            for row in db["tasks"].values():
                if row.get("batch") == batch and row.get("lease",{}).get("session") == session:
                    _event(row, "authorized", "Interrupted. Resume from last saved result.")
    tasks = read(out)["tasks"]
    result = []
    for q in dict.fromkeys(ids):
        row = tasks[q]
        last = next((s for s in reversed(row["returns"]) if not s["superseded"]), {})
        summary, premises = last.get("report", ""), last.get("unresolved", [])
        result.append(dict(id=q, owner=row["owner"], state=row["state"], report=summary, unresolved=premises))
        if premises:
            summary += "\nUnresolved premises\n- " + "\n- ".join(premises)
        board.post(out, "orchestrator", f"{q} · @{board.public_handle(row['owner'])} · {row['state']}\n"
                   +row["test"]+"\n"+summary, to=["human","strategist"], parse_mentions=False,
                   context={"chair_dispatch":"investigation/"+_key(batch,q)})
    return result


def authorized(out, row):
    if not row:
        return True
    reconcile(out)
    current = read(out)["tasks"].get(row["id"], {})
    return current.get("lease") == row.get("lease") and current.get("state") == "active"


def promotion(out, payload, sid, step):
    qid = payload.get("investigation")
    if not qid:
        return {}
    row = read(out)["tasks"].get(qid)
    if (not row or row["state"] not in ("blocked", "review", "paused") or
            (row["routes"] and sid not in row["routes"]) or
            row["claim"].strip() != payload["theorem"].strip()):
        raise ValueError("Promotion needs the exact stalled local objective and a supporting route.")
    return dict(investigation=qid, research_owner=row["owner"], claim_id=row["claim_id"],
                research_history=dict(assumptions=row["assumptions"], test=row["test"],
                reports=[s["report"] for s in row["returns"] if not s["superseded"]],
                conditions=[s.get("unresolved",[]) for s in row["returns"] if not s["superseded"]]))

def map_claims(out, key, work):
    """Resolve scoped step identities. Equal labels in different revisions are not identities."""
    if not re.fullmatch(r"plan-\d+", key) or not isinstance(work, dict):
        return {}
    plan = work.get("plan")
    if not isinstance(plan, dict):
        return {}
    result = {}
    for step in plan.get("steps") or []:
        if not isinstance(step, dict) or not _text(step,"id") or not _text(step,"statement"):
            continue
        # The plan is the assumption context unless an agent supplies an independent scope.
        scope = _text(step,"assumptions") or f"{Path(out).name}/{key}/r{work.get('revision')}"
        statement = step["statement"].strip()
        result[step["id"]] = dict(id=identity(statement,scope),claim=statement,assumptions=scope)
    return result


def archive(out, key, chart):
    if not chart.get("fingerprint"):
        return
    directory = Path(out,"research","maps")
    directory.mkdir(exist_ok=True,parents=True)
    file = directory / (_key(key, chart["fingerprint"]) + ".json")
    if not file.exists():
        sp.write(file, dict(stage=key, **{k:chart.get(k) for k in
                 ("fingerprint","route","revision","edges","claims","test")}))


def links(root):
    """Logical graph over the existing maps. No extra source of mathematical truth."""
    seen = set()
    for file in [*(root/"research").glob("graph-*.json"), *(root/"research"/"maps").glob("*.json")]:
        if file.is_symlink():
            continue
        chart = sp.read_object(file)
        stage = chart.get("stage") or file.stem[6:]
        receipt = (stage, chart.get("fingerprint"))
        if receipt in seen:
            continue
        seen.add(receipt)
        scope = f"{root.name}/{stage}/r{chart.get('revision') or 0}"
        claims = chart.get("claims") or {}

        def endpoint(name):
            if "/note-" in name:
                return name
            if name in claims:
                return claims[name]["id"]
            if re.fullmatch("C[0-9a-f]{20}", name):
                return name
            if re.fullmatch(r"ST\d+", name):
                return f"{root.name}/{name}"
            return scope + "/" + name

        for edge in chart.get("edges") or []:
            if isinstance(edge, dict) and all(_text(edge,k) for k in ("from","to","relation","why","confidence")):
                yield dict(edge, source=endpoint(edge["from"]), target=endpoint(edge["to"]),
                           scope=scope, route=chart.get("route"), map=chart.get("fingerprint"))


def graph(out):
    from shared import knowledge
    projects = list(knowledge.visible(out))
    nodes, edges = {}, []
    for root in projects:
        for row in read(root)["tasks"].values():
            c = nodes.setdefault(row["claim_id"], dict(claim=row["claim"], assumptions=row["assumptions"],
                                                       investigations=[]))
            c["investigations"].append(dict(project=root.name, id=row["id"], owner=row["owner"],
                                             routes=row["routes"], state=row["state"], test=row["test"]))
        edges.extend(links(root))
        for file in [*(root/"research").glob("graph-*.json"), *(root/"research"/"maps").glob("*.json")]:
            if file.is_symlink():
                continue
            for item in (sp.read_object(file).get("claims") or {}).values():
                nodes.setdefault(item["id"],dict(item, investigations=[]))
    # Only show note links whose source is still available through a reciprocal project link.
    ids = {endpoint for e in edges for endpoint in (e["source"], e["target"]) if "/note-" in endpoint}
    if ids:
        for root in projects:
            for path in (root / "research").glob("note-*.json"):
                key = f"{root.name}/{path.stem}"
                if key in ids and not path.is_symlink():
                    note = sp.read_object(path)
                    if note.get("question") or note.get("claim"):
                        nodes[key] = dict(claim=note.get("question") or note["claim"],
                                          assumptions=note.get("conditions", ""), investigations=[])
        edges = [e for e in edges if all(k not in ids or k in nodes for k in (e["source"], e["target"]))]
    return dict(claims=nodes, edges=edges)

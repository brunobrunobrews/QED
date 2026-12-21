"""Unfunded questions, independently runnable children and portable research memory."""
import hashlib
import os
import json
from pathlib import Path
import re
import time
import uuid

from shared import board
from store import jobs as hybrid_store
from shared import knowledge
from shared import safe_stop
from shared import settings
from shared import subprojects as sp

MODES = ("tight", "hybrid", "loose")
BLOCK = re.compile(r"^\x60{3}qed-(proposal|checkpoint)[ \t]*\r?\n(.*?)^\x60{3}[ \t]*\r?$", re.M | re.S)


def mode(value):
    if value not in MODES:
        raise ValueError("Choose tight, hybrid or loose.")
    return value


def text(data, key, limit=12000):
    value = data.get(key)
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"Supply {key} (up to {limit} characters).")
    return value.strip()


def assignment(out, address, number):
    """Use completed parent receipts only. Never resolve a model-supplied path."""
    if (not isinstance(address, str) or not re.fullmatch(r"[a-z0-9_]+_j[1-9]\d*(?:_b[1-9]\d*)?", address)
            or type(number) is not int or number < 1):
        raise ValueError("Choose a completed assignment and its action number.")
    folder = hybrid_store.folder(out)
    records = []
    for p in folder.glob("*.json"):
        if not p.stem.isdigit() or int(p.stem) > number or not p.resolve().is_relative_to(Path(out).resolve()):
            continue
        row = sp.read_object(p)
        if not row.get("done"):
            continue
        candidates = row.get("result") if row.get("action") == "branches" else []
        if row.get("action") == "summon" and row.get("agent") == address:
            candidates = [dict(address=address, question=row.get("question"), result=row.get("result"))]
        for item in candidates if isinstance(candidates, list) else []:
            if (isinstance(item, dict) and item.get("address") == address and item.get("question")
                    and isinstance(item.get("result"), str) and item["result"].strip()):
                records.append(dict(number=int(p.stem), question=item["question"],
                                    report=item["result"], specialty=item.get("custom")))
    records.sort(key=lambda r: r["number"])
    if not records or records[-1]["number"] != number:
        raise ValueError("No completed report for that address and decision.")
    return records


def from_assignment(out, order, actor):
    address, number = order.get("from_assignment"), order.get("number")
    records = assignment(out, address, number)
    data = dict(question=order.get("question") or records[-1]["question"],
                mode=order.get("mode", "loose"), success=order.get("success") or "Settle the assigned question or document the precise obstruction.",
                context=order.get("context") or f"Continue @{address} through action {number}. See assignment-history.json.",
                _origin=dict(address=address, number=number))
    row = propose(out, actor, data, address, promotion=True)
    return row


def propose(out, actor, data, route="", *, promotion=False, cfg=None):
    """One record per exact objective and assumptions. No workspace or provider call."""
    sp.check_depth(out, cfg)
    question = text(data, "question")
    context = text(data, "context", 16000)
    success = text(data, "success")
    requested = mode(data.get("mode", "loose"))
    digest = hashlib.sha256(sp.canonical(question).encode()).hexdigest()
    if not sp.canonical(question) or digest in sp.lineage(out):
        raise ValueError("Give a distinct subproblem with its hypotheses.")
    with sp.lock(out):
        for row in sp.requests(out):
            if data.get("_origin") and row.get("inquiry_origin")==data["_origin"]:
                return row
            if promotion and row.get("assignment_origin") == data["_origin"]:
                return row
            if row.get("research") and row["digest"] == digest and not data.get("independent"):
                if promotion:
                    raise ValueError("This objective already exists as " + row["step"] + ". Reuse its workspace.")
                if (route or actor) not in row["consumers"]:
                    row["consumers"].append(route or actor)
                    sp.save(out, row)
                return row
        rid = uuid.uuid4().hex[:16]
        row = dict(id=rid, inquiry_origin=data.get("_origin"), actor="strategist", research=True, creator=actor, owner=actor,
                   created=time.time(), state="proposed", theorem=question, context=context,
                   mode=requested, success=success, consumers=[route or actor], history=[],
                   strategy="Research", step="P"+rid[:8], attempt=0, revision=0, branch="b1",
                   parent_digest=sp.lineage(out)[-1], digest=digest, direct=True)
        if promotion:
            row.update(assignment_origin=data["_origin"], owner=route)
        for k in ("dependencies", "consumers"):
            if isinstance(data.get(k), list):
                row[k] = list(dict.fromkeys(row.get(k, []) + [v for v in data[k] if isinstance(v, str) and v]))
        sp.save(out, row)
    return row


def collect(out, actor, reply, route=""):
    def receive(m):
        try:
            data = json.loads(m[2])
            if not isinstance(data, dict):
                return ""
            if m[1] == "proposal":
                propose(out, actor, data, route)
            else:
                note = {k: text(data, k) for k in ("established", "obstruction", "next")}
                note.update(actor=actor, route=route, ts=time.time())
                for k in ("artifacts", "resume_when"):
                    if isinstance(data.get(k), (str, list)):
                        note[k] = data[k]
                path = knowledge.folder(out) / ("checkpoint-" + hashlib.sha256(
                    json.dumps([actor, route, data], sort_keys=True).encode()).hexdigest() + ".json")
                if not path.exists():
                    sp.write(path, note)
                    knowledge.save_note(out, actor, dict(claim=note["established"],
                        conditions=route or "Research checkpoint, provisional",
                        evidence=note["obstruction"], next=note["next"]))
        except ValueError:
            pass
        return ""
    return BLOCK.sub(receive, reply) if reply and "qed-" in reply else reply


def checkpoints(out, limit=6):
    folder = Path(out, "research")
    paths = sorted(folder.glob("checkpoint-*.json"), key=lambda p: p.stat().st_mtime_ns, reverse=True)
    return [sp.read_object(p) for p in paths[:limit] if not p.is_symlink()]


DISMISSIBLE = {"proposed", "parked", "stopped", "unproved"}


def ephemeral(row):
    # Research questions may park after a provisional finding. A theorem
    # delegation already has a permanent place on its parent's route.
    return bool(row.get("research") and not row.get("promoted"))


def portfolio(out):
    result = []
    rows = sp.requests(out)
    ready = {r["id"] for r in rows if r["state"] == "returned"}
    for row in rows:
        if not row.get("research") or row["state"] == "declined":
            continue
        brief = {k: row[k] for k in ("id","owner","state","theorem","mode","consumers","success",
                 "dependencies","resume_when","report","reason","dismiss_request","assignment_origin") if k in row}
        brief["ephemeral"] = ephemeral(row)
        if row["state"] == "parked":
            brief["returned_dependencies"] = sorted(ready.intersection(row.get("dependencies", [])))
        if row.get("connection"):
            brief["connection"] = row["connection"]
        result.append(brief)
    return result


def record_transition(out, previous, new, reason):
    if previous == new:
        return
    folder = knowledge.folder(out)
    data = dict(previous=mode(previous), mode=mode(new), reason=reason, ts=time.time(),
                checkpoints=checkpoints(out), recent=knowledge.recent(out, 4),
                hybrid=latest_action(out))
    stamp = time.time_ns()
    draft = Path(out,"proof.md")
    if draft.is_file() and not draft.is_symlink():
        snapshot = folder / f"draft-{previous}-{stamp}.md"
        snapshot.write_bytes(draft.read_bytes())
        data["draft"] = snapshot.name
    sp.write(folder / f"transition-{stamp}.json", data)
    sp.write(folder / "handoff.json", data)
    # A paused Tight cursor must not mask completion in a different mode.
    pause = Path(out,"strategies","pause.json")
    if pause.is_file():
        pause.replace(folder / f"pause-before-transition-{time.time_ns()}.json")


def latest_action(out):
    actions = [p for p in hybrid_store.folder(out).glob("*.json") if p.stem.isdigit()]
    if not actions:
        return {}
    action = sp.read_object(max(actions, key=lambda p: int(p.stem)))
    return {k:action[k] for k in ("number","action","memo","reason","done") if k in action}


async def wait(out, rid):
    while True:
        await safe_stop.checkpoint()
        row = next((r for r in sp.requests(out) if r["id"] == rid), None)
        if not row:
            return {"error":"Delegation missing. Do not assume a result."}
        if row["state"] not in sp.WAITING:
            result = {k:row[k] for k in ("id","state","report","reason","error","owner","dismiss_request") if k in row}
            if row["state"] == "returned":
                result["proof"] = sp.read(Path(out,"subprojects",rid+"-proof.md"))
            return result
        await safe_stop.delay(1)


async def commission(out, cfg, tracker, order, source, branch="b1", *, family_decision=False):
    """Execute one journaled portfolio decision. Only an authorized launch reserves a slot."""
    from shared import family_chair
    try:
        if not isinstance(order, dict) or not sp.research_enabled(out, cfg):
            raise ValueError("Research subprojects are disabled.")
        reason = text(order, "reason")
        op = order.get("op", "activate")
        if op not in ("activate", "park", "dismiss"):
            raise ValueError("Choose activate, park or dismiss.")
        rid = order.get("id")
        if not rid and op == "activate":
            rid = (from_assignment(out, order, "strategist") if "from_assignment" in order
                   else propose(out, "strategist", order))["id"]
        row = next((r for r in sp.requests(out) if r["id"] == rid and r.get("research")), None)
        if not row:
            raise ValueError("Unknown research project.")
        if any(e["source"] == source for e in row["history"]):
            return await wait(out, rid)
        if row.get("dismiss_request"):
            raise ValueError("Dismissal awaits human review. Leave this question parked until resolved.")
        selected = mode(order.get("mode", row["mode"]))
        owner = order.get("owner", row["owner"])
        if not isinstance(owner, str) or not owner.strip():
            raise ValueError("Supply a research owner.")
        if op == "dismiss" and row["state"] not in DISMISSIBLE:
            raise ValueError("Only a dormant question can be dismissed.")
        if row["state"] not in DISMISSIBLE | {"declined"}:
            raise ValueError("The project is active or concluded.")
        root, chain = family_chair.authority(out)
        grant = None
        if op == "activate" and not os.environ.get("QED_HARNESS"):
            return {"error":"Proposal saved. Activation needs the Harness child scheduler."}
        if op == "activate" and not family_decision:
            from shared import prompt_text
            decision = await family_chair.consult(out, cfg, tracker, "research project",
                prompt_text.load("shared/research_projects#authorize"),
                dict(key=source, proposal=row, mode=selected, reason=reason))
            if decision.get("action") != "authorize":
                raise ValueError("Family Orchestrator withheld funding. " + str(decision.get("reason","")))
            grant = dict(reason=text(decision,"reason"), stop_if=text(decision,"stop_if"))
        review = family_chair.human_review(out, cfg)
        with sp.lock(out):
            current = next((r for r in sp.requests(out) if r["id"] == rid), None)
            if current != row:
                raise ValueError("Project changed during review.")
            if op == "activate":
                if branch not in ("main", "") and not re.fullmatch(r"b[1-9]\d*", branch):
                    raise ValueError("Invalid parent slot.")
                slot = "b1" if branch in ("main", "") else branch
                if any(sp.slot(r) == slot and r["state"] in sp.WAITING for r in sp.requests(out)):
                    raise ValueError("This slot is already reserved.")
                if row.get("started") or row.get("materialized"):
                    row["resume_child"] = True
                row.update(slot=slot, branch=slot, mode=selected, owner=owner,
                           state="pending" if review or row["state"] in ("stopped","declined") else "queued",
                           launch_requested=time.time(), justification={"reduction":reason},
                           funding=dict(root=root.name, request=chain[-1]["request"] if chain else None,
                                        **(grant or dict(reason=reason, stop_if=row["success"]))))
                packet = dict(objective=row["theorem"], success=row["success"], owner=owner,
                              consumers=row["consumers"], reason=reason, parent=sp.read(Path(out,"problem.tex")),
                              checkpoints=checkpoints(out, 3), prior=row.get("report"))
                Path(out,"subprojects",rid+".md").write_text(json.dumps(packet,ensure_ascii=False,indent=2),"utf8")
            elif op == "dismiss" and review:
                # This question holds no slot. Let unrelated work continue.
                row["dismiss_request"] = dict(source=source, reason=reason)
                op = "request dismissal"
            else:
                row["state"] = "parked" if op == "park" else "declined"
                row["resume_when"] = str(order.get("resume_when") or reason)
            if not row.get("dismiss_request"):
                row["reason"] = reason
            row["history"].append(dict(source=source,op=op,owner=owner,mode=selected,reason=reason,ts=time.time()))
            sp.save(out,row)
        board.post(str(out),"strategist",f"{row['step']} · {op} · {selected} · {reason}",
                   to=["human"],parse_mentions=False,context={"chair_dispatch":source+"/project"})
        return await wait(out,rid)
    except ValueError as exc:
        return {"error":str(exc)}


async def teach_transition(out, cfg, tracker):
    """One durable handoff per actual mode change, never on a normal Continue."""
    from shared import private_review
    from shared import prompt_text
    path = Path(out, "research", "handoff.json")
    data = sp.read_object(path)
    actual = "hybrid" if settings.research(cfg)["chair_led"] else settings.harness_mode(cfg)
    if not data or data.get("teacher") or data.get("mode") != actual:
        return
    answer = await private_review.ask(out,cfg,tracker,"teacher",
        prompt_text.load("shared/research_projects#handoff"),
        dict(transition=data, theorem=sp.read(Path(out,"problem.tex"))))
    note = answer.get("brief")
    if not isinstance(note,str) or not note.strip():
        note = "Teacher supplied no usable summary. Inspect the recorded checkpoints and previous work."
    data["teacher"] = note
    sp.write(path,data)
    sp.write(path.with_name(f"teacher-transition-{data['ts']}.json"),data)
    board.post(str(out),"teacher",f"Mode handoff · {actual}\\n{note}",to=["strategist","key_prover","decomposer"],
               parse_mentions=False, context={"chair_dispatch":f"transition/{data['ts']}"})


async def reconnect(out, cfg, tracker):
    """One family evidence channel for parked questions, open work and stalled routes."""
    from modes.tight import research_landscape
    await research_landscape.refresh(out, cfg, tracker)


def is_research_child(out):
    origin = sp.origin(out)
    if not origin:
        return False
    parent = Path(origin["parent"])
    return (parent.resolve().parent == Path(out).resolve().parent
            and any(r.get("research") and r["state"] == "started"
                    and r["id"] == origin["request"] and knowledge._attached(parent,r) == Path(out).resolve()
                    for r in sp.requests(parent)))


def report(out, finding, reason, *, conditions=None, evidence=None):
    """Return a useful non-proof through the existing cooperative withdrawal protocol.
    The parent receives a local copy of the claim that its verify_memory can check."""
    from modes.tight import research
    given = lambda v: isinstance(v, str) and bool(v.strip())
    note = dict(claim=finding, conditions=conditions.strip() if given(conditions) else "Provisional child report",
                evidence=evidence.strip() if given(evidence) else reason, next="Check before reuse.")
    knowledge.save_note(out,"research owner",note)
    parent = sp.origin(out).get("parent")
    if parent and Path(parent).is_dir():
        knowledge.save_note(Path(parent), "research child", dict(note,
            next=f"Unverified report from child project {Path(out).name}. Check it with verify_memory before reuse."))
    research._release(out,finding,report=True)

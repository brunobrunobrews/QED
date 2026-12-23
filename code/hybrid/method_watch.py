"""Incident and investigation-based Methodologist readings over public dispatcher receipts.

All signals use the ordinary Watcher queue. No timers, extra provider slots,
mathematical verdicts or changes to the Harness.
"""
from collections import defaultdict
from datetime import datetime
from pathlib import Path
import re

from shared import board
from store import jobs as db
from shared import method_observations
from shared import subprojects as sp


def interval(cfg):
    value=(cfg.get("network") or {}).get("method_review_every",10)
    return value if type(value) is int and value>0 else 10


def reviewer(j):
    return j["kind"]=="turn" and board.base_handle(j.get("target",""))=="methodologist"


def progress(out,jobs):
    """Completion time, never submission order, establishes the review boundary."""
    end=max((j.get("finished",0) for j in jobs if reviewer(j) and j["state"]=="done"),default=0)
    retrospective=sp.read_object(Path(out,"methodology","latest.json"))
    if retrospective.get("status")=="complete":
        end=max(end,retrospective.get("ended",0))
    completed=sorted((j for j in jobs if j["kind"]=="investigation" and j["state"]=="done"
        and j.get("finished",0)>end and not j.get("declined") and not j["data"].get("opening_peer")),
        key=lambda j:j["finished"])
    return end,completed


def compact_review(out,cfg,row,material):
    """Index public changes since the previous review. Full inputs remain available on demand."""
    jobs=db.current_jobs(out,cfg)
    end,completed=progress(out,jobs)
    active=[j for j in jobs if j["kind"]=="investigation" and j.get("number") and j["state"] not in db.FINAL]
    def short(text):
        text=norm(text)
        return text[:160]+("…" if len(text)>160 else "")
    def summary(j):
        offered = [dict(source=q["source"], connection=q.get("connection"),
                        choice=j.get("choices",{}).get(q["key"],"pass" if j.get("declined") else "unselected"))
                   for q in j["data"].get("sample",[]) if q.get("key") and q.get("source")]
        return dict(turn=j["number"],by=j["target"],via=j["actor"],report=j.get("report_ref"),
                    offered=offered, perspective=j["data"].get("perspective"),
                    topic=short(j["data"].get("question","")))
    data=row["data"]
    receipts=[]
    for item in data.get("evidence",[]):
        if isinstance(item,dict):
            receipts.append(dict(incident=short(item.get("incident")),notice=short(item.get("notice")),
                turns=[v.get("number") for v in item.get("public_work",[])],
                observation=short((item.get("observation") or {}).get("text"))))
    material.pop("theorem",None)
    material.pop("brief",None)
    material["inputs"]=dict(incidents=receipts,active=[summary(j) for j in active],
                            completed=[summary(j) for j in completed[-12:]])
    # Public peer links, never private correspondence or reasoning.
    people={j["target"] for j in active+completed}
    messages=board.read_all(out)
    import re
    from datetime import datetime
    links=[]
    for m in messages:
        if m["to"] or m["from"] not in people or m["context"].get("derived"):
            continue
        if datetime.strptime(m["ts"],"%Y-%m-%d %H:%M:%S").timestamp()<int(end):
            continue
        links.append(dict(ref="M"+str(m["id"]),by=m["from"],reply=m.get("reply_to"),
                        cites=list(dict.fromkeys(re.findall(r"\b[ML]\d+\b",m["text"])))[:6]))
    material["peer_links"]=links[-12:]
    material["review_history"]=review_context(out,cfg,jobs,compact=True,viewer=row["target"])
    from store import questions as question_queue
    material["telemetry"]=question_queue.process_telemetry(out,cfg,jobs)


def advice_outcomes(messages, jobs, tracks, *, viewer):
    """Pair recent advice with subsequent observations, without inferring causality."""
    advice = [m for m in messages if m["context"].get("methodology")
              and not re.match(r"^[\s#*_>]*PASS\b", m["text"], re.I)][-3:]
    result = []
    edits = sorted(((e["ts"], t["id"], e) for t in tracks for e in t.get("history", [])
                    if e.get("op") and e.get("ts")), key=lambda item: item[0])
    completed = sorted((j for j in jobs if j.get("kind") == "investigation"
                        and j.get("state") == "done" and not j.get("declined")),
                       key=lambda j: j.get("finished") or 0)
    for i, msg in enumerate(advice):
        start = datetime.fromisoformat(msg["ts"]).timestamp()
        until = advice[i+1] if i+1 < len(advice) else None
        end = datetime.fromisoformat(until["ts"]).timestamp() if until else float("inf")
        revisions = [dict(track=tid, action=e["op"], by=e.get("actor"))
                     for ts, tid, e in edits if start <= ts < end]
        reports = [j.get("report_ref") for j in completed if start <= (j.get("finished") or 0) < end]
        replies = [f"M{m['id']}" for m in messages if m.get("reply_to") == msg["id"]
                   and m["from"] == "strategist" and not m["context"].get("progress")]
        # A later clarification can be a reply to a separate question about M158, for example.
        ref = f"M{msg['id']}"
        follow_up = [dict(ref=f"M{m['id']}", summary=m["text"][:240]) for m in messages
                     if m["id"] > msg["id"] and m["from"] == msg["from"]
                     and (not m.get("to") or viewer == m["from"] or viewer in m["to"])
                     and not m["context"].get("progress")
                     and (m.get("reply_to") == msg["id"] or re.search(rf"\b{ref}\b", m["text"]))]
        result.append(dict(advice=ref, summary=msg["text"][:320], follow_up=follow_up[-2:],
                           until=f"M{until['id']}" if until else "now", replies=replies[-3:],
                           contract_changes=revisions[-6:], investigations_finished=len(reports),
                           reports=[r for r in reports if r][-4:]))
    return result


def review_context(out,cfg,jobs,compact=False,viewer="methodologist"):
    end,completed=progress(out,jobs)
    messages=board.read_all(out)
    earlier=[m for m in messages if m["context"].get("methodology")]
    return dict(interval=interval(cfg),completed_since_review=len(completed),
        outcomes=advice_outcomes(messages,jobs,db.rows(out,"tracks"),viewer=viewer),
        recent_work=[] if compact else [dict(number=j.get("number"),researcher=j["target"],report=j.get("report_ref"),
                          initiator=j["actor"]) for j in completed[-12:]],
        previous_advice=[dict(ref="M"+str(m["id"]),summary=m["text"][:450]) for m in earlier[-1:]])


def seats(cfg):
    n = (cfg.get("network") or {}).get("methodologists", 1)
    count = max(1, min(n,5)) if type(n) is int else 1
    return ["methodologist", *[f"methodologist_j{i}" for i in range(2,count+1)]]


def allowed(cfg, address):
    role=board.base_handle(address)
    if role=="methodologist":
        return address in seats(cfg)
    if role in ("synthesizer","immune","teacher","cartographer","connector","extractor","network","strategist") or role.startswith("strategist_"):
        return address==role
    return True


def norm(question):
    # Preserve case and mathematical punctuation. A match is a hint, not an equivalence.
    return " ".join(str(question or "").split())


def ticket(job):
    data = job.get("data",{})
    return dict(id=job["id"], number=job.get("number"), initiator=board.public_handle(job.get("actor","")),
                recipient=job.get("target"), kind=job["kind"], state=job.get("state"), question=data.get("question"),
                why=data.get("why"), thread=data.get("thread"))


def collaboration(out,jobs):
    """Public evidence only. A reply can be an acknowledgement, not necessarily uptake."""
    from hybrid import initiative
    work=[j for j in jobs if j["data"].get("sample") and j.get("started") and not j.get("declined")][-8:]
    people={j["target"] for j in work}
    public={m["id"]:m for m in board.read_all(out) if not m["to"] and not m["context"].get("derived")}
    replies=[]
    for m in public.values():
        parent=public.get(m.get("reply_to"))
        if parent and m["from"]!=parent["from"] and people.intersection((m["from"],parent["from"])):
            replies.append(dict(author=m["from"],message=m["id"],reply_to=parent["id"],peer=parent["from"]))
    return dict(investigations=[dict(number=j.get("number"),researcher=j["target"],
        report=j.get("report_ref"),choices=[dict(source=q["source"],status=initiative.disposition(j,q))
        for q in j["data"]["sample"] if initiative.disposition(j,q)!="unused"]) for j in work],
        public_replies=replies[-12:])


def episodes(jobs):
    # Emit once at the onset, not again every time the same leader acts.
    by_question = defaultdict(list)
    by_thread = defaultdict(list)
    streak = []
    raised = False
    for j in jobs:
        if (j["kind"] != "investigation" or not j.get("started") or j["data"].get("opening_peer") or
                board.base_handle(j["actor"]) == "methodologist"):
            continue
        # Independent choices have a common dispatcher, not a common research director.
        # Do not reset an ongoing streak when an independent sample interleaves.
        if j["data"].get("sample"):
            continue
        if streak and j["actor"] != streak[-1]["actor"]:
            streak,raised=[],False
        streak.append(j)
        if not raised and len(streak)>=3 and len({x["target"] for x in streak})>=2:
            raised=True
            yield "Single initiator across investigations", streak[:]
        question = norm(j["data"].get("question"))
        if question:
            group=by_question[question]
            group.append(j)
            if len(group)==2:
                yield "Repeated question or intentional replication", group[:]
        thread=j["data"].get("thread")
        if thread:
            group=by_thread[str(thread)]
            group.append(j)
            if len(group)==3:
                yield "Several investigations on one discussion", group[:]


def scan(out,cfg):
    from store import records as evidence
    if (cfg.get("network") or {}).get("method_watch",True) is False or db.read(out,"closure"):
        return
    people = seats(cfg)
    def signal(key, packet):
        # Keep the original recipient on retries and across panel size changes.
        origin="method-incidents/"+db.key(key)
        if db.read(out,origin):
            return
        target=people[int(db.key(key)[:8],16)%len(people)]
        evidence.watch(out,cfg,"method/"+db.key(key),packet,[target])
        db.write(out,origin,dict(target=target,incident=packet["incident"]))
    for note in method_observations.entries(out):
        if board.base_handle(note.get("author",""))!="methodologist":
            signal(note["id"],dict(incident="Reported research friction",observation=note))
    jobs=db.current_jobs(out,cfg)
    peers={}
    for job in jobs:
        if job["data"].get("sample") and job["state"]=="done" and job.get("report_ref"):
            peers.setdefault(job["target"],job)
            if len(peers)==2:
                signal("peer-uptake",dict(incident="Independent researchers have reported. Is there useful collaboration?",
                    public_work=[ticket(j) for j in peers.values()]))
                break
    opening = [j for j in jobs if j["data"].get("opening_peer") and j["state"]=="done"]
    first = next((j for j in jobs if j["kind"]=="investigation" and j.get("started")
                  and not j["data"].get("opening_peer")), None)
    if opening and first:
        # At the first handoff compare the independent proposals with the work taken up.
        # Include ready work too, since the family may have only one free slot.
        chosen = [j for j in jobs if j["kind"]=="investigation" and not j["data"].get("opening_peer")
                  and j.get("sitting")==first.get("sitting")]
        signal(["opening-handoff",first["id"]],dict(incident="Opening research handoff",signal=True,
               coordination=[ticket(j) for j in jobs if j["kind"] in ("verify","adversarial","decompose","strategize")
                             and j.get("sitting")==first.get("sitting")],
               preferences=[dict(ticket(j),proposal=j.get("result")) for j in opening],
               public_work=[ticket(j) for j in chosen]))
    for label, group in episodes(jobs):
        if (label=="Single initiator across investigations" and opening and first
                and group[0]["id"]==first["id"]):
            continue  # The opening review already covers this initiator.
        signal([label,group[0]["id"]],dict(incident=label, signal=True,
               public_work=[ticket(r) for r in group]))
    # Failure and waiting are recorded states. No trigger is based on duration.
    blocked=defaultdict(list)
    for job in jobs:
        if job["kind"] not in ("turn","investigation") or job["data"].get("watch") or board.base_handle(job["target"])=="methodologist":
            continue
        if job["state"]=="failed":
            blocked[("Repeated failed work",job["target"])].append(job)
        if job["state"]=="waiting":
            for dependency in job.get("pending",[]):
                blocked[("Shared wait",str(dependency))].append(job)
    for (label,_), group in blocked.items():
        if len(group)>=2:
            signal([label,group[0]["id"]],dict(incident=label,public_work=[ticket(r) for r in group[:2]]))
    end,completed=progress(out,jobs)
    if len(completed)<interval(cfg) or any(reviewer(j) and j["state"] not in db.FINAL for j in jobs):
        return
    # A pending incident or listener already gives the reviewer the same comparison.
    if any(not s.get("issued") and s.get("target") in people for s in db.rows(out,"signals")):
        return
    signal(["periodic",end,completed[-1]["id"]],dict(incident="Periodic review of research collaboration",
        completed=len(completed),public_work=[ticket(j) for j in completed[-4:]]))


def publish(out,row,text):
    """One advisory Board receipt, even on recovery. Never wake a review of itself."""
    sources = row["data"].get("sources",[])
    peers=[]
    for packet in row["data"].get("evidence",[]):
        if not isinstance(packet,dict):
            continue
        for r in packet.get("public_work",[]):
            target=r.get("recipient")
            if target and board.base_handle(target) in board.ROLES and board.base_handle(target)!="methodologist":
                peers.append(target)
        author=(packet.get("observation") or {}).get("author")
        if author and board.base_handle(author) in board.ROLES:
            peers.append(author)
    targets=list(dict.fromkeys(["strategist",*peers]))
    msg=board.post(out,row["target"],text,to=targets,refs=sources,parse_mentions=False,
                   context=dict(derived=True,methodology=True,chair_dispatch="method/"+row["id"]))
    if re.match(r"^[\s#*_>]*UPDATE\b", text, re.I) and db.read(out,"sitting").get("mode")=="hybrid":
        db.wake(out,dict(methodology=msg["id"],source=row["target"],change=text))

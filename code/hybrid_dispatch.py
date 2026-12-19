"""Board delivery and continuation scheduling for the Hybrid institution."""
import re
import time
from pathlib import Path

import board
import dialogue
import hybrid_store as db
import hybrid_evidence as evidence
import settings
import subprojects as sp


def post(out,actor,text,receipt,**fields):
    return board.post(out,actor,text,parse_mentions=False,
                      context=dict(chair_dispatch=receipt,**fields))


def receipt(message,target):
    """The delivery record of one Board message to one recipient."""
    return "deliveries/"+db.key(message,target)


def advance(out,ref,state,**fields):
    """Move a delivery receipt. Only a pending one becomes delivered; an answered one stays answered."""
    item=db.read(out,ref)
    if (not item or state=="delivered" and item.get("state")!="pending"
            or state=="cancelled" and item.get("state")=="answered"):
        return
    db.write(out,ref,dict(item,state=state,**fields))


def initialize(out,cfg):
    mode=settings.research_mode(cfg)
    digest=sp.lineage(out)[-1]
    if db.read(out,"goal").get("digest",digest)!=digest:
        raise ValueError("The theorem changed. Use a fresh project.")
    db.write(out,"goal",dict(digest=digest))
    if not db.read(out,"sitting"):
        n=max([int(p.stem) for p in db.folder(out).glob("*.json") if p.stem.isdigit()]+[0])
        boundary=db.read(out,"migration").get("board",board.last_id(out) if n or mode!="hybrid" else 0)
        # Human contributions and discussions may predate the first Start.
        # Preserve them even when baselining an old native project.
        if boundary and mode!="hybrid":
            boundary=min([boundary]+[m["id"]-1 for m in board.read_all(out)
                         if m["from"]=="human" and (m["context"].get("director") or m["context"].get("contribute"))])
        if n or mode!="hybrid" or db.read(out,"migration"):
            # Preserve pre-upgrade evidence without replaying every historical event on Continue.
            for item in evidence.bank.load(out):
                db.write(out,"tracked/"+db.key(item["id"]),dict(revision=evidence.archive(out,item),status=item["status"]))
        db.write(out,"sitting",dict(number=n,serial=0,cursor=boundary))
    state=db.read(out,"sitting")
    db.write(out,"sitting",dict(state,mode=mode))
    import research_network
    research_network.migrate(out)
    post(out,"orchestrator",sp.read(Path(out,"problem.tex")),"opening/theorem",opening=True)
    if board.brief(out):
        post(out,"human",board.brief(out),"opening/brief",opening=True)
    for row in db.current_jobs(out,cfg):
        if row["state"]=="running":
            row.update(state="ready")
            db.save(out,row)


def seat(out,row):
    if row.get("seat"):
        return
    target=row["target"]
    role=board.base_handle(target)
    roster=[r for r in db.rows(out,"roster") if r["role"]==role]
    existing=next((r for r in roster if r["address"]==target),None)
    if not existing and target==role and (row["kind"]!="investigation" or role=="strategist"):
        existing=next((r for r in roster if not r.get("historical")),None)
    if not existing:
        identity=role+"#"+str(len(roster)+1)
        addr=target
        if target==role and role in ("key_prover","detail_prover","single_prover","decomposer","researcher"):
            addr=f"{role}_j{row['number']}"
        existing=dict(seat=identity,address=addr,role=role,created=time.time())
    existing.setdefault("identity",row["data"].get("identity") or db.key(Path(out).name,existing["seat"]))
    if row["data"].get("specialty"):
        existing.update(specialty=row["data"]["specialty"],scope=row["data"].get("scope"))
    existing.pop("historical",None)
    existing.update(question=row["data"].get("question"),last=row["id"])
    db.write(out,"roster/"+db.key(existing["seat"]),existing)
    row.update(seat=existing["seat"],role=role,target=existing["address"],watch=row["data"].get("watch"))


def sitting(out,reason,**context):
    state=db.read(out,"sitting")
    if any(r["target"]=="strategist" and r["state"] not in db.FINAL and r["state"]!="waiting"
           for r in db.rows(out)):
        return False
    state.update(serial=state["serial"]+1,waiting="",idle=reason=="idle")
    row=db.enqueue(out,"sitting/"+str(state["serial"]),"turn","orchestrator",
                   dict(question=reason,**context),target="strategist",rank=0 if reason=="Opening sitting" or any(e.get("urgent") for e in context.get("events",[])) else 2)
    state["current"]=row["id"]
    db.write(out,"sitting",state)
    return True


def wake(out,event):
    db.write(out,"wake/"+db.key(event),dict(event=event,created=time.time()))


def route(out,cfg):
    state=db.read(out,"sitting")
    cursor=state["cursor"]
    messages=board.read_all(out)
    guided=state.get("mode","hybrid")!="hybrid"
    allowed=set(dialogue.eligible(cfg,out))|{"network"}
    for m in messages:
        i=m["id"]
        if i<=cursor:
            continue
        ctx=m.get("context") or {}
        if ctx.get("opening") or ctx.get("participation") or ctx.get("wrap_up"):
            cursor=i
            continue
        # Pipeline stages, direct chat and live mail already deliver their own messages.
        if guided and not any(ctx.get(k) for k in ("director","contribute","chair_dispatch","research")):
            cursor=i
            continue
        if (ctx.get("research") or (not m["to"] and m["from"]!="orchestrator")) and not ctx.get("derived"):
            evidence.watch(out,cfg,"M"+str(i),m,["extractor"])
        if m.get("reply_to") and not ctx.get("progress"):
            advance(out,receipt(m["reply_to"],m["from"]),"answered",reply=i)
        if m.get("reply_to") and m["from"]=="human" and any(
                 x["id"]==m["reply_to"] and x["context"].get("decision") for x in messages):
            wake(out,dict(urgent=True,message=m))
        if ctx.get("urgent") or m["type"] in board.ESCALATION_TYPES or (ctx.get("director") and "strategist" not in m["to"] and "network" not in m["to"]):
            wake(out,dict(urgent=True,message=m))
        if db.read(out,"cancelled/"+str(i)).get("only_wait") is False:
            cursor=i
            continue
        for target in m["to"]:
            if board.base_handle(target) not in allowed or target==m["from"]:
                continue
            if ctx.get("withdrawn") or m.get("reply_to") and not (ctx.get("request") or ctx.get("contribute") or ctx.get("director")):
                continue
            if guided and (target=="strategist" or
                    state["mode"]=="loose" and board.base_handle(target)=="key_prover"):
                # Delivered by the lead's native Board cursor and live mailbox.
                continue
            delivery=receipt(i,target)
            if not db.read(out,delivery):
                db.write(out,delivery,dict(message=i,target=target,state="pending",created=time.time()))
            if target=="network":
                db.enqueue(out,delivery,"messenger",m["from"],dict(question=m["text"],message=i,
                           delivery=[delivery],message_from=m["from"]),target=target,rank=1)
            elif target=="strategist":
                wake(out,dict(message=m,delivery=delivery,urgent=bool(ctx.get("director") or ctx.get("urgent"))))
            elif (m["type"]=="question" or ctx.get("request") or ctx.get("contribute")
                  or m["type"] in board.ESCALATION_TYPES):
                db.enqueue(out,delivery,"turn",m["from"],dict(question=m["text"],message=i,
                           delivery=[delivery],message_from=m["from"]),target=target,
                           parent={"id":ctx.get("execution"),"line":ctx["line"]} if ctx.get("line") else None,
                           rank=0 if ctx.get("director") else 1 if ctx.get("request") else 3)
        cursor=i
    if cursor!=state["cursor"]:
        db.write(out,"sitting",dict(state,cursor=cursor))
    return messages


def resume(out,cfg,rows,messages):
    jobs={r["id"]:r for r in rows}
    children={r["id"]:r for r in sp.requests(out)}
    waiting={}
    for row in rows:
        if row["state"]=="child":
            child=children.get(row["child"])
            if child and child["state"] in sp.WAITING:
                continue
            row.update(state="done",finished=time.time(),result={k:(child or {}).get(k)
                       for k in ("state","report","error","reason","theorem","step")})
            db.save(out,row)
            import hybrid_engine
            hybrid_engine.journal(out,row)
            wake(out,dict(child=row["result"]))
        if row["state"]!="waiting":
            continue
        pending=[jobs.get(i,{}) for i in row.get("pending",[])]
        if any(r and r["state"] not in db.FINAL for r in pending):
            continue
        responses=[r.get("result","Execution unavailable") for r in pending]
        answers=[]
        blocked=[]
        for i in row.get("wait",[]):
            original=next((m for m in messages if m["id"]==i),{})
            if db.read(out,"cancelled/"+str(i)) or not original:
                answers.append(dict(id=i,reason="Cancelled or missing"))
                continue
            for recipient in original["to"]:
                if recipient=="network":
                    recipient=db.read(out,"forward/"+str(i)).get("to",recipient)
                if recipient=="human":
                    continue
                reply=next((m for m in messages if m.get("reply_to")==i and
                           (m["from"]==recipient or board.base_handle(m["from"])==recipient)
                           and not m["context"].get("progress")),None)
                ref=receipt(i,recipient)
                target=next((r for r in rows if ref in r["data"].get("delivery",[])),None)
                if reply:
                    answers.append(reply)
                elif target and target["state"] in db.FINAL:
                    answers.append(dict(id=i,recipient=recipient,reason="The turn ended without an answer."))
                elif recipient not in ("orchestrator","seminar","subagent"):
                    blocked.append(i)
        if blocked and (row.get("match")!="any" or not answers):
            waiting[row["id"]]=(row,blocked)
            continue
        row.update(answers=responses+answers,wait=[],pending=[],state="ready",rank=1)
        db.save(out,row)
    # A cycle is blocking only if no alternative recipient can still reply.
    graph={k:{t["id"] for t in rows if t["data"].get("message") in ids and t["state"] not in db.FINAL}
           for k,(_,ids) in waiting.items()}
    change=True
    while change:
        change=False
        for k,edges in list(graph.items()):
            if not edges or not edges.issubset(graph):
                del graph[k]
                change=True
    for k in graph:
        row=waiting[k][0]
        row.update(state="ready",wait=[],answers=[dict(blocked_chain=list(graph))])
        db.save(out,row)
    if graph:
        wake(out,dict(blocked_chain=list(graph)))


def awaitable(out,name,messages):
    if name=="human":
        return any(m["type"]=="question" and "human" in m["to"] and m["context"].get("decision")
                   and not any(a["from"]=="human" and a.get("reply_to")==m["id"] for a in messages)
                   for m in messages) or any(r["state"]=="approval" for r in db.rows(out))
    if name=="provider":
        return bool(db.read(out,"unavailable"))
    if re.fullmatch("M[0-9]+",name):
        return any(m["id"]==int(name[1:]) and m["type"]=="question" and "human" not in m["to"] for m in messages)
    if re.fullmatch("I[a-f0-9]{24}",name):
        return db.job(out,name).get("state") in {"ready","running","waiting","child","approval"}
    return False


def ready(out,cfg,messages,running):
    jobs=db.current_jobs(out,cfg)
    state=db.read(out,"sitting")
    wait=state.get("waiting")
    hybrid=state.get("mode","hybrid")=="hybrid"
    events=[r for r in db.rows(out,"wake") if not r.get("delivered")] if hybrid else []
    urgent=any(e["event"].get("urgent") for e in events)
    matched=(not wait or urgent or not awaitable(out,wait,messages)
             or wait and wait.startswith("M") and any(m.get("reply_to")==int(wait[1:]) for m in messages))
    if hybrid and (not state["serial"] or matched and (events or wait)):
        if sitting(out,"Opening sitting" if not state["serial"] else "Programme update",events=[r["event"] for r in events],
                   delivery=[e["event"]["delivery"] for e in events if "delivery" in e["event"]]):
            for event in events:
                db.write(out,"wake/"+db.key(event["event"]),dict(event,delivered=True))
            jobs=db.current_jobs(out,cfg)
    current=[r for r in jobs if r["state"] not in db.FINAL and r["state"]!="parked"]
    if hybrid and not any(r["rank"]<4 for r in current) and matched:
        sitting(out,"Opening sitting" if not state["serial"] else "idle")
        jobs=db.current_jobs(out,cfg)
    active=[r for r in jobs if r["id"] in running]
    used={r["target"] for r in active if r["target"]}
    active_lines={r["line"] for r in active}
    reserved={"pipeline","submit","seminar"}
    busy={r["kind"] for r in active}
    holds=set()
    for request in db.rows(out,"human_waits"):
        if not request.get("active"):
            continue
        if not db.profile(out,cfg).get("available") or any(m.get("reply_to")==request["message"] and
                m["from"]=="human" and not m["context"].get("progress") for m in messages):
            db.write(out,"human_waits/"+str(request["message"]),dict(request,active=False))
        else:
            holds.add(request["execution"])
    candidates=[r for r in jobs if r["state"]=="ready" and r["id"] not in running and r["id"] not in holds]
    last={r["line"]:r.get("served",0) for r in sorted(jobs,key=lambda j:j.get("served",0))}
    def order(r):
        rank=r["rank"]
        if rank==1 and not any(r["id"] in caller.get("pending",[]) or
             r["data"].get("message") in caller.get("wait",[]) for caller in current if caller["state"]=="waiting"):
            rank=3
        if 1 < rank < 4 and time.time()-max(r["created"],r.get("served",0))>=60:
            rank=1
        r["dispatch_rank"]=rank
        return rank,r["line"] in active_lines,last.get(r["line"],0),r["created"]
    candidates.sort(key=order)
    for row in candidates:
        if row["rank"]==4 and any(r["rank"]<4 and r["state"]=="ready" and r["id"] not in running for r in jobs):
            continue
        target=row["target"]
        if row["kind"]=="turn" and row["data"].get("forwarded") and target=="strategist" and not hybrid:
            continue
        if target and target in used or row["kind"] in reserved and busy & reserved:
            continue
        if target:
            used.add(target)
        busy.add(row["kind"])
        yield row

"""Shared execution for Hybrid, Tight and Loose. A model turn produces commands, never trusted state."""
import asyncio
import json
import os
from pathlib import Path
import time

import agent_runner
import board
import family_chair
import hitl
import hybrid_actions as actions
import hybrid_chair as chair
import hybrid_commands as commands
import hybrid_dispatch as dispatch
import hybrid_evidence as evidence
import hybrid_store as db
import knowledge
import research_network as network
import network_mail
import private_review
import proof_writeup
import prompt_text
import research
import research_projects as projects
import safe_stop
import seminar
import settings
import strategies
import subprojects as sp


def number(out):
    state=db.read(out,"sitting")
    state["number"]+=1
    db.write(out,"sitting",state)
    return state["number"]


def journal(out,row,**extra):
    data=row["data"]
    private=row["kind"] in commands.PRIVATE
    result=None if private else row.get("result")
    if row["kind"] in ("turn","investigation") and isinstance(result,list):
        result=[r.get("action") for r in result if isinstance(r,dict)]
    db.write(out,str(row["number"]),dict(number=row["number"],sitting=row.get("sitting"),
        action=row["kind"],agent=row["target"] or row["actor"],execution=row["id"],
        question=None if private else data.get("question"),
        reason=row["kind"] if private else data.get("why") or data.get("question") or row["kind"],
        result=result,done=row["state"] in db.FINAL,**extra))


def launch_child(out,cfg,row):
    if not sp.research_enabled(out,cfg):
        raise ValueError("Research subprojects are disabled.")
    data=row["data"]
    if data.get("prerequisites"):
        import lemma_bank
        if any(lemma_bank.get(out,item["id"])!=item for item in data["prerequisites"]):
            raise ValueError("A prerequisite changed. Please reassess the question.")
    if row["kind"]=="prove":
        data=dict(data,question=data.get("statement"), context=data.get("sketch") or data.get("why") or "Independent proof",
                  mode="tight",success="Verified proof of this statement")
    child=projects.propose(out,row["actor"],dict(data,_origin=row["id"]))
    rid=child["id"]
    family_chair.authority(out)
    with sp.lock(out):
        child=next(c for c in sp.requests(out) if c["id"]==rid)
        if child.get("execution")==row["id"]:
            return rid
        if child["state"]!="proposed":
            raise ValueError("This objective already has a project. See projects for its status.")
        slot="i"+rid
        reason=data.get("why") or data["question"]
        child.update(independent=knowledge.independent(out) or bool(data.get("independent")),panel=data.get("panel","0"),execution=row["id"],slot=slot,branch=slot,mode=data["mode"],
                     state="queued",launch_requested=time.time(),approved=bool(row.get("approved")),
                     justification={"reduction":reason},reason=reason)
        child["history"].append(dict(source=row["id"],op="activate",mode=data["mode"],reason=reason,ts=time.time()))
        packet=dict(objective=data["question"],context=data["context"],success=data["success"],
                    discussion=data.get("history",[]),prerequisites=data.get("prerequisites",[]),
                    invited=data.get("invited",[]),source=row["id"],parent=sp.read(Path(out,"problem.tex")),
                    checkpoints=projects.checkpoints(out,3),evidence=knowledge.recent(out,4))
        if child["independent"]:
            packet={k:packet[k] for k in ("objective","context","success")}
        Path(out,"subprojects",rid+".md").write_text(json.dumps(packet,ensure_ascii=False,indent=2),"utf8")
        sp.save(out,child)
    invited=[v for v in data.get("invited",[]) if v!="human" or db.profile(out,cfg).get("available")]
    if invited:
        board.post(out,row["actor"],"Can you contribute to "+child["step"]+"? "+child["theorem"],
                   to=invited,type="question",parse_mentions=False,
                   context=dict(request=True,chair_dispatch=row["id"]+"/invite"))
    dispatch.post(out,row["actor"],"Opened "+child["step"]+" · "+child["theorem"],row["id"])
    return rid


async def turn(out,cfg,tracker,row):
    import qed_tool
    dispatch.seat(out,row)
    data=row["data"]
    seq=len(row.get("conversation",[]))
    source=row["id"]+"/"+str(seq)
    for ref in data.get("delivery",[]):
        dispatch.advance(out,ref,"delivered")
    db.save(out,row)
    filename="turns/"+db.key(source)
    cached=db.read(out,filename)
    if not cached:
        await safe_stop.checkpoint()
        await asyncio.to_thread(qed_tool.init_db,out,settings.harness_mode(cfg))
        answer=await ask(out,cfg,tracker,row["role"],f"turn_{row['target']}_{row['number']}",
                         commands.prompt(out,cfg,row),data.get("question") or row.get("watch") or row["kind"],
                         row=row,address=row["target"],assignment=row["kind"])
        cached=dict(text=answer or "")
        db.write(out,filename,cached)
    plain,blocks=commands.extract(cached["text"])
    if db.read(out,"closure").get("state")=="closing":
        actions.page(out,row,dict(closeout=cached["text"]),source)
        row.update(state="done",result=cached["text"])
        return
    if not blocks:
        plain,blocks=commands.legacy(cached["text"],row["role"])
    responses=[]
    follow=False
    for i,block in enumerate(blocks):
        rid=source+"/"+str(i)
        token="effects/"+db.key(rid)
        record=db.read(out,token)
        if not record:
            try:
                verb,parsed=commands.parse(block)
                if verb=="sql" and db.read(out,token+"-pending"):
                    raise ValueError("Uncertain SQL receipt after interruption. Check the database before repeating.")
                if verb=="sql":
                    db.write(out,token+"-pending",dict(started=True))
                value,again=await actions.execute(out,cfg,row,verb,parsed,rid)
                record=dict(result=value,follow=again,action=verb)
            except (ValueError,TypeError,IndexError) as e:
                record=dict(error=str(e),follow=True)
            record["continuation"]={k:row[k] for k in ("wait","match","pending","pause","end","continuation","yield") if k in row}
            db.write(out,token,record)
        row.update(record["continuation"])
        responses.append({k:v for k,v in record.items() if k!="continuation"})
        follow |= record["follow"]
    row.setdefault("conversation",[]).append(dict(answer=cached["text"],effects=responses))
    row["result"]=plain or responses
    if row.get("pending") or row.get("wait"):
        row.pop("end",None)
        row["state"]="waiting"
        return
    if "end" in row and row["end"]:
        name=row["end"]
        if dispatch.awaitable(out,name,board.read_all(out)):
            db.write(out,"sitting",dict(db.read(out,"sitting"),waiting=name))
        else:
            responses.append(dict(error="Name an event with an available source, or pause."))
            row.pop("end")
            follow=True
    if "end" in row and not row["end"] and not any(r["id"]!=row["id"] and
               r["state"] not in db.FINAL|{"parked"} and r["rank"]<4 for r in db.rows(out)):
        responses.append(dict(error="Nothing scheduled. Start work, await a real event or pause with reasons."))
        row.pop("end")
        follow=True
    if row["role"]=="strategist" and not blocks:
        responses.append(dict(error="A sitting requires a qed action fence."))
        follow=True
    if not any("error" in r for r in responses):
        row["errors"]=0
    # A progress acknowledgement cannot silently settle a question.
    message=data.get("message")
    if message:
        sent=[m for m in board.read_all(out) if m["from"]==row["target"] and m.get("reply_to")==message]
        if sent and all(m["context"].get("progress") for m in sent):
            responses.append(dict(awaiting="A final answer, clarification or decline is still due."))
            follow=True
    if any(r.get("active") and r["execution"]==row["id"] for r in db.rows(out,"human_waits")):
        follow=True
    if row.get("yield")=="park":
        row["state"]="ready"
        return
    if follow and not row.get("pause"):
        row.update(state="ready",answers=responses)
        if any("error" in r for r in responses):
            row["errors"]=row.get("errors",0)+1
            if row["errors"]>=3:
                row.update(state="failed",result="Repeated unreadable command. "+str(responses[-1]))
                if row["role"]=="strategist":
                    row["pause"]=row["result"]
        return
    if row.get("watch"):
        evidence.publish(out,row,plain)
    elif row["role"]!="strategist" and plain:
        i=data.get("message")
        if i:
            replies=[m for m in board.read_all(out) if m["from"]==row["target"] and m["reply_to"]==i
                     and not m["context"].get("progress")]
            if not replies:
                board.post(out,row["target"],plain,to=[data["message_from"]],type="answer",
                           reply_to=i,parse_mentions=False,context=dict(chair_dispatch=source))
        else:
            dispatch.post(out,row["target"],plain,source,research=True)
        actions.page(out,row,dict(report=plain),source)
    for ref in data.get("delivery",[]):
        r=db.read(out,ref)
        if r and r["state"] not in ("answered","cancelled"):
            replied=any(m.get("reply_to")==r["message"] and m["from"]==row["target"]
                        and not m["context"].get("progress") for m in board.read_all(out))
            db.write(out,ref,dict(r,state="answered" if replied else "acknowledged"))
    row["state"]="done"


async def perform(out,cfg,tracker,prompts,opts,row,pipeline):
    kind,d,n=row["kind"],row["data"],row["number"]
    if kind in ("tight","loose"):
        import qed_mailbox
        token=qed_mailbox.LEADER.set((out,cfg,row))
        try:
            proof=await pipeline()
        finally:
            qed_mailbox.LEADER.reset(token)
        if hitl.active_gate(out) or strategies.paused(out):
            row.update(state="pipeline_wait",result="Awaiting a pipeline decision.")
        elif proof and proof.strip():
            if sp.read(Path(out,"proof.md"))!=proof.strip():
                raise ValueError("The verified manuscript differs from the saved proof.")
            row.update(state="done",verified=proof,result="Independent verification passed.")
        else:
            row.update(state="done",result="Stopped without a verified proof.")
        return
    if kind=="messenger":
        return await network_mail.respond(out,cfg,tracker,row)
    if kind=="reading":
        import strategist_panel
        dispatch.seat(out,row)
        seat=d["seat"]
        lens,perspective=strategist_panel.lenses_for_count(d["packet"]["count"])[seat-1]
        result=await private_review.ask(out,cfg,tracker,"idea"+str(seat),
            prompt_text.load("shared/planning#independent"),dict(d["packet"],independent=True,
            lens=lens,perspective=perspective))
        dispatch.post(out,row["target"],json.dumps(result,ensure_ascii=False),row["id"],research=True)
        row.update(state="done",result=result)
        return
    if kind in ("turn","investigation"):
        return await turn(out,cfg,tracker,row)
    if kind in ("project","prove"):
        row.update(child=launch_child(out,cfg,row),state="child")
        return
    if kind=="pipeline":
        import pipeline_advice
        with pipeline_advice.handoff(out,dict(number=n,text=d.get("question") or d.get("body",""),
                                              reason=d.get("why",""))):
            verified=await pipeline()
        if hitl.active_gate(out) or strategies.paused(out):
            row.update(state="pipeline_wait")
            return
        if verified and sp.read(Path(out,"proof.md"))==verified.strip():
            row["verified"]=verified
        result="Tight returned. See the current plan and proof records."
    elif kind=="submit":
        passed,result=await chair.verify(out,cfg,tracker,prompts,opts,d["proof"],db.folder(out),n)
        if passed and any(not (item:=evidence.bank.get(out,ref)) or evidence.revision(item)!=stamp
                          for ref,stamp in d.get("support",{}).items()):
            raise ValueError("A cited dependency changed during review.")
        if passed:
            row["verified"]=d["proof"]
    elif kind=="report":
        if not projects.is_research_child(out) or not d.get("evidence"):
            raise ValueError("Only a child can return a report with evidence.")
        projects.report(out,d.get("claim") or d["body"],d.get("why") or d["body"],
                        conditions=d.get("conditions"),evidence=d["evidence"])
        result="Reported to parent."
    elif kind in commands.PRIVATE:
        result=await private(out,cfg,tracker,n,kind,d)
    elif kind=="seminar":
        spec={}
        peers=d.get("with",[])
        speakers=[p for p in peers if p.lstrip("@")!="human"]
        if speakers:
            spec["agents"]=speakers
        plan=research.session_plan(out,cfg,row["id"],request=spec)
        if len(speakers)<len(peers) and db.profile(out,cfg).get("available"):
            invitation=board.post(out,row["actor"],"Seminar · "+d["agenda"]+
                "\nReply here to share a short presentation, question or Coffee contribution.",
                type="question",to=["human"],parse_mentions=False,
                context=dict(request=True,seminar=True,chair_dispatch=row["id"]+"/human"))
            plan=dict(plan,human_thread=invitation["id"])
        result=await research.hold_seminar(out,cfg,tracker,d["agenda"],plan,row["id"])
    else:
        raise ValueError("Unknown execution kind "+kind)
    row.update(result=result,state="done")


async def private(out,cfg,tracker,n,kind,d):
    """A private check, queued by a final fence or requested live through the mailbox."""
    if kind=="verify":
        if d.get("args") and d["args"][0].startswith("R"):
            if not settings.bank(cfg)["enabled"] or not settings.bank(cfg)["independent_verify"]:
                raise ValueError("Independent review is disabled.")
            rid=d["args"][0]
            arg=next((a for a in network.graph(out)["arguments"] if a["id"]==rid and a["current"]),None)
            if not arg:
                raise ValueError("Unknown or stale implication.")
            verdict,reason=await private_review.check_claim(out,cfg,tracker,arg["statement"],arg["proof"],{})
            review=dict(verdict=verdict,reason=reason,id=rid)
            db.write(out,"argument-checks/"+db.key(rid),review)
            return review
        return await evidence.verify(out,cfg,tracker,d)
    if kind=="adversarial":
        if not settings.research(cfg,out)["adversarial"]:
            raise ValueError("Adversarial review disabled.")
        return await private_review.challenge(dict(working_dir=out,config=cfg,tracker=tracker),d)
    if kind=="strategize" and d.get("independent"):
        return await chair.independent(out,cfg,tracker,n,d.get("seat",1))
    if kind in ("strategize","decompose"):
        return await private_review.plan(out,cfg,tracker,kind,d)
    if not d.get("question"):
        raise ValueError("Supply question: and context:.")
    role="literature_survey"
    return await ask(out,cfg,tracker,role,f"turn_literature_survey_{n}",
                     commands.assemble(role,d["question"],d,prompt_text.load("hybrid/questions#sources")),d["question"])


async def run_one(out,cfg,tracker,prompts,opts,pipeline,row):
    import family_capacity
    writer=network.writer(out,row)
    if writer is False:
        row.update(state="ready",reason="Colleague active elsewhere")
        db.save(out,row)
        await safe_stop.delay(.5)
        return row
    lane=family_capacity.CHANNEL.set(network_mail.lane(row))
    priority=family_capacity.PRIORITY.set((row.pop("dispatch_rank",row["rank"]),row["line"]))
    try:
        await safe_stop.checkpoint()
        try:
            await perform(out,cfg,tracker,prompts,opts,row,pipeline)
        except ValueError as exc:
            if row["kind"] in ("tight","loose") or row["kind"]=="turn" and row["target"]=="strategist":
                raise
            row.update(state="failed",result=str(exc))
    finally:
        if writer:
            writer.close()
        family_capacity.CHANNEL.reset(lane)
        family_capacity.PRIORITY.reset(priority)
        current=db.job(out,row["id"])
        if current.get("data",{}).get("direction"):
            row["data"]["direction"]=current["data"]["direction"]
        for k in ("yield","interventions","hold","rank"):
            if k in current:
                row[k]=current[k]
        if row.pop("yield",None)=="park" and row["state"] not in db.FINAL:
            row.update(before_park=row["state"],state="parked")
        if row["state"] in db.FINAL:
            row["finished"]=time.time()
            if row["kind"] not in commands.PRIVATE|{"turn","tight","loose","messenger"}:
                dispatch.wake(out,dict(execution=row["id"],result=row.get("result")))
        row["served"]=time.time()
        db.save(out,row)
        journal(out,row,verified=row.get("verified",""))
    return row


async def close(out,cfg,tracker,row):
    proof=row["verified"]
    if row["kind"]=="submit":
        receipt=db.read(out,"verification-"+str(row["number"]))
        reports=receipt.get("reports",{})
        if (not receipt.get("passed") or receipt.get("proof")!=proof or
                not {"structural","detailed"}.issubset(reports) or not all(map(chair.accepted,reports.values()))):
            raise ValueError("Missing or inconsistent independent verification receipt.")
    elif row["kind"] not in ("pipeline","tight","loose") or sp.read(Path(out,"proof.md"))!=proof.strip():
        raise ValueError("Missing verified manuscript.")
    closure=db.read(out,"closure")
    if closure.get("state")=="complete":
        return proof
    db.write(out,"closure",dict(state="closing",execution=row["id"]))
    Path(out,"proof.md").write_text(proof,"utf8")
    dispatch.post(out,"orchestrator","Proof accepted. Research is closing. Preserve unfinished discoveries.",
                  "accepted/"+row["id"])
    for item in db.rows(out):
        if item["state"] not in db.FINAL:
            item.update(state="withdrawn",reason="Original goal verified")
            db.save(out,item)
            if item.get("number"):
                journal(out,item)
    report_path=Path(out,"research","final-report.md")
    if not report_path.exists():
        await safe_stop.checkpoint()
        report=await ask(out,cfg,tracker,"teacher","turn_teacher_closeout",
            commands.assemble("teacher",prompt_text.load("hybrid/watch#close"),
                dict(proof=proof,account=db.read(out if knowledge.independent(out) else db.root(out),"account"),recent=knowledge.recent(out,12),
                     outstanding=[r["data"] for r in db.rows(out) if r["state"]=="withdrawn"]),
                "Research report in Markdown."),
            "Consolidating final research report")
        if not report:
            raise ValueError("Empty final Teacher report. Continue to retry closeout.")
        report_path.write_text(report,"utf8")
    db.write(out,"closure",dict(state="complete",execution=row["id"],report=report_path.name))
    return proof


async def supervise(out,cfg,tracker,prompts,opts,pipeline):
    dispatch.initialize(out,cfg)
    active={}
    accepted=next((r for r in db.rows(out) if r.get("verified")),None)
    if accepted and network.acceptance(out) in ("Acceptance under review","Acceptance withdrawn"):
        raise ValueError("An accepted prerequisite changed. Reassess support before relying on this proof.")
    if accepted:
        return await close(out,cfg,tracker,accepted)
    mode=settings.research_mode(cfg)
    network.opening(out,cfg)
    if mode!="hybrid":
        jobs=db.current_jobs(out,cfg)
        leader=next((r for r in jobs if r["kind"]==mode and r["state"] not in db.FINAL),None)
        if leader is None:
            # The selected driver is already authorized. Its own stage gates still apply.
            count=sum(r["kind"]==mode for r in jobs)
            leader=db.enqueue(out,f"leader/{mode}/{count}",mode,"human",
                    dict(question=sp.read(Path(out,"problem.tex"))),
                    target="key_prover" if mode=="loose" else "",rank=0)
        if leader["state"]=="pipeline_wait":
            if hitl.active_gate(out) or strategies.paused(out):
                return None
            db.save(out,dict(leader,state="ready"))
    last_scan=0
    try:
        while True:
            await safe_stop.checkpoint()
            for jid,t in list(active.items()):
                if t.done():
                    del active[jid]
                    r=t.result()
                    if r.get("verified"):
                        db.write(out,"closure",dict(state="closing",execution=jid))
                        if active:
                            await asyncio.gather(*active.values(),return_exceptions=True)
                        return await close(out,cfg,tracker,r)
                    if r["kind"] in ("tight","loose"):
                        # A native pause or unsuccessful search hands control back to Continue.
                        # Do not open an idle Orchestrator sitting or repeat the search.
                        return None
                    if r.get("pause"):
                        research._stop(out,r["pause"],dict(action="pause",reason=r["pause"]))
            db.reconcile_gates(out,cfg)
            messages=dispatch.route(out,cfg)
            rows=db.current_jobs(out,cfg)
            for r in rows:
                if r["state"]=="pipeline_wait" and not hitl.active_gate(out) and not strategies.paused(out):
                    db.save(out,dict(r,state="ready"))
            dispatch.resume(out,cfg,rows,messages)
            if time.monotonic()-last_scan>=3 or not active:
                network.notify(out,messages)
                evidence.scan(out,cfg)
                last_scan=time.monotonic()
            evidence.batch(out,flush=not active)
            limit=settings.parallel(cfg)["max_concurrent_agents"]
            # The driver coordinates many calls, with no provider slot between them.
            # Allow queued replies to compete at the real family semaphore even at limit=1.
            lanes={network_mail.lane(r) for r in rows if r["id"] in active}
            ordinary=sum(not network_mail.lane(r) and r["kind"] not in ("tight","loose")
                         for r in rows if r["id"] in active)
            for candidate in dispatch.ready(out,cfg,messages,active):
                driver=candidate["kind"] in ("tight","loose")
                channel=network_mail.lane(candidate)
                if channel and channel in lanes:
                    continue
                if not driver and not channel and ordinary>=limit:
                    continue
                row=db.claim(out,candidate["id"],cfg)
                if not row:
                    continue
                if not row.get("number"):
                    row.update(number=number(out),sitting=db.read(out,"sitting")["serial"] if mode=="hybrid" else None)
                db.save(out,row)
                journal(out,row)
                if channel:
                    lanes.add(channel)
                elif not driver:
                    ordinary+=1
                row["dispatch_rank"]=3 if driver else candidate.get("dispatch_rank",row["rank"])
                active[row["id"]]=asyncio.create_task(run_one(out,cfg,tracker,prompts,opts,pipeline,row))
            if active:
                await asyncio.wait(active.values(),timeout=.5,return_when=asyncio.FIRST_COMPLETED)
            else:
                await safe_stop.delay(.75)
    finally:
        if active:
            await asyncio.gather(*active.values(),return_exceptions=True)


async def ask(out,cfg,tracker,role,call_name,prompt,task,*,row=None,**activity):
    """Every engine agent call. A turn also gets its live mailbox; other calls run in one shot."""
    params=dict(agent_role_cfg=seminar.model(cfg,role),config=cfg,working_dir=out,prompt=prompt,
                tracker=tracker,call_name=call_name,instructions=None)
    with agent_runner.activity(handle=role,mode=settings.research_mode(cfg),task=task,**activity):
        if row:
            import qed_mailbox
            return await qed_mailbox.call(out,cfg,row,params,agent_runner.current())
        return await agent_runner.current()(**params)


def accepted_before_upgrade(out,folder,n,row):
    if row.get("action")=="submit":
        check=sp.read_object(folder/f"verification-{n}.json")
        if (check.get("proof")!=row["verified"] or not proof_writeup.parse_verdict(check.get("report"))
                or not all(map(chair.accepted,(check.get("reports") or {}).values()))):
            raise ValueError("The independent verification record is missing or inconsistent.")
        Path(out,"proof.md").write_text(row["verified"],"utf8")
    elif row.get("action")!="pipeline" or sp.read(Path(out,"proof.md"))!=row["verified"].strip():
        raise ValueError("Missing verified Tight proof.")
    return row["verified"]


async def run(out,cfg,tracker,prompts,opts,survey,pipeline):
    import decomposition_prover as dp
    family_chair.authority(out)
    folder=db.folder(out)
    folder.mkdir(parents=True,exist_ok=True)
    # One-shot upgrade of a run from before the engine: its accepted proof still ends the run,
    # and an unfinished action is retired; the Orchestrator asks again if it still matters.
    if not db.read(out,"sitting"):
        for file in sorted(folder.glob("[0-9]*.json")):
            if not file.stem.isdigit():
                continue
            value=sp.read_object(file)
            if value.get("verified"):
                return accepted_before_upgrade(out,folder,file.stem,value)
            if value and not value.get("done"):
                sp.write(file,dict(value,done=True,result="Retired on upgrade to the Hybrid engine."))
    # Native stages already ledger their own calls. Wrap only the institutional turns.
    runner=agent_runner.current()
    if settings.research_mode(cfg)=="hybrid":
        runner=dp.with_ledger(runner,out)
    with agent_runner.use(runner):
        for attempt in range(2):
            try:
                db.write(out,"health",dict(started=time.time(),attempt=attempt+1))
                return await supervise(out,cfg,tracker,prompts,opts,pipeline)
            except Exception as error:
                import model_runner
                if isinstance(error,model_runner.UsageLimitError):
                    raise
                db.write(out,"health",dict(failed=time.time(),error=str(error),attempt=attempt+1))
                if attempt or not isinstance(error,OSError):
                    safe_stop.crash_stop(error)
                    research._stop(out,"Research dispatcher stopped safely: "+str(error))

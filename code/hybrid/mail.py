"""Restricted translation of natural language to existing reads or one direct recipient."""
import json
import shlex
from shared import agent_runner
from shared import board
from hybrid import commands, events
from store import jobs as db
from store import jobs as dispatch
from shared import prompt_text
from shared import provider_sessions
from hybrid import opening as network
from shared import model_runner
from shared import roles
from shared import settings
from store import tracks as track_store


lane = db.lane


async def respond(out,cfg,tracker,row):
    from shared import dialogue
    from hybrid import actions as hybrid_actions, method_watch
    data=row["data"]
    i=data["message"]
    sender=data["message_from"]
    path="translations/"+db.key(row["id"])
    cached=db.read(out,path)
    if not cached:
        request=dict(question=data["question"],claims={k:c["text"] for k,c in network.graph(out)["claims"].items()},
                     recipients=sorted(set(dialogue.eligible(cfg,out)) | set(method_watch.seats(cfg)) |
                     {r["address"] for r in db.rows(out,"roster") if method_watch.allowed(cfg,r["address"])}))
        if db.read(out,"sitting").get("mode","hybrid")=="hybrid":
            request["recipients"] = sorted(set(map(board.hybrid_handle, request["recipients"])))
        message=next(m for m in board.read_all(out) if m["id"]==i)
        if message.get("reply_to"):
            thread=commands.lookup(out,cfg,sender,"board",["thread",str(message["reply_to"])])
            request["thread"]=[m["text"] for m in thread if m["from"] in (sender,"network") and m["id"]<i]
        with provider_sessions.restricted(out,"network",isolated=True) as scratch, agent_runner.activity(
                handle="network",mode="messenger",task=data["question"]):
            reply=await agent_runner.current()(agent_role_cfg=dict(roles.model(cfg,"messenger"),tools=[],permission_mode="plan"),
                prompt=json.dumps(request,ensure_ascii=False),config=cfg,working_dir=scratch,tracker=tracker,
                instructions=prompt_text.load("hybrid/messenger"),call_name="private_messenger_"+row["id"])
        cached=dict(reply=reply if isinstance(reply,str) else "")
        db.write(out,path,cached)
    try:
        obj=json.loads(cached["reply"].strip().removeprefix("```json").removesuffix("```"))
        if not isinstance(obj,dict):
            raise ValueError("Expected a routing decision.")
        if "forward" in obj:
            name=obj["forward"]
            if not isinstance(name,str):
                raise ValueError("Expected one colleague.")
            addresses=hybrid_actions.targets(out,cfg,[name])
            if len(addresses)!=1 or addresses[0] in ("network","human",sender):
                raise ValueError("Choose one other researcher.")
            dest=addresses[0]
            if dest=="strategist" and db.read(out,"sitting").get("mode")!="hybrid":
                raise ValueError("This project has no Hybrid Attention Allocator.")
            ident=dispatch.receipt(i,dest)
            db.write(out,"forward/"+str(i),dict(to=dest))
            if not db.read(out,ident):
                db.write(out,ident,dict(message=i,target=dest,state="pending"))
            original=next(m for m in board.read_all(out) if m["id"]==i)
            if dest=="strategist" and db.read(out,"sitting").get("mode")=="hybrid":
                dispatch.wake(out,dict(message=original,delivery=ident,forwarded=True))
            else:
                db.enqueue(out,ident,"turn",sender,dict(data,delivery=[ident],forwarded=True,
                    refs=original.get("refs",[])),target=dest,parent=row,rank=1)
            text="Forwarded to @"+board.public_handle(dest)
        elif "query" in obj:
            verb,d=commands.parse(str(obj["query"]))
            if verb in network.QUERIES:
                result=network.query(out,verb,d["args"],d.get("exploratory",False),d.get("all-active-succeed",False))
            elif (verb=="listen" and d["args"][:1] in (["reply"],["claim"],["finding"],["at"])
                  and not any(d.get(k) for k in ("wake","repeat","recruit","replaces","history"))):
                result=events.record(out,dict(target=sender),"listen",d,row["id"])
            else:
                raise ValueError("Only map queries and passive personal notices are available.")
            text=json.dumps(result,ensure_ascii=False,indent=2)+"\n\nEquivalent command · "+shlex.join(shlex.split(obj["query"].splitlines()[0]))
        else:
            text=str(obj.get("clarify") or "Which claim or colleague did you mean?")
    except (ValueError,TypeError,IndexError) as error:
        text="Please clarify the request. "+str(error)
    forwarded=bool(db.read(out,"forward/"+str(i)))
    board.post(out,"network",text,to=[sender],reply_to=i,type="answer",parse_mentions=False,
               context=dict(progress=forwarded,derived=True,chair_dispatch=row["id"]))
    dispatch.advance(out,dispatch.receipt(i,"network"),"acknowledged" if forwarded else "answered")
    row.update(state="done",result=text)


_SKIP_TRACK_CLASSIFY_ROLES = frozenset({"strategist", "synthesizer", "teacher", "methodologist", "immune", "network"})


async def classify_track(out, cfg, tracker, row) -> str:
    """When an investigation or worker turn has no explicit track tag, ask Messenger to classify it once."""
    if settings.research_mode(cfg) != "hybrid":
        return ""
    if row.get("kind") not in ("investigation", "turn") or row.get("watch"):
        return ""
    if row.get("role") in _SKIP_TRACK_CLASSIFY_ROLES or row.get("target") in _SKIP_TRACK_CLASSIFY_ROLES:
        return ""
    data = row.get("data") or {}
    if data.get("track") or data.get("track_classified") or data.get("sample") or data.get("opening_peer"):
        return str(data.get("track") or "")
    question = str(data.get("question") or "").strip()
    if not question:
        return ""
    live_tracks = [t for t in track_store.all_tracks(out) if t.get("phase") in ("probe", "deepen", "frozen")]
    if not live_tracks:
        return ""
    valid_ids = {t["id"] for t in live_tracks}
    cache_key = "translations/track-" + db.key(row["id"])
    cached = db.read(out, cache_key)
    if not cached:
        packet = dict(
            question=question[:1500],
            tracks=[
                dict(
                    id=t["id"],
                    title=t.get("title", ""),
                    target=str(t.get("target") or "")[:240],
                    plan=str(t.get("plan") or "")[:280],
                )
                for t in live_tracks
            ],
        )
        try:
            with provider_sessions.restricted(out, "network", isolated=True) as scratch, agent_runner.activity(
                handle="network", mode="messenger", task="Classify track for " + row["id"]
            ):
                reply = await agent_runner.current()(
                    agent_role_cfg=dict(roles.model(cfg, "messenger"), tools=[], permission_mode="plan"),
                    prompt=json.dumps(packet, ensure_ascii=False),
                    config=cfg,
                    working_dir=scratch,
                    tracker=tracker,
                    instructions=prompt_text.load("hybrid/messenger_track"),
                    call_name="private_messenger_track_" + row["id"],
                )
            cached = dict(reply=reply if isinstance(reply, str) else "")
            db.write(out, cache_key, cached)
        except model_runner.ModelRunnerError as exc:
            if isinstance(exc, model_runner.UsageLimitError) or exc.policy_refusal:
                raise
            cached = dict(reply="")
        except Exception:
            data["track_classified"] = True
            row["data"] = data
            db.save(out, row)
            return ""
    raw = str(cached.get("reply") or "").strip()
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    tid = ""
    try:
        obj = json.loads(raw)
        if isinstance(obj, dict) and obj.get("track"):
            cand = track_store.clean_tid(str(obj["track"]))
            if cand in valid_ids:
                tid = cand
    except (ValueError, TypeError):
        tid = ""
    if tid:
        data["track"] = tid
    data["track_classified"] = True
    row["data"] = data
    db.save(out, row)
    return tid

"""Project views over the Board, Bank and dispatcher. Only explicit actions write."""
from pathlib import Path
import time
from datetime import datetime
import board
import hybrid_store as db
import hybrid_evidence as evidence
import lemma_bank as bank
import settings
import subprojects as sp

QUERIES = {"network","what-if","without","affects","requires","gaps","alternatives","why","changed","compare"}
ACTIONS = {"withdraw","summon","listen","unlisten","community","practice","specialize","argument"}
PRESETS = {"key_prover","detail_prover","researcher","decomposer","single_prover","literature_survey"}
DESIGNATED = {"orchestrator","strategist","messenger","network","teacher","connector","extractor",
              "evidence_extractor","cartographer","methodologist"}


def migrate(out, apply=True):
    roster = db.rows(out, "roster")
    if not db.read(out,"network-version"):
        # Only recover addresses that actually spoke. A mention is not a person.
        seen={r["address"] for r in roster}
        for m in board.read_all(out):
            address=m["from"]
            role=board.base_handle(address)
            if role not in PRESETS or not board.address(address) or address in seen:
                continue
            seen.add(address)
            roster.append(dict(seat="legacy/"+address,address=address,role=role,created=0,
                               source="M"+str(m["id"]),historical=True))
    if apply:
        for r in roster:
            if not r.get("identity"):
                r["identity"] = db.key(Path(out).name, r["seat"])
                db.write(out, "roster/"+db.key(r["seat"]), r)
        if not db.read(out,"network-version"):
            db.write(out,"network-version",dict(schema=2,created=time.time()))
    return len(roster)


def opening(out, cfg):
    """Freeze all reading packets before scheduling. An existing run never gets a new panel."""
    state = db.read(out,"sitting")
    if state.get("mode") != "hybrid" or state.get("serial") or state.get("number") or db.read(out,"migration"):
        return
    spec = db.read(out,"opening")
    if not spec:
        child = sp.origin(out)
        count = settings.strategist_count(out,cfg)
        selection = db.read(out,"exposure").get("panel",0) if child else cfg.get("network",{}).get("opening",count)
        n = count if selection=="inherit" else min(count,max(0,int(selection)))
        attachments={}
        folder=Path(out,"human_help","brief_files")
        if n and not folder.is_symlink():
            for p in sorted(folder.glob("*")):
                if p.is_file() and not p.is_symlink():
                    try:
                        attachments[p.name]=p.read_text("utf8")
                    except (UnicodeError,OSError):
                        attachments[p.name]="[Unavailable in this reading. No conclusion about its contents.]"
        spec = dict(count=n, theorem=sp.read(Path(out,"problem.tex")), brief=board.brief(out),
                    attachments=attachments,readings=cfg.get("network",{}).get("readings",[]))
        if "evidence" in spec["readings"] or "history" in spec["readings"]:
            spec["facts"]=[r["statement"] for r in bank.load(str(out)) if r["status"]=="verified"]
        if "history" in spec["readings"]:
            spec["attempts"]=[m["text"] for m in board.read_all(out) if not m["context"].get("opening")]
        db.write(out,"opening",spec)
    for seat in range(1,spec["count"]+1):
        selections=spec.get("readings",[])
        exposure=selections[seat-1] if seat<=len(selections) else "original"
        packet={k:spec[k] for k in ("count","theorem","brief","attachments") if k in spec}
        if exposure in ("evidence","history"):
            packet["established"]=spec.get("facts",[])
        if exposure=="history":
            packet["prior_work"]=spec.get("attempts",[])
        db.enqueue(out,"opening/reader/"+str(seat),"reading","harness",
                   dict(seat=seat,exposure=exposure,packet=packet),target="strategist_"+str(seat))


def family_roster(out):
    import knowledge
    return [dict(r,project=p.name) for p in knowledge.visible(out) for r in db.rows(p,"roster")
            if r.get("identity")]


def recall(out, identity):
    """Attach a colleague to a second roster without copying their session or old authority."""
    prior=next((r for r in family_roster(out) if r["identity"]==identity),None)
    if not prior or prior["role"] not in PRESETS:
        raise ValueError("Expected a visible family researcher identity from who.")
    with db.lock(out):
        peers=db.rows(out,"roster")
        existing=next((r for r in peers if r.get("identity")==identity),None)
        if existing:
            return existing["address"]
        role=prior["role"]
        address=role+"_j"+str(int(identity[:14],16)+1)
        seat=role+"#"+str(1+sum(r["role"]==role for r in peers))
        db.write(out,"roster/"+db.key(seat),dict(address=address,seat=seat,identity=identity,
                 role=role,created=time.time(),specialty=prior.get("specialty",role),origin=prior["project"]))
        return address


def writer(out,row):
    import family_capacity
    if not row.get("target") or row["kind"] not in ("turn","investigation"):
        return None
    person=next((r for r in db.rows(out,"roster") if r["address"]==row["target"]),{})
    identity=person.get("identity") or row["data"].get("identity")
    if not identity:
        return None
    lock=family_capacity.reserve(db.root(out)/"research"/".writers"/db.key(identity),1)
    return lock if lock else False


def acceptance(out):
    closure=db.read(out,"closure")
    if closure.get("state")!="complete":
        return ""
    job=db.job(out,closure["execution"])
    support=job.get("data",{}).get("support",{})
    if db.read(out,"acceptance-review").get("execution")==closure["execution"]:
        return "Acceptance withdrawn"
    if not support:
        return "Accepted"
    for ref,stamp in support.items():
        item=bank.get(out,ref)
        if not item or evidence.revision(item)!=stamp or item.get("status")!="verified":
            return "Acceptance under review"
    return "Accepted"


def summon(out,cfg,row,d,source):
    import family_chair
    preset = next(iter(d["args"]),"researcher").lower()
    local = d.get("scope","")
    if preset in DESIGNATED and not local:
        raise ValueError("Designated role. Ask the incumbent or supply --scope with a local community ID.")
    if local and not any(x["id"]==local and x["kind"]=="community" for x in records(out)):
        raise ValueError("Unknown community. See network.")
    if not d.get("question") or (preset not in PRESETS|DESIGNATED and not d.get("specialty")):
        raise ValueError("Supply question: and a known preset or specialty:.")
    role = preset if preset in PRESETS else "researcher"
    identity = db.key(Path(out).name,source)
    address = role+"_j"+str(int(identity[:14],16)+1)
    data = dict(d,identity=identity,specialty=d.get("specialty") or preset)
    job = db.enqueue(out,source,"investigation",row["target"],data,parent=row,target=address,
                     gated=family_chair.human_review(out,cfg))
    return dict(id=job["id"],address=address,state=job["state"])


def records(out):
    return list({r["id"]:r for r in db.rows(out,"network")}.values())


def record(out,row,verb,d,source):
    actor = row["target"]
    key = db.key(source)
    with db.lock(out):
        prior = db.read(out,"network/"+key)
        if prior:
            return prior
        args = d["args"]
        entry = dict(id=key,revision=key,author=actor,kind=verb,created=time.time(),
                     text=d["body"],refs=d.get("refs",""),scope=d.get("scope",""))
        if verb=="listen":
            if not args or args[0] not in ("reply","claim","at","finding"):
                raise ValueError("Use listen reply M1, claim L1, finding WORDS or at ISO_DATE_WITH_ZONE.")
            target=" ".join(args[1:])
            if not target:
                raise ValueError("Specify a target.")
            if args[0]=="at":
                dt=datetime.fromisoformat(target)
                if dt.tzinfo is None:
                    raise ValueError("Include a time zone.")
                try:
                    entry["due"]=dt.timestamp()
                except (OSError,OverflowError) as e:
                    raise ValueError("Date out of range.") from e
            entry.update(trigger=args[0],target=target,active=True,repeat=bool(d.get("repeat")),
                         wake=bool(d.get("wake")),cursor=board.last_id(out))
        elif verb=="unlisten" or d.get("replaces"):
            ref = d.get("replaces") or next(iter(args),"")
            old = next((x for x in records(out) if x["revision"]==ref),None)
            if not old or old["author"]!=actor or old["kind"]!=("listen" if verb=="unlisten" else verb):
                raise ValueError("Expected your current revision.")
            if verb=="unlisten":
                entry=dict(old,active=False,created=time.time(),revision=key)
            entry.update(id=old["id"],previous=ref)
        elif not entry["text"]:
            raise ValueError("Supply a description.")
        db.write(out,"network/"+key,entry)
        return entry


def notify(out, messages):
    for sub in records(out):
        if sub["kind"]!="listen" or not sub["active"]:
            continue
        owner,trigger,target=sub["author"],sub["trigger"],sub["target"]
        if trigger=="at":
            events=[target] if time.time()>=sub["due"] else []
        elif trigger=="claim":
            item=bank.get(out,target)
            events=[target+"@"+evidence.revision(item)] if item else []
        else:
            events=["M"+str(m["id"]) for m in messages if m["from"]!=owner
                    and not m["context"].get("listener") and
                    ((trigger=="reply" and "M"+str(m.get("reply_to"))==target)
                     or (trigger=="finding" and m["context"].get("research") and
                         target.casefold() in m["text"].casefold()))]
        for event in events:
            token="listener/"+db.key(sub["revision"],event)
            if db.read(out,token):
                continue
            text=f"Listener {trigger} · {event} · "+sub["text"]
            board.post(out,"harness",text,to=[owner],type="question" if sub["wake"] else "info",
                       parse_mentions=False,context=dict(chair_dispatch=token,listener=True,request=sub["wake"]))
            db.write(out,token,dict(event=event))
            if not sub["repeat"]:
                with db.lock(out):
                    if any(x["revision"]==sub["revision"] for x in records(out)):
                        db.write(out,"network/"+db.key(token),dict(sub,active=False,matched=event,created=time.time()))
                break


def argument(out, row, d, source):
    ids = d["args"]
    items = [bank.get(out,i) for i in ids]
    if len(ids)<2 or not all(items) or not d.get("proof") or not d.get("conditions"):
        raise ValueError("argument L1 L2 ... Ltarget requires local IDs, conditions: and proof:.")
    if len(set(ids))!=len(ids):
        raise ValueError("Duplicate premise or self-reference.")
    entry=dict(id="R"+db.key(source),premises=ids[:-1],conclusion=ids[-1],
               revisions={i:evidence.revision(v) for i,v in zip(ids,items)},author=row["target"],
               conditions=d["conditions"],proof=d["proof"],confidence=d.get("confidence","unknown"))
    statement="Under "+entry["conditions"]+", the following premises jointly imply the conclusion.\n"
    entry["statement"]=statement+"\n".join(["Premise: "+v["statement"] for v in items[:-1]]+
                                            ["Conclusion: "+items[-1]["statement"]])
    path="arguments/"+entry["id"]
    if not db.read(out,path):
        db.write(out,path,dict(entry,created=time.time()))
    return entry["id"]


def graph(out):
    claims={r["id"]:dict(id=r["id"],text=r["statement"],status=r["status"],revision=evidence.revision(r),
                         depends=r.get("depends") or []) for r in bank.load(str(out))}
    edges=[]
    for r in db.rows(out,"arguments"):
        current=all(claims.get(k,{}).get("revision")==v for k,v in r["revisions"].items())
        review=db.read(out,"argument-checks/"+db.key(r["id"]))
        edges.append(dict(r,current=current,checked=current and review.get("verdict")=="VERIFIED",review=review))
    advisory=[]
    for file in sorted(Path(out,"research").glob("graph-*.json")):
        if file.is_symlink():
            continue
        doc=sp.read_object(file)
        for edge in doc.get("edges") or []:
            if not isinstance(edge,dict) or not all(isinstance(edge.get(k),str) for k in ("from","to","why","relation")):
                continue
            advisory.append(dict(edge,origin=file.stem,sources=doc.get("sources",[])))
    return dict(claims=claims,arguments=edges,links=advisory,revision=db.key(claims,edges,advisory))


def query(out, verb, args, exploratory=False, active=False):
    view=graph(out)
    if verb=="network":
        return dict(view,roster=db.rows(out,"roster"),records=records(out),
                    family=family_roster(out),revisions=db.rows(out,"network"),
                    history=db.rows(out,"versions"),acceptance=acceptance(out),
                    work=[dict(id=j["id"],state=j["state"],target=j["target"],question=j["data"].get("question"))
                          for j in db.rows(out) if j["kind"] in ("investigation","project","reading","prove")])
    claims=view["claims"]
    args=list(args)
    unmapped=[]
    if active:
        for j in db.rows(out):
            if j["kind"] in ("investigation","project","prove") and j["state"] not in db.FINAL:
                target=j["data"].get("objective")
                if target in claims:
                    args.append(target)
                else:
                    unmapped.append(j["id"])
    edges=view["arguments"]
    known=set(claims)|{r["id"] for r in edges}
    if set(args)-known:
        raise ValueError("Unknown references: "+", ".join(sorted(set(args)-known)))
    excluded=set(args) if verb=="without" else set()
    assume=set(args) if verb=="what-if" else set()
    conflicts=[i for i in assume if i not in claims or claims[i]["status"]=="refuted"]
    if conflicts:
        raise ValueError("Conflicting or invalid assumptions: "+", ".join(conflicts))
    known_conflicts=[e for e in view["links"] if e["relation"]=="contradicts" and {e["from"],e["to"]}<=assume]
    if known_conflicts:
        return dict(scenario=verb,revision=view["revision"],conflicts=known_conflicts,reachable=[],assumed=sorted(assume))
    support=set(assume)
    rules=[dict(id="bank/"+i,premises=c["depends"],conclusion=i,checked=True,current=True)
           for i,c in claims.items() if c["status"]=="verified"]+edges
    if exploratory:
        for edge in view["links"]:
            a,b=edge["from"],edge["to"]
            if a in claims and b in claims and edge["relation"] in ("sufficient","equivalent"):
                for x,y in ([(a,b),(b,a)] if edge["relation"]=="equivalent" else [(a,b)]):
                    rules.append(dict(id=db.key(edge,x),premises=[x],conclusion=y,checked=False,
                                      current=True,advisory=edge))
    reached=set()
    while True:
        before=len(support)
        for r in rules:
            c=r["conclusion"]
            if not r["current"] or r["id"] in excluded or c in excluded or claims[c]["status"]=="refuted":
                continue
            if r.get("review",{}).get("verdict")=="REFUTED":
                continue
            if r.get("conditions","none").strip().casefold()!="none" and not exploratory:
                continue
            if (r["checked"] or exploratory) and set(r["premises"])<=support:
                support.add(c)
                reached.add(r["id"])
        if len(support)==before:
            break
    focus=set(args)
    if verb in ("requires","affects","why","alternatives","compare"):
        while True:
            before=len(focus)
            for r in rules:
                if verb=="affects":
                    if focus.intersection(r["premises"]):
                        focus.add(r["conclusion"])
                elif r["conclusion"] in focus:
                    focus.update(r["premises"])
            if len(focus)==before:
                break
        rules=[r for r in rules if r["conclusion"] in focus]
    else:
        focus=set(claims)
    grounded=set()
    # Trace uncertain links transitively without losing an independent checked path.
    while True:
        before=len(grounded)
        for r in rules:
            if (r["id"] in reached and r["checked"] and
                    r.get("conditions","none").strip().casefold()=="none" and
                    set(r["premises"])<=grounded):
                grounded.add(r["conclusion"])
        if len(grounded)==before:
            break
    relevant=[e for e in view["links"] if {e["from"],e["to"]}&focus]
    return dict(links=relevant,conditional=sorted((support-grounded)&focus),revision=view["revision"],scenario=verb,exploratory=exploratory,assumed=sorted(assume),
                excluded=sorted(excluded),unmapped=unmapped,reachable=sorted(support&focus),
                gaps=sorted(focus-support),paths=[dict(r,used=r["id"] in reached,
                missing=sorted(set(r["premises"])-support)) for r in rules],
                history=db.rows(out,"versions") if verb=="changed" else [])

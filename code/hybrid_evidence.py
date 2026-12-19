"""Versioned mathematical records and incremental, source-bound watcher inputs."""
import json
from pathlib import Path
import re
import time

import board
import hybrid_store as db
import institution
import knowledge
import lemma_bank as bank
import private_review
import settings
import subprojects as sp


def revision(item):
    return db.key({k:item.get(k) for k in ("statement","status","source","depends","independent")})


def archive(out, entry):
    stamp = revision(entry)
    name = "versions/" + db.key(entry["id"],stamp)
    if not db.read(out,name):
        db.write(out,name,dict(entry, revision=stamp, created=time.time()))
    return stamp


def record_review(out, claim, proof, deps, verdict, reason, scope="claim"):
    # Reviewer scratch, routing metadata and private motivations stay out.
    data=dict(statement=claim,evidence=proof,dependencies=deps,scope=scope,verdict=verdict,reason=reason)
    name="verdicts/"+db.key(data)
    if not db.read(out,name):
        db.write(out,name,dict(data,created=time.time()))


def copy_record(out, source):
    """Import exact conditions and evidence, retaining provenance across corrections."""
    project,sep,lid=source.partition("/")
    other=next((p for p in knowledge.visible(out) if p.name==project),None)
    if not sep or not other or not re.fullmatch("L[0-9]+",lid):
        raise ValueError("Unknown family source.")
    item=bank.get(str(other),lid)
    if not item or item["status"]!="verified" or not item.get("independent"):
        raise ValueError("A family source needs verified evidence.")
    proof=item["independent"]["evidence"]
    prerequisites=item["independent"].get("dependencies",{})
    statement=item["statement"]
    if prerequisites:
        statement="Assuming "+json.dumps(prerequisites,ensure_ascii=False)+" — "+statement
    return other,item,dict(statement=statement,proof=proof)


def reconcile_copies(out):
    family={p.name:p for p in knowledge.visible(out)}
    for ref in db.rows(out,"copies"):
        if ref.get("stale"):
            continue
        project,lid=ref["source"].split("/",1)
        item=bank.get(str(family[project]),lid) if project in family else None
        if item and revision(item)==ref["revision"]:
            continue
        with bank._lock(out):
            entries=bank.load(out)
            for entry in entries:
                if entry["id"]==ref["local"] and revision(entry)==ref["local_revision"]:
                    entry.update(status="proposed",note="Source revision changed. Reassess before reuse.")
                    bank._demote_dependents(entries,entry["id"])
                    bank._save(out,entries)
                    break
        db.write(out,"copies/"+ref["key"],dict(ref,stale=True))


async def verify(out, cfg, tracker, data):
    if not settings.bank(cfg)["enabled"] or not settings.bank(cfg)["independent_verify"]:
        return {"error":"Independent verification is disabled."}
    if data.get("args"):
        source = data["args"][0]
        if "/" not in source:
            source = Path(out).name + "/" + source
        base, _, version = source.partition("@")
        if not base.startswith(Path(out).name+"/"):
            other,item,packet=copy_record(out,base)
            stamp=revision(item)
            if version and stamp!=version:
                raise ValueError("That family revision is stale.")
            prior=bank.load(out)
            answer=await verify(out,cfg,tracker,packet)
            local=answer.get("bank_id")
            if local and not any(v["id"]==local and v["status"]=="verified" for v in prior):
                k=db.key(local,base,stamp)
                db.write(out,"copies/"+k,dict(key=k,source=base,revision=stamp,
                        local=local,local_revision=answer["revision"]))
                reconcile_copies(out)
                if db.read(out,"copies/"+k).get("stale"):
                    return {"verdict":"UNRESOLVED","reason":"Family source changed during review."}
            return answer
        if version:
            entry = bank.get(out,base.split("/",1)[-1])
            if not entry or revision(entry) != version:
                return {"error":"That revision is no longer current."}
        return await institution.verify(out,cfg,tracker,base)
    claim, proof = data.get("statement"), data.get("proof")
    if not claim or not proof:
        raise ValueError("verify needs statement: and proof: or a Bank ID.")
    ids = [v.strip().upper() for v in data.get("depends","").split(",") if v.strip()]
    before = {d:bank.get(out,d) for d in ids}
    if any(not v or v["status"]!="verified" or v["kind"]=="failed_approach" for v in before.values()):
        raise ValueError("Every prerequisite must be a verified Bank result.")
    deps = {k:v["statement"] for k,v in before.items()}
    verdict, reason = await private_review.check_claim(out,cfg,tracker,claim,proof,deps)
    if any(before[k]!=bank.get(out,k) for k in ids):
        return {"verdict":"UNRESOLVED","reason":"Prerequisite changed during review."}
    item = bank.add(out,"detailed_verifier",claim,0,0,0,scope="general",depends=ids)
    if item["statement"] != claim or item.get("depends") != ids:
        return {"verdict":"UNRESOLVED","reason":"A similar record has different assumptions."}
    if item["status"] == "proposed":
        bank.independent_result(out,item,verdict,reason,proof,deps)
    elif verdict == "REFUTED" and item["status"] == "verified":
        with bank._lock(out):
            entries = bank.load(out)
            for old in entries:
                if old == item:
                    archive(out,old)
                    old.update(status="refuted",note=reason,independent=dict(evidence=proof,reason=reason,dependencies=deps))
                    bank._demote_dependents(entries,old["id"])
                    bank._save(out,entries)
                    break
    current = bank.get(out,item["id"])
    return dict(bank_id=item["id"], revision=archive(out,current), status=current["status"],
                verdict=verdict,reason=reason)


def publish(out, row, text):
    role = row.get("watch")
    if not text or text.strip().upper() == "PASS":
        return
    sources = row["data"].get("sources",[])
    record = dict(sources=sources, created=time.time(), statement=text, role=role,
                  author=row["target"], status="advisory", id=row["id"])
    if role == "cartographer":
        try:
            parsed = json.loads(text.removeprefix("```json").removesuffix("```").strip())
        except ValueError:
            parsed = {}
        if isinstance(parsed,dict) and isinstance(parsed.get("edges"),list):
            edges = [e for e in parsed["edges"] if isinstance(e,dict)
                     and all(isinstance(e.get(k),str) and e[k] for k in ("from","to","why"))
                     and e.get("confidence") in ("low","medium","high")
                     and e.get("relation") in ("requires","sufficient","equivalent","generalizes","weakens",
                                               "contradicts","alternative","suggests")]
            sp.write(knowledge.folder(out)/("graph-"+row["id"]+".json"),dict(edges=edges,sources=sources))
            record["signal"] = parsed.get("signal")
    if role=="teacher":
        record["signal"]=text.startswith("UPDATE")
        db.write(out,"account",record)
        sp.write(knowledge.folder(out)/("teacher-"+row["id"]+".json"),record)
    if role=="extractor":
        try:
            findings=json.loads(text.removeprefix("```json").removesuffix("```").strip())
        except ValueError:
            findings=[]
        saved=[]
        for finding in findings if isinstance(findings,list) else []:
            if not isinstance(finding,dict) or not all(isinstance(finding.get(k),str) and finding[k].strip()
                    for k in ("claim","conditions","evidence","source")) or finding["source"] not in sources:
                continue
            fields=("claim","conditions","evidence","question","scope","dependencies","next","why","category")
            note={k:finding[k].strip() for k in fields if isinstance(finding.get(k),str) and finding[k].strip()}
            if note.get("category") not in ("observation","technique","conjecture","negative_result","counterexample"):
                note["category"]="observation"
            identity=db.key(note["claim"],note["conditions"],note["evidence"],note.get("dependencies"))
            path=knowledge.folder(out)/("note-extracted-"+identity+".json")
            with db.lock(out):
                existing=sp.read_object(path)
                links=list(dict.fromkeys([*existing.get("sources",[]),finding["source"]]))
                sp.write(path,dict(existing or note,sources=links,actor="extractor",status="provisional",
                                   revision=identity))
            saved.append(path.stem)
        if saved:
            record["records"]=saved
        else:
            sp.write(knowledge.folder(out)/("note-"+row["id"]+".json"),dict(claim=text,sources=sources,
                     category="observation",actor="extractor",status="provisional"))
    db.write(out,"insights/"+row["id"],record)


def watch(out, cfg, event, material, targets):
    """Dedup by event revision and recipient even across dispatcher restarts."""
    for role in targets:
        if role=="connector" and not settings.parallel(cfg)["lightbulb"]:
            continue
        target_root = db.root(out) if not knowledge.independent(out) and role in ("connector","teacher") else Path(out)
        if target_root != Path(out).resolve() and not db.read(target_root,"sitting"):
            target_root = Path(out)
        source = Path(out).name + "/" + event
        ident = "signals/" + db.key(source,role)
        if not db.read(target_root,ident):
            db.write(target_root,ident,dict(id=ident,source=source,target=role,
                       created=time.time(),material=material))


def batch(out, flush=False):
    pending = {}
    for s in db.rows(out,"signals"):
        if not s.get("issued"):
            pending.setdefault(s["target"],[]).append(s)
    for role, inputs in pending.items():
        if not flush and time.time() < min(inputs[0]["created"]+60,inputs[-1]["created"]+5):
            continue
        for i in range(0,len(inputs),40):
            group = inputs[i:i+40]
            sources = [s["source"] for s in group]
            data = dict(sources=sources, evidence=[s["material"] for s in group],position=i+1,total=len(inputs))
            watch_role = "strategy" if role.startswith("strategist_") else role
            data["watch"] = watch_role
            row = db.enqueue(out,"watch/"+db.key(role,sources),"turn","orchestrator",data,target=role)
            for item in group:
                db.write(out,item["id"],dict(item,issued=row["id"]))
    return bool(pending)


def scan(out, cfg):
    reconcile_copies(out)
    panel = ["strategist_"+str(n+1) for n in range(settings.strategist_count(out,cfg))]
    for v in db.rows(out,"insights"):
        if v.get("routed"):
            continue
        targets = {"extractor":["cartographer","connector","teacher"],
                   "cartographer":["teacher"] + (panel if v.get("signal") else []),
                   "teacher":panel if v.get("signal") else []}.get(v["role"],[])
        if v.get("signal"):
            import hybrid_dispatch
            hybrid_dispatch.wake(out,dict(update=v["id"],source=v["role"],change=v["statement"]))
        if targets:
            watch(out,cfg,v["id"],v,targets)
        db.write(out,"insights/"+v["id"],dict(v,routed=True))
    for item in bank.load(out):
        name = "tracked/" + db.key(item["id"])
        stamp = archive(out,item)
        previous = db.read(out,name)
        if previous.get("revision")==stamp:
            continue
        if item["status"]=="refuted" or previous.get("status")=="verified":
            pattern=re.compile(r"(?<!\w)"+re.escape(item["id"])+r"(?!\w)")
            affected={r["target"] for r in db.rows(out) if r["state"] not in db.FINAL and r["target"] and
                      pattern.search(json.dumps(r["data"],ensure_ascii=False))}
            board.post(str(out),"orchestrator",f"Changed prerequisite {item['id']} · {item['status']} · {stamp}\n"
                       +json.dumps(item,ensure_ascii=False),
                       to=["strategist",*sorted(affected)],parse_mentions=False,
                       context=dict(urgent=True,chair_dispatch="change-"+stamp))
            account = db.read(out if knowledge.independent(out) else db.root(out),"account")
            if account:
                db.write(out if knowledge.independent(out) else db.root(out),"account",dict(account,stale=True))
        watch(out,cfg,item["id"]+"@"+stamp,item,["teacher","connector","cartographer"]+
              (panel if item["status"]=="refuted" else []))
        db.write(out,name,dict(revision=stamp,status=item["status"]))

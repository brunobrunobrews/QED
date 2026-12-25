"""Translate researcher turns into replayable effects. Model output is never a journal row."""
import asyncio
import json
import random
import re
import time
from pathlib import Path

from shared import agent_workspace
from shared import board
from shared import dialogue
from hybrid import method_watch
from shared import family_chair
from hybrid import commands as cmd
from store import jobs as dispatch
from store import assumptions
from store import immune as immune_store
from store import jobs as db
from store import petri as petri_store
from store import questions as question_queue
from store import tracks as track_store
from shared import knowledge
from shared import method_observations
from hybrid import opening as network
from hybrid import events as _events
from shared import settings
from shared import subprojects as sp



def targets(out,cfg,names, *, broadcast=True):
    roster = db.rows(out,"roster")
    known = {r["seat"]:r["address"] for r in roster}
    allowed = set(dialogue.eligible(cfg,out)) | {"human","network"}
    hybrid = settings.research_mode(cfg) == "hybrid"
    addresses = []
    for name in names:
        requested = name.lstrip("@")
        found = board.resolve_handles([known.get(requested,name)])
        if not found:
            raise ValueError(f"{name} is not an address; who lists them. The first line takes only addresses and the message "
                             "goes on the lines below. To answer a message, use reply M12.")
        for handle in found:
            if hybrid:
                handle = board.hybrid_handle(handle)
            if handle == "all":
                addresses.extend(r["address"] for r in roster if not r.get("historical") and method_watch.allowed(cfg,r["address"]))
            elif board.base_handle(handle) not in allowed or not method_watch.allowed(cfg,handle):
                raise ValueError(f"Unavailable colleague {name}.")
            else:
                active = [r["address"] for r in roster if r["role"]==handle and not r.get("historical") and method_watch.allowed(cfg,r["address"])]
                addresses.extend((active or [handle]) if broadcast else [handle])
    return list(dict.fromkeys(board.hybrid_handle(a) if hybrid else a for a in addresses))


def mid(token):
    if not re.fullmatch(r"#?[MT]?\d+",token):
        raise ValueError(f"{token} is not a message ID. Give only IDs such as M94 on this line and any reason on the lines below.")
    return int(token.lstrip("#MT"))


def page(out,row,data,source):
    name = "pages/"+db.key(source)
    if not db.read(out,name):
        db.write(out,name,dict(id=source,seat=row["seat"],address=row["target"],
                                data=data,revision=db.key(data),created=time.time()))


def control(out,row,verb,jid,reason):
    root = Path(out).resolve()
    if "/" in jid:
        name, jid = jid.split("/",1)
        family = list(knowledge.visible(out))
        if row["role"]!="strategist" or family[0]!=root:
            raise ValueError("Only the family Attention Allocator can coordinate other projects.")
        root = next((p for p in family if p.name==name),None)
        if root is None:
            raise ValueError("Project is not linked.")
    with db.lock(root):
        target = db.job(root,jid)
        if not target:
            raise ValueError(f"No work has the ID {jid}. status lists what is under way.")
        if target["state"] in db.FINAL:
            raise ValueError(f"{jid} has already ended ({target['state']}), so there is nothing to {verb}.")
        chair = row["role"]=="strategist"
        if not chair and (target.get("seat")!=row["seat"] or target.get("hold") or verb not in ("park","resume")):
            raise ValueError("This action requires the Attention Allocator.")
        if target.get("hold")=="family" and db.root(root)!=Path(out).resolve():
            raise ValueError("The Family Attention Allocator has parked this work.")
        if verb=="resume":
            if target["state"]!="parked":
                raise ValueError("Work is not parked.")
            target.update(state=target.pop("before_park","ready"),hold=False)
        elif verb=="park":
            if target["state"]=="running":
                target["yield"]="park"
            elif target["state"]!="parked":
                target.update(before_park=target["state"],state="parked")
            target["hold"]="family" if chair and root!=Path(out).resolve() else chair
        elif verb=="prioritize":
            target["rank"]=2
        elif verb=="checkpoint":
            if target["state"]=="running":
                target["yield"]="yield"
        elif verb=="redirect":
            target["data"]["direction"]=reason
        target.setdefault("interventions",[]).append(dict(by=row["target"],action=verb,reason=reason,time=time.time()))
        db.save(root,target)
    return dict(id=jid,state=target["state"],action=verb)


def conversation(out,cfg,row,verb,d,source):
    args, text, sender = d["args"],d["body"],row["target"]
    msgs = {m["id"]:m for m in board.read_all(out)}
    if verb in ("wait","cancel"):
        if verb=="wait":
            args = [s for s in args if re.fullmatch(r"(?:#[MT]?|M)?\d+[.,;:]?",s)]  # "wait on reply M94" names M94.
        ids = [mid(s.rstrip(".,;:")) for s in args]
        if not ids or any(i not in msgs for i in ids):
            raise ValueError(f"Name the question you asked, for example {verb} M94. To follow running work instead, use listen settled current.")
        if any(msgs[i]["from"]!=sender for i in ids):
            raise ValueError(f"You can only {verb} a question you sent. To hear about a colleague's exchange, use listen reply M94.")
        if verb=="wait":
            if any(msgs[i]["type"]!="question" or not msgs[i]["to"] for i in ids):
                raise ValueError("Wait on addressed questions only.")
            row.update(wait=ids,match="any" if d.get("any") else "all")
        else:
            for i in ids:
                db.write(out,"cancelled/"+str(i),dict(by=sender,only_wait=bool(d.get("wait-only"))))
                if not d.get("wait-only"):
                    for addr in msgs[i]["to"]:
                        ref=dispatch.receipt(i,addr)
                        dispatch.advance(out,ref,"cancelled")
                        with db.lock(out):
                            target=db.job(out,"I"+db.key(ref))
                            if target and target["state"]=="ready" and not target.get("started"):
                                db.save(out,dict(target,state="cancelled",result="Request withdrawn"))
                    board.post(out,sender,"Request withdrawn.",to=msgs[i]["to"],reply_to=i,
                               parse_mentions=False,context=dict(chair_dispatch=source+str(i),withdrawn=True))
        return ids
    reply = None
    to = []
    if verb=="reply":
        reply = mid(args[0]) if args else None
        if reply not in msgs:
            raise ValueError("Expected reply M…")
        to = [msgs[reply]["from"]]
        if d.get("public"):
            if msgs[reply]["to"]:
                raise ValueError("A public reply needs a public discussion.")
            to=[]
    elif verb=="thread":
        if args[:1] in (["close"],["reopen"]):
            reply = mid(args[1]) if len(args)>1 else None
            if reply not in msgs or msgs[reply]["from"]!=sender:
                raise ValueError("Only the opener can change this thread.")
            text = args[0] + "\n" + text
        elif args[:1]==["open"] and args[1:]==["discussion"]:
            to = targets(out,cfg,d.get("with") or [])
        else:
            raise ValueError("Use thread open discussion, thread close M…, or thread reopen M….")
    else:
        if verb=="invite" and len(args)==1 and args[0].startswith("family/") and text:
            args=[network.recall(out,args[0][7:])]
        to = targets(out,cfg,args)
    if not text:
        raise ValueError("Write the message on the lines below the command.")
    if verb not in ("post","thread","reply") and not to:
        raise ValueError("Supply an address.")
    request = verb in ("ask","invite") or (verb=="thread" and not reply and bool(to))
    if request:
        from shared import provider_sessions
        sealed_refs = [addr for addr in to if provider_sessions.independent(addr)]
        if sealed_refs:
            raise ValueError(
                "Blind Referees are sealed and have no Board context. "
                "Use verify (with statement: and proof:) or submit instead of ask."
            )
    if "network" in to and (len(to)!=1 or verb!="ask"):
        raise ValueError("Use ask @network for a single Messenger request.")
    if to and verb!="reply" and not set(to)-{sender}:
        raise ValueError("That address is you. Choose a colleague, or use submit to send a complete proof to the Blind Referee.")
    if d.get("wait") and not request:
        raise ValueError("Only a question can wait for an answer.")
    decision=verb=="ask" and d.get("decision")
    if decision and not family_chair.human_review(out,cfg):
        raise ValueError("Auto cannot wait on a director decision. Record a proposal or pursue eligible work.")
    if decision and (to!=["human"] or row["role"]!="strategist"):
        raise ValueError("Only an Attention Allocator can ask the director for a decision.")
    if request and not decision and "human" in to and not db.profile(out,cfg).get("available"):
        raise ValueError("The human is unavailable for research.")
    if request and d.get("wait") and "human" in to:
        raise ValueError("A human invitation is optional. Send it without --wait.")
    if not reply and d.get("thread"):
        reply = mid(d["thread"])
        if reply not in msgs:
            raise ValueError("Unknown thread.")
    m = board.post(out,sender,text,to=to,reply_to=reply,parse_mentions=False,
        type="question" if request else "answer" if verb=="reply" else "escalation" if verb in ("escalate","cannot-follow") else "info",
        refs=d.get("refs","").split(","),context=dict(chair_dispatch=source,request=request and not decision,decision=bool(decision),
        progress=bool(d.get("progress")),derived=row.get("watch"),verb=verb,
        line=row["line"],execution=row["id"],track=(row.get("data") or {}).get("track"),
        **({"thread":args[1]} if verb=="thread" and args[0]=="open" else {})))
    if verb=="reply":
        acknowledge(out,row,reply)
        if not d.get("progress"):
            dispatch.advance(out,dispatch.receipt(reply,sender),"answered",reply=m["id"])
    if d.get("wait"):
        row.setdefault("wait",[]).append(m["id"])
    return "M"+str(m["id"])


def acknowledge(out,row,i):
    dispatch.advance(out,dispatch.receipt(i,row["target"]),"acknowledged")
    for r in row.get("data",{}).get("delivery",[]):
        if db.read(out,r).get("message")==i:
            dispatch.advance(out,r,"acknowledged")


def _leading_reason(d) -> str:
    """Extract a concise reason from why:, or leading prose before structured fields, or full body."""
    if d.get("why"):
        return str(d["why"]).strip()
    body = str(d.get("body") or "").strip()
    if not body:
        return ""
    m = cmd.FIELDS.search(body)
    return body[: m.start()].strip() if m else body


def _resolve_track(out, row, d) -> str:
    """Resolve explicit --track / track: or auto-inherit from parent investigation unless marked fresh."""
    explicit = d.get("track")
    if explicit is not None and str(explicit).strip():
        raw = str(explicit).strip().lower()
        if raw in ("fresh", "new", "none", "unassigned"):
            return ""
        tid = track_store.clean_tid(explicit)
        if not tid or not track_store.get(out, tid):
            raise ValueError(f"Unknown track {explicit}. Use tracks to list active tracks or track: fresh.")
        return tid
    data = row.get("data") or {}
    inherited = track_store.clean_tid(data.get("track"))
    if inherited:
        return inherited
    sample = data.get("sample") or []
    choices = row.get("choices") or {}
    sample_tracks = {
        track_store.clean_tid(item.get("track"))
        for item in sample
        if isinstance(item, dict)
        and track_store.clean_tid(item.get("track"))
        and (not choices or choices.get(item.get("key")) in ("take", "open", "resolved"))
    }
    return next(iter(sample_tracks)) if len(sample_tracks) == 1 else ""


def _doubt_target(out, cfg, row, tid, reason, refs):
    """A false target ends a route, so the counterexample faces the same blind Referee as a lemma."""
    actor, role, visit = row["target"], row["role"], row["id"]
    if not settings.bank(cfg)["independent_verify"]:
        return dict(track_store.doubt_target(out, actor, role, tid, reason, refs, visit=visit),
                    advisory="Recorded as a claim. Nobody can confirm it here, so the track stays open.")
    source = "refutation/" + db.key(tid.upper(), track_store.get(out, tid).get("target"), track_store.norm(reason))
    track = track_store.doubt_target(out, actor, role, tid, reason, refs, "I" + db.key(source), visit)
    doubt = track["target_doubts"][-1]
    cited = " ".join(r for r in doubt["refs"] if r not in doubt["note"])
    db.enqueue(
        out,
        source,
        "verify",
        actor,
        dict(statement="The following statement is false.\n" + doubt["target"],
             proof=doubt["note"] + ("\n\nCited: " + cited if cited else "")),
        rank=1,
    )
    return dict(track, advisory="A blind Referee will check this. The track stays open until the counterexample is confirmed.")


def _challenge(out, cfg, row, lid, witness, check=""):
    """A counterexample to an assumed statement. Whoever found it certifies nothing: a blind Referee reads it."""
    if not settings.bank(cfg)["independent_verify"]:
        raise ValueError("No Referee can check a counterexample here. Post it to the colleagues who rely on the statement.")
    claim = immune_store.challenge(out, row["target"], lid, witness)
    job = db.enqueue(out, "challenge/" + db.key(claim["id"], track_store.norm(witness)), "verify", row["target"],
                     dict(args=[claim["id"]], statement=claim["statement"], counterexample=witness.strip(), **({"check": check} if check else {})), rank=1)
    return dict(target=claim["id"], execution=job["id"],
                advisory="A blind Referee will check this. The statement stays assumed until the counterexample is confirmed.")


def _for_statement(out, cfg, d, lid=""):
    """`start project L7` gives an assumed statement a subproject of its own. Its exact wording comes from the Bank."""
    from shared import lemma_bank
    asked = str(d.get("question") or d.get("statement") or "").strip()
    if not lid and (named := re.match(r"(L\d+)[.:]?(?:\n|$)", asked)):
        lid, asked = named[1], asked[named.end():].strip()
    if not lid:
        lid = next((c["id"] for c in lemma_bank.load(out) if assumptions.is_open(c) and sp.canonical(c["statement"]) == sp.canonical(asked)), "")
        if not lid:
            return
        asked = ""
    entry = lemma_bank.get(out, lid.rstrip(".:"))
    if not assumptions.is_open(entry):
        raise ValueError(f"{lid} is not an open assumed statement. Record it first with assume --track T1, or give question: for another problem.")
    before = assumptions.subproject(out, entry["statement"])
    if before or entry["id"] in assumptions.in_hand(db.rows(out)):
        raise ValueError(f"{entry['id']} already has a subproject. " + (assumptions.bud_note(before) or "It is about to start."))
    if not assumptions.can_bud(out, cfg):
        raise ValueError("No subproject can start from here. Work on the statement inside this project.")
    if "statement" not in d:
        d.setdefault("mode", "hybrid")
        d.update(question=entry["statement"], context="\n\n".join(filter(None, [d.get("context"), asked])) or entry.get("why") or "The work rests on it.")
        d.setdefault("success", "A proof of exactly this statement, or a counterexample to it.")
    d["settles"] = entry["id"]


def _execute_track(out, cfg, row, d, source):
    args = d["args"]
    actor = row["target"]
    role = row["role"]
    if not args:
        raise ValueError("Use track open, track plan, track bridge, track target, track verdict, track close, or track assign.")
    sub = args[0].lower()
    if sub == "open":
        from shared import provider_sessions

        if role in provider_sessions.INDEPENDENT:
            raise ValueError("Isolated reviewers cannot open research tracks.")
        return track_store.open_track(
            out,
            actor,
            title=d.get("title", ""),
            target=d.get("target", ""),
            leverage=d.get("leverage", ""),
            bridge=d.get("bridge", ""),
            kill_condition=d.get("kill", ""),
            plan=d.get("plan", ""),
            exploratory=bool(d.get("exploratory")),
            cfg=cfg,
            source=source,
        )
    if sub == "plan":
        if len(args) != 2:
            raise ValueError("Use track plan T1 with the plan on the lines below.")
        contract = {key: d[key] for key in ("target", "bridge", "leverage", "kill") if key in d}
        if contract and not d.get("plan"):
            raise ValueError("Include plan: with the new contract fields.")
        track = track_store.update_plan(out, actor, role, args[1], d.get("plan") or d.get("body", ""),
                                        new_step=bool(d.get("new-step")), why=d.get("why", ""), **contract)
        kept = track_store.fuller_plan(track, track_store.all_tracks(out))
        return dict(track, advisory=kept["note"]) if kept else track
    if sub == "bridge":
        if len(args) < 2:
            raise ValueError("Use track bridge T1 <untested|plausible|verified|refuted> [REF...] or supply bridge:.")
        tid = args[1]
        status = args[2] if len(args) >= 3 and args[2].lower() in track_store.BRIDGE_STATUSES else ""
        ref_start = 3 if status else 2
        refs = list(args[ref_start:]) + ([d["refs"]] if d.get("refs") else [])
        current = track_store.get(out, tid) or {}
        proved = current and track_store.bridge_proof(current)
        if proved and track_store.norm(d.get("bridge")) in ("", current["bridge"]):
            if status.lower() == "refuted":
                raise ValueError(f"A blind Referee confirmed this bridge in {proved}. Name what contradicts it: verify {proved} --against L#.")
            return dict(current, advisory=f"A blind Referee has already confirmed this bridge in {proved}.")
        claimed = status.lower() == "verified" and settings.bank(cfg)["enabled"] and settings.bank(cfg)["independent_verify"]
        res = track_store.update_bridge(
            out,
            actor,
            role,
            tid,
            claimed=bool(claimed),
            status=status,
            refs=refs,
            bridge_text=d.get("bridge", ""),
            reason=_leading_reason(d),
        )
        if status.lower() == "refuted":
            immune_store.record_refutation(out, res["id"], kind="track_bridge", summary=res.get("bridge_note") or "", actor=actor)
        return dict(res, advisory="Plausible for now. A blind Referee checks whether the theorem follows from the target.") if claimed else res
    if sub == "target":
        if len(args) < 2:
            raise ValueError("Use track target T1 refuted [REF...] with reason, or supply target:/leverage: to repair.")
        tid = args[1]
        is_refuted = len(args) >= 3 and args[2].lower() == "refuted"
        ref_start = 3 if is_refuted else 2
        refs = list(args[ref_start:]) + ([d["refs"]] if d.get("refs") else [])
        if is_refuted:
            return _doubt_target(out, cfg, row, tid, _leading_reason(d), refs)
        if d["body"] and not (d.get("target") or d.get("leverage")):
            raise ValueError(f"Say which you mean. For a new target, write it after target: on the next line. "
                             f"If the target is false, use track target {tid} refuted with the counterexample below.")
        return track_store.update_target(
            out,
            actor,
            role,
            tid,
            target_text=d.get("target", ""),
            leverage_text=d.get("leverage", ""),
            refs=refs,
            reason=_leading_reason(d),
        )
    if sub == "close":
        if len(args) != 4 or args[2].lower() != "duplicate":
            raise ValueError("Use track close T4 duplicate T3 with the reason on the next line. "
                             "The Attention Allocator ends other tracks with track verdict T4 retire.")
        closed = track_store.merge(out, actor, role, args[1], args[3], _leading_reason(d))
        from store import questions as question_queue

        for q in question_queue.all_questions(out):
            if track_store.clean_tid(q.get("track")) == closed["id"] and q["status"] in ("open", "reopened"):
                question_queue.assign_track(out, actor, role, q["id"], closed["superseded_by"])
        return closed
    if sub == "verdict":
        if len(args) < 3:
            raise ValueError("Use track verdict T1 <promote|refine|pivot|retire> [REF...] followed by reason.")
        tid, action = args[1], args[2]
        refs = list(args[3:]) + ([d["refs"]] if d.get("refs") else [])
        return track_store.verdict(
            out,
            actor,
            role,
            tid,
            action,
            reason=_leading_reason(d),
            refs=refs,
            cfg=cfg,
            new_title=d.get("title", ""),
            new_target=d.get("target", ""),
            new_leverage=d.get("leverage", ""),
            new_bridge=d.get("bridge", ""),
            new_kill=d.get("kill", ""),
        )
    if sub == "assign":
        if len(args) != 3:
            raise ValueError("Use track assign Q5 T1 (or track assign Q5 none).")
        from hybrid import initiative
        question, track = args[1:]
        if re.fullmatch(r"T[1-9]\d*", question, re.I) and not re.fullmatch(r"T[1-9]\d*", track, re.I):
            question, track = track, question  # Either order says the same thing.
        if question.startswith("@"):
            raise ValueError(f"track assign puts a question on a track: track assign Q5 {track}. To ask a colleague to work on it, "
                             f"use start investigation --track {track} --with {question}.")
        return initiative.assign_track(out, actor, role, question, track)
    raise ValueError("Unknown track subcommand. Use open, plan, bridge, target, verdict, close, or assign.")


def _execute_antibody(out, cfg, row, d, source):
    """Execute Adaptive Immune System & APC actions: present, opsonize, remember, pass."""
    from shared import provider_sessions

    actor, role = row["target"], row["role"]
    if role in provider_sessions.INDEPENDENT:
        raise ValueError("Isolated referees cannot mutate immune state.")
    args = d.get("args") or []
    if not args:
        raise ValueError("Use antibody present <T#|L#> <A#>, antibody opsonize <T#|L#>, antibody challenge <L#>, antibody remember, or antibody pass <T#|L#>.")
    sub = args[0].lower()
    if sub == "present":
        if len(args) < 3:
            raise ValueError("Use antibody present <T#|L#> <A#> followed by why:.")
        return immune_store.present(out, actor, args[1], args[2], why=d.get("why") or d.get("body") or "", needs=d.get("needs") or "")
    if sub == "opsonize":
        if len(args) < 2:
            raise ValueError("Use antibody opsonize <T#|L#> [--mature] with epitope: and witness:.")
        return immune_store.opsonize(
            out,
            actor,
            args[1],
            epitope=d.get("epitope") or d.get("body") or "",
            severity=d.get("severity") or "partial",
            witness=d.get("witness") or d.get("evidence") or "",
            mature=bool(d.get("mature")),
        )
    if sub == "challenge":
        return _challenge(out, cfg, row, args[1] if len(args) > 1 else "", d.get("witness") or d.get("evidence") or d.get("body") or "", d.get("check") or "")
    if sub == "remember":
        ab = immune_store.remember(
            out,
            actor,
            epitope=d.get("epitope") or "",
            keywords=d.get("keywords") or "",
            source_ref=d.get("source") or (args[1] if len(args) >= 2 else ""),
            witness=d.get("witness") or d.get("evidence") or d.get("body") or "",
            assay_path=d.get("assay") or "",
            visit=row["id"],
        )
        assay_code = d.get("code") or petri_store.load_assay_file(out, d.get("assay") or "")
        if assay_code:
            try:
                spec = petri_store.add(
                    out,
                    actor,
                    title=ab.get("epitope") or f"Assay for {ab['id']}",
                    code=assay_code,
                    source=ab["id"],
                    summary=ab.get("witness") or "",
                )
                ab = dict(ab, petri=spec["id"])
            except ValueError:
                pass
        return ab
    if sub == "pass":
        if len(args) < 2:
            raise ValueError("Use antibody pass <T#|L#> with attempted:, why: (survived_probe|non_attackable), and reopen_if:.")
        return immune_store.record_pass(
            out,
            actor,
            args[1],
            attempted=d.get("attempted") or "",
            why=d.get("why") or "",
            reopen_if=d.get("reopen_if") or "",
            moved=d.get("moved") or "",
        )
    raise ValueError("Unknown antibody subcommand. Use present, opsonize, challenge, remember, or pass.")


async def execute(out,cfg,row,verb,d,source):
    args, body, actor = d["args"],d["body"],row["target"]
    if verb=="anomaly-stop":
        if row["role"] not in ("strategist","methodologist") or board.base_handle(actor)!=row["role"]:
            raise ValueError("Only the Attention Allocator and Methodologist can request an anomaly stop.")
        if args or not body:
            raise ValueError("Put the anomaly, evidence and risk on lines below anomaly-stop.")
        from shared import safe_stop
        safe_stop.anomaly(out,actor,body,source)
        return dict(anomaly_stop=True),False
    if db.read(out,"sitting").get("mode","hybrid")!="hybrid" and verb in db.CONTROL|{"pipeline"}:
        raise ValueError("The selected pipeline or lead prover controls this project. Send advice on the Board.")
    if row["role"]=="strategist" and verb=="verify" and not row.get("guided"):
        raise ValueError("Explorers verify individual lemmas. Use submit for a complete proof or start investigation.")
    if row["role"]=="immune" and verb=="verify" and not d.get("against"):
        raise ValueError("Self-tolerance: @immune falsifies and opsonizes; only Blind Referees certify verified lemmas. For a counterexample to an assumed statement use antibody challenge L7.")
    curator = verb=="verify" and row.get("watch") in ("synthesizer","teacher")
    if curator:
        from hybrid import review
        if not d.get("against"):
            raise ValueError("Explorers verify lemmas. Use verify L5 --against L9 for two verified results that conflict.")
        ids=review.disputed(d)
        if db.read(out,review.conflict(out,ids)[1]):
            raise ValueError(f"Referees have already reread {ids[0]} beside {ids[1]}, and neither has changed since.")
        if any(j["kind"]=="verify" and j["state"] not in db.FINAL and j["data"].get("against")
               and set(review.disputed(j["data"]))==set(ids) for j in db.rows(out)):
            raise ValueError(f"Referees are already rereading {ids[0]} beside {ids[1]}.")
    if verb=="connect":
        return _events.connect(out,row,d),False
    if verb=="track":
        return _execute_track(out, cfg, row, d, source), False
    if verb=="state":
        if row["role"] not in ("synthesizer","teacher"):
            raise ValueError("Only the Field Synthesizer rewrites the account. Record yours with finding or note.")
        return question_queue.write_summary(out, body, seen_at=float(row.get("started") or time.time())), False
    if verb=="antibody":
        return _execute_antibody(out, cfg, row, d, source), False
    if verb=="petri" and args[:1]==["add"]:
        if row.get("role") == "methodologist":
            raise ValueError("The Methodologist can inspect specimens but cannot deposit them.")
        from shared import provider_sessions
        if row["role"] in provider_sessions.INDEPENDENT:
            raise ValueError("Isolated referees cannot add Petri Dish specimens.")
        code_text = d.get("code") or petri_store.load_assay_file(out, d.get("assay") or "")
        return petri_store.add(
            out,
            actor,
            title=d.get("title") or d.get("epitope") or "Counterexample specimen",
            code=code_text,
            source=d.get("source") or "",
            summary=d.get("witness") or d.get("evidence") or d.get("body") or "",
            track=_resolve_track(out, row, d),
        ), False
    if verb=="propose":
        if not d.get("question"):
            raise ValueError("propose requires question: (and optionally why:, depends:, track:).")
        deps = [x.strip().upper() for x in str(d.get("depends") or "").split(",") if x.strip()]
        tid = _resolve_track(out, row, d)
        entry = question_queue.add(out, actor, d["question"], why=d.get("why",""), depends=deps,
                                   conditions=d.get("conditions",""), evidence_text=d.get("evidence",""),
                                   source=source, track=tid)
        return dict(id=entry["id"], key=entry["key"], status=entry["status"], track=entry.get("track","")), False
    if verb == "submit":
        if row["role"] not in cmd.SUBMITTERS and not row["role"].startswith("strategist_"):
            raise ValueError("Only Explorers or the Attention Allocator can submit a complete proof.")
        if any(r["kind"] == "submit" and r["state"] not in db.FINAL and r["origin"] != source for r in db.rows(out)):
            raise ValueError("A proof submission is already in Blind Referee review. Finish your turn: its verdict wakes the Attention Allocator.")
    elif verb in db.CONTROL and row["role"] != "strategist":
        raise ValueError("Only the Attention Allocator can issue that decision.")
    if verb=="disposition":
        if row.get("role")=="methodologist":
            raise ValueError("The Synthesizer curates question dispositions. The Methodologist audits research process.")
        from hybrid import initiative
        return initiative.decide(out,row,d,source),False
    if row.get("role")=="methodologist" and verb not in cmd.READS|{"reply","post","listen","unlisten"}:
        raise ValueError("The Methodologist advises colleagues. Use a reply or post.")
    if row.get("watch")=="methodologist" and verb not in cmd.READS|{"listen","unlisten"}:
        raise ValueError("During an efficiency review, return advice in plain text or PASS.")
    if verb=="assume":
        from shared import provider_sessions
        if row["role"] in provider_sessions.INDEPENDENT:
            raise ValueError("Isolated reviewers cannot record assumed statements.")
        if args[:1]==["withdraw"]:
            gone=assumptions.withdraw(out,actor,row["role"],args[1] if len(args)>1 else "",d.get("why") or body)
            question_queue.sync(out)
            return gone,False
        return assumptions.record(out,actor,d.get("statement") or ("" if d.get("why") else body),
                                  why=d.get("why",""),track=_resolve_track(out,row,d)),False
    if verb in network.QUERIES:
        return network.query(out,verb,args,d.get("exploratory",False),d.get("all-active-succeed",False)),True
    if d.get("now") and verb in {"start","summon","prove"}|cmd.PRIVATE:
        from shared import family_capacity
        root=db.root(out)
        config=cfg if root==Path(out).resolve() else family_chair.config_for(root)
        slot=family_capacity.reserve(root/"research"/".capacity",settings.parallel(config)["max_concurrent_agents"])
        if not slot:
            raise ValueError("No research slot available. Omit --now to queue.")
        slot.close()
    if verb in ("withdraw","revise"):
        if not args:
            raise ValueError("Supply your pending execution ID.")
        with db.lock(out):
            pending=db.job(out,args[0])
            if not pending or pending["actor"]!=actor or pending.get("started") or pending["state"] not in ("ready","approval"):
                raise ValueError("Only the initiator can withdraw a pending start.")
            if verb=="revise":
                if pending["kind"]!="investigation" or not d.get("question"):
                    raise ValueError("Revise an unstarted investigation with question: and optionally why:.")
                if pending.get("last_edit")!=source:
                    pending.setdefault("previous",[]).append(dict(pending["data"]))
                    for k in ("question","why"):
                        if d.get(k):
                            pending["data"][k]=d[k]
                    pending["data"].pop("body",None)
                    pending.pop("approved",None)
                    pending.pop("decided",None)
                    pending.update(revision=pending["revision"]+1,last_edit=source,
                                   state="approval" if family_chair.human_review(out,cfg) else "ready")
                    db.save(out,pending)
            else:
                db.save(out,dict(pending,state="withdrawn",result="Withdrawn before launch."))
        return pending["id"],False
    if verb=="summon":
        return network.summon(out,cfg,row,d,source),True
    if verb=="refer":
        from hybrid import initiative
        from shared import provider_sessions
        if row["role"] in provider_sessions.INDEPENDENT:
            raise ValueError("Isolated reviewers cannot refer candidates.")
        if len(args)!=2 or not body:
            raise ValueError("Use refer SOURCE @ADDRESS followed by the connection.")
        target=args[1].lstrip("@")
        if settings.research_mode(cfg)=="hybrid":
            target=board.hybrid_handle(target)
        if target in ("immune", "adversarial"):
            target = "immune"
        elif not any(x["address"]==target for x in db.rows(out,"roster")):
            raise ValueError("Choose an existing colleague from who.")
        matches=[q for q in initiative.catalogue(out,board.read_all(out))
                 if args[0] in (q["source"],q["key"],q.get("qid")) or args[0].upper()==q.get("qid")]
        if len(matches)!=1:
            raise ValueError("Choose one open question key or Q-ID from questions.")
        d.update(address=target,question_key=matches[0]["key"],edition_ref=matches[0]["revision"])
        return _events.record(out,row,verb,d,source),False
    if verb in network.ACTIONS:
        receipt=_events.record(out,row,verb,d,source)
        # A watcher can leave advice and a listener in the same final answer.
        return receipt,not (row.get("watch") in ("methodologist","synthesizer","teacher","immune") and verb in ("listen","unlisten","disposition"))
    if verb=="mail":
        box=cmd.mailbox(out,row,args)
        return dict(box,mail=[cmd.signed(m) for m in box["mail"]]),True
    if verb=="context":
        return cmd.context(out,cfg,row,args),True
    if verb in cmd.READS:
        return cmd.lookup(out,cfg,row["seat"],verb,args),True
    if verb in cmd.PUBLIC:
        return conversation(out,cfg,row,verb,d,source),False
    if verb in ("park","resume","redirect","prioritize") or (verb=="checkpoint" and args):
        if not args:
            raise ValueError("Supply an execution ID.")
        if args[0]==row["id"] and verb=="park":
            row["yield"]="park"
            return "Parked",False
        return control(out,row,verb,args[0],body),False
    if verb in ("python","sql") and knowledge.independent(out):
        raise ValueError("Shared workspace tools are unavailable during independent inquiry.")
    if verb in ("python","sql"):
        return await asyncio.to_thread(agent_workspace.compute,out,verb,body),True
    if verb=="paper":
        if knowledge.independent(out):
            raise ValueError("External literature lookup is unavailable during independent inquiry.")
        if row["role"] in ("strategist","synthesizer","teacher","methodologist","immune") or row.get("watch"):
            raise ValueError("Only working explorers and literature_survey can fetch external papers.")
        from hybrid import paper_reader
        if not args:
            raise ValueError("Use paper search QUERY, paper arxiv:ID [--find TEXT|--offset N], or paper https://URL.")
        if args[0].lower()=="search":
            query=" ".join(args[1:]).strip() or body
            return await asyncio.to_thread(paper_reader.search_arxiv,query,limit=d.get("n",6)),True
        return await asyncio.to_thread(
            paper_reader.read_paper,out,args[0],find=str(d.get("find") or ""),offset=int(d.get("offset") or 0)
        ),True
    if verb in cmd.RECORD:
        if verb=="observe":
            method_observations.record(out,actor,body,source)
            if re.search(r"\b(?:state\.md|state_of_proof|stale state|outdated state)\b", body or "", re.I):
                question_queue.flag_state_stale(out, actor, body)
        else:
            if verb=="checkpoint":
                d["checkpoint"] = knowledge.remember_checkpoint(out, actor, d, source, d.get("track") or row.get("data",{}).get("track",""))
                pages=[p for p in db.rows(out,"pages") if p["seat"]==row["seat"]]
                last=max((p["created"] for p in pages if "index" in p["data"]),default=0)
                d["index"]=[dict(id=p["id"],revision=p["revision"]) for p in pages if p["created"]>last]
            if verb=="finding" and not (all(d.get(k) for k in ("claim","conditions","evidence","next"))
                    or all(d.get(k) for k in ("question","conditions","evidence","why"))):
                raise ValueError("Supply conditions and evidence with claim and next, or question and why.")
            if verb=="finding" and d.get("claim"):
                entry=knowledge.bank_entry(out,actor,d,cfg)
                d["bank"]=entry and entry["id"]
            if verb=="finding" and (d.get("open_question") or d.get("question")):
                deps = [x.strip().upper() for x in str(d.get("depends") or "").split(",") if x.strip()]
                tid = _resolve_track(out, row, d)
                qrec = question_queue.add(out, actor, d.get("open_question") or d["question"],
                                          why=d.get("why") or d.get("next",""), depends=deps,
                                          conditions=d.get("conditions",""), evidence_text=d.get("evidence",""),
                                          source=source, track=tid)
                d["question_id"] = qrec["id"]
                if tid:
                    d["track"] = tid
            page(out,row,d,source)
            if verb!="note":
                knowledge.save_note(out,actor,d,address=actor,call=source)
                board.post(out,actor,body,parse_mentions=False,context=dict(chair_dispatch=source,
                           research=True,derived=row.get("watch"),record=verb))
        return "Recorded",False
    if verb=="pause":
        if not body:
            raise ValueError("Explain why alternatives cannot change the evidence.")
        if any(r["kind"] == "submit" and r["state"] not in db.FINAL for r in db.rows(out)):
            raise ValueError("A proof is in Blind Referee review. Finish your turn without pausing: its verdict wakes you.")
        row["pause"]=body
        return "Pause",False
    if verb=="volunteer":
        message=mid(d.get("thread",""))
        lead=next((m for m in board.read_all(out) if m["id"]==message),None)
        if not lead or not d.get("why") or not d.get("question"):
            raise ValueError("Volunteer with --thread M…, question: and why: identifying the new evidence.")
        data=dict(d,lead=lead,voluntary=True)
        work=db.enqueue(out,source,"investigation",actor,data,parent=row,target=actor,rank=4,
                        gated=family_chair.human_review(out,cfg))
        return dict(id=work["id"],state=work["state"]),False
    if verb=="start":
        lid=args.pop() if len(args)==2 and args[0]=="project" and re.fullmatch(r"L\d+[.:]?",args[1]) else ""
        if args not in (["investigation"],["project"]):
            raise ValueError("Use start investigation or start project.")
        verb=args[0]
        if verb=="project":
            _for_statement(out,cfg,d,lid)
        if not d.get("question"):
            raise ValueError("Supply question:.")
        if verb=="project" and (d.get("mode") not in ("tight","hybrid","loose") or
                                not d.get("success") or not d.get("context")):
            raise ValueError("Supply --mode, context: and success:.")
    if verb=="pipeline" and any(r["kind"]=="pipeline" and r["state"] not in db.FINAL
                                and r["origin"]!=source for r in db.rows(out)):
        raise ValueError("A local Tight pipeline already exists. See status and contact its participants.")
    if verb=="prove":
        _for_statement(out,cfg,d)
    if verb in ("project","prove"):
        if d.get("thread"):
            history=cmd.lookup(out,cfg,row["seat"],"board",["thread",d["thread"]])
            if not history:
                raise ValueError("Unknown originating discussion.")
            d["history"]=history
        if d.get("with"):
            d["invited"]=targets(out,cfg,d["with"])
            if "human" in d["invited"] and not db.profile(out,cfg).get("available"):
                raise ValueError("The human is unavailable for research.")
        if d.get("depends"):
            from shared import lemma_bank
            d["prerequisites"]=[]
            for lid in d["depends"].split(","):
                item=lemma_bank.get(out,lid.strip().upper())
                if not item or item["status"]!="verified":
                    raise ValueError("A prerequisite needs a verified local Bank record.")
                d["prerequisites"].append(item)
    if verb=="project":
        if knowledge.independent(out):
            d["independent"]=True
        panel=d.get("panel","0")
        if panel not in ("inherit","0","1","2","3","4","5"):
            raise ValueError("Choose --panel 0..5 or inherit.")
        if d.get("independent") and any(d.get(k) for k in ("thread","with","depends")):
            raise ValueError("Use a self-contained question and context for independent inquiry.")
    if verb=="submit" and d.get("depends"):
        from shared import lemma_bank
        from store import records as hybrid_evidence
        deps = {}
        for ref in d["depends"].split(","):
            item=lemma_bank.get(out,ref)
            if not item or item["status"]!="verified":
                raise ValueError("Only current verified prerequisites can support acceptance.")
            deps[ref]=hybrid_evidence.revision(item)
        d["support"]=deps
    if verb=="adversarial" and not settings.research(cfg,out)["adversarial"]:
        raise ValueError("Private adversarial review is disabled.")
    if verb=="submit" and d.get("proof"):
        d["support"]=network.pin_support(out,d["proof"],d.get("support",{}))
    if verb=="submit" and not d.get("proof"):
        raise ValueError("submit requires proof:.")
    address=""
    if verb=="investigation":
        if d.get("track"):
            tid = track_store.clean_tid(d["track"])
            if not tid or not track_store.get(out, tid):
                raise ValueError(f"Unknown track {d['track']}. Use tracks to inspect active tracks.")
            d["track"] = tid
        else:
            inferred = track_store.infer_track(out, d.get("question") or "")
            if inferred:
                d["track"] = inferred
            elif d.get("missing-step"):
                raise ValueError("--missing-step needs --track.")
        recipients=targets(out,cfg,d.get("with",["researcher"]),broadcast=False)
        if len(recipients)!=1 or recipients[0] in ("human","strategist"):
            raise ValueError("Supply one available researcher. Use invite for the human.")
        address=recipients[0]
    if verb=="verify" and (row.get("data") or {}).get("track"):
        d.setdefault("track",row["data"]["track"])
    if verb in cmd.PRIVATE or verb=="prove":
        row["continuation"]=d.pop("resume","")
    result=db.enqueue(out,source,verb,actor,d,parent=row if verb in cmd.PRIVATE and not curator else None,target=address,
                      rank=1 if verb in cmd.PRIVATE else 3,
                      gated=verb in db.GATED and family_chair.human_review(out,cfg))
    # The Synthesizer's brief is already written. A lemma that falls wakes it.
    if verb in cmd.PRIVATE and not curator or verb=="prove" and d.get("wait"):
        row.setdefault("pending",[]).append(result["id"])
    if row["role"]!="strategist" and (verb in ("project","prove","pipeline") or result["state"]=="approval"):
        dispatch.wake(out,dict(requested=verb,execution=result["id"],by=actor,state=result["state"]))
    receipt=dict(id=result["id"],state=result["state"])
    if verb=="investigation":
        receipt["similar"]=network.related(out,result)
    return receipt,False

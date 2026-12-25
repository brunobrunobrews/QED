"""Hybrid opportunity sampling. Only the ordinary investigation consumes a provider call."""
from collections import Counter, defaultdict
from datetime import datetime
from functools import lru_cache
from pathlib import Path
import random
import re
import time

from shared import board
from shared import family_chair
from store import assumptions
from store import jobs as db
from store import tracks as track_store
from store.tracks import PHEROMONE_HALF_LIFE_S, STEP_HALF, disposition
from hybrid import events as network_events, discovery
from shared import prompt_text
from shared import provider_sessions
from shared import settings
from shared import subprojects as sp

# These addresses have ongoing service obligations or a privileged coordination role.
SERVICE = {"strategist","orchestrator","human","network","methodologist","synthesizer","immune",
           "connector","extractor","teacher","cartographer","seminar","subagent"}
RNG = random.SystemRandom()


def norm(text):
    # Preserve case, punctuation and operators in mathematical questions.
    return " ".join(text.split())


def public_questions(messages):
    """Only ordinary public research and open discussions, never inbox contents."""
    closed, editions = set(), {}
    posts = {m["id"]:m for m in messages}
    for m in messages:
        parent = posts.get(m.get("reply_to"))
        if parent and m["context"].get("verb")=="thread" and m["from"]==parent["from"]:
            verb=m["text"].partition("\n")[0]
            if verb=="close":
                closed.add(parent["id"])
            elif verb=="reopen":
                closed.discard(parent["id"])
                editions[parent["id"]]=m["id"]
    for m in messages:
        ctx=m["context"]
        if (m["to"] or m["id"] in closed or ctx.get("opening") or ctx.get("listener")
                or ctx.get("record")=="checkpoint" or ctx.get("derived") or ctx.get("wrap_up") or m["type"]=="event"):
            continue
        ref="M"+str(m["id"])
        if ctx.get("thread")=="discussion" or m["type"]=="question":
            yield ref,m["text"],editions.get(m["id"]),m
        elif ctx.get("research") or ctx.get("verb") in ("post","reply") or m["from"]=="human":
            if ctx.get("from_lead"):  # Someone thinking aloud about a lead is not raising a new one.
                continue
            # Older runs contain plain-text next questions.
            for line in m["text"].splitlines():
                line=line.strip().strip("*").strip()
                if "?" not in line or line.startswith(("#","{","[","`")):
                    continue
                lead=line.rsplit("?",1)[0]+"?"
                if "what would change my mind?" in lead.casefold() or len(lead.split())<3:
                    continue
                yield ref,line,editions.get(m["id"]),m


def catalogue(out,messages):
    """Project-local, read-only migration view. Source records remain authoritative."""
    result={}
    def add(ref,question,author,group,revision=None,**fields):
        if not isinstance(question,str):
            return
        # A finding's follow-up is both queued and posted. The posted line repeats its field name.
        question=re.sub(r"^\s*(?:open_question|question|next):\s*","",question)
        if not question.strip():
            return
        key=db.key(norm(question))
        result.setdefault(key,dict(key=key,revision=db.key(key,revision),source=ref,
                                   question=question,author=author,group=group,**fields))

    previous=db.read(out,"question-history")
    from store import questions as question_queue
    for qrec in question_queue.sync(out, messages):
        qstatus = qrec.get("status", "open")
        add(qrec.get("source") or qrec["id"], qrec["question"], qrec.get("author") or "researcher",
            qrec.get("author") or "researcher", qrec.get("updated") or qrec.get("created"),
            qid=qrec["id"], born=qrec.get("created"), track=qrec.get("track") or "", why=qrec.get("why"), conditions=qrec.get("conditions"),
            evidence=qrec.get("evidence"), depends=qrec.get("depends") or [],
            queue_status=qstatus, queue_ref=qrec.get("ref") or "", queue_reason=qrec.get("reason") or "",
            priority=qrec.get("priority") or 0,
            prior_attempt=previous.get(db.key(norm(qrec["question"]))))
    for ref,q,edition,m in public_questions(messages):
        add(ref,q,m["from"],m["from"],edition,born=_msg_ts(m),thread=ref,reopened=bool(edition),track=m["context"].get("track") or "",
            prior_attempt=previous.get(db.key(norm(q))))
    root=Path(out,"research")
    for f in sorted(root.glob("note-*.json")):
        if f.is_symlink():
            continue
        x=sp.read_object(f)
        if not x or x.get("status") in ("withdrawn","resolved","closed","refuted","stale"):
            continue
        q=x.get("question")
        if not q and not x.get("resume_when") and x.get("actor")!="handoff" and isinstance(x.get("next"),str) and "?" in x["next"]:
            q=x["next"]
        if not q:
            continue
        sources=x.get("sources") or []
        ref=sources[0] if sources else f.stem
        add(f.stem,q,x.get("address") or x.get("actor"),ref,db.key(x.get("revision"),x.get("evidence")),sources=sources,born=f.stat().st_mtime,
            prior_attempt=previous.get(db.key(norm(q))) if isinstance(q,str) else None,
            conditions=x.get("conditions"),evidence=x.get("evidence"),why=x.get("why"),interested_in=x.get("interested"))
    # Shared dependencies from a current synthesis are sampling hints, never proof obligations.
    from store import records as pins
    live = None
    groups={}
    for f in sorted(root.glob("graph-*.json")) if result else ():
        if f.is_symlink():
            continue
        for edge in sp.read_object(f).get("edges") or []:
            if isinstance(edge,dict) and edge.get("relation")=="requires" and edge.get("to"):
                if live is None:
                    live = pins.graph_revisions(out)
                if not pins.edge_current(edge, live):
                    continue
                for ref in re.findall(r"\b[ML]\d+\b",str(edge.get("from",""))):
                    groups[ref]=str(edge["to"])
    for item in result.values():
        refs=[item["source"],*re.findall(r"\b[ML]\d+\b",item["question"])]
        item["group"]=next((groups[r] for r in refs if r in groups),item["group"])
    # Dispositions are reversible scheduling decisions. Never rewrite the source
    # note or the Bank's independent verdict. Old decisions expire on revision.
    from shared import lemma_bank
    facts={r["id"]:r for r in lemma_bank.load(out)}
    for q in result.values():
        if q.get("queue_status"):
            q.update(status=q["queue_status"], reopened=q["queue_status"] in ("open", "reopened"),
                     base_revision=q["revision"])
        else:
            q.update(status="reopened" if q.get("reopened") else "open",base_revision=q["revision"])
    for event in network_events.records(out):
        if event["kind"]!="disposition":
            continue
        q=result.get(event.get("question_key"))
        if not q or q["base_revision"]!=event.get("edition_ref"):
            continue
        if not event["confirmed"]:
            q.setdefault("proposals",[]).append(dict(by=event["author"],status=event["status"],
                reason=event["text"],refs=event["refs"]))
            continue
        q.pop("proposals",None)
        status=event["status"]
        deps=[facts.get(ref,{}) for ref in event["refs"] if ref.startswith("L")]
        if status=="blocked" and deps and (all(d.get("status")=="verified" for d in deps)
                                           or any(d.get("status") in ("refuted","archived") for d in deps)):
            status="reopened"
        if status in ("resolved","superseded") and any(d.get("status")!="verified" for d in deps):
            status="reopened"
        q.update(status=status,reopened=status in ("open","reopened"),revision=db.key(q["base_revision"],event["id"],status),
                 disposition=dict(by=event["author"],reason=event["text"],refs=event["refs"]))
    for offer in discovery.offers(out,messages,network_events.records(out)):
        if not any(norm(existing["question"]) == norm(offer["question"]) and existing.get("status") in ("open","reopened","blocked")
                   for existing in result.values()):
            result[offer["key"]] = dict(offer,base_revision=offer["revision"])
    return list(result.values())


def assign_track(out,actor,role,target,track):
    """Link any open lead to a track. A lead known only from a note or post joins the queue first."""
    from store import questions as question_queue
    from shared import provider_sessions
    target=str(target or "").strip()
    if role not in provider_sessions.INDEPENDENT and track_store.get(out,track):
        found=[q for q in catalogue(out,board.read_all(out)) if target in (q["key"],q["source"])]
        if len(found)>1:
            raise ValueError("Several leads share that source. Use the key from questions.")
        if found and not found[0].get("qid"):
            q=found[0]
            if q["status"] not in ("open","reopened"):
                raise ValueError("That question is "+q["status"]+". Reopen it before assigning a track.")
            target=question_queue.add(out,q["author"] or actor,q["question"],why=q.get("why") or "",
                conditions=q.get("conditions") or "",evidence_text=q.get("evidence") or "",source=q["source"])["id"]
        elif found:
            target=found[0]["qid"]
    return question_queue.assign_track(out,actor,role,target,track)


def decide(out,row,d,source):
    from shared import lemma_bank
    from store import questions as question_queue
    args=d["args"]
    if len(args)<3 or args[1] not in ("open","resolved","superseded","duplicate","blocked","reopened") or not d["body"]:
        raise ValueError("Use disposition Q7 resolved L70 with the reason on the lines below. "
                         "The status is open, resolved, superseded, duplicate, blocked or reopened.")
    messages=board.read_all(out)
    matches=[q for q in catalogue(out,messages) if args[0] in (q["key"],q["source"],q.get("qid")) or args[0].upper()==q.get("qid")]
    if len(matches)!=1:
        raise ValueError(f"{args[0]} is not one current question. Take its key or Q-ID from questions.")
    q=matches[0]
    refs={"M"+str(m["id"]) for m in messages if not m["to"]}
    qids={item["id"] for item in question_queue.all_questions(out)} | {item["key"] for item in question_queue.all_questions(out)}
    bank={r["id"]:r for r in lemma_bank.load(out)}
    if args[1]=="duplicate":
        if len(args)<3 or (args[2].upper() not in qids and args[2] not in qids):
            raise ValueError("duplicate requires another question ID (e.g. Q3).")
    elif unknown:=[ref for ref in args[2:] if ref not in refs and ref not in bank and ref.upper() not in qids]:
        private=[ref for ref in unknown if ref in {"M"+str(m["id"]) for m in messages}]
        raise ValueError((f"{private[0]} was sent to a colleague, so it cannot serve as public evidence. " if private else
                          f"{unknown[0]} is not a message, question or Bank ID. ") +
                         "Cite existing public messages, question IDs or local Bank entries here, and write the reason on the lines below.")
    if args[1] in ("resolved","superseded") and (weak:=[r for r in args[2:] if r in bank and bank[r]["status"]!="verified"]):
        raise ValueError(f"{weak[0]} is {bank[weak[0]]['status']}, not verified. Cite a verified result, or a public discussion for the Field Synthesizer to review.")
    settled=[r for r in args[2:] if r in bank and bank[r]["status"]=="verified"]
    if args[1]=="blocked" and settled and len(settled)==len(args[2:]):
        raise ValueError(f"{settled[0]} is already verified, so {args[0]} is not waiting for it. If it answers the question, use "
                         f"disposition {args[0]} resolved {settled[0]}. If something else is missing, name that statement.")
    if args[1]=="blocked" and not any(r in bank and bank[r]["status"]!="verified" for r in args[2:]):
        raise ValueError("Name the unproved Bank statement it waits for. If the Bank has none, record it first: "
                         "assume --track T1, with statement: on the next line.")
    confirmed=row["role"] in ("synthesizer","teacher","strategist") or (row["target"]==q["author"] and not q.get("disposition")
                                         and not q.get("proposals"))
    if confirmed and q.get("qid"):
        question_queue.curate(out, row["target"], row["role"], q["qid"], args[1],
                              ref=",".join(args[2:]), reason=d["body"])
    return network_events.record(out,row,"disposition",dict(d,question_key=q["key"],
        edition_ref=q["base_revision"],confirmed=confirmed),source)


def apart(x):
    """A lead that counts its own attempts, not those on its track's missing step."""
    return x.get("mutate") or x.get("apart")


def match(text, interest):
    return norm(interest).casefold() in norm(text).casefold() if interest.strip() else False


def record_choice(row,plain):
    """Read only explicit lead letters or Q-IDs. Never infer success from prose."""
    items=row["data"].get("sample")
    if not items or not plain:
        return plain
    lines=plain.strip().splitlines()
    decisions={}
    names={x["qid"]:x["key"] for x in items if x.get("qid")}
    if "\nA " in (row["data"].get("question") or ""):
        names.update({"ABCD"[n]:x["key"] for n,x in enumerate(items[:4])})
    else:  # Leads drawn before letters were numbered Q1 to Q4.
        names={f"Q{n}":x["key"] for n,x in enumerate(items,1)}
    while lines:
        match=re.fullmatch(r"(?:Lead\s+)?([A-D]|Q\d+)\s+(TAKE|OPEN|RESOLVED)",lines[0].strip(),re.I)
        if not match or match[1].upper() not in names:
            break
        key=names[match[1].upper()]
        if not row.get("choices") or key in row["choices"]:
            decisions[key]=match[2].lower()
        lines.pop(0)
    if decisions:
        row.setdefault("choices",{}).update(decisions)
        return "\n".join(lines).strip()
    return plain


# Membrane safety cap for emergent Quorum-Sensing Throngs (natural 1/(1+k^2) repulsion saturates well before this).
MAX_THRONG_CELLS = 3
THRONG_PHEROMONE_MIN = 1.8
# The theorem always smells a little of a route nobody has found, and fully when no track is healthy.
THEOREM_SCENT_MIN = 0.1
# A missing step pulls harder as work finishes beside it: up to this much, half of it after STEP_HALF investigations.
STEP_PULL_MAX = 3.0
# A track nobody has tried yet smells new. One half-life takes half of it, and the first attempt all of it.
SPROUT_PULL = 1.0
# A lead attached to no track starts faint and evaporates. Attaching it restores it.
UNATTACHED_WEIGHT = 0.25
SCENT_FLOOR = 0.05


def _msg_ts(msg: dict) -> float:
    raw = msg.get("ts")
    if isinstance(raw, (int, float)):
        return float(raw)
    if isinstance(raw, str) and raw:
        try:
            return datetime.strptime(raw, "%Y-%m-%d %H:%M:%S").timestamp()
        except ValueError:
            pass
    return 0.0


@lru_cache(maxsize=8192)
def _cited(text: str) -> frozenset:
    """Bank entries and questions a post names. Every question reads every post, so each is parsed once."""
    return frozenset(re.findall(r"\b[LQ][1-9]\d*\b", text))


def _compute_pheromone(
    item: dict,
    *,
    messages: list[dict] | None,
    referrals: list[dict],
    opsonizations: list[dict] | None,
    now: float,
    verified: frozenset | set = frozenset(),
) -> float:
    """Continuous chemotaxis gradient: rises from lived activity & decays exponentially with time."""
    score = 1.0 + float(item.get("need") or 0)
    if referrals:
        score += 1.2
    if item.get("status") == "reopened" or item.get("author") == "human":
        score += 0.9
    if item.get("priority"):
        score += min(1.5, 0.5 * float(item["priority"]))

    # Lived Thread replies / chemokine mentions decay exponentially (natural evaporation)
    thread_ref = item.get("thread") or item.get("source") or ""
    thread_mid = int(thread_ref[1:]) if isinstance(thread_ref, str) and re.fullmatch(r"M\d+", thread_ref) else None
    qid = item.get("qid") or item.get("assumed") or ""
    stuck = {int(r[1:]) for r in item.get("reports") or ()}
    share = float(item.get("share", 1.0))
    if messages:
        for m in messages:
            if m.get("type") == "event":
                continue
            # Trouble attracts help. A message resting on a verified lemma reports an answer, unless that lemma falls.
            # A question is never an answer, and neither is a word about a step that is still open.
            named = _cited(m.get("text") or "")
            asks = m.get("type")=="question" or (m.get("context") or {}).get("thread")=="discussion"
            if not asks and stuck.isdisjoint((m.get("id"),m.get("reply_to"))) and not verified.isdisjoint(named):
                continue
            linked = 0.0
            # A missing step has no thread of its own. The reports that left it open are its thread. The first one calls
            # help. Each further one calls less to the same step and more to another way in. Replies bring ideas to the step.
            if thread_mid is not None and (m.get("reply_to") == thread_mid or m.get("id") == thread_mid and m.get("to")):
                linked = 1.0
            elif m.get("id") in stuck:
                linked = share
            elif m.get("reply_to") in stuck:
                linked = 0.0 if item.get("mutate") else 1.0
            elif qid and qid in named:
                linked = 1.0
            if linked:
                ts = _msg_ts(m)
                age = max(0.0, now - ts) if ts > 0 else 0.0
                score += 0.85 * linked * (0.5 ** (age / PHEROMONE_HALF_LIFE_S))

    # Active opsonizations (OP#) on the item's track or cited Bank claims raise chemotactic scent
    if opsonizations:
        tid = item.get("track") or ""
        refs = set(re.findall(r"\bL[1-9]\d*\b", item.get("question") or "")) | set(item.get("depends") or ())
        # A weak seam calls people to it, and like any call it wears off where work keeps stopping.
        score += 1.8 * share * max((op.get("scent", 1.0) for op in opsonizations if op["target"] == tid or op["target"] in refs), default=0.0)
    return round(score, 3)


def available(pool,jobs,records,*,messages=None,opsonizations=None,now=None,verified=frozenset()):
    """Emergent Quorum-Sensing availability: pheromone/(1+k^2) replaces rigid 1-cell exclusion on hot loci."""
    now_ts = time.time() if now is None else float(now)
    attempts=defaultdict(list)
    retired=set()
    reports=defaultdict(list)
    declined=defaultdict(set)
    q_occupants=defaultdict(list)
    t_occupants=defaultdict(list)
    taken=set()
    refused=set()
    tired=defaultdict(float)
    silent=Counter()

    def _add_occ(bucket, key, job):
        if not key:
            return
        addr = job.get("target") or ""
        if addr and any(o["address"] == addr for o in bucket[key]):
            return
        q_text = norm(job.get("data", {}).get("question") or "")
        bucket[key].append(dict(address=addr, focus=q_text[:120]))

    for j in jobs:
        if j["kind"]!="investigation":
            continue
        d=j["data"]
        for item in d.get("sample",[]):
            if j.get("revision_request"):
                refused.add(item["revision"])
                continue
            status=disposition(j,item)
            if status=="busy":
                _add_occ(q_occupants, norm(item["question"]), j)
                if item.get("thread"):
                    _add_occ(t_occupants, item["thread"], j)
            elif status in ("resolved","rejected"):
                retired.add(item["revision"])
            else:
                declined[item["revision"]].add(j["target"])
                if status!="unused":
                    attempts[item["edition"]].append(j["id"])
                    if j.get("started"):
                        age=max(0.0,now_ts-float(j.get("finished") or j["started"]))
                        # A search for another way in goes by the same key however often the plan is edited meanwhile.
                        tired[item["key"] if apart(item) else item["edition"]]+=0.5**(age/PHEROMONE_HALF_LIFE_S)
                        # Two calls that left no report are not evidence. The lead rests, then returns.
                        silent[item["key"]]+=not j.get("report_ref") and age<PHEROMONE_HALF_LIFE_S
                if status=="open" and j.get("report_ref"):
                    reports[item["revision"]].append(j["report_ref"])
        if j.get("started") and not d.get("sample"):
            taken.add(norm(d.get("question") or ""))
            if d.get("thread"):
                taken.add(d["thread"])
        if j["state"] not in db.FINAL:
            _add_occ(q_occupants, norm(d.get("question") or ""), j)
            if d.get("thread"):
                _add_occ(t_occupants, d["thread"], j)
            if d.get("missing-step"):
                _add_occ(t_occupants, "step/"+str(d.get("track")), j)
    for x in pool:
        if x.get("status","open") not in ("open","reopened"):
            continue
        # A connection buys one voluntary offer. Omitted choices stay available.
        if x.get("connection") and any(
                prior.get("connection") == x["connection"] and disposition(j, prior) != "unused"
                for j in jobs if j["kind"] == "investigation" and j["state"] not in ("withdrawn","cancelled","failed")
                for prior in j["data"].get("sample", [])):
            continue
        if x["revision"] in refused or (x["revision"] in retired and not x.get("standing")):
            continue
        interests=[r for r in records if r.get("active",True) and
                   (r["kind"]=="listen" and r["trigger"] in ("finding","opportunity")
                     and r["target"]!="*" and match(x["question"],r["target"]))]
        referrals=[r for r in records if r["kind"]=="refer" and r.get("question_key")==x["key"]
                   and r.get("edition_ref",x["revision"])==x["revision"]]
        occ_by_addr = {}
        for o in q_occupants.get(norm(x["question"]), ()):
            occ_by_addr[o["address"]] = o
        for tref in (x.get("thread") or "", x.get("source") or ""):
            for o in t_occupants.get(tref, ()):
                occ_by_addr[o["address"]] = o
        occupants = list(occ_by_addr.values())
        k = len(occupants)
        pheromone = _compute_pheromone(x, messages=messages, referrals=referrals, opsonizations=opsonizations, now=now_ts, verified=verified)
        # Routine cold questions stay solo (k=0); hot attractors allow bounded Quorum-Sensing throngs (k < MAX_THRONG_CELLS).
        # Whether to start a subproject is one person's decision.
        if k >= MAX_THRONG_CELLS or (k > 0 and (x.get("bud") or pheromone < THRONG_PHEROMONE_MIN)):
            continue
        quorum_weight = round(pheromone / (1.0 + k * k), 3)
        edition=db.key(x["revision"],sorted({i["revision"] for i in interests}),
                       sorted({r["address"] for r in referrals}))
        if (x["source"] in taken or norm(x["question"]) in taken or x.get("prior_attempt")) and not (
                interests or referrals or x.get("reopened") or (k > 0 and pheromone >= THRONG_PHEROMONE_MIN)):
            continue
        yield dict(x,edition=edition,attempts=attempts[edition],previous_reports=x.get("reports") or reports[x["revision"]],
                       challenge_focus=[r["text"] for r in referrals if r["address"] in ("immune","adversarial")],
                       declined=sorted(declined[x["revision"]]),interested=sorted({i["author"] for i in interests} |
                       ({x["author"]} if x.get("interested_in") else set())),
                       shortlist=sorted({r["address"] for r in referrals}),recommendations=[r["text"] for r in referrals],
                       pheromone=pheromone,quorum_weight=quorum_weight,resting=silent[x["key"]]>1,
                       # A step weighs its own attempts. Any other lead tires the same way, the search for another way in too.
                       freshness=1.0 if x.get("standing") and not apart(x)
                           else round(STEP_HALF/(STEP_HALF+tired[x["key"] if apart(x) else edition]),3),
                       **({"active_neighbors": occupants} if occupants else {}))


def _item_weight(item: dict) -> float:
    return max(0.05, float(item.get("track_weight", 1.0)) * float(item.get("quorum_weight", 1.0)) * item.get("crowding", 1.0) * item.get("freshness", 1.0))


def call(q):
    """How strongly a lead calls one more researcher to its track. Whoever is already there shares the pull.

    What rests on an assumed statement reaches beyond its track, so it is heard in the choice between tracks too.
    """
    return q.get("track_weight",1.0)*(1+q.get("reach",0))*q.get("freshness",1.0)/(1+q.get("company",0))


def side_of(q):
    return "theorem" if q.get("theorem") else "whole" if q.get("whole") or (q.get("assumed") or q.get("bud")) and not q.get("track") else q.get("track") or ""


def sample(options,rng,size=4):
    groups=defaultdict(list)
    for x in options:
        groups[x["group"]].append(x)
    chosen=[]
    while groups and len(chosen)<size:
        keys=list(groups)
        weights=[max(0.05, max(_item_weight(item) for item in groups[k])) for k in keys]
        ordered=[]
        pool_keys=list(keys)
        pool_weights=list(weights)
        while pool_keys:
            total=sum(pool_weights)
            pick=rng.random()*total
            acc=0.0
            idx=0
            for idx,w in enumerate(pool_weights):
                acc+=w
                if pick<=acc:
                    break
            ordered.append(pool_keys.pop(idx))
            pool_weights.pop(idx)
        for key in ordered:
            group=groups[key]
            item_weights=[_item_weight(item) for item in group]
            total=sum(item_weights)
            pick=rng.random()*total
            acc=0.0
            idx=0
            for idx,w in enumerate(item_weights):
                acc+=w
                if pick<=acc:
                    break
            chosen.append(group.pop(idx))
            if not group:
                del groups[key]
            if len(chosen)==size:
                break
    return chosen


def connections(out,row,question):
    """Share addresses and public evidence without private assignment text."""
    active={j["target"] for j in db.rows(out) if j["kind"]=="investigation" and j["state"] not in db.FINAL}
    candidates={r["address"] for r in db.rows(out,"roster") if not r.get("scope") and not r.get("historical")
                and r["role"] not in SERVICE and r["role"] not in provider_sessions.INDEPENDENT
                and r["address"]!=row["target"]}
    refs=set(re.findall(r"\b[ML]\d+\b",question))
    result={}
    for m in board.read_all(out):
        addr=m["from"]
        if addr not in candidates or m["to"] or not m["context"].get("research"):
            continue
        mid="M"+str(m["id"])
        overlap=refs.intersection([mid,*re.findall(r"\b[ML]\d+\b",m["text"])])
        score=(bool(overlap),addr in active,m["id"])
        if addr not in result or score>result[addr][0]:
            result[addr]=(score,dict(address=addr,active=addr in active,report=mid,
                shared=sorted(overlap)[:5],topic=norm(m["text"])[:125]))
    return [r for _,r in sorted(result.values(),reverse=True)[:4]]


def recommendation_context(out,cfg,role=None):
    jobs=db.current_jobs(out,cfg)
    pool=catalogue(out,board.read_all(out))
    leads=list(available(pool,jobs,network_events.records(out)))
    pending=[dict(key=q["key"],qid=q.get("qid"),question=q["question"],proposals=q["proposals"][-3:])
             for q in pool if q.get("proposals")] if role in ("synthesizer","teacher") else []
    # Give Synthesizer full visibility over the open Question Queue (up to 40 leads) to deduplicate
    # and retire subsumed leads directly, instead of only seeing the newest 4.
    cap = 40 if role in ("synthesizer","teacher") else 8
    if role in ("synthesizer","teacher") and track_store.all_tracks(out):
        # Leads without a track fill the page first, so an old backlog gets assigned over a few turns.
        leads.sort(key=lambda q: not q.get("track"))
    return dict(disposition_requests=pending[:10],
                open_leads=[{k:q[k] for k in ("qid","track","source","key","question","depends","author") if q.get(k)}
                            for q in leads[-cap:]],
                idle_colleagues=[dict(address=r["address"],specialty=r.get("specialty"),
                                      previous=(r.get("question") or "")[:150])
                                 for r in idle_people(out,cfg,jobs)][:12])


def idle_people(out,cfg,jobs):
    """An address stays reserved throughout its own work, even between calls."""
    busy={j["target"] for j in jobs if j["state"] not in db.FINAL}
    # Reply requests have a queued turn. Passive Board notices stay pending
    # until the recipient next works, and must never prevent that activation.
    roster=db.rows(out,"roster")
    count=settings.strategist_count(out,cfg)
    idle=[]
    for x in roster:
        role,addr=x["role"],x["address"]
        if (role in SERVICE or role not in board.ROLES or provider_sessions.independent(addr)
                or role in provider_sessions.INDEPENDENT or addr in busy or role in busy
                or x.get("historical") or x.get("scope")
                or db.circuit_open(out, x.get("seat") or addr)):
            continue
        if role.startswith("strategist_") and int(role[-1])>count:
            continue
        idle.append(x)
    return idle


def participant(out,cfg,jobs,chosen,rng):
    idle=idle_people(out,cfg,jobs)
    referred={addr for q in chosen for addr in q["shortlist"] if addr not in q["declined"]}
    interested={addr for q in chosen for addr in q["interested"] if addr not in q["declined"]}
    shortlisted=[x for x in idle if x["address"] in referred]
    related=[x for x in idle if x["address"] in interested or
             (x.get("specialty") and any(x["address"] not in q["declined"] and
                match(q["question"],x["specialty"]) for q in chosen))]
    if shortlisted or related:
        return rng.choice(shortlisted or related)["address"]
    return ""


def visits(jobs,address,q,since=0.0):
    """One researcher's finished work on a lead, newest first. Leads only shown to them do not count."""
    def took(j):
        return (any(x["key"]==q["key"] and disposition(j,x) in ("open","resolved","pass") for x in j["data"].get("sample") or ())
                or bool(q.get("standing") and not apart(q) and q.get("track") in track_store.step_tracks(j)))
    return sorted((j for j in jobs if j["kind"] in ("investigation","turn") and j.get("target")==address and j["state"]=="done"
                   and (j.get("finished") or 0)>since and (j.get("declined") or j.get("report_ref")) and took(j)),
                  key=lambda j:j["finished"],reverse=True)


def step_moved(out):
    """When each track's missing step last really moved. Only this wakes tired researchers at once.

    Lemmas do not: whoever proved the smallest ones would then hold a step longest.
    """
    return {t["id"]:track_store.moved_at(t) for t in track_store.all_tracks(out)}


def reusable_researcher(out,cfg,jobs,choices,rng):
    """Draw an idle researcher by how fresh they are to these leads. When the group is tired, a newcomer gets likelier.

    Tiredness evaporates like any scent. PASS keeps someone away until the step is put differently.
    """
    now,moved=time.time(),step_moved(out)
    worded={t["id"]:track_store.step_at(t) for t in track_store.all_tracks(out)}
    def fresh(address,q):
        past=visits(jobs,address,q,moved.get(q.get("track"),0.0))
        if any(j.get("declined") and j["finished"]>worded.get(q.get("track"),0.0) for j in past):
            return 0.0
        tired=sum(0.5**(max(0.0,now-j["finished"])/PHEROMONE_HALF_LIFE_S) for j in past)
        return STEP_HALF/(STEP_HALF+tired)
    idle=[x["address"] for x in idle_people(out,cfg,jobs) if x["role"]=="researcher"]
    weights=[max(fresh(address,q) for q in choices) for address in idle]
    if not any(weights):
        return ""
    n=rng.choices(range(len(idle)),weights)[0]
    return idle[n] if rng.random()<weights[n] else ""


def trail(out,cfg,jobs,pool):
    """An idle researcher goes back to the lead it just left open, and tires of it visit by visit.

    The first return is certain unless another track calls louder, and a neglected one does. A step that really moved
    clears the count. PASS ends the trail.
    """
    moved=step_moved(out)
    for person in idle_people(out,cfg,jobs):
        if person["role"]!="researcher":
            continue
        mine=sorted((j for j in jobs if j["kind"]=="investigation" and j.get("target")==person["address"]
                     and j.get("started") and j.get("finished")),key=lambda j:j["finished"],reverse=True)
        last=mine[0] if mine else {}
        if last.get("declined") or not last.get("report_ref"):
            continue
        left=[q for q in pool if not q.get("resting") and not q.get("bud") and visits([last],person["address"],q)
              and not any(x["key"]==q["key"] and disposition(last,x)=="resolved" for x in last["data"].get("sample") or ())]
        if not left:
            continue
        lead=max(left,key=_item_weight)
        since=moved.get(lead.get("track"),0.0)
        tired=0
        for j in mine:
            if not visits([j],person["address"],lead,since):
                break
            tired+=1
        # Whichever is more tired of the step, this researcher or the group, decides. The first to stop there returns.
        stay=min(STEP_HALF/(STEP_HALF+max(0,tired-1)),1.0 if apart(lead) else lead.get("share",1.0))
        pull=min(1.0,lead.get("track_weight",1.0)/(lead.get("habituation") or 1.0))
        louder=max((call(q) for q in pool if not q.get("resting") and side_of(q)!=side_of(lead)),default=0.0)
        pull*=min(1.0,call(lead)/louder) if louder else 1.0
        # One threshold per visit, so that asking again at the next free slot cannot change it. Only the calls can.
        if random.Random(last["id"]).random()<pull*stay:
            return person["address"],lead,last["report_ref"]


def verified_ids(out):
    from shared import lemma_bank
    return {c["id"] for c in lemma_bank.load(out) if c.get("status")=="verified"}


def tiredness(step,matched):
    """How much of its pull a missing step keeps, and of each new call to it.

    A matched failure pattern tires it like STEP_HALF more attempts. The first attempt that stops is news.
    """
    tired=step["tired"]+(STEP_HALF if matched else 0)
    return STEP_HALF/(STEP_HALF+tired),STEP_HALF/(STEP_HALF+max(0.0,tired-1))


def assumed_leads(out,advisories,jobs,cfg=None):
    """What the work so far only assumes. Everything that rests on a statement pulls on that one lead, on the strongest track that needs it.

    Attempts that stop there tire the lead. The same attempts feed its bud: a call to give the statement a subproject
    of its own, where it is the theorem and nobody tires of it. While one is at work, the statement calls nobody here.
    """
    from store import immune as immune_store
    matched=immune_store.matched_patterns(out)
    away,can_bud=assumptions.in_hand(jobs),assumptions.can_bud(out,cfg)
    leads=[]
    for a in assumptions.open_ones(out):
        if a["id"] in away:
            continue
        live=[t for t in a["tracks"] if advisories.get(t,{}).get("phase") in ("probe","deepen")]
        if not live and not a["in_whole"]:
            continue
        rests=[*a["tracks"],*a["questions"],*a["results"]]
        habituation,share=tiredness(dict(tired=0),a["id"] in matched)
        demand=STEP_PULL_MAX*(1 if a["completes"] else len(rests)/(len(rests)+STEP_HALF))
        need=round(habituation*demand,3)
        note="assumed so far; resting on it: "+", ".join(rests)
        if a["completes"]:
            note+="; "+", ".join(a["completes"])+" proves the whole theorem from it alone"
        for m in matched.get(a["id"],()):
            note+=f"; it fits a known failure pattern: {m['pattern']}. What it lacks: {m['needs']}"
        key,ref=db.key("assumed",a["id"]),"assumed/"+a["id"]
        # It tires by its own attempts, and by a failure pattern matched to it. The weariness of its track does not reach it.
        # A case of the whole proof may belong to no track. It then stands beside the tracks, as the whole proof does.
        place=dict(track=max(live,key=lambda t:advisories[t]["weight"])) if live else dict(track_weight=round(habituation,3),track_tension=note)
        leads.append(dict(key=key,revision=key,source=ref,group=ref,**place,apart=True,habituation=round(habituation,3),share=share,need=need,reach=need,note=note,assumed=a["id"],
                          question=prompt_text.load("hybrid/opening#lead-assumed",ref=a["id"],statement=a["statement"])))
        stopped=len(assumptions.attempts(jobs,a["id"]))
        # A statement as hard as the theorem would only move the whole problem elsewhere, so a matched pattern grows no bud.
        if stopped>=STEP_HALF and can_bud and not a["subproject"] and a["id"] not in matched:
            pull=round(demand*stopped/(stopped+STEP_HALF),3)
            key,ref=db.key("bud",a["id"]),"bud/"+a["id"]
            leads.append(dict(key=key,revision=key,source=ref,group=ref,**(place if live else dict(place,track_weight=1.0)),apart=True,bud=a["id"],need=pull,reach=pull,habituation=1.0,
                              note=f"{stopped} attempts stopped here; "+note,question=prompt_text.load("hybrid/opening#lead-bud",ref=a["id"],statement=a["statement"])))
    return leads


def whole_leads(out,jobs):
    """The whole proof: what every track has settled, put together. It belongs to no track, as the theorem does not.

    Verified results that no whole proof uses yet build its pull. Trying to put them together uses it up, whatever came
    of it, so it rests until there is more to put together. It calls loudly, but it is one person's writing, so it has
    no scent of its own that could gather a throng.
    """
    from shared import lemma_bank
    claims=lemma_bank.load(out)
    proofs=assumptions.whole_proofs(out,claims)
    def lead(source,strength,note,revision="",**values):
        key=db.key(source)
        return dict(key=key,revision=db.key(key,revision),source=source,group="whole",whole=True,apart=True,need=0.0,
                    track_weight=round(strength,3),track_tension=note,question=prompt_text.load("hybrid/opening#lead-"+source.split("/")[0],**values))
    done=[p for p in proofs if not p["needs"]]
    if done:
        return [lead("complete/"+done[-1]["id"],STEP_PULL_MAX,"everything it assumed is now verified",ref=done[-1]["id"])]
    key=db.key("whole")
    tried=[float(j.get("finished") or 0) for j in jobs if j["state"]=="done" and (j["kind"]=="verify" and j["data"].get("theorem")
           or any(x["key"]==key and disposition(j,x) in ("open","resolved") for x in j["data"].get("sample") or ()))]
    new=assumptions.unused(out,max(tried,default=0.0),claims,proofs)
    if not new:
        return []
    note=f"{len(new)} verified result{'s' if len(new)>1 else ''} that no whole proof uses, since anyone last put them together"
    if proofs:
        note+="; still missing: "+", or ".join(" and ".join(p["needs"]) for p in proofs)
    return [lead("whole",STEP_PULL_MAX*len(new)/(len(new)+STEP_HALF),note,"|".join(",".join(p["needs"]) for p in proofs))]


def standing_leads(out,advisories,jobs,now=None,cfg=None):
    """What the theorem still lacks: the missing step of each live track, and a route when tracks fail.

    These are the terrain, not entries in the queue. No answer, attempt or refusal takes them away, only a proof,
    a step that really moved or a fallen track. A step pulls harder while work finishes beside it, and work on it eases that.
    Repeated work on a step makes the search for another route pull harder instead.
    """
    now=time.time() if now is None else now
    def lead(key,**fields):
        return dict(key=key,author="harness",status="open",standing=True,**fields)
    from store import immune as immune_store
    matched=immune_store.matched_patterns(out)
    leads,health=[],0.0
    for t in track_store.all_tracks(out):
        info=advisories.get(t["id"]) or {}
        if info.get("phase") not in ("probe","deepen"):
            health=max(health,info.get("weight",0.0))
            continue
        key=db.key("step",t["id"])
        step=track_store.step_state(t,jobs)
        beside=step["beside"]
        habituation,share=tiredness(step,t["id"] in matched)
        health=max(health,info["weight"]*habituation)
        plan=str(t.get("plan") or "").strip()
        leads.append(lead(key,revision=db.key(key,plan),source="step/"+t["id"],group="step/"+t["id"],track=t["id"],
            question=prompt_text.load("hybrid/opening#step" if plan else "hybrid/opening#step-unplanned",track=t["id"],title=t["title"]),
            note=track_store.step_note(step,t["id"]),reports=step["reports"],
            habituation=round(habituation,3),share=share,
            need=round((STEP_PULL_MAX*beside/(beside+STEP_HALF)
                        +(0 if step["attempts"] else SPROUT_PULL*0.5**(max(0.0,now-float(t.get("created") or 0))/PHEROMONE_HALF_LIFE_S)))
                       *habituation,3)))
        # Polya reflex: when a track tires on the same step (habituation <= 0.5), a standing lead asks what the
        # attempts share and which other way in would change that. The colleague chooses the question, never the code.
        if step["tired"] >= STEP_HALF or t["id"] in matched:
            mkey = db.key("mutate", t["id"])
            pressure = round(1.0 - habituation, 3)
            leads.append(lead(
                mkey,
                revision=db.key(mkey, plan, track_store.step_at(t)),
                source="mutate/" + t["id"],
                group="mutate/" + t["id"],
                track=t["id"],
                mutate=True,
                question=(prompt_text.load("hybrid/opening#mutate-pattern", track=t["id"], title=t["title"], pattern=matched[t["id"]][0]["pattern"])
                          if t["id"] in matched else
                          prompt_text.load("hybrid/opening#mutate", track=t["id"], title=t["title"], attempts=step["attempts"])),
                note=f"Polya reflex ({step['attempts']} attempts without moving the step)",
                reports=step["reports"],
                habituation=max(0.25, pressure),
                share=1.0-share,
                need=round(1.8 * pressure, 3),
            ))
    leads+=[lead(**q) for q in [*assumed_leads(out,advisories,jobs,cfg),*whole_leads(out,jobs)]]
    question=prompt_text.load("hybrid/opening#theorem")
    key=db.key("theorem",norm(question))
    need=max(THEOREM_SCENT_MIN,round(1.0-health,3))
    return leads+[lead(key,revision=key,source="theorem",question=question,group="theorem",theorem=True,need=need,track_weight=need)]


def offer_pool(out,cfg,messages,jobs,now=None):
    """Every open lead peers may be offered now, weighted by its track."""
    now=time.time() if now is None else now
    from store import immune as immune_store
    advisories = track_store.sampling_advisories(out, cfg=cfg, jobs=jobs)
    retired_tracks = {tid for tid, info in advisories.items() if info["weight"] <= 0.0}
    opsonizations = immune_store.all_opsonizations(out)
    pool,company=[],{}
    # Where a failure pattern was matched, the step's tiredness reaches its side questions. Otherwise work only moves next door.
    matched=immune_store.matched_patterns(out)
    weary={t["id"]:tiredness(track_store.step_state(t,jobs),True) for t in track_store.all_tracks(out) if t["id"] in matched}
    verified = verified_ids(out)
    leads = [dict(q,share=weary[q["track"]][1]) if q.get("track") in weary else q for q in catalogue(out,messages)]
    leads += standing_leads(out,advisories,jobs,now,cfg)
    for q in available(leads,jobs,network_events.records(out),messages=messages,opsonizations=opsonizations,now=now,verified=verified):
        tid = q.get("track") or ""
        if tid in retired_tracks:
            continue
        if not tid and not q.get("connection") and not q.get("standing") and q["author"]!="human" and not q["shortlist"]:
            weight = UNATTACHED_WEIGHT * 0.5 ** (max(0.0, now-(q.get("born") or now))/PHEROMONE_HALF_LIFE_S)
            if weight < SCENT_FLOOR:
                continue
            q = dict(q, track_weight=weight)
        info = advisories.get(tid) if tid else None
        if info:
            tired = q.get("habituation", 1.0 if q["author"]=="human" else weary.get(tid, (1.0,))[0])
            w = round(info["weight"] * float(tired), 3)
            q = dict(q, track_weight=w, track_tension=q.get("note") or (info["note"] if info["tension"] else ""))
        if tid and tid not in company:
            company[tid] = len(occupied(jobs, tid))
        pool.append(dict(q, company=company[tid] if tid else len(q.get("active_neighbors") or ())))
    # A track feeds only so many side questions. More of them share the same attention instead of drawing more.
    side=lambda q: q.get("track") and not q.get("standing") and q["author"]!="human" and not q["shortlist"]
    crowd=Counter(q["track"] for q in pool if side(q))
    return [dict(q,crowding=min(1.0,STEP_HALF/crowd[q["track"]])) if side(q) else q for q in pool]


def immune_leads(out,cfg,pool):
    if not settings.research(cfg,out).get("immune", settings.research(cfg,out)["adversarial"]):
        return []
    return [q for q in pool if ({"immune","adversarial"} & set(q["shortlist"]))
            and "immune" not in q["declined"] and "adversarial" not in q["declined"]]


def fresh_leads(out,cfg,jobs,pool,rng=RNG):
    """Leads that are not resting, and resting ones that somebody idle cares about."""
    return [q for q in pool if not q["resting"] or participant(out,cfg,jobs,[q],rng)]


def exhausted(out,cfg,messages,jobs):
    """No open lead can start work by itself. The questions may still be open."""
    pool=offer_pool(out,cfg,messages,jobs)
    return not immune_leads(out,cfg,pool) and not fresh_leads(out,cfg,jobs,pool)


def one_track(pool,rng):
    """Pick a track by how strongly it calls, so neither a long backlog nor a crowd starves the others."""
    tracks=defaultdict(list)
    for q in pool:
        tracks[side_of(q)].append(q)
    if len(tracks)<2:
        return pool
    weights=[max(call(q) for q in leads) for leads in tracks.values()]
    return rng.choices(list(tracks.values()),weights)[0]


def occupied(jobs,tid):
    """Who has work on a track now, waiting or running."""
    return sorted({j["target"] for j in jobs if j["state"] not in db.FINAL and j["kind"] in ("investigation","turn")
                   and not j.get("watch") and j["target"]!="strategist"
                   and tid in {j["data"].get("track")}|{q.get("track") for q in j["data"].get("sample") or ()}})


def attention(out,jobs):
    """Where people are, track by track, for whoever directs work. Plain facts; the reader decides."""
    from store import immune as immune_store
    matched=immune_store.matched_patterns(out)
    return [dict(track=t["id"],title=t["title"],working_now=occupied(jobs,t["id"]),
                 attempts=track_store.step_state(t,jobs)["attempts"],
                 opened_by=t.get("author",""),
                 **({"failure_patterns": matched[t["id"]]} if t["id"] in matched else {}))
            for t in track_store.all_tracks(out) if t.get("phase") in ("probe","deepen")]


def yields(j):
    """New work the Attention Allocator hands to a colleague. It can wait for one turn while a new branch takes hold."""
    return (j["actor"] in ("strategist","orchestrator") and j["target"]!="strategist" and j["kind"] in ("turn","investigation")
            and not j.get("watch") and not j.get("started") and not j.get("approved") and not j.get("interventions"))


def untouched(out,jobs):
    """Branches with a stated bridge that nobody has worked on, whose founder is no longer at the desk they opened them from."""
    found=[]
    for t in track_store.all_tracks(out):
        if t.get("phase")!="probe" or not t.get("bridge") or t.get("bridge_status")=="refuted":
            continue
        tid=t["id"]
        seen=any(j["state"] not in ("withdrawn","cancelled") and not j.get("watch") and j["target"]!="strategist"
                 and tid in {j["data"].get("track")}|{q.get("track") for q in j["data"].get("sample") or ()} for j in jobs)
        founding=any(j["state"] not in db.FINAL and j["target"]==t.get("author") and j.get("started")
                     and j["started"]<=t["created"] for j in jobs)
        if not seen and not founding:
            found.append(t)
    return found


def sprout(out,cfg,messages,jobs,candidates,free,rng=RNG):
    """A new branch keeps its founder for one investigation, or calls a colleague when the founder is busy.

    Once somebody has worked on it, it lives by its scent like any other.
    """
    if sum(not yields(j) and not idle_sitting(j) for j in candidates)>=free:
        return
    branches=untouched(out,jobs)
    if not branches:
        return
    pool={q["source"]:q for q in offer_pool(out,cfg,messages,jobs) if not q.get("resting")}
    for t in branches:
        q=pool.get("step/"+t["id"])
        if not q:
            continue
        # The founder's own waiting assignments stay queued behind this.
        here={x["address"] for x in idle_people(out,cfg,[j for j in jobs if not yields(j)]) if x["role"]=="researcher"}
        founder=t.get("author") if t.get("author") in here else ""
        address=founder or participant(out,cfg,jobs,[q],rng) or reusable_researcher(out,cfg,jobs,[q],rng)
        identity=db.key(Path(out).name,"sprout",q["edition"])
        row=db.enqueue(out,"sprout/"+identity,"investigation","harness",
            dict(sample=[q],question=description([q]),track=t["id"],voluntary=True,
                 why="A new branch nobody has worked on yet",
                 **({"founding": True} if founder else {}),**({} if address else {"identity": identity})),
            target=address or "researcher_j"+str(int(identity[:14],16)+1),rank=3,gated=family_chair.human_review(out,cfg))
        if row["state"] not in db.FINAL:
            return row


def divide(out,cfg,messages,jobs,candidates,free):
    """A strong scent acts on the researcher already there: they split off a new colleague to work beside them.

    The chance grows with the scent and shrinks with the crowd, so a throng settles by itself. A daughter takes a
    slot from weaker work and never adds one. Each researcher divides at most once per investigation of a lead.
    """
    if sum(not yields(j) and not idle_sitting(j) for j in candidates)>=free:
        return
    parents={j["target"]:j for j in jobs if j["state"]=="running" and j["kind"]=="investigation" and not j.get("watch")
             and not j["data"].get("daughter") and str(j["target"]).startswith("researcher")}
    if not parents:
        return
    pool=[q for q in offer_pool(out,cfg,messages,jobs) if q.get("active_neighbors") and not q.get("resting")]
    for q in sorted(pool,key=_item_weight,reverse=True):
        scent=_item_weight(q)
        for address in (n["address"] for n in q["active_neighbors"]):
            parent=parents.get(address)
            if not parent or not any(x["key"]==q["key"] for x in parent["data"].get("sample") or ()):
                continue
            # One threshold per researcher and lead, so that asking again cannot change the answer. Only the scent can.
            if random.Random(parent["id"]+q["key"]).random()>=scent/(1.0+scent):
                continue
            identity=db.key(Path(out).name,"division",parent["id"],q["key"])
            row=db.enqueue(out,"division/"+identity,"investigation","harness",
                dict(sample=[q],question=description([q]),voluntary=True,daughter=address,identity=identity,perspective="complement",
                     why="Split off from @"+address+", where the scent is strong",
                     **({"track": q["track"]} if q.get("track") else {})),
                target="researcher_j"+str(int(identity[:14],16)+1),rank=3,gated=family_chair.human_review(out,cfg))
            if row["state"] not in db.FINAL:
                return row


def offer(out,cfg,messages,jobs,candidates,free,rng=RNG):
    """One draw per dispatch opportunity. No provider polling or background selector."""
    if (free<1 or settings.research_mode(cfg)!="hybrid" or db.read(out,"closure")
            or not db.read(out,"sitting").get("serial")):
        return
    # The opening is over for everyone else once a track exists to join, however long one opener keeps thinking.
    unopened=not any(t.get("phase") in ("probe","deepen") for t in track_store.all_tracks(out))
    if any(j["state"] not in db.FINAL and (j["kind"]=="reading" or unopened and j["data"].get("opening_peer")
           or j["kind"] in ("submit","pipeline","tight","loose") or j.get("pause")) for j in jobs):
        return
    # Keep the proposal list bounded. A pending decision never occupies a provider slot.
    proposals = [j for j in jobs if j["state"]=="approval" and j["data"].get("sample")]
    if len(proposals) >= free:
        return
    if growth:=sprout(out,cfg,messages,jobs,candidates,free,rng) or divide(out,cfg,messages,jobs,candidates,free):
        return growth
    # Keep human work, replies, checks, continuations, explicit peer starts and
    # Watchers ahead. Only new centrally commissioned research competes by lot.
    eligible=[j for j in candidates if commission(j)]
    priority=sum(1 for j in candidates if j not in eligible and not idle_sitting(j))
    if priority>=free:
        return
    if eligible and free<=priority+len(eligible) and not rng.choice([True,False]):
        return
    pool=offer_pool(out,cfg,messages,jobs)
    challenges=immune_leads(out,cfg,pool)
    if challenges and not any(j["target"]=="immune" and j["state"] not in db.FINAL for j in jobs):
        q=rng.choice(challenges)
        return db.enqueue(out,"challenge/"+q["edition"],"investigation","harness",
            dict(sample=[q],question=q["question"],voluntary=True,challenge_lead=True,
                 **({"track": q["track"]} if q.get("track") else {})),
            target="immune",rank=4,gated=family_chair.human_review(out,cfg))
    back=trail(out,cfg,jobs,pool)
    eligible_leads = fresh_leads(out,cfg,jobs,pool,rng)
    pool=[back[1]] if back else one_track(eligible_leads,rng)
    if not back:
        # A documented transfer may span two otherwise separate track samples.
        tracks = {q.get("track") for q in pool if q.get("track")}
        related = {q.get("related_track") for q in pool if q.get("connection") and q.get("related_track")}
        pool = pool + [q for q in eligible_leads if q not in pool and
                       (q.get("related_track") in tracks or q.get("track") in related)]
    # Split the shortlist across simultaneous draws without handing out the same question twice.
    slots=max(1,free-priority-len(eligible))
    choices=sample(pool,rng,min(4,max(1,(len(pool)+slots-1)//slots)))
    if not choices:
        return
    address=back[0] if back else participant(out,cfg,jobs,choices,rng)
    if back:
        pass
    elif address:
        choices=[q for q in choices if address not in q["declined"]]
    else:
        address=reusable_researcher(out,cfg,jobs,choices,rng)
    identity=db.key(Path(out).name,"open-questions",sorted(
        # Joining a busy question is a new draw, not the one its current investigator holds.
        (x["edition"],x["attempts"],x["declined"],sorted(n["address"] for n in x.get("active_neighbors",())))
        for x in choices))
    target=address or "researcher_j"+str(int(identity[:14],16)+1)
    choice_tracks = {x.get("track") for x in choices if x.get("track")}
    data=dict(sample=choices,question=description(choices),
              why="Independent exploration of public questions",voluntary=True,
              **({"returning": back[2]} if back else {}),
              **({"track": next(iter(choice_tracks))} if len(choice_tracks) == 1 else {}))
    if not back and any(q.get("theorem") for q in choices):
        data["perspective"] = "alternative"
    elif any(q.get("connection") for q in choices):
        data["perspective"] = "return"
    elif any(q.get("active_neighbors") for q in choices):
        data["perspective"] = "complement"
    if not address:
        data["identity"]=identity
    return db.enqueue(out,"opportunities/"+identity,"investigation","harness",data,
                      target=target,rank=4,gated=family_chair.human_review(out,cfg))

def schedule(out,cfg,messages,candidates,free,maintenance):
    from store import records as hybrid_evidence
    from store import jobs as network_mail
    from shared import family_capacity
    jobs=db.current_jobs(out,cfg)
    regular=[r for r in candidates if not network_mail.lane(r)
             and not (maintenance and hybrid_evidence.routine(r))]
    if not any(j["kind"]=="turn" and j["target"]=="strategist" and j.get("started") for j in jobs):
        return
    root=db.root(out)
    family_cfg=cfg if Path(out).resolve()==root else family_chair.config_for(root)
    slot=family_capacity.reserve(root/"research"/".capacity",settings.parallel(family_cfg)["max_concurrent_agents"])
    if not slot:
        return
    slot.close()
    draws=[]
    for _ in range(free):
        row=offer(out,cfg,messages,jobs,regular+draws,free)
        if not row or row["state"]!="ready":
            break
        draws.append(row)
        jobs.append(row)
    growing=lambda j: j["origin"].startswith(("sprout/","division/"))
    if draws or any(growing(j) for j in candidates):
        # A draw that wins the last slot precedes new central research, never
        # a continuation, foreground request, or a due maintenance job.
        # New branches and new cells also precede new assignments, and a founder's own ones wait their turn.
        sprouts=[j for j in [*candidates,*draws] if growing(j)]
        rest=[j for j in draws if not growing(j)]
        taken={j["target"] for j in sprouts}
        waiting=[j for j in candidates if j["target"] not in taken and not growing(j)]
        candidates[:]=([j for j in waiting if not yields(j) and not idle_sitting(j)]+sprouts
            +[j for j in waiting if yields(j) and not commission(j)]+rest
            +[j for j in waiting if commission(j) or idle_sitting(j)])


def idle_sitting(j):
    return j["target"]=="strategist" and j["data"].get("question")=="idle" and not j.get("started")


def commission(j):
    return (j["kind"]=="investigation" and j["actor"] in ("strategist","orchestrator")
            and not j.get("started") and not j.get("approved") and not j.get("interventions"))


def revalidate(out,job,messages):
    """A question may have been closed, edited, blocked by a track gate, or taken up while awaiting approval."""
    jobs=[j for j in db.rows(out) if j["id"]!=job["id"]]
    blocked_tracks = track_store.sampling_blocked_tracks(out, jobs=jobs)
    from store import immune as immune_store
    verified=verified_ids(out)
    leads=catalogue(out,messages)+standing_leads(out,track_store.sampling_advisories(out,jobs=jobs),jobs)
    current={x["revision"] for x in available(leads,jobs,network_events.records(out),messages=messages,
                                              opsonizations=immune_store.all_opsonizations(out),verified=verified)
             if not x.get("track") or x.get("track") not in blocked_tracks}
    original=job["data"]["sample"]
    remaining=[x for x in original if x["revision"] in current]
    if len(remaining)==len(original):
        return True
    with db.lock(out):
        saved=db.job(out,job["id"])
        if saved.get("started") or saved["state"]!="ready":
            return False
        if remaining:
            saved["data"].update(sample=remaining,question=description(remaining))
            if not any(q.get("theorem") for q in remaining):
                saved["data"].pop("perspective", None)
                if any(q.get("connection") for q in remaining):
                    saved["data"]["perspective"] = "return"
                elif any(q.get("active_neighbors") for q in remaining):
                    saved["data"]["perspective"] = "complement"
            if not any(q.get("track")==saved["data"].get("track") for q in remaining):
                saved["data"].pop("track",None)
        else:
            saved.update(state="withdrawn",result="Questions closed, revised or in progress elsewhere.")
        db.save(out,saved)
    return False


def description(choices):
    def _line(n, x):
        tag = f" [{x['track']} · {x['track_tension']}]" if x.get("track") and x.get("track_tension") else (f" [{x['track']}]" if x.get("track") else "")
        qid = f"({x['qid']}) " if x.get("qid") else ""
        return "ABCD"[n] + " " + qid + x["source"] + tag + " · " + x["question"]
    return ("Which of these can you bring closer to a proof of the whole theorem? "
            "Investigate directly and report what you proved, or exactly where the argument stops, or PASS.\n")+"\n".join(
        _line(n, x) for n, x in enumerate(choices))



"""Public Hybrid command language. Arguments never supply caller identity or receipts."""
import json
from pathlib import Path
import re
import shlex

import assignment_directory
import research_network as network
import board
import dialogue
import family_chair
import hybrid_store as db
import knowledge
import prompt_text
import subprojects as sp


BLOCK = re.compile(r"^```qed[ \t]*\r?\n(.*?)^```[ \t]*\r?$", re.M | re.S)
FIELDS = re.compile(r"^(question|statement|proof|context|focus|resume|why|success|stop_if|conditions|"
                    r"evidence|next|artifacts|obstruction|resume_when|claim|agenda|topic|sketch|facts|signal|"
                    r"established|test|failure|specialty):[ \t]*", re.M)
FLAGS = {"now","repeat","wake","exploratory","all-active-succeed","decision", "wait", "independent", "progress", "wait-only", "all", "any"}
OPTIONS = {"confidence","objective","replaces","panel","n", "seat", "depends", "refs", "await", "mode", "thread", "note", "with", "draft", "kind", "scope", "step"}
READS = network.QUERIES | {"mail","context","help","who","knowledge","graph","projects","history","board","status"}
PRIVATE = {"verify","adversarial","decompose","strategize","literature"}
RECORD = {"finding","note","checkpoint","observe"}
PUBLIC = {"post","ask","invite","reply","escalate","cannot-follow","ack","cancel","wait","thread"}
VERBS = network.ACTIONS | READS | PRIVATE | RECORD | PUBLIC | db.CONTROL | {"start","volunteer","park","resume","python","sql","pipeline","prove","milestone"}


def parse(text):
    head, _, body = text.strip().partition("\n")
    words = shlex.split(head, comments=False)
    if not words or words[0] not in VERBS:
        raise ValueError("Unknown command. Use help.")
    verb = words.pop(0)
    opts, args = {}, []
    while words:
        token = words.pop(0)
        if not token.startswith("--"):
            args.append(token)
            continue
        name = token[2:]
        if name in FLAGS:
            opts[name] = True
        elif name in OPTIONS and words and not words[0].startswith("--"):
            value = words.pop(0)
            if name == "with":
                value = [value]
                while words and not words[0].startswith("--"):
                    value.append(words.pop(0))
            opts[name] = int(value) if name in ("n","seat") else value
        else:
            raise ValueError("Unknown option or missing value: " + token)
    fields = {}
    if verb not in ("python","sql","note","post","reply","ask","invite","observe","milestone"):
        markers = list(FIELDS.finditer(body))
        for i, m in enumerate(markers):
            if m[1] in fields or m[1] in opts:
                raise ValueError("Repeated field " + m[1])
            fields[m[1]] = body[m.end():markers[i+1].start() if i+1 < len(markers) else None].strip()
    return verb, dict(args=args, body=body.strip(), **fields, **opts)


def extract(raw):
    commands = [m[1].strip() for m in BLOCK.finditer(raw)]
    return BLOCK.sub("",raw).strip(), commands


def guide(verb):
    if verb in network.ACTIONS | network.QUERIES:
        return prompt_text.load("hybrid/network#operations")
    if verb in ("mail","context"):
        return prompt_text.load("hybrid/help#lookups")
    if verb=="orchestrator":
        return prompt_text.load("hybrid/orchestrator")
    topic = {"verify":"verify","adversarial":"verify","project":"start","investigation":"start",
             "thread":"thread","seminar":"thread","interview":"thread","pollination":"thread",
             "prove":"consult","start":"start","milestone":"records"}
    section = topic.get(verb, "consult" if verb in PRIVATE else "records" if verb in RECORD else "board")
    return prompt_text.load("hybrid/help#" + section) if verb else prompt_text.load("hybrid/handbook")


def lookup(out, cfg, actor, verb, args):
    if verb in network.QUERIES:
        return network.query(out,verb,args)
    if verb == "help":
        return guide(args[0] if args else "")
    if verb == "who":
        import seminar
        return dict(seminar=seminar.estimate(seminar.agenda(out,cfg)), roles=dialogue.specialties(cfg, out), addresses=assignment_directory.describe(out),
                    roster=db.rows(out,"roster"), family=network.family_roster(out), human=db.profile(out,cfg))
    if verb == "projects":
        return [dict(project=p.name, question=sp.read(p/"problem.tex"),
                     children=[{k:r.get(k) for k in ("id","theorem","report","state","mode")}
                               for r in sp.requests(p)]) for p in knowledge.visible(out)]
    if verb == "history":
        if args and args[0].startswith("family/"):
            person=args[0][7:]
            seats={(r["project"],r["seat"]) for r in network.family_roster(out) if r["identity"]==person}
            return [dict(r,project=p.name) for p in knowledge.visible(out) for r in db.rows(p,"pages")
                    if (p.name,r["seat"]) in seats]
        return [r for r in db.rows(out,"pages") if r["seat"] == (args[0].lstrip("@") if args else actor) or (args and r["address"] == args[0].lstrip("@"))]
    if verb == "status":
        if not args:
            return settings_view(out,cfg)
        return [dict(id=r["id"], state=r["state"], reason=r.get("reason"), kind=r["kind"])
                for r in db.rows(out) if not args or r["id"] in args]
    if verb == "graph":
        return [item for item in knowledge.records(out) if item["kind"] == "dependencies"]
    if verb == "knowledge":
        if args[:1] == ["history"]:
            name = args[-1]
            return [v for p in knowledge.visible(out) for v in db.rows(p,"versions")
                    if name in (v["id"], p.name+"/"+v["id"])]
        return knowledge.search(out," ".join(args[1:] if args[:1] == ["search"] else args))
    posts = board.read_all(out)
    if args[:1] == ["thread"]:
        ids = {int(args[-1].lstrip("#TM"))}
        for m in posts:
            if m["reply_to"] in ids:
                ids.add(m["id"])
        return [m for m in posts if m["id"] in ids]
    if args[:1] == ["search"]:
        return [m for m in posts if " ".join(args[1:]).casefold() in m["text"].casefold()]
    return posts[-40:]


# Compact turns and retries find these markers; edit the prompt files freely, not these.
QUESTION = "# The question\n"
ANSWERS = "\n\n# What answers it and when to stop\n"


# Delivery bookkeeping, never mathematics: kept out of what an agent reads.
INTERNAL = {"chair_dispatch", "line", "execution", "delivery", "message", "message_from", "events", "receipt"}


def clean(value):
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items() if k not in INTERNAL and v not in (None, "", [], {})}
    if isinstance(value, list):
        return [clean(v) for v in value]
    return value


def sections(material):
    """Labelled material: text stays text, records stay compact JSON."""
    parts = []
    for key, value in clean(material).items():
        if isinstance(value, list) and value and all(isinstance(v, str) for v in value):
            value = "\n".join(value)
        body = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
        parts.append(f"## {key.replace('_', ' ').capitalize()}\n{body}")
    return "\n\n".join(parts)


def assemble(role, question, material, reference, private=False, asker=None):
    """One renderer for initial turns, isolated readings and restarts.
    A private packet stays exact JSON; a turn's material is labelled and free of delivery records."""
    header = prompt_text.load("hybrid/questions#" + role)
    if private:
        data = json.dumps(material, ensure_ascii=False, default=str)
        result = f"{QUESTION}{header}\n{question}\n{data}{ANSWERS}" + prompt_text.load("hybrid/questions#review")
    else:
        asked = f"{asker}: {question}\n\n" if asker and question else f"{question}\n\n" if question else ""
        answer = "return_orchestrator" if role == "orchestrator" else "return"
        result = (f"{QUESTION}{asked}Your standing question: {header}\n\n{sections(material)}{ANSWERS}"
                  + prompt_text.load("hybrid/questions#" + answer))
    return family_chair.without_meters(result + "\n\n# Reference\n" + reference)


def role_key(role):
    if role.startswith("strategist_"):
        return "panel"
    return {"strategist":"orchestrator","lemma_verifier":"detailed_verifier",
            "escalated_verifier":"detailed_verifier","loose_verifier":"detailed_verifier"}.get(role, role)


def settings_view(out,cfg):
    import settings
    parent=db.root(out)
    source=cfg if parent==Path(out).resolve() else family_chair.config_for(parent)
    return dict(limit=settings.parallel(source)["max_concurrent_agents"],
                queued_calls=len(list((parent/"research"/".capacity").glob("*.ticket"))),
                current=[dict(id=r["id"],state=r["state"],kind=r["kind"],who=r["target"],
                          question=r["data"].get("question")) for r in db.current_jobs(out,cfg) if r["state"] not in db.FINAL])


def mailbox(out, row, args=(), since=None):
    """Newest page plus an exclusive ID cursor. New arrivals cannot shift an older page.
    With since, every later message is listed under new, so a burst cannot bury one."""
    before=None
    if args:
        if len(args)!=2 or args[0]!="before" or not re.fullmatch(r"M?[1-9]\d*",args[1]):
            raise ValueError("Expected mail or mail before M123.")
        before=int(args[1].lstrip("M"))
    posts=[m for m in board.read_all(out) if (before is None or m["id"]<before)
           and (row["target"] in m["to"] or row["role"] in m["to"])]
    fresh=[m for m in posts if since is not None and m["id"]>since]
    posts=posts[:len(posts)-len(fresh)]
    page=posts[-30:]
    result=dict(mail=page, earlier=len(posts)-len(page),
                older=f"mail before M{page[0]['id']}" if len(posts)>len(page) else None)
    if since is not None:
        import hybrid_dispatch as dispatch
        # pending/delivered/acknowledged/answered: an updated file is not a read or a reply.
        result["new"]=[dict(m,receipt=db.read(out,dispatch.receipt(m["id"],row["target"])).get("state"))
                       for m in fresh]
    return result


def mail(out, row):
    return mailbox(out,row)["mail"]


def context(out, cfg, row, args):
    """Public reference material for this seat. Private reviews bypass this interface."""
    if list(args)==["teacher"]:
        return db.read(out if knowledge.independent(out) else db.root(out),"account")
    if list(args)==["recent"]:
        return knowledge.recent(out,4)
    if row["role"]!="strategist":
        raise ValueError("Available here: context teacher, context recent.")
    if list(args)==["family"]:
        return [dict(project=p.name, **{k:v for k,v in db.overview(p,cfg,include_profile=False).items()
                     if k in ("work","capacity","colleagues")}) for p in knowledge.visible(out)
                     if p==Path(out).resolve() or db.root(out)==Path(out).resolve()]
    if knowledge.independent(out):
        raise ValueError("Independent inquiry has local evidence only.")
    import hybrid_chair
    programme=dict(hybrid_chair.snapshot(out,cfg,db.folder(out),row["number"]))
    programme.pop("resources",None)
    programme["child_briefs"]=programme.pop("teacher",[])
    if not args:
        return sorted(set(programme) | {"family","teacher","recent"})
    if len(args)!=1 or args[0] not in programme:
        raise ValueError("Use context for the programme index.")
    return programme[args[0]]


def prompt(out, cfg, row):
    import roles, settings
    role=row["role"]
    data=row["data"]
    theorem=sp.read(Path(out,"problem.tex"))
    question=data.get("question") or data.get("body") or ""
    inputs={k:v for k,v in data.items() if k not in ("question","delivery","args")
            and not (k=="body" and (v==question or parse_fields(v,data)))}
    identity=next((r for r in db.rows(out,"roster") if r["seat"]==row["seat"]),{})
    if identity.get("specialty"):
        inputs["specialty"]=identity["specialty"]
    if identity.get("origin"):
        inputs["handoff"]=dict(origin=identity["origin"],history="history family/"+identity["identity"])
    interests=[r["text"] for r in network.records(out) if r["author"]==row["target"] and r["kind"]=="specialize"]
    if interests:
        inputs["interests"]=interests
    inbox=mailbox(out,row)
    profile=db.profile(out,cfg)
    material=dict(theorem=theorem,brief=board.brief(out),inputs=inputs,
                  latest=row.get("answers"),continuation=row.get("continuation"),
                  project=Path(out).name,human=profile)
    if inbox["mail"]:
        material["mail"]=dict(latest=inbox["mail"][-1]["id"],count=len(inbox["mail"])+inbox["earlier"])
    # Include a direct human instruction even when the caller has no shell.
    human=next((m for m in reversed(board.read_all(out)) if m["from"]=="human" and
              (row["target"] in m["to"] or role in m["to"]) and not m["context"].get("wrap_up")
              and not m["context"].get("contribute") and m["type"]!="event"),None)
    if human and human["text"]!=question and not any(e.get("message")==human for e in data.get("events",[])):
        material["last_director_post"]=dict(id=human["id"],text=human["text"])
    prior=row.get("conversation",[])[-4:]
    if prior:
        # A lookup result is already present under latest on its first return.
        material["prior"]=[dict(item) for item in prior]
        if material["latest"] and material["prior"][-1].get("effects")==material["latest"]:
            material["prior"][-1].pop("effects")
    mode=settings.research_mode(cfg)
    reference=[prompt_text.load("hybrid/network#orientation"),prompt_text.load("hybrid/opening#colleague",address=board.public_handle(row["target"]),
                                seat=row["seat"],mode=mode.title(),workspace=out)]
    if profile.get("available"):
        reference.append(prompt_text.load("hybrid/help#human"))
    if mode!="hybrid":
        reference.append(prompt_text.load("hybrid/help#leadership",leader="the Tight pipeline" if mode=="tight" else "one Loose Key Prover"))
    if role in roles.PROVERS:
        focused=not settings.research(cfg,out)["prover_residency"]
        reference.append(prompt_text.load("hybrid/opening#focused" if focused else "hybrid/opening#residency"))
    if role=="strategist" and not previous_sitting(out,row) and db.read(out,"migration"):
        import institution
        material["prior_research"]=institution.recall(out,question or theorem)
        material["previous_handoffs"]=[dict(id=m["id"],author=m["from"],text=m["text"])
            for m in board.read_all(out) if m["type"]=="answer" or board.address(m["from"])][-3:]
    if role=="strategist":
        # Tight's state is a lookup (context tight); a blocked pipeline or a result arrives as an event.
        # What changed is enough to start; the work list and records are lookups (status, context).
        material["changed"]=changes(out,row)
        material["action_number"]=row["number"]
        if change := teacher_change(out,row):
            material["teacher_account"]=change
        reference.append(prompt_text.load("hybrid/opening#orchestrator"))
    elif row.get("watch"):
        reference.append(prompt_text.load("hybrid/watch#"+row["watch"]))
        if row["watch"]=="teacher":
            material["previous_account"]=db.read(out if knowledge.independent(out) else db.root(out),"account")
    asker=None
    if data.get("message_from") and data.get("message"):
        asker=f"@{board.public_handle(data['message_from'])} asks (M{data['message']})"
    return assemble(role_key(role),question if question!=theorem else "",
                    {k:v for k,v in material.items() if v}, "\n".join(reference), asker=asker)


def previous_sitting(out,row):
    return max((r.get("started") or 0 for r in db.rows(out) if r.get("target")=="strategist"
                and r["id"]!=row.get("id") and r.get("started")),default=0)


def changes(out,row,limit=12):
    """One line per new result, question waiting on the Orchestrator and @human message since its last sitting."""
    from datetime import datetime
    last=previous_sitting(out,row)
    posts=[m for m in board.read_all(out) if datetime.strptime(m["ts"],"%Y-%m-%d %H:%M:%S").timestamp()>=last
           and m["type"]!="event"]
    answered={m.get("reply_to") for m in board.read_all(out) if m["from"]=="strategist"}
    lines=[]
    for m in posts:
        text=" ".join(m["text"].split())
        text=text[:140]+("…" if len(text)>140 else "")
        mine="strategist" in m["to"]
        if m["from"]=="human" and mine:
            lines.append(f"M{m['id']} @human: {text}")
        elif mine and m["type"]=="question" and m["id"] not in answered:
            lines.append(f"M{m['id']} @{board.public_handle(m['from'])} waits on you: {text}")
        elif m["type"]=="answer" or m["context"].get("research") or m["context"].get("record"):
            lines.append(f"M{m['id']} @{board.public_handle(m['from'])} reported: {text}")
    if len(lines)>limit:
        lines=lines[-limit:]+[f"…{len(lines)-limit} earlier: mail or board"]
    return lines


def teacher_change(out,row):
    """The Teacher's account only when it changed since the previous sitting or may be stale."""
    account=db.read(out if knowledge.independent(out) else db.root(out),"account")
    last=previous_sitting(out,row)
    if not account or not account.get("stale") and account.get("created",0)<=last:
        return None
    text=account.get("statement","")
    return dict(stale=bool(account.get("stale")),updated=account.get("created"),
                sources=len(account.get("sources",[])),inspect="context teacher",
                summary=text[:600]+("…" if len(text)>600 else ""),
                **({"warning":"A Bank entry it relied on was refuted or changed."} if account.get("stale") else {}))


def parse_fields(body, data):
    """Only suppress a raw command body if every line is represented in its parsed fields."""
    if not isinstance(body,str) or not FIELDS.match(body):
        return False
    fields=list(FIELDS.finditer(body))
    return all(data.get(m[1])==body[m.end():fields[i+1].start() if i+1<len(fields) else None].strip()
               for i,m in enumerate(fields))


def legacy(raw, role):
    """Read older replies without accepting a caller-supplied status or identity."""
    commands=[]
    for action in board.parse_response_posts(raw):
        if action.get("text"):
            commands.append("post "+" ".join(action.get("to") or [])+"\n"+action["text"])
    clean=board.strip_posts(raw).strip()
    match=re.fullmatch(r"```qed-([\w-]+)\s*\n(.*?)\n```",clean,re.S)
    try:
        data=json.loads(match[2] if match else clean)
    except ValueError:
        return clean,commands
    if not isinstance(data,dict):
        return clean,commands
    verb=match[1] if match else data.get("action") if role=="strategist" else None
    if not isinstance(verb,str):
        return clean,commands
    if verb in ("summon","ping","consult","brief"):
        name=str(data.get("to",""))
        if not re.fullmatch(r"@?\w+",name):
            return clean,commands
        command=("post "+name if verb=="brief" else "ask "+name+" --wait")
    elif verb in ("pollinate","interview","seminar"):
        command="thread open "+("pollination" if verb=="pollinate" else verb)
        data["agenda" if verb=="seminar" else "topic"]=data.get("question","")
    elif verb=="independent":
        command="strategize --independent"
    elif verb=="verify_memory":
        command="verify "+str(data.get("verification_source",""))
    elif verb in VERBS:
        command=verb
    else:
        return clean,commands
    fields="\n".join(k+": "+v for k,v in data.items() if isinstance(v,str) and FIELDS.fullmatch(k+":"))
    body=data.get("text") or (fields if verb not in ("pause","summon","consult","ping") else "") or data.get("question") or data.get("reason","")
    return "",commands+[command+"\n"+str(body)]

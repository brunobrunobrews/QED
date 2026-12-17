"""Public Hybrid command language. Arguments never supply caller identity or receipts."""
import json
from pathlib import Path
import re
import shlex

import assignment_directory
import board
import dialogue
import family_chair
import hybrid_store as db
import knowledge
import prompt_text
import subprojects as sp


BLOCK = re.compile(r"^```qed[ \t]*\r?\n(.*?)^```[ \t]*\r?$", re.M | re.S)
FIELDS = re.compile(r"^(question|statement|proof|context|focus|resume|why|success|stop_if|conditions|"
                    r"evidence|next|artifacts|obstruction|resume_when|claim|agenda|topic|sketch|facts|signal):[ \t]*", re.M)
FLAGS = {"decision", "wait", "independent", "progress", "wait-only", "all", "any"}
OPTIONS = {"n", "seat", "depends", "refs", "await", "mode", "thread", "note", "with"}
READS = {"help","who","knowledge","graph","projects","history","board","status"}
PRIVATE = {"verify","adversarial","decompose","strategize","literature"}
RECORD = {"finding","note","checkpoint","observe"}
PUBLIC = {"post","ask","invite","reply","escalate","cannot-follow","ack","cancel","wait","thread"}
VERBS = READS | PRIVATE | RECORD | PUBLIC | db.CONTROL | {"start","volunteer","park","resume","python","sql","pipeline","prove"}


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
    if verb not in ("python","sql","note","post","reply","ask","invite","observe"):
        markers = list(FIELDS.finditer(body))
        for i, m in enumerate(markers):
            if m[1] in fields:
                raise ValueError("Repeated field " + m[1])
            fields[m[1]] = body[m.end():markers[i+1].start() if i+1 < len(markers) else None].strip()
    return verb, dict(args=args, body=body.strip(), **fields, **opts)


def extract(raw):
    commands = [m[1].strip() for m in BLOCK.finditer(raw)]
    return BLOCK.sub("",raw).strip(), commands


def guide(verb):
    topic = {"verify":"verify","adversarial":"verify","project":"start","investigation":"start",
             "thread":"thread","seminar":"thread","interview":"thread","pollination":"thread",
             "prove":"consult","start":"start"}
    section = topic.get(verb, "consult" if verb in PRIVATE else "records" if verb in RECORD else "board")
    return prompt_text.load("hybrid/help#" + section) if verb else prompt_text.load("hybrid/handbook")


def lookup(out, cfg, actor, verb, args):
    if verb == "help":
        return guide(args[0] if args else "")
    if verb == "who":
        import seminar
        return dict(seminar=seminar.estimate(seminar.agenda(out,cfg)), roles=dialogue.specialties(cfg, out), addresses=assignment_directory.describe(out),
                    roster=db.rows(out,"roster"), human=db.profile(out,cfg))
    if verb == "projects":
        return [dict(project=p.name, question=sp.read(p/"problem.tex"),
                     children=[{k:r.get(k) for k in ("id","theorem","report","state","mode")}
                               for r in sp.requests(p)]) for p in knowledge.family(out)]
    if verb == "history":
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
            return [v for p in knowledge.family(out) for v in db.rows(p,"versions")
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


def assemble(role, question, material, reference, private=False):
    """One renderer for initial turns, isolated readings and restarts."""
    header = prompt_text.load("hybrid/questions#" + role)
    data = json.dumps(material, ensure_ascii=False, default=str)
    result = (f"# The question\n{header}\n{question}\n{data}\n\n"
              "# What answers it and when to stop\n" +
              prompt_text.load("hybrid/questions#" + ("review" if private else "return")) +
              "\n\n# Reference\n" + reference)
    return family_chair.without_meters(result)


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


def mail(out, row):
    """The latest Board messages to this seat's address or role: its prompt mail and live inbox."""
    return [m for m in board.read_all(out) if row["target"] in m["to"] or row["role"] in m["to"]][-30:]


def prompt(out, cfg, row):
    role = row["role"]
    seat = row["seat"]
    data = row["data"]
    question = data.get("question") or data.get("body") or sp.read(Path(out,"problem.tex"))
    address = row["target"]
    material = dict(theorem=sp.read(Path(out,"problem.tex")), brief=board.brief(out),
                    inputs=data, latest=row.get("answers",[]), continuation=row.get("continuation"), prior=row.get("conversation",[])[-4:],
                    notebook=lookup(out,cfg,seat,"history",[])[-4:],
                    mail=board.format_messages(mail(out, row)), project=Path(out).name,
                    human=db.profile(out,cfg), teacher=db.read(db.root(out),"account"),
                    capacity=settings_view(out,cfg),recent=knowledge.recent(out,4))
    reference = prompt_text.load("hybrid/handbook")
    if material["human"].get("available"):
        reference += "\n" + prompt_text.load("hybrid/help#human")
    import roles, settings
    mode=settings.research_mode(cfg)
    if mode!="hybrid":
        reference+="\n"+prompt_text.load("hybrid/help#leadership",leader="the Tight pipeline" if mode=="tight" else "one Loose Key Prover")
    if role in roles.PROVERS:
        focused=not settings.research(cfg,out)["prover_residency"]
        reference += "\n" + prompt_text.load("shared/focused_prover" if focused else "shared/residency")
    reference += f"\nAddress @{board.public_handle(address)}, colleague {seat}. Workspace {out}."
    if role == "strategist":
        import hybrid_chair
        material["programme"] = hybrid_chair.snapshot(out,cfg,db.folder(out),row["number"])
        material["programme"].pop("resources",None)
        material["family"] = [dict(project=p.name, **{k:v for k,v in db.overview(p,cfg,include_profile=False).items()
                              if k in ("work","capacity","colleagues")}) for p in knowledge.family(out)
                              if p == Path(out).resolve() or db.root(out) == Path(out).resolve()]
        reference += "\n" + prompt_text.load("hybrid/orchestrator")
    elif row.get("watch"):
        reference += "\n" + prompt_text.load("hybrid/watch#" + row["watch"])
    return assemble(role_key(role),question,material,reference)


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

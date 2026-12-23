"""Offline Hybrid record preview and opt-in migration. Never starts a provider."""
import argparse
import json
from pathlib import Path
import sys
import time

if __package__ in (None, ""):
    _code_dir = str(Path(__file__).resolve().parents[1])
    if _code_dir not in sys.path:
        sys.path.insert(0, _code_dir)

from shared import board
from store import jobs as db
from shared import knowledge
from shared import lemma_bank
from shared import subprojects as sp


def repair_imports(project):
    """Reissue unfinished legacy imports only. Never replay a historical Board command."""
    pages = {p["id"]:p for p in db.rows(project, "pages") if "index" in p.get("data",{})
             and not p["data"].get("checkpoint")}
    if pages:
        for msg in board.read_all(project):
            ctx = msg.get("context") or {}
            page = pages.get(ctx.get("chair_dispatch"))
            if (page and ctx.get("record") == "checkpoint" and ctx.get("research")
                    and not ctx.get("derived") and not msg["to"] and msg["from"] == page.get("address")):
                try:
                    knowledge.remember_checkpoint(project, msg["from"], page["data"], page["id"],
                        page["data"].get("track",""), created=page.get("created"), cursor=msg["id"])
                except ValueError:
                    continue  # Preserve partial historical notes without guessing missing fields.
    # Older migrations used archived for "queued". Keep that legacy index for
    # inspection only. Completion is derived from source-specific receipts.
    previous = db.read(project,"migration")
    if previous.get("archived"):
        previous.setdefault("legacy_archived",{}).update(previous.pop("archived"))
        db.write(project,"migration",previous)
    for signal in db.rows(project, "signals"):
        if not signal.get("retrospective"):
            continue
        source = signal["source"]
        if db.read(project, "imports/" + db.key(source)):
            continue
        material = signal.get("material") or {}
        if isinstance(material,dict) and (material.get("to") or str(material.get("action")) in db.PRIVATE):
            db.write(project,"imports/"+db.key(source),dict(source=source, state="excluded", created=time.time()))
            db.write(project,signal["id"],dict(signal,issued="excluded"))
            continue
        job = None
        if signal.get("issued"):
            job = db.job(project, signal["issued"])
            if job and job["state"] not in db.FINAL:
                continue
        if signal["target"] == "extractor" or (signal.get("issued") and (not job or job["state"] == "done")):
            signal.update(target="synthesizer",retry=signal.get("retry",0)+1)
            signal.pop("issued", None)
            db.write(project, signal["id"], signal)


def finish_import(out, row, text):
    """Keep retrospective evidence provisional. A history reading cannot replace live STATE."""
    sources = row["data"].get("sources", [])
    if not row["data"].get("retrospective"):
        return False
    answer = text.strip()
    if not answer:
        return True
    notes = {}
    try:
        findings = json.loads(answer.removeprefix("```json").removesuffix("```").strip())
    except ValueError:
        findings = None
    if isinstance(findings, list):
        for item in findings:
            if not isinstance(item,dict) or item.get("source") not in sources:
                continue
            core = {k:item[k].strip() for k in ("claim","conditions","evidence")
                    if isinstance(item.get(k),str) and item[k].strip()}
            if len(core) != 3:
                continue
            if item.get("dependencies"):
                core["dependencies"] = item["dependencies"]
            name = "note-extracted-" + db.key(core["claim"], core["conditions"], core["evidence"], core.get("dependencies"))
            path = knowledge.folder(out) / (name + ".json")
            with db.lock(out):
                existing = sp.read_object(path)
                refs = list(dict.fromkeys([*existing.get("sources", []),item["source"]]))
                sp.write(path,dict(existing or core, sources=refs, status="provisional", actor="synthesizer",
                                   retrospective=True))
            notes.setdefault(item["source"], []).append(name)
    elif not answer.upper().startswith("PASS"):
        name = "note-retrospective-" + db.key(sources)
        sp.write(knowledge.folder(out)/(name+".json"), dict(claim=answer, conditions="Historical synthesis",
                 actor="synthesizer", status="provisional", sources=sources, retrospective=True))
        notes = {src:[name] for src in sources}
    for src in sources:
        ids = notes.get(src, [])
        db.write(out,"imports/"+db.key(src),dict(source=src, job=row["id"], records=ids,
                 state="recorded" if ids else "reviewed",created=time.time()))
    return True


def migrate(out, *, apply=False, retrospective=False):
    root=Path(out).resolve(strict=True)
    if not (root/"problem.tex").is_file():
        raise ValueError("Choose an existing project directory.")
    result={}
    from hybrid import opening as research_network
    for project in knowledge.family(root):
        previous=db.read(project,"migration")
        journal=[p for p in db.folder(project).glob("*.json") if p.stem.isdigit()]
        messages=board.read_all(project)
        sources={}
        for m in messages:
            if m.get("to") or m.get("context",{}).get("withdrawn") or m.get("context",{}).get("wrap_up") or m.get("context",{}).get("listener"):
                continue
            sources["M"+str(m["id"])]=m
        for path in journal+list((project/"research").glob("*.json")):
            if path.is_symlink() or (not path.stem.isdigit() and not path.name.startswith(
                  ("note-","checkpoint-","teacher-","graph-","finding-"))):
                continue
            value=sp.read_object(path)
            if (value.get("retrospective") or str(value.get("kind")) in db.PRIVATE
                    or str(value.get("action")) in db.PRIVATE):
                continue
            if value.get("done") or not path.stem.isdigit():
                sources[path.stem]=value
        for record in lemma_bank.load(str(project)):
            sources[record["id"]]=record
        boundary=previous.get("board",messages[-1]["id"] if messages else 0)
        receipt=dict(schema=2,board=boundary,journal=max([int(p.stem) for p in journal]+[0]),
                     revisions={k:db.key(v) for k,v in sources.items()},
                     legacy_archived={**previous.get("legacy_archived",{}),**previous.get("archived",{})},pending=[p.stem for p in journal if
                         not sp.read_object(p).get("done")])
        if apply:
            if retrospective:
                repair_imports(project)
                for k,v in sources.items():
                    rev=receipt["revisions"][k]
                    source=project.name+"/"+k+"@"+rev
                    if db.read(project,"imports/"+db.key(source)):
                        continue
                    token="signals/"+db.key(source,"synthesizer")
                    if not db.read(project,token) and not db.read(project,"signals/"+db.key(source,"extractor")):
                        db.write(project,token,dict(id=token,source=source,created=time.time(),
                                   material=v,target="synthesizer",retrospective=True))
            for n in receipt["pending"]:
                path=db.folder(project)/(n+".json")
                record=sp.read_object(path)
                if record.get("action")=="rescue":
                    sp.write(path,dict(record,done=True,result="Retired legacy rescue during migration."))
            db.write(project,"migration",receipt)
        imports = db.rows(project,"imports")
        result[project.name]=dict(network_schema=2,identities=research_network.migrate(project,apply),board=boundary,sources=len(sources),pending=receipt["pending"],
                                  queued_revisions=sum(1 for x in db.rows(project,"signals") if x.get("retrospective")
                                  and not db.read(project,"imports/"+db.key(x["source"]))),
                                  reviewed_revisions=sum(x["state"]=="reviewed" for x in imports),
                                  recorded_revisions=sum(x["state"]=="recorded" for x in imports),
                                  excluded_revisions=sum(x["state"]=="excluded" for x in imports),applied=apply)
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project",type=Path)
    parser.add_argument("--apply",action="store_true",help="Preserve journal and record source boundaries.")
    parser.add_argument("--retrospective",action="store_true",help="Queue evidence extraction for the next run.")
    args=parser.parse_args()
    print(json.dumps(migrate(args.project,apply=args.apply,retrospective=args.retrospective),indent=2))

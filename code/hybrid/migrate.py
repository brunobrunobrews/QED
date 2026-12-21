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
from modes.tight import institution
from shared import knowledge
from shared import lemma_bank
from shared import subprojects as sp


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
            if m.get("context",{}).get("wrap_up"):
                continue
            sources["M"+str(m["id"])]=m
        for path in journal+list((project/"research").glob("*.json")):
            if path.is_symlink() or (not path.stem.isdigit() and not path.name.startswith(
                  ("note-","checkpoint-","teacher-","graph-","finding-"))):
                continue
            value=sp.read_object(path)
            if value.get("done") or not path.stem.isdigit():
                sources[path.stem]=value
        for record in lemma_bank.load(str(project)):
            sources[record["id"]]=record
        boundary=previous.get("board",messages[-1]["id"] if messages else 0)
        receipt=dict(schema=2,board=boundary,journal=max([int(p.stem) for p in journal]+[0]),
                     revisions={k:db.key(v) for k,v in sources.items()},
                     archived=previous.get("archived",{}),pending=[p.stem for p in journal if
                         not sp.read_object(p).get("done")])
        if apply:
            if retrospective:
                for k,v in sources.items():
                    rev=receipt["revisions"][k]
                    if receipt["archived"].get(k)==rev:
                        continue
                    source=project.name+"/"+k+"@"+rev
                    token="signals/"+db.key(source,"extractor")
                    if not db.read(project,token):
                        db.write(project,token,dict(id=token,source=source,created=time.time(),
                                   material=v,target="extractor",retrospective=True))
                    receipt["archived"][k]=rev
            for n in receipt["pending"]:
                path=db.folder(project)/(n+".json")
                record=sp.read_object(path)
                if record.get("action")=="rescue":
                    sp.write(path,dict(record,done=True,result="Retired legacy rescue during migration."))
            db.write(project,"migration",receipt)
        result[project.name]=dict(network_schema=2,identities=research_network.migrate(project,apply),board=boundary,sources=len(sources),pending=receipt["pending"],
                                  queued_revisions=len(receipt["archived"]),applied=apply)
    if apply:
        institution.consolidate(root)
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project",type=Path)
    parser.add_argument("--apply",action="store_true",help="Preserve journal and record source boundaries.")
    parser.add_argument("--retrospective",action="store_true",help="Queue evidence extraction for the next run.")
    args=parser.parse_args()
    print(json.dumps(migrate(args.project,apply=args.apply,retrospective=args.retrospective),indent=2))

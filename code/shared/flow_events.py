"""Public action metadata only. Never record model reasoning, prompts, results or shell arguments."""
import contextvars
import json
import re
import threading
import time
import uuid
from pathlib import Path

scope=contextvars.ContextVar("flow_call",default=None)
_lock=threading.Lock()


def emit(out,actor,tool,label,phase="done",call=""):
    if not out or not actor or (call or "").startswith(("private_","probe","smoke","handoff_")):
        return
    try:
        path=Path(out,"research","flow-actions.jsonl")
        item=dict(at=time.time(),id=uuid.uuid4().hex,actor=actor,tool=tool,label=label,phase=phase,call=call)
        with _lock:
            path.parent.mkdir(exist_ok=True)
            if not path.is_symlink():
                with path.open("a",encoding="utf8") as f:
                    f.write(json.dumps(item,ensure_ascii=False)+"\n")
    except (OSError,ValueError,TypeError):
        pass  # Visualization must never abort a provider call.


def command(out,actor,text,phase,call=""):
    head=text.strip().partition("\n")[0]
    verb=head.split(" ",1)[0]
    safe={"context","help","board","mail","history","status","who","projects","network","what-if","requires","affects","gaps"}
    label=head if verb in safe and re.fullmatch(r"[\w @./:-]+",head) else verb
    emit(out,actor,"QED",label,phase,call)


def provider(line):
    if not scope.get():
        return
    out,actor,call=scope.get()
    try:
        data=json.loads(line)
        event=data.get("type")
        item=data.get("item") or {}
        if event in ("assistant","user"):
            for block in data.get("message",{}).get("content",[]):
                if isinstance(block,dict) and block.get("type")=="tool_use":
                    name=block.get("name")
                    emit(out,actor,name if name in ("Read","Write","Edit","Bash","Grep","Glob","WebFetch","WebSearch") else "Tool","tool request","started",call)
                if isinstance(block,dict) and block.get("type")=="tool_result":
                    emit(out,actor,"Tool","tool result","failed" if block.get("is_error") else "done",call)
        elif event in ("item.started","item.completed"):
            kind=item.get("type")
            phase="started" if event=="item.started" else "failed" if item.get("exit_code") or item.get("status")=="failed" else "done"
            if kind=="command_execution":
                # Report only recognized executables, never arbitrary shell content.
                names=re.findall(r"\b(?:python3?|node|rg|git|Get-Content|Get-ChildItem|Select-String|pytest|npm|bash|pwsh|powershell|cat|ls|echo|mkdir|cmd)\b",item.get("command",""),re.I)
                scripts=re.findall(r"(?<![\w./-])(?:tmp/)?[a-zA-Z0-9_-]+\.(?:js|py|ts|rs|cpp)\b",item.get("command",""))
                emit(out,actor,"Bash"," · ".join(dict.fromkeys(names+scripts)) or "Shell command",phase,call)
            elif kind=="file_change":
                for file in item.get("changes",[]):
                    emit(out,actor,"Write",file.get("kind","edit")+" · "+Path(file["path"]).name,phase,call)
            elif kind in ("web_search","mcp_tool_call","collab_tool_call","image_view","dynamic_tool_call"):
                emit(out,actor,"WebSearch" if kind=="web_search" else "Tool",kind.replace("_"," "),phase,call)
        elif event in ("tool_use","tool_result","tool_call","tool_response"):
            emit(out,actor,"Tool",event.replace("_"," "),"started" if event in ("tool_use","tool_call") else "done",call)
    except (ValueError,KeyError,TypeError,AttributeError):
        return


def read(out):
    root=Path(out)
    path=root/"research"/"flow-actions.jsonl"
    events=[]
    if path.is_file() and not path.is_symlink():
        try:
            with path.open(encoding="utf8") as f:
                for line in f:
                    try:
                        e=json.loads(line)
                        if isinstance(e,dict) and isinstance(e.get("at"),(float,int)) and all(isinstance(e.get(k),str) for k in ("id","actor","tool","label","phase")):
                            events.append(e)
                    except ValueError:
                        continue
        except (OSError,UnicodeError):
            pass
    # Includes work started before event recording was available. No attribution by guesswork.
    tmp=root/"tmp"
    if tmp.is_dir() and not tmp.is_symlink():
        for f in tmp.iterdir():
            try:
                if f.is_symlink() or not f.is_file() or f.suffix.lower() not in (".js",".py",".md",".tex",".ts",".csv",".json",".txt",".cpp",".rs",".sql"):
                    continue
                stamp=f.stat().st_mtime
                events.append(dict(at=stamp,id=f.name+"@"+str(stamp),actor="workspace",tool="File",
                                   label="tmp/"+f.name,phase="observed"))
            except OSError:
                continue
    return sorted(events,key=lambda e:e["at"])

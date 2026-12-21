"""Human guidance and agent-reported progress for a single Hybrid decision."""
import json
from pathlib import Path
import re
import time

from shared import locks
from shared import prompt_text
from shared import subprojects as sp

# Call names say who and what, never the mode; hybrid_ is the name older runs used.
CALL = re.compile(r"(?:turn|hybrid)_strategist_([1-9][0-9]{0,8})")
KINDS = ("message", "decision", "delegate")


def path(out, n):
    if type(n) is not int or not 0 < n <= 999999999:
        raise ValueError("Invalid decision number.")
    root = Path(out).resolve()
    file = root / "research" / "hybrid" / "guidance" / f"{n}.json"
    if file.resolve() != file:
        raise ValueError("Invalid guidance location.")
    return file


def _update(out, n, fn):
    file = path(out, n)
    file.parent.mkdir(parents=True, exist_ok=True)
    with locks.FileLock(str(file) + ".lock"):
        row = locks.read_json(file) if file.exists() else dict(number=n, messages=[], progress=[], tools={})
        fn(row)
        sp.write(file, row)
        return row


def start(out, n, run):
    # An interrupted decision can resume with its own correspondence.
    def begin(row):
        row.update(run=run, open=True)
    _update(out, n, begin)


def _ack(row, ids):
    if isinstance(ids, list):
        seen = {k for k in ids if type(k) is int}
        for m in row["messages"]:
            if m["id"] in seen:
                m["acknowledged"] = True


def finish(out, n, ids=None):
    def close(row):
        row["open"] = False
        _ack(row, ids)
    _update(out, n, close)


def send(out, n, run, kind, text, *, board_id=None):
    if kind not in KINDS or not isinstance(text, str) or (kind == "message" and not text.strip()):
        raise ValueError("Choose a request and include a message when writing to the Orchestrator.")
    if kind != "message":
        text = prompt_text.load("tight/orchestrator/intervention#" + kind) + "\n" + text
    def post(row):
        if not run or not row.get("open") or row.get("run") != run:
            raise ValueError("That decision is no longer active. Refresh Activity.")
        row["messages"].append(dict(id=len(row["messages"])+1, kind=kind,
                                    text=text.strip(), at=time.time(), acknowledged=False))
        if board_id is not None:
            row["messages"][-1]["board_id"] = board_id
    return _update(out, n, post)


def answered(out, n, board_ids):
    def mark(row):
        for message in row["messages"]:
            if message.get("board_id") in board_ids:
                message["acknowledged"] = True
    _update(out, n, mark)


def progress(out, n, update):
    if not isinstance(update, dict) or not isinstance(update.get("subject"),str) or not update["subject"].strip():
        return "Include a nonempty subject."
    def add(row):
        _ack(row, update.get("acknowledged"))
        row["progress"].append(dict(subject=update["subject"].strip(), at=time.time()))
    _update(out,n,add)
    return "Activity updated. Continue the same decision."


def count_tool(out, n, tool):
    def count(row):
        totals = row["tools"]
        totals[tool] = totals.get(tool, 0) + 1
    _update(out,n,count)


def instructions(out, n):
    row = sp.read_object(path(out,n))
    pending = [m for m in row.get("messages",[]) if not m.get("acknowledged")]
    return prompt_text.load("tight/orchestrator/intervention#live", number=n,
                            pending=json.dumps(pending,ensure_ascii=False)) + "\n" + prompt_text.load(
                                "shared/live_reply#instructions", field="board_id")


def view(out, n):
    row = sp.read_object(path(out,n))
    return {k:row[k] for k in ("number","messages","progress","tools","open") if k in row}


def active(out, beat):
    if not beat.get("decision_guidance") or beat.get("ended"):
        return None
    for call in beat.get("active", []):
        match = CALL.fullmatch(call.get("call",""))
        if match and (call.get("activity") or {}).get("mode") == "hybrid":
            n = int(match[1])
            row = sp.read_object(path(out,n))
            if row.get("open") and row.get("run") == beat.get("switch_run"):
                return dict(view(out,n), run=beat["switch_run"], started=call.get("started"))

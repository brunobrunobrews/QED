"""Assignment-scoped Board delivery. A listener is never a request to start a model."""
from contextlib import contextmanager
from contextvars import ContextVar
import json
import os
from pathlib import Path
import re
import uuid

from shared import board
from shared import decision_inbox
import launch_guard
from shared import locks
from shared import prompt_text
from shared import subprojects as sp


CURRENT = ContextVar("board_current_listener", default=None)
CHAT = ContextVar("board_chat_listener", default=None)
NAME = re.compile(r"[0-9a-f]{32}\.json")


def folder(root):
    base = Path(root).resolve()
    path = base/"board"/"live"
    if path.resolve() != path:
        raise ValueError("Invalid Board inbox directory.")
    path.mkdir(parents=True, exist_ok=True)
    return path


def lock(root):
    return locks.FileLock(str(folder(root)/".lock"))


def register(root, run, address, *, question=None, workspace=None):
    """Caller holds the project mail lock, including while reserving an idle reply."""
    file = folder(root)/(uuid.uuid4().hex+".json")
    # A Tight request inside Loose has a narrower workspace. Keep its inbox
    # inside that workspace, with only a lookup record at the project root.
    if workspace and workspace != Path(root).resolve():
        local = folder(workspace)/file.name
        sp.write(file, dict(workspace=workspace.relative_to(Path(root).resolve()).as_posix()))
        file = local
    sp.write(file, dict(run=run, address=address, pid=os.getpid(), question=question,
                        receipt=uuid.uuid4().hex, messages=[]))
    return file


def close(root, file):
    if file:
        with lock(root):
            file.unlink(missing_ok=True)
            index = folder(root)/file.name
            if index != file:
                index.unlink(missing_ok=True)


def active(root, run):
    for file in folder(root).glob("*.json"):
        if not NAME.fullmatch(file.name) or file.resolve()!=file:
            continue
        row = sp.read_object(file)
        if "workspace" in row:
            base = Path(root).resolve()
            workspace = base / str(row["workspace"])
            if workspace.resolve() != workspace or not workspace.is_relative_to(base):
                continue
            file = workspace/"board"/"live"/file.name
            if file.resolve() != file:
                continue
            row = sp.read_object(file)
        address, pid = row.get("address"), row.get("pid")
        if (row.get("run") == run and isinstance(address, str) and isinstance(row.get("messages"), list)
                and board.base_handle(address) in board.ROLES and type(pid) is int and pid > 0
                and launch_guard.alive(pid)):
            yield file, row


def identity(call, job):
    from shared import model_runner
    from shared import roles
    if call.endswith("_subagent"):
        return "subagent"
    if call.endswith("_escalated"):
        return "escalated_verifier"
    if re.fullmatch(r"strategist_1_(map|expand|reframe)", call):
        return "strategist"
    exact = board.address(job.get("address")) or board.address(call)
    role = job.get("handle") or model_runner._board_handle_for_call(call)
    return exact or roles.activity_handle(role)


def guidance(file):
    row = sp.read_object(file)
    if not row:
        return ""
    return "\n\n" + prompt_text.load("shared/live_mail", name=file.name,
        messages=json.dumps(row["messages"], ensure_ascii=False)) + "\n" + prompt_text.load(
            "shared/live_reply#instructions", field="id")


@contextmanager
def listen(named, job):
    """Keep a single address through workspace tool steps, consultations and retries."""
    from shared import model_runner
    name = named.get("call_name") or ""
    if name.startswith("board_chat_"):
        yield CHAT.get()
        return
    root, run = model_runner.run_dir(), model_runner.run_id()
    cwd = named.get("working_dir")
    if (not root or not run or not cwd
            or (job.get("mode") == "hybrid" and decision_inbox.CALL.fullmatch(name))
            or name.startswith(("private_", "exchange_")) or job.get("guest")):
        yield None
        return
    address = identity(name,job)
    workspace = Path(cwd).resolve()
    if board.base_handle(address) not in board.ROLES or not workspace.is_relative_to(Path(root).resolve()):
        yield None
        return
    with lock(root):
        file = register(root, run, address, workspace=workspace)
    try:
        yield file
    finally:
        close(root, file)


def deliver(file, row, message):
    """Only the Harness writes the file. The Board retains the original after exit."""
    row["messages"].append(dict(id=message["id"], text=message["text"], reply_to=message.get("reply_to")))
    sp.write(file,row)


def collect(root, file, number, response):
    """Record replies on the owning project's Board before parsing the work."""
    cleaned, replies = board.split_human_replies(response)
    if not replies:
        return response, None

    decision = number is not None
    row = decision_inbox.view(root, number) if decision else sp.read_object(file)
    sender = "strategist" if decision else row.get("address")
    key = "board_id" if decision else "id"
    delivered = {m[key] for m in row.get("messages", []) if key in m}
    answered = set()
    # Separately listening agents can share a role handle. Each may answer.
    listener = f"decision-{number}" if decision else row.get("receipt", file.stem)
    originals = {m["id"]: m for m in board.read_all(root) if m["from"] == "human"}
    for reply in replies:
        msg_id = reply["reply_to"]
        original = originals.get(msg_id)
        if not sender or not original:
            continue
        # A provider may also answer an earlier directed brief in its prompt.
        # An Activity request ID is local to a decision, never a Board ID.
        if msg_id == row.get("question"):
            # The server already posts the initial chat answer and runs its
            # controls. Accept a fenced answer there without posting it twice.
            cleaned = cleaned or reply["text"]
            continue
        directed = set(original.get("to", ())).intersection((sender, board.base_handle(sender)))
        if msg_id not in delivered and (decision or row.get("question") or not directed):
            continue
        board.post(root, sender, reply["text"], to=["human"], type="answer",
                   refs=reply["refs"], reply_to=msg_id, parse_mentions=False,
                   context={"live_chat": True, "live_reply": listener})
        answered.add(msg_id)
    if answered and decision:
        decision_inbox.answered(root, number, answered)
    elif answered:
        # Reload under the delivery lock so a simultaneous follow-up survives.
        with lock(root):
            latest = sp.read_object(file)
            for msg in latest.get("messages", []):
                if msg["id"] in answered:
                    msg["answered"] = True
            if latest:
                sp.write(file, latest)
    return cleaned, sorted(answered)


async def run_turn(runner, call, file, decision):
    """A reply alone is an interim turn. A reply with work needs no extra call."""
    from shared import model_runner
    from shared import safe_stop
    number = int(decision[1]) if decision else None
    root = (file.parents[2] if file and CHAT.get() == file else
            call["working_dir"] if decision else model_runner.run_dir())
    prompt = call["prompt"]
    from hybrid import mailbox as qed_mailbox
    # The listener still records delivery; a call with a live mailbox reads the same messages there.
    shown = file and not qed_mailbox.attached(call)
    while True:
        token = CURRENT.set(file)
        try:
            result = await runner(**dict(call, prompt=prompt + (guidance(file) if shown else "")))
        finally:
            CURRENT.reset(token)
        result, answered = collect(root, file, number, result)
        if answered is None or result:
            return result
        await safe_stop.checkpoint()
        prompt += "\n" + prompt_text.load("shared/live_reply#continue",
                                           posted=json.dumps(answered))

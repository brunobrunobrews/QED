#!/usr/bin/env python3
"""Shared agent board: one place where every agent, the orchestrator and the
user can post messages and @mention each other.

Storage lives in ``<output_dir>/board/``:

- ``board.jsonl``  append-only log, one JSON message per line (source of truth)
- ``BOARD.md``     human-readable view, regenerated after every post
- ``cursors.json`` last message id each handle has seen

A message is ``{id, ts, from, to, type, refs, reply_to, text, context}``.
``to`` lists handles; mentions written as ``@handle`` in the text are added
automatically. Group handles (``@architect``, ``@worker``, ``@verifiers``,
``@all``) expand to their members, and ``@manager`` / ``@gerente`` reach the
orchestrator, which routes escalations to the regulator.

Agents run inside ``claude -p`` sessions and use the CLI below from Bash::

    python board.py post --dir OUT --from detail_prover --to regulator \\
        --type escalation --refs STEP3 <<'EOF'
    STEP3 is false: counterexample ...
    EOF
    python board.py read --dir OUT --for detail_prover

The pipeline uses the Python API (:func:`post`, :func:`unread_for`, ...).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime

ROLES = (
    "orchestrator", "human",
    "literature_survey", "strategist", "strategy_judge", "decomposer", "key_prover", "detail_prover",
    "single_prover", "regulator", "structural_verifier", "detailed_verifier",
    "proof_summary",
)
GROUPS = {
    "architect": ("strategist", "decomposer", "key_prover", "regulator"),
    "worker": ("detail_prover", "single_prover"),
    "verifiers": ("structural_verifier", "detailed_verifier"),
    "provers": ("key_prover", "detail_prover", "single_prover"),
}
ALIASES = {
    "manager": "orchestrator", "gerente": "orchestrator", "boss": "orchestrator",
    "user": "human", "usuario": "human",
    "prover": "detail_prover", "verifier": "detailed_verifier",
}
TYPES = ("info", "question", "answer", "escalation", "cannot_follow", "event")
# Types the orchestrator acts on when an agent finishes.
ESCALATION_TYPES = ("escalation", "cannot_follow")

_MENTION = re.compile(r"(?<![\w@])@([A-Za-z_]+)")


def board_dir(output_dir: str) -> str:
    return os.path.join(output_dir, "board")


def _paths(output_dir: str) -> tuple[str, str, str, str]:
    d = board_dir(output_dir)
    return (os.path.join(d, "board.jsonl"), os.path.join(d, "BOARD.md"),
            os.path.join(d, "cursors.json"), os.path.join(d, ".lock"))


class _Lock:
    """Cross-process lock via an exclusive lock file with ownership verification."""

    def __init__(self, path: str, timeout: float = 10.0):
        self.path, self.timeout = path, timeout
        self.token = f"{os.getpid()}:{time.time_ns()}"
        self.fd = -1

    def __enter__(self):
        deadline = time.time() + self.timeout
        while True:
            try:
                self.fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(self.fd, self.token.encode("utf-8"))
                return self
            except FileExistsError:
                try:  # break a stale lock left behind by a crashed writer
                    st = os.stat(self.path)
                    if time.time() - st.st_mtime > max(self.timeout, 15.0):
                        stale_tok = open(self.path, encoding="utf-8", errors="ignore").read().strip()
                        # Re-verify mtime before removing so we never unlink a freshly re-acquired lock
                        if os.stat(self.path).st_mtime == st.st_mtime and stale_tok != self.token:
                            os.remove(self.path)
                            continue
                except OSError:
                    pass
                if time.time() > deadline:
                    raise TimeoutError(f"board lock busy: {self.path}")
                time.sleep(0.05)

    def __exit__(self, *exc):
        if self.fd >= 0:
            try:
                os.close(self.fd)
            except OSError:
                pass
        try:
            if open(self.path, encoding="utf-8", errors="ignore").read().strip() == self.token:
                os.remove(self.path)
        except OSError:
            pass


def resolve_handles(names) -> list[str]:
    """Normalize handles: strip '@', apply aliases, expand groups, dedupe."""
    out: list[str] = []
    for raw in names or []:
        for name in str(raw).replace(",", " ").split():
            h = ALIASES.get(name.lstrip("@").lower(), name.lstrip("@").lower())
            members = GROUPS.get(h, (h,)) if h != "all" else ("all",)
            for m in members:
                if (m in ROLES or m == "all") and m not in out:
                    out.append(m)
    return out


def mentions(text: str) -> list[str]:
    return resolve_handles(_MENTION.findall(text or ""))


def read_all(output_dir: str) -> list[dict]:
    path = _paths(output_dir)[0]
    msgs = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        msgs.append(json.loads(line))
                    except ValueError:
                        continue  # tolerate a torn last line
    except FileNotFoundError:
        pass
    return msgs


def post(output_dir: str, sender: str, text: str, to=None, type: str = "info",
         refs=None, reply_to: int | None = None, context: dict | None = None,
         parse_mentions: bool = True) -> dict:
    """Append a message and refresh BOARD.md. Returns the stored message.

    ``parse_mentions=False`` keeps ``@handle`` in the text from addressing the
    message (used for orchestrator events, which no agent needs to receive)."""
    sender = resolve_handles([sender])[0] if resolve_handles([sender]) else str(sender)
    if type not in TYPES:
        type = "info"
    recipients = resolve_handles(list(to or [])) + (mentions(text) if parse_mentions else [])
    recipients = [r for i, r in enumerate(recipients) if r not in recipients[:i] and r != sender]
    if type in ESCALATION_TYPES and "orchestrator" not in recipients:
        recipients.append("orchestrator")
    jsonl, _, _, lock = _paths(output_dir)
    os.makedirs(board_dir(output_dir), exist_ok=True)
    with _Lock(lock):
        existing = read_all(output_dir)
        msg = {
            "id": (existing[-1]["id"] + 1) if existing else 1,
            "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "from": sender,
            "to": recipients,
            "type": type,
            "refs": [r for r in (refs or []) if r],
            "reply_to": reply_to,
            "text": (text or "").strip(),
            "context": context or {},
        }
        with open(jsonl, "a", encoding="utf-8") as f:
            f.write(json.dumps(msg, ensure_ascii=False) + "\n")
        _render(output_dir, existing + [msg])
    return msg


def _addressed(msg: dict, handle: str) -> bool:
    return msg.get("from") != handle and (handle in msg.get("to", []) or "all" in msg.get("to", []))


def messages_for(output_dir: str, handle: str, since_id: int = 0) -> list[dict]:
    return [m for m in read_all(output_dir) if m["id"] > since_id and _addressed(m, handle)]


def _cursors(output_dir: str) -> dict:
    try:
        with open(_paths(output_dir)[2], encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def unread_for(output_dir: str, handle: str, mark: bool = True, cursor: str | None = None) -> list[dict]:
    """Messages addressed to ``handle`` since it last read the board.
    ``cursor``: separate read position for one instance of a role (a branch)."""
    key = cursor or handle
    cursors = _cursors(output_dir)
    msgs = messages_for(output_dir, handle, cursors.get(key, 0))
    if mark:
        mark_read(output_dir, key)
    return msgs


def mark_read(output_dir: str, handle: str) -> None:
    _, _, cursor_path, lock = _paths(output_dir)
    os.makedirs(board_dir(output_dir), exist_ok=True)
    with _Lock(lock):
        all_msgs = read_all(output_dir)
        cursors = _cursors(output_dir)
        cursors[handle] = all_msgs[-1]["id"] if all_msgs else 0
        tmp = f"{cursor_path}.tmp.{os.getpid()}"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cursors, f, indent=1)
        os.replace(tmp, cursor_path)


def last_id(output_dir: str) -> int:
    msgs = read_all(output_dir)
    return msgs[-1]["id"] if msgs else 0


def escalations_since(output_dir: str, since_id: int, senders=None,
                      types=ESCALATION_TYPES) -> list[dict]:
    """Escalation-type messages posted after ``since_id`` (optionally by ``senders``)."""
    senders = set(resolve_handles(senders)) if senders else None
    return [m for m in read_all(output_dir)
            if m["id"] > since_id and m.get("type") in types
            and (senders is None or m.get("from") in senders)]


def format_messages(msgs: list[dict]) -> str:
    lines = []
    for m in msgs:
        to = " ".join("@" + t for t in m.get("to", [])) or "(board)"
        refs = f" · refs {', '.join(m['refs'])}" if m.get("refs") else ""
        reply = f" · re #{m['reply_to']}" if m.get("reply_to") else ""
        lines.append(f"**#{m['id']}** `{m['ts'][11:]}` **{m['from']}** → {to} · "
                     f"*{m['type']}*{refs}{reply}")
        lines.extend("> " + ln for ln in (m.get("text") or "").splitlines() or [""])
        lines.append("")
    return "\n".join(lines)


def _render(output_dir: str, msgs: list[dict]) -> None:
    md = _paths(output_dir)[1]
    header = ("# Agent Board\n\nEvery agent, the orchestrator and the user post here. "
              "`@handle` reaches an agent at its next call; escalations go to the "
              "orchestrator, which routes them to the regulator.\n\n")
    tmp = f"{md}.tmp.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(header + format_messages(msgs))
    os.replace(tmp, md)


def agent_instructions(output_dir: str, handle: str, python: str | None = None,
                       unread: list[dict] | None = None) -> str:
    """System-prompt section telling an agent how to use the board."""
    py = (python or sys.executable).replace("\\", "/")
    script = os.path.abspath(__file__).replace("\\", "/")
    out = os.path.abspath(output_dir).replace("\\", "/")
    base = f'"{py}" "{script}" post --dir "{out}" --from {handle}'
    parts = [
        "## Agent board",
        f"You are `@{handle}`. A shared board connects all agents, the orchestrator "
        f"(`@manager`) and the human user (`@human`). Post with Bash; the text is read from stdin:",
        "```bash",
        f"{base} --to <handle> --type <info|question|escalation|cannot_follow> [--refs STEP_ID] <<'EOF'",
        "<message>",
        "EOF",
        "```",
        "Handles: @decomposer @key_prover @detail_prover @regulator @structural_verifier "
        "@detailed_verifier @human @manager; groups @architect @worker @verifiers @all.",
        "",
        "**Escalate instead of improvising** (`--type escalation --to manager`) when a step you "
        "were given is false, cannot be proved as stated, or you believe a step written by "
        "another agent is wrong. An escalation must carry evidence: a counterexample, the exact "
        "obstruction, or the precise false sub-claim. Escalating merely because a step is hard "
        "is not allowed and will be rejected. After escalating, finish what you can and mark "
        "the affected section `BLOCKED (see board #id)`.",
        "Messages to `@human` do not pause the run; an answer, if any, reaches you later.",
    ]
    if unread:
        parts += ["", "### Unread messages for you", format_messages(unread)]
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _main(argv=None) -> int:
    # Agents call this from shells whose default encoding may not be UTF-8
    # (cp1252 on Windows); mathematics needs Unicode both ways.
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="QED agent board")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("post")
    p.add_argument("--dir", required=True)
    p.add_argument("--from", dest="sender", required=True)
    p.add_argument("--to", default="")
    p.add_argument("--type", default="info", choices=TYPES)
    p.add_argument("--refs", default="")
    p.add_argument("--reply-to", type=int)
    p.add_argument("text", nargs="*")
    r = sub.add_parser("read")
    r.add_argument("--dir", required=True)
    r.add_argument("--for", dest="handle")
    r.add_argument("--all", action="store_true")
    args = ap.parse_args(argv)

    if args.cmd == "post":
        text = " ".join(args.text) if args.text else sys.stdin.read()
        if not text.strip():
            print("empty message", file=sys.stderr)
            return 2
        msg = post(args.dir, args.sender, text, to=[args.to], type=args.type,
                   refs=args.refs.replace(",", " ").split(), reply_to=args.reply_to)
        print(f"posted #{msg['id']} to {' '.join('@' + t for t in msg['to']) or '(board)'}")
        return 0
    msgs = read_all(args.dir) if args.all or not args.handle else unread_for(args.dir, args.handle)
    print(format_messages(msgs) or "(no messages)")
    return 0


if __name__ == "__main__":
    sys.exit(_main())

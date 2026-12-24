#!/usr/bin/env python3
"""Shared agent board: one place where every agent, the orchestrator and the
user can post messages and @mention each other.

Storage lives in ``<output_dir>/board/``:

- ``board.jsonl``  append-only log, one JSON message per line (source of truth)
- ``BOARD.md``     human-readable view, regenerated after every post
- ``cursors.json`` last message id each handle has seen
- ``responses/<id>.md`` full replies behind automatic Board previews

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

from shared import prompt_text
import argparse
import contextvars
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

from shared.locks import FileLock, replace_file

ROLES = (
    "orchestrator", "human", "network",
    "methodologist", "synthesizer", "immune",
    "teacher", "cartographer", "connector", "adversarial", "lemma_verifier",
    "escalated_verifier", "extractor", "seminar", "researcher", "subagent",
    "literature_survey", "strategist",
    "strategist_1", "strategist_2", "strategist_3", "strategist_4", "strategist_5",
    "strategy_judge", "decomposer", "key_prover", "detail_prover",
    "single_prover", "regulator", "structural_verifier", "detailed_verifier",
    "proof_writeup", "proof_summary", "loose_verifier",
)
GROUPS = {
    "architect": ("strategist", "decomposer", "regulator"),
    "strategists": ("strategist", "strategist_1", "strategist_2", "strategist_3", "strategist_4", "strategist_5"),
    "worker": ("detail_prover", "single_prover"),
    "verifiers": ("structural_verifier", "detailed_verifier"),
    "provers": ("key_prover", "detail_prover", "single_prover",),
}
ALIASES = {
    "evidence_extractor": "extractor",
    "loose_prover": "key_prover",
    "conference": "seminar", "survey": "literature_survey", "summary": "proof_summary", "writer": "proof_writeup",
    "manager": "orchestrator", "gerente": "orchestrator", "boss": "orchestrator",
    "harness": "orchestrator", "qed": "orchestrator", "judge": "strategy_judge",
    "user": "human", "usuario": "human", "chair": "strategist",
    "prover": "detail_prover", "verifier": "detailed_verifier",
    "allocator": "strategist", "attention_allocator": "strategist", "explorer": "researcher",
    "field_synthesizer": "synthesizer", "immune_system": "immune",
}
TYPES = ("info", "question", "answer", "escalation", "cannot_follow", "event")
# Types the orchestrator acts on when an agent finishes.
ESCALATION_TYPES = ("escalation", "cannot_follow")

_MENTION = re.compile(r"(?<![\w@])@([A-Za-z0-9_]+)")
_BOARD_POST_BLOCK = re.compile(
    r"```(?:board-post|board_post)\s*\r?\n(.*?)```",
    re.DOTALL | re.IGNORECASE,
)


def board_dir(output_dir: str) -> str:
    return os.path.join(output_dir, "board")


def _paths(output_dir: str) -> tuple[str, str, str, str]:
    d = board_dir(output_dir)
    return (os.path.join(d, "board.jsonl"), os.path.join(d, "BOARD.md"),
            os.path.join(d, "cursors.json"), os.path.join(d, ".lock"))


_INSTANCE = re.compile(r"(.+?)_(?:a[1-9]\d*_r[1-9]\d*_p[1-9]\d*|j[1-9]\d*(?:_b[1-9]\d*)?)$")


HYBRID_ALIASES = frozenset({"teacher", "cartographer", "connector", "extractor", "evidence_extractor"})


def hybrid_handle(name):
    """Resolve historical recipients at dispatch. Never rewrite the Board transcript."""
    return "synthesizer" if base_handle(name) in HYBRID_ALIASES else name


def base_handle(name):
    """An address may be briefed before its proof or Orchestrator action exists."""
    match = _INSTANCE.fullmatch(name or "")
    if match and match[1] == "loose_prover":
        return "key_prover"
    return match[1] if match and match[1] in ROLES and match[1] not in ("human", "orchestrator") else name


def address(call):
    return call if base_handle(call) != call else ""


def directory(out, *, entries=None):
    from shared import ledger
    if entries is None:
        entries = ledger.entries(str(out))
    ids = dict.fromkeys(address((e.get("activity") or {}).get("address")) or address(e.get("call", ""))
                        for e in entries)
    for path in Path(out, "research", "hybrid", "branches").glob("*.json"):
        ids[address(path.stem.partition("-")[2])] = None
    for post in read_all(out):
        ids[address((post.get("context") or {}).get("call", ""))] = None
        for handle in [post.get("from"), *post.get("to", [])]:
            ids[address(handle)] = None
    return [i for i in ids if i]


def for_instance(out, handle):
    """Keep a stable mailbox for retries. A role broadcast has its own cursor."""
    if not address(handle):
        return ""
    return format_messages([m for m in read_all(out) if handle in m.get("to", []) or
                            (m.get("context") or {}).get("call") == handle or m.get("from") == handle])


def resolve_handles(names) -> list[str]:
    """Normalize handles: strip '@', apply aliases, expand groups, dedupe."""
    out: list[str] = []
    for raw in names or []:
        for name in str(raw).replace(",", " ").split():
            h = name.lstrip("@").lower()
            h = ALIASES.get(h, re.sub(r"^explorer(?=_j\d)", "researcher", h))
            if name.lower() == "@orchestrator":
                h = "strategist"
            members = GROUPS.get(h, (h,)) if h != "all" else ("all",)
            for m in members:
                if (m in ROLES or m == "all" or address(m)) and m not in out:
                    out.append(m)
    return out


def tags(text: str) -> list[str]:
    return ["@" + h for h in _MENTION.findall(text or "") if resolve_handles(["@" + h])]


def mentions(text: str) -> list[str]:
    return resolve_handles(tags(text))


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
         parse_mentions: bool = True, *, full_text: str | None = None) -> dict:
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
    with FileLock(lock):
        existing = read_all(output_dir)
        # A retried tool step may replay the same reply. Keep one answer per
        # assignment and question, even for simultaneous role broadcasts.
        if (context or {}).get("live_reply") and reply_to:
            for old in reversed(existing):
                if old["id"] <= reply_to:
                    break
                if (old["from"] == sender and old.get("reply_to") == reply_to
                        and old.get("context", {}).get("live_reply") == context["live_reply"]):
                    return old
        receipt = (context or {}).get("chair_dispatch")
        if receipt:
            for old in reversed(existing):
                if old.get("from") == sender and (old.get("context") or {}).get("chair_dispatch") == receipt:
                    return old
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
        # Keep full proofs out of agent prompts and the frequently polled board log.
        if full_text and full_text != msg["text"]:
            folder = Path(board_dir(output_dir), "responses")
            folder.mkdir(exist_ok=True)
            path = folder / f"{msg['id']}.md"
            path.write_text(full_text, encoding="utf-8", newline="\n")
            msg["context"] = {**msg["context"], "has_full_text": True}
        with open(jsonl, "a+b") as f:
            # A writer killed mid-line leaves no newline; start fresh so this message survives.
            end = f.seek(0, os.SEEK_END)
            if end:
                f.seek(end - 1)
                if f.read(1) != b"\n":
                    f.write(b"\n")
            f.write((json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8"))
        _render(output_dir, existing + [msg])
    return msg


def _addressed(msg: dict, handle: str) -> bool:
    # Transient stop broadcasts are delivered to running calls only, never to the next launch.
    return (not (msg.get("context") or {}).get("wrap_up") and msg.get("from") != handle
            and ((handle == "key_prover" and "loose_prover" in msg.get("to", [])) or handle in msg.get("to", []) or "all" in msg.get("to", [])))


def messages_for(output_dir: str, handle: str, since_id: int = 0) -> list[dict]:
    if handle == "loose_prover":
        handle = "key_prover"
    return [m for m in read_all(output_dir) if m["id"] > since_id and _addressed(m, handle)]


def _cursors(output_dir: str) -> dict:
    try:
        with open(_paths(output_dir)[2], encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


# Reads put into a prompt, waiting for that agent call to succeed (see agent_runner.call).
_DEFERRED: contextvars.ContextVar[dict | None] = contextvars.ContextVar("board_deferred_reads", default=None)


def unread_for(output_dir: str, handle: str, mark: bool = True, cursor: str | None = None,
               defer: bool = False) -> list[dict]:
    """Messages addressed to ``handle`` since it last read the board.
    ``cursor``: separate read position for one instance of a role (a branch).
    ``defer``: hold the read until ``commit_reads`` so a failed call loses nothing."""
    key = cursor or handle
    cursors = _cursors(output_dir)
    msgs = messages_for(output_dir, handle, cursors.get(key, 0))
    if mark and msgs:
        if defer:
            pending = _DEFERRED.get()
            if pending is None:
                pending = {}
                _DEFERRED.set(pending)
            pending[(output_dir, key)] = max(pending.get((output_dir, key), 0), msgs[-1]["id"])
        else:
            mark_read(output_dir, key, msgs[-1]["id"])
    return msgs


def claim_reads() -> dict:
    """Take the deferred reads gathered for the call about to run in this context."""
    pending = _DEFERRED.get() or {}
    _DEFERRED.set(None)
    return pending


def commit_reads(pending: dict) -> None:
    for (output_dir, key), through in pending.items():
        mark_read(output_dir, key, through)


def mark_read(output_dir: str, handle: str, through: int | None = None) -> None:
    _, _, cursor_path, lock = _paths(output_dir)
    os.makedirs(board_dir(output_dir), exist_ok=True)
    with FileLock(lock):
        cursors = _cursors(output_dir)
        cursors[handle] = max(cursors.get(handle, 0), last_id(output_dir) if through is None else through)
        tmp = f"{cursor_path}.tmp.{os.getpid()}"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cursors, f, indent=1)
        replace_file(tmp, cursor_path)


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


def public_handle(handle):
    """Map stored ids to unambiguous public mentions without changing old journals."""
    lead = "allocator" if prompt_text.organ_names.get() else "orchestrator"
    return {"strategist": lead, "orchestrator": "harness"}.get(handle, handle)


def format_messages(msgs: list[dict]) -> str:
    lines = []
    for m in msgs:
        to = " ".join("@" + public_handle(t) for t in m.get("to", [])) or "(board)"
        refs = f" · refs {', '.join(m['refs'])}" if m.get("refs") else ""
        reply = f" · re #{m['reply_to']}" if m.get("reply_to") else ""
        lines.append(f"**#{m['id']}** `{m['ts'][11:]}` **{public_handle(m['from'])}** → {to} · "
                     f"*{m['type']}*{refs}{reply}")
        lines.extend("> " + ln for ln in (m.get("text") or "").splitlines() or [""])
        lines.append("")
    return "\n".join(lines)


def _render(output_dir: str, msgs: list[dict]) -> None:
    md = _paths(output_dir)[1]
    header = ("# Agent Board\n\nLive messages go to listening agents. Briefs reach future calls. "
              f"Use `@{public_handle('strategist')}` for research decisions and `@harness` for escalations.\n\n")
    tmp = f"{md}.tmp.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(header + format_messages(msgs))
    replace_file(tmp, md)


def brief(out):
    parts = []
    for name in ("strategist_brief.md", "additional_prove_human_help_global.md", "additional_verify_rule_global.md"):
        path = Path(out, "human_help", name)
        if path.is_file():
            value = path.read_text("utf8").strip()
            if value:
                parts.append(f"## {name}\n{value}")
    return "\n\n".join(parts)


def chair_guidance(out, *, structured=False):
    syntax = (prompt_text.load("shared/messages#json")
              if structured else prompt_text.load("shared/messages#post"))
    return (prompt_text.load("shared/messages#relay") + " "
            + syntax + "\n" + brief(out))


def dispatch(out, messages, source, sender="strategist"):
    """Address only explicit agents. A cached Orchestrator decision can safely be replayed."""
    delivered = []
    for index, msg in enumerate(messages if isinstance(messages, list) else []):
        if not isinstance(msg, dict) or not isinstance(msg.get("text"), str) or not msg["text"].strip():
            continue
        raw = msg.get("to")
        recipients = [h for h in resolve_handles(raw if isinstance(raw, list) else [raw])
                      if h not in ("all", sender, "human", "orchestrator")]
        if recipients:
            post(out, sender, msg["text"], to=recipients, parse_mentions=False,
                 context={"chair_dispatch": f"{source}/{index}"})
            delivered.extend(recipients)
    return delivered


def brief_lines(out, *handles):
    notes = []
    for line in brief(out).splitlines():
        match = re.match(r"^\s*(?:[-*]\s*)?@(\w+)\b[: ]+(.+)", line)
        if match and set(handles).intersection(resolve_handles(["@" + match[1]])):
            notes.append(match[2])
    return notes


def directed_focus(out, *handles):
    """Only explicitly directed guidance. Never hand the shared feed to a private reviewer."""
    notes = brief_lines(out, *handles)
    feed = read_all(out)
    senders = dict.fromkeys(m["from"] for m in feed if any(h in m["to"] for h in handles)
                            and m["from"] != "orchestrator" and m.get("type") != "event")
    for sender in senders:
        for handle in handles:
            # Keep all instructions from one dispatch, including separate posts to the same agent.
            batch = None
            seen_repairs = set()
            for msg in reversed(feed):
                if msg.get("from") != sender or handle not in msg.get("to", []) or msg.get("type") == "event":
                    continue
                ctx = msg.get("context") or {}
                source = (ctx.get("chair_dispatch") or "").rpartition("/")[0] or ctx.get("call") or msg["id"]
                if sender == "cartographer" and handle == "strategist" and source == "cartographer-repairs":
                    # Concurrent routes report separately. Retain the latest comparison for each.
                    scope = (ctx.get("project"), ctx.get("route"))
                    if scope not in seen_repairs:
                        seen_repairs.add(scope)
                        notes.append(msg["text"])
                    continue
                if batch is not None and source != batch:
                    if sender == "cartographer" and handle == "strategist":
                        continue  # Older routes may still have a comparison for this review.
                    break
                batch = source
                notes.append(msg["text"])
    return "\n".join(dict.fromkeys(notes))


def agent_instructions(output_dir: str, handle: str, python: str | None = None,
                       unread: list[dict] | None = None) -> str:
    """System-prompt section telling an agent how to use the board.

    Uses fenced ``board-post`` blocks in the assistant's text response so
    board messaging and escalations work identically across every CLI sandbox
    (including restricted Claude and Agy sandboxes without shell access).
    """
    handles = " ".join("@" + public_handle(h) for h in (*ROLES, *GROUPS, "all"))
    parts = [prompt_text.load("shared/messages#protocol", handle=public_handle(handle), handles=handles)]
    if handle == "strategist":
        parts.append(chair_guidance(output_dir))
    if Path(output_dir, "subproject_origin.json").is_file():
        parts += ["", prompt_text.load("shared/subprojects#report")]
    if unread:
        parts += ["", "### Unread messages for you", format_messages(unread)]
    return "\n".join(parts)


def strip_posts(text):
    return _BOARD_POST_BLOCK.sub("", text).strip()


def parse_response_posts(text: str) -> list[dict]:
    """Extract fenced ``board-post`` blocks from an agent response."""
    posts: list[dict] = []
    if not text:
        return posts
    for m in _BOARD_POST_BLOCK.finditer(text):
        raw = m.group(1).strip()
        if not raw:
            continue
        lines = raw.splitlines()
        to_list: list[str] = []
        mtype = "info"
        reply_to: int | None = None
        refs: list[str] = []
        body_start = 0
        for idx, ln in enumerate(lines):
            hdr = re.match(r"^\s*(to|type|reply[_-]?to|refs?)\s*:\s*(.*)$", ln, re.I)
            if not hdr:
                body_start = idx
                break
            key = hdr.group(1).lower().replace("-", "_")
            val = hdr.group(2).strip()
            if key == "to":
                to_list.extend(val.replace(",", " ").split())
            elif key == "type" and val.lower() in TYPES:
                mtype = val.lower()
            elif key == "reply_to":
                num = re.search(r"\d+", val)
                if num:
                    reply_to = int(num.group(0))
            elif key in ("ref", "refs"):
                refs.extend(r for r in val.replace(",", " ").split() if r and not r.startswith("<"))
            body_start = idx + 1
        body = "\n".join(lines[body_start:]).strip()
        if not body:
            continue
        posts.append({
            "to": [t for t in to_list if t and not t.startswith("<")],
            "type": mtype,
            "reply_to": reply_to,
            "refs": refs,
            "text": body,
        })
    return posts


def split_human_replies(response):
    """Separate threaded human answers from tool calls and structured artifacts."""
    replies = []
    if not response or "board" not in response.lower():
        return response, replies

    def extract(block):
        posts = parse_response_posts(block[0])
        if posts:
            post = posts[0]
            if (post["reply_to"] is not None and post["type"] == "answer"
                    and (not post["to"] or resolve_handles(post["to"]) == ["human"])):
                replies.append(post)
                return ""
        return block[0]

    cleaned = _BOARD_POST_BLOCK.sub(extract, response)
    return cleaned.strip() if replies else response, replies


def _response_digest(text: str, limit: int | None = 650) -> str:
    """Compact human-readable excerpt of an agent's final response for the board."""
    cleaned = _BOARD_POST_BLOCK.sub("", text or "").strip()
    cleaned = re.sub(r"```(?:yaml|yml|json)\s*\r?\n.*?```", "[structured output written]", cleaned, flags=re.S | re.I)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    if not cleaned:
        return ""
    if limit is None or len(cleaned) <= limit:
        return cleaned
    cut = cleaned[:limit].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return cut + "…"


def full_response(output_dir: str, message_id: int) -> str | None:
    """Read a single expanded reply, including older previews with a matching artifact."""
    msg = next((m for m in read_all(output_dir) if m["id"] == message_id), None)
    if not msg:
        return None
    context = msg.get("context") or {}
    preview = msg["text"]
    if not context.get("auto_summary") and not context.get("has_full_text"):
        return preview
    root = Path(output_dir).resolve()
    if context.get("has_full_text"):
        path = root / "board" / "responses" / f"{message_id}.md"
        if path.is_file() and path.resolve().is_relative_to(root):
            return path.read_text(encoding="utf-8")
    elif not preview.endswith("…") and "[structured output written]" not in preview:
        return preview

    # Older runners kept only the digest. Never substitute a different attempt
    # just because the author, filename or call name matches.
    patterns = (
        "strategies/panel/*_ideation_*.md", "strategies/panel/*_critique_*.md",
        "strategies/*_response.md", "strategies/judgments/*.md",
        "proof_effort_summary.md", "proof.md",
        "related_info/related_work.md", "decomposition/attempt_*/revision_*/decomposer_response.md",
        "decomposition/attempt_*/revision_*/proof_*/*.md",
    )
    found = None
    for pattern in patterns:
        for path in root.glob(pattern):
            try:
                if not path.is_file() or not path.resolve().is_relative_to(root):
                    continue
                text = path.read_text(encoding="utf-8").strip()
            except (OSError, UnicodeError):
                continue
            if text != preview and _response_digest(text) == preview:
                if found is not None and text != found:
                    return None
                found = text
    return found


def ingest_response_posts(
    output_dir: str,
    handle: str,
    response: str,
    *,
    call_name: str = "",
    auto_summary: bool = True,
) -> list[dict]:
    """Post explicit ``board-post`` blocks (or a concise response digest) to the board."""
    if not output_dir or not handle or not (response or "").strip():
        return []
    created: list[dict] = []
    for p in parse_response_posts(response):
        created.append(post(
            output_dir,
            handle,
            p["text"],
            to=p["to"] or ["human"],
            parse_mentions=not (handle == "strategist" and p["to"]),
            type=p["type"],
            refs=p["refs"],
            reply_to=p["reply_to"],
            context={"call": call_name} if call_name else None,
        ))
    if created or not auto_summary:
        return created

    # Preserve normal prose, including long summaries. Very large artifacts
    # stay in the archive and are loaded by the UI as they come into view.
    # Keep the old digest algorithm for matching pre-archive runs.
    digest = response.strip() if handle == "literature_survey" else _response_digest(response, None)
    if len(digest) > 8192 and handle != "literature_survey":
        digest = _response_digest(response)
    if not digest:
        return []

    # If the human recently messaged this agent without an answer yet, mark as an answer.
    reply_to_id: int | None = None
    mtype = "info"
    try:
        recent = read_all(output_dir)[-40:]
        for m in reversed(recent):
            if m.get("from") == handle and m.get("type") in ("answer", "info"):
                break
            if m.get("from") == "human" and _addressed(m, handle):
                reply_to_id = m.get("id")
                mtype = "answer"
                break
    except Exception:
        pass

    created.append(post(
        output_dir,
        handle,
        digest,
        to=["human"],
        type=mtype,
        reply_to=reply_to_id,
        context={"call": call_name, "auto_summary": True} if call_name else {"auto_summary": True},
        parse_mentions=False,
        full_text=response.strip(),
    ))
    return created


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
        print(f"posted #{msg['id']} to {' '.join('@' + public_handle(t) for t in msg['to']) or '(board)'}")
        return 0
    msgs = read_all(args.dir) if args.all or not args.handle else unread_for(args.dir, args.handle)
    print(format_messages(msgs) or "(no messages)")
    return 0


if __name__ == "__main__":
    sys.exit(_main())

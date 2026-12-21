"""Durable, non-final research snapshots. No provider call is needed to pause."""
from datetime import datetime
from pathlib import Path
import uuid

from shared import board
from shared import knowledge
from shared import locks
from modes.tight import strategies
from shared import subprojects as sp


def legacy_pause(message):
    return (message.get("type") == "event" and message.get("from") == "strategist"
            and "human" in message.get("to", [])
            and message.get("text", "").startswith(("Family Chair paused research.",
                                                    "Family Orchestrator paused research.")))


def capture_old_runner(out, launched):
    """A detached process may still write the old event-only pause after a UI update."""
    for msg in reversed(board.read_all(str(out))):
        if not legacy_pause(msg):
            continue
        when = datetime.fromisoformat(msg["ts"])
        if when.timestamp() < launched - 1:
            break
        base = Path(out, "research")
        decisions = [*base.glob("decision-*.json"), *base.glob("hybrid/[0-9]*.json")]
        def at_pause(file):
            return abs(file.stat().st_mtime - when.timestamp()) < 3
        decision = {}
        for file in decisions:
            if at_pause(file):
                row = sp.read_object(file)
                candidate = row.get("decision") or row
                if candidate.get("action") == "pause" and candidate.get("reason") and candidate["reason"] in msg["text"]:
                    decision = candidate
                    break
        notes = [dict(id=f.stem, data=sp.read_object(f)) for f in base.glob("note-*.json") if at_pause(f)]
        save(out, decision.get("reason") or msg["text"], decision, when=when, notes=notes,
             source="Board-" + str(int(msg["id"])))


def reports(out):
    folder = Path(out, "research", "interim")
    if folder.is_symlink():
        return []
    return [dict(name=p.name, text=sp.read(p)) for p in sorted(folder.glob("*.md"), reverse=True)
            if not p.is_symlink()]


def save(out, reason, decision=None, *, when=None, notes=None, recovery=None, source=""):
    """Only use records from this pause. Backfills supply their own dated evidence."""
    folder = knowledge.folder(out) / "interim"
    folder.mkdir(exist_ok=True)
    now = when or datetime.now()
    filename = now.strftime("%Y-%m-%d_%H-%M-%S") + "-" + (source or uuid.uuid4().hex[:8]) + ".md"
    path = folder / filename
    if path.is_file():
        return path
    d = decision or {}
    lines = ["# Interim research report", now.strftime("%Y-%m-%d %H:%M:%S") + " · local time",
             "Research paused. This is a checkpoint, not a proof verdict.",
             "## Why research paused", reason]
    for key, title in (("change", "What changed"), ("memo", "Working notes"),
                       ("gap", "Unresolved gap"), ("stop_if", "Stopping condition")):
        if d.get(key):
            lines.extend(["## " + title, str(d[key])])
    if when is None:
        for sid, row in strategies.statuses(out).items():
            last = (row.get("judgments") or [{}])[-1]
            lines.extend([f"### {sid} · {row.get('status', 'open')}",
                          str(last.get("gap") or "No recorded judgment gap.")])
    lines.append("## Recent findings and assumptions")
    findings = []
    for note in knowledge.recent(out, 6) if notes is None else notes:
        data = note["data"]
        facts = [str(data[k]) for k in ("claim", "conditions", "evidence", "learned", "warning",
                                         "next", "next_test", "test") if data.get(k)]
        if facts:
            findings.append("**" + note["id"] + "** (provisional)\n\n" + "\n\n".join(facts))
    lines.extend(findings or ["No separate finding recorded at this checkpoint."])
    for entry in recovery or []:
        lines.append("## " + entry["kind"].title())
        result = entry["result"]
        if isinstance(result, list):
            for turn in result:
                lines.append(f"**{turn.get('speaker') or turn.get('address')}**\n\n"
                             + str(turn.get("answer") or turn.get("result")))
        elif isinstance(result, dict):
            summary = result.get("summary") or {}
            lines.extend(str(v) for v in (summary.get("result"), summary.get("limitations"),
                                            summary.get("next"), result.get("reason")) if v)
        else:
            lines.append(str(result))
    lines.extend(["## What would justify continuing",
                  str(d.get("resume_when") or d.get("test") or
                      "Supply new evidence or a distinct approach to the obstacle above.")])
    if source:
        lines.append("Reconstructed from the saved review and " + source + ".")
    tmp = path.with_suffix(".tmp")
    tmp.write_text("\n\n".join(lines) + "\n", "utf8")
    locks.replace_file(tmp, path)
    return path


def announce(out, reason, decision=None, recovery=None):
    try:
        path = save(out, reason, decision, recovery=recovery)
        detail = f"Interim research report saved in Proof · {path.name}"
    except Exception as exc:
        detail = f"Could not save the interim research report. {exc}"
    board.post(out, "strategist", f"Orchestrator paused research. {reason}\n\n{detail}",
               to=["human"], type="info", parse_mentions=False)

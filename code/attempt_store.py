"""The attempt store: where a run's proof attempts live and what state the line is in.

Layout (owned here; other modules ask for paths instead of building them)::

    <run>/decomposition/
        attempt_N/revision_M/proof_K/   one plan, its revisions and proof tries
        status.json                     the live status record (source of truth)
        STATUS.md                       a rendering of status.json for people

``set_status`` updates the record under a lock and re-renders STATUS.md, so
parallel branches never interleave half-written status. ``status`` reads the
record; runs from before status.json existed are read from STATUS.md.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime

from locks import FileLock

DIR = "decomposition"
FIELDS = ("state", "attempt", "revision", "proof", "recent_activity", "last_update")
_EMPTY = {"state": "", "attempt": None, "revision": None, "proof": None, "recent_activity": "", "last_update": ""}


# --- layout ------------------------------------------------------------------

def root(out: str) -> str:
    return os.path.join(out, DIR)


def attempt_dir(out: str, attempt) -> str:
    return os.path.join(root(out), f"attempt_{attempt}")


def revision_dir(out: str, attempt, revision) -> str:
    return os.path.join(attempt_dir(out, attempt), f"revision_{revision}")


def proof_dir(out: str, attempt, revision, proof) -> str:
    return os.path.join(revision_dir(out, attempt, revision), f"proof_{proof}")


def numbered(parent: str, prefix: str) -> list[int]:
    """Sorted numbers of ``<prefix><n>`` folders in ``parent`` (attempt_, revision_, proof_)."""
    try:
        names = os.listdir(parent)
    except OSError:
        return []
    found = {int(m.group(1)) for n in names
             if (m := re.fullmatch(re.escape(prefix) + r"(\d+)", n)) and os.path.isdir(os.path.join(parent, n))}
    return sorted(found)


def attempts(out: str) -> list[int]:
    return numbered(root(out), "attempt_")


# --- status record -----------------------------------------------------------

def _json(out: str) -> str:
    return os.path.join(root(out), "status.json")


def _md(out: str) -> str:
    return os.path.join(root(out), "STATUS.md")


def _parse_md(raw: str) -> dict:
    result = dict(_EMPTY)
    m = re.search(r"\*\*Last Updated:\*\*\s*(.+)", raw)
    if m:
        result["last_update"] = m.group(1).strip()
    for line in raw.splitlines():
        row = re.match(r"^\|\s*(State|Attempt|Revision|Proof)\s*\|\s*(.+?)\s*\|$", line, re.IGNORECASE)
        if not row:
            continue
        key, value = row.group(1).lower(), row.group(2).strip()
        if key == "state":
            result["state"] = value
        elif value.isdigit():
            result[key] = int(value)
    pos = raw.lower().find("## recent activity")
    if pos != -1:
        tail = raw[pos:].split("\n", 1)
        result["recent_activity"] = tail[1].strip() if len(tail) > 1 else ""
    return result


def status(out: str) -> dict:
    """The line's status: state, attempt, revision, proof, recent_activity, last_update."""
    try:
        with open(_json(out), encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return {**_EMPTY, **{k: data[k] for k in FIELDS if k in data}}
    except (OSError, ValueError):
        pass
    try:
        with open(_md(out), encoding="utf-8") as f:
            return _parse_md(f.read())
    except OSError:
        return dict(_EMPTY)


def render(record: dict) -> str:
    return f"""# Decomposition Prover Status

**Last Updated:** {record.get('last_update') or datetime.now().isoformat()}

## Current State

| Field | Value |
|-------|-------|
| State | {record.get('state') or 'UNKNOWN'} |
| Attempt | {record.get('attempt') or 1} |
| Revision | {record.get('revision') or 1} |
| Proof | {record.get('proof') or 1} |

## Recent Activity

{record.get('recent_activity') or ''}
"""


def _replace(path: str, text: str) -> None:
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def set_status(out: str, **fields) -> dict:
    """Update the given fields (None leaves a field as it is) and re-render STATUS.md."""
    os.makedirs(root(out), exist_ok=True)
    with FileLock(_json(out) + ".lock"):
        record = status(out)
        record.update({k: v for k, v in fields.items() if k in FIELDS and v is not None})
        record["state"] = record["state"] or "UNKNOWN"
        for k in ("attempt", "revision", "proof"):
            record[k] = record[k] or 1
        record["last_update"] = datetime.now().isoformat()
        _replace(_json(out), json.dumps(record, indent=2, ensure_ascii=False))
        _replace(_md(out), render(record))
    return record

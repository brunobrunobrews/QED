"""Research agents leave optional, project-local notes for later review."""
import hashlib
import json
from pathlib import Path
import re
import time

from shared import subprojects as sp

BLOCK = re.compile(r"^```qed-observe[ \t]*\r?\n(.*?)\r?\n```[ \t]*$", re.M | re.S)


def record(out, author, text, call=""):
    if not isinstance(text, str) or not text.strip():
        return None
    # An observation is never an instruction, gate, or reason to retry a proof.
    note = dict(author=author, call=call, text=text.strip())
    key = hashlib.sha256(json.dumps(note, sort_keys=True).encode()).hexdigest()[:24]
    try:
        path = Path(out, "methodology", "observations", key + ".json")
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            sp.write(path, dict(note, id=key, ts=time.time()))
        return key
    except OSError:
        return None


def collect(out, author, call, reply):
    if "```qed-observe" not in (reply or ""):
        return reply
    for match in BLOCK.finditer(reply):
        record(out, author, match[1], call)
    return BLOCK.sub("", reply).strip()


def entries(out):
    notes = (sp.read_object(p) for p in Path(out, "methodology", "observations").glob("*.json")
             if not p.is_symlink())
    return sorted((n for n in notes if isinstance(n.get("text"), str) and isinstance(n.get("id"), str)
                   and isinstance(n.get("ts"), (float, int))), key=lambda n: n["ts"])

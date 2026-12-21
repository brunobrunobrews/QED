"""Live human guidance: prove guidance and verify rules can change mid-run.

Agents read the guidance files at every call, so saving a new version takes
effect at the next agent call. Each save keeps the previous version in
``human_help/history/`` (what each agent saw is reconstructible) and posts the
change on the agent board, addressed to the agents it concerns.
"""

import difflib
import os
from datetime import datetime

from shared import board

FILES = {
    "prove": ("additional_prove_human_help_global.md", ["decomposer", "provers", "regulator"]),
    "verify": ("additional_verify_rule_global.md", ["verifiers"]),
}
LABELS = {"prove": "prove guidance", "verify": "verify rules"}


def path(out_dir: str, kind: str) -> str:
    return os.path.join(out_dir, "human_help", FILES[kind][0])


def read(out_dir: str, kind: str) -> str:
    try:
        with open(path(out_dir, kind), encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def _changes(old: str, new: str, limit: int = 600) -> str:
    diff = [ln for ln in difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm="", n=0)
            if ln[:1] in "+-" and not ln.startswith(("+++", "---"))]
    text = "\n".join(diff)
    return text if len(text) <= limit else text[:limit] + "\n..."


def save(out_dir: str, kind: str, text: str, notify: bool = True) -> bool:
    """Write a new version; returns False when nothing changed."""
    old = read(out_dir, kind)
    p = path(out_dir, kind)
    if os.path.exists(p) and old.strip() == (text or "").strip():
        return False
    os.makedirs(os.path.dirname(p), exist_ok=True)
    if old.strip():
        hist = os.path.join(out_dir, "human_help", "history")
        os.makedirs(hist, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        with open(os.path.join(hist, f"{kind}_{stamp}.md"), "w", encoding="utf-8") as f:
            f.write(old)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text or "")
    if notify and old.strip() != (text or "").strip():
        board.post(out_dir, "human",
                   f"I updated the {LABELS[kind]} ({FILES[kind][0]}); it applies from your next "
                   f"call. Changes:\n```diff\n{_changes(old, text or '')}\n```",
                   to=FILES[kind][1], type="info", parse_mentions=False)
    return True


def history(out_dir: str, kind: str) -> list[str]:
    hist = os.path.join(out_dir, "human_help", "history")
    try:
        return sorted((f for f in os.listdir(hist) if f.startswith(kind + "_")), reverse=True)
    except OSError:
        return []

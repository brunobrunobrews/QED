"""Decomposition plans and their state, read from a run's files, plus the palette the screens share."""

from __future__ import annotations

import os
import re

import yaml

from modes.tight.prover import parse_failing_steps, parse_report_verdict

# Shared palette (harmonized with docs/architecture.html).
H = {
    "panel": "#1A1A18", "panel2": "#222220", "line": "#343430",
    "text": "#ECEBE4", "mute": "#9A998F", "dim": "#6F6E68",
    "accent": "#9DD3F5", "ok": "#5FD38D", "bad": "#F2867C",
    "warn": "#F0B956", "violet": "#C2A3F5", "teal": "#67D5C8",
}


def _role_color(agent: str) -> str:
    """The doc's colour per role: strategist violet, architect blue, worker teal,
    verifiers green, regulator and librarian amber, the human amber."""
    n = agent.split("@")[0].lower()
    for prefix, color in (("human", H["warn"]), ("strateg", H["violet"]), ("librarian", H["warn"]),
                          ("regulator", H["warn"]), ("decomposer", H["accent"]), ("composer", H["accent"]),
                          ("key", H["violet"]), ("single", H["accent"]), ("detail_prover", H["teal"]),
                          ("literature", H["teal"]), ("screen", H["ok"]), ("confirm", H["ok"]),
                          ("structural", H["ok"]), ("detailed", H["ok"]), ("verdict", H["ok"]),
                          ("accepted", H["ok"])):
        if n.startswith(prefix):
            return color
    return H["mute"]


def _read(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def _numbered(parent: str, prefix: str) -> list[int]:
    try:
        return sorted(int(n[len(prefix):]) for n in os.listdir(parent)
                      if n.startswith(prefix) and n[len(prefix):].isdigit())
    except OSError:
        return []


# ---------------------------------------------------------------------------
# Proof graph
# ---------------------------------------------------------------------------

def plans(out_dir: str) -> list[tuple[int, int]]:
    """(attempt, revision) pairs that have a decomposition, oldest first."""
    root = os.path.join(out_dir, "decomposition")
    found = []
    for a in _numbered(root, "attempt_"):
        for r in _numbered(os.path.join(root, f"attempt_{a}"), "revision_"):
            if os.path.exists(os.path.join(root, f"attempt_{a}", f"revision_{r}", "decomposition.yaml")):
                found.append((a, r))
    return found


def _plan_state(out_dir: str, a: int, r: int) -> dict:
    rev = os.path.join(out_dir, "decomposition", f"attempt_{a}", f"revision_{r}")
    try:
        plan = yaml.safe_load(_read(os.path.join(rev, "decomposition.yaml")))
    except yaml.YAMLError:
        plan = {}
    if not isinstance(plan, dict):
        plan = {}
    proofs = _numbered(rev, "proof_")
    state = {"plan": plan, "accepted": False, "failing": set(), "blocked": set(),
             "key_proved": set(), "proof": proofs[-1] if proofs else None}
    ids = {str(s.get("id")) for s in plan.get("steps", []) if isinstance(s, dict)}
    for p in proofs:  # later proofs override earlier ones
        pdir = os.path.join(rev, f"proof_{p}")
        detailed = _read(os.path.join(pdir, "detailed_verification.md"))
        structural = _read(os.path.join(pdir, "structural_verification.md"))
        state["accepted"] = bool(detailed) and parse_report_verdict(detailed) == "PASS"
        failing = parse_failing_steps(_read(os.path.join(pdir, "regulator_decision.md")))
        state["failing"] = set(failing or []) & ids
        state["blocked"] = ({sid for sid in ids if re.search(rf"\b{re.escape(sid)}\b", structural)}
                            if structural.startswith(("# Escalation", "# Key-step integrity")) else set())
        keys = _read(os.path.join(pdir, "key_steps.md"))
        state["key_proved"] = {sid for sid in ids if re.search(rf"^##\s+{re.escape(sid)}\b", keys, re.M)}
    return state

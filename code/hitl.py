"""Human-in-the-Loop (HITL) approval gates with Automatic mode as default.

Runs execute fully autonomously when ``decomposition.hitl.mode == "auto"`` (the
default). When set to ``"hitl"``, optional gates pause execution cleanly after
the strategy map (``map``) and/or after the decomposer writes a plan (``plan``)
so the user can review, inject guidance, or approve before provers launch.
"""

from __future__ import annotations

import json
import os
import time


def settings(config: dict | None) -> dict:
    """Resolve HITL settings from config; defaults to Automatic mode."""
    decomp = (config or {}).get("decomposition", {}) or {}
    raw = decomp.get("hitl", {}) or {}
    mode = str(raw.get("mode", "auto") or "auto").lower()
    if mode not in ("auto", "hitl"):
        mode = "auto"
    default_gates = mode == "hitl"
    return {
        "mode": mode,
        "pause_after_map": bool(raw.get("pause_after_map", default_gates)) if mode == "hitl" else False,
        "pause_after_plan": bool(raw.get("pause_after_plan", default_gates)) if mode == "hitl" else False,
    }


def _dir(out: str) -> str:
    return os.path.join(out, "decomposition")


def gate_file(out: str) -> str:
    return os.path.join(_dir(out), "hitl_gate.json")


def approved_file(out: str) -> str:
    return os.path.join(_dir(out), "hitl_approved.json")


def active_gate(out: str) -> dict | None:
    """Return the active HITL gate payload if the run is awaiting approval."""
    if not out:
        return None
    try:
        with open(gate_file(out), encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) and data.get("kind") else None
    except (OSError, ValueError):
        return None


def _approved_ids(out: str) -> set[str]:
    try:
        with open(approved_file(out), encoding="utf-8") as f:
            data = json.load(f)
            return set(data) if isinstance(data, list) else set()
    except (OSError, ValueError):
        return set()


def should_pause(out: str, config: dict | None, kind: str, gate_id: str) -> bool:
    """True only when HITL mode is active, this gate is enabled, and not yet approved."""
    from live_branches import controls
    s = controls(out).get("approval") or settings(config)
    if s["mode"] != "hitl":
        return False
    if kind == "map" and not s["pause_after_map"]:
        return False
    if kind in ("plan", "revision") and not s["pause_after_plan"]:
        return False
    return gate_id not in _approved_ids(out)


def trigger_gate(
    out: str,
    kind: str,
    gate_id: str,
    summary: str,
    attempt: int | None = None,
    revision: int | None = None,
) -> str:
    """Persist an active HITL approval gate."""
    os.makedirs(_dir(out), exist_ok=True)
    payload = {
        "kind": kind,
        "gate_id": gate_id,
        "summary": summary,
        "attempt": attempt,
        "revision": revision,
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    path = gate_file(out)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=1)
    return path


def approve(out: str, gate_id: str | None = None) -> None:
    """Approve the active gate (so resuming proceeds past it) and clear the pause file."""
    cur = active_gate(out)
    gid = gate_id or (cur.get("gate_id") if cur else None)
    if gid:
        os.makedirs(_dir(out), exist_ok=True)
        done = sorted(_approved_ids(out) | {gid})
        with open(approved_file(out), "w", encoding="utf-8") as f:
            json.dump(done, f, indent=1)
    clear(out)


def clear(out: str) -> None:
    try:
        os.remove(gate_file(out))
    except OSError:
        pass

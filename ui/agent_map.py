"""Who worked on which route: the agents a strategy involved, read from the ledger.

Feeds the strategy-map agent picker. An agent is a Board address: an individual
assignment (``key_prover_a8_r1_p1``) where the call had one, else its role.
Calls tied to no route (literature, panel ideation, private reviews of the
family) go to ``family``.
"""
from __future__ import annotations

import re

from shared import board
from shared import ledger
from modes.tight import strategies
from agents_panel import call_role

# Not agents one can speak to.
_SKIP = {"human", "orchestrator", "seminar", "subagent"}


def _route(entry, assigned):
    job = entry.get("activity") or {}
    call = entry.get("call", "")
    tail = re.search(r"_(ST\d+)$", call)
    if tail:
        return tail[1]
    if job.get("route"):
        return str(job["route"])
    attempt = _attempt(entry)
    return assigned.get(str(attempt)) if attempt else None


def _attempt(entry):
    m = re.search(r"_a(\d+)", entry.get("call", ""))
    attempt = int(m[1]) if m else (entry.get("activity") or {}).get("attempt")
    try:
        return int(attempt) if attempt else None
    except (TypeError, ValueError):
        return None


def agents(out, entries=None):
    """{"routes": {route_id: [agent]}, "family": [agent]}, each agent
    {handle, role, calls, attempts, proposed?}, in first-seen order."""
    assigned = strategies.assignments(out)
    routes: dict[str, dict] = {}
    family: dict = {}
    for e in ledger.entries(str(out)) if entries is None else entries:
        role = board.base_handle(call_role(e))
        if role not in board.ROLES or role in _SKIP:
            continue
        job = e.get("activity") or {}
        handle = board.address(job.get("address") or "") or board.address(e.get("call", "")) or role
        route = _route(e, assigned)
        bucket = routes.setdefault(route, {}) if route else family
        agent = bucket.setdefault(handle, dict(handle=handle, role=role, calls=0, attempts=[]))
        agent["calls"] += 1
        attempt = _attempt(e)
        if attempt and attempt not in agent["attempts"]:
            agent["attempts"].append(attempt)
    # The panelists who proposed a route planned it, whether or not they spoke since.
    for s in strategies.load_map(str(out)).get("strategies") or []:
        for n in re.findall(r"strategist\s*#?\s*(\d)", str(s.get("proposed_by") or ""), re.I):
            bucket = routes.setdefault(str(s.get("id")), {})
            bucket.setdefault(f"strategist_{n}", dict(handle=f"strategist_{n}", role=f"strategist_{n}",
                                                      calls=0, attempts=[]))["proposed"] = True
    return dict(routes={k: list(v.values()) for k, v in routes.items()}, family=list(family.values()))

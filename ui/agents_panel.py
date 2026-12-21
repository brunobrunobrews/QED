"""Agents view: parallel branch swimlane timeline, live role status, heartbeat,
and communication graph.

Sources: heartbeat.json (calls in flight and recent survey/summary calls) and
ledger.jsonl (every finished call of the proof search with author, duration,
and produced provenance addresses).
"""

from __future__ import annotations

import html
import math
from pathlib import Path
from shared import subprojects
import re
import time

from shared import board
import graphs
from shared import ledger
import projects
from modes.tight.prover import role_of_call
from shared import roles
from shared import settings
from shared.model_runner import _board_handle_for_call
from shared.model_handoff import role_for

# Role, name, what it does. The order is the order of the pipeline.
ROLES = [
    ("literature", "Literature survey", "surveys the literature"),
    ("strategist", "Orchestrator", "directs research and synthesizes the strategy map"),
    *((f"strategist_{i}", f"Strategist #{i}", "proposes and critiques strategies") for i in range(1, 6)),
    ("strategy_judge", "Strategy judge", "judges a strategy after an attempt"),
    ("decomposer", "Decomposer", "writes the plan"),
    ("key_prover", "Key Prover", "proves the key steps"),
    ("detail_prover", "Detail Prover", "writes the routine steps and assembles the proof"),
    ("single_prover", "Prover", "writes the proof"),
    ("structural_verifier", "Structural verifier", "checks the proof's structure"),
    ("detailed_verifier", "Detailed verifier", "checks every step"),
    ("regulator", "Regulator", "decides what to do after a failure"),
    ("teacher", "Teacher", "consults the Knowledge Bank"),
    ("methodologist", "Methodologist", "identifies avoidable work and the risks of cutting it"),
    ("cartographer", "Cartographer", "maps dependencies"),
    ("connector", "Connector", "looks for links to stalled routes"),
    ("escalated_verifier", "Escalation verifier", "rechecks disputed steps"),
    ("extractor", "Evidence extractor", "locates arguments for proposed lemmas"),
    ("lemma_verifier", "Lemma verifier", "checks a lemma independently"),
    ("adversarial", "Adversarial reviewer", "tests a claim for counterexamples"),
    ("researcher", "Researcher", "tests a focused research question"),
    ("loose_verifier", "Loose verifier", "checks the candidate proof"),
    ("proof_writeup", "Proof writer", "prepares the final proof"),
    ("subagent", "Subagent", "works on a delegated task"),
    ("summary", "Summary", "writes the proof effort summary"),
]
NAME = {r: n for r, n, _ in ROLES}
# Hybrid names each agent after its organ. Keep in step with HYBRID_NAMES in web/src/lib/roles.ts.
HYBRID_NAME = {
    "strategist": "Attention Allocator", "researcher": "Explorer", "synthesizer": "Field Synthesizer",
    **dict.fromkeys(("teacher", "cartographer", "connector", "extractor"), "Field Synthesizer"),
    "immune": "Immune System", "adversarial": "Immune System", "adversarial_reviewer": "Immune System",
    "structural_verifier": "Blind Referee · Structure", "detailed_verifier": "Blind Referee · Detail",
    "escalated_verifier": "Blind Referee · Escalation", "lemma_verifier": "Blind Referee · Lemmas",
    **{f"strategist_{i}": f"Opening Reader {i}" for i in range(1, 6)},
}


# Hybrid's organs and helpers. Other roles appear only when they actually worked.
HYBRID_CARDS = {"literature", "strategist", "researcher", "synthesizer", "immune", "structural_verifier",
                "detailed_verifier", "lemma_verifier", "methodologist", "network", "summary"}


def title(role, cfg, default=None):
    """What people read for a role in this project's mode."""
    names = {**NAME, **HYBRID_NAME} if settings.research_mode(cfg) == "hybrid" else NAME
    return names.get(role, default or role)


WHAT = {r: w for r, _, w in ROLES}
_MODE = {"map": "drawing the strategy map", "expand": "adding strategies (EXPAND)",
         "reframe": "rethinking the routes (REFRAME)"}


def call_role(entry):
    handle = (entry.get("activity") or {}).get("handle") or role_of(entry.get("call", ""))
    return roles.activity_handle(roles.model_role(handle))


def role_of(call: str) -> str:
    c = (call or "").lower()
    if c.endswith("_subagent"):
        return "subagent"
    if c.startswith("private_messenger_"):
        return "network"
    if c.startswith("private_"):
        return roles.activity_handle(roles.PRIVATE.get(c.split("_")[1], "agent"))
    if c.startswith("strategist"):
        return _board_handle_for_call(c)
    if c.startswith("literature"):
        return "literature"
    if c.startswith("proof effort") or c.startswith("summary"):
        return "summary"
    return _board_handle_for_call(c) or role_of_call(call)


def doing(call: str, branch: str = "") -> str:
    """What a call is doing, in words: the role's task plus where (attempt, revision, proof)."""
    role = role_of(call)
    c = (call or "").lower()
    what = WHAT.get(role, call)
    if c.startswith("loose_"):
        rnd = re.search(r"_r(\d+)", c)
        if rnd:
            what += " in round " + rnd[1]
    elif c.startswith("verify_writeup"):
        what = "checks the final writeup"
    elif c.startswith("strategist_subproject"):
        what = "assesses a subproject request"
    elif c.startswith("strategist_cross"):
        what = "reviews transfers between strategies"
    elif c.startswith("strategist_1_ideas"):
        what = "suggests ideas for the Key Prover"
    elif c.startswith("decomposer_"):
        what = "revises the plan" if "edit" in c or "revise" in c else "builds the proof plan"
    elif role.startswith("strategist_") and c.endswith("_critique"):
        what = "critiquing peer proposals in " + c.split("_")[2].upper()
    elif role.startswith("strategist_") and c.endswith("_ideate"):
        what = "proposing strategies in " + c.split("_")[2].upper()
    elif role.startswith("strategist"):
        what = next((v for k, v in _MODE.items() if f"_{k}" in c), what)
    elif role in ("structural_verifier", "detailed_verifier") and "screen" in c:
        what = "screens the proof (low effort)" if role == "structural_verifier" else "screens each step (low effort)"
    m = re.search(r"_a(\d+)(?:_r(\d+))?(?:_p(\d+))?", c)
    where = []
    if m:
        where.append(f"attempt {m.group(1)}")
        if m.group(2):
            where.append(f"revision {m.group(2)}")
        if m.group(3):
            where.append(f"proof {m.group(3)}")
    j = re.search(r"strategy_judge_a\d+_(\w+)", call or "")
    if j:
        where.append(j.group(1))
    if branch:
        where.insert(0, branch)
    return what + (f" · {' · '.join(where)}" if where else "")


def assignment(entry, cfg):
    job = entry.get("activity") or {}
    call, branch = entry.get("call", ""), entry.get("branch", "")
    mode = job.get("mode") or settings.harness_mode(cfg)
    if mode == "conference":
        mode = "seminar"
    if call.startswith(("loose_", "private_researcher_")):
        mode = "loose"
    task = (job.get("task") or doing(call, branch)).replace("Hybrid Chair ·", "Attention Allocator ·")
    extra = [branch if job.get("task") else "", job.get("route")]
    if job.get("task") and (stage := re.search(r"_a(\d+)_r(\d+)_p(\d+)", call)):
        extra.extend(["attempt " + stage[1], "revision " + stage[2], "proof " + stage[3]])
    elif job.get("attempt") and "_a" + str(job["attempt"]) not in call:
        extra.append("attempt " + str(job["attempt"]))
    task = " / ".join(str(part) for part in (task, *extra) if part)
    return dict(mode=mode.upper(), task=task, subject=job.get("subject") or "")


def _ago(seconds: float | None) -> str:
    if seconds is None:
        return ""
    s = int(max(0, seconds))
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m {s % 60:02d}s"
    return f"{s // 3600}h {s % 3600 // 60:02d}m"


def _ts(entry: dict) -> float:
    try:
        return time.mktime(time.strptime(entry["ts"], "%Y-%m-%d %H:%M:%S"))
    except (KeyError, ValueError):
        return 0.0


def _expected(config: dict) -> list[str]:
    d = (config or {}).get("decomposition", {}) or {}
    strat = settings.strategist(config or {})
    split = d.get("prover_mode", "single") == "split"
    # Idle specialists must exist before a first ledger entry, including opt-ins.
    specialists = [roles.activity_handle(key) for key in roles.SPECIALISTS]
    if settings.harness_mode(config) == "loose":
        return ["literature", "key_prover", "loose_verifier", "summary", "network",
                "teacher", "lemma_verifier", "adversarial", "methodologist"]
    roster = ["literature"]
    if strat["enabled"]:
        roster.append("strategist")
        roster.extend(f"strategist_{i}" for i in range(1, strat["count"] + 1))
        roster.append("strategy_judge")
    roster.append("decomposer")
    roster += ["key_prover", "detail_prover"] if split else ["single_prover"]
    roster += ["structural_verifier", "detailed_verifier", "regulator", "summary"]
    return roster + specialists + ["methodologist"]


def _assigned_model(cfg: dict, role: str) -> str:
    """Read the saved assignment independently of active and historical calls."""
    role = roles.model_role(role)
    if role in roles.SPECIALISTS or role in ("key_prover","methodologist"):
        resolved = roles.agent(cfg, role)
        provider, model = projects._model_of(cfg, resolved)
        effort = projects.effort_label(provider, projects._effort_of(cfg, resolved), model)
        return " ".join(filter(None, (model, effort if effort != "default" else ""))) if model else ""
    if role == "easy_path_verify":
        role = "detailed_verifier"
    if role.startswith("verify_writeup_"):
        role = "loose_verifier"
    if role.startswith(("loose_prover", "loose_verifier")):
        role = "_".join(role.split("_")[:2])
        raw = (cfg.get("loose") or {}).get(role[6:]) or {}
    elif role in ("literature", "summary") or role.startswith("proof_writeup"):
        role = {"literature": "literature_survey", "summary": "proof_summary"}.get(role, "proof_writeup")
        raw = (cfg.get("pipeline") or {}).get(role) or {}
    elif role.startswith("strategist_") and role in NAME:
        raw = projects._seat_cfg(cfg, int(role[-1]))
    elif role in NAME:
        raw = ((cfg.get("decomposition") or {}).get("models") or {}).get(role) or {}
    else:
        return ""
    tier = role_for(cfg, role)
    if not raw and not tier:
        return ""
    resolved = roles.apply_tier(cfg, raw, default_tier=tier)
    provider, model = projects._model_of(cfg, resolved)
    effort = projects.effort_label(provider, projects._effort_of(cfg, resolved), model)
    return " ".join(filter(None, (model, effort if effort != "default" else ""))) if model else ""


def agent_handle(entry: dict, role: str) -> str:
    """The Board address a call answers to: its exact assignment (key_prover_a8_r3_p1,
    teacher_j3) when it had one, else its role. Same rule as the strategy-map picker."""
    job = entry.get("activity") or {}
    return board.address(job.get("address") or "") or board.address(entry.get("call", "")) or role


def agent_key(entry: dict, role: str) -> str:
    """One agent, for counting: retries of a call and a continued session are the same
    agent; otherwise each call is its own. The ledger records no session ids."""
    handle = agent_handle(entry, role)
    if handle != role or role == "strategist" or re.fullmatch(r"strategist_\d", role):
        return handle  # an exact assignment, the Orchestrator, or a panel seat
    call = entry.get("call", "")
    # A scheduled Hybrid reading resumes the same Board address on every turn.
    if re.fullmatch(r"(?:turn|investigation|hybrid)_" + re.escape(handle) + r"_\d+", call):
        from shared import provider_sessions
        if not provider_sessions.independent(handle):
            return handle
    if loose := re.match(r"(loose_prover_.+?)_r\d+$", call):
        return loose[1]  # one persistent session per Loose branch
    branch = entry.get("branch") or (entry.get("author") or "").partition("@")[2]
    return "|".join(map(str, (call, (entry.get("activity") or {}).get("attempt") or "", branch)))


def agent_rows(out: str, hb: dict | None = None, config: dict | None = None) -> list[dict]:
    """One row per agent role: working now, last call, model, calls, agents, time spent."""
    hb = hb or projects.heartbeat(out)
    now = time.time()
    rows: dict[str, dict] = {}

    cfg = config if config is not None else projects.config(out)

    def row(role):
        return rows.setdefault(role, {"role": role, "name": title(role, cfg), "active": [], "ids": set(),
                                      "last": None, "calls": 0, "failed": 0, "seconds": 0.0, "model": ""})

    for r in _expected(cfg):
        row(r)
    for e in ledger.entries(out):
        role = call_role(e)
        r = row(role)
        r["calls"] += 1
        r["ids"].add(agent_key(e, role))
        r["failed"] += 0 if e.get("ok", True) else 1
        r["seconds"] += e.get("seconds") or 0
        r["model"] = e.get("model") or r["model"]
        branch = (e.get("author") or "").partition("@")[2]
        last = {"activity": e.get("activity"), "call": e.get("call", ""), "branch": branch, "ended": _ts(e), "ok": e.get("ok", True)}
        if not r["last"] or last["ended"] >= r["last"]["ended"]:
            r["last"] = last
    for c in hb.get("recent", []):
        role = call_role(c)
        if role not in ("literature", "summary"):
            continue
        r = row(role)
        r["calls"] += 1
        r["ids"].add(agent_key(c, role))
        r["failed"] += 0 if c.get("outcome") == "ok" else 1
        r["seconds"] += max(0.0, c.get("ended", 0) - c.get("started", 0))
        r["last"] = {"call": c.get("call", ""), "branch": c.get("branch", ""), "ended": c.get("ended", 0),
                     "ok": c.get("outcome") == "ok"}
        r["model"] = " ".join(x for x in (c.get("model"), c.get("effort")) if x) or r["model"]
    for c in hb.get("active", []):
        role = call_role(c)
        r = row(role)
        r["ids"].add(agent_key(c, role))
        r["active"].append({**c, **assignment(c, cfg), "handle": agent_handle(c, role),
                            "elapsed": now - c.get("started", now)})
        r["model"] = " ".join(x for x in (c.get("model"), c.get("effort")) if x) or r["model"]
    enabled = set(roles.active_specialists(cfg))
    enabled.update(("methodologist", "extractor", "teacher", "cartographer", "connector"))
    if settings.research(cfg)["chair_led"]:
        enabled.add("researcher")
        enabled.discard("lemma_verifier")
    hybrid = settings.research_mode(cfg) == "hybrid"
    if hybrid:
        rows = {k: r for k, r in rows.items() if k in HYBRID_CARDS or r["calls"] or r["active"]}
    for role, r in rows.items():
        r["agents"] = len(r.pop("ids"))
        key = roles.model_role(role)
        if key in roles.SPECIALISTS:
            r["disabled"] = not r["active"] and key not in enabled
            if not hybrid or role not in HYBRID_NAME:
                r["name"] = projects.AGENTS[key][0]
        r["model"] = _assigned_model(cfg, role) or r["model"]
    order = {r: i for i, (r, _, _) in enumerate(ROLES)}
    return sorted(rows.values(), key=lambda r: order.get(r["role"], 99))


def flow_usage(out: str) -> list[dict]:
    """One receipt per tracked provider call. Ledger rows alone do not imply a charge."""
    from utils import parse_token_usage
    data = parse_token_usage(out) or {}
    def count(value):
        return value if type(value) in (float, int) and math.isfinite(value) and value > 0 else 0
    result = []
    for idx, call in enumerate(data.get("calls") or []):
        if not isinstance(call, dict):
            continue
        at = _ts({"ts": call.get("timestamp") or ""})
        name = str(call.get("name") or call.get("role") or "Unassigned")
        result.append(dict(id=f"{call.get('call') or idx + 1}/{at}/{name}", at=at,
                           call=name, model=call.get("model") or "", provider=call.get("provider") or "",
                           input=count(call.get("input_tokens")), output=count(call.get("output_tokens")),
                           cacheRead=count(call.get("cache_read_tokens")), cacheWrite=count(call.get("cache_creation_tokens")),
                           uncertain=call.get("provider")=="codex" and not call.get("codex_meter"),
                           usd=count(call.get("cost_usd")) or None))
    return result


def timeline_lanes(out: str, hb: dict | None = None) -> dict:
    """Chronological swimlane events grouped by branch (main, b1, b2, ...)."""
    cfg = projects.config(out)
    hb = hb or projects.heartbeat(out)
    now = time.time()
    events: list[dict] = []
    for entry_index, e in enumerate(ledger.entries(out)):
        end = _ts(e)
        dur = float(e.get("seconds") or 0.0)
        if not end:
            continue
        start = max(0.0, end - max(dur, 1.0))
        branch = (e.get("author") or "").partition("@")[2] or "main"
        role = call_role(e)
        events.append({
            "receipt": f"{entry_index}/{end}",
            "branch": branch,
            "role": role,
            "role_name": title(role, cfg),
            "agent": agent_key(e, role),
            "handle": agent_handle(e, role),
            "activity": e.get("activity"),
            "call": e.get("call", ""),
            "model": e.get("model", ""),
            "start": start,
            "end": end,
            "seconds": dur,
            "ok": bool(e.get("ok", True)),
            "active": False,
            "waiting": False,
            "artifacts": [a.get("address", "") for a in (e.get("artifacts") or []) if a.get("address")],
        })
    for c in hb.get("recent", []):
        role = call_role(c)
        if role not in ("literature", "summary"):
            continue
        start, end = float(c.get("started") or 0.0), float(c.get("ended") or 0.0)
        if not end or any(e["call"] == c.get("call") and abs(e["end"] - end) < 1.5 for e in events):
            continue
        events.append({
            "branch": c.get("branch") or "main",
            "role": role,
            "role_name": title(role, cfg),
            "agent": agent_key(c, role),
            "handle": agent_handle(c, role),
            "activity": c.get("activity"),
            "call": c.get("call", ""),
            "model": " ".join(x for x in (c.get("model"), c.get("effort")) if x),
            "start": start or max(0.0, end - 1.0),
            "end": end,
            "seconds": max(0.0, end - start),
            "ok": c.get("outcome") == "ok",
            "active": False,
            "waiting": False,
            "artifacts": [],
        })
    for c in hb.get("active", []):
        start = float(c.get("started") or now)
        role = call_role(c)
        events.append({
            "branch": c.get("branch") or "main",
            "role": role,
            "role_name": title(role, cfg),
            "agent": agent_key(c, role),
            "handle": agent_handle(c, role),
            "activity": c.get("activity"),
            "call": c.get("call", ""),
            "model": " ".join(x for x in (c.get("model"), c.get("effort")) if x),
            "start": start,
            "end": max(now, start + 1.0),
            "seconds": max(0.0, now - start),
            "ok": True,
            "active": True,
            "waiting": bool(c.get("waiting_until")),
            "artifacts": [],
        })

    if not events:
        return {"lanes": [], "events": [], "t0": 0.0, "t1": 0.0, "span": 0.0}

    events.sort(key=lambda x: (x["start"], x["end"]))
    t0 = min(e["start"] for e in events)
    t1 = max(e["end"] for e in events)
    span = max(1.0, t1 - t0)
    by_branch: dict[str, list[dict]] = {}
    for e in events:
        e["left_pct"] = max(0.0, min(97.5, 100.0 * (e["start"] - t0) / span))
        e["width_pct"] = max(2.2, min(100.0 - e["left_pct"], 100.0 * max(1.0, e["end"] - e["start"]) / span))
        by_branch.setdefault(e["branch"], []).append(e)

    lane_order = sorted(by_branch.keys(), key=lambda b: (0 if b == "main" else 1, b))
    lanes = [{"branch": b, "events": by_branch[b]} for b in lane_order]
    return {"lanes": lanes, "events": events, "t0": t0, "t1": t1, "span": span}


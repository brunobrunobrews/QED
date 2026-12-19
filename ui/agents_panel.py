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
import subprojects
import re
import time

import board
import graphs
import ledger
import projects
import theme
from decomposition_prover import role_of_call
import roles
import settings
from model_runner import _board_handle_for_call
from model_handoff import role_for
from widgets import copy_pill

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
WHAT = {r: w for r, _, w in ROLES}
_MODE = {"map": "drawing the strategy map", "expand": "adding strategies (EXPAND)",
         "reframe": "rethinking the routes (REFRAME)"}


def call_role(entry):
    handle = (entry.get("activity") or {}).get("handle") or role_of(entry.get("call", ""))
    return "key_prover" if handle == "loose_prover" else handle


def role_of(call: str) -> str:
    c = (call or "").lower()
    if c.endswith("_subagent"):
        return "subagent"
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
    task = (job.get("task") or doing(call, branch)).replace("Hybrid Chair ·", "Hybrid Orchestrator ·")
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
        return ["literature", "key_prover", "loose_verifier", "summary",
                "teacher", "lemma_verifier", "adversarial"]
    roster = ["literature"]
    if strat["enabled"]:
        roster.append("strategist")
        roster.extend(f"strategist_{i}" for i in range(1, strat["count"] + 1))
        roster.append("strategy_judge")
    roster.append("decomposer")
    roster += ["key_prover", "detail_prover"] if split else ["single_prover"]
    roster += ["structural_verifier", "detailed_verifier", "regulator", "summary"]
    return roster + specialists


def _assigned_model(cfg: dict, role: str) -> str:
    """Read the saved assignment independently of active and historical calls."""
    role = roles.model_role(role)
    if role in roles.SPECIALISTS or role == "key_prover":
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
    if loose := re.match(r"(loose_prover_.+?)_r\d+$", call):
        return loose[1]  # one persistent session per Loose branch
    branch = entry.get("branch") or (entry.get("author") or "").partition("@")[2]
    return "|".join(map(str, (call, (entry.get("activity") or {}).get("attempt") or "", branch)))


def agent_rows(out: str, hb: dict | None = None, config: dict | None = None) -> list[dict]:
    """One row per agent role: working now, last call, model, calls, agents, time spent."""
    hb = hb or projects.heartbeat(out)
    now = time.time()
    rows: dict[str, dict] = {}

    def row(role):
        return rows.setdefault(role, {"role": role, "name": NAME.get(role, role), "active": [], "ids": set(),
                                      "last": None, "calls": 0, "failed": 0, "seconds": 0.0, "model": ""})

    cfg = config if config is not None else projects.config(out)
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
    enabled.update(("extractor", "teacher", "cartographer", "connector"))
    if settings.research(cfg)["chair_led"]:
        enabled.add("researcher")
        enabled.discard("lemma_verifier")
    for role, r in rows.items():
        r["agents"] = len(r.pop("ids"))
        key = roles.model_role(role)
        if key in roles.SPECIALISTS:
            r["disabled"] = not r["active"] and key not in enabled
            r["name"] = projects.AGENTS[key][0]
        r["model"] = _assigned_model(cfg, role) or r["model"]
    order = {r: i for i, (r, _, _) in enumerate(ROLES)}
    return sorted(rows.values(), key=lambda r: order.get(r["role"], 99))


def flow_usage(out: str) -> list[dict]:
    """One receipt per tracked provider call. Ledger rows alone do not imply a charge."""
    data = subprojects.read_object(Path(out, "token_usage.json"))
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
                           usd=count(call.get("cost_usd")) or None))
    return result


def timeline_lanes(out: str, hb: dict | None = None) -> dict:
    """Chronological swimlane events grouped by branch (main, b1, b2, ...)."""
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
            "role_name": NAME.get(role, role),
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
            "role_name": NAME.get(role, role),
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
            "role_name": NAME.get(role, role),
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


_CSS = """<style>
.qa-hb{display:flex;align-items:center;gap:0.55rem;margin:0.15rem 0 0.85rem;
 font-family:var(--font-body,"Open Sans",sans-serif);font-size:0.86rem;color:var(--text-muted,#9A998F)}
.qa-hb b{font-family:var(--font-ui,"Molengo",sans-serif);color:var(--text,#ECEBE4);font-weight:600}
.qa-dot{width:0.58rem;height:0.58rem;border-radius:50%;flex:none}
.qa-dot.alive{background:var(--ok,#5FD38D);animation:qa-pulse 1.6s ease-out infinite}
.qa-dot.quiet{background:var(--warn,#F0B956)}
.qa-dot.starting{background:var(--accent,#9DD3F5);animation:qa-pulse 1.6s ease-out infinite}
.qa-dot.ended,.qa-dot.none,.qa-dot.silent{background:var(--text-dim,#6F6E68)}
@keyframes qa-pulse{0%{box-shadow:0 0 0 0 rgba(95,211,141,.5)}100%{box-shadow:0 0 0 8px rgba(95,211,141,0)}}
@media (prefers-reduced-motion:reduce){.qa-dot,.qa-bar.live{animation:none!important}}
/* Swimlane timeline */
.qa-swim{background:var(--surface,#1C1C1A);border:1px solid var(--border-subtle,#262623);
 border-radius:0.9rem;padding:0.75rem 0.9rem;margin-bottom:0.85rem}
.qa-swim-head{display:flex;align-items:center;justify-content:space-between;margin-bottom:0.55rem;
 font-family:var(--font-ui,"Molengo",sans-serif);font-size:0.78rem;color:var(--text-muted,#9A998F);
 text-transform:uppercase;letter-spacing:.08em}
.qa-swim-span{font-family:var(--font-mono,monospace);font-size:0.72rem;text-transform:none;letter-spacing:0}
.qa-lane{display:grid;grid-template-columns:4.2rem 1fr;align-items:center;gap:0.65rem;margin-bottom:0.42rem}
.qa-lane:last-child{margin-bottom:0}
.qa-lane-lbl{font-family:var(--font-mono,monospace);font-size:0.72rem;color:var(--text-secondary,#B4B2A9);
 padding:0.14rem 0.5rem;border-radius:999px;background:var(--surface-2,#242421);
 border:1px solid var(--border-subtle,#262623);text-align:center}
.qa-track{position:relative;height:1.65rem;border-radius:999px;background:var(--bg,#141413);
 border:1px solid var(--border-subtle,#262623);overflow:hidden}
.qa-bar{position:absolute;top:0.2rem;bottom:0.2rem;border-radius:999px;opacity:0.88;
 display:flex;align-items:center;padding:0 0.38rem;box-sizing:border-box;overflow:hidden;
 font-family:var(--font-ui,"Molengo",sans-serif);font-size:0.68rem;font-weight:600;color:#141413;
 white-space:nowrap;text-overflow:ellipsis;transition:opacity 140ms ease,transform 140ms var(--ease-out,ease)}
.qa-bar:hover{opacity:1;z-index:2;transform:scaleY(1.08)}
.qa-bar.bad{box-shadow:inset 0 0 0 2px var(--bad,#F2867C)}
.qa-bar.live{animation:qa-shimmer 1.8s ease-in-out infinite}
@keyframes qa-shimmer{0%,100%{opacity:.95}50%{opacity:.58}}
/* Agents table */
.qa-t{width:100%;border-collapse:collapse;font-family:var(--font-body,"Open Sans",sans-serif);font-size:0.86rem}
.qa-t th{text-align:left;color:var(--text-muted,#9A998F);font-family:var(--font-ui,"Molengo",sans-serif);
 font-weight:600;font-size:0.74rem;text-transform:uppercase;letter-spacing:.08em;
 padding:0.42rem 0.65rem;border-bottom:1px solid var(--border,#343430)}
.qa-t td{padding:0.54rem 0.65rem;border-bottom:1px solid var(--border-subtle,#262623);vertical-align:top;color:var(--text-secondary,#B4B2A9)}
.qa-t td.n{white-space:nowrap;font-family:var(--font-ui,"Molengo",sans-serif);color:var(--text,#ECEBE4)}
.qa-t td.num{text-align:right;white-space:nowrap;font-family:var(--font-mono,monospace);font-size:0.8rem;font-variant-numeric:tabular-nums}
.qa-r{display:inline-block;width:0.55rem;height:0.55rem;border-radius:0.18rem;margin-right:0.5rem;vertical-align:0}
.qa-w{color:var(--text,#ECEBE4)}
.qa-w i{font-style:normal;font-family:var(--font-mono,monospace);font-size:0.8rem;color:var(--ok,#5FD38D);font-variant-numeric:tabular-nums}
.qa-m{color:var(--text-dim,#6F6E68)}
.qa-bad{color:var(--bad,#F2867C)}
.qa-t tr{transition:opacity 160ms var(--ease-out,ease),background-color 140ms ease}
.qa-t tr.on td{background:var(--ok-bg,rgba(95,211,141,.10))}
.qa-t.qa-has-active tr.idle{opacity:0.54}
.qa-t.qa-has-active tr.idle:hover{opacity:1}
</style>"""


def heartbeat_html(hb: dict, compact: bool = False) -> str:
    state, age, n = hb["state"], hb["age"], len(hb["active"])
    if state == "alive" and hb.get("waiting_until"):
        text = (f"<b style='color:var(--warn,#F0B956)'>Waiting for quota</b> · resumes at "
                f"{time.strftime('%H:%M', time.localtime(hb['waiting_until']))}"
                + ("" if compact else " · the run is alive and keeps every finished turn"))
    elif state == "alive":
        text = f"<b>Alive</b> · last beat {_ago(age)} ago · {n} agent{'s' if n != 1 else ''} working"
        text += f" · {html.escape(hb['stage'])}" if hb.get("stage") and not compact else ""
    elif state == "quiet":
        text = (f"<b style='color:var(--warn,#F0B956)'>No heartbeat for {_ago(age)}</b> · the process is alive but silent"
                + ("" if compact else "; it may be stuck"))
    elif state == "starting":
        text = "<b>Starting</b> · checking the models (smoke test)"
    elif state == "silent":
        text = ("<b>Running</b> · no heartbeat" + ("" if compact else
                " — this run was started by a version without heartbeats, or its start-up is hanging"))
    elif state == "ended":
        text = f"Not running · last beat {_ago(age)} ago" + (f" ({html.escape(hb['ended'])})" if hb.get("ended") else "")
    else:
        text = "Not running"
    indicator = (
        theme.spinner_html()
        if state in ("alive", "starting") and not hb.get("waiting_until")
        else f'<span class="qa-dot {state}"></span>'
    )
    return f'<div class="qa-hb">{indicator}<span>{text}</span></div>'


def _swimlane_html(tl: dict) -> str:
    if not tl["lanes"]:
        return ""
    lane_rows = []
    for lane in tl["lanes"]:
        bars = []
        for ev in lane["events"]:
            color = graphs._role_color(ev["role"]) if ev["role"] != "summary" else graphs.H["mute"]
            cls = "qa-bar" + (" live" if ev["active"] else "") + (" bad" if not ev["ok"] else "")
            status_s = "waiting for quota" if ev["waiting"] else ("running" if ev["active"] else ("ok" if ev["ok"] else "failed"))
            tip = f"{ev['role_name']} ({ev['call']}) · {ev['model'] or 'default'} · {_ago(ev['seconds'])} · {status_s}"
            if ev["artifacts"]:
                tip += f" · {len(ev['artifacts'])} artifact(s)"
            label = ev["role_name"] if ev["width_pct"] >= 8.5 else ""
            bars.append(
                f'<div class="{cls}" style="left:{ev["left_pct"]:.2f}%;width:{ev["width_pct"]:.2f}%;'
                f'background:{color}" title="{html.escape(tip)}">{html.escape(label)}</div>'
            )
        lane_rows.append(
            f'<div class="qa-lane"><span class="qa-lane-lbl">{html.escape(lane["branch"])}</span>'
            f'<div class="qa-track">{"".join(bars)}</div></div>'
        )
    span_s = f"{len(tl['events'])} calls · {_ago(tl['span'])} span"
    return (
        f'<div class="qa-swim">'
        f'<div class="qa-swim-head"><span>Branch swimlane timeline</span>'
        f'<span class="qa-swim-span">{html.escape(span_s)}</span></div>'
        + "".join(lane_rows)
        + "</div>"
    )


def render(out: str, config: dict | None = None) -> None:
    import streamlit as st
    theme.section_header("Agents", "Branch swimlane timeline, live role activity, and communication graph.")
    hb = projects.heartbeat(out)
    tl = timeline_lanes(out, hb)
    rows = agent_rows(out, hb, config)
    has_active = any(r["active"] for r in rows)

    body = []
    for r in rows:
        color = graphs._role_color(r["role"]) if r["role"] not in ("summary",) else graphs.H["mute"]
        if r["active"]:
            status = "<br>".join(
                f'<span class="qa-w">{html.escape(doing(a.get("call", ""), a.get("branch", "")))} '
                + (f'<b style="color:var(--warn,#F0B956);font-weight:600">waiting for quota until '
                   f'{time.strftime("%H:%M", time.localtime(a["waiting_until"]))}</b>' if a.get("waiting_until")
                   else f'<i>{_ago(a["elapsed"])}</i>') + '</span>' for a in r["active"])
        elif r["last"]:
            l = r["last"]
            mark = "" if l["ok"] else ' <span class="qa-bad">failed</span>'
            status = (f'<span class="qa-m">idle · last: {html.escape(doing(l["call"], l["branch"]))}, '
                      f'{_ago(time.time() - l["ended"])} ago</span>{mark}' if l["ended"] else
                      f'<span class="qa-m">idle · last: {html.escape(doing(l["call"], l["branch"]))}</span>{mark}')
        else:
            status = '<span class="qa-m">not used yet</span>'
        failed = f' <span class="qa-bad">({r["failed"]} failed)</span>' if r["failed"] else ""
        row_cls = "on" if r["active"] else "idle"
        body.append(
            f'<tr class="{row_cls}"><td class="n"><span class="qa-r" style="background:{color}"></span>'
            f'{html.escape(r["name"])}</td><td>{status}</td><td class="n qa-m">{html.escape(r["model"] or "—")}</td>'
            f'<td class="num">{r["calls"]}{failed}</td><td class="num">{_ago(r["seconds"]) if r["seconds"] else "—"}</td></tr>')
    table_cls = "qa-t qa-has-active" if has_active else "qa-t"
    st.html(_CSS + heartbeat_html(hb) + _swimlane_html(tl) +
            f'<table class="{table_cls}"><tr><th>Agent</th><th>Now</th><th>Model</th><th>Calls</th><th>Time</th></tr>'
            + "".join(body) + "</table>")

    # Call Inspector: inspect any call from the swimlane with copyable qed: artifacts
    if tl["events"]:
        with st.expander("Inspect call artifacts", expanded=False):
            rev_events = list(reversed(tl["events"]))
            idx = st.selectbox(
                "Call",
                range(len(rev_events)),
                format_func=lambda i: (
                    f"{rev_events[i]['branch']} · {rev_events[i]['role_name']} ({rev_events[i]['call']}) · "
                    f"{_ago(rev_events[i]['seconds'])}"
                ),
                key=f"swim_pick_{out}",
                label_visibility="collapsed",
            )
            ev = rev_events[idx]
            st.caption(
                f"Model: `{ev['model'] or 'default'}` · Duration: `{_ago(ev['seconds'])}` · "
                f"Status: **{'running' if ev['active'] else ('ok' if ev['ok'] else 'failed')}**"
            )
            if ev["artifacts"]:
                for ai, addr in enumerate(ev["artifacts"][:6]):
                    copy_pill(f"swim_art_{out}_{idx}_{ai}", addr)
            else:
                st.caption("No recorded file or bank artifacts for this call.")

    st.caption("The pipeline beats every 5 s while running; a beat older than "
               f"{projects.QUIET_AFTER} s with the process alive means it may be stuck.")
    st.markdown("#### Messages between agents")
    graphs.render_comm(out)

"""Agents view: which agents this project has, what each one is doing now, and
the heartbeat that says the run is alive (model_runner writes heartbeat.json).

Sources: heartbeat.json (calls in flight and the last ones to finish, including
the literature survey and the summary) and ledger.jsonl (every finished call of
the proof search, with its author and duration).
"""

from __future__ import annotations

import html
import re
import time

import graphs
import ledger
import projects
from decomposition_prover import role_of_call

# Role, name, what it does. The order is the order of the pipeline.
ROLES = [
    ("literature", "Literature survey", "surveys the literature"),
    ("strategist", "Strategist", "maps routes to the theorem"),
    ("strategy_judge", "Strategy judge", "judges a strategy after an attempt"),
    ("decomposer", "Composer", "writes the plan"),
    ("key_prover", "Key prover", "proves the key steps"),
    ("detail_prover", "Detail prover", "writes the routine steps and assembles the proof"),
    ("single_prover", "Prover", "writes the proof"),
    ("structural_verifier", "Structural verifier", "checks the proof's structure"),
    ("detailed_verifier", "Detailed verifier", "checks every step"),
    ("regulator", "Regulator", "decides what to do after a failure"),
    ("verdict", "Verdict", "reads the verifiers' verdict"),
    ("librarian", "Librarian", "sorts the brief and answers bank questions"),
    ("summary", "Summary", "writes the proof effort summary"),
]
NAME = {r: n for r, n, _ in ROLES}
WHAT = {r: w for r, _, w in ROLES}
_MODE = {"map": "drawing the strategy map", "expand": "adding strategies (EXPAND)",
         "reframe": "rethinking the routes (REFRAME)"}


def role_of(call: str) -> str:
    c = (call or "").lower()
    if c.startswith("literature"):
        return "literature"
    if c.startswith("proof effort") or c.startswith("summary"):
        return "summary"
    return role_of_call(call)


def doing(call: str, branch: str = "") -> str:
    """What a call is doing, in words: the role's task plus where (attempt, plan, proof)."""
    role = role_of(call)
    c = (call or "").lower()
    what = WHAT.get(role, call)
    if role == "strategist":
        what = next((v for k, v in _MODE.items() if f"_{k}" in c), what)
    elif role == "librarian":
        what = "sorting the brief" if "brief" in c else "answering a bank question"
    elif role in ("structural_verifier", "detailed_verifier") and "screen" in c:
        what = "screens the proof (low effort)" if role == "structural_verifier" else "screens each step (low effort)"
    m = re.search(r"_a(\d+)(?:_r(\d+))?(?:_p(\d+))?", c)
    where = []
    if m:
        where.append(f"attempt {m.group(1)}")
        if m.group(2):
            where.append(f"plan {m.group(2)}")
        if m.group(3):
            where.append(f"proof {m.group(3)}")
    j = re.search(r"strategy_judge_a\d+_(\w+)", call or "")
    if j:
        where.append(j.group(1))
    if branch:
        where.insert(0, branch)
    return what + (f" · {' · '.join(where)}" if where else "")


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
    strat = (d.get("strategist", {}) or {}).get("enabled", False)
    split = d.get("prover_mode", "single") == "split"
    roles = ["literature"] + (["strategist", "strategy_judge"] if strat else []) + ["decomposer"]
    roles += ["key_prover", "detail_prover"] if split else ["single_prover"]
    roles += ["structural_verifier", "detailed_verifier", "regulator", "librarian", "summary"]
    return roles


def agent_rows(out: str, hb: dict | None = None, config: dict | None = None) -> list[dict]:
    """One row per agent role: working now, last call, model, calls, time spent."""
    hb = hb or projects.heartbeat(out)
    now = time.time()
    rows: dict[str, dict] = {}

    def row(role):
        return rows.setdefault(role, {"role": role, "name": NAME.get(role, role), "active": [],
                                      "last": None, "calls": 0, "failed": 0, "seconds": 0.0, "model": ""})

    for r in _expected(config if config is not None else projects.config(out)):
        row(r)
    for e in ledger.entries(out):
        r = row(role_of(e.get("call", "")))
        r["calls"] += 1
        r["failed"] += 0 if e.get("ok", True) else 1
        r["seconds"] += e.get("seconds") or 0
        r["model"] = e.get("model") or r["model"]
        branch = (e.get("author") or "").partition("@")[2]
        last = {"call": e.get("call", ""), "branch": branch, "ended": _ts(e), "ok": e.get("ok", True)}
        if not r["last"] or last["ended"] >= r["last"]["ended"]:
            r["last"] = last
    for c in hb.get("recent", []):     # the survey and the summary are not in the ledger
        role = role_of(c.get("call", ""))
        if role not in ("literature", "summary"):
            continue
        r = row(role)
        r["calls"] += 1
        r["failed"] += 0 if c.get("outcome") == "ok" else 1
        r["seconds"] += max(0.0, c.get("ended", 0) - c.get("started", 0))
        r["last"] = {"call": c.get("call", ""), "branch": c.get("branch", ""), "ended": c.get("ended", 0),
                     "ok": c.get("outcome") == "ok"}
        r["model"] = " ".join(x for x in (c.get("model"), c.get("effort")) if x) or r["model"]
    for c in hb.get("active", []):
        r = row(role_of(c.get("call", "")))
        r["active"].append({**c, "elapsed": now - c.get("started", now)})
        r["model"] = " ".join(x for x in (c.get("model"), c.get("effort")) if x) or r["model"]
    order = {r: i for i, (r, _, _) in enumerate(ROLES)}
    return sorted(rows.values(), key=lambda r: order.get(r["role"], 99))


_CSS = """<style>
.qa-hb{display:flex;align-items:center;gap:10px;margin:2px 0 14px;font-size:14px;color:#9aa3b2}
.qa-hb b{color:#e6e8ec;font-weight:600}
.qa-dot{width:10px;height:10px;border-radius:50%;flex:none}
.qa-dot.alive{background:#3ddc84;animation:qa-pulse 1.6s ease-out infinite}
.qa-dot.quiet{background:#f2b33d}.qa-dot.starting{background:#7aa2ff;animation:qa-pulse 1.6s ease-out infinite}
.qa-dot.ended,.qa-dot.none,.qa-dot.silent{background:#6b7384}
@keyframes qa-pulse{0%{box-shadow:0 0 0 0 rgba(61,220,132,.55)}100%{box-shadow:0 0 0 9px rgba(61,220,132,0)}}
@media (prefers-reduced-motion:reduce){.qa-dot{animation:none!important}}
.qa-t{width:100%;border-collapse:collapse;font-size:13.5px}
.qa-t th{text-align:left;color:#9aa3b2;font-weight:600;font-size:11px;text-transform:uppercase;letter-spacing:.08em;
 padding:6px 10px;border-bottom:1px solid #2a2f3a}
.qa-t td{padding:8px 10px;border-bottom:1px solid #2a2f3a;vertical-align:top;color:#d5d9e0}
.qa-t td.n{white-space:nowrap}.qa-t td.num{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}
.qa-r{display:inline-block;width:9px;height:9px;border-radius:3px;margin-right:8px;vertical-align:0}
.qa-w{color:#e6e8ec}.qa-w i{font-style:normal;color:#3ddc84;font-variant-numeric:tabular-nums}
.qa-m{color:#6b7384}.qa-bad{color:#ff6b6b}
.qa-t tr.on td{background:rgba(61,220,132,.05)}
</style>"""


def heartbeat_html(hb: dict, compact: bool = False) -> str:
    state, age, n = hb["state"], hb["age"], len(hb["active"])
    if state == "alive" and hb.get("waiting_until"):
        text = (f"<b style='color:#f2b33d'>Waiting for quota</b> · resumes at "
                f"{time.strftime('%H:%M', time.localtime(hb['waiting_until']))}"
                + ("" if compact else " · the run is alive and keeps every finished turn"))
    elif state == "alive":
        text = f"<b>Alive</b> · last beat {_ago(age)} ago · {n} agent{'s' if n != 1 else ''} working"
        text += f" · {html.escape(hb['stage'])}" if hb.get("stage") and not compact else ""
    elif state == "quiet":
        text = (f"<b style='color:#f2b33d'>No heartbeat for {_ago(age)}</b> · the process is alive but silent"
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
    return f'<div class="qa-hb"><span class="qa-dot {state}"></span><span>{text}</span></div>'


def render(out: str, config: dict | None = None) -> None:
    import streamlit as st
    hb = projects.heartbeat(out)
    rows = agent_rows(out, hb, config)
    body = []
    for r in rows:
        color = graphs._role_color(r["role"]) if r["role"] not in ("summary",) else graphs.H["mute"]
        if r["active"]:
            status = "<br>".join(
                f'<span class="qa-w">{html.escape(doing(a.get("call", ""), a.get("branch", "")))} '
                + (f'<b style="color:#f2b33d;font-weight:600">waiting for quota until '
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
        body.append(
            f'<tr class="{"on" if r["active"] else ""}"><td class="n"><span class="qa-r" style="background:{color}"></span>'
            f'{html.escape(r["name"])}</td><td>{status}</td><td class="n qa-m">{html.escape(r["model"] or "—")}</td>'
            f'<td class="num">{r["calls"]}{failed}</td><td class="num">{_ago(r["seconds"]) if r["seconds"] else "—"}</td></tr>')
    st.html(_CSS + heartbeat_html(hb) +
            '<table class="qa-t"><tr><th>Agent</th><th>Now</th><th>Model</th><th>Calls</th><th>Time</th></tr>'
            + "".join(body) + "</table>")
    st.caption("Now: what each agent is doing and for how long (branch · attempt · plan · proof), or its last "
               "call. The pipeline beats every 5 s while it runs; a beat older than "
               f"{projects.QUIET_AFTER} s with the process alive means it may be stuck.")
    st.markdown("##### Messages between agents")
    graphs.render_comm(out)

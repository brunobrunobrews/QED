"""Live graphs for the UI, built as Graphviz DOT (rendered in the browser by
``st.graphviz_chart``; no system Graphviz needed).

- Proof graph: the current plan's lemmas / propositions / theorem with their
  dependencies and status, plus lemma-bank entries.
- Pipeline: where the run is, how often each stage ran, and the loops.
- Agent graph: who talks to whom on the board.

The ``*_dot`` functions are pure (testable without Streamlit).
"""

from __future__ import annotations

import math
import os
import re
import textwrap

import yaml
import tex
import theme

import board
import lemma_bank
from decomposition_prover import parse_failing_steps, parse_report_verdict
from utils import is_survey_complete, parse_status_md

_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def _q(text: str) -> str:
    # Control characters (e.g. "\b" of a LaTeX \begin read as a backspace)
    # make the browser's Graphviz drop every later node; turn them into spaces.
    text = _CONTROL.sub(" ", str(text))
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


# Shared palette from ui/theme.py (harmonized with docs/architecture.html).
H = {
    "panel": theme.TOKENS["panel"], "panel2": theme.TOKENS["panel2"], "line": theme.TOKENS["line"],
    "text": theme.TOKENS["text"], "mute": theme.TOKENS["mute"], "dim": theme.TOKENS["dim"],
    "accent": theme.TOKENS["accent"], "ok": theme.TOKENS["ok"], "bad": theme.TOKENS["bad"],
    "warn": theme.TOKENS["warn"], "violet": theme.TOKENS["violet"], "teal": theme.TOKENS["teal"],
}
STATUS_COLOR = {"verified": H["ok"], "accepted": H["ok"], "succeeded": H["ok"], "failing": H["bad"],
                "failed": H["bad"], "refuted": H["bad"], "blocked": H["warn"], "active": H["accent"],
                "proposed": H["violet"], "viable": H["violet"], "exhausted": H["dim"],
                "archived": H["dim"], "untried": H["dim"], "proved by architect": H["warn"]}
NODE = ('node [shape=box, style="rounded,filled", fontname="Open Sans", fontsize=11, margin="0.16,0.08", '
        f'penwidth=1.3, color="{H["line"]}", fillcolor="{H["panel2"]}", fontcolor="{H["text"]}"];')
EDGE = (f'edge [color="{H["dim"]}", penwidth=1.3, arrowsize=0.7, fontname="Open Sans", fontsize=9, '
        f'fontcolor="{H["mute"]}"];')


def _tint(color: str, a: float = 0.16) -> str:
    """``color`` laid over the panel at opacity ``a`` (the doc's tinted pills)."""
    rgb = lambda h: [int(h[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(c * a + b * (1 - a)):02x}" for c, b in zip(rgb(color), rgb(H["panel2"])))


def _h(text) -> str:
    return _CONTROL.sub(" ", str(text)).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _hl(title: str = "", body: str = "", note: str = "", note_color: str | None = None,
        title_color: str | None = None) -> str:
    """An HTML-like label: bold title, muted body lines, an optional coloured note."""
    parts = []
    if title:
        t = f"<B>{_h(title)}</B>"
        parts.append(f'<FONT COLOR="{title_color}">{t}</FONT>' if title_color else t)
    parts += [f'<FONT POINT-SIZE="9.5" COLOR="{H["mute"]}">{_h(l)}</FONT>'
              for l in str(body or "").split("\n") if l.strip()]
    if note:
        parts.append(f'<FONT POINT-SIZE="9.5" COLOR="{note_color or H["mute"]}">{_h(note)}</FONT>')
    return "<" + ("<BR/>".join(parts) or " ") + ">"


def _role_color(agent: str) -> str:
    """The doc's colour per role: strategist violet, architect blue, worker teal,
    verifiers green, regulator and librarian amber, the human amber."""
    n = agent.split("@")[0].lower()
    for prefix, color in (("human", H["warn"]), ("strateg", H["violet"]), ("librarian", H["warn"]),
                          ("regulator", H["warn"]), ("decomposer", H["accent"]), ("composer", H["accent"]),
                          ("key", H["accent"]), ("single", H["accent"]), ("detail_prover", H["teal"]),
                          ("literature", H["teal"]), ("screen", H["ok"]), ("confirm", H["ok"]),
                          ("structural", H["ok"]), ("detailed", H["ok"]), ("verdict", H["ok"]),
                          ("accepted", H["ok"])):
        if n.startswith(prefix):
            return color
    return H["mute"]


_INLINE = re.compile(r"\$\$(.+?)\$\$|\\\((.+?)\\\)|\\\[(.+?)\\\]")
_NB = " "   # textwrap does not break at it: keeps each $…$ on one line


def _wrap(text: str, width: int = 34, max_lines: int = 3) -> str:
    """Wrap a label, never inside $…$ (the page typesets those)."""
    flat = " ".join(str(text).split())
    flat = _INLINE.sub(lambda m: "$" + next(g for g in m.groups() if g is not None).strip() + "$", flat)
    flat = tex.auto(flat)                              # LaTeX written without $…$
    flat = re.sub(r"\$[^$]+\$", lambda m: m.group(0).replace(" ", _NB), flat)
    lines = [l.replace(_NB, " ") for l in textwrap.wrap(flat, width, break_long_words=False)] or [""]
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        if len(last) > width - 1:
            cut = last[: width - 1]
            if cut.count("$") % 2:                     # never leave a formula open:
                end = last.find("$", width - 1)        # finish it if short, else drop it
                cut = last[: end + 1] if 0 <= end < 2 * width else cut[: cut.rindex("$")].rstrip()
            last = cut
        lines[-1] = last + "…"
    return "\n".join(lines)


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


def _plan_nodes(out_dir: str, a: int, r: int, prefix: str = "") -> tuple[list[str], list[str], dict]:
    """DOT lines for one plan's steps (ids prefixed), the ids feeding the goal,
    and the plan state."""
    st = _plan_state(out_dir, a, r)
    plan = st["plan"]
    steps = [s for s in plan.get("steps", []) if isinstance(s, dict) and s.get("id") is not None]
    keys = {str(k) for k in plan.get("key_steps") or []} | {
        str(s["id"]) for s in steps if s.get("is_key_step")}
    lines, used_as_input = [], set()
    for s in steps:
        sid = str(s["id"])
        is_key = sid in keys
        if st["accepted"]:
            status = "verified"
        elif sid in st["failing"]:
            status = "failing"
        elif sid in st["blocked"]:
            status = "blocked"
        else:
            status = ""
        kind = "Proposition · key" if is_key else "Lemma"
        if is_key and sid in st["key_proved"] and not status:
            status = "proved by architect"
        color = STATUS_COLOR.get(status) or (H["warn"] if is_key else H["line"])
        fill = _tint(color) if status in ("verified", "failing", "blocked") else H["panel2"]
        width = 2.2 if is_key else 1.3
        lines.append(f"{_q(prefix + sid)} [label={_hl(f'{sid} · {kind}', _wrap(s.get('statement', '')), status, color)}, "
                     f'color="{color}", fillcolor="{fill}", penwidth={width}];')
        for inp in s.get("inputs") or []:
            used_as_input.add(str(inp))
            lines.append(f"{_q(prefix + str(inp))} -> {_q(prefix + sid)};")
    sinks = [prefix + str(s["id"]) for s in steps if str(s["id"]) not in used_as_input]
    return lines, sinks, st


def proof_graph_dot(out_dir: str, attempt: int | None = None, revision: int | None = None,
                    show_bank: bool = True) -> str:
    available = plans(out_dir)
    if not available:
        return ""
    a, r = (attempt, revision) if (attempt, revision) in available else available[-1]
    lines, sinks, st = _plan_nodes(out_dir, a, r)
    plan = st["plan"]
    ids = {str(s.get("id")) for s in plan.get("steps", []) if isinstance(s, dict)}
    out = ["digraph proof {", f'rankdir=BT; bgcolor=transparent; fontcolor="{H["text"]}"; nodesep=0.3; ranksep=0.45;',
           NODE, EDGE] + lines
    goal = H["ok"] if st["accepted"] else H["accent"]
    out.append(f'"__GOAL" [label={_hl("Theorem", _wrap(plan.get("GOAL", ""), 40), "verified" if st["accepted"] else "", H["ok"])}, '
               f'penwidth=2.0, color="{goal}", fillcolor="{_tint(H["ok"]) if st["accepted"] else H["panel"]}"];')
    out += [f'{_q(sid)} -> "__GOAL";' for sid in sinks]
    if show_bank:
        for lem in lemma_bank.load(out_dir):
            src = lem["source"]
            here = src["attempt"] == a and src["revision"] == r
            if lem["status"] == "archived" and not here:
                continue
            kind = lemma_bank.KIND_LABEL.get(lem.get("kind", "lemma"), "lemma")
            title = f"{lem['id']} · {kind} · {lem['status']}"
            color = STATUS_COLOR.get(lem["status"], H["violet"])
            out.append(f'{_q(lem["id"])} [shape=note, style=filled, color="{color}", fillcolor="{_tint(color, 0.1)}", '
                       f'label={_hl(title, _wrap(lem["statement"], 30, 2))}];')
            if here and src.get("step") in ids:
                out.append(f'{_q(lem["id"])} -> {_q(src["step"])} [style=dashed, arrowhead=none, label="from", fontsize=8];')
    out.append("}")
    return "\n".join(out)




def project_graph_dot(out_dir: str, steps: bool = True, untried: bool = True, bank: bool = True,
                      all_revisions: bool = False) -> str:
    """Whole project: the theorem, every strategy (cluster), each strategy's
    attempts (with branch) and their plans' steps, plus bank records."""
    import branches
    import strategies
    smap = strategies.load_map(out_dir)
    stat = strategies.statuses(out_dir)
    avail = plans(out_dir)
    by_attempt: dict[int, list[int]] = {}
    for a, r in avail:
        by_attempt.setdefault(a, []).append(r)
    assigned = {a: strategies.assigned(out_dir, a) for a in by_attempt}
    groups = [(s["id"], s) for s in smap.get("strategies", [])]
    loose = [a for a in by_attempt if not assigned.get(a)]
    if loose:
        groups.append(("__none", {"name": "plans without a strategy"}))
    problem = _read(os.path.join(out_dir, "problem.tex"))
    out = ["digraph project {", f'rankdir=BT; bgcolor=transparent; fontcolor="{H["text"]}"; compound=true; newrank=true; '
           "nodesep=0.3; ranksep=0.5;", NODE, EDGE,
           f'"__PROBLEM" [label={_hl("Theorem", _wrap(problem, 60, 3))}, '
           f'penwidth=2.0, color="{H["accent"]}", fillcolor="{H["panel"]}"];']
    for sid, s in groups:
        attempts = sorted(a for a in by_attempt if (assigned.get(a) == sid if sid != "__none" else a in loose))
        status = stat.get(sid, {}).get("status", "untried") if sid != "__none" else "active"
        if not attempts and not untried:
            continue
        color = STATUS_COLOR.get(status, H["accent"])
        title = (sid + " · " if sid != "__none" else "") + s.get("name", "")
        out.append(f'subgraph {_q("cluster_" + sid)} {{ style="rounded,filled{",dashed" if status == "untried" else ""}"; '
                   f'fillcolor="{_tint(color, 0.06)}"; color="{color}"; penwidth=1.2; labelloc="t"; '
                   f'label={_hl(title, "", status, color)}; fontname="Open Sans"; fontsize=11;')
        snode = f"S::{sid}"
        js = stat.get(sid, {}).get("judgments", [])
        sub = f"last: {js[-1]['verdict']}" if js else ""
        out.append(f'{_q(snode)} [label={_hl("Strategy", _wrap(s.get("core_idea", s.get("name", "")), 36, 3), sub)}, '
                   f'style="rounded,filled{",dashed" if not attempts else ""}", color="{H["violet"]}"];')
        for a in attempts:
            br = branches.branch_of(out_dir, a)
            revs = by_attempt[a] if all_revisions else by_attempt[a][-1:]
            for r in revs:
                prefix = f"a{a}r{r}:"
                lines, sinks, st = _plan_nodes(out_dir, a, r, prefix) if steps else ([], [], _plan_state(out_dir, a, r))
                state = "accepted" if st["accepted"] else ("failing: " + ", ".join(sorted(st["failing"]))
                                                           if st["failing"] else "")
                anode = f"A::{a}:{r}"
                color = H["ok"] if st["accepted"] else (H["bad"] if st["failing"] else H["accent"])
                out.append(f'{_q(anode)} [label={_hl(f"Attempt {a}" + (f" · {br}" if br else "") + f" · rev {r}", "", _wrap(state, 30, 2).replace(chr(10), " "), color)}, '
                           f'penwidth=1.8, color="{color}", fillcolor="{_tint(H["ok"]) if st["accepted"] else H["panel2"]}"];')
                out += lines
                out += [f"{_q(x)} -> {_q(anode)};" for x in sinks]
                out.append(f"{_q(anode)} -> {_q(snode)};")
        out.append("}")
        out.append(f'{_q(snode)} -> "__PROBLEM" [style={"solid" if attempts else "dotted"}];')
    if bank:
        for lem in lemma_bank.load(out_dir):
            if lem.get("kind", "lemma") == "lemma" or lem["status"] == "archived":
                continue
            src = lem["source"]
            target = f"A::{src['attempt']}:{src['revision']}"
            if (src["attempt"], src["revision"]) not in avail:
                continue
            kind = lemma_bank.KIND_LABEL.get(lem["kind"], lem["kind"])
            lem_id = lem["id"]
            color = STATUS_COLOR.get(lem["status"], H["violet"])
            out.append(f'{_q(lem["id"])} [shape=note, style=filled, color="{color}", fillcolor="{_tint(color, 0.1)}", '
                       f'label={_hl(f"{lem_id} · {kind}", _wrap(lem["statement"], 30, 3))}];')
            out.append(f'{_q(lem["id"])} -> {_q(target)} [style=dashed, arrowhead=none];')
    out.append("}")
    return "\n".join(out)


def render_project_graph(out_dir: str) -> None:
    import streamlit as st
    if not out_dir or not os.path.isdir(out_dir) or not (plans(out_dir) or os.path.exists(
            os.path.join(out_dir, "strategies", "strategies.yaml"))):
        st.caption("The project graph appears once there is a strategy map or a plan.")
        return
    c = st.columns(5)
    steps = c[0].toggle("Steps", value=True, key="pg_steps")
    untried = c[1].toggle("Untried strategies", value=True, key="pg_untried")
    allrev = c[2].toggle("All revisions", value=False, key="pg_allrev")
    bank = c[3].toggle("Bank records", value=True, key="pg_bank")
    single = c[4].toggle("One plan in detail", value=False, key="pg_single")
    if single:
        render_proof_graph(out_dir)
        return
    st.graphviz_chart(project_graph_dot(out_dir, steps, untried, bank, allrev), width="stretch")
    st.caption("Clusters: strategies (blue active, green succeeded, red refuted, amber blocked, "
               "violet viable, gray out of attempts, dashed untried). Attempts (with branch) are outlined "
               "blue, red when failing, green when accepted. "
               "Notes: partial results, counterexamples, and failed approaches from the bank. "
               "Use the chart's fullscreen button to enlarge it.")


# ---------------------------------------------------------------------------
# Pipeline flowchart
# ---------------------------------------------------------------------------

_START = re.compile(r"^▶ @(\w+): (.*)", re.S)
_END = re.compile(r"^✔ @(\w+): ", re.S)


def _stage_of(agent: str, action: str) -> str:
    if agent in ("structural_verifier", "detailed_verifier"):
        side = "S" if agent.startswith("structural") else "D"
        return f"screen_{side}" if "screen_" in action else f"confirm_{side}"
    return agent


def pipeline_state(out_dir: str) -> dict:
    """Stage call counts and the active stage, from the orchestrator's events."""
    counts: dict[str, int] = {}
    open_calls: dict[str, str] = {}
    last = ""
    for m in board.read_all(out_dir):
        if m.get("from") != "orchestrator" or m.get("type") != "event":
            continue
        s = _START.match(m["text"])
        if s:
            stage = _stage_of(s.group(1), s.group(2))
            counts[stage] = counts.get(stage, 0) + 1
            open_calls[s.group(1)] = stage
            last = stage
            continue
        e = _END.match(m["text"])
        if e:
            open_calls.pop(e.group(1), None)
    status = parse_status_md(out_dir).get("state", "").upper()
    active = last if open_calls and status not in ("COMPLETED", "FAILED") else ""
    return {"counts": counts, "active": active, "completed": status == "COMPLETED"}


def pipeline_dot(out_dir: str, config: dict | None = None) -> str:
    decomp = (config or {}).get("decomposition", {}) or {}
    split = decomp.get("prover_mode", "single") == "split"
    cascade = (decomp.get("verification_cascade", {}) or {}).get("enabled", False)
    ps = pipeline_state(out_dir) if out_dir and os.path.isdir(out_dir) else {"counts": {}, "active": "", "completed": False}
    survey = bool(out_dir) and os.path.isdir(out_dir) and is_survey_complete(out_dir)

    strat = (decomp.get("strategist", {}) or {}).get("enabled", False)
    nodes = [("literature_survey", "Literature survey")]
    nodes += [("strategist", "Strategist\n(strategy map)")] if strat else []
    nodes += [("decomposer", "Decomposer\n(plan)")]
    nodes += ([("key_prover", "Key-step prover\n(architect)"), ("detail_prover", "Detail prover\n(worker)")]
              if split else [("single_prover", "Single prover")])
    if cascade:
        nodes += [("screen_S", "Screen\nstructural"), ("screen_D", "Screen\ndetailed")]
    nodes += [("confirm_S", "Structural\nverifier"), ("confirm_D", "Detailed\nverifier"),
              ("accepted", "Accepted"), ("regulator", "Regulator")]

    out = ["digraph pipeline {", f'rankdir=LR; bgcolor=transparent; fontcolor="{H["text"]}"; nodesep=0.4; ranksep=0.55;',
           NODE, EDGE]
    out.append('{rank=same; "regulator"; "decomposer";}')
    for key, label in nodes:
        n = ps["counts"].get(key, 0)
        role = _role_color(key)
        title, _, body = label.partition("\n")
        ran = survey if key == "literature_survey" else (ps["completed"] if key == "accepted" else bool(n))
        if key == ps["active"]:
            style = f'color="{role}", fillcolor="{_tint(role, 0.22)}", penwidth=2.6'
            note, note_color, title_color = "running" + (f" · ×{n}" if n else ""), role, None
        elif ran:
            style = f'color="{role}", fillcolor="{_tint(role) if key == "accepted" else H["panel2"]}"'
            note, note_color, title_color = (f"×{n}" if n else ""), role, None
        else:
            style = f'color="{H["line"]}", fillcolor="{H["panel"]}"'
            note, note_color, title_color = "", None, H["dim"]
        if key == "accepted":
            style += ", peripheries=2"
        out.append(f'{_q(key)} [label={_hl(title, body, note, note_color, title_color)}, {style}];')

    chain = [k for k, _ in nodes if k not in ("accepted", "regulator")] + ["accepted"]
    for a, b in zip(chain, chain[1:]):
        out.append(f"{_q(a)} -> {_q(b)} [penwidth=1.5];")
    # As in the doc: failures red, the regulator's loops amber, a new strategy violet.
    fail = f'color="{H["bad"]}", fontcolor="{H["bad"]}", style=dashed, constraint=false'
    for k in chain:
        if k.startswith(("screen_", "confirm_")):
            out.append(f'{_q(k)} -> "regulator" [{fail}, label="FAIL"];')
    provers = ["key_prover", "detail_prover"] if split else ["single_prover"]
    for p in provers:
        out.append(f'{_q(p)} -> "regulator" [color="{H["bad"]}", fontcolor="{H["bad"]}", '
                   f'style=dotted, constraint=false, label="escalation"];')
    back = f'color="{H["warn"]}", fontcolor="{H["warn"]}", constraint=false'
    if split:
        out.append(f'"regulator" -> "key_prover" [{back}, label="REVISE_PROOF\\n(key step)"];')
        out.append(f'"regulator" -> "detail_prover" [{back}, label="REVISE_PROOF\\n(routine)"];')
    else:
        out.append(f'"regulator" -> "single_prover" [{back}, label="REVISE_PROOF"];')
    if strat:
        out.append(f'"regulator" -> "decomposer" [{back}, label="REVISE_PLAN"];')
        out.append(f'"regulator" -> "strategist" [color="{H["violet"]}", fontcolor="{H["violet"]}", '
                   'constraint=false, label="REWRITE\\n(next strategy)"];')
    else:
        out.append(f'"regulator" -> "decomposer" [{back}, label="REVISE_PLAN /\\nREWRITE"];')
    out.append("}")
    return "\n".join(out)


# ---------------------------------------------------------------------------
# Agent communication graph
# ---------------------------------------------------------------------------

_TYPE_COLOR = {"escalation": H["bad"], "cannot_follow": H["warn"], "question": H["accent"]}


def comm_dot(out_dir: str, include_events: bool = False) -> str:
    edges: dict[tuple[str, str], dict] = {}
    for m in board.read_all(out_dir):
        if m.get("type") == "event" and not include_events:
            continue
        for t in m.get("to") or ["(board)"]:
            e = edges.setdefault((m["from"], t), {"n": 0, "types": set()})
            e["n"] += 1
            e["types"].add(m.get("type", "info"))
    if not edges:
        return ""
    agents = sorted({a for pair in edges for a in pair})
    out = ["digraph comm {", f'layout=circo; bgcolor=transparent; fontcolor="{H["text"]}";', NODE, EDGE]
    for a in agents:
        role = H["dim"] if a in ("orchestrator", "(board)") else _role_color(a)
        fill = _tint(role) if a == "human" else H["panel2"]
        out.append(f'{_q(a)} [label={_hl("@" + a)}, color="{role}", fillcolor="{fill}"];')
    for (a, b), e in edges.items():
        color = next((_TYPE_COLOR[t] for t in ("escalation", "cannot_follow", "question")
                      if t in e["types"]), H["dim"])
        width = 1 + math.log2(e["n"])
        out.append(f'{_q(a)} -> {_q(b)} [label="{e["n"]}", penwidth={width:.2f}, color="{color}", '
                   f'fontcolor="{color}"];')
    out.append("}")
    return "\n".join(out)


# ---------------------------------------------------------------------------
# Streamlit panels
# ---------------------------------------------------------------------------

def render_proof_graph(out_dir: str, attempts=None, key: str = "proof_graph") -> None:
    import streamlit as st
    available = plans(out_dir) if out_dir and os.path.isdir(out_dir) else []
    if attempts is not None:
        available = [ar for ar in available if ar[0] in set(attempts)]
    if not available:
        st.caption("The proof graph appears once the decomposer has written a plan.")
        return
    c1, c2 = st.columns([2, 1])
    with c1:
        choice = st.selectbox("Plan", available, index=len(available) - 1,
                              format_func=lambda ar: f"Attempt {ar[0]} · revision {ar[1]}",
                              key=f"{key}_plan")
    with c2:
        show_bank = st.toggle("Show lemma bank", value=True, key=f"{key}_bank")
    st.graphviz_chart(proof_graph_dot(out_dir, *choice, show_bank=show_bank), width="content")
    st.caption("Amber outline: key step (architect). Red: failing per the regulator. "
               "Amber fill: blocked by an escalation. Green: verified. Notes: lemma bank.")


def render_pipeline(out_dir: str, config: dict) -> None:
    import streamlit as st
    theme.section_header("Pipeline", "Execution flow, stage call counts, and regulator feedback loops.")
    st.graphviz_chart(pipeline_dot(out_dir, config), width="content")
    st.caption("Outline in the role's color: has run (×calls); thick and filled: running now; gray: not yet. "
               "Red dashed: rejection; red dotted: escalation; amber: regulator revisions; "
               "violet: next strategy.")


def render_comm(out_dir: str) -> None:
    import streamlit as st
    if not out_dir or not os.path.isdir(out_dir):
        theme.empty_state("No agent graph yet", "The communication graph appears once a run has an output directory.")
        return
    events = st.toggle("Include orchestrator events", value=False, key="comm_events")
    dot = comm_dot(out_dir, events)
    if not dot:
        st.caption("No messages between agents yet.")
        return
    st.graphviz_chart(dot, width="content")
    st.caption("Boxes use each role's color. Arrows show message counts (thicker = more). "
               "Red: escalations; amber: cannot follow; blue: questions.")


# ---------------------------------------------------------------------------
# Strategy map
# ---------------------------------------------------------------------------

STATUS_ICON = {
    "untried": "○ untried",
    "active": "● active",
    "viable": "◐ viable",
    "failed": "✕ refuted",
    "blocked": "▲ blocked",
    "exhausted": "◌ exhausted",
    "succeeded": "✓ succeeded",
}


def render_strategies(out_dir: str) -> None:
    import streamlit as st
    import strategies
    theme.section_header("Strategies", "Candidate proof routes, judge verdicts, and learned selection scores.")
    if not out_dir or not os.path.isdir(out_dir):
        theme.empty_state("No project selected", "Pick or start a project to inspect its strategies.")
        return
    m = strategies.load_map(out_dir)
    if not m.get("strategies"):
        theme.empty_state(
            "No strategy map yet",
            "The strategist maps distinct proof routes before the first plan when Strategy map before planning is enabled.",
        )
        return
    stat = strategies.statuses(out_dir)
    order = {s["id"]: i for i, s in enumerate(strategies.ordered_untried(out_dir))}
    import selection
    mean, _ = selection.posterior(selection.observations(out_dir))
    ctxs = selection.load(out_dir)["contexts"]
    level_name = {1: "1 repair", 2: "2 lemma + support", 3: "3 lemma", 4: "4 idea", 5: "5 as strong", 6: "6 false"}
    rows = []
    for s in m["strategies"]:
        v = stat[s["id"]]
        rows.append({"Id": s["id"], "Status": STATUS_ICON.get(v["status"], v["status"]),
                     "Next": (order[s["id"]] + 1) if s["id"] in order else None,
                     "Name": s.get("name", "") + (" (known failed)" if s.get("known_failed") else ""),
                     "Family": s.get("family", ""), "Promise": s.get("promise"), "Cost": s.get("cost"),
                     "Attempts": ", ".join(map(str, v["attempts"])),
                     "Reward": ", ".join(f"{r['reward']:.2f}" for r in v.get("rewards", [])),
                     "Gap level": level_name.get((ctxs.get(s["id"]) or {}).get("level"), ""),
                     "Predicted": round(selection.predicted(ctxs.get(s["id"]) or selection.first_context(), mean), 2)
                     if v["status"] in ("untried", "viable") else None,
                     "Verdict": (v.get("judgments") or [{}])[-1].get("verdict", ""),
                     "Gap / note": (v.get("judgments") or [{}])[-1].get("gap") or v["note"]})
    counts = {k: sum(1 for v in stat.values() if v["status"] == k) for k in strategies.STATUSES}
    tried = sum(1 for v in stat.values() if v.get("attempts"))
    summary_txt = " · ".join(f"{STATUS_ICON.get(k, k)}: {n}" for k, n in counts.items() if n)
    st.html(
        '<div style="display:flex;flex-wrap:wrap;align-items:center;gap:0.65rem;margin-bottom:0.45rem">'
        + theme.meter_html(tried, len(stat), "Tried")
        + f'<span style="font-size:0.8rem;color:var(--text-muted)">{summary_txt}</span>'
        + "</div>"
    )
    with st.container(height=440 if len(rows) > 8 else "content", border=False, key="strategy_table"):
        st.markdown(tex.table(rows))
    st.caption("**Next**: position in the strategist's ranking. **Reward**: verifiers' outcome of each "
               "attempt, 0 to 1 (1 = verified proof; otherwise the verified share of the plan, key steps "
               "double, plus a little for a verified bank entry). **Gap level**: the judge's level for the "
               "last attempt (1 a repair … 6 false). **Predicted**: reward the selection model predicts "
               "for the next attempt; each decision draws from the posterior, so the highest usually, "
               "not always, goes next.")
    summ = selection.summary(out_dir)
    with st.expander(f"Selection model: learned from {summ['n']} attempt(s) of this project"):
        st.caption("Weight of each feature in the predicted reward (mean ± uncertainty). The level groups "
                   "are base values; the graph measures add or subtract. With few attempts the prior "
                   "dominates: it says actionable gaps resolve more often than open ones.")
        st.dataframe([{"Feature": f, "Weight": w, "±": u} for f, (w, u) in summ["weights"].items()],
                     hide_index=True)
    log = strategies.progress_log(out_dir)
    if len(log) > 1:
        st.caption("Reward per judged attempt (a flat line triggers the stagnation review).")
        st.line_chart({"reward": [x["reward"] for x in log]}, height=140, x_label="judged attempt",
                      y_label="reward")
    assumptions = [a for a in m.get("shared_assumptions") or [] if isinstance(a, dict)]
    if assumptions:
        with st.expander(f"Stagnation review: {len(assumptions)} shared assumption(s) questioned", expanded=True):
            for a in assumptions:
                st.markdown(tex.md(f"- **{a.get('assumption', '')}** — {a.get('evidence', '')}"
                            + (f" (challenged by {a['challenged_by']})" if a.get("challenged_by") else "")))
    pick = st.selectbox("Details", [s["id"] for s in m["strategies"]],
                        format_func=lambda i: f"{i} — {tex.plain((strategies.get(out_dir, i) or {}).get('name', ''))}")
    s = strategies.get(out_dir, pick) or {}
    for key, label in (("core_idea", "Core idea"), ("main_obstacle", "Main obstacle"),
                       ("prior_art", "Prior art"), ("novelty", "Novelty"), ("kill_criteria", "Kill criteria")):
        if s.get(key):
            st.markdown(tex.md(f"**{label}.** {s[key]}"))
    if s.get("outline"):
        st.markdown(tex.md("**Outline.** " + " → ".join(map(str, s["outline"]))))
    v = stat.get(pick, {})
    for j in v.get("judgments", []):
        st.markdown(tex.md(f"**Judge, attempt {j['attempt']}: {j['verdict']}.** "
                    f"Strongest result: {j['strongest'] or 'none'}. Gap: {j['gap'] or 'not stated'}."
                    + (f" Next: {j['next']}" if j.get("next") else "")
                    + (f" Reopen if: {j['reopen_if']}" if j.get("reopen_if") else "")))
    if v.get("attempts"):
        st.markdown(f"**Proof graph of {pick}** (attempts {', '.join(map(str, v['attempts']))})")
        render_proof_graph(out_dir, attempts=v["attempts"], key=f"strat_graph_{pick}")
    else:
        st.caption(f"{pick} has not been attempted yet, so it has no proof graph.")
    pit = strategies.pitfalls_file(out_dir)
    if os.path.exists(pit):
        with st.expander("Pitfalls checklist given to the verifiers"):
            st.markdown(tex.md(open(pit, encoding="utf-8").read()))
    fams = [f for f in m.get("families") or [] if isinstance(f, dict)]
    if fams:
        with st.expander(f"Families considered ({len(fams)})"):
            for f in fams:
                st.markdown(tex.md(f"- **{f.get('name', '')}** ({f.get('verdict', '')}): {f.get('reason', '')}"))
    if m.get("coverage_note"):
        st.caption(tex.md(f"Coverage: {m['coverage_note']}"))

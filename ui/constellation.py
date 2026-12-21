"""Constellation view of a project: every strategy is a glowing cluster of its
plan steps and bank records, all orbiting the theorem.

Includes a Control-Room Split Inspector drawer (OpenHands/Politodo pattern):
clicking any node opens a smooth right-side inspector with full KaTeX-typeset
details, verifier status, and a 1-click @mention prompt copy button.
"""

from __future__ import annotations

import json
import os

import diff_view
import tex
from utils import read_file

T = {
    "text": "#ECEBE4",
    "accent": "#9DD3F5",
    "ok": "#5FD38D",
    "warn": "#F0B956",
    "bad": "#F2867C",
    "violet": "#C2A3F5",
    "teal": "#67D5C8",
}
PALETTE = [T["teal"], T["warn"], T["violet"], T["accent"], T["ok"], "#FF8FA3", "#E0915A", "#8FB8D8"]
STEP_COLOR = {"verified": T["ok"], "failing": T["bad"], "blocked": T["warn"], "key": "#FFE08A",
              "proved": "#FFE08A", "": T["text"]}
BANK_COLOR = {"verified": T["ok"], "refuted": T["bad"], "proposed": T["violet"]}


def _short(text: str, n: int = 80) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def graph_data(out_dir: str) -> dict:
    from modes.tight import branches  # noqa: F401
    from shared import lemma_bank
    from modes.tight import strategies
    from graphs import _plan_state, plans
    from projects import statement

    nodes, links, clusters = [], [], []
    stmt = statement(out_dir)
    nodes.append({
        "id": "T", "label": "Theorem", "text": _short(stmt, 280), "full": _short(stmt, 1600),
        "cluster": "", "kind": "theorem", "status": "", "meta": [],
        "steer": "@all Regarding the main theorem: ",
    })
    try:
        smap = strategies.load_map(out_dir) if os.path.exists(strategies.map_file(out_dir)) else {}
        stat = strategies.statuses(out_dir)
    except Exception:
        smap, stat = {}, {}
    avail = plans(out_dir)
    latest: dict[int, int] = {}
    for a, r in avail:
        latest[a] = max(r, latest.get(a, 0))
    owner = {a: strategies.assigned(out_dir, a) or "__none" for a in latest}

    strat_map = {s["id"]: s for s in smap.get("strategies", [])}
    groups = [(s["id"], s.get("name") or s["id"], s.get("core_idea", "")) for s in smap.get("strategies", [])]
    if any(o == "__none" for o in owner.values()):
        groups.append(("__none", "Plans", "plans made without a strategy map"))
    for i, (sid, name, idea) in enumerate(groups):
        st = stat.get(sid, {}).get("status", "untried") if sid != "__none" else "active"
        clusters.append({"id": sid, "label": name, "color": PALETTE[i % len(PALETTE)], "status": st})
        hub = f"S:{sid}"
        js = stat.get(sid, {}).get("judgments", []) if sid != "__none" else []
        sinfo = strat_map.get(sid, {})
        meta = []
        if sinfo.get("family"):
            meta.append(["Family", str(sinfo["family"])])
        if sinfo.get("main_obstacle"):
            meta.append(["Main obstacle", _short(sinfo["main_obstacle"], 260)])
        if sinfo.get("kill_criteria"):
            meta.append(["Kill criteria", _short(sinfo["kill_criteria"], 240)])
        if js:
            last_j = js[-1]
            meta.append(["Last verdict", f"{last_j.get('verdict', '')} (attempt {last_j.get('attempt', '')})"])
            if last_j.get("gap"):
                meta.append(["Remaining gap", _short(last_j["gap"], 260)])
        nodes.append({
            "id": hub, "label": name, "text": _short(idea, 260), "full": _short(idea, 1200),
            "cluster": sid, "kind": "strategy", "status": st,
            "detail": (f"last verdict: {js[-1].get('verdict')}" if js else ""),
            "meta": meta,
            "steer": f"@decomposer Regarding strategy {sid} ({name}): ",
        })
        links.append([hub, "T"])
        for a in sorted(x for x, o in owner.items() if o == sid):
            r_num = latest[a]
            state = _plan_state(out_dir, a, r_num)
            # Parse verifier findings from the latest proof of this revision if available
            v_findings = {}
            if state.get("proof"):
                pdir = os.path.join(out_dir, "decomposition", f"attempt_{a}", f"revision_{r_num}", f"proof_{state['proof']}")
                v_findings = diff_view.parse_verifier_findings(read_file(os.path.join(pdir, "detailed_verification.md")))
            steps = [s for s in state["plan"].get("steps", []) if isinstance(s, dict) and s.get("id") is not None]
            keys = {str(k) for k in state["plan"].get("key_steps") or []} | {
                str(s["id"]) for s in steps if s.get("is_key_step")}
            used = set()
            for s in steps:
                step = str(s["id"])
                nid = f"a{a}:{step}"
                status = ("verified" if state["accepted"] else "failing" if step in state["failing"]
                          else "blocked" if step in state["blocked"] else "key" if step in keys else "")
                s_meta = [["Plan", f"Attempt {a} · Revision {r_num}" + (" · Key step" if step in keys else "")]]
                inps = [str(x) for x in (s.get("inputs") or [])]
                if inps:
                    s_meta.append(["Depends on", ", ".join(inps)])
                fnd = v_findings.get(diff_view.step_id(step))
                if fnd:
                    s_meta.append(["Verifier", fnd.get("verdict") or fnd.get("kind") or "Checked"])
                    if fnd.get("issues") and fnd["issues"].lower() not in ("none", "none."):
                        s_meta.append(["Issues", _short(fnd["issues"], 260)])
                nodes.append({
                    "id": nid, "label": f"{step} · attempt {a}",
                    "text": _short(s.get("statement", ""), 260),
                    "full": _short(s.get("statement", ""), 1400),
                    "cluster": sid, "kind": "step", "status": status, "revision": r_num,
                    "meta": s_meta,
                    "steer": f"@provers Regarding {step} (attempt {a}): ",
                })
                for inp in inps:
                    used.add(inp)
                    links.append([f"a{a}:{inp}", nid])
            for s in steps:
                if str(s["id"]) not in used:
                    links.append([f"a{a}:{s['id']}", hub])
    ids = {n["id"] for n in nodes}
    try:
        bank = lemma_bank.load(out_dir)
    except Exception:
        bank = []
    for lem in bank:
        if lem.get("status") == "archived":
            continue
        src = lem.get("source", {})
        a = src.get("attempt")
        sid = owner.get(a) if isinstance(a, int) else None
        if not sid:
            continue
        nid = f"B:{lem['id']}"
        kind = lemma_bank.KIND_LABEL.get(lem.get("kind", "lemma"), "lemma")
        b_meta = [
            ["Address", f"qed:bank/{lem['id']}"],
            ["Author", f"@{lem.get('author', 'prover')}"],
            ["Scope", str(lem.get("scope", "general"))],
        ]
        nodes.append({
            "id": nid, "label": f"{lem['id']} · {kind}",
            "text": _short(lem.get("statement", ""), 260),
            "full": _short(lem.get("statement", ""), 1400),
            "cluster": sid, "kind": "bank", "status": lem.get("status", ""),
            "meta": b_meta,
            "steer": f"@decomposer Use or inspect [[bank:{lem['id']}]]: ",
        })
        step = f"a{a}:{src.get('step')}"
        links.append([nid, step if step in ids else f"S:{sid}"])
    ids = {n["id"] for n in nodes}
    links = [l for l in links if l[0] in ids and l[1] in ids]
    for n in nodes:
        n["tlabel"] = tex.auto(n["label"])
        n["label"] = tex.plain(n["label"])
        n["text"] = tex.auto(n.get("text") or "")
        n["full"] = tex.auto(n.get("full") or n["text"])
        n["detail"] = tex.auto(n.get("detail") or "")
        n["meta"] = [[k, tex.auto(v)] for k, v in (n.get("meta") or [])]
    for c in clusters:
        c["label"] = tex.plain(c["label"])
    return {"nodes": nodes, "links": links, "clusters": clusters}


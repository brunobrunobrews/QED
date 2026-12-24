"""Constellation view of a project: every strategy (in Hybrid, every track) is a
glowing cluster of its plan steps and bank records, all orbiting the theorem.

Includes a Control-Room Split Inspector drawer (OpenHands/Politodo pattern):
clicking any node opens a smooth right-side inspector with full KaTeX-typeset
details, verifier status, and a 1-click @mention prompt copy button.
"""

from __future__ import annotations

import json
import os
import re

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


def _lemma_tracks(out_dir: str) -> dict[str, str]:
    """The track whose work banked each lemma."""
    from store import jobs as db
    from store import tracks
    asked = db.rows(out_dir, "questions")
    by_id = {str(q.get("id") or "").upper(): tracks.clean_tid(q.get("track")) for q in asked if q.get("track")}
    by_key = {str(q.get("key") or ""): tracks.clean_tid(q.get("track")) for q in asked if q.get("track")}
    found = {}
    for job in db.rows(out_dir):
        result = job["result"].get("bank_id") if isinstance(job.get("result"), dict) else None
        for lid in filter(None, [*(job.get("banked") or ()), result]):
            for tid in sorted(tracks.job_tracks(job, by_id, by_key)):
                found.setdefault(lid, tid)
    return found


_STEP = re.compile(r"(?:^|(?<=[.;:]\s)|(?<=\n))[^.;\n]*?\b(?:missing|open|remaining)\s+step\b[^\n]*?(?=[.;](?:\s|$)|\n|$)", re.I)
_STEP_LEAD = re.compile(r"^.*?\bstep\b(?:\s*:|[^:]*?\b(?:is|remains)\b)?\s*(?:to\s+)?", re.I)


def _cited(text: str) -> list[str]:
    """The Bank IDs a text names, with a range such as L97–L99 written out."""
    found = []
    for a, b in re.findall(r"\bL([1-9]\d*)\b(?:\s*[-–—]\s*L?([1-9]\d*)\b)?", text or ""):
        last = int(b) if b and 0 <= int(b) - int(a) <= 20 else int(a)
        found += [f"L{n}" for n in range(int(a), last + 1)]
    return list(dict.fromkeys(found))


def _hybrid(out_dir: str, bank: list[dict], nodes: list, links: list, clusters: list) -> int:
    """Hybrid's proof so far as a tree of what implies what. Returns how many results it leaves out because nothing uses them.

    The theorem is level 0. Each arrow into it is a route of its own: a track's target or a whole proof. Premises needed
    together meet in one ``and`` point below their conclusion, and what a track still misses is one of its premises.
    A node marked ``open`` is not proved, and the lines that start at it are dashed."""
    from store import assumptions
    from store import tracks
    rows = {t["id"]: t for t in tracks.all_tracks(out_dir)}
    if not rows:
        return 0
    live = {tid: t for tid, t in rows.items() if t.get("phase") != "retired"}
    homes = _lemma_tracks(out_dir)
    shown = {n["id"] for n in nodes}
    # The bridge checks are the lines from the tracks to the theorem, not lemmas of their own.
    lemmas = {c["id"]: c for c in bank if c.get("status") != "archived" and not c.get("supposing") and f"B:{c['id']}" not in shown}
    whole = {p["id"]: p for p in assumptions.whole_proofs(out_dir)}
    settled = {c["statement"]: lid for lid, c in lemmas.items() if c["status"] == "verified" and not c.get("given")}

    def home(c):
        if c.get("whole"):
            return "Proof"
        for tid in (homes.get(c["id"]), *(c.get("needed_by") or ())):
            tid = (rows.get(tid) or {}).get("superseded_by") or tid
            if tid in live:
                return tid
        return "Other"
    placed = {lid: home(c) for lid, c in lemmas.items()}
    below, drawn = [], []  # What implies what, and the new points.

    def implies(premises, conclusion, still_open):
        """One argument: several premises meet in a point, a single one leads straight to its conclusion."""
        if len(premises) > 1:
            point = f"&:{conclusion}"
            drawn.append({"id": point, "label": "all of these together", "text": "", "cluster": "", "kind": "and", "status": "",
                          "open": still_open, "meta": []})
            below.extend((p, point) for p in premises)
            premises = [point]
        below.extend((p, conclusion) for p in premises)

    def cluster(cid, label, state, select):
        clusters.append({"id": cid, "label": label, "color": PALETTE[len(clusters) % len(PALETTE)], "status": state,
                         "track": True, "select": select})
    for tid, t in live.items():
        bridge = t.get("bridge_status") or "untested"
        proof = (t.get("bridge_proof") or {}).get("id")
        frozen = t.get("phase") == "frozen"
        done = settled.get(t["target"])
        uses = [lid for lid in _cited(t.get("plan")) if lid in lemmas and lemmas[lid]["status"] != "refuted" and not lemmas[lid].get("whole")]
        uses += [lid for lid, c in lemmas.items() if lid not in uses and tid in (c.get("needed_by") or ()) and assumptions.is_open(c)]
        cluster(tid, t["title"], ("frozen" if frozen else "target proved" if done else "target open") + f" · bridge {bridge}", f"S:{tid}")
        drawn.append({
            "id": f"S:{tid}", "label": t["title"], "text": _short(t["target"], 260), "full": _short(t["target"], 1200),
            "cluster": tid, "kind": "strategy", "status": "refuted" if frozen else "verified" if done else "", "open": not done,
            "unbridged": bridge != "verified",
            "meta": [["Bridge to the theorem", f"{bridge}{f' in {proof}' if proof else ''}. {_short(t.get('bridge'), 260)}"],
                     *([["Plan", _short(t["plan"], 420)]] if t.get("plan") else [])],
            "steer": f"@allocator Regarding track {tid} ({t['title']}): "})
        below.append((f"S:{tid}", "T"))
        implies([f"B:{lid}" for lid in ([done] if done else uses)] + ([] if done else [f"M:{tid}"]), f"S:{tid}", not done)
        if not done:
            step = _STEP.search(t.get("plan") or "")
            text = step[0].strip() if step else "The plan does not name its missing step."
            drawn.append({
                "id": f"M:{tid}", "label": f"{tid} · missing step", "tag": "missing", "brief": _short(_STEP_LEAD.sub("", text) if step else text, 200),
                "text": _short(text, 260), "full": _short(text, 1200), "cluster": tid, "kind": "missing step", "status": "", "open": True,
                "meta": [], "steer": f"@allocator Regarding the missing step of {tid}: "})
    for lid, c in lemmas.items():
        needs = [d for d in dict.fromkeys([*(c.get("depends") or ()), *(c.get("given") or ()), *(c.get("cases") or ())]) if d in lemmas]
        implies([f"B:{d}" for d in needs], f"B:{lid}", any(lemmas[d]["status"] != "verified" for d in needs))
        if c.get("gives") in lemmas:
            below.append((f"B:{lid}", f"B:{c['gives']}"))
        if lid in whole:
            below.append((f"B:{lid}", "T"))
        status = "assumed" if assumptions.is_open(c) else c["status"]
        missing = (whole.get(lid) or {}).get("needs") or c.get("given")
        kind = " · whole proof" if c.get("whole") else " · assumed" if status == "assumed" else ""
        drawn.append({
            "id": f"B:{lid}", "label": lid + kind, "tag": lid + kind, **({"brief": _short(c["statement"], 200)} if status == "assumed" else {}),
            "text": _short(c["statement"], 260), "full": _short(c["statement"], 1400),
            "cluster": placed[lid], "kind": "bank", "status": status, "open": status != "verified" or bool(missing),
            "meta": [*([["Uses", ", ".join(needs)]] if needs else []), *([["Still takes for granted", ", ".join(missing)]] if missing else []),
                     ["Address", f"qed:bank/{lid}"]],
            "steer": f"@synthesizer Use or inspect [[bank:{lid}]]: "})
    level = {"T": 0}
    for _ in range(30):  # Longest way down from the theorem. The bound only matters if a proof were circular.
        lower = {a: max(level.get(a, 0), level[b] + 1) for a, b in below if b in level and level.get(a, 0) < level[b] + 1}
        if not lower:
            break
        level.update(lower)
    kept = [n for n in drawn if n["id"] in level]
    proofs = [n["id"] for n in kept if n["cluster"] == "Proof"]
    if proofs:
        cluster("Proof", "whole proof", "complete" if any(not p["needs"] for p in whole.values()) else "has gaps", proofs[-1])
    loose = [n["id"] for n in kept if n["cluster"] == "Other"]
    if loose:
        cluster("Other", "not on a track", f"{len(loose)} used", loose[-1])
    for n in [*(n for n in nodes if n["id"] == "T"), *kept]:
        n["level"] = level[n["id"]]
    nodes.extend(kept)
    links.extend([a, b] for a, b in below)
    return sum(n["kind"] == "bank" for n in drawn) - sum(n["kind"] == "bank" for n in kept)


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
    unused = _hybrid(out_dir, bank, nodes, links, clusters)
    ids = {n["id"] for n in nodes}
    links = [l for l in links if l[0] in ids and l[1] in ids]
    for n in nodes:
        n["tlabel"] = tex.auto(n["label"])
        n["label"] = tex.plain(n["label"])
        n["text"] = tex.auto(n.get("text") or "")
        n["full"] = tex.auto(n.get("full") or n["text"])
        n["detail"] = tex.auto(n.get("detail") or "")
        if n.get("brief"):
            n["brief"] = tex.auto(n["brief"])
        n["meta"] = [[k, tex.auto(v)] for k, v in (n.get("meta") or [])]
    for c in clusters:
        c["label"] = tex.plain(c["label"])
    return {"nodes": nodes, "links": links, "clusters": clusters, "unused": unused}


"""Strategy portfolio: the strategist's map of proof routes and which attempt
pursues which route.

Files under ``<out>/strategies/``:

- ``strategies.yaml``: the map written by the strategist (families,
  strategies, ranking). EXPAND rewrites it; earlier versions are kept as
  ``strategies_v<N>.yaml`` and entries the strategist dropped are merged back.
- ``status.json``: per-strategy status (untried, active, failed, succeeded)
  and the attempt -> strategy assignment. This is the only mutable state, so
  resume needs nothing else.
- ``STRATEGIES.md``: human-readable view.

Assignment is idempotent per attempt, which makes resume trivial: asking for
attempt N's strategy again returns the same one. Later, parallel branches
can each take one strategy through the same ``assign`` call.
"""

from __future__ import annotations

import json
import os
import re
import shutil

import yaml

from board import _Lock  # same lock-file helper as the board

STATUSES = ("untried", "active", "failed", "succeeded")
NEXT_RE = re.compile(r"next\s+strategy\s*:\s*\**\s*(ST\d+)", re.I)


def _dir(out: str) -> str:
    d = os.path.join(out, "strategies")
    os.makedirs(d, exist_ok=True)
    return d


def map_file(out: str) -> str:
    return os.path.join(_dir(out), "strategies.yaml")


def status_file(out: str) -> str:
    return os.path.join(_dir(out), "status.json")


def load_map(out: str) -> dict:
    try:
        with open(map_file(out), encoding="utf-8") as f:
            text = f.read()
    except FileNotFoundError:
        return {}
    m = re.search(r"```(?:yaml)?\s*\n(.*?)```", text, re.S)
    try:
        data = yaml.safe_load(m.group(1) if m else text) or {}
    except yaml.YAMLError:
        return {}
    if not isinstance(data, dict):
        return {}
    data["strategies"] = [s for s in data.get("strategies") or []
                          if isinstance(s, dict) and s.get("id")]
    for s in data["strategies"]:
        s["id"] = str(s["id"])
    return data


def _load_status(out: str) -> dict:
    try:
        with open(status_file(out), encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {"strategies": {}, "assignments": {}, "versions": 0}


def _save_status(out: str, st: dict) -> None:
    tmp = status_file(out) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, indent=2)
    os.replace(tmp, status_file(out))


def snapshot(out: str) -> None:
    """Keep the current map before the strategist rewrites it (EXPAND)."""
    if os.path.exists(map_file(out)):
        with _Lock(os.path.join(_dir(out), ".lock")):
            st = _load_status(out)
            st["versions"] = st.get("versions", 0) + 1
            shutil.copy(map_file(out), os.path.join(_dir(out), f"strategies_v{st['versions']}.yaml"))
            _save_status(out, st)


def merge_back(out: str) -> list[str]:
    """After EXPAND: restore entries the strategist dropped (ids are permanent).
    Returns the ids of new strategies."""
    st = _load_status(out)
    v = st.get("versions", 0)
    old_path = os.path.join(_dir(out), f"strategies_v{v}.yaml")
    new = load_map(out)
    if not v or not os.path.exists(old_path) or not new:
        return [s["id"] for s in new.get("strategies", [])]
    with open(old_path, encoding="utf-8") as f:
        try:
            old = yaml.safe_load(f) or {}
        except yaml.YAMLError:
            old = {}
    old_ids = [str(s["id"]) for s in old.get("strategies") or [] if isinstance(s, dict) and s.get("id")]
    have = {s["id"] for s in new["strategies"]}
    restored = [s for s in old.get("strategies") or [] if isinstance(s, dict) and str(s.get("id")) not in have]
    new["strategies"] += restored
    with open(map_file(out), "w", encoding="utf-8", newline="\n") as f:
        yaml.safe_dump(new, f, sort_keys=False, allow_unicode=True)
    return [s["id"] for s in new["strategies"] if s["id"] not in old_ids]


def note_run(out: str, mode: str, attempt: int, new: int) -> None:
    """Record a strategist call (so a failed MAP or a fruitless EXPAND is not
    repeated on every attempt)."""
    with _Lock(os.path.join(_dir(out), ".lock")):
        st = _load_status(out)
        st.setdefault("runs", []).append({"mode": mode, "attempt": attempt, "new": new})
        _save_status(out, st)


def runs(out: str) -> list[dict]:
    return _load_status(out).get("runs", [])


def statuses(out: str) -> dict[str, dict]:
    m, st = load_map(out), _load_status(out)
    return {s["id"]: {"status": "untried", "attempts": [], "note": "",
                      **st["strategies"].get(s["id"], {})} for s in m.get("strategies", [])}


def get(out: str, sid: str) -> dict | None:
    return next((s for s in load_map(out).get("strategies", []) if s["id"] == sid), None)


def ordered_untried(out: str) -> list[dict]:
    m, stat = load_map(out), statuses(out)
    by_id = {s["id"]: s for s in m.get("strategies", [])}
    ranking = [str(r) for r in m.get("ranking") or [] if str(r) in by_id]
    rest = sorted((sid for sid in by_id if sid not in ranking),
                  key=lambda sid: (bool(by_id[sid].get("known_failed")),
                                   -_num(by_id[sid].get("promise")), _num(by_id[sid].get("cost"))))
    return [by_id[sid] for sid in ranking + rest if stat[sid]["status"] == "untried"]


def _num(x) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def assigned(out: str, attempt: int) -> str | None:
    return _load_status(out)["assignments"].get(str(attempt))


def assign(out: str, attempt: int, preferred: str | None = None) -> dict | None:
    """Strategy for ``attempt`` (idempotent). Takes ``preferred`` if it is
    untried, else the best-ranked untried one. None if none is left."""
    with _Lock(os.path.join(_dir(out), ".lock")):
        st = _load_status(out)
        sid = st["assignments"].get(str(attempt))
        if sid:
            return get(out, sid)
        untried = ordered_untried(out)
        if not untried:
            return None
        pick = next((s for s in untried if s["id"] == preferred), untried[0])
        entry = st["strategies"].setdefault(pick["id"], {"status": "untried", "attempts": [], "note": ""})
        entry["status"] = "active"
        entry["attempts"] = sorted(set(entry.get("attempts", [])) | {attempt})
        st["assignments"][str(attempt)] = pick["id"]
        _save_status(out, st)
    render(out)
    return pick


def mark(out: str, sid: str, status: str, note: str = "") -> None:
    assert status in STATUSES
    with _Lock(os.path.join(_dir(out), ".lock")):
        st = _load_status(out)
        entry = st["strategies"].setdefault(sid, {"status": "untried", "attempts": [], "note": ""})
        entry["status"] = status
        if note:
            entry["note"] = note
        _save_status(out, st)
    render(out)


def preferred_from(text: str) -> str | None:
    """``Next strategy: ST4`` in a regulator decision."""
    m = NEXT_RE.search(text or "")
    return m.group(1).upper() if m else None


def summary_line(out: str, attempt: int | None = None) -> str:
    stat = statuses(out)
    if not stat:
        return ""
    cur = assigned(out, attempt) if attempt else None
    groups = {k: [sid for sid, v in stat.items() if v["status"] == k] for k in STATUSES}
    parts = [f"current: {cur}" if cur else None,
             f"untried (best first): {', '.join(s['id'] for s in ordered_untried(out)) or 'none'}",
             f"failed: {', '.join(groups['failed']) or 'none'}"]
    return "; ".join(p for p in parts if p)


def decomposer_section(out: str, attempt: int) -> str:
    """Instructions for the decomposer: the strategy this attempt pursues."""
    sid = assigned(out, attempt)
    s = get(out, sid) if sid else None
    if not s:
        return ""
    stat = statuses(out)
    failed = [x for x in load_map(out).get("strategies", []) if stat[x["id"]]["status"] == "failed"]
    lines = [
        f"## Assigned strategy: {s['id']} — {s.get('name', '')}",
        "",
        "The strategist mapped the possible routes to this theorem; this attempt pursues "
        f"**{s['id']}**. Build your plan on this route. Do not switch to another strategy; "
        "if this one cannot work, say so in the plan's notes and the regulator will move on.",
        "",
        f"- **Core idea:** {s.get('core_idea', '')}",
    ]
    if s.get("outline"):
        lines.append("- **Outline:** " + " → ".join(str(x) for x in s["outline"]))
    for key, label in (("main_obstacle", "Expected obstacle"), ("prior_art", "Prior art"),
                       ("novelty", "Novelty"), ("kill_criteria", "Kill criteria")):
        if s.get(key):
            lines.append(f"- **{label}:** {s[key]}")
    if failed:
        lines += ["", "Strategies already tried and failed in this run (do not reuse their core idea):"]
        lines += [f"- {x['id']} {x.get('name', '')}: {stat[x['id']]['note'] or 'failed'}" for x in failed]
    lines += ["", f"Full map: `{map_file(out)}`."]
    return "\n".join(lines)


def regulator_section(out: str, attempt: int) -> str:
    line = summary_line(out, attempt)
    if not line:
        return ""
    return ("## Strategy portfolio\n\n"
            f"Strategies ({line}). Map: `{map_file(out)}`.\n"
            "If you decide REWRITE, you may add a line `Next strategy: STn` naming an untried "
            "strategy that avoids the reason this one failed; otherwise the best-ranked untried "
            "strategy is used.")


def render(out: str) -> None:
    m, stat = load_map(out), statuses(out)
    if not m:
        return
    lines = ["# Strategy map", "", m.get("coverage_note", "") or "", "",
             "| Id | Name | Family | Promise | Cost | Status | Attempts | Note |",
             "|---|---|---|---|---|---|---|---|"]
    for s in m.get("strategies", []):
        v = stat[s["id"]]
        name = str(s.get("name", "")).replace("|", "/") + (" *(known failed)*" if s.get("known_failed") else "")
        lines.append(f"| {s['id']} | {name} | {s.get('family', '')} | {s.get('promise', '')} | "
                     f"{s.get('cost', '')} | {v['status']} | {', '.join(map(str, v['attempts']))} | "
                     f"{str(v['note']).replace('|', '/')[:120]} |")
    fams = [f for f in m.get("families") or [] if isinstance(f, dict)]
    if fams:
        lines += ["", "## Families", ""]
        lines += [f"- **{f.get('name', '')}** ({f.get('verdict', '')}): {f.get('reason', '')}" for f in fams]
    with open(os.path.join(_dir(out), "STRATEGIES.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")

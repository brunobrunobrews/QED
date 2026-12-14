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
import math
import os
import re
import shutil

import yaml

from board import _Lock  # same lock-file helper as the board

# failed = refuted by the judge; blocked = theorem-strength gap (reopenable);
# exhausted = still judged viable but out of attempts.
# viable = judged VIABLE, waiting in the pool for another attempt (learned selection).
STATUSES = ("untried", "active", "paused", "viable", "failed", "blocked", "exhausted", "succeeded")
VERDICTS = ("REFUTED", "BLOCKED", "VIABLE")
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


def assign(out: str, attempt: int, preferred: str | None = None, keep: str | None = None,
           choose: str | None = None, *, first_attempt_only=False) -> dict | None:
    """Strategy for ``attempt`` (idempotent). ``choose``: a specific untried
    or viable strategy (UCB). ``keep``: continue an active strategy.
    Otherwise ``preferred`` if untried, else the best-ranked untried one.
    None if none is left."""
    with _Lock(os.path.join(_dir(out), ".lock")):
        st = _load_status(out)
        sid = st["assignments"].get(str(attempt))
        if sid:
            return get(out, sid)
        if choose:
            chosen = get(out, choose)
            if chosen and st["strategies"].get(choose, {}).get("status", "untried") in ("untried", "viable"):
                kept = chosen
            else:
                return None
        else:
            kept = get(out, keep) if keep and st["strategies"].get(keep, {}).get("status") == "active" else None
        reserved = {req["strategy"] for req in st.get("steering", {}).values()}
        if kept and kept["id"] in reserved:
            return None
        untried = [s for s in ordered_untried(out) if s["id"] not in reserved]
        if first_attempt_only:
            untried = [s for s in untried if not st["strategies"].get(s["id"], {}).get("attempts")]
            kept = None
        if not kept:
            priority = next((s for s in untried if st["strategies"].get(s["id"], {}).get("revisit")), None)
            if priority:
                preferred = priority["id"]
        if not untried and not kept:
            return None
        pick = kept or next((s for s in untried if s["id"] == preferred), untried[0])
        entry = st["strategies"].setdefault(pick["id"], {"status": "untried", "attempts": [], "note": ""})
        entry["status"] = "active"
        entry.pop("revisit", None)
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


def retire_refuted(out, sid, attempt, note):
    """A late child finding cannot retire a newer attempt or another strategy."""
    with _Lock(os.path.join(_dir(out), ".lock")):
        st = _load_status(out)
        entry = st["strategies"].get(sid, {})
        if entry.get("status") != "blocked" or max(entry.get("attempts") or [0]) != attempt:
            return False
        entry.update(status="failed", note=note)
        _save_status(out, st)
    render(out)
    return True


def _update(out: str, fn) -> None:
    with _Lock(os.path.join(_dir(out), ".lock")):
        st = _load_status(out)
        fn(st)
        _save_status(out, st)


def steering(out):
    return _load_status(out).get("steering", {})


def steer(out, branch, sid, expected, *, extra=0, config=None):
    """Reserve an explicit route. Only the runner moves its own branch cursor."""
    import branches
    import subprojects
    if not get(out, sid) or subprojects.holds(out, sid):
        raise ValueError("Strategy missing or waiting on a delegation.")
    if any(subprojects.slot(r) == branch and r["state"] in subprojects.SLOT_STATES
           for r in subprojects.requests(out)):
        raise ValueError("This branch is reserved for a subproject.")

    def reserve(st):
        requests = st.setdefault("steering", {})
        if branch in requests or any(q["strategy"] == sid for q in requests.values()):
            raise ValueError("A switch is already pending on this branch or strategy.")
        if branches.current(out, branch) != expected or branches.status(out, branch) == "done":
            raise ValueError("The branch changed. Refresh its assignment.")
        target = st["strategies"].get(sid, {})
        if target.get("status") in ("active", "failed", "succeeded"):
            raise ValueError("Cannot switch to an active, refuted or successful strategy.")
        if target.get("status") == "paused" and target.get("parked_branch") != branch:
            raise ValueError("Resume this checkpoint on its original branch.")
        if extra:
            _grant(st, plan_budget(out, config), extra)
        requests[branch] = dict(strategy=sid, source=expected, extra=extra)
    _update(out, reserve)


def _grant(st, budget, extra):
    st["granted_limit"] = max(budget["limit"], budget["used"]) + extra
    grants = st.setdefault("budget", {"extra_strategies": 0, "extra_expansions": 0})
    grants["extra_strategies"] += extra


def grant_active(out, config, sid, extra):
    def extend(st):
        if not sid:
            if any(e.get("status") == "active" for e in st["strategies"].values()):
                raise ValueError("The child has picked its next strategy. Refresh first.")
            _grant(st, plan_budget(out, config), extra)
            return
        entry = st["strategies"].get(sid, {})
        if entry.get("status") != "active":
            raise ValueError("The active strategy changed. Refresh the child.")
        _grant(st, plan_budget(out, config), extra)
        base = config["decomposition"]["strategist"].get("attempts_per_strategy", 2)
        entry["manual_until"] = max(len(entry["attempts"]), int(base), entry.get("manual_until", 0)) + extra
    _update(out, extend)


def apply_steering(out, branch, config):
    """Commit at a stage boundary, preserving the source assignment and proof files."""
    import branches
    import subprojects
    if branch not in steering(out):
        return False
    with subprojects.lock(out):
        if any(subprojects.slot(r) == branch and r["state"] in subprojects.SLOT_STATES
               for r in subprojects.requests(out)):
            return False
        with _Lock(os.path.join(_dir(out), ".lock")):
            st = _load_status(out)
            req = st.get("steering", {}).pop(branch, None)
            if not req:
                return False
            sid = req["strategy"]
            entries = st["strategies"]
            target = entries.setdefault(sid, {"attempts": [], "status": "untried"})
            if (not get(out, sid) or subprojects.holds(out, sid)
                    or target["status"] in ("active", "failed", "succeeded")):
                _save_status(out, st)
                return False
            current = branches.current(out, branch)
            old = st["assignments"].get(str(current))
            if not old and current:
                old = st["assignments"].get(str(branches.previous(out, current)))
            if old and entries[old]["status"] == "active":
                entries[old].update(status="paused", parked_branch=branch,
                                    note="Paused by operator for " + sid)
            if target["status"] == "paused":
                attempt = target["attempts"][-1]
                branches.resume_attempt(out, branch, attempt)
                target.pop("parked_branch", None)
            else:
                # A direct selection authorizes this plan even at a spent cap.
                # Continuing a parked checkpoint consumes no additional plan.
                if len(st["assignments"]) >= plan_budget(out, config)["limit"]:
                    st["granted_limit"] = len(st["assignments"]) + 1
                attempt = current
                if not attempt or str(attempt) in st["assignments"]:
                    attempt = branches.allocate(out, branch)
                target["attempts"].append(attempt)
                st["assignments"][str(attempt)] = sid
            if req["extra"]:
                target["manual_until"] = len(target["attempts"]) + req["extra"] - 1
            target.update(status="active", note="Selected by operator")
            target.pop("revisit", None)
            _save_status(out, st)
        branches.set_status(out, branch, "running")
    render(out)
    import board
    board.post(out, "orchestrator", f"{branch} switched to {sid} at attempt {attempt}. "
               "Prior work is preserved.", to=["human", "strategist", "decomposer"],
               type="event", parse_mentions=False)
    return True


# --- judgments -------------------------------------------------------------

def judgment_file(out: str, attempt: int, sid: str) -> str:
    d = os.path.join(_dir(out), "judgments")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, f"attempt_{attempt}_{sid}.md")


def _field(text: str, name: str) -> str:
    m = re.search(rf"\*\*{name}:?\*\*:?\s*(.+?)(?=\n\s*\*\*[A-Z][\w -]+:?\*\*|\Z)", text, re.S)
    return m.group(1).strip() if m else ""


def parse_judgment(text: str) -> dict:
    """Verdict UNKNOWN when unparseable (uncertain is not failed)."""
    text = text or ""
    m = re.search(r"VERDICT\s*:\s*\**\s*(REFUTED|BLOCKED|VIABLE)", text or "", re.I)
    pitfalls = [ln.strip()[2:].strip() for ln in _field(text or "", "Pitfalls").splitlines()
                if ln.strip().startswith(("- ", "* "))]
    lv = re.search(r"Gap level\s*:?\**\s*:?\s*\**\s*([1-6])", text or "", re.I)
    return {"verdict": m.group(1).upper() if m else "UNKNOWN",
            "level": int(lv.group(1)) if lv else None,
            "theorem_strength": bool(re.match(r"yes\b", _field(text, "Theorem-strength"), re.I)),
            "dependence": _field(text, "Strategy dependence").strip("* .").upper(),
            "if_proved": _field(text, "If proved"),
            "other_gaps": _field(text, "Other major gaps").strip("* ."),
            "level_evidence": _field(text or "", "Level evidence"),
            "strongest": _field(text or "", "Strongest result"), "gap": _field(text or "", "Exact gap"),
            "next": _field(text or "", "Next attempt"), "reopen_if": _field(text or "", "Reopen if"),
            "pitfalls": pitfalls}


def record_judgment(out: str, sid: str, attempt: int, j: dict) -> None:
    def fn(st):
        e = st["strategies"].setdefault(sid, {"status": "untried", "attempts": [], "note": ""})
        e.setdefault("judgments", [])
        if not any(x["attempt"] == attempt for x in e["judgments"]):
            e["judgments"].append({"attempt": attempt, "verdict": j["verdict"], "gap": j["gap"][:400],
                                   "strongest": j["strongest"][:400], "next": j["next"][:400],
                                   "reopen_if": j["reopen_if"][:300], "level": j.get("level"),
                                   "theorem_strength": j.get("theorem_strength", False),
                                   "dependence": j.get("dependence", ""),
                                   "if_proved": (j.get("if_proved") or "")[:1600],
                                   "other_gaps": (j.get("other_gaps") or "")[:600],
                                   "level_evidence": (j.get("level_evidence") or "")[:400]})
    _update(out, fn)


def judged(out: str, sid: str, attempt: int) -> dict | None:
    e = _load_status(out)["strategies"].get(sid, {})
    return next((x for x in e.get("judgments", []) if x["attempt"] == attempt), None)


def last_judgment(out: str, sid: str) -> dict | None:
    js = _load_status(out)["strategies"].get(sid, {}).get("judgments", [])
    return js[-1] if js else None


def resume_delegated(out, sid, previous, attempt, request, *, parked=None):
    """Return a blocked strategy to its own branch without making it globally untried."""
    with _Lock(os.path.join(_dir(out), ".lock")):
        st = _load_status(out)
        e = st["strategies"].get(sid, {})
        if (e.get("status") != "blocked" or max(e.get("attempts") or [0]) != previous
                or str(attempt) in st["assignments"]):
            return False
        if parked is not None:
            # Explicit priority for a historical delegation. Keep the original
            # assignment and all its files, and make its route selectable again.
            old = st["assignments"].get(str(parked))
            prior = st["strategies"].get(old, {})
            if (not request or old == sid or prior.get("status") != "active"
                    or max(prior.get("attempts") or [0]) != parked):
                return False
            prior.update(status="untried", note=f"Attempt {parked} set aside for the verified {sid} handoff.")
        note = (f"Check the returned proof in subprojects/{request}-proof.md" if request else
                f"Operator stopped the child. Resume from attempt {previous} without assuming its theorem.")
        e.update(status="active", note=note)
        e["attempts"].append(attempt)
        st["assignments"][str(attempt)] = sid
        _save_status(out, st)
    render(out)
    return True


def reopen(out: str, sid: str, mechanism: str, *, prioritize=False) -> None:
    import subprojects
    if subprojects.holds(out, sid):
        if prioritize:
            raise ValueError("This strategy is waiting for its delegated result.")
        return
    def fn(st):
        e = st["strategies"].get(sid)
        if e and e["status"] in ("blocked", "exhausted"):
            e["status"] = "untried"
            e["note"] = f"reopened: {mechanism}"[:200]
            e["reopened"] = e.get("reopened", 0) + 1
            if prioritize:
                e["revisit"] = True
        elif prioritize:
            raise ValueError("The strategy is no longer blocked or exhausted.")
    _update(out, fn)
    render(out)


# --- pitfalls (problem-specific adversarial checklist for verifiers) --------

def pitfalls_file(out: str) -> str:
    return os.path.join(_dir(out), "pitfalls.md")


def add_pitfalls(out: str, items: list[str], source: str) -> int:
    path = pitfalls_file(out)
    have = open(path, encoding="utf-8").read() if os.path.exists(path) else \
        "# Problem-specific pitfalls\n\nCheck every candidate proof against these.\n\n"
    norm = {re.sub(r"\W+", " ", ln).strip().lower() for ln in have.splitlines()}
    new = [i.strip() for i in items if i and i.strip()
           and re.sub(r"\W+", " ", "- " + i.strip()).strip().lower() not in norm]
    if new:
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(have + "".join(f"- {i} *({source})*\n" for i in new))
    return len(new)


def pitfalls_section(out: str) -> str:
    path = pitfalls_file(out)
    if not os.path.exists(path):
        return ""
    body = open(path, encoding="utf-8").read().split("\n\n", 2)[-1].strip()
    if not body:
        return ""
    return ("## Problem-specific pitfalls (adversarial checklist)\n\n"
            "Besides your usual checks, test the proof against each trap below and report any "
            "that applies as a definite defect.\n\n" + body)


# --- budget, pause and continue --------------------------------------------

def plan_budget(out, config):
    """One budget across all branches, based on distinct routes, not panel seats.

    A reserved but unassigned attempt number does not consume a plan. Retain room
    for first attempts even after a live mode change, a revisit or a map expansion.
    """
    import hitl
    import live_branches
    dec = config.get("decomposition") or {}
    live = live_branches.controls(out) if out else {}
    limits = live.get("plans") or {}
    base = max(1, int(limits.get("max_decompositions", dec.get("max_decompositions")) or 3))
    enabled = limits.get("auto_plan_budget", dec.get("auto_plan_budget", True))
    mode = (live.get("approval") or hitl.settings(config))["mode"]
    mapped = (dec.get("strategist") or {}).get("enabled", False)
    has_map = mapped and out and os.path.isfile(os.path.join(out, "strategies", "strategies.yaml"))
    routes = {s["id"] for s in load_map(out).get("strategies", [])} if has_map else set()
    st = _load_status(out) if routes else {}
    entries = st.get("strategies", {})
    fresh = sum(1 for sid in routes if not entries.get(sid, {}).get("attempts")
                and entries.get(sid, {}).get("status", "untried") == "untried")
    used = len(st.get("assignments", {}))
    active = bool(enabled and routes and mode == "auto" and
                  (config.get("prover") or {}).get("mode", "tight") in ("tight", "decomposition"))
    limit = max(base, (3 * len(routes) + 1) // 2, used + fresh) if active else base
    limit = max(limit, int(st.get("granted_limit", 0)))
    return dict(active=active, count=len(routes), fresh=fresh, used=used, limit=limit)


def tried(out: str) -> list[str]:
    return [sid for sid, v in statuses(out).items() if v["attempts"]]


def budget(out: str) -> dict:
    return _load_status(out).get("budget", {"extra_strategies": 0, "extra_expansions": 0})


def pause_file(out: str) -> str:
    return os.path.join(_dir(out), "pause.json")


def continue_file(out: str) -> str:
    return os.path.join(_dir(out), "continue.json")


def paused(out: str) -> dict | None:
    try:
        with open(pause_file(out), encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def resume_coverage(out, config):
    """An older runner may have paused at its route cap with first attempts still due.

    A fresh launch reuses the existing empty attempt. Do not grant extra routes
    or expansion rounds, or remove a genuine exhaustion pause.
    """
    if not paused(out):
        return False
    import hitl
    plans = plan_budget(out, config)
    if not plans["active"] or not plans["fresh"] or hitl.active_gate(out):
        return False
    os.remove(pause_file(out))
    return True


def pause(out: str, attempt: int, reason: str) -> str:
    report = exhaustion_report(out, reason)
    path = os.path.join(_dir(out), "EXHAUSTION_REPORT.md")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(report)
    with open(pause_file(out), "w", encoding="utf-8") as f:
        json.dump({"reason": reason, "attempt": attempt, "report": path}, f)
    return path


def untried_count(out: str) -> int:
    """Count mapped strategies whose status is still 'untried'."""
    m, stat = load_map(out), statuses(out)
    return sum(
        1 for s in m.get("strategies", [])
        if s.get("id") and (stat.get(s["id"]) or {}).get("status", "untried") == "untried"
    )


def close_active_attempt(out: str, attempt: int, note: str = "") -> str | None:
    """Mark any strategy left 'active' on *attempt* as 'blocked' so the next attempt picks a fresh one."""
    closed: list[str] = []

    def fn(st):
        sid = (st.get("assignments") or {}).get(str(attempt))
        if not sid:
            return
        entry = (st.get("strategies") or {}).get(sid)
        if entry and entry.get("status") == "active":
            entry["status"] = "blocked"
            if note:
                entry["note"] = note
            closed.append(sid)

    if os.path.exists(status_file(out)):
        _update(out, fn)
    return closed[0] if closed else None


def request_continue(out: str, extra_strategies: int = 3, expand: bool = True) -> None:
    """Written by the UI (or by hand) before resuming a paused run."""
    with open(continue_file(out), "w", encoding="utf-8") as f:
        json.dump({"extra_strategies": int(extra_strategies), "expand": bool(expand)}, f)
    if os.path.exists(pause_file(out)):
        os.remove(pause_file(out))


def consume_continue(out: str) -> dict | None:
    try:
        with open(continue_file(out), encoding="utf-8") as f:
            grant = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return None

    def fn(st):
        b = st.setdefault("budget", {"extra_strategies": 0, "extra_expansions": 0})
        extra = int(grant.get("extra_strategies", 0))
        b["extra_strategies"] += extra
        if extra > 0:
            st["granted_limit"] = max(st.get("granted_limit", 0), len(st["assignments"]) + extra)
        b["extra_expansions"] += 1 if grant.get("expand") else 0
        st.setdefault("grants", []).append(grant)
    _update(out, fn)
    os.remove(continue_file(out))
    if os.path.exists(pause_file(out)):
        os.remove(pause_file(out))
    return grant


def exhaustion_report(out: str, reason: str) -> str:
    m, stat = load_map(out), statuses(out)
    lines = ["# Strategy budget exhausted", "", f"Reason: {reason}", "",
             "No strategy produced a verified proof. For each strategy tried: the strongest "
             "rigorously established result and the exact remaining gap, per the strategy judge.", ""]
    for s in m.get("strategies", []):
        v = stat[s["id"]]
        if not v["attempts"]:
            continue
        lines.append(f"## {s['id']} {s.get('name', '')} — {v['status']}")
        for j in v.get("judgments", []):
            lines += [f"- Attempt {j['attempt']} (`qed:a{j['attempt']}`, judgment "
                      f"`qed:strategies/judgments/attempt_{j['attempt']}_{s['id']}.md`): **{j['verdict']}**",
                      f"  - Strongest result: {j['strongest'] or 'none'}",
                      f"  - Exact gap: {j['gap'] or 'not stated'}"]
            if j.get("reopen_if"):
                lines.append(f"  - Reopen if: {j['reopen_if']}")
        lines.append("")
    untried = [s["id"] for s in ordered_untried(out)]
    lines += ["## Options", "",
              f"- Untried strategies in the map: {', '.join(untried) or 'none'}.",
              "- Continue: grant more strategies and/or another EXPAND round "
              "(the strategist proposes new routes and may reopen blocked ones).",
              "- Add guidance first (Guidance panel): the strategist and the decomposer read it.",
              "- Stop: the run ends here; this report and every attempt stay on disk."]
    return "\n".join(lines) + "\n"


# --- observed reward per attempt (selection itself lives in selection.py) ---

def record_reward(out: str, sid: str, attempt: int, reward: float) -> None:
    def fn(st):
        e = st["strategies"].setdefault(sid, {"status": "untried", "attempts": [], "note": ""})
        rs = e.setdefault("rewards", [])
        if not any(r["attempt"] == attempt for r in rs):
            rs.append({"attempt": attempt, "reward": round(float(reward), 3)})
        log = st.setdefault("progress", [])
        if not any(x["attempt"] == attempt for x in log):
            log.append({"attempt": attempt, "strategy": sid, "reward": round(float(reward), 3)})
    _update(out, fn)


def progress_log(out: str) -> list[dict]:
    return _load_status(out).get("progress", [])


def stagnating(out: str, window: int) -> bool:
    """No judged attempt in the last ``window`` beat the best progress seen
    before them (and nothing since the last reframe)."""
    st = _load_status(out)
    log = st.get("progress", [])
    since = st.get("last_reframe_at", 0)
    log = log[since:]
    if window <= 0 or len(log) < window + 1:
        return False
    best_before = max(x["reward"] for x in log[:-window])
    return max(x["reward"] for x in log[-window:]) <= best_before


def note_reframe(out: str) -> None:
    def fn(st):
        st["last_reframe_at"] = len(st.get("progress", []))
    _update(out, fn)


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
    failed = [x for x in load_map(out).get("strategies", [])
              if stat[x["id"]]["status"] in ("failed", "blocked", "exhausted")]
    prior = [j for j in stat[sid].get("judgments", []) if j.get("next")]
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
    if prior:
        lines += ["", f"This strategy was attempted before. The strategy judge's advice for this attempt: "
                  f"{prior[-1]['next']}", f"Gap last time: {prior[-1]['gap']}"]
    if failed:
        lines += ["", "Strategies already tried in this run without success (do not reuse their core "
                  "idea unless you supply a materially new mechanism):"]
        for x in failed:
            j = (stat[x["id"]].get("judgments") or [{}])[-1]
            lines.append(f"- {x['id']} {x.get('name', '')} ({stat[x['id']]['status']}): "
                         f"{j.get('gap') or stat[x['id']]['note'] or 'failed'}")
    raw_assumptions = load_map(out).get("shared_assumptions") or []
    assumptions = [
        a if isinstance(a, dict) else {"assumption": str(a)}
        for a in raw_assumptions if isinstance(a, (dict, str)) and str(a).strip()
    ]
    if assumptions:
        lines += ["", "The run stagnated earlier. The strategist's review found these assumptions shared "
                  "by the failed routes; do not adopt them without justification:"]
        lines += [f"- {a.get('assumption', '')}" + (f" (challenged by {a.get('challenged_by')})"
                                                    if a.get("challenged_by") else "")
                  for a in assumptions[:6]]
    best = sorted((x for x in progress_log(out) if x["attempt"] != attempt and x["reward"] > 0),
                  key=lambda x: x["reward"])[-4:]
    if best:   # FunSearch / AlphaEvolve: show the best earlier attempts, best last
        lines += ["", "Most successful earlier attempts, best last (progress = share of plan steps that "
                  "passed; reuse what worked, cite them by address):"]
        lines += [f"- `qed:a{x['attempt']}` ({x['strategy']}): progress {x['reward']:.2f}" for x in best]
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
             "| Id | Name | Family | Promise | Cost | Status | Attempts | Last verdict | Gap / note |",
             "|---|---|---|---|---|---|---|---|---|"]
    for s in m.get("strategies", []):
        v = stat[s["id"]]
        name = str(s.get("name", "")).replace("|", "/") + (" *(known failed)*" if s.get("known_failed") else "")
        lines.append(f"| {s['id']} | {name} | {s.get('family', '')} | {s.get('promise', '')} | "
                     f"{s.get('cost', '')} | {v['status']} | {', '.join(map(str, v['attempts']))} | "
                     f"{(v.get('judgments') or [{}])[-1].get('verdict', '')} | "
                     f"{str((v.get('judgments') or [{}])[-1].get('gap') or v['note']).replace('|', '/')[:160]} |")
    fams = [f for f in m.get("families") or [] if isinstance(f, dict)]
    if fams:
        lines += ["", "## Families", ""]
        lines += [f"- **{f.get('name', '')}** ({f.get('verdict', '')}): {f.get('reason', '')}" for f in fams]
    log = progress_log(out)
    if log:
        lines += ["", "## Progress per attempt", "",
                  "| Attempt | Strategy | Progress |", "|---|---|---|"]
        lines += [f"| {x['attempt']} | {x['strategy']} | {x['reward']:.2f} |" for x in log]
    with open(os.path.join(_dir(out), "STRATEGIES.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")

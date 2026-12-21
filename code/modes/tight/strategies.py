"""Strategy portfolio: the strategist's map of proof routes and which attempt
pursues which route.

Files under ``<out>/strategies/``:

- ``strategies.yaml``: the map written by the strategist (families,
  strategies, ranking). EXPAND rewrites it; earlier versions are kept as
  ``strategies_v<N>.yaml`` and entries the strategist dropped are merged back.
- ``status.json``: per-strategy status (untried, active, failed, succeeded)
  the attempt -> strategy assignment and any pending round. If a reader
  blocks replacement, ``status.json.ready`` is the latest complete checkpoint
  until the next successful promotion. A ``.tmp`` is never a checkpoint.
- ``panel/``: attempt-specific proposals, critiques and validated results.
- ``STRATEGIES.md``: human-readable view.

Assignment is idempotent per attempt, which makes resume trivial: asking for
attempt N's strategy again returns the same one. Later, parallel branches
can each take one strategy through the same ``assign`` call.
"""

from __future__ import annotations

from shared import prompt_text
import json
import logging
import os
import re
import shutil
from pathlib import Path

import yaml

from modes.tight import cross_pollination as exchange

from shared.locks import FileLock, read_json, replace_file, windows_file_busy

# failed = refuted by the judge; blocked = theorem-strength gap (reopenable);
# exhausted = still judged viable but out of attempts.
STATUSES = ("untried", "viable", "active", "paused", "abandoned", "failed", "blocked", "exhausted", "succeeded")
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
    return parse_map(text)


def parse_map(text: str, *, strict=False) -> dict:
    m = re.search(r"```(?:ya?ml)?\s*\n(.*?)```", text, re.S | re.I)
    try:
        data = yaml.safe_load(m.group(1) if m else text) or {}
    except yaml.YAMLError:
        return {}
    if not isinstance(data, dict) or not isinstance(data.get("strategies"), list):
        return {}
    entries = data["strategies"]
    data["strategies"] = [s for s in entries
                          if isinstance(s, dict) and s.get("id")]
    for s in data["strategies"]:
        s["id"] = str(s["id"])
    if strict and (data.get("complete", True) is not True or not entries
                   or any(not s["id"].strip() for s in data["strategies"])
                   or any(not isinstance(data.get(key) or [], list)
                          for key in ("families", "ranking", "pitfalls", "reopen"))
                   or len({s["id"] for s in data["strategies"]}) != len(entries)):
        return {}
    return data


def map_ready(out):
    data = load_map(out)
    return bool(data.get("strategies")) and data.get("complete", True) is True


def _load_status(out: str) -> dict:
    # Read the published fallback first. If a writer just promoted it, the
    # primary already contains that snapshot. Close handles before parsing.
    path = status_file(out)
    try:
        return read_json(path + ".ready")
    except FileNotFoundError:
        try:
            return read_json(path)
        except FileNotFoundError:
            return {"strategies": {}, "assignments": {}, "versions": 0}


def _save_status(out: str, st: dict) -> None:
    """Publish under the existing strategy writer lock, including after restart."""
    path = status_file(out)
    tmp, ready = path + ".tmp", path + ".ready"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, indent=2)

    try:
        os.stat(ready)
    except FileNotFoundError:
        try:
            replace_file(tmp, path)
        except OSError as exc:
            if not windows_file_busy(exc) or not os.path.isfile(path) or not os.access(path, os.W_OK):
                raise
            # A long-lived Windows reader can outlast the retry window. Only
            # acknowledge the change if we can publish it atomically next door.
            os.replace(tmp, ready)
            logging.getLogger("strategies").warning(
                "Strategy checkpoint saved to %s while %s is busy", ready, path)
        return

    # Once a fallback exists it owns all writes. Promote by rename, never by
    # copying then deleting: a crash at either step leaves one newest snapshot.
    replace_file(tmp, ready)
    try:
        os.replace(ready, path)
    except OSError as exc:
        if not windows_file_busy(exc):
            raise


def promote_checkpoint(out: str) -> None:
    """Best-effort housekeeping between writes, even during long model calls."""
    folder = Path(out, "strategies")
    ready = folder / "status.json.ready"
    try:
        if not ready.is_file():
            return
        with FileLock(folder / ".lock", timeout=0):
            # This could be a different file after acquiring the lock. Never
            # publish a damaged snapshot over the last readable primary.
            state = read_json(ready)
            if isinstance(state, dict) and isinstance(state.get("assignments"), dict):
                os.replace(ready, folder / "status.json")
    except (OSError, ValueError):
        # Another writer, an open reader or a damaged checkpoint. Leave it
        # for the next tick. Normal reads still surface permanent failures.
        pass


def pending_round(out: str) -> tuple[str, int] | None:
    """One shared map writer, even when several branches need a route."""
    st = _load_status(out)
    if st.get("pending_round"):
        return tuple(st["pending_round"])

    # Legacy writers took a snapshot (and reset stagnation for REFRAME)
    # before starting the panel. Never infer ownership from the caller.
    reviews = [r for r in st.get("runs", []) if r["mode"] in ("REFRAME", "EXPAND")]
    if st.get("versions", 0) <= len(reviews):
        return None
    from modes.tight import branches
    reg = branches.registry(out)["branches"]
    heads = {b["attempts"][-1] for b in reg.values() if b.get("attempts")}
    if not reg:
        heads = {max(map(int, st["assignments"]), default=0) + 1}
    heads -= set(map(int, st["assignments"]))
    panel = Path(_dir(out), "panel")
    matches = [(mode, a) for a in heads for mode in ("REFRAME", "EXPAND")
               if any(panel.glob(f"{mode.lower()}_a{a}_ideation_*.md"))
               and not any(r["attempt"] == a and r["mode"] == mode for r in reviews)]
    if len(matches) == 1:
        return matches[0]
    if (not matches and len(heads) == 1 and st.get("last_reframe_at")
            and len(st.get("progress", [])) == st["last_reframe_at"]):
        return "REFRAME", heads.pop()
    return None


def interrupted_round(out, attempt):
    pending = pending_round(out)
    return pending[0] if pending and pending[1] == attempt else None


def round_tag(out, mode, attempt):
    # A user may explicitly grant another EXPAND on this same empty attempt.
    n = sum(r["mode"] == mode and r["attempt"] == attempt for r in runs(out))
    return f"{mode.lower()}_a{attempt}" + (f"_r{n + 1}" if n else "")


def result_file(out, tag):
    return Path(_dir(out), "panel", f"{tag}_result.json")


def completed_round(out, mode, attempt):
    st = _load_status(out)
    return any(r["mode"] == mode and r["attempt"] == attempt
               and (mode != "EXPAND" or r.get("grant", 0) == st.get("budget", {}).get("extra_expansions", 0))
               for r in st.get("runs", []))


def snapshot(out: str, mode: str, attempt: int) -> None:
    """Reserve a round without spending its budget or advancing stagnation."""
    with FileLock(os.path.join(_dir(out), ".lock")):
        st = _load_status(out)
        pending = pending_round(out)
        if pending and pending != (mode, attempt):
            raise RuntimeError(f"Finish {pending[0]} on attempt {pending[1]} before another strategy round")
        if st.get("pending_round"):
            return
        if not pending and mode != "MAP" and os.path.isfile(map_file(out)):
            st["versions"] = st.get("versions", 0) + 1
            shutil.copy(map_file(out), os.path.join(_dir(out), f"strategies_v{st['versions']}.yaml"))
        st["pending_round"] = [mode, attempt]
        # Bind the request to the durable panel so recovery through _run_branches
        # consumes the same request, even if the requesting call never returns.
        queue = st.get("requested_rounds") or []
        if queue and queue[0]["mode"] == mode:
            st["pending_request"] = queue[0]["id"]
        _save_status(out, st)


def merge_back(out: str, mode: str, data: dict) -> list[str]:
    """Preserve permanent IDs in the validated candidate before publishing it."""
    ids = {s["id"] for s in data["strategies"]}
    if mode == "MAP":
        return list(ids)
    v = _load_status(out).get("versions", 0)
    old_path = Path(_dir(out), f"strategies_v{v}.yaml")
    if not v or not old_path.is_file():
        raise RuntimeError(f"Missing strategy snapshot for {mode}")
    old = parse_map(old_path.read_text(encoding="utf8")).get("strategies", [])
    data["strategies"].extend(s for s in old if s["id"] not in ids)
    return list(ids.difference(s["id"] for s in old))


def note_run(out: str, mode: str, attempt: int, new: int) -> None:
    """Commit the round and its progress watermark in the same status write."""
    with FileLock(os.path.join(_dir(out), ".lock")):
        st = _load_status(out)
        if st.get("pending_round") != [mode, attempt]:
            if completed_round(out, mode, attempt):
                return
            raise RuntimeError("Strategy round no longer owns the map")
        result = result_file(out, round_tag(out, mode, attempt))
        if (not result.is_file() or not map_ready(out)
                or json.loads(result.read_text(encoding="utf8"))["map"] != Path(map_file(out)).read_text(encoding="utf8")):
            raise RuntimeError("Cannot commit before this round's validated map is published")
        st.pop("pending_round")
        if request := st.pop("pending_request", None):
            st["requested_rounds"] = [q for q in st.get("requested_rounds", []) if q["id"] != request]
        if mode == "REFRAME":
            st["last_reframe_at"] = len(st.get("progress", []))
        record = {"mode": mode, "attempt": attempt, "new": new}
        if mode == "EXPAND":
            record["grant"] = st.get("budget", {}).get("extra_expansions", 0)
        st.setdefault("runs", []).append(record)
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
    stat = statuses(out)
    return [route for route in ranked_routes(out) if stat[route["id"]]["status"] == "untried"]


def ranked_routes(out):
    m = load_map(out)
    by_id = {s["id"]: s for s in m.get("strategies", [])}
    ranking = [str(r) for r in m.get("ranking") or [] if str(r) in by_id]
    rest = sorted((sid for sid in by_id if sid not in ranking),
                  key=lambda sid: (bool(by_id[sid].get("known_failed")),
                                   -_num(by_id[sid].get("promise")), _num(by_id[sid].get("cost"))))
    return [by_id[sid] for sid in dict.fromkeys(ranking + rest)]


def _num(x) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def assignments(out: str) -> dict[str, str]:
    """One consistent snapshot, including attempts on other branches."""
    return _load_status(out)["assignments"]


def bank_context(out, attempt):
    st = _load_status(out)
    # Keep previously admitted bank entries when a peer finishes another
    # round. Never let a later exchange change an earlier plan on resume.
    sid = st["assignments"].get(str(attempt))
    rounds = st["strategies"].get(sid, {}).get("attempts", [])
    admitted = set()
    for a in rounds:
        admitted.update(st.get("exchanges", {}).get(str(a), {}).values())
        if a == attempt:
            break
    return st["assignments"], admitted if attempt in rounds else set()


# Only legacy checkpoints had field caps. Avoid re-reading every judgment
# artifact on every UI refresh once the full fields are in the checkpoint.
_LEGACY_CAPS = {"strongest": 400, "gap": 400, "next": 400, "reopen_if": 300,
                "level_evidence": 400, "if_proved": 1600, "other_gaps": 600}


def full_report(out, sid, summary, *, board_post=False):
    """Recover old clipped fields from the same attempt and matching verdict."""
    clipped = {key for key, size in _LEGACY_CAPS.items() if len(summary.get(key) or "") == size}
    if board_post and summary.get("gap"):
        clipped.add("gap")  # board.post stripped trailing whitespace after clipping
    if not clipped:
        return summary
    if not re.fullmatch(r"ST\d+", sid) or not isinstance(summary.get("attempt"), int):
        return summary
    path = Path(out, "strategies", "judgments", f"attempt_{summary['attempt']}_{sid}.md")
    try:
        report = parse_judgment(path.read_text("utf-8"))
    except (OSError, UnicodeError):
        return summary
    if report["verdict"] != summary.get("verdict"):
        return summary
    if board_post and report["gap"][:160].rstrip() != summary["gap"]:
        return summary
    return {**summary, **{k: report[k] for k in clipped
                          if report[k].startswith(summary[k])}}


def transfer_candidates(out, allowance, fresh):
    from shared import subprojects
    st = _load_status(out)
    if any(e.get("revisit") for e in st["strategies"].values()):
        return {}
    excluded = {sid for sid, e in st["strategies"].items()
                if e["status"] == "blocked" and subprojects.holds(out, sid)}
    excluded.update(q["strategy"] for q in st.get("steering", {}).values())
    return exchange.review_batch(st, allowance, excluded, fresh)


def transfer_review(out, batch, choice):
    """Publish the comparison and any resulting return in one checkpoint."""
    accepted = False

    def save(st):
        nonlocal accepted
        st["last_exchange_review"] = {sid: j["attempt"] for sid, j in batch["reports"].items()}
        if not choice:
            return
        target, source = choice["target"], choice["source"]
        e = st["strategies"][target]
        current = exchange.reports(st)
        if (e["status"] != "blocked" or e["attempts"][-1] != batch["reports"][target]["attempt"]
                or any(current.get(k) != batch["reports"][k] for k in (target, source))
                or any(q["strategy"] == target for q in st.get("steering", {}).values())):
            return
        e.update(status="viable", revisit=True, transfer=choice,
                 note=f"Test {source} on {target}: {choice['mechanism']}")
        accepted = True
    _update(out, save)
    return accepted


def assigned(out: str, attempt: int) -> str | None:
    return assignments(out).get(str(attempt))


def assign(out: str, attempt: int, preferred: str | None = None, keep: str | None = None,
           *, first_attempt_only=False, rotate=False, allow_new=True, allowance=2) -> dict | None:
    """Strategy for ``attempt`` (idempotent). ``keep``: continue an active strategy.
    Otherwise ``preferred`` if untried, else the best-ranked untried one.
    None if none is left."""
    with FileLock(os.path.join(_dir(out), ".lock")):
        st = _load_status(out)
        sid = st["assignments"].get(str(attempt))
        if sid:
            return get(out, sid)
        if rotate:
            pick = exchange.choose(st, ranked_routes(out), preferred, keep,
                                   first_only=first_attempt_only, allow_new=allow_new,
                                   allowance=allowance)
            if not pick:
                return None
        else:
            kept = get(out, keep) if keep and st["strategies"].get(keep, {}).get("status") == "active" else None
            if not allow_new and not kept:
                return None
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
        if entry.pop("revisit", None) and "transfer" in entry and "attempt" not in entry["transfer"]:
            entry["transfer"]["attempt"] = attempt
        entry["attempts"] = sorted(set(entry.get("attempts", [])) | {attempt})
        st["assignments"][str(attempt)] = pick["id"]
        exchange.freeze(st, attempt, pick["id"])
        _save_status(out, st)
    render(out)
    return pick


def mark(out: str, sid: str, status: str, note: str = "") -> None:
    assert status in STATUSES
    with FileLock(os.path.join(_dir(out), ".lock")):
        st = _load_status(out)
        entry = st["strategies"].setdefault(sid, {"status": "untried", "attempts": [], "note": ""})
        entry["status"] = status
        if note:
            entry["note"] = note
        _save_status(out, st)
    render(out)


def retire_refuted(out, sid, attempt, note):
    """A late child finding cannot retire a newer attempt or another strategy."""
    with FileLock(os.path.join(_dir(out), ".lock")):
        st = _load_status(out)
        entry = st["strategies"].get(sid, {})
        if entry.get("status") != "blocked" or max(entry.get("attempts") or [0]) != attempt:
            return False
        entry.update(status="failed", note=note)
        _save_status(out, st)
    render(out)
    return True


def _update(out: str, fn) -> None:
    with FileLock(os.path.join(_dir(out), ".lock")):
        st = _load_status(out)
        fn(st)
        _save_status(out, st)


def steering(out):
    return _load_status(out).get("steering", {})


def chair_source(out, head):
    """During a review the next attempt is empty. Only its own predecessor is eligible."""
    from modes.tight import branches
    sid = assigned(out, head)
    if sid or not head:
        return sid
    previous = branches.previous(out, head)
    sid = assigned(out, previous) if previous else None
    entry = _load_status(out)["strategies"].get(sid, {})
    if entry.get("status") in ("active", "blocked", "exhausted") and entry.get("attempts", [])[-1:] == [previous]:
        return sid


def route_cap(out, config):
    from shared import settings
    if settings.research(config)["quota_only"]:
        return 0
    limit = settings.plans(out, config)["max_strategies_tried"]
    return limit + budget(out)["extra_strategies"] if limit else 0


def _chair_allowed(out, config, sid, target, chair):
    if not sid:
        return True
    if chair.get("resume"):
        return target.get("status") == "paused" and target["attempts"][-1:] == [chair["resume"]]
    if chair.get("research"):
        from shared import settings
        return settings.research(config)["quota_only"] and target.get("status", "untried") in ("untried", "viable")
    if chair.get("lightbulb"):
        from modes.tight import lightbulb
        gap = chair["lightbulb"]
        return (target.get("judgments") and target["judgments"][-1]["attempt"] == gap["gap_attempt"]
                and (target.get("status") == "paused" or
                     (target.get("status") in ("blocked", "viable") and lightbulb.spare(out, config, sid, target))))
    if target.get("status") == "paused":
        return True
    if not chair["operator"] and target.get("status", "untried") != "untried":
        return False
    plans = plan_budget(out, config)
    cap = route_cap(out, config)
    first = not target.get("attempts")
    if first and cap and not plans["active"] and len(tried(out)) >= cap:
        return False
    reserve = plans["fresh"] if plans["active"] and not first else 0
    return plans["limit"] is None or plans["used"] + reserve < plans["limit"]


def steer(out, branch, sid, expected, *, extra=0, config=None, chair=None):
    """Reserve an explicit route. Only the runner moves its own branch cursor."""
    from modes.tight import branches
    from shared import subprojects
    abandon_only = chair and chair["action"] == "abandon" and not sid
    if not abandon_only and (not get(out, sid) or subprojects.holds(out, sid)):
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
        if chair and not _chair_allowed(out, config, sid, target, chair):
            raise ValueError("The requested strategy is unavailable within the remaining budget.")
        if extra:
            _grant(st, plan_budget(out, config), extra)
        requests[branch] = dict(strategy=sid, source=expected, extra=extra)
        if chair:
            requests[branch]["chair"] = chair
    _update(out, reserve)


def _grant(st, budget, extra):
    if budget["limit"] is None:
        return
    st["granted_limit"] = max(budget["limit"], budget["used"]) + extra
    grants = st.setdefault("budget", {"extra_strategies": 0, "extra_expansions": 0})
    grants["extra_strategies"] += extra


def _allow_more(entry, config, extra, used=None, out=None):
    """Grant ``extra`` plans on top of what the strategy may already use (never fewer)."""
    from shared import settings
    base = settings.strategist(config, out)["attempts_per_strategy"]
    used = len(entry.get("attempts", [])) if used is None else used
    entry["manual_until"] = max(used, base, entry.get("manual_until", 0)) + extra


def settle(out, sid, attempt, verdict, config):
    """After the judge: keep ``sid`` for another plan, or close it.

    A strategy continues while the judge says VIABLE/UNKNOWN and it has used fewer
    plans than its allowance (``attempts_per_strategy``, or more when the operator
    granted extra plans). Returns None to keep it, else the status it was closed with.
    """
    from shared import settings
    entry = statuses(out)[sid]
    allowance = max(settings.strategist(config, out)["attempts_per_strategy"], entry.get("manual_until", 0))
    if verdict in ("VIABLE", "UNKNOWN") and (
            len(entry["attempts"]) < allowance or settings.research(config)["quota_only"]):
        return None
    status = {"REFUTED": "failed", "BLOCKED": "blocked"}.get(verdict, "exhausted")
    mark(out, sid, status, f"attempt {attempt}: {verdict}")
    return status


def decide_switch(out, branch, decision_id, approved):
    """The operator approves or declines a pending Orchestrator switch on ``branch``."""
    def update(st):
        request = st.get("steering", {}).get(branch, {})
        chair = request.get("chair") or {}
        if not chair.get("pending") or chair["id"] != decision_id:
            raise ValueError("This decision has already changed.")
        if approved:
            chair.update(pending=False, approved=True)
        else:
            if chair.get("resume"):
                st.setdefault("pause_reviews", {})[decision_id] = "declined"
            if chair.get("lightbulb"):
                st.setdefault("lightbulbs", {})[decision_id] = dict(chair["lightbulb"], state="declined")
            del st["steering"][branch]
    _update(out, update)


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
        _allow_more(entry, config, extra, out=out)
    _update(out, extend)


def apply_steering(out, branch, config):
    """Commit at a stage boundary, preserving the source assignment and proof files."""
    from modes.tight import branches
    from shared import subprojects
    if branch not in steering(out):
        return False
    with subprojects.lock(out):
        if any(subprojects.slot(r) == branch and r["state"] in subprojects.SLOT_STATES
               for r in subprojects.requests(out)):
            return False
        with FileLock(os.path.join(_dir(out), ".lock")):
            st = _load_status(out)
            req = st.get("steering", {}).get(branch)
            if not req:
                return False
            sid, chair = req["strategy"], req.get("chair")
            entries = st["strategies"]
            target = entries.get(sid, {"attempts": [], "status": "untried"})
            used_before = len(target["attempts"])
            current = branches.current(out, branch)
            old = st["assignments"].get(str(current))
            invalid = sid and (not get(out, sid) or subprojects.holds(out, sid)
                               or target["status"] in ("active", "failed", "succeeded"))
            if target.get("status") == "paused" and target.get("parked_branch") != branch:
                invalid = True
            if chair:
                from modes.tight import chair_actions
                old = chair_source(out, current)
                invalid = (invalid or current != req["source"] or old != chair["previous"]
                           or (old and subprojects.holds(out, old))
                           or not _chair_allowed(out, config, sid, target, chair))
                if not invalid and not chair.get("approved"):
                    if chair["pending"]:
                        return False
                    if chair_actions.needs_review(out, config):
                        chair["pending"] = True
                        _save_status(out, st)
                        return False
            del st["steering"][branch]
            if invalid:
                _save_status(out, st)
                from shared import board
                board.post(out, "orchestrator", f"Skipped stale or unavailable change on {branch}.",
                           to=["human", "strategist"], type="event", parse_mentions=False)
                return False
            if not old and current:
                old = st["assignments"].get(str(branches.previous(out, current)))
            if old and chair and chair["action"] == "abandon" and (
                    chair.get("operator") or not _productive(out, entries[old], current)):
                entries[old].update(status="abandoned", note=chair["reason"])
            elif old and entries[old]["status"] == "active":
                if (chair and (chair.get("resume") or chair.get("lightbulb") or chair.get("research"))
                        and str(current) not in st["assignments"]):
                    entries[old].update(status="viable", note="Judged before Orchestrator checkpoint")
                else:
                    reason = (chair or {}).get("reason", "")
                    note = "Paused for " + (sid or "another direction")
                    entries[old].update(status="paused", parked_branch=branch, note=f"{note}. {reason}".strip())
            if not sid:
                attempt = (branches.allocate(out, branch) if str(current) in st["assignments"] else current)
            elif target["status"] == "paused":
                attempt = target["attempts"][-1]
                branches.resume_attempt(out, branch, attempt)
                target.pop("parked_branch", None)
            else:
                # A direct selection authorizes this plan even at a spent cap.
                # Continuing a parked checkpoint consumes no additional plan.
                cap = plan_budget(out, config)["limit"]
                if cap is not None and len(st["assignments"]) >= cap:
                    st["granted_limit"] = len(st["assignments"]) + 1
                attempt = current
                if not attempt or str(attempt) in st["assignments"]:
                    attempt = branches.allocate(out, branch)
                target["attempts"].append(attempt)
                st["assignments"][str(attempt)] = sid
                exchange.freeze(st, attempt, sid)
            if chair and chair.get("lightbulb"):
                st.setdefault("lightbulbs", {})[chair["id"]] = dict(
                    chair["lightbulb"], state="delivered", delivered=attempt)
            if req["extra"]:
                _allow_more(target, config, req["extra"], used=used_before, out=out)
            if sid:
                entries[sid] = target
                target.update(status="active", note=chair["reason"] if chair else "Selected by operator")
            target.pop("revisit", None)
            _save_status(out, st)
        branches.set_status(out, branch, "running")
    render(out)
    from shared import board
    board.post(out, "orchestrator", f"{branch} switched to {sid or 'normal selection'} at attempt {attempt}. "
               "Prior work is preserved.", to=["human", "strategist", "decomposer"],
               type="event", parse_mentions=False)
    return True


# --- judgments -------------------------------------------------------------

def _productive(out, entry, attempt):
    """Reserve permanent automatic retirement for lines without surviving work."""
    from modes.tight import attempt_store
    if entry["status"] != "active" or entry["attempts"][-1:] != [attempt]:
        return False
    if any(exchange.concrete(j.get("strongest")) for j in entry.get("judgments", [])):
        return True
    folder = Path(attempt_store.attempt_dir(out, attempt))
    return any(f.is_file() and f.stat().st_size for f in folder.glob("revision_*/proof_*/*.md")
               if f.name in ("proof.md", "key_steps.md"))


def parked_routes(out, branch):
    """A paused attempt belongs to its original branch, even before its first judgment."""
    from shared import subprojects
    return {sid: entry for sid, entry in statuses(out).items()
            if entry["status"] == "paused" and entry.get("parked_branch") == branch
            and entry["attempts"] and not subprojects.holds(out, sid)}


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
            e["judgments"].append({"attempt": attempt, "verdict": j["verdict"],
                                   "level": j.get("level"),
                                   "theorem_strength": j.get("theorem_strength", False),
                                   "dependence": j.get("dependence", ""),
                                   **{field: j.get(field) or "" for field in _LEGACY_CAPS}})
    _update(out, fn)


def judged(out: str, sid: str, attempt: int) -> dict | None:
    e = _load_status(out)["strategies"].get(sid, {})
    return next((x for x in e.get("judgments", []) if x["attempt"] == attempt), None)


def last_judgment(out: str, sid: str) -> dict | None:
    js = _load_status(out)["strategies"].get(sid, {}).get("judgments", [])
    return js[-1] if js else None


def resume_delegated(out, sid, previous, attempt, request, *, parked=None):
    """Return a blocked strategy to its own branch without making it globally untried."""
    with FileLock(os.path.join(_dir(out), ".lock")):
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
        exchange.freeze(st, attempt, sid)
        _save_status(out, st)
    render(out)
    return True


def reopen(out: str, sid: str, mechanism: str, *, prioritize=False) -> None:
    from shared import subprojects
    if subprojects.holds(out, sid):
        if prioritize:
            raise ValueError("This strategy is waiting for its delegated result.")
        return
    def fn(st):
        e = st["strategies"].get(sid)
        if e and e["status"] in ("blocked", "exhausted"):
            e["status"] = "untried"
            e["note"] = f"reopened: {mechanism}"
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
    # Ignore the appended source when replaying a checkpointed synthesis.
    norm = {re.sub(r"\W+", " ", ln.split(" *(")[0]).strip().lower() for ln in have.splitlines()}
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
    return (prompt_text.load("tight/verifier_pitfalls") + "\n\n" + body)


# --- budget, pause and continue --------------------------------------------

def plan_budget(out, config):
    """One budget across all branches, based on distinct routes, not panel seats.

    A reserved but unassigned attempt number does not consume a plan. Retain room
    for first attempts even after a live mode change, a revisit or a map expansion.
    """
    from shared import settings
    limits = settings.plans(out or None, config)
    base, enabled = limits["max_decompositions"], limits["auto_plan_budget"]
    mode = settings.approval(out or None, config)["mode"]
    mapped = settings.strategist(config)["enabled"]
    has_map = mapped and out and os.path.isfile(os.path.join(out, "strategies", "strategies.yaml"))
    smap = load_map(out) if has_map else {}
    routes = {s["id"] for s in smap.get("strategies", [])} if smap.get("complete", True) is True else set()
    st = _load_status(out) if routes else {}
    entries = st.get("strategies", {})
    fresh = sum(1 for sid in routes if not entries.get(sid, {}).get("attempts")
                and entries.get(sid, {}).get("status", "untried") == "untried")
    used = len(st.get("assignments", {}))
    active = bool(enabled and routes and mode == "auto" and settings.harness_mode(config) == "tight")
    if settings.research(config)["quota_only"]:
        return dict(active=False, count=len(routes), fresh=fresh, used=used, limit=None, quota_only=True)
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
    from shared import hitl
    plans = plan_budget(out, config)
    if not (plans["active"] or plans.get("quota_only")) or not plans["fresh"] or hitl.active_gate(out):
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


# --- observed reward per attempt (progress tracking lives in selection.py) ---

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
    """The last ``window`` judged attempts, all since the last reframe, did not
    beat the best progress seen before them (none before counts as no progress)."""
    st = _load_status(out)
    log = st.get("progress", [])
    recent = log[st.get("last_reframe_at", 0):]
    if window <= 0 or len(recent) < window:
        return False
    best_before = max((x["reward"] for x in log[:-window]), default=0.0)
    return max(x["reward"] for x in recent[-window:]) <= best_before


def reframe_due(out: str, window: int, cap: int) -> bool:
    """A stagnation review is due: ``window`` attempts since the last one made
    no progress, and the run has reviews left (``cap`` 0 means no limit)."""
    done = sum(1 for r in runs(out) if r["mode"] == "REFRAME")
    return (cap <= 0 or done < cap) and stagnating(out, window)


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


def decomposer_section(out: str, attempt: int, *, independent=False, share=True) -> str:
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
        prompt_text.load("tight/route_history#assigned", strategy=s['id']),
        "",
        f"- **Core idea:** {s.get('core_idea', '')}",
    ]
    if s.get("outline"):
        lines.append("- **Outline:** " + " → ".join(str(x) for x in s["outline"]))
    for key, label in (("main_obstacle", "Expected obstacle"), ("prior_art", "Prior art"),
                       ("novelty", "Novelty"), ("kill_criteria", "Kill criteria")):
        if s.get(key):
            lines.append(f"- **{label}:** {s[key]}")
    if stat[sid].get("judgments"):
        last = full_report(out, sid, stat[sid]["judgments"][-1])
        lines.append(f"Your earlier round (qed:a{last['attempt']}) found: {last.get('strongest') or 'no result'}. "
                     f"Remaining gap: {last.get('gap') or 'undetermined'}.")
    if prior:
        lines += ["", f"This strategy was attempted before. The strategy judge's advice for this attempt: "
                  f"{prior[-1]['next']}", f"Gap last time: {prior[-1]['gap']}"]
    if independent and not share:
        lines += ["", prompt_text.load("tight/route_history#independent")]
        return "\n".join(lines)
    if independent:
        routes = {r["id"]: r for r in load_map(out)["strategies"]}
        lines += ["", exchange.section(_load_status(out), attempt, routes,
                                     lambda peer, j: full_report(out, peer, j))]
        return "\n".join(lines)
    if failed:
        lines += ["", prompt_text.load("tight/route_history#failed")]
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
        lines += ["", prompt_text.load("tight/route_history#assumptions")]
        lines += [f"- {a.get('assumption', '')}" + (f" (challenged by {a.get('challenged_by')})"
                                                    if a.get("challenged_by") else "")
                  for a in assumptions[:6]]
    best = sorted((x for x in progress_log(out) if x["attempt"] != attempt and x["reward"] > 0),
                  key=lambda x: x["reward"])[-4:]
    if best:   # FunSearch / AlphaEvolve: show the best earlier attempts, best last
        lines += ["", prompt_text.load("tight/route_history#best")]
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
    lines = ["# Strategy map", "", str(m.get("coverage_note") or ""), "",
             "| Id | Name | Family | Promise | Cost | Status | Attempts | Last verdict | Gap / note |",
             "|---|---|---|---|---|---|---|---|---|"]
    for s in m.get("strategies", []):
        v = stat[s["id"]]
        name = str(s.get("name", "")).replace("|", "/") + (" *(known failed)*" if s.get("known_failed") else "")
        last = full_report(out, s["id"], (v.get("judgments") or [{}])[-1])
        gap = str(last.get("gap") or v["note"]).replace("|", r"\|").replace("\n", "<br>")
        lines.append(f"| {s['id']} | {name} | {s.get('family', '')} | {s.get('promise', '')} | "
                     f"{s.get('cost', '')} | {v['status']} | {', '.join(map(str, v['attempts']))} | "
                     f"{(v.get('judgments') or [{}])[-1].get('verdict', '')} | "
                     f"{gap} |")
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

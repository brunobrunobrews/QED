"""Track Contracts, Bridge Status, Missing Steps, and Stall Signals.

Layer 0 (store): pure on-disk state and deterministic usage projections (zero model calls).
"""
from __future__ import annotations

import re
import time

from shared import knowledge
from store import jobs as db

PHASES = frozenset({"probe", "deepen", "frozen", "retired"})
BRIDGE_STATUSES = frozenset({"untested", "plausible", "verified", "refuted"})
VERDICTS = frozenset({"promote", "refine", "pivot", "retire"})

DEFAULT_MAX_STALLS = 2

_TRACK_RE = re.compile(r"^T[1-9]\d*$")
_REF_RE = re.compile(r"^[MLQTR][1-9]\d*$")


def norm(text: str | None) -> str:
    return " ".join(str(text or "").split())


def _base(out):
    return out if knowledge.independent(out) else db.root(out)


def stall_limit(cfg=None) -> int:
    val = {**((cfg or {}).get("network") or {}), **((cfg or {}).get("hybrid") or {})}.get("track_max_stalls")
    return val if type(val) is int and val > 0 else DEFAULT_MAX_STALLS


def clean_tid(value: str | None) -> str:
    token = str(value or "").strip().upper()
    return token if _TRACK_RE.fullmatch(token) else ""


def clean_refs(refs) -> list[str]:
    if isinstance(refs, str):
        raw = [part for chunk in refs.split(",") for part in chunk.split()]
    else:
        raw = list(refs or ())
    out = []
    for item in raw:
        tok = str(item or "").strip().rstrip(".,;").upper()
        if tok and tok not in out and _REF_RE.fullmatch(tok):
            out.append(tok)
    return out


def _next_tid(existing: list[dict]) -> str:
    nums = [int(t["id"][1:]) for t in existing if _TRACK_RE.fullmatch(str(t.get("id") or ""))]
    return f"T{max(nums, default=0) + 1}"


def all_tracks(out) -> list[dict]:
    base = _base(out)
    rows = db.rows(base, "tracks")
    rows.sort(
        key=lambda t: (
            int(t["id"][1:]) if _TRACK_RE.fullmatch(str(t.get("id") or "")) else 0,
            t.get("created", 0),
        )
    )
    return rows


def get(out, tid: str) -> dict:
    key = clean_tid(tid)
    if not key:
        return {}
    return db.read(_base(out), "tracks/" + key)


def _open_track_unlocked(
    base,
    actor: str,
    *,
    title: str,
    target: str,
    leverage: str = "",
    bridge: str,
    kill_condition: str,
    plan: str = "",
    exploratory: bool = False,
    cfg=None,
    source: str = "",
) -> dict:
    """Create and write a new track entry. Caller MUST hold db.lock(base)."""
    t_title = norm(title)
    t_target = norm(target)
    t_leverage = norm(leverage)
    t_bridge = norm(bridge)
    t_kill = norm(kill_condition)
    if exploratory and not norm(plan):
        raise ValueError("An exploratory probe needs a plan: for a concrete first test.")
    if not (t_title and t_target and (t_bridge or exploratory) and t_kill):
        raise ValueError("track open requires title:, target:, bridge:, and kill: (plus leverage: explaining why target is easier than the theorem).")
    now = time.time()
    tid = _next_tid(db.rows(base, "tracks"))
    entry = dict(
        id=tid,
        title=t_title,
        target=t_target,
        leverage=t_leverage,
        bridge=t_bridge,
        bridge_status="untested",
        bridge_refs=[],
        bridge_note="",
        bridge_updated=0.0,
        freeze_reason="",
        kill_condition=t_kill,
        plan=str(plan or "").strip(),
        phase="probe",
        exploratory=exploratory,
        cycle_start=now,
        stall_count=0,
        author=actor,
        source=source or tid,
        kill_reason="",
        kill_refs=[],
        superseded_by="",
        created=now,
        updated=now,
        history=[dict(ts=now, actor=actor, op="open", phase="probe", note=t_title)],
    )
    db.write(base, "tracks/" + tid, entry)
    return entry


def open_track(
    out,
    actor: str,
    *,
    title: str,
    target: str,
    leverage: str = "",
    bridge: str,
    kill_condition: str,
    plan: str = "",
    exploratory: bool = False,
    cfg=None,
    source: str = "",
) -> dict:
    """Open a new research track in probe phase with Target, Leverage, Bridge, and Kill Condition."""
    base = _base(out)
    with db.lock(base):
        return _open_track_unlocked(
            base,
            actor,
            title=title,
            target=target,
            leverage=leverage,
            bridge=bridge,
            kill_condition=kill_condition,
            plan=plan,
            exploratory=exploratory,
            cfg=cfg,
            source=source,
        )


def step_at(track: dict) -> float:
    """When the plan's first missing step last became a different one."""
    return float(track.get("step_at", track.get("plan_at")) or 0)


def update_plan(out, actor: str, role: str, tid: str, plan: str, new_step: bool = False,
                *, target="", bridge="", leverage="", kill="") -> dict:
    """Replace a track's proof plan: its chain of claims to the theorem and the first one missing.

    Whether that missing step is now a different one is a reading of the mathematics, so the author says so.
    """
    from shared import provider_sessions

    if role in provider_sessions.INDEPENDENT:
        raise ValueError("Isolated reviewers cannot change a track's plan.")
    base = _base(out)
    with db.lock(base):
        track = get(out, tid)
        if not track or track.get("phase") == "retired":
            raise ValueError(f"No open track {tid}. Use tracks to list them.")
        if not str(plan or "").strip():
            raise ValueError("Write the plan under the command: the chain of claims to the theorem, and the first one missing.")
        now = time.time()
        changes = {k: norm(v) for k, v in dict(target=target, bridge=bridge, leverage=leverage,
                                               kill_condition=kill).items() if norm(v) and norm(v) != track.get(k)}
        if not changes and str(plan).strip() == track.get("plan"):
            return track
        if changes and track["phase"] == "frozen":
            raise ValueError("Repair the refuted target or bridge before revising the contract.")
        if changes or new_step:
            track.setdefault("history", []).append(dict(
                ts=now, actor=actor, op="revise_plan", phase=track["phase"],
                previous={k: track.get(k) for k in ("target","bridge","leverage","kill_condition","plan","bridge_status","bridge_refs")},
                note=changes.get("target") or str(plan).strip()[:240]))
            track["history"] = track["history"][-30:]
        if "target" in changes or "bridge" in changes:
            new_step = True
            track.update(bridge_status="untested", bridge_refs=[], bridge_note="", bridge_updated=0,
                         stall_count=0, target_refs=[], target_note="")
        if "target" in changes:
            track.update(target_updated=now, leverage=norm(leverage), bridge=norm(bridge),
                         exploratory=not bool(norm(bridge)), phase="probe", cycle_start=now)
        if changes.get("bridge"):
            track["exploratory"] = False
        track.update(changes)
        since = now if new_step or not str(track.get("plan") or "").strip() else step_at(track)
        track.update(plan=str(plan).strip(), plan_by=actor, plan_at=now, step_at=since)
        if role not in ("synthesizer", "teacher"):  # The Synthesizer need not reread its own edit.
            track["updated"] = now
        db.write(base, "tracks/" + track["id"], track)
    return track


def update_bridge(
    out,
    actor: str,
    role: str,
    tid: str,
    *,
    status: str = "",
    refs=(),
    bridge_text: str = "",
    reason: str = "",
) -> dict:
    """Update a track's bridge_status or repair its bridge statement (open to any non-referee colleague)."""
    from shared import provider_sessions

    if role in provider_sessions.INDEPENDENT:
        raise ValueError("Isolated reviewers cannot mutate track bridge state.")
    key = clean_tid(tid)
    if not key:
        raise ValueError("Supply a valid track ID such as T1.")
    base = _base(out)
    now = time.time()
    new_status = str(status or "").strip().lower()
    new_bridge = norm(bridge_text)
    note = norm(reason)
    parsed_refs = clean_refs(refs)
    if not new_status and not new_bridge:
        raise ValueError("Specify bridge status (untested, plausible, verified, refuted) or a repaired bridge:.")
    if new_status and new_status not in BRIDGE_STATUSES:
        raise ValueError("Bridge status must be untested, plausible, verified, or refuted.")
    if new_status in ("plausible", "verified", "refuted") and not note:
        raise ValueError("Provide a concise reason citing evidence for the bridge status.")

    woke_freeze = False
    with db.lock(base):
        track = db.read(base, "tracks/" + key)
        if not track:
            raise ValueError(f"Unknown track {tid}. Use tracks to list active tracks.")
        if track.get("phase") == "retired":
            raise ValueError(f"Track {key} is retired. Open a new track instead.")
        if new_status in ("plausible", "verified") and not (new_bridge or track.get("bridge")):
            raise ValueError("Supply a bridge: before assessing its support.")
        updated = dict(track)
        history = list(track.get("history") or [])
        if new_bridge:
            updated["exploratory"] = False
            updated["bridge"] = new_bridge
            updated["bridge_status"] = new_status or "untested"
            updated["bridge_refs"] = parsed_refs
            updated["bridge_note"] = note or "Bridge repaired."
            updated["bridge_updated"] = now if new_status in ("plausible", "verified") else 0.0
            updated["stall_count"] = 0
            # A refuted target still needs its own repair.
            if (updated["phase"] == "frozen" and updated["bridge_status"] != "refuted"
                    and updated.get("freeze_reason") != "target_refuted"):
                updated["phase"] = "probe"
                updated["freeze_reason"] = ""
                updated["cycle_start"] = now
            history.append(
                dict(
                    ts=now,
                    actor=actor,
                    op="bridge_repair",
                    bridge_status=updated["bridge_status"],
                    phase=updated["phase"],
                    refs=parsed_refs,
                    note=updated["bridge_note"],
                )
            )
        else:
            updated["bridge_status"] = new_status
            updated["bridge_refs"] = parsed_refs
            updated["bridge_note"] = note
            updated["bridge_updated"] = now
            if new_status in ("plausible", "verified"):
                updated["stall_count"] = 0
            if new_status == "refuted" and updated["phase"] != "frozen":
                updated["phase"] = "frozen"
                updated["freeze_reason"] = "bridge_refuted"
                woke_freeze = True
            history.append(
                dict(
                    ts=now,
                    actor=actor,
                    op="bridge",
                    bridge_status=new_status,
                    phase=updated["phase"],
                    refs=parsed_refs,
                    note=note,
                )
            )
        updated["history"] = history[-30:]
        updated["updated"] = now
        db.write(base, "tracks/" + key, updated)

    if woke_freeze:
        db.wake(
            base,
            dict(
                urgent=True,
                event="track_frozen",
                track=key,
                title=updated["title"],
                bridge_status="refuted",
                refs=parsed_refs,
                reason=note,
                change=f"Track {key} ({updated['title']}) auto-frozen: bridge refuted ({note}). Repair bridge, pivot, or retire.",
            ),
        )
    return updated


def update_target(
    out,
    actor: str,
    role: str,
    tid: str,
    *,
    refuted: bool = False,
    target_text: str = "",
    leverage_text: str = "",
    refs=(),
    reason: str = "",
) -> dict:
    """Refute a track's target/mechanism (auto-freezing the track) or update/repair its target & leverage."""
    from shared import provider_sessions

    if role in provider_sessions.INDEPENDENT:
        raise ValueError("Isolated reviewers cannot mutate track target state.")
    key = clean_tid(tid)
    if not key:
        raise ValueError("Supply a valid track ID such as T1.")
    base = _base(out)
    now = time.time()
    new_target = norm(target_text)
    new_leverage = norm(leverage_text)
    note = norm(reason)
    parsed_refs = clean_refs(refs)
    if not refuted and not new_target and not new_leverage:
        raise ValueError("Use track target T1 refuted [REF...] with reason, or supply target:/leverage: to update.")
    if refuted and not note:
        raise ValueError("Provide a concise counterexample or obstruction reason when refuting a track target.")

    woke_freeze = False
    with db.lock(base):
        track = db.read(base, "tracks/" + key)
        if not track:
            raise ValueError(f"Unknown track {tid}. Use tracks to list active tracks.")
        if track.get("phase") == "retired":
            raise ValueError(f"Track {key} is retired. Open a new track instead.")
        updated = dict(track)
        history = list(track.get("history") or [])
        if refuted:
            updated["phase"] = "frozen"
            updated["freeze_reason"] = "target_refuted"
            updated["target_note"] = note
            updated["target_refs"] = parsed_refs
            woke_freeze = True
            history.append(
                dict(
                    ts=now,
                    actor=actor,
                    op="target_refuted",
                    phase="frozen",
                    refs=parsed_refs,
                    note=note,
                )
            )
        else:
            if new_target:
                if new_target != updated["target"] and updated["bridge_status"] in ("plausible", "verified"):
                    updated.update(bridge_status="untested", bridge_refs=[], bridge_note="", bridge_updated=0)
                updated["target"] = new_target
            if new_leverage:
                updated["leverage"] = new_leverage
            if note:
                updated["target_note"] = note
            if parsed_refs:
                updated["target_refs"] = parsed_refs
            updated["target_updated"] = now
            updated["stall_count"] = 0
            if updated.get("freeze_reason") == "target_refuted" and updated.get("bridge_status") == "refuted":
                updated["freeze_reason"] = "bridge_refuted"
            elif updated["phase"] == "frozen" and updated.get("freeze_reason") == "target_refuted":
                updated["phase"] = "probe"
                updated["freeze_reason"] = ""
                updated["cycle_start"] = now
            history.append(
                dict(
                    ts=now,
                    actor=actor,
                    op="target_repair",
                    phase=updated["phase"],
                    refs=parsed_refs,
                    note=note or "Target/leverage updated.",
                )
            )
        updated["history"] = history[-30:]
        updated["updated"] = now
        db.write(base, "tracks/" + key, updated)

    if woke_freeze:
        db.wake(
            base,
            dict(
                urgent=True,
                event="track_frozen",
                track=key,
                title=updated["title"],
                freeze_reason="target_refuted",
                refs=parsed_refs,
                reason=note,
                change=f"Track {key} ({updated['title']}) auto-frozen: target/mechanism refuted ({note}). Repair target/leverage, pivot, or retire.",
            ),
        )
    return updated


def verdict(
    out,
    actor: str,
    role: str,
    tid: str,
    action: str,
    *,
    reason: str = "",
    refs=(),
    cfg=None,
    new_title: str = "",
    new_target: str = "",
    new_leverage: str = "",
    new_bridge: str = "",
    new_kill: str = "",
) -> dict:
    """Orchestrator lifecycle decision: promote, refine, pivot, or retire."""
    if role != "strategist":
        raise ValueError("Only the Orchestrator can issue track verdicts.")
    key = clean_tid(tid)
    if not key:
        raise ValueError("Supply a valid track ID such as T1.")
    op = str(action or "").strip().lower()
    if op not in VERDICTS:
        raise ValueError("Choose verdict: promote, refine, pivot, or retire.")
    note = norm(reason)
    if not note:
        raise ValueError(f"Provide a reason for track verdict {key} {op}.")
    parsed_refs = clean_refs(refs)
    max_stalls = stall_limit(cfg)
    base = _base(out)
    now = time.time()

    tension_event = None
    advisory = ""
    with db.lock(base):
        track = db.read(base, "tracks/" + key)
        if not track:
            raise ValueError(f"Unknown track {tid}. Use tracks to list active tracks.")
        phase = track.get("phase", "probe")
        if phase == "retired":
            raise ValueError(f"Track {key} is already retired.")
        updated = dict(track)
        history = list(track.get("history") or [])

        if op == "promote":
            if track.get("exploratory") and not track.get("bridge"):
                raise ValueError("Supply a candidate bridge with track bridge before promoting an exploratory probe.")
            if phase != "probe":
                raise ValueError(f"Only a track in probe phase can be promoted (track {key} is {phase}).")
            bridge_st = track.get("bridge_status", "untested")
            untested = bridge_st not in ("plausible", "verified")
            updated["phase"] = "deepen"
            updated["cycle_start"] = now
            updated["stall_count"] = 0
            if untested:
                updated["untested_bridge_promotion"] = True
                advisory = (
                    f"Sensory advisory: promoted {key} to deepen while bridge_status is {bridge_st}. "
                    "Consider testing the bridge early or inviting an independent review."
                )
                tension_event = dict(
                    event="track_tension",
                    kind="untested_bridge_promotion",
                    track=key,
                    title=updated["title"],
                    bridge_status=bridge_st,
                    actor=actor,
                    reason=note,
                    change=advisory,
                )
            else:
                updated.pop("untested_bridge_promotion", None)
            history.append(
                dict(
                    ts=now,
                    actor=actor,
                    op="promote",
                    phase="deepen",
                    refs=parsed_refs,
                    note=note,
                    **({"advisory": advisory} if advisory else {}),
                )
            )
        elif op == "refine":
            if phase != "deepen":
                raise ValueError(f"Only a track in deepen phase can be refined (track {key} is {phase}).")
            bridge_progressed = (
                float(track.get("bridge_updated") or 0) > float(track.get("cycle_start") or 0)
                and track.get("bridge_status") in ("plausible", "verified")
            )
            next_stall = 0 if bridge_progressed else int(track.get("stall_count") or 0) + 1
            updated["stall_count"] = next_stall
            updated["cycle_start"] = now
            if next_stall >= max_stalls:
                advisory = (
                    f"Sensory advisory: {key} has now refined {next_stall} consecutive deepen cycles "
                    "without bridge progress. Raised peer-immunity tension for Methodologist / independent review."
                )
                tension_event = dict(
                    event="track_tension",
                    kind="stalled_deepen",
                    track=key,
                    title=updated["title"],
                    stall_count=next_stall,
                    max_stalls=max_stalls,
                    bridge_status=updated.get("bridge_status", "untested"),
                    actor=actor,
                    reason=note,
                    change=advisory,
                )
            history.append(
                dict(
                    ts=now,
                    actor=actor,
                    op="refine",
                    phase="deepen",
                    stall_count=next_stall,
                    refs=parsed_refs,
                    note=note,
                    **({"advisory": advisory} if advisory else {}),
                )
            )
        elif op == "retire":
            updated["phase"] = "retired"
            updated["kill_reason"] = note
            updated["kill_refs"] = parsed_refs
            history.append(dict(ts=now, actor=actor, op="retire", phase="retired", refs=parsed_refs, note=note))
        elif op == "pivot":
            if not all(norm(x) for x in (new_title, new_target, new_bridge, new_kill)):
                raise ValueError(
                    "track verdict pivot requires title:, target:, bridge:, and kill: for the replacement track "
                    "(or use retire to close without replacing)."
                )
            replacement = _open_track_unlocked(
                base,
                actor,
                title=new_title,
                target=new_target,
                leverage=new_leverage,
                bridge=new_bridge,
                kill_condition=new_kill,
                cfg=cfg,
                source=f"pivot/{key}",
            )
            updated["phase"] = "retired"
            updated["kill_reason"] = note
            updated["kill_refs"] = parsed_refs
            updated["superseded_by"] = replacement["id"]
            history.append(
                dict(
                    ts=now,
                    actor=actor,
                    op="pivot",
                    phase="retired",
                    superseded_by=replacement["id"],
                    refs=parsed_refs,
                    note=note,
                )
            )
            updated["history"] = history[-30:]
            updated["updated"] = now
            db.write(base, "tracks/" + key, updated)
            return dict(retired=updated, opened=replacement)

        updated["history"] = history[-30:]
        updated["updated"] = now
        db.write(base, "tracks/" + key, updated)
    if tension_event:
        sig_id = "signals/" + db.key("track-tension", key, tension_event["kind"], updated.get("stall_count", 0), int(now))
        db.write(
            base,
            sig_id,
            dict(id=sig_id, source=f"track/{key}", target="methodologist", created=now, material=tension_event),
        )
        db.wake(base, tension_event)
    return dict(updated, **({"advisory": advisory} if advisory else {}))


def disposition(job,item):
    if job["state"]=="rejected":
        return "rejected"
    if job.get("declined"):
        return "pass"
    choices=job.get("choices",{})
    choice=choices.get(item["key"])
    if choices and not choice:
        return "unused"
    if job["state"] not in db.FINAL:
        return "busy"
    if job["state"]=="done" and choice=="resolved":
        return "resolved"
    return "open"


# Half of a neglected step's extra pull, and the side results a track may gather before they look like drift.
STEP_HALF = 3


def frontier_moved_at(track: dict) -> float:
    """Latest timestamp when a track's missing step, bridge, target/leverage, or cycle meaningfully advanced."""
    return max(
        float(track.get("cycle_start") or 0.0),
        step_at(track),
        float(track.get("bridge_updated") or 0.0),
        float(track.get("target_updated") or 0.0),
    )


def untested_bridges(out) -> list[dict]:
    """Working tracks that state a bridge nobody has judged. A track without one has nothing to judge yet."""
    return [dict(track=t["id"], target=t["target"], bridge=t["bridge"]) for t in all_tracks(out)
            if t.get("phase") in ("probe", "deepen") and norm(t.get("bridge")) and t.get("bridge_status", "untested") == "untested"]


def step_tracks(job) -> set[str]:
    """Tracks whose missing step this job took up: a standing lead, --missing-step, or a question from the Orchestrator.

    An attempt tires a step whoever assigned it. Otherwise assigned work could circle a step unnoticed.
    """
    data = job.get("data") or {}
    found = {x["track"] for x in data.get("sample") or () if x.get("standing") and x.get("track") and not x.get("mutate")
             and disposition(job, x) in ("open", "resolved")}
    assigned = data.get("missing-step") or job.get("kind") == "turn" and job.get("actor") == "strategist"
    if assigned and data.get("track") and disposition(job, dict(key="")) in ("open", "resolved"):
        found.add(data["track"])
    return found


_TRACK_HEADER_RE = re.compile(r"\btrack\s*:\s*(T[1-9]\d*)\b", re.I)
_NON_WORKER_TARGETS = frozenset({"strategist", "synthesizer", "teacher", "methodologist", "immune", "network"})


def infer_track(out, text: str | None) -> str:
    """Return an existing track ID only from an explicit 'Track: T#' header (never guess from prose mentions)."""
    raw = str(text or "")
    if not raw.strip():
        return ""
    m = _TRACK_HEADER_RE.search(raw)
    if not m:
        return ""
    tid = m.group(1).upper()
    return tid if get(out, tid) else ""


def _is_track_work(job: dict) -> bool:
    """True for completed research work (investigations or tracked colleague turns), excluding coordinators."""
    if job.get("state") != "done" or job.get("declined"):
        return False
    data = job.get("data") or {}
    if data.get("opening_peer") or job.get("watch"):
        return False
    target = str(job.get("target") or "")
    if target in _NON_WORKER_TARGETS:
        return False
    kind = job.get("kind")
    if kind == "investigation":
        return True
    return kind == "turn" and bool(clean_tid(data.get("track")))


def step_state(track: dict, jobs) -> dict:
    """Plain facts about a track's first missing step: attempts since it became the step, and work beside it since."""
    tid = track["id"]
    done = [j for j in jobs if _is_track_work(j)]
    when = lambda j: float(j.get("finished") or 0)
    plan_since = max(float(track.get("cycle_start") or 0), step_at(track))
    tries = sorted((j for j in done if tid in step_tracks(j)), key=when)
    since = max(plan_since, when(tries[-1]) if tries else 0.0)
    beside = [j for j in done if when(j) > since and tid not in step_tracks(j) and tid in _job_tracks(j, {}, {})]
    return dict(attempts=sum(when(j) > plan_since for j in tries), beside=len(beside),
                last=since, reports=[j["report_ref"] for j in tries if j.get("report_ref")][-5:])


def step_note(state: dict, tid: str) -> str:
    note = "missing step"
    if state["attempts"]:
        note += f"; {state['attempts']} attempt{'s' if state['attempts'] > 1 else ''} so far"
    if state["beside"]:
        note += f"; {state['beside']} other investigation{'s' if state['beside'] > 1 else ''} of {tid} finished since anyone worked on it"
    return note


def _job_tracks(job: dict, q_by_id: dict[str, str], q_by_key: dict[str, str]) -> set[str]:
    """Deterministically resolve which track ID(s) an investigation job worked on."""
    found: set[str] = set()
    data = job.get("data") or {}
    direct = clean_tid(data.get("track"))
    if direct:
        found.add(direct)
    choices = job.get("choices") or {}
    for item in data.get("sample") or []:
        if not isinstance(item, dict):
            continue
        item_key = item.get("key")
        if choices and item_key and choices.get(item_key) not in ("take", "open", "resolved"):
            continue
        tid = (
            clean_tid(item.get("track"))
            or q_by_id.get(str(item.get("qid") or "").upper(), "")
            or q_by_key.get(str(item_key or ""), "")
        )
        if tid:
            found.add(tid)
    return found


job_tracks = _job_tracks


def views(out, cfg=None, jobs=None, questions=None) -> list[dict]:
    """Return enriched read-only Track Contract views with deterministic usage and gate state."""
    base = _base(out)
    tracks = all_tracks(base)
    if not tracks:
        return []
    q_rows = db.rows(out, "questions") if questions is None else questions
    q_by_id = {str(q.get("id") or "").upper(): clean_tid(q.get("track")) for q in q_rows if q.get("track")}
    q_by_key = {str(q.get("key") or ""): clean_tid(q.get("track")) for q in q_rows if q.get("track")}
    open_q_counts: dict[str, int] = {}
    for q in q_rows:
        tid = clean_tid(q.get("track"))
        if tid and q.get("status", "open") in ("open", "reopened"):
            open_q_counts[tid] = open_q_counts.get(tid, 0) + 1

    all_jobs = db.current_jobs(out, cfg) if (jobs is None and cfg is not None) else (db.rows(out) if jobs is None else jobs)
    completed = [j for j in all_jobs if _is_track_work(j)]
    inv_map = [(j, _job_tracks(j, q_by_id, q_by_key)) for j in completed]
    max_stalls = stall_limit(cfg)

    result = []
    for t in tracks:
        tid = t["id"]
        phase = t.get("phase", "probe")
        used_total = sum(1 for _, tids in inv_map if tid in tids)
        stalled = int(t.get("stall_count") or 0) >= max_stalls and phase == "deepen"
        untested_deepen = phase == "deepen" and t.get("bridge_status", "untested") not in ("plausible", "verified")
        sampling_blocked = phase == "retired"
        tension = ""
        tension_note = ""
        # A hard stretch is no reason to look away, so a stall never lowers this.
        sampling_weight = 0.6 if untested_deepen else 1.0
        if phase == "retired":
            tension = "retired"
            tension_note = "retired"
            sampling_weight = 0.0
        elif phase == "frozen":
            f_reason = t.get("freeze_reason") or ("bridge_refuted" if t.get("bridge_status") == "refuted" else "target_refuted")
            tension = f_reason
            tension_note = (
                "target/mechanism refuted — open for repair, pivot, or retirement"
                if f_reason == "target_refuted"
                else "bridge refuted — open for bridge repair"
            )
            sampling_weight = 0.2
        elif stalled:
            tension = "stalled"
            tension_note = f"stalled ({t.get('stall_count')}/{max_stalls} deepen cycles without bridge movement)"
        elif untested_deepen:
            tension = "untested_bridge_deepening"
            tension_note = f"deepening while bridge is {t.get('bridge_status', 'untested')}"
        result.append(
            dict(
                {k: v for k, v in t.items() if k not in ("probe_budget", "deepen_budget", "history")},
                history=[{k: v for k, v in edit.items() if k != "previous"} for edit in t.get("history", [])],
                used_total=used_total,
                max_stalls=max_stalls,
                stalled=stalled,
                sampling_blocked=sampling_blocked,
                block_reason=tension_note,
                tension=tension,
                tension_note=tension_note,
                sampling_weight=sampling_weight,
                open_questions=open_q_counts.get(tid, 0),
                **({"step": step_state(t, completed)} if phase in ("probe", "deepen") else {}),
            )
        )
    return result


def sampling_blocked_tracks(out, cfg=None, jobs=None, questions=None) -> dict[str, str]:
    """Map of track ID -> reason for retired tracks excluded from background peer sampling."""
    return {v["id"]: v["block_reason"] for v in views(out, cfg=cfg, jobs=jobs, questions=questions) if v["sampling_blocked"]}


def sampling_advisories(out, cfg=None, jobs=None, questions=None) -> dict[str, dict]:
    """Per-track sampling weight and sensory tension annotation for organic peer sampling."""
    return {
        v["id"]: dict(
            weight=v["sampling_weight"],
            tension=v["tension"],
            note=v["tension_note"],
            phase=v["phase"],
            bridge_status=v.get("bridge_status", "untested"),
        )
        for v in views(out, cfg=cfg, jobs=jobs, questions=questions)
    }


def telemetry(out, cfg=None, jobs=None, questions=None) -> list[dict]:
    """Compact deterministic track health summary for Methodologist process telemetry."""
    return [
        dict(
            id=v["id"],
            title=v["title"],
            phase=v["phase"],
            bridge_status=v["bridge_status"],
            used_total=v["used_total"],
            **({"missing_step": step_note(v["step"], v["id"])} if v.get("step") else {}),
            stall_count=v.get("stall_count", 0),
            stalled=v.get("stalled", False),
            tension=v.get("tension", ""),
            tension_note=v.get("tension_note", ""),
            sampling_weight=v.get("sampling_weight", 1.0),
            sampling_blocked=v["sampling_blocked"],
            open_questions=v["open_questions"],
        )
        for v in views(out, cfg=cfg, jobs=jobs, questions=questions)
    ]


def render_markdown(out, cfg=None, jobs=None, questions=None) -> str:
    """Render concise Active Track Contracts and Retired Graveyard for STATE.md."""
    items = views(out, cfg=cfg, jobs=jobs, questions=questions)
    if not items:
        return ""
    active = [v for v in items if v["phase"] != "retired"]
    retired = [v for v in items if v["phase"] == "retired"]
    lines = ["## Track Contracts"]
    if active:
        for v in active:
            flags = []
            if v["phase"] == "frozen":
                if v.get("freeze_reason") == "target_refuted":
                    flags.append("TARGET/MECHANISM REFUTED — needs target/leverage repair, pivot, or retirement")
                else:
                    flags.append("BRIDGE REFUTED — needs bridge repair or retirement")
            if v.get("tension") == "untested_bridge_deepening":
                flags.append(f"UNTESTED BRIDGE IN DEEPEN ({v['bridge_status']})")
            if v.get("exploratory"):
                flags.append("EXPLORATORY PROBE")
            elif not norm(v.get("leverage")):
                flags.append("LEVERAGE UNSPECIFIED")
            if v.get("stall_count"):
                flags.append(f"stalls {v['stall_count']}/{v['max_stalls']}")
            badge = f" [{' · '.join(flags)}]" if flags else ""
            refs = f" ({', '.join(v['bridge_refs'])})" if v.get("bridge_refs") else ""
            lines.append(
                f"- **{v['id']} · {v['title']}** — phase: `{v['phase']}` · bridge: `{v['bridge_status'] if norm(v.get('bridge')) else 'none yet'}`{refs} · "
                f"open Qs: {v['open_questions']}{badge}"
            )
            lines.append(f"  - Target: {v['target']}")
            lev = norm(v.get("leverage"))
            lines.append(
                f"  - Leverage (why easier than theorem): {lev}"
                if lev
                else "  - Leverage: *(under investigation)*" if v.get("exploratory")
                else "  - Leverage (why easier than theorem): *(unspecified — audit whether target is just the theorem in disguise)*"
            )
            lines.append(f"  - Bridge ⇒ Main Theorem: {v['bridge'] or 'unknown'}" + (f" — *{v['bridge_note']}*" if v.get("bridge_note") else ""))
            lines.append(f"  - Kill condition: {v['kill_condition']}")
            if v.get("step"):
                lines.append(f"  - {step_note(v['step'], v['id']).capitalize()}")
            plan = str(v.get("plan") or "").strip()
            lines.append("  - Proof plan: " + (plan.replace("\n", "\n    ") if plan else "*(none — which claims lead from the target to the theorem, and which is missing first?)*"))
    else:
        lines.append("- None active. Orchestrator should open a track via `track open` with a concrete bridge.")
    if retired:
        lines.append("")
        lines.append("### Retired Tracks (Graveyard — do not resurrect without a structurally new mechanism)")
        for v in retired:
            refs = f" ({', '.join(v['kill_refs'])})" if v.get("kill_refs") else ""
            sup = f" → pivoted to {v['superseded_by']}" if v.get("superseded_by") else ""
            reason = v.get("kill_reason") or v.get("bridge_note") or "retired"
            lines.append(f"- **{v['id']} · {v['title']}** — {reason}{refs}{sup}")
    return "\n".join(lines)

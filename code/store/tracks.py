"""Track Contracts, Bridge Status, Checkpoint Budgets, and Stall Guardrails.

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

DEFAULT_PROBE_BUDGET = 3
DEFAULT_DEEPEN_BUDGET = 8
DEFAULT_MAX_STALLS = 2

_TRACK_RE = re.compile(r"^T[1-9]\d*$")
_REF_RE = re.compile(r"^[MLQTR][1-9]\d*$")


def norm(text: str | None) -> str:
    return " ".join(str(text or "").split())


def _base(out):
    return out if knowledge.independent(out) else db.root(out)


def budgets(cfg=None) -> dict[str, int]:
    net = (cfg or {}).get("network") or {}
    def _pos(key: str, default: int) -> int:
        val = net.get(key, default)
        return val if type(val) is int and val > 0 else default
    return dict(
        probe=_pos("track_probe_budget", DEFAULT_PROBE_BUDGET),
        deepen=_pos("track_deepen_budget", DEFAULT_DEEPEN_BUDGET),
        max_stalls=_pos("track_max_stalls", DEFAULT_MAX_STALLS),
    )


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
    bridge: str,
    kill_condition: str,
    cfg=None,
    probe_budget: int | None = None,
    deepen_budget: int | None = None,
    source: str = "",
) -> dict:
    """Create and write a new track entry. Caller MUST hold db.lock(base)."""
    t_title = norm(title)
    t_target = norm(target)
    t_bridge = norm(bridge)
    t_kill = norm(kill_condition)
    if not (t_title and t_target and t_bridge and t_kill):
        raise ValueError("track open requires title:, target:, bridge:, and kill:.")
    defaults = budgets(cfg)
    now = time.time()
    tid = _next_tid(db.rows(base, "tracks"))
    entry = dict(
        id=tid,
        title=t_title,
        target=t_target,
        bridge=t_bridge,
        bridge_status="untested",
        bridge_refs=[],
        bridge_note="",
        bridge_updated=0.0,
        kill_condition=t_kill,
        phase="probe",
        probe_budget=int(probe_budget or defaults["probe"]),
        deepen_budget=int(deepen_budget or defaults["deepen"]),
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
    bridge: str,
    kill_condition: str,
    cfg=None,
    probe_budget: int | None = None,
    deepen_budget: int | None = None,
    source: str = "",
) -> dict:
    """Open a new research track in probe phase with an explicit Bridge and Kill Condition."""
    base = _base(out)
    with db.lock(base):
        return _open_track_unlocked(
            base,
            actor,
            title=title,
            target=target,
            bridge=bridge,
            kill_condition=kill_condition,
            cfg=cfg,
            probe_budget=probe_budget,
            deepen_budget=deepen_budget,
            source=source,
        )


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
    """Update a track's bridge_status (Teacher/Orchestrator) or repair its bridge statement (Orchestrator)."""
    if role not in ("teacher", "strategist"):
        raise ValueError("Only the Teacher or Orchestrator can update a track's bridge.")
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
    if new_bridge and role != "strategist":
        raise ValueError("Only the Orchestrator can rewrite a track's bridge statement.")
    if new_status in ("plausible", "verified", "refuted") and not note:
        raise ValueError("Provide a concise reason citing evidence for the bridge status.")

    woke_freeze = False
    with db.lock(base):
        track = db.read(base, "tracks/" + key)
        if not track:
            raise ValueError(f"Unknown track {tid}. Use tracks to list active tracks.")
        if track.get("phase") == "retired":
            raise ValueError(f"Track {key} is retired. Open a new track instead.")
        updated = dict(track)
        history = list(track.get("history") or [])
        if new_bridge:
            updated["bridge"] = new_bridge
            updated["bridge_status"] = new_status or "untested"
            updated["bridge_refs"] = parsed_refs
            updated["bridge_note"] = note or "Bridge repaired."
            updated["bridge_updated"] = now if new_status in ("plausible", "verified") else 0.0
            updated["stall_count"] = 0
            if updated["phase"] == "frozen" and updated["bridge_status"] != "refuted":
                updated["phase"] = "probe"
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
    limits = budgets(cfg)
    base = _base(out)
    now = time.time()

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
            if phase != "probe":
                raise ValueError(f"Only a track in probe phase can be promoted (track {key} is {phase}).")
            if track.get("bridge_status") not in ("plausible", "verified"):
                raise ValueError(
                    f"Cannot promote {key}: bridge_status is {track.get('bridge_status', 'untested')}. "
                    "Have the Teacher verify or mark the bridge plausible first."
                )
            updated["phase"] = "deepen"
            updated["cycle_start"] = now
            updated["stall_count"] = 0
            history.append(dict(ts=now, actor=actor, op="promote", phase="deepen", refs=parsed_refs, note=note))
        elif op == "refine":
            if phase != "deepen":
                raise ValueError(f"Only a track in deepen phase can be refined (track {key} is {phase}).")
            bridge_progressed = (
                float(track.get("bridge_updated") or 0) > float(track.get("cycle_start") or 0)
                and track.get("bridge_status") in ("plausible", "verified")
            )
            next_stall = 0 if bridge_progressed else int(track.get("stall_count") or 0) + 1
            if next_stall >= limits["max_stalls"]:
                raise ValueError(
                    f"Track {key} has completed {limits['max_stalls']} consecutive deepen cycles without bridge progress. "
                    f"You must pivot to a structurally different approach or retire {key} (or have Teacher update its bridge first)."
                )
            updated["stall_count"] = next_stall
            updated["cycle_start"] = now
            history.append(
                dict(
                    ts=now,
                    actor=actor,
                    op="refine",
                    phase="deepen",
                    stall_count=next_stall,
                    refs=parsed_refs,
                    note=note,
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
        return updated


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
    completed = [
        j
        for j in all_jobs
        if j.get("kind") == "investigation"
        and j.get("state") == "done"
        and not j.get("declined")
        and not (j.get("data") or {}).get("opening_peer")
    ]
    inv_map = [(j, _job_tracks(j, q_by_id, q_by_key)) for j in completed]
    max_stalls = budgets(cfg)["max_stalls"]

    result = []
    for t in tracks:
        tid = t["id"]
        phase = t.get("phase", "probe")
        cycle_start = float(t.get("cycle_start") or 0)
        used_total = sum(1 for _, tids in inv_map if tid in tids)
        used_cycle = sum(1 for j, tids in inv_map if tid in tids and float(j.get("finished") or 0) > cycle_start)
        budget = int(t.get("probe_budget") or DEFAULT_PROBE_BUDGET) if phase == "probe" else (
            int(t.get("deepen_budget") or DEFAULT_DEEPEN_BUDGET) if phase == "deepen" else 0
        )
        over_budget = phase in ("probe", "deepen") and budget > 0 and used_cycle >= budget
        sampling_blocked = phase in ("frozen", "retired") or over_budget
        block_reason = ""
        if phase == "frozen":
            block_reason = "bridge refuted (frozen)"
        elif phase == "retired":
            block_reason = "retired"
        elif over_budget:
            block_reason = f"{phase} checkpoint reached ({used_cycle}/{budget})"
        result.append(
            dict(
                t,
                used_cycle=used_cycle,
                used_total=used_total,
                budget=budget,
                max_stalls=max_stalls,
                over_budget=over_budget,
                sampling_blocked=sampling_blocked,
                block_reason=block_reason,
                open_questions=open_q_counts.get(tid, 0),
            )
        )
    return result


def sampling_blocked_tracks(out, cfg=None, jobs=None, questions=None) -> dict[str, str]:
    """Map of track ID -> block_reason for every track barred from background peer sampling."""
    return {v["id"]: v["block_reason"] for v in views(out, cfg=cfg, jobs=jobs, questions=questions) if v["sampling_blocked"]}


def check_checkpoints(out, cfg=None, jobs=None, questions=None) -> list[dict]:
    """Emit at most one Orchestrator wake per track whenever a probe/deepen budget checkpoint is hit."""
    base = _base(out)
    triggered = []
    for v in views(out, cfg=cfg, jobs=jobs, questions=questions):
        if not v["over_budget"]:
            continue
        ck = f"{v['id']}/{v['phase']}/{int(v.get('cycle_start') or 0)}/{v['budget']}"
        marker = "track-checkpoints/" + db.key(ck)
        if db.read(base, marker):
            continue
        db.write(base, marker, dict(track=v["id"], phase=v["phase"], used=v["used_cycle"], budget=v["budget"], ts=time.time()))
        db.wake(
            base,
            dict(
                urgent=True,
                event="track_checkpoint",
                track=v["id"],
                title=v["title"],
                phase=v["phase"],
                used=v["used_cycle"],
                budget=v["budget"],
                stall_count=v.get("stall_count", 0),
                bridge_status=v.get("bridge_status", "untested"),
                change=(
                    f"Track {v['id']} ({v['title']}) reached its {v['phase']} checkpoint "
                    f"({v['used_cycle']}/{v['budget']}, bridge={v.get('bridge_status')}, stalls={v.get('stall_count', 0)}). "
                    "Background peer sampling is paused on this track until Orchestrator issues a track verdict "
                    "(promote, refine, pivot, or retire)."
                ),
            ),
        )
        triggered.append(v)
    return triggered


def telemetry(out, cfg=None, jobs=None, questions=None) -> list[dict]:
    """Compact deterministic track health summary for Methodologist process telemetry."""
    return [
        dict(
            id=v["id"],
            title=v["title"],
            phase=v["phase"],
            bridge_status=v["bridge_status"],
            used_cycle=v["used_cycle"],
            budget=v["budget"],
            used_total=v["used_total"],
            stall_count=v.get("stall_count", 0),
            over_budget=v["over_budget"],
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
                flags.append("FROZEN: bridge refuted")
            elif v["over_budget"]:
                flags.append(f"CHECKPOINT {v['used_cycle']}/{v['budget']}: Orchestrator verdict required")
            if v.get("stall_count"):
                flags.append(f"stalls {v['stall_count']}/{v['max_stalls']}")
            badge = f" [{' · '.join(flags)}]" if flags else ""
            refs = f" ({', '.join(v['bridge_refs'])})" if v.get("bridge_refs") else ""
            budget_str = f"{v['used_cycle']}/{v['budget']}" if v["budget"] else "paused"
            lines.append(
                f"- **{v['id']} · {v['title']}** — phase: `{v['phase']}` · bridge: `{v['bridge_status']}`{refs} · "
                f"budget: `{budget_str}` · open Qs: {v['open_questions']}{badge}"
            )
            lines.append(f"  - Target: {v['target']}")
            lines.append(f"  - Bridge ⇒ Main Theorem: {v['bridge']}" + (f" — *{v['bridge_note']}*" if v.get("bridge_note") else ""))
            lines.append(f"  - Kill condition: {v['kill_condition']}")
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

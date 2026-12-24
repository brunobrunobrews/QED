"""Adaptive Immune System store: Danger sensing (DAMPs), Epitope opsonization,
bounded Affinity Maturation (Stage 0 -> 1 -> max 2), conditional Anergy,
Antigen Presentation (APC), and persistent Memory Antibodies.

Layer 0 (store): pure on-disk state and deterministic zero-token projections.
"""
from __future__ import annotations

import re
import time

from shared import knowledge
from shared import lemma_bank as bank
from store import assumptions
from store import jobs as db
from store import questions as question_queue
from store import tracks as track_store

DEFAULT_PRIMARY_THRESHOLD = 4.0
DEFAULT_SECONDARY_THRESHOLD = 2.0
DEFAULT_COOLDOWN_SECONDS = 120.0
MAX_APC_REOPENS_PER_REVISION = 1

PASS_REASONS = frozenset({"survived_probe", "non_attackable"})
SEVERITIES = frozenset({"partial", "critical"})

_TARGET_RE = re.compile(r"^[TL][1-9]\d*$")
_ANTIBODY_RE = re.compile(r"^A[1-9]\d*$")
_WORD_RE = re.compile(r"[a-z0-9][a-z0-9_-]{2,}")


def _base(out):
    return out if knowledge.independent(out) else db.root(out)


def norm(text: str | None) -> str:
    return " ".join(str(text or "").split())


def clean_target(value: str | None) -> str:
    tok = str(value or "").strip().upper()
    return tok if _TARGET_RE.fullmatch(tok) else ""


def clean_antibody_id(value: str | None) -> str:
    tok = str(value or "").strip().upper()
    return tok if _ANTIBODY_RE.fullmatch(tok) else ""


def config_limits(cfg=None) -> dict[str, float]:
    net = {**((cfg or {}).get("network") or {}), **((cfg or {}).get("hybrid") or {})}

    def _pos_float(key: str, default: float) -> float:
        val = net.get(key, default)
        return float(val) if isinstance(val, (int, float)) and not isinstance(val, bool) and val > 0 else default

    def _nonneg_float(key: str, default: float) -> float:
        val = net.get(key, default)
        return float(val) if isinstance(val, (int, float)) and not isinstance(val, bool) and val >= 0 else default

    return dict(
        primary_threshold=_pos_float("immune_primary_threshold", DEFAULT_PRIMARY_THRESHOLD),
        secondary_threshold=_pos_float("immune_secondary_threshold", DEFAULT_SECONDARY_THRESHOLD),
        cooldown_s=_nonneg_float("immune_cooldown_s", DEFAULT_COOLDOWN_SECONDS),
    )


def _load_state(base) -> dict:
    raw = db.read(base, "immune") or {}
    return dict(
        targets=dict(raw.get("targets") or {}),
        opsonizations=list(raw.get("opsonizations") or []),
        patterns=dict(raw.get("patterns") or {}),
        unharvested_refutations=list(raw.get("unharvested_refutations") or []),
        last_wake_ts=float(raw.get("last_wake_ts") or 0.0),
    )


def _save_state(base, state: dict) -> None:
    db.write(base, "immune", state)


def _record(state: dict, key: str, rev: str, **fresh) -> dict:
    """What is known about a target. A new revision starts over, except for when Immune last looked."""
    rec = dict(state["targets"].get(key) or {})
    if rec.get("revision") == rev:
        return rec
    return dict(dict(revision=rev, stage=0, anergic=False, apc_reopens=0, presentations=[],
                     last_probed=rec.get("last_probed") or 0), **fresh)


def target_revision(kind: str, obj: dict) -> str:
    if kind == "track":
        return db.key(
            "track",
            obj.get("id"),
            obj.get("phase"),
            obj.get("target"),
            obj.get("leverage"),
            obj.get("bridge"),
            obj.get("bridge_status"),
            # A new mathematical obligation merits a fresh probe. Copy edits do not.
            track_store.step_at(obj),
        )
    return db.key(
        "claim",
        obj.get("id"),
        obj.get("status"),
        obj.get("statement"),
        obj.get("depends") or [],
    )


def resolve_target(out, target_id: str) -> tuple[str, dict]:
    key = clean_target(target_id)
    if not key:
        raise ValueError("Specify a valid track or claim ID (e.g. T1 or L4).")
    if key.startswith("T"):
        t = track_store.get(out, key)
        if not t:
            raise ValueError(f"Unknown track {key}.")
        return "track", t
    item = bank.get(str(out), key)
    if not item:
        raise ValueError(f"Unknown Bank claim {key}.")
    return "claim", item


def all_antibodies(out, forgotten: bool = False) -> list[dict]:
    """The failure families still remembered. With `forgotten`, those whose refutation fell are listed too."""
    base = _base(out)
    rows = [a for a in db.rows(base, "antibodies") if forgotten or not a.get("forgotten")]
    rows.sort(
        key=lambda a: (
            int(a["id"][1:]) if _ANTIBODY_RE.fullmatch(str(a.get("id") or "")) else 0,
            a.get("created", 0),
        )
    )
    return rows


def get_antibody(out, aid: str) -> dict:
    key = clean_antibody_id(aid)
    return db.read(_base(out), "antibodies/" + key) if key else {}


def digest(out, limit: int = 15) -> list[dict]:
    """Compact 1-line-per-antibody digest for Antigen-Presenting Cells (Attention Allocator & Synthesizer)."""
    items = all_antibodies(out)
    return [
        {
            "id": a["id"],
            "epitope": a.get("epitope", ""),
            "keywords": a.get("keywords") or [],
            "source_ref": a.get("source_ref", ""),
            **({"assay_path": a["assay_path"]} if a.get("assay_path") else {}),
            "hits": int(a.get("hits") or 0),
        }
        for a in items[-limit:]
    ]


TAG_FLOOR = 0.05  # Below this a tag no longer calls anyone.


def all_opsonizations(out, target: str = "", active_only: bool = True) -> list[dict]:
    """Weak-spot tags with what is left of their call. Like any scent it wears off. A tag ends when the step it marked
    has moved, or when the claim it marked has changed.
    """
    key = clean_target(target) if target else ""
    tags = [op for op in _load_state(_base(out))["opsonizations"] if not key or op.get("target") == key]
    if not active_only or not tags:
        return tags
    now = time.time()
    tracks = {t["id"]: t for t in track_store.all_tracks(out)}
    claims = {c["id"]: c for c in bank.load(str(out))}
    live = []
    for op in tags:
        ts = float(op.get("ts") or now)
        track, claim = tracks.get(op["target"]), claims.get(op["target"])
        standing = (track.get("phase") != "retired" and track_store.moved_at(track) <= ts if track else
                    bool(claim) and target_revision("claim", claim) == op.get("revision"))
        scent = 0.5 ** (max(0.0, now - ts) / track_store.PHEROMONE_HALF_LIFE_S)
        if standing and scent >= TAG_FLOOR:
            live.append(dict(op, scent=round(scent, 3)))
    return live


def _parse_keywords(raw) -> list[str]:
    if isinstance(raw, str):
        parts = [p.strip().lower() for p in re.split(r"[,;\n]+", raw) if p.strip()]
    else:
        parts = [str(p).strip().lower() for p in (raw or ()) if str(p).strip()]
    out = []
    for p in parts:
        if p and p not in out:
            out.append(p)
    return out[:10]


def remember(
    out,
    actor: str,
    *,
    epitope: str,
    keywords=(),
    source_ref: str = "",
    witness: str = "",
    assay_path: str = "",
    visit: str = "",
) -> dict:
    """Persist a Memory Antibody A# from a real refutation or structural failure family."""
    ep = norm(epitope)
    wit = norm(witness)
    if not ep or not wit:
        raise ValueError("antibody remember requires epitope: and witness:.")
    kw = _parse_keywords(keywords)
    if not kw:
        # Derive fallback domain keywords from the epitope text
        kw = list(dict.fromkeys(_WORD_RE.findall(ep.lower())))[:6]
    src = norm(source_ref).upper()
    assay = norm(assay_path)
    base = _base(out)
    now = time.time()
    with db.lock(base):
        existing = all_antibodies(base, forgotten=True)
        for item in existing:
            if norm(item.get("epitope")).casefold() == ep.casefold():
                updated = dict(
                    item,
                    keywords=list(dict.fromkeys([*(item.get("keywords") or []), *kw]))[:10],
                    witness=wit or item.get("witness", ""),
                    assay_path=assay or item.get("assay_path", ""),
                    updated=now,
                )
                if updated.pop("forgotten", None):
                    updated["visit"] = visit
                db.write(base, "antibodies/" + item["id"], updated)
                state = _load_state(base)
                if src:
                    state["unharvested_refutations"] = [
                        r for r in state["unharvested_refutations"] if r.get("ref") != src
                    ]
                    _save_state(base, state)
                return updated
        nums = [int(a["id"][1:]) for a in existing if _ANTIBODY_RE.fullmatch(str(a.get("id") or ""))]
        aid = f"A{max(nums, default=0) + 1}"
        entry = dict(
            id=aid,
            epitope=ep,
            keywords=kw,
            source_ref=src,
            witness=wit,
            assay_path=assay,
            author=actor,
            visit=visit,
            hits=0,
            created=now,
            updated=now,
        )
        db.write(base, "antibodies/" + aid, entry)
        state = _load_state(base)
        if src:
            state["unharvested_refutations"] = [
                r for r in state["unharvested_refutations"] if r.get("ref") != src
            ]
            _save_state(base, state)
    return entry


def forget(out, tid: str, visit: str, why: str) -> list[str]:
    """A blind Referee did not confirm a refutation, so what was learned from it in the same visit goes too.

    The record stays on disk. Learning the same family again, from something that holds, brings it back.
    """
    base = _base(out)
    gone = []
    with db.lock(base):
        for ab in all_antibodies(base):
            about = re.findall(r"[TL][1-9]\d*", ab.get("source_ref") or "")
            if visit and ab.get("visit") == visit and (not about or tid in about):
                db.write(base, "antibodies/" + ab["id"], dict(ab, forgotten=norm(why), updated=time.time()))
                gone.append(ab["id"])
    return gone


# Failure families every project is born knowing. They carry no keywords, so only a colleague's
# judgement (`antibody present`) binds one to a track. Matching words alone never wakes @immune.
INHERITED = (
    ("Finite cases stand in for a claim about every n",
     "Verified cases n=3, 4 and 5 leave the claim about every n as open as before. The missing part is the general step they point to."),
    ("The target restates the theorem in other words",
     "The bridge is easy because the target carries the whole difficulty. The missing part is a mechanism that makes the target easier."),
    ("Work on a track keeps returning to what is already settled",
     "Each new result repeats a verified lemma under other wording. The missing part is the first unproved step of the plan."),
    ("Each result says more about what a counterexample looks like, and none brings a contradiction closer",
     "Every restriction is new and true, and the list of them can grow without end. The missing part is an argument that turns "
     "restrictions already proved into a contradiction, or a reason to expect that a particular next one would complete it."),
    ("Attempts keep arriving at the same gap, and the missing step has not moved",
     "Each report describes the gap again, renames it or accounts for it more finely. The missing part is a kind of fact that none of "
     "the attempts was looking for."),
)


def inherit(out) -> None:
    """Give a project each inherited antibody once, after any it already has."""
    base = _base(out)
    with db.lock(base):
        existing = all_antibodies(base, forgotten=True)
        known = {a.get("epitope") for a in existing if a.get("author") == "inherited"}
        last = max((int(a["id"][1:]) for a in existing if _ANTIBODY_RE.fullmatch(str(a.get("id") or ""))), default=0)
        now = time.time()
        for n, (epitope, witness) in enumerate((x for x in INHERITED if x[0] not in known), last + 1):
            db.write(base, f"antibodies/A{n}", dict(id=f"A{n}", epitope=epitope, keywords=[], source_ref="", witness=witness,
                                                    assay_path="", author="inherited", hits=0, created=now, updated=now))


def opsonize(
    out,
    actor: str,
    target_id: str,
    *,
    epitope: str,
    severity: str = "partial",
    witness: str = "",
    mature: bool = False,
) -> dict:
    """Attach a structured weak-seam opsonization tag OP# to an untested track or unverified claim."""
    kind, obj = resolve_target(out, target_id)
    key = obj["id"]
    if kind == "claim" and obj.get("status") == "verified":
        raise ValueError(f"Self-tolerance: verified claim {key} cannot be opsonized unless an upstream dependency changed.")
    ep = norm(epitope)
    wit = norm(witness)
    sev = (severity or "partial").strip().lower()
    if sev not in SEVERITIES:
        sev = "partial"
    if not ep:
        raise ValueError("antibody opsonize requires epitope: describing the concrete weak seam.")
    rev = target_revision(kind, obj)
    base = _base(out)
    now = time.time()
    with db.lock(base):
        state = _load_state(base)
        op_id = f"OP{len(state['opsonizations']) + 1}"
        op = dict(
            id=op_id,
            target=key,
            kind=kind,
            revision=rev,
            epitope=ep,
            severity=sev,
            witness=wit,
            author=actor,
            ts=now,
        )
        state["opsonizations"].append(op)
        rec = _record(state, key, rev, stage=1)
        current_stage = int(rec.get("stage") or 0)
        if mature and current_stage < 2:
            rec["stage"] = 1
            rec["mature_requested"] = True
            rec["anergic"] = False
        else:
            rec["stage"] = max(current_stage, 1)
            rec["mature_requested"] = False
            rec["anergic"] = True
        rec["last_probed"] = now
        rec["manual_probe"] = False
        state["targets"][key] = rec
        _save_state(base, state)
    return dict(op, mature_scheduled=bool(rec.get("mature_requested")))


def matched_patterns(out) -> dict[str, list[dict]]:
    """Live tracks and open assumed statements on which someone recognised an inherited failure pattern.

    The innate response is on there: the pull tires as if by attempts.
    A match is a reading of the mathematics, never a count. It ends when Immune looks and passes the track. A
    rewording leaves it in place, but unless someone sees the pattern again it has faded after one half-life.
    """
    now = time.time()
    base = _base(out)
    born = {a["id"]: a for a in all_antibodies(base) if a.get("author") == "inherited"}
    found = {}
    for tid, marks in _load_state(base)["patterns"].items():
        track = (track_store.get(out, tid) if tid.startswith("T") else bank.get(str(out), tid)) or {}
        if track.get("phase") not in ("probe", "deepen") and not assumptions.is_open(track):
            continue
        live = [dict(id=aid, pattern=born[aid]["epitope"], needs=m.get("needs") or born[aid]["witness"], why=m["why"], by=m["by"])
                for aid, m in marks.items() if aid in born and not m.get("lifted") and m.get("said", "") == track.get("statement", "") and track_store.remembers(track, m["ts"], now) > 0.5]
        if live:
            found[tid] = live
    return found


def _match_pattern(state: dict, track: dict, aid: str, actor: str, why: str, needs: str, now: float) -> None:
    """Remember a match. Once Immune has ruled on it, only Immune can match the same pattern to the same wording again."""
    marks = state["patterns"].setdefault(track["id"], {})
    old = marks.get(aid) or {}
    if old and old["ts"] >= track_store.step_at(track) and actor != "immune" and (old.get("lifted") or old["by"] == "immune"):
        return
    marks[aid] = dict(by=actor, why=why, needs=needs, ts=now, **({"said": track["statement"]} if track.get("statement") else {}))


def record_pass(
    out,
    actor: str,
    target_id: str,
    *,
    attempted: str,
    why: str,
    reopen_if: str,
    moved: str = "",
) -> dict:
    """Explicit binding failure (Apoptosis + Conditional Anergy) requiring an epistemic receipt.

    With `moved`, Immune found less left to prove than at its last look, and the step's memory ends with the visit.
    """
    kind, obj = resolve_target(out, target_id)
    key = obj["id"]
    att = norm(attempted)
    reason = str(why or "").strip().lower()
    reopen = norm(reopen_if)
    if not att:
        raise ValueError("antibody pass requires attempted: (the sharpest concrete crack you tried).")
    if reason not in PASS_REASONS:
        raise ValueError("antibody pass requires why: survived_probe or non_attackable.")
    if not reopen:
        raise ValueError("antibody pass requires reopen_if: (what mutation would warrant re-probing).")
    if norm(moved) and (kind != "track" or actor != "immune"):
        raise ValueError("moved: is Immune's judgment on a track's missing step.")
    rev = target_revision(kind, obj)
    base = _base(out)
    now = time.time()
    receipt = dict(actor=actor, attempted=att, why=reason, reopen_if=reopen, ts=now)
    with db.lock(base):
        state = _load_state(base)
        rec = _record(state, key, rev, stage=1)
        rec["stage"] = max(int(rec.get("stage") or 0), 1)
        rec["anergic"] = True
        rec["mature_requested"] = False
        rec["manual_probe"] = False
        rec["last_probed"] = now
        rec["pass_receipt"] = receipt
        if actor == "immune":
            for mark in state["patterns"].get(key, {}).values():
                mark["lifted"] = now
        state["targets"][key] = rec
        _save_state(base, state)
    if norm(moved):
        track_store.confirm_move(out, actor, key, moved)
    return dict(target=key, revision=rev, anergic=True, receipt=receipt)


def present(out, actor: str, target_id: str, antibody_id: str, *, why: str = "", needs: str = "") -> dict:
    """Antigen Presentation (APC): bind an existing Memory Antibody A# to a target via semantic analogy.

    Quota-leak guard #4: never enqueues a job directly; deduped by (revision, antibody_id);
    clears anergy at most once per (target, revision). An inherited pattern also redirects work at once, on a track or an assumed statement.
    Coming from Immune, it is the verdict of a visit and wakes nobody.
    """
    kind, obj = resolve_target(out, target_id)
    key = obj["id"]
    aid = clean_antibody_id(antibody_id)
    ab = get_antibody(out, aid)
    if not ab:
        raise ValueError(f"Unknown Memory Antibody {antibody_id}. Use antibodies to list recorded IDs.")
    if ab.get("forgotten"):
        raise ValueError(f"{aid} is no longer remembered. {ab['forgotten']}")
    note = norm(why)
    if not note:
        raise ValueError("antibody present requires why: explaining the structural analogy.")
    rev = target_revision(kind, obj)
    base = _base(out)
    now = time.time()
    reopened = False
    with db.lock(base):
        state = _load_state(base)
        rec = _record(state, key, rev)
        pres = list(rec.get("presentations") or [])
        already = any(p.get("antibody_id") == aid and p.get("revision") == rev for p in pres)
        matches = ab.get("author") == "inherited" and (kind == "track" or assumptions.is_open(obj))
        if matches:
            _match_pattern(state, obj, aid, actor, note, norm(needs), now)
        if actor == "immune":
            rec.update(stage=max(int(rec.get("stage") or 0), 1), anergic=True, mature_requested=False, manual_probe=False, last_probed=now)
            state["targets"][key] = rec
        if matches or actor == "immune":
            _save_state(base, state)
        if not already and actor != "immune":
            pres.append(dict(antibody_id=aid, by=actor, why=note, revision=rev, ts=now))
            rec["presentations"] = pres[-12:]
            # Clear anergy at most once per revision on a brand-new APC presentation
            if rec.get("anergic") and int(rec.get("apc_reopens") or 0) < MAX_APC_REOPENS_PER_REVISION:
                rec["anergic"] = False
                rec["apc_reopens"] = int(rec.get("apc_reopens") or 0) + 1
                if int(rec.get("stage") or 0) >= 2:
                    rec["stage"] = 1
                reopened = True
            state["targets"][key] = rec
            _save_state(base, state)
            db.write(base, "antibodies/" + aid, dict(ab, hits=int(ab.get("hits") or 0) + 1, updated=now))
    return dict(target=key, antibody=aid, already_presented=already, reopened_anergy=reopened)


def challenge(out, actor: str, target_id: str, witness: str) -> dict:
    """The assumed statement a counterexample is aimed at. Sending it is a verdict of the visit, so nobody asks for another."""
    kind, claim = resolve_target(out, target_id)
    if not assumptions.is_open(claim):
        raise ValueError("Name an assumed statement that is still open, such as L7. For a track, use track target T1 refuted.")
    if not norm(witness):
        raise ValueError("antibody challenge requires witness: the counterexample, with the check that it meets every hypothesis.")
    base = _base(out)
    now = time.time()
    with db.lock(base):
        state = _load_state(base)
        rec = _record(state, claim["id"], target_revision(kind, claim))
        rec["challenged"] = now
        if actor == "immune":
            rec.update(stage=max(int(rec.get("stage") or 0), 1), anergic=True, mature_requested=False, manual_probe=False, last_probed=now)
        state["targets"][claim["id"]] = rec
        _save_state(base, state)
    return claim


def record_refutation(out, ref_id: str, *, kind: str, summary: str, actor: str = "") -> None:
    """Queue a passive unharvested refutation for piggybacked Memory Antibody distillation.

    Quota-leak guard #3: never triggers a dedicated harvest turn, and skips immune's own refutations.
    """
    if actor == "immune":
        return
    base = _base(out)
    ref = str(ref_id or "").strip().upper()
    if not ref:
        return
    with db.lock(base):
        state = _load_state(base)
        if any(r.get("ref") == ref for r in state["unharvested_refutations"]):
            return
        state["unharvested_refutations"].append(
            dict(ref=ref, kind=kind, summary=norm(summary)[:320], actor=actor, ts=time.time())
        )
        state["unharvested_refutations"] = state["unharvested_refutations"][-20:]
        _save_state(base, state)


def mark_wake_issued(out, target_revs: list[tuple[str, str, int]]) -> None:
    """Record wake timestamp and stage transitions when an @immune turn is queued."""
    base = _base(out)
    now = time.time()
    with db.lock(base):
        state = _load_state(base)
        state["last_wake_ts"] = now
        for key, rev, stage in target_revs:
            rec = _record(state, key, rev)
            rec["stage"] = max(int(rec.get("stage") or 0), int(stage))
            rec["manual_probe"] = False
            if stage >= 2:
                rec["mature_requested"] = False
            state["targets"][key] = rec
        _save_state(base, state)


def unjudged(out, row: dict) -> list[str]:
    """Targets this visit has left no verdict on, and bridges still untested after it."""
    since = float(row.get("started") or row.get("created") or 0)
    targets = [t["target"] for e in (row.get("data") or {}).get("evidence") or () if isinstance(e, dict)
               for t in e.get("targets") or () if isinstance(t, dict) and t.get("target")]
    state = _load_state(_base(out))
    untested = {t["track"] for t in track_store.untested_bridges(out)}
    tagged = {op["target"] for op in state["opsonizations"] if float(op.get("ts") or 0) >= since}
    left = []
    for key in dict.fromkeys(targets):
        if key in tagged:
            continue
        passed = float(((state["targets"].get(key) or {}).get("pass_receipt") or {}).get("ts") or 0) >= since
        track = track_store.get(out, key) if key.startswith("T") else {}
        ruled = any(h.get("actor") == "immune" and float(h.get("ts") or 0) >= since for h in (track or {}).get("history") or ())
        ruled = ruled or float((state["targets"].get(key) or {}).get("challenged") or 0) >= since
        ruled = ruled or any(m["by"] == "immune" and m["ts"] >= since for m in state["patterns"].get(key, {}).values())
        if key in untested:
            left.append(f"{key}: its bridge is still untested")
        elif not passed and not ruled and (track or {}).get("phase") != "retired":
            left.append(f"{key}: no verdict recorded")
    return left


def mark_auto_apoptosis(out, batch_targets: list[dict], looked: float = 0.0) -> None:
    """Quota-leak guard #2: any target probed by @immune that did NOT explicitly request
    Stage-2 affinity maturation is automatically stamped anergic on its current revision.

    `looked` is when the visit began. What happened while Immune was reading is still unseen."""
    if not batch_targets:
        return
    base = _base(out)
    now = time.time()
    with db.lock(base):
        state = _load_state(base)
        changed = False
        for item in batch_targets:
            key = clean_target(item.get("target"))
            rev = str(item.get("revision") or "")
            if not key or not rev:
                continue
            track = track_store.get(out, key) if key.startswith("T") else {}
            if track and (track.get("history") or [{}])[-1].get("actor") == "immune":
                # Its own bridge update made this revision, so it has already examined it.
                rev = target_revision("track", track)
            rec = _record(state, key, rev, stage=int(item.get("stage") or 1), anergic=True)
            if not rec.get("mature_requested"):
                rec["anergic"] = True
                rec["stage"] = max(int(rec.get("stage") or 0), int(item.get("stage") or 1))
                rec["last_probed"] = looked or now
                rec["manual_probe"] = False
                state["targets"][key] = rec
                changed = True
        if changed:
            _save_state(base, state)


def force_probe(out, target_id: str, *, actor: str = "human") -> dict:
    """Allow the human director to manually request a Stage-1 probe from the UI."""
    kind, obj = resolve_target(out, target_id)
    key = obj["id"]
    rev = target_revision(kind, obj)
    base = _base(out)
    with db.lock(base):
        state = _load_state(base)
        rec = _record(state, key, rev)
        rec["anergic"] = False
        if not rec.get("manual_probe"):
            rec["manual_requests"] = int(rec.get("manual_requests", 0)) + 1
        rec["manual_probe"] = True
        rec["requested_by"] = actor
        state["targets"][key] = rec
        _save_state(base, state)
    return dict(target=key, revision=rev, manual_probe=True)


def _keyword_matches(text: str, antibodies: list[dict]) -> list[dict]:
    low = (text or "").lower()
    hits = []
    for ab in antibodies:
        kws = [k for k in (ab.get("keywords") or []) if len(k) >= 3]
        matched = [k for k in kws if k in low]
        if len(matched) >= 2:
            hits.append(dict(id=ab["id"], epitope=ab.get("epitope", ""), matched_keywords=matched, assay_path=ab.get("assay_path", "")))
    return hits


def danger_scan(
    out,
    cfg=None,
    *,
    jobs: list[dict] | None = None,
    claims: list[dict] | None = None,
    questions: list[dict] | None = None,
    tracks: list[dict] | None = None,
    neo_antigens: set[str] | None = None,
) -> dict:
    """Pure, zero-token Danger Theory projection across unverified track bridges and unverified claims."""
    base = _base(out)
    limits = config_limits(cfg)
    state = _load_state(base)
    ab_list = all_antibodies(base)
    remembered = {a["id"] for a in ab_list}
    tags = all_opsonizations(out)
    all_jobs = db.rows(out) if jobs is None else list(jobs)
    all_claims = bank.load(str(out)) if claims is None else list(claims)
    all_qs = question_queue.all_questions(out) if questions is None else list(questions)
    all_tracks = track_store.all_tracks(out) if tracks is None else list(tracks)
    neo = set(neo_antigens or ())

    # Exclude @immune's own turns from load calculation to prevent self-amplification.
    worker_jobs = [
        j for j in all_jobs
        if j.get("target") != "immune"
        and j.get("kind") in ("investigation", "turn")
        and j.get("role") not in ("strategist", "synthesizer", "teacher", "methodologist", "immune")
    ]
    open_qs = [q for q in all_qs if q.get("status") in ("open", "reopened")]
    now = time.time()
    cooldown_rem = max(0.0, limits["cooldown_s"] - (now - float(state.get("last_wake_ts") or 0.0)))

    assessments: list[dict] = []

    def _assess(
        kind: str,
        obj: dict,
        text_blob: str,
        phase_mult: float,
        turns_on: float,
        stalled: int,
        q_deps: int,
        child_claims: int,
        *,
        attack_surface: str = "",
        verified_bridge: bool = False,
        attempts: list[dict] = (),
        reworded: float = 0.0,
    ):
        key = obj["id"]
        rev = target_revision(kind, obj)
        rec = _record(state, key, rev)  # Mutation clears anergy and resets stage to 0
        stage = int(rec.get("stage") or 0)
        anergic = bool(rec.get("anergic"))
        mature_req = bool(rec.get("mature_requested"))
        manual = bool(rec.get("manual_probe"))
        presentations = [p for p in (rec.get("presentations") or []) if p.get("revision") == rev and p.get("antibody_id") in remembered]
        kw_matches = _keyword_matches(text_blob, ab_list)
        has_memory_match = bool(presentations or kw_matches)
        threshold = limits["secondary_threshold"] if has_memory_match else limits["primary_threshold"]
        if verified_bridge:
            # Classical/verified bridge: never waste immune turns on routine healthy progress.
            # Wake ONLY when the unproven target/leverage stalls or an APC explicitly presents an antibody.
            if stalled <= 0 and not presentations:
                danger = 0.0
            else:
                apc_boost = 1.5 if presentations else 0.0
                danger = round(phase_mult * (1.0 * (turns_on + apc_boost) + 1.5 * q_deps + 2.5 * stalled), 2)
        else:
            danger = round(phase_mult * (1.0 * turns_on + 1.5 * q_deps + 2.0 * child_claims + 2.5 * stalled), 2)
        if anergic:
            danger = 0.0  # The probe answered for the work before it.
        # Going in circles is a danger of its own, dormant or not. Every attempt since the last look that left the step
        # where it was brings the threshold closer, and STEP_HALF of them reach it. Looking starts the count again.
        # A step reworded since then asks for a look by what it still remembers: has it moved, or only its name?
        since_probe = [j for j in attempts if float(j.get("finished") or 0) > float(rec.get("last_probed") or 0)]
        weight = max(len(since_probe), min(reworded, track_store.STEP_HALF))
        danger = max(danger, round(threshold * weight / track_store.STEP_HALF, 2))
        circling = {}
        if weight >= track_store.STEP_HALF:
            circling = dict(attempts=len(since_probe), since=int(float(rec.get("last_probed") or 0)),
                            work=[j["id"] for j in since_probe or attempts][-5:])
        ops = [op for op in tags if op["target"] == key]

        next_stage = 0
        if manual:
            next_stage = 1
        elif mature_req and stage < 2:
            next_stage = 2
        elif danger >= threshold and (circling or not anergic and (stage == 0 or stage == 1 and presentations)):
            # Dormant targets carry only circling danger. APC reopens are already capped by MAX_APC_REOPENS_PER_REVISION.
            next_stage = 1

        assessments.append(
            dict(
                target=key,
                kind=kind,
                title=obj.get("title") or (obj.get("statement") or "")[:120],
                phase=obj.get("phase") if kind == "track" else obj.get("status"),
                revision=rev,
                danger=danger,
                threshold=threshold,
                stage=stage,
                next_stage=next_stage,
                generation=(rec.get("apc_reopens", 0), rec.get("manual_requests", 0),
                            *([circling["since"]] if circling else [])),
                circling=circling,
                anergic=anergic,
                mature_requested=mature_req,
                manual_probe=manual,
                wake_ready=bool(next_stage > 0 and (manual or cooldown_rem <= 0.0)),
                **({"attack_surface": attack_surface} if attack_surface else {}),
                matched_antibodies=kw_matches,
                presentations=presentations,
                opsonizations=ops,
                pass_receipt=rec.get("pass_receipt"),
                breakdown=dict(
                    phase_mult=phase_mult,
                    turns_on=turns_on,
                    stalled_turns=stalled,
                    open_questions=q_deps,
                    dependent_claims=child_claims,
                    attempts_since_look=len(since_probe),
                ),
            )
        )

    verified_ids = {c.get("id") for c in all_claims if c.get("status") == "verified"}
    saved_checks = [j for j in all_jobs if j.get("kind") == "verify" and isinstance(j.get("result"), dict)]

    def _produced_verified_claim(job: dict) -> bool:
        """Bank state decides, never prose. A check saved by Safe Stop or a fence finishes as its own job."""
        banked = set(job.get("banked") or ())
        start = float(job.get("started") or job.get("created") or 0)
        end = float(job.get("finished") or 0)
        banked |= {
            c["result"].get("bank_id") for c in saved_checks
            if c.get("actor") == job.get("target") and c["result"].get("verdict") == "VERIFIED"
            and start <= float(c.get("created") or 0) <= end
        }
        return bool(banked & verified_ids)

    # 1. Eligible Active Tracks (untested/plausible bridges attack BOTH links; verified bridges still expose stalling/APC-matched target mechanisms!)
    q_by_id = {str(q.get("id") or "").upper(): track_store.clean_tid(q.get("track")) for q in all_qs if q.get("track")}
    q_by_key = {str(q.get("key") or ""): track_store.clean_tid(q.get("track")) for q in all_qs if q.get("track")}
    job_track_map = [(j, track_store.job_tracks(j, q_by_id, q_by_key)) for j in worker_jobs]
    matched = matched_patterns(out)
    for t in all_tracks:
        b_status = t.get("bridge_status", "untested")
        if t.get("phase") not in ("probe", "deepen") or b_status == "refuted":
            continue
        tid = t["id"]
        # Danger is work Immune has not seen. New words for the contract do not make old work unseen.
        looked = float((state["targets"].get(tid) or {}).get("last_probed") or 0)
        q_on = [q for q in open_qs if q.get("track") == tid]
        all_on_track = [j for j, tids in job_track_map if tid in tids]
        turns = [j for j in all_on_track if float(j.get("finished") or now) > looked]
        # Drift is measured against a step that really moved, not entry-ticket labels. Repeated fruitless attempts or
        # >STEP_HALF verified side-lemmas since then raise immune danger.
        finished = [j for j in all_on_track if j.get("state") == "done" and not j.get("declined")
                    and float(j.get("finished") or 0) > track_store.moved_at(t)]
        done = [j for j in finished if j["finished"] > looked]
        fruitful = sum(1 for j in done if _produced_verified_claim(j))
        unfruitful_aside = sum(1 for j in done if not _produced_verified_claim(j) and tid not in track_store.step_tracks(j))
        unfruitful_step = sum(1 for j in done if not _produced_verified_claim(j) and tid in track_store.step_tracks(j))
        stalled = unfruitful_aside + max(0, unfruitful_step - 1) + max(0, fruitful - track_store.STEP_HALF)
        # Also factor cumulative track stalls & deepen baseline load:
        # Fresh probe tracks keep full Immune Privilege (0 baseline); promoted deepen tracks are already load-bearing.
        recorded_stalls = int(t.get("stall_count") or 0) if float(t.get("cycle_start") or 0) > looked else 0
        effective_stalls = max(stalled, recorded_stalls)
        effective_turns = len(turns)
        verified_bridge = b_status == "verified"
        deepen_base = (
            0.0 if verified_bridge else (2.0 if b_status == "untested" else 1.5)
        ) if t.get("phase") == "deepen" else 0.0
        bridge_mult = 0.6 if verified_bridge else (1.0 if b_status == "untested" else 0.7)
        phase_mult = (2.0 if t.get("phase") == "deepen" else 1.0) * bridge_mult
        blob = f"{t.get('title', '')} {t.get('target', '')} {t.get('leverage', '')} {t.get('bridge', '')}"
        _assess(
            "track",
            t,
            blob,
            round(phase_mult, 2),
            effective_turns + deepen_base,
            effective_stalls,
            # A backlog is not risk until research builds on the track.
            min(len(q_on), effective_turns),
            0,
            attack_surface="target_mechanism" if verified_bridge else "bridge_and_target",
            verified_bridge=verified_bridge,
            attempts=sorted((j for j in finished if tid in track_store.step_tracks(j) | track_store.approach_tracks(j)), key=lambda j: j["finished"]),
            reworded=0.0 if track_store.step_at(t) <= looked else
            track_store.step_state(t, all_jobs)["tired"] + (track_store.STEP_HALF if tid in matched else 0),
        )

    # 2. Eligible Bank Claims (proposed/provisional, or verified neo-antigens only)
    for c in all_claims:
        st = c.get("status") or ""
        cid = c.get("id") or ""
        if st == "verified" and cid not in neo:
            continue
        if st not in ("proposed", "provisional") and cid not in neo:
            continue
        pat = re.compile(r"(?<!\w)" + re.escape(cid) + r"(?!\w)")
        q_on = [
            q for q in open_qs
            if cid in (q.get("depends") or ()) or pat.search(q.get("question") or "")
        ]
        turns = [
            j for j in worker_jobs
            if pat.search(str((j.get("data") or {}).get("question") or ""))
        ]
        child_claims = sum(1 for other in all_claims if other.get("id") != cid and cid in (*(other.get("depends") or ()), *(other.get("given") or ())))
        phase_mult = 2.0 if cid in neo else 1.0
        blob = f"{c.get('statement', '')} {c.get('conditions', '')}"
        _assess("claim", c, blob, phase_mult, len(turns), 0, len(q_on), child_claims)

    assessments.sort(key=lambda a: (not a["wake_ready"], -a["danger"], a["target"]))
    wake_candidates = [a for a in assessments if a["wake_ready"]]

    return dict(
        assessments=assessments,
        wake_candidates=wake_candidates,
        cooldown_remaining=round(cooldown_rem, 1),
        thresholds=limits,
        antibodies=ab_list,
        opsonizations=tags,
        unharvested_refutations=list(state["unharvested_refutations"]),
    )

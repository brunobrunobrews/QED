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
        unharvested_refutations=list(raw.get("unharvested_refutations") or []),
        last_wake_ts=float(raw.get("last_wake_ts") or 0.0),
    )


def _save_state(base, state: dict) -> None:
    db.write(base, "immune", state)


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


def all_antibodies(out) -> list[dict]:
    base = _base(out)
    rows = db.rows(base, "antibodies")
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
    """Compact 1-line-per-antibody digest for Antigen-Presenting Cells (Orchestrator & Synthesizer)."""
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


def all_opsonizations(out, target: str = "", active_only: bool = True) -> list[dict]:
    base = _base(out)
    state = _load_state(base)
    key = clean_target(target) if target else ""
    out_rows = []
    for op in state["opsonizations"]:
        if active_only and not op.get("active", True):
            continue
        if key and op.get("target") != key:
            continue
        out_rows.append(op)
    return out_rows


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
        existing = all_antibodies(base)
        for item in existing:
            if norm(item.get("epitope")).casefold() == ep.casefold():
                updated = dict(
                    item,
                    keywords=list(dict.fromkeys([*(item.get("keywords") or []), *kw]))[:10],
                    witness=wit or item.get("witness", ""),
                    assay_path=assay or item.get("assay_path", ""),
                    updated=now,
                )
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
)


def inherit(out) -> None:
    """Give a project each inherited antibody once, after any it already has."""
    base = _base(out)
    with db.lock(base):
        existing = all_antibodies(base)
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
            active=True,
            ts=now,
        )
        state["opsonizations"].append(op)
        rec = dict(state["targets"].get(key) or {})
        if rec.get("revision") != rev:
            rec = dict(revision=rev, stage=1, anergic=False, apc_reopens=0, presentations=[])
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


def record_pass(
    out,
    actor: str,
    target_id: str,
    *,
    attempted: str,
    why: str,
    reopen_if: str,
) -> dict:
    """Explicit binding failure (Apoptosis + Conditional Anergy) requiring an epistemic receipt."""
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
    rev = target_revision(kind, obj)
    base = _base(out)
    now = time.time()
    receipt = dict(actor=actor, attempted=att, why=reason, reopen_if=reopen, ts=now)
    with db.lock(base):
        state = _load_state(base)
        rec = dict(state["targets"].get(key) or {})
        if rec.get("revision") != rev:
            rec = dict(revision=rev, stage=1, apc_reopens=0, presentations=[])
        rec["stage"] = max(int(rec.get("stage") or 0), 1)
        rec["anergic"] = True
        rec["mature_requested"] = False
        rec["manual_probe"] = False
        rec["last_probed"] = now
        rec["pass_receipt"] = receipt
        state["targets"][key] = rec
        _save_state(base, state)
    return dict(target=key, revision=rev, anergic=True, receipt=receipt)


def present(out, actor: str, target_id: str, antibody_id: str, *, why: str = "") -> dict:
    """Antigen Presentation (APC): bind an existing Memory Antibody A# to a target via semantic analogy.

    Quota-leak guard #4: never enqueues a job directly; deduped by (revision, antibody_id);
    clears anergy at most once per (target, revision).
    """
    kind, obj = resolve_target(out, target_id)
    key = obj["id"]
    aid = clean_antibody_id(antibody_id)
    ab = get_antibody(out, aid)
    if not ab:
        raise ValueError(f"Unknown Memory Antibody {antibody_id}. Use antibodies to list recorded IDs.")
    note = norm(why)
    if not note:
        raise ValueError("antibody present requires why: explaining the structural analogy.")
    rev = target_revision(kind, obj)
    base = _base(out)
    now = time.time()
    reopened = False
    with db.lock(base):
        state = _load_state(base)
        rec = dict(state["targets"].get(key) or {})
        if rec.get("revision") != rev:
            rec = dict(revision=rev, stage=0, anergic=False, apc_reopens=0, presentations=[])
        pres = list(rec.get("presentations") or [])
        already = any(p.get("antibody_id") == aid and p.get("revision") == rev for p in pres)
        if not already:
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
            rec = dict(state["targets"].get(key) or {})
            if rec.get("revision") != rev:
                rec = dict(revision=rev, stage=0, anergic=False, apc_reopens=0, presentations=[])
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
        if key in untested:
            left.append(f"{key}: its bridge is still untested")
        elif not passed and not ruled and (track or {}).get("phase") != "retired":
            left.append(f"{key}: no verdict recorded")
    return left


def mark_auto_apoptosis(out, batch_targets: list[dict]) -> None:
    """Quota-leak guard #2: any target probed by @immune that did NOT explicitly request
    Stage-2 affinity maturation is automatically stamped anergic on its current revision."""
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
            rec = dict(state["targets"].get(key) or {})
            if rec.get("revision") != rev:
                rec = dict(revision=rev, stage=int(item.get("stage") or 1), anergic=True, apc_reopens=0, presentations=[])
            if not rec.get("mature_requested"):
                rec["anergic"] = True
                rec["stage"] = max(int(rec.get("stage") or 0), int(item.get("stage") or 1))
                rec["last_probed"] = now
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
        rec = dict(state["targets"].get(key) or {})
        if rec.get("revision") != rev:
            rec = dict(revision=rev, stage=0, anergic=False, apc_reopens=0, presentations=[])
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
        work: list[dict] = (),
        attempts: list[dict] = (),
    ):
        key = obj["id"]
        rev = target_revision(kind, obj)
        rec = state["targets"].get(key) or {}
        if rec.get("revision") != rev:
            # Mutation clears anergy and resets stage to 0
            rec = dict(revision=rev, stage=0, anergic=False, apc_reopens=0, presentations=[])
        stage = int(rec.get("stage") or 0)
        anergic = bool(rec.get("anergic"))
        mature_req = bool(rec.get("mature_requested"))
        manual = bool(rec.get("manual_probe"))
        presentations = [p for p in (rec.get("presentations") or []) if p.get("revision") == rev]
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
            # The probe answered for the work before it. Only what has started since still counts.
            probed = float(rec.get("last_probed") or 0)
            danger = round(phase_mult * sum(float(j.get("created") or 0) > probed for j in work), 2)
        # Dormancy ends when attempts keep coming and the step stays put. Looking at them starts the count again.
        since_probe = [j for j in attempts if float(j.get("finished") or 0) > float(rec.get("last_probed") or 0)]
        circling = {}
        if len(since_probe) >= track_store.STEP_HALF:
            circling = dict(attempts=len(since_probe), since=int(float(rec.get("last_probed") or 0)),
                            work=[j["id"] for j in since_probe][-5:])
        ops = [op for op in state["opsonizations"] if op.get("active", True) and op.get("target") == key]

        next_stage = 0
        if manual:
            next_stage = 1
        elif mature_req and stage < 2:
            next_stage = 2
        elif not anergic and stage == 0 and danger >= threshold:
            next_stage = 1
        elif not anergic and stage == 1 and presentations and danger >= threshold:
            # APC reopen (already capped by MAX_APC_REOPENS_PER_REVISION)
            next_stage = 1
        elif circling:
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
    for t in all_tracks:
        b_status = t.get("bridge_status", "untested")
        if t.get("phase") not in ("probe", "deepen") or b_status == "refuted":
            continue
        tid = t["id"]
        since = float(t.get("cycle_start") or t.get("created") or 0.0)
        q_on = [q for q in open_qs if q.get("track") == tid]
        all_on_track = [j for j, tids in job_track_map if tid in tids]
        turns = [j for j in all_on_track if float(j.get("created") or 0) >= since]
        # Drift is measured against actual frontier movement (plan/bridge/target change), not entry-ticket labels.
        # A flanking Q# breakthrough that moves the plan resets drift; repeated fruitless attempts or >STEP_HALF
        # verified side-lemmas on an unchanged plan raise immune danger.
        moved_at = max(since, track_store.frontier_moved_at(t))
        done = [j for j in turns if j.get("state") == "done" and not j.get("declined") and float(j.get("finished") or 0) > moved_at]
        fruitful = sum(1 for j in done if _produced_verified_claim(j))
        unfruitful_aside = sum(1 for j in done if not _produced_verified_claim(j) and tid not in track_store.step_tracks(j))
        unfruitful_step = sum(1 for j in done if not _produced_verified_claim(j) and tid in track_store.step_tracks(j))
        stalled = unfruitful_aside + max(0, unfruitful_step - 1) + max(0, fruitful - track_store.STEP_HALF)
        # Also factor cumulative track stalls & deepen baseline load:
        # Fresh probe tracks keep full Immune Privilege (0 baseline); promoted deepen tracks are already load-bearing.
        recorded_stalls = int(t.get("stall_count") or 0)
        effective_stalls = max(stalled, recorded_stalls)
        effective_turns = max(len(turns), len(all_on_track))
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
            work=all_on_track,
            attempts=sorted((j for j in done if tid in track_store.step_tracks(j)), key=lambda j: j["finished"]),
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
        child_claims = sum(1 for other in all_claims if other.get("id") != cid and cid in (other.get("depends") or ()))
        phase_mult = 2.0 if cid in neo else 1.0
        blob = f"{c.get('statement', '')} {c.get('conditions', '')}"
        _assess("claim", c, blob, phase_mult, len(turns), 0, len(q_on), child_claims, work=turns)

    assessments.sort(key=lambda a: (not a["wake_ready"], -a["danger"], a["target"]))
    wake_candidates = [a for a in assessments if a["wake_ready"]]

    return dict(
        assessments=assessments,
        wake_candidates=wake_candidates,
        cooldown_remaining=round(cooldown_rem, 1),
        thresholds=limits,
        antibodies=ab_list,
        opsonizations=[op for op in state["opsonizations"] if op.get("active", True)],
        unharvested_refutations=list(state["unharvested_refutations"]),
    )

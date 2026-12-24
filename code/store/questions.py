"""Unified Question Queue (Q...), living STATE.md brief, and deterministic process telemetry.

Layer 0 (store): pure on-disk state and deterministic telemetry (zero model calls).
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import re
import time

from shared import board
from shared import knowledge
from shared import lemma_bank as bank
from store import assumptions
from store import jobs as db
from store import records as evidence
from store import tracks as track_store

STATUSES = frozenset({"open", "resolved", "superseded", "duplicate", "blocked", "reopened"})
CLOSED = frozenset({"resolved", "superseded", "duplicate"})
_TRACKS_START = "<!-- TRACK_CONTRACTS:START -->"
_TRACKS_END = "<!-- TRACK_CONTRACTS:END -->"
_TRACKS_BLOCK_RE = re.compile(re.escape(_TRACKS_START) + r".*?" + re.escape(_TRACKS_END) + r"\s*", re.S)


_BANK_BLOCK_RE = re.compile(r"<!-- BANK_STATUS:START -->.*?<!-- BANK_STATUS:END -->\s*", re.S)


def _strip_tracks_block(text: str) -> str:
    return _TRACKS_BLOCK_RE.sub("", _BANK_BLOCK_RE.sub("", text or "")).strip()


def _compose_state(out, body: str, claims=None) -> str:
    clean_body = _strip_tracks_block(body)
    header = "\n\n".join(filter(None, [assumptions.render_markdown(out), track_store.render_markdown(out)]))
    parts = [f"{_TRACKS_START}\n{header}\n{_TRACKS_END}"] if header else []
    if claims is None:
        claims = bank.load(out)
    if claims:
        groups = {}
        for item in claims:
            groups.setdefault(item["status"], []).append(item["id"])
        summary = "\n".join(f"- {status.capitalize()} · {', '.join(ids)}" for status, ids in sorted(groups.items()))
        parts.append("<!-- BANK_STATUS:START -->\n## Current Bank verdicts\n"
                     "These verdicts supersede status claims in the research notes.\n"
                     + summary + "\n<!-- BANK_STATUS:END -->")
    return "\n\n".join(filter(None, [*parts, clean_body]))


def refresh_verdicts(out, claims):
    """Refresh the saved brief without marking any evidence as read by the Synthesizer."""
    base = _field_base(out)
    if Path(base).resolve() != Path(out).resolve():
        return  # The family brief uses the parent's local Bank IDs.
    path = db.folder(base) / "STATE.md"
    if not path.is_file():
        return
    with db.lock(base):
        prior = path.read_text("utf8").strip()
        revised = _compose_state(base, prior, claims)
        if revised != prior:
            path.write_text(revised + "\n", "utf8")
            account = db.read(base, "account")
            if account:
                db.write(base, "account", dict(account, statement=revised))


def norm(text: str | None) -> str:
    return " ".join(str(text or "").split())


def state_path(out) -> Path:
    folder = db.folder(out)
    folder.mkdir(parents=True, exist_ok=True)
    return folder / "STATE.md"


def read_state(out) -> str:
    """Read the living STATE.md brief (with live Track Contracts injected), falling back to account.json."""
    base = out if knowledge.independent(out) else db.root(out)
    body = ""
    p = db.folder(base) / "STATE.md"
    if p.is_file():
        try:
            body = p.read_text("utf8").strip()
        except OSError:
            body = ""
    if not body:
        acc = db.read(base, "account")
        body = str(acc.get("statement") or "").strip()
    return _compose_state(base, body)


def _latest(account: dict) -> str:
    """The Synthesizer's newest note. An older record holds nothing else."""
    return str(account.get("latest", _strip_tracks_block(str(account.get("statement") or ""))) or "")


def _state_body(account: dict) -> str:
    """The lasting account, and below it the newest note the account does not contain yet."""
    summary, latest = account.get("summary") or "", _latest(account)
    if not summary:
        return latest
    fresh = latest and float(account.get("latest_at") or 0) > float(account.get("summary_at") or 0)
    return "## The account so far\n" + summary + ("\n\n## Latest note\n" + latest if fresh else "")


def notes(out, account: dict) -> list[str]:
    """Every note the Synthesizer wrote since it last rewrote the account, oldest first. None is lost on the way."""
    since = float(account.get("summary_at") or 0)
    rows = [r for r in db.rows(out, "insights") if r.get("role") in ("synthesizer", "teacher") and float(r.get("created") or 0) > since]
    return [str(r.get("statement") or "").strip() for r in sorted(rows, key=lambda r: r["created"])]


def write_summary(out, text: str, *, seen_at: float) -> dict:
    """The Synthesizer rewrote its lasting account. Only this replaces it, never a reply about what is new.

    `seen_at` is when the writer started reading. Notes up to then are in the new account, or were left out of it.
    """
    text = str(text or "").strip()
    if not text:
        raise ValueError("Put the whole account on the lines below `state`. The one you have stays as it is.")
    base = _field_base(out)
    with db.lock(base):
        account = db.read(base, "account")
        said = "\n".join([str(account.get("summary") or ""), *notes(out, account)])
        gone = set(_ID_TOKEN_RE.findall(said)) - set(_ID_TOKEN_RE.findall(text))
        account.update(summary=text, summary_at=seen_at, created=time.time(), reviewed=account.get("reviewed") or seen_at,
                       role="synthesizer", status="advisory", latest=_latest(account),
                       left_out=list(dict.fromkeys(ln.strip() for ln in said.splitlines() if gone & set(_ID_TOKEN_RE.findall(ln)))))
        account["statement"] = _compose_state(base, _state_body(account))
        state_path(base).write_text(account["statement"] + "\n", "utf8")
        db.write(base, "account", account)
    return dict(saved=True, no_longer_named=sorted(gone, key=lambda i: (i[0], int(i[1:]))))


DEFAULT_HOMEOSTASIS_THRESHOLD = 6.0
_ID_TOKEN_RE = re.compile(r"\b([LQT][1-9]\d*)\b")


def _field_base(out):
    return out if knowledge.independent(out) else db.root(out)


def record_state_read(out, actor: str) -> dict:
    """Record that an active colleague inhaled STATE.md (metabolic consumption signal)."""
    if not actor or actor in ("synthesizer", "teacher"):
        return {}
    base = _field_base(out)
    with db.lock(base):
        field = dict(db.read(base, "field") or {})
        reads = int(field.get("reads_since_synthesis") or 0) + 1
        readers = list(field.get("readers") or [])
        if actor not in readers:
            readers.append(actor)
        field.update(reads_since_synthesis=reads, readers=readers[-24:], last_read=time.time())
        db.write(base, "field", field)
    return field


def flag_state_stale(out, actor: str, reason: str = "") -> dict:
    """Allow any consumer to raise a chemical staleness signal when STATE.md diverges from reality."""
    base = _field_base(out)
    with db.lock(base):
        field = dict(db.read(base, "field") or {})
        flags = list(field.get("stale_flags") or [])
        flags.append(dict(actor=actor or "researcher", reason=norm(reason)[:200], ts=time.time()))
        field.update(stale_flags=flags[-12:], last_flagged=time.time())
        db.write(base, "field", field)
    return field


def write_state(out, text: str, *, sources=(), author="synthesizer", decision_needed=False, seen_verdicts=None, seen_at=0.0) -> dict:
    """Persist STATE.md (with live Track Contracts header) and mirror it to account.json.

    `text` is a note on what is new. The lasting account above it stays until `write_summary` replaces it.
    `seen_at` is when the writer started reading. Whatever arrived after that is still news.
    """
    base = _field_base(out)
    claims = bank.load(base)
    prior = db.read(base, "account")
    now = time.time()
    kept = {k: prior[k] for k in ("summary", "summary_at", "left_out") if k in prior}
    kept.update(latest=_strip_tracks_block(text) or _latest(prior), latest_at=now)
    body = _compose_state(base, _state_body(kept), claims)
    p = state_path(base)
    p.write_text(body + ("\n" if body else ""), "utf8")
    snapshot = seen_verdicts if seen_verdicts is not None else {c["id"]: c["status"] for c in claims}
    verified_ids = sorted(k for k, status in snapshot.items() if status == "verified")
    refuted_ids = sorted(k for k, status in snapshot.items() if status == "refuted")
    seen_at = seen_at or now
    stale_at = float(db.read(base, "account").get("stale_at") or 0)
    record = dict(
        **kept,
        statement=body,
        sources=list(sources),
        author=author,
        role="synthesizer",
        status="advisory",
        created=now,
        reviewed=seen_at,
        stale=stale_at > seen_at,
        stale_at=stale_at,
        decision_needed=bool(decision_needed),
        verified_snapshot=verified_ids,
        refuted_snapshot=refuted_ids,
        question_count=len([q for q in all_questions(out) if q["status"] in ("open", "reopened")]),
    )
    db.write(base, "account", record)
    _field_read(base, seen_at, synthesized_at=now)
    return record


def last_read(account: dict) -> float:
    """Up to when the Synthesizer has seen everything."""
    return float(account.get("reviewed") or account.get("created") or 0)


def _field_read(base, seen_at: float, **extra) -> None:
    with db.lock(base):
        field = dict(db.read(base, "field") or {})
        field.update(reads_since_synthesis=0, readers=[], **extra,
                     stale_flags=[f for f in field.get("stale_flags") or [] if float(f.get("ts") or 0) > seen_at])
        db.write(base, "field", field)


def acknowledge_review(out, reviewed_at: float, deltas) -> None:
    """The Synthesizer saw these changes and kept STATE.md as it is. Later changes still count."""
    base = _field_base(out)
    with db.lock(base):
        account = db.read(base, "account")
        verified = set(account.get("verified_snapshot") or ())
        refuted = set(account.get("refuted_snapshot") or ())
        for delta in deltas:
            verified |= set(delta.get("new_verified") or ())
            verified -= set(delta.get("lost_verified") or ())
            refuted |= set(delta.get("new_refuted") or ())
        account.update(
            verified_snapshot=sorted(verified),
            refuted_snapshot=sorted(refuted),
            reviewed=reviewed_at,
            stale=bool(account.get("stale")) and float(account.get("stale_at") or 0) > reviewed_at,
        )
        db.write(base, "account", account)
    _field_read(base, reviewed_at)


def _next_qid(existing: list[dict]) -> str:
    nums = [int(q["id"][1:]) for q in existing if re.fullmatch(r"Q[1-9]\d*", str(q.get("id") or ""))]
    return f"Q{max(nums, default=0) + 1}"


def add(
    out,
    author: str,
    question: str,
    *,
    why: str = "",
    depends: list[str] | None = None,
    source: str = "",
    conditions: str = "",
    evidence_text: str = "",
    priority: int = 0,
    track: str = "",
) -> dict:
    """Add a structured open question to the unified queue (deduplicated by normalized question)."""
    qtext = norm(question)
    if not qtext:
        raise ValueError("A question needs non-empty question text.")
    tid = track_store.clean_tid(track)
    key = db.key("question", qtext.casefold())
    with db.lock(out):
        existing = db.read(out, "questions/" + key)
        if existing:
            if tid and not existing.get("track") and not existing.get("track_assigned"):
                existing = dict(existing, track=tid)
                db.write(out, "questions/" + key, existing)
            return existing
        rows = db.rows(out, "questions")
        qid = _next_qid(rows)
        deps = sorted({d.strip().upper() for d in (depends or []) if re.fullmatch(r"L[1-9]\d*", d.strip().upper())})
        now = time.time()
        entry = dict(
            id=qid,
            key=key,
            question=qtext,
            why=norm(why),
            depends=deps,
            conditions=norm(conditions),
            evidence=norm(evidence_text),
            author=author,
            source=source or qid,
            track=tid,
            status="open",
            ref="",
            reason="",
            priority=int(priority or 0),
            created=now,
            updated=now,
        )
        db.write(out, "questions/" + key, entry)
        return entry


def assign_track(out, actor: str, role: str, target: str, track_id: str) -> dict:
    """Link an existing Question Queue item to a Track (or clear it with 'none')."""
    from shared import provider_sessions

    if role in provider_sessions.INDEPENDENT:
        raise ValueError("Isolated reviewers cannot modify track assignments.")
    raw_tid = str(track_id or "").strip().lower()
    if raw_tid in ("none", "clear", "unassigned"):
        tid = ""
    else:
        tid = track_store.clean_tid(track_id)
        if not tid or not track_store.get(out, tid):
            raise ValueError(f"Unknown track {track_id}. Use tracks to inspect active track IDs.")
    target_clean = str(target or "").strip()
    rows = all_questions(out)
    match = next(
        (q for q in rows if target_clean in (q["id"], q["key"], q.get("source")) or target_clean.upper() == q["id"]),
        None,
    )
    if not match:
        raise ValueError(f"Unknown question {target}. Use questions to inspect open IDs.")
    # The question itself is unchanged, so its referrals, attempts and declines still count.
    updated = dict(match, track=tid, track_assigned_by=actor, track_assigned=time.time())
    db.write(out, "questions/" + match["key"], updated)
    return updated


def all_questions(out) -> list[dict]:
    return sorted(
        db.rows(out, "questions"),
        key=lambda q: (int(q["id"][1:]) if re.fullmatch(r"Q\d+", str(q.get("id", ""))) else 0, q.get("created", 0)),
    )


def sync(out, messages=None) -> list[dict]:
    """Deterministically sync public Board questions and reopen resolved/blocked leads when Bank state changes."""
    msgs = board.read_all(out) if messages is None else messages
    posts = {m["id"]: m for m in msgs}
    closed_threads, reopened_threads = set(), {}
    for m in msgs:
        parent = posts.get(m.get("reply_to"))
        if parent and (m.get("context") or {}).get("verb") == "thread" and m["from"] == parent["from"]:
            head = (m.get("text") or "").partition("\n")[0].strip().lower()
            if head == "close":
                closed_threads.add(f"M{parent['id']}")
            elif head == "reopen":
                closed_threads.discard(f"M{parent['id']}")
                reopened_threads[f"M{parent['id']}"] = m["id"]
    for m in msgs:
        ctx = m.get("context") or {}
        if m.get("to") or ctx.get("derived") or ctx.get("opening") or ctx.get("listener"):
            continue
        if ctx.get("thread") == "discussion" or m.get("type") == "question":
            text = norm(m.get("text"))
            if text:
                add(out, m["from"], text, source=f"M{m['id']}", track=ctx.get("track") or "")
    claims = bank.load(str(out))
    verified = {c["id"]: evidence.revision(c) for c in claims if c.get("status") == "verified"}
    fallen = {c["id"] for c in claims if c.get("status") in ("refuted", "archived")}
    rows = all_questions(out)
    updated = []
    for q in rows:
        status = q.get("status", "open")
        ref = q.get("ref") or ""
        src = q.get("source") or ""
        changed = False
        if src in closed_threads and status in ("open", "reopened"):
            q = dict(q, status="resolved", reason="Discussion thread closed by author.", updated=time.time())
            changed = True
        elif src in reopened_threads and status == "resolved" and q.get("reopened_mid") != reopened_threads[src]:
            q = dict(
                q,
                status="reopened",
                reopened_mid=reopened_threads[src],
                reason="Discussion thread reopened by author.",
                updated=time.time(),
            )
            changed = True
        elif status == "blocked" and ref:
            refs = [r.strip().upper() for r in ref.split(",") if r.strip()]
            if refs and all(r in verified for r in refs):
                q = dict(q, status="reopened", reason=f"Prerequisite {ref} verified.", updated=time.time())
                changed = True
            elif gone := sorted(fallen.intersection(refs)):
                q = dict(q, status="reopened", reason=f"{', '.join(gone)} fell, so this no longer waits for it.", updated=time.time())
                changed = True
        elif status in ("resolved", "superseded") and q.get("support_revisions"):
            if any(verified.get(lid) != rev for lid, rev in q["support_revisions"].items()):
                q = dict(q, status="reopened", reason="Cited Bank support changed or was refuted.", updated=time.time())
                changed = True
        if changed:
            db.write(out, "questions/" + q["key"], q)
        updated.append(q)
    return updated


def curate(out, actor: str, role: str, target: str, status: str, ref: str = "", reason: str = "") -> dict:
    """Directly curate a question's disposition (Field Synthesizer/Attention Allocator or uncontested author)."""
    status = status.strip().lower()
    if status not in STATUSES:
        raise ValueError("Choose status: open, resolved, superseded, duplicate, blocked, or reopened.")
    if not norm(reason):
        raise ValueError("Provide a reason for the disposition.")
    target_clean = target.strip()
    rows = all_questions(out)
    match = next(
        (q for q in rows if target_clean in (q["id"], q["key"], q.get("source")) or target_clean.upper() == q["id"]),
        None,
    )
    if not match:
        raise ValueError(f"Unknown question {target}. Use questions to inspect open IDs.")
    from shared import provider_sessions

    if role in provider_sessions.INDEPENDENT:
        raise ValueError("Isolated reviewers cannot set question dispositions.")
    ref_clean = ref.strip()
    support_revs = {}
    if status == "duplicate":
        other = next((q for q in rows if ref_clean.upper() == q["id"] or ref_clean == q["key"]), None)
        if not other or other["id"] == match["id"]:
            raise ValueError("duplicate requires another existing question ID (e.g. Q3).")
        ref_clean = other["id"]
    elif status == "blocked":
        lids = [r.strip().upper() for r in ref_clean.split(",") if r.strip()]
        if not lids or any(not bank.get(out, lid) for lid in lids):
            raise ValueError("blocked requires one or more local Bank IDs (e.g. L12).")
        if all(bank.get(out, lid)["status"] == "verified" for lid in lids):
            raise ValueError("All cited prerequisites are already verified.")
        ref_clean = ",".join(lids)
    elif status in ("resolved", "superseded") and ref_clean:
        lids = [r.strip().upper() for r in ref_clean.split(",") if re.fullmatch(r"L[1-9]\d*", r.strip().upper())]
        for lid in lids:
            item = bank.get(out, lid)
            if item and item.get("status") == "verified":
                support_revs[lid] = evidence.revision(item)
    # Any non-referee colleague may resolve/supersede a question when backed by a verified Bank lemma.
    verified_settlement = status in ("resolved", "superseded") and bool(support_revs)
    authority = role in ("synthesizer", "teacher", "strategist") or actor == match.get("author") or verified_settlement
    if not authority:
        raise ValueError(
            "Only the Field Synthesizer, Attention Allocator, question author, or any colleague citing a verified Bank ID can set this disposition."
        )
    updated = dict(
        match,
        status=status,
        ref=ref_clean,
        reason=norm(reason),
        curated_by=actor,
        support_revisions=support_revs,
        updated=time.time(),
    )
    db.write(out, "questions/" + match["key"], updated)
    return updated


def open_queue(out, messages=None) -> list[dict]:
    """All currently open or reopened questions, ordered by priority then recency."""
    rows = sync(out, messages)
    active = [q for q in rows if q.get("status") in ("open", "reopened")]
    active.sort(key=lambda q: (-int(q.get("priority") or 0), q.get("created") or 0))
    return active


def wording(out, messages=None, first=(), limit=12) -> list[dict]:
    """Question texts for curation: the uncurated ones, then the rest of the queue. The ID alone settles nothing."""
    rows = sorted(open_queue(out, messages), key=lambda q: q["id"] not in first)
    return [dict(id=q["id"], question=str(q.get("question") or "")[:400], **({"track": q["track"]} if q.get("track") else {}))
            for q in rows[:limit]]


def curation_delta(out, cfg, messages=None, jobs=None) -> dict:
    """Symbiotic homeostasis: couple Field Divergence (D) with active Consumption (C) of STATE.md."""
    base = _field_base(out)
    account = db.read(base, "account")
    field = db.read(base, "field") or {}
    last_ts = last_read(account)
    prev_verified = set(account.get("verified_snapshot") or ())
    prev_refuted = set(account.get("refuted_snapshot") or ())
    absorbed_ids = set(_ID_TOKEN_RE.findall(_latest(account)))

    claims = bank.load(str(out))
    cur_verified = {c["id"] for c in claims if c.get("status") == "verified"}
    cur_refuted = {c["id"] for c in claims if c.get("status") == "refuted"}

    new_verified = sorted(cur_verified - prev_verified)
    new_refuted = sorted(cur_refuted - prev_refuted)
    lost_verified = sorted(prev_verified - cur_verified)

    queue = open_queue(out, messages)
    uncurated_questions = [q for q in queue if float(q.get("created") or 0) > last_ts and q.get("author") not in track_store.CURATORS]
    all_jobs = db.current_jobs(out, cfg) if jobs is None else jobs
    done_since = [
        j
        for j in all_jobs
        if j["kind"] == "investigation"
        and j["state"] == "done"
        and not j.get("declined")
        and not j["data"].get("opening_peer")
        and float(j.get("finished") or 0) > last_ts
    ]

    tracks = track_store.all_tracks(out)
    track_shifts = [t["id"] for t in tracks if float(t.get("updated") or 0) > last_ts]
    refuted_bridges = [
        t["id"]
        for t in tracks
        if t["id"] in track_shifts and t.get("bridge_status") == "refuted" and float(t.get("bridge_updated") or t.get("updated") or 0) > last_ts
    ]
    stale_flags = list(field.get("stale_flags") or [])

    # Divergence (D): unabsorbed informational mass missing from the shared compressed field.
    # Newly verified claims advance the field with diminishing marginal sensitivity on an unchanged plan:
    # breakthroughs (from either a missing step or a flanking Q# lead) amplify with C, while repeated
    # side-lemmas on a static plan saturate into linear `aside` mass instead of spamming wakes. Rewording the step does
    # not make them new: they fade from memory like its attempts, and only a step that really moved clears them.
    q_rows = db.rows(out, "questions")
    q_by_id = {str(q.get("id") or "").upper(): track_store.clean_tid(q.get("track")) for q in q_rows if q.get("track")}
    q_by_key = {str(q.get("key") or ""): track_store.clean_tid(q.get("track")) for q in q_rows if q.get("track")}
    tracks_by_id = {t["id"]: t for t in tracks}
    step_results: set[str] = set()
    claim_tracks: dict[str, set[str]] = {}
    remembered: dict[str, dict[str, float]] = {tid: {} for tid in tracks_by_id}
    now = time.time()
    for j in all_jobs:
        if j.get("state") == "withdrawn" or not j.get("banked"):
            continue
        j_steps = track_store.step_tracks(j)
        j_tracks = track_store._job_tracks(j, q_by_id, q_by_key) | j_steps
        finished = float(j.get("finished") or 0.0)
        for lid in j["banked"]:
            if j_steps:
                step_results.add(lid)
            if j_tracks:
                claim_tracks.setdefault(lid, set()).update(j_tracks)
            if lid in cur_verified and lid not in new_verified:
                for tid in j_tracks:
                    t_obj = tracks_by_id.get(tid)
                    if t_obj:
                        remembered[tid][lid] = max(remembered[tid].get(lid, 0.0), track_store.remembers(t_obj, finished, now))

    moving = 2.0 * len(track_shifts) + 3.0 * len(stale_flags)
    aside = 0.75 * len(done_since)
    seen_new_on_track: dict[str, float] = {tid: sum(lids.values()) for tid, lids in remembered.items()}
    for lid in new_verified:
        if lid in absorbed_ids:
            aside += 0.25
            continue
        if lid in step_results:
            moving += 2.0
            continue
        tids = sorted(claim_tracks.get(lid) or ())
        if not tids:
            # Unattached verified lemma: 1st wakes gently, further ones saturate linearly.
            n_seen = seen_new_on_track.get("", 0)
            seen_new_on_track[""] = n_seen + 1
            if n_seen == 0:
                moving += 1.0
            else:
                aside += 0.75
            continue
        min_seen = min(seen_new_on_track.get(tid, 0) for tid in tids)
        for tid in tids:
            seen_new_on_track[tid] = seen_new_on_track.get(tid, 0) + 1
        moving += max(0.0, 2.0 - min_seen)
        aside += 0.75 * min(1.0, max(0.0, min_seen - 1.0))
    for q in uncurated_questions:
        aside += 0.75 if q["id"] not in absorbed_ids else 0.25
    divergence = moving + aside

    # Consumption (C): how actively the organism is inhaling the current field.
    reads = int(field.get("reads_since_synthesis") or 0)
    consumption_factor = 1.0 + 0.5 * min(reads, 8)
    pressure = round(moving * consumption_factor + aside, 2)

    raw_thresh = ((cfg or {}).get("network") or {}).get("state_homeostasis_threshold", DEFAULT_HOMEOSTASIS_THRESHOLD)
    threshold = float(raw_thresh) if isinstance(raw_thresh, (int, float)) and raw_thresh > 0 else DEFAULT_HOMEOSTASIS_THRESHOLD

    urgent = bool(new_refuted or lost_verified or account.get("stale") or refuted_bridges)
    needs = urgent or (divergence > 0 and pressure >= threshold)
    return dict(
        urgent=urgent,
        needs_curation=needs,
        new_verified=new_verified,
        new_refuted=new_refuted,
        lost_verified=lost_verified,
        uncurated_questions=[q["id"] for q in uncurated_questions],
        completed_since=len(done_since),
        open_count=len(queue),
        track_shifts=track_shifts,
        refuted_bridges=refuted_bridges,
        stale_flags=len(stale_flags),
        reads_since_synthesis=reads,
        divergence=round(divergence, 2),
        consumption_factor=round(consumption_factor, 2),
        pressure=pressure,
        threshold=threshold,
    )


def process_telemetry(out, cfg, jobs=None) -> dict:
    """Zero-token structural process metrics fed to the Methodologist."""
    all_jobs = db.current_jobs(out, cfg) if jobs is None else jobs
    invs = [j for j in all_jobs if j["kind"] == "investigation" and j.get("started") and not j["data"].get("opening_peer")]
    done = [j for j in invs if j["state"] == "done" and not j.get("declined")]
    failed = [j for j in invs if j["state"] == "failed"]
    declined = [j for j in invs if j.get("declined")]
    by_actor = Counter(j.get("actor") for j in invs)
    claims = bank.load(str(out))
    verified = sum(1 for c in claims if c.get("status") == "verified")
    refuted = sum(1 for c in claims if c.get("status") == "refuted")
    proposed = sum(1 for c in claims if c.get("status") == "proposed")
    queue = all_questions(out)
    open_q = sum(1 for q in queue if q.get("status") in ("open", "reopened"))
    curated_q = sum(1 for q in queue if q.get("status") in CLOSED)
    failed_by_target = Counter(j.get("target") for j in failed)
    track_metrics = track_store.telemetry(out, cfg=cfg, jobs=all_jobs, questions=queue)
    field_delta = curation_delta(out, cfg, jobs=all_jobs)
    return dict(
        investigations_started=len(invs),
        investigations_done=len(done),
        investigations_failed=len(failed),
        samples_declined=len(declined),
        initiators=dict(by_actor),
        central_share=round(by_actor.get("strategist", 0) / max(1, len(invs)), 2),
        bank=dict(verified=verified, proposed=proposed, refuted=refuted),
        questions=dict(open=open_q, curated_closed=curated_q, total=len(queue)),
        repeated_failures={k: v for k, v in failed_by_target.items() if v >= 2},
        field_homeostasis=dict(
            divergence=field_delta["divergence"],
            reads_since_synthesis=field_delta["reads_since_synthesis"],
            pressure=field_delta["pressure"],
            threshold=field_delta["threshold"],
            stale_flags=field_delta["stale_flags"],
        ),
        **({"tracks": track_metrics} if track_metrics else {}),
    )

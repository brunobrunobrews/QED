"""Statements the work needs and nobody has proved yet, and what already rests on them.

Such a statement is an ordinary Bank entry that is not verified. Everything that waits for it points to that one
entry, so its pull adds up instead of being split over every question that asks for it in other words.

Layer 0 (store): pure on-disk state (zero model calls).
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
import time

from shared import lemma_bank as bank
from shared import subprojects as sp
from store import jobs as db
from store import tracks as track_store

CURATORS = ("synthesizer", "teacher", "strategist")


def theorem(out) -> str:
    return sp.read(Path(out, "problem.tex")).strip()


def is_open(entry) -> bool:
    return bool(entry) and entry.get("kind") == "assumption" and entry["status"] == "proposed"


def conditional(statement: str, given: list[dict], supposing: str = "") -> str:
    """The claim a Referee judges when a proof uses unproved statements: true whether or not they are.

    `supposing` is a track's target. It may be worded as a task, so it is supposed to be achieved.
    """
    said = (["Suppose that this has been achieved in full: " + supposing] if supposing else []) + [g["statement"] for g in given]
    return "Assume:\n" + "\n".join("- " + s for s in said) + "\n\nThen:\n" + statement


def record(out, actor: str, statement: str, *, why: str = "", track: str = "") -> dict:
    statement = str(statement or "").strip()
    if not statement:
        raise ValueError("assume needs statement: with every hypothesis, so that it can be proved or refuted on its own.")
    if track_store.norm(statement).casefold() == track_store.norm(theorem(out)).casefold():
        raise ValueError("That is the theorem itself.")
    if not track and actor != "detailed_verifier":
        raise ValueError("Which track needs it? Add --track T1.")
    entry = bank.add(str(out), actor, statement, 0, 0, 0, scope="general", kind="assumption")
    if entry["status"] == "verified":
        return dict(id=entry["id"], status="verified", note="Already proved. Use it as a prerequisite.")
    if entry["status"] == "refuted":
        raise ValueError(f"{entry['id']} says this and is refuted.")
    fresh = not entry.get("needed_by")
    entry = bank.annotate(str(out), entry["id"], kind="assumption", status="proposed",
                          needed_by=sorted({*(entry.get("needed_by") or ()), *filter(None, [track])}),
                          why=track_store.norm(why) or entry.get("why") or "")
    others = [dict(id=c["id"], statement=c["statement"]) for c in bank.load(str(out)) if is_open(c) and c["id"] != entry["id"]]
    return dict(id=entry["id"], status="assumed, not proved" if fresh else "already assumed", needed_by=entry["needed_by"],
                **({"also_assumed": others} if others else {}))


def withdraw(out, actor: str, role: str, lid: str, reason: str) -> dict:
    """Nothing needs it any more, or another entry says the same. Questions that waited for it open again."""
    entry = bank.get(str(out), str(lid or "").strip().upper())
    if not is_open(entry):
        raise ValueError("Name an assumed statement that is still open, such as L7.")
    if role not in CURATORS and actor != entry["author"]:
        raise ValueError("Only its author, the Field Synthesizer or the Attention Allocator can withdraw it.")
    if not str(reason or "").strip():
        raise ValueError("Say why on the next line.")
    bank.set_status(str(out), entry["id"], "archived", "withdrawn: " + track_store.norm(reason))
    return dict(id=entry["id"], status="withdrawn")


def drop(out, ids, reason: str) -> None:
    for lid in ids:
        if is_open(bank.get(str(out), lid)):
            bank.set_status(str(out), lid, "archived", reason)


def notice(out, lid: str, statements, track: str = "") -> list[dict]:
    """A Referee confirmed L, but its own wording rests on unproved general statements. Record them where all can see."""
    found = []
    for statement in statements:
        try:
            entry = bank.get(str(out), record(out, "detailed_verifier", statement, why=f"{lid} holds only if this does.", track=track)["id"])
        except ValueError:
            continue  # The theorem itself, or already refuted.
        if entry["id"] != lid and entry not in found:
            found.append(entry)
    if found:
        bank.annotate(str(out), lid, given=[e["id"] for e in found])
    return found


def whole_proofs(out, claims=None) -> list[dict]:
    """Checked proofs of the whole theorem, each with what it still needs: unproved statements, or a track's target.

    An unproved statement that a checked result derives from others is replaced by those. A proof that needs
    everything another one needs, and more, is left out. Which of the rest is closest is a judgement, not a count.
    """
    claims = bank.load(str(out)) if claims is None else claims
    by_id = {c["id"]: c for c in claims}
    targets = {t["target"]: t["id"] for t in track_store.all_tracks(out) if t.get("phase") in ("probe", "deepen")}
    stands = lambda c: c["status"] == "verified" and all(
        is_open(by_id.get(g)) or by_id.get(g, {}).get("status") == "verified" for g in c.get("given") or ())

    def needs(given, above=frozenset()):
        found = set()
        for lid in given:
            if by_id[lid]["status"] == "verified":
                continue
            routes = [needs(c["given"], above | {lid}) for c in claims
                      if c.get("gives") == lid and stands(c) and not (above | {lid}) & set(c["given"])]
            found |= min(routes, key=len, default={lid})
        return found

    rows = []
    for c in claims:
        if c.get("whole") and stands(c) and (not c.get("supposing") or c["supposing"] in targets):
            rows.append(dict(id=c["id"], uses=list(c.get("depends") or ()), given=list(c.get("given") or ()),
                             needs=needs(c.get("given") or ()) | ({targets[c["supposing"]]} if c.get("supposing") else set())))
    kept = [r for n, r in enumerate(rows) if not any(q["needs"] < r["needs"] or q["needs"] == r["needs"] and m > n for m, q in enumerate(rows))]
    return [dict(r, needs=sorted(r["needs"])) for r in sorted(kept, key=lambda r: len(r["needs"]))]


def open_ones(out) -> list[dict]:
    """Each assumed statement, with the live tracks, questions and checked results that rest on it."""
    claims = bank.load(str(out))
    needed = [c for c in claims if is_open(c)]
    if not needed:
        return []
    live = {t["id"]: t for t in track_store.all_tracks(out) if t.get("phase") in ("probe", "deepen")}
    questions = db.rows(out, "questions")
    whole = whole_proofs(out, claims)
    rows = []
    for c in needed:
        lid = c["id"]
        names = re.compile(rf"\b{lid}\b")
        asked = [q for q in questions if (q["status"] == "blocked" and names.search(q.get("ref") or ""))
                 or (q["status"] in ("open", "reopened") and lid in (q.get("depends") or ()))]
        results = [r["id"] for r in claims if r["status"] == "verified" and lid in (r.get("given") or ())]
        on = {*(c.get("needed_by") or ()), *(q.get("track") for q in asked),
              *(t["id"] for t in live.values() if names.search(" ".join(str(t.get(k) or "") for k in ("plan", "bridge", "target"))))}
        rows.append(dict(id=lid, statement=c["statement"], last_attempt=c.get("note") or "" if c.get("tried") else "", why=c.get("why") or "", tracks=sorted(on & set(live)),
                         questions=[q["id"] for q in asked], results=results,
                         completes=[w["id"] for w in whole if w["needs"] == [lid]],
                         in_whole=[w["id"] for w in whole if lid in w["needs"]]))
    return rows


def unused(out, since: float, claims=None, proofs=None) -> list[dict]:
    """Results verified after `since` that no whole proof uses yet."""
    claims = bank.load(str(out)) if claims is None else claims
    used = {lid for p in (whole_proofs(out, claims) if proofs is None else proofs) for lid in p["uses"]}

    def when(c):
        at = (c.get("independent") or {}).get("at")
        return at or (datetime.strptime(c["ts"], "%Y-%m-%d %H:%M:%S").timestamp() if c.get("ts") else 0.0)

    return [c for c in claims if c["status"] == "verified" and c.get("kind") != "failed_approach" and not c.get("whole")
            and c["id"] not in used and when(c) > since]


def keep_draft(out, proof: str, given, depends, verdict: str, reason: str) -> None:
    """Keep every attempt at the whole proof, also a rejected one, and refresh WHOLE_PROOF.md beside STATE.md."""
    db.write(out, "whole-proofs/" + db.key(proof, sorted(given)), dict(
        proof=proof, given=sorted(given), depends=list(depends), verdict=verdict, reason=reason, at=time.time()))
    publish_draft(out)


def publish_draft(out) -> None:
    Path(db.folder(out), "WHOLE_PROOF.md").write_text(drafts_markdown(out) + "\n", "utf8")


def drafts_markdown(out) -> str:
    """The latest accepted text of each whole proof that still stands, and the last attempt if a Referee rejected it."""
    drafts = sorted(db.rows(out, "whole-proofs"), key=lambda d: d["at"])
    standing = {tuple(sorted(p["given"])): p["needs"] for p in whole_proofs(out)}
    accepted = {tuple(d["given"]): d for d in drafts if d["verdict"] == "VERIFIED" and tuple(d["given"]) in standing}
    by_id = {c["id"]: c for c in bank.load(str(out))}
    cases = {tuple(sorted(c.get("given") or ())): c["cases"] for c in by_id.values() if c.get("cases") and c["status"] == "verified"}

    def case(lid):
        c = by_id[lid]
        text = (c.get("independent") or {}).get("evidence") if c["status"] == "verified" else f"{c['note']}\n\n{c['tried']}" if c.get("tried") else ""
        return f"### {lid}, {'proved' if c['status'] == 'verified' else 'open'}\n{c['statement']}\n\n{text}".strip()

    parts = ["\n\n".join([f"## Accepted, still needs {', '.join(standing[k]) or 'nothing'}\nUses {', '.join(d['depends']) or 'no lemmas'}.\n\n{d['proof']}",
                          *map(case, cases.get(k, k))]) for k, d in accepted.items()]
    if drafts and drafts[-1]["verdict"] != "VERIFIED":
        last = drafts[-1]
        parts.append(f"## Last attempt, not accepted\nIt assumed {', '.join(last['given'])}.\nThe Referee's reason: {last['reason']}\n\n{last['proof']}")
    return "\n\n".join(["# The whole proof so far", *parts]) if parts else ""


def render_markdown(out) -> str:
    """What still stands between the work and the theorem, for STATE.md. Read off the checked results, not from anyone's summary."""
    claims = bank.load(str(out))
    by_id = {c["id"]: c for c in claims}
    lines = []
    for p in whole_proofs(out, claims):
        rest = "; ".join(f"{n} ({by_id[n]['statement']})" if n in by_id else f"the target of {n}" for n in p["needs"])
        lines.append(f"- {p['id']} proves the theorem once this is proved: {rest}" if rest else
                     f"- {p['id']} proves the theorem, and everything it assumed is now verified. Send the complete proof to `submit`.")
    return "## What still stands between us and the theorem\nChecked by blind Referees.\n" + "\n".join(lines) if lines else ""


def digest(out) -> list[dict]:
    """The same for a colleague's briefing, without empty fields."""
    return [{k: v for k, v in row.items() if v} for row in open_ones(out)]

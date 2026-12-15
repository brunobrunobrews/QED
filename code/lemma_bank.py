#!/usr/bin/env python3
"""Lemma bank: intermediate results worth reusing across proof attempts.

Design goals (see FORK_NOTES.md):

- **Strategy continuity.** A strategy retains its work across attempts and
  branches. Mapped routes share verified results only from the independent
  judge reports admitted at the start of their next plan.
- **Only what is new.** Each role has a notification cursor per strategy.
- **Only verified lemmas count as facts.** A lemma starts ``proposed``; the
  full-effort detailed verifier of the proof that contains it judges it
  (``Lemma L3: VERIFIED|REFUTED``). Proposed lemmas that keep appearing in
  failed proofs are archived ("evaporation").

Storage in ``<output_dir>/lemmas/``: ``lemmas.json`` (source of truth),
``LEMMAS.md`` (human view), ``cursors.json``, ``stats.json``.

Proofs cite a bank lemma as ``[[bank:L3]]``.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from datetime import datetime

import attempt_store
import strategies
from locks import FileLock, read_json, replace_file

CITE = re.compile(r"\[\[bank:(L\d+)\]\]")
# Tolerates markdown decoration: "Lemma **L3**: VERIFIED", "Lemma [[bank:L3]]: `REFUTED`".
JUDGMENT = re.compile(r"^[ \t#*`-]*lemma[ \t*`\[]*(?:bank:)?(L\d+)[ \t*`\]]*:[ \t*`]*(VERIFIED|REFUTED)\b", re.I | re.M)
SCOPES = ("general", "strategy")
HIDDEN = ("archived", "refuted")
# What an entry records. Everything is cited the same way ([[bank:L3]]).
KINDS = ("lemma", "partial", "counterexample", "failed_approach")
KIND_LABEL = {"lemma": "lemma", "partial": "partial result", "counterexample": "counterexample",
              "failed_approach": "failed approach"}


def bank_dir(output_dir: str) -> str:
    return os.path.join(output_dir, "lemmas")


def _path(output_dir: str, name: str) -> str:
    return os.path.join(bank_dir(output_dir), name)


def _read_json(path: str, default):
    try:
        return read_json(path)
    except (OSError, ValueError):
        return default


def _write_json(path: str, data) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    replace_file(tmp, path)


def load(output_dir: str, *, assignments: dict | None = None) -> list[dict]:
    lemmas = _read_json(_path(output_dir, "lemmas.json"), [])
    for lem in lemmas:   # entries written before kinds / dependencies / rounds existed
        lem.setdefault("kind", "lemma")
        lem.setdefault("depends", [])
        lem.setdefault("round", 0)
        # Legacy banks have only an attempt number. Never infer a strategy
        # from the branch's current head, which can change during steering.
        source = lem["source"]
        if not source.get("strategy"):
            if assignments is None:
                assignments = strategies.assignments(output_dir)
            sid = assignments.get(str(source["attempt"]))
            if sid:
                source["strategy"] = sid
    return lemmas


# --- run-wide settings and rounds (written by the orchestrator) -------------

def configure(output_dir: str, **settings) -> None:
    cur = _read_json(_path(output_dir, "settings.json"), {})
    cur.update(settings)
    _write_json(_path(output_dir, "settings.json"), cur)


def settings(output_dir: str) -> dict:
    return _read_json(_path(output_dir, "settings.json"), {})


def current_round(output_dir: str) -> int:
    return _read_json(_path(output_dir, "stats.json"), {}).get("round", 0)


def bump_round(output_dir: str) -> int:
    """Legacy round counter for attempts outside a mapped portfolio."""
    with _lock(output_dir):
        stats = _read_json(_path(output_dir, "stats.json"), {"proofs": [], "citing": []})
        stats["round"] = stats.get("round", 0) + 1
        _write_json(_path(output_dir, "stats.json"), stats)
    return stats["round"]


def _lock(output_dir: str) -> FileLock:
    os.makedirs(bank_dir(output_dir), exist_ok=True)
    return FileLock(_path(output_dir, ".lock"))


def _save(output_dir: str, lemmas: list[dict]) -> None:
    _write_json(_path(output_dir, "lemmas.json"), lemmas)
    _render(output_dir, lemmas)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip().lower()


def proof_tag(attempt: int, revision: int, proof: int) -> str:
    return f"a{attempt}r{revision}p{proof}"


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------

def add(output_dir: str, author: str, statement: str, attempt: int, revision: int,
        proof: int, step: str = "", scope: str = "strategy",
        max_per_call: int | None = None, kind: str = "lemma", depends=None,
        status: str = "proposed") -> dict:
    """Add an entry (proposed unless told otherwise); returns it (the existing
    one if duplicate). ``depends``: bank ids it relies on; if one of them is
    refuted, this entry is demoted to proposed."""
    kind = kind if kind in KINDS else "lemma"
    depends = [d.strip().upper() for d in (depends or []) if d and d.strip()]
    statement = (statement or "").strip()
    if not statement:
        raise ValueError("empty statement")
    scope = scope if scope in SCOPES else "strategy"
    tag = proof_tag(attempt, revision, proof)
    with _lock(output_dir):
        routes, peers = strategies.bank_context(output_dir, attempt)
        sid = routes.get(str(attempt))
        lemmas = load(output_dir, assignments=routes)
        # Independently discovered private results need their own provenance.
        for lem in _visible_entries(output_dir, lemmas, attempt, sid, peers if routes else None):
            if _norm(lem["statement"]) == _norm(statement):
                return lem
        mine = [l for l in lemmas if l["author"] == author and l["source"]["tag"] == tag
                and l.get("kind") != "failed_approach"]
        if max_per_call is not None and len(mine) >= max_per_call:
            raise ValueError(f"limit reached: at most {max_per_call} lemmas per call "
                             f"(already added {', '.join(l['id'] for l in mine)})")
        # Ids are never reused, even after pruning (board messages refer to them).
        stats = _read_json(_path(output_dir, "stats.json"), {"proofs": [], "citing": []})
        next_id = max([stats.get("max_id", 0)] + [int(l["id"][1:]) for l in lemmas]) + 1
        stats["max_id"] = next_id
        _write_json(_path(output_dir, "stats.json"), stats)
        entry = {
            "id": f"L{next_id}",
            "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "author": author,
            "statement": statement,
            "status": status,
            "scope": scope,
            "kind": kind,
            "depends": depends,
            "round": stats.get("round", 0),
            "source": {"attempt": attempt, "strategy": sid, "revision": revision, "proof": proof,
                       "tag": tag, "step": step},
            "used_in_passing": [],
            "used_in_failing": [],
            "note": "",
        }
        lemmas.append(entry)
        _save(output_dir, lemmas)
    return entry


def prune_missing(output_dir: str) -> list[str]:
    """Drop lemmas whose source proof directory no longer exists (after a
    manual "Resume From..." deleted it) and usage tags of deleted proofs."""
    def exists(tag: str) -> bool:
        m = re.fullmatch(r"a(\d+)r(\d+)p(\d+)", tag)
        return bool(m) and os.path.isdir(os.path.join(attempt_store.attempt_dir(output_dir, m.group(1)),
            f"revision_{m.group(2)}", f"proof_{m.group(3)}"))
    if not os.path.isdir(bank_dir(output_dir)):
        return []
    with _lock(output_dir):
        lemmas = load(output_dir)
        keep = [l for l in lemmas if exists(l["source"]["tag"])]
        for l in keep:
            l["used_in_passing"] = [t for t in l["used_in_passing"] if exists(t)]
            l["used_in_failing"] = [t for t in l["used_in_failing"] if exists(t)]
        stats = _read_json(_path(output_dir, "stats.json"), {"proofs": [], "citing": []})
        stats["proofs"] = [t for t in stats["proofs"] if exists(t)]
        stats["citing"] = [t for t in stats["citing"] if exists(t)]
        _write_json(_path(output_dir, "stats.json"), stats)
        _save(output_dir, keep)
    return [l["id"] for l in lemmas if l not in keep]


def _demote_dependents(lemmas, lemma_id):
    bad, changed = {lemma_id}, True
    while changed:
        changed = False
        for lem in lemmas:
            if lem["id"] not in bad and set(lem.get("depends", [])) & bad:
                bad.add(lem["id"])
                changed = True
                if lem["status"] == "verified":
                    lem["status"] = "proposed"
                    lem["note"] = f"suspect: depends on refuted {lemma_id}"


def set_status(output_dir: str, lemma_id: str, status: str, note: str = "") -> None:
    with _lock(output_dir):
        lemmas = load(output_dir)
        for lem in lemmas:
            if lem["id"] == lemma_id:
                lem["status"] = status
                if note:
                    lem["note"] = note
        if status == "refuted":
            _demote_dependents(lemmas, lemma_id)
        _save(output_dir, lemmas)


def apply_judgments(output_dir: str, report: str, tag: str) -> dict[str, str]:
    """Read ``Lemma L3: VERIFIED|REFUTED`` lines from a verification report and
    update lemmas that came from proof ``tag``. Returns {id: new status}."""
    # A rejected cheap screen is copied into detailed_verification.md for
    # the regulator. It is never a source of independent lemma judgments.
    if (report or "").lstrip().startswith(("> **Screening pass**", "> **Rejected by Confirmation Pass")):
        return {}
    found = {}
    for match in JUDGMENT.finditer(report or ""):
        found.setdefault(match[1].upper(), set()).add(match[2].upper())
    if not found:
        return {}
    changed = {}
    with _lock(output_dir):
        lemmas = load(output_dir)
        eligible = [l for l in lemmas if l["source"]["tag"] == tag and l["status"] == "proposed"]
        for lem in eligible:
            if found.get(lem["id"]) == {"REFUTED"}:
                lem.update(status="refuted", note=f"judged by the detailed verifier of {tag}")
                _demote_dependents(lemmas, lem["id"])
                changed[lem["id"]] = "refuted"
        # Resolve in dependency order. Conflicts, cycles and missing claims
        # stay open even if the report asserts the consumer is verified.
        verified = {l["id"] for l in lemmas if l["status"] == "verified"}
        while True:
            ready = [l for l in eligible if l["status"] == "proposed" and
                     found.get(l["id"]) == {"VERIFIED"} and verified.issuperset(l["depends"])]
            if not ready:
                break
            for lem in ready:
                lem.update(status="verified", note=f"judged by the detailed verifier of {tag}")
                verified.add(lem["id"])
                changed[lem["id"]] = "verified"
        if changed:
            _save(output_dir, lemmas)
    return changed


def independent_result(out, candidate, verdict, reason, evidence, dependencies):
    """Commit against the exact proposal and dependency snapshot reviewed."""
    if verdict not in ("VERIFIED", "REFUTED") or not evidence.strip() or not reason.strip():
        return False
    with _lock(out):
        entries = load(out)
        by_id = {l["id"]: l for l in entries}
        entry = by_id.get(candidate["id"])
        if (not entry or entry["status"] != "proposed" or any(
                candidate.get(k) != entry.get(k) for k in ("source", "statement", "depends"))):
            return False
        if any(by_id.get(dep, {}).get("status") != "verified"
               or by_id[dep]["statement"] != dependencies.get(dep) for dep in entry["depends"]):
            return False
        entry.update(status=verdict.lower(), note="Independent lemma verification: " + reason,
                     independent={"evidence": evidence, "reason": reason, "dependencies": dependencies})
        if verdict == "REFUTED":
            _demote_dependents(entries, entry["id"])
        _save(out, entries)
    return True


def cited_ids(text: str) -> list[str]:
    out = []
    for lid in CITE.findall(text or ""):
        if lid not in out:
            out.append(lid)
    return out


def record_outcome(output_dir: str, proof_text: str, tag: str, passed: bool,
                   archive_after_failures: int = 2) -> list[str]:
    """Note which bank lemmas a finished proof cited, update usage stats and
    archive proposed lemmas cited by too many failed proofs. Idempotent per
    tag. Returns the ids archived now."""
    cited = set(cited_ids(proof_text))
    archived = []
    with _lock(output_dir):
        lemmas = load(output_dir)
        for lem in lemmas:
            if lem["id"] not in cited:
                continue
            key = "used_in_passing" if passed else "used_in_failing"
            if tag not in lem[key]:
                lem[key].append(tag)
            if (lem["status"] == "proposed" and not lem["used_in_passing"]
                    and len(lem["used_in_failing"]) >= archive_after_failures):
                lem["status"] = "archived"
                lem["note"] = f"cited by {len(lem['used_in_failing'])} failed proofs"
                archived.append(lem["id"])
        stats = _read_json(_path(output_dir, "stats.json"), {"proofs": [], "citing": []})
        if tag not in stats["proofs"]:
            stats["proofs"].append(tag)
        if cited and tag not in stats["citing"]:
            stats["citing"].append(tag)
        _write_json(_path(output_dir, "stats.json"), stats)
        _save(output_dir, lemmas)
    return archived


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------

def visible(lemmas: list[dict], attempt: int, hide_on_rewrite: bool = True,
            round_now: int | None = None, cross_after: int | None = None,
            *, strategy_id: str | None = None, reviewed: set[int] | None = None) -> list[dict]:
    """Filter by strategy, falling back to the attempt for unassigned work."""
    out = []
    for lem in lemmas:
        if lem["status"] in HIDDEN:
            continue
        source = lem["source"]
        same_strategy = (source["strategy"] == strategy_id if strategy_id and source.get("strategy")
                         else source["attempt"] == attempt)
        if reviewed is not None:
            # No early leaks through general labels or failure summaries.
            if same_strategy or (lem["status"] == "verified" and source["attempt"] in reviewed):
                out.append(lem)
            continue
        shared = (lem["status"] == "verified" and lem["scope"] == "general") or \
            lem.get("kind") == "failed_approach"
        matured = (cross_after is not None and round_now is not None and lem["status"] == "verified"
                   and round_now - lem.get("round", 0) >= cross_after)
        if hide_on_rewrite and not same_strategy and not shared and not matured:
            continue
        out.append(lem)
    return out


def _visible_entries(output_dir, lemmas, attempt, sid, peers, hide_on_rewrite=None):
    st = settings(output_dir)
    hide = st.get("hide_on_rewrite", True) if hide_on_rewrite is None else hide_on_rewrite
    if peers is not None and not st.get("exchange", st.get("cross_after", 2) is not None):
        peers = set()
    return visible(lemmas, attempt, hide, current_round(output_dir), st.get("cross_after"),
                   strategy_id=sid, reviewed=peers)


def _view(output_dir, attempt, hide_on_rewrite=None):
    routes, peers = strategies.bank_context(output_dir, attempt)
    sid = routes.get(str(attempt))
    lemmas = load(output_dir, assignments=routes)
    return sid, _visible_entries(output_dir, lemmas, attempt, sid, peers if routes else None, hide_on_rewrite)


def visible_for(output_dir: str, attempt: int, hide_on_rewrite: bool | None = None) -> list[dict]:
    return _view(output_dir, attempt, hide_on_rewrite)[1]


def get(output_dir: str, lemma_id: str) -> dict | None:
    return next((l for l in load(output_dir) if l["id"] == lemma_id), None)


_STOPWORDS = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "into", "have", "has",
    "are", "was", "were", "can", "could", "will", "would", "not", "but", "all",
    "any", "each", "every", "some", "there", "where", "when", "then", "than",
    "let", "show", "prove", "proof", "using", "about", "what", "which", "does",
})


def _math_tokens(text: str) -> list[str]:
    """Tokenize natural-language words + LaTeX commands/identifiers for bank search."""
    s = (text or "").lower()
    cmds = re.findall(r"\\[a-z]+", s)
    words = [w for w in re.findall(r"[a-z0-9_]+", s) if len(w) > 2 and w not in _STOPWORDS]
    return cmds + words


def search(output_dir: str, query: str, attempt: int, hide_on_rewrite: bool | None = None,
           limit: int = 8) -> list[dict]:
    """Deterministic BM25 + LaTeX-token search over visible lemma bank entries (0 tokens)."""
    entries = visible_for(output_dir, attempt, hide_on_rewrite)
    if not entries:
        return []
    q_tokens = _math_tokens(query)
    if not q_tokens:
        return sorted(entries, key=lambda l: (l["status"] == "verified", int(l["id"][1:])), reverse=True)[:limit]

    docs = [
        _math_tokens(l.get("statement", "") + " " + KIND_LABEL.get(l.get("kind"), "") + " " + l.get("note", ""))
        for l in entries
    ]
    n_docs = len(docs)
    avg_dl = max(1.0, sum(len(d) for d in docs) / n_docs)
    df: dict[str, int] = {}
    for d in docs:
        for tok in set(d):
            df[tok] = df.get(tok, 0) + 1

    k1, b = 1.2, 0.75
    scored: list[tuple[float, bool, int, dict]] = []
    for lem, d in zip(entries, docs):
        dl = len(d)
        if not dl:
            continue
        tf: dict[str, int] = {}
        for tok in d:
            tf[tok] = tf.get(tok, 0) + 1
        score = 0.0
        for qt in set(q_tokens):
            f = tf.get(qt, 0)
            if not f:
                if len(qt) >= 5 and any(qt[:5] in tok for tok in tf):
                    f = 0.5
                else:
                    continue
            idf = math.log(1.0 + (n_docs - df.get(qt, 0) + 0.5) / (df.get(qt, 0) + 0.5))
            score += idf * (f * (k1 + 1.0)) / (f + k1 * (1.0 - b + b * dl / avg_dl))
        if score > 0:
            if lem.get("status") == "verified":
                score *= 1.25
            elif lem.get("kind") in ("counterexample", "failed_approach"):
                score *= 1.15
            scored.append((score, lem.get("status") == "verified", int(lem["id"][1:]), lem))
    scored.sort(key=lambda t: (t[0], t[1], t[2]), reverse=True)
    return [lem for _, _, _, lem in scored[:limit]]


def _notices(output_dir, handle, attempt, sid, entries, mark, limit=None):
    """Caller holds the bank lock. A branch-only cursor cannot say which
    strategy saw an entry, so leave old cursors intact and start fresh."""
    role = re.sub(r"@b[0-9]+$", "", handle)
    key = f"{role}@{sid or f'attempt-{attempt}'}"
    path = _path(output_dir, "cursors.json")
    cursors = _read_json(path, {})
    seen = set(cursors.get(key, []))
    # Delayed results may have lower IDs than entries already shown.
    new = [l for l in entries if l["id"] not in seen][:limit]
    if mark and new:
        seen.update(l["id"] for l in new)
        cursors[key] = sorted(seen)
        _write_json(path, cursors)
    return new


def new_for(output_dir: str, handle: str, attempt: int, hide_on_rewrite: bool | None = None,
            mark: bool = True) -> list[dict]:
    """Visible entries not yet shown to this role on this strategy."""
    with _lock(output_dir):
        sid, entries = _view(output_dir, attempt, hide_on_rewrite)
        return _notices(output_dir, handle, attempt, sid, entries, mark)


def source_file(output_dir: str, lem: dict) -> str:
    s = lem["source"]
    return os.path.join(attempt_store.attempt_dir(output_dir, s['attempt']),
                        f"revision_{s['revision']}", f"proof_{s['proof']}", "proof.md")


def _line(lem: dict) -> str:
    kind = KIND_LABEL.get(lem.get("kind", "lemma"), "lemma")
    deps = f", uses {', '.join(lem['depends'])}" if lem.get("depends") else ""
    origin = lem["source"].get("strategy") or lem["source"]["tag"]
    return f"- **{lem['id']}** ({kind}, {lem['status']}, {lem['scope']}, {origin}{deps}): {lem['statement']}"


# ---------------------------------------------------------------------------
# Deterministic Python bank query (0 tokens, <2ms)
# ---------------------------------------------------------------------------

def ask(output_dir: str, question: str, attempt: int, k: int = 5) -> str:
    """Return the top-k visible bank entries matching *question* using BM25 + LaTeX search."""
    entries = visible_for(output_dir, attempt)
    if not entries:
        return "(the bank has no entries visible to you)"
    hits = search(output_dir, question, attempt, limit=k)
    if not hits:
        return "nothing relevant"
    return "\n".join(_line(l) for l in hits)


# ---------------------------------------------------------------------------
# Prompt sections (each is empty when there is nothing to say)
# ---------------------------------------------------------------------------

def _cli(output_dir: str) -> str:
    py = sys.executable.replace("\\", "/")
    script = os.path.abspath(__file__).replace("\\", "/")
    return f'"{py}" "{script}" --dir "{os.path.abspath(output_dir).replace(chr(92), "/")}"'


def prover_section(output_dir: str, handle: str, attempt: int, revision: int, proof: int,
                   can_search: bool = True, can_add: bool = True, max_adds: int = 2,
                   hide_on_rewrite: bool | None = None) -> str:
    """Bank instructions for a planning/proving agent. Empty bank and no adding
    rights → empty string (zero tokens)."""
    lemmas = []
    if can_search:
        with _lock(output_dir):
            sid, lemmas = _view(output_dir, attempt, hide_on_rewrite)
            bank_md = _write_view(output_dir, attempt, lemmas)
            new = _notices(output_dir, handle, attempt, sid, lemmas, True, limit=10)
    if not lemmas and not can_add:
        return ""
    cli = _cli(output_dir)
    parts = ["## Lemma bank (optional)"]
    if lemmas and can_search:
        n_ver = sum(l["status"] == "verified" for l in lemmas)
        parts += [
            f"A bank of results from earlier work in this run is available: {n_ver} verified, "
            f"{len(lemmas) - n_ver} proposed. It is an optional tool, not a hint. Most attempts "
            "do not need it; do not build your plan around it. Consult it only when a specific "
            f"step needs a result it might hold by reading `{bank_md}` with your file-read tool "
            "(no shell required).",
            "Entries are lemmas, partial results, "
            "counterexamples to sublemmas, and records of failed approaches (check these before "
            "betting on an idea).",
            "Cite a bank lemma as `[[bank:L3]]`. Only **verified** lemmas may be cited as "
            "established; a **proposed** lemma is an idea: if you use it, prove it in full.",
        ]
        if new:
            parts += ["", "New to this strategy since your last call:"] + [_line(l) for l in new]
    if can_add:
        parts += [
            "",
            f"If you prove an intermediate result of independent interest (useful beyond this "
            f"proof), you may add it (if shell tools are available), at most {max_adds} per call. "
            "Its exact statement and full proof must be in your output file; a verifier will judge it.",
            "```bash",
            f"{cli} add --from {handle} --attempt {attempt} --revision {revision} --proof {proof} "
            f"--max {max_adds} --step STEP_ID --scope <general|strategy> "
            f"--kind <lemma|partial|counterexample> [--depends L2,L5] <<'EOF'",
            "<exact statement>",
            "EOF",
            "```",
            "`partial`: a weaker or special-case version of what a step needs. `counterexample`: "
            "an explicit object showing that a proposed sublemma (name it) is false. `--depends`: "
            "bank entries your result relies on.",
            "`general`: true independently of this proof strategy (e.g. a standard fact about "
            "planar graphs). `strategy`: only useful within this approach.",
        ]
    return "\n".join(parts)


def lookup(output_dir: str, attempt: int | None = None) -> dict[str, dict]:
    """Omit the attempt only for a run-wide audit."""
    entries = load(output_dir) if attempt is None else visible_for(output_dir, attempt)
    return {l["id"]: l for l in entries}


def cited_section(output_dir: str, text: str, audience: str = "prover",
                  *, attempt: int | None = None) -> str:
    """Statements of the bank lemmas cited in ``text``.

    ``audience="verifier"`` adds how to treat them: verified lemmas are
    established (their earlier verification is referenced), others are not.
    """
    ids = cited_ids(text)
    if not ids:
        return ""
    available = lookup(output_dir, attempt)
    lems = [available[i] for i in ids if i in available]
    rows = [f"[[bank:{i}]] is unavailable. Require a self-contained proof."
            for i in ids if i not in available]
    if audience == "verifier":
        for l in lems:
            if l["status"] == "verified":
                rows.append(f"{_line(l)}\n  Verified earlier ({l['note']}); accept it as "
                            "established if the proof uses exactly this statement.")
            else:
                rows.append(f"{_line(l)}\n  NOT verified: a step that only cites it is "
                            "unproven unless the proof proves it in full.")
        return "## Bank lemmas cited by this proof\n" + "\n".join(rows)
    return ("## Bank lemmas the architect relies on\n"
            "Use exactly these statements; cite them as written.\n"
            + "\n".join(rows + [_line(l) for l in lems]))


def judgment_section(output_dir: str, tag: str) -> str:
    """Ask the detailed verifier to judge the lemmas proposed in this proof."""
    lems = [l for l in load(output_dir) if l["source"]["tag"] == tag and l["status"] == "proposed"]
    if not lems:
        return ""
    return ("## Lemmas proposed for the bank from this proof\n"
            "These intermediate results were proposed for reuse. Judge each one on the proof "
            "given for it in this proof file, independently of your overall verdict, with one "
            "line each, exactly:\n`Lemma L3: VERIFIED` or `Lemma L3: REFUTED`\n"
            + "\n".join(f"{_line(l)} (step {l['source']['step'] or '?'})" for l in lems))


def _markdown(output_dir: str, lemmas: list[dict]) -> str:
    stats = _read_json(_path(output_dir, "stats.json"), {"proofs": [], "citing": []})
    n, c = len(stats["proofs"]), len(stats["citing"])
    by = {s: sum(l["status"] == s for l in lemmas) for s in ("proposed", "verified", "refuted", "archived")}
    lines = ["# Lemma Bank", "",
             f"{len(lemmas)} lemmas: " + ", ".join(f"{v} {k}" for k, v in by.items()) + ".",
             f"Bank usage: {c} of {n} finished proofs cited it"
             + (" (a high rate may mean agents are anchoring on the bank)." if n >= 3 and c / n > 0.8 else "."),
             ""]
    for l in lemmas:
        s = l["source"]
        lines += [f"## {l['id']} · {KIND_LABEL.get(l.get('kind', 'lemma'), 'lemma')} · {l['status']} · {l['scope']}"
                  + (f" · uses {', '.join(l['depends'])}" if l.get("depends") else ""),
                  f"From @{l['author']}, {s.get('strategy') or 'unassigned'}, {s['tag']} step {s['step'] or '?'}. "
                  f"Passing proofs: {len(l['used_in_passing'])}, failing: {len(l['used_in_failing'])}."
                  + (f" {l['note']}." if l["note"] else ""),
                  "", l["statement"], ""]
    return "\n".join(lines)


def _render(output_dir: str, lemmas: list[dict]) -> None:
    with open(_path(output_dir, "LEMMAS.md"), "w", encoding="utf-8") as f:
        f.write(_markdown(output_dir, lemmas))


def _write_view(output_dir: str, attempt: int, entries: list[dict]) -> str:
    """Publish a complete snapshot under the bank lock for file-only agents."""
    path = _path(output_dir, f"views/attempt_{attempt}.md")
    if not entries and not os.path.exists(path):
        return ""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        f.write(_markdown(output_dir, entries))
    replace_file(path + ".tmp", path)
    return os.path.abspath(path).replace("\\", "/") if entries else ""


def agent_view(output_dir: str, attempt: int) -> str:
    with _lock(output_dir):
        return _write_view(output_dir, attempt, visible_for(output_dir, attempt))


# ---------------------------------------------------------------------------
# CLI (used by agents from Bash)
# ---------------------------------------------------------------------------

def _main(argv=None) -> int:
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="QED lemma bank")
    ap.add_argument("--dir", required=True)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("--from", dest="author", required=True)
    for k in ("attempt", "revision", "proof"):
        a.add_argument(f"--{k}", type=int, required=True)
    a.add_argument("--step", default="")
    a.add_argument("--scope", default="strategy", choices=SCOPES)
    a.add_argument("--max", type=int)
    a.add_argument("--kind", default="lemma", choices=[k for k in KINDS if k != "failed_approach"])
    a.add_argument("--depends", default="")
    a.add_argument("statement", nargs="*")
    q = sub.add_parser("ask")
    q.add_argument("--attempt", type=int, required=True)
    q.add_argument("question", nargs="*")
    s = sub.add_parser("search")
    s.add_argument("--attempt", type=int, required=True)
    s.add_argument("query", nargs="*")
    sh = sub.add_parser("show")
    sh.add_argument("id")
    for command in (sh, sub.add_parser("list")):
        command.add_argument("--attempt", type=int, help="Restrict to results visible to this attempt")
    args = ap.parse_args(argv)

    if args.cmd == "add":
        text = " ".join(args.statement) if args.statement else sys.stdin.read()
        try:
            lem = add(args.dir, args.author, text, args.attempt, args.revision, args.proof,
                      args.step, args.scope, args.max, kind=args.kind,
                      depends=args.depends.split(","))
        except ValueError as exc:
            print(f"not added: {exc}", file=sys.stderr)
            return 2
        print(f"{lem['id']} ({lem['status']}): {lem['statement']}")
        return 0
    if args.cmd == "ask":
        print(ask(args.dir, " ".join(args.question), args.attempt))
        return 0
    if args.cmd == "search":
        hits = search(args.dir, " ".join(args.query), args.attempt)
        print("\n".join(_line(l) for l in hits) or "(no matching lemmas)")
        return 0
    if args.cmd == "show":
        lem = lookup(args.dir, args.attempt).get(args.id.upper())
        if not lem:
            print("no such lemma")
            return 1
        print(_line(lem))
        src = lem["source"]
        print(f"Address: qed:bank/{lem['id']}; source: qed:a{src['attempt']}/r{src['revision']}/p{src['proof']}"
              f"/proof.md#{src['step'] or '?'} (by @{lem['author']})")
        print(f"Proof: step {src['step'] or '?'} of {source_file(args.dir, lem)}")
        if lem["note"]:
            print(f"Note: {lem['note']}")
        return 0
    print("\n".join(_line(l) for l in lookup(args.dir, args.attempt).values()) or "(empty bank)")
    return 0


if __name__ == "__main__":
    sys.exit(_main())

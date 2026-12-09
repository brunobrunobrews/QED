#!/usr/bin/env python3
"""Lemma bank: intermediate results worth reusing across proof attempts.

Design goals (see FORK_NOTES.md):

- **Pull, not push.** The bank is never pasted into prompts. Agents query it
  from Bash when a step needs it; an empty bank costs zero prompt tokens.
- **Only what is new.** Each agent is told which lemmas appeared since its
  last call, never the whole bank again.
- **No anchoring on a new strategy.** After a REWRITE (new attempt) only
  lemmas marked ``general`` and verified stay visible.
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
import os
import re
import sys
from datetime import datetime

from board import _Lock

CITE = re.compile(r"\[\[bank:(L\d+)\]\]")
# Tolerates markdown decoration: "Lemma **L3**: VERIFIED", "Lemma [[bank:L3]]: `REFUTED`".
JUDGMENT = re.compile(r"lemma[\s*`\[]*(?:bank:)?(L\d+)[\s*`\]]*:[\s*`]*(VERIFIED|REFUTED)", re.IGNORECASE)
SCOPES = ("general", "strategy")
HIDDEN = ("archived", "refuted")


def bank_dir(output_dir: str) -> str:
    return os.path.join(output_dir, "lemmas")


def _path(output_dir: str, name: str) -> str:
    return os.path.join(bank_dir(output_dir), name)


def _read_json(path: str, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _write_json(path: str, data) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def load(output_dir: str) -> list[dict]:
    return _read_json(_path(output_dir, "lemmas.json"), [])


def _lock(output_dir: str) -> _Lock:
    os.makedirs(bank_dir(output_dir), exist_ok=True)
    return _Lock(_path(output_dir, ".lock"))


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
        max_per_call: int | None = None) -> dict:
    """Add a proposed lemma; returns the entry (the existing one if duplicate)."""
    statement = (statement or "").strip()
    if not statement:
        raise ValueError("empty statement")
    scope = scope if scope in SCOPES else "strategy"
    tag = proof_tag(attempt, revision, proof)
    with _lock(output_dir):
        lemmas = load(output_dir)
        for lem in lemmas:
            if _norm(lem["statement"]) == _norm(statement):
                return lem
        mine = [l for l in lemmas if l["author"] == author and l["source"]["tag"] == tag]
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
            "status": "proposed",
            "scope": scope,
            "source": {"attempt": attempt, "revision": revision, "proof": proof,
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
        return bool(m) and os.path.isdir(os.path.join(
            output_dir, "decomposition", f"attempt_{m.group(1)}",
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


def set_status(output_dir: str, lemma_id: str, status: str, note: str = "") -> None:
    with _lock(output_dir):
        lemmas = load(output_dir)
        for lem in lemmas:
            if lem["id"] == lemma_id:
                lem["status"] = status
                if note:
                    lem["note"] = note
        _save(output_dir, lemmas)


def apply_judgments(output_dir: str, report: str, tag: str) -> dict[str, str]:
    """Read ``Lemma L3: VERIFIED|REFUTED`` lines from a verification report and
    update lemmas that came from proof ``tag``. Returns {id: new status}."""
    found = {m.group(1).upper(): m.group(2).upper() for m in JUDGMENT.finditer(report or "")}
    if not found:
        return {}
    changed = {}
    with _lock(output_dir):
        lemmas = load(output_dir)
        for lem in lemmas:
            verdict = found.get(lem["id"])
            if verdict and lem["source"]["tag"] == tag and lem["status"] == "proposed":
                lem["status"] = "verified" if verdict == "VERIFIED" else "refuted"
                lem["note"] = f"judged by the detailed verifier of {tag}"
                changed[lem["id"]] = lem["status"]
        if changed:
            _save(output_dir, lemmas)
    return changed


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

def visible(lemmas: list[dict], attempt: int, hide_on_rewrite: bool = True) -> list[dict]:
    """Lemmas an agent working in ``attempt`` may see."""
    out = []
    for lem in lemmas:
        if lem["status"] in HIDDEN:
            continue
        same_strategy = lem["source"]["attempt"] == attempt
        if hide_on_rewrite and not same_strategy and not (
                lem["scope"] == "general" and lem["status"] == "verified"):
            continue
        out.append(lem)
    return out


def get(output_dir: str, lemma_id: str) -> dict | None:
    return next((l for l in load(output_dir) if l["id"] == lemma_id), None)


def search(output_dir: str, query: str, attempt: int, hide_on_rewrite: bool = True,
           limit: int = 8) -> list[dict]:
    words = [w for w in re.findall(r"\w+", (query or "").lower()) if len(w) > 2]
    scored = []
    for lem in visible(load(output_dir), attempt, hide_on_rewrite):
        text = _norm(lem["statement"])
        score = sum(1 for w in words if w in text) if words else 1
        if score:
            scored.append((score, lem["status"] == "verified", lem))
    scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
    return [lem for _, _, lem in scored[:limit]]


def new_for(output_dir: str, handle: str, attempt: int, hide_on_rewrite: bool = True,
            mark: bool = True) -> list[dict]:
    """Visible lemmas added since ``handle`` last looked; moves its cursor."""
    lemmas = load(output_dir)
    with _lock(output_dir):
        cursors = _read_json(_path(output_dir, "cursors.json"), {})
        seen = cursors.get(handle, 0)
        new = [l for l in visible(lemmas, attempt, hide_on_rewrite) if int(l["id"][1:]) > seen]
        if mark and lemmas:
            cursors[handle] = max(int(l["id"][1:]) for l in lemmas)
            _write_json(_path(output_dir, "cursors.json"), cursors)
    return new


def source_file(output_dir: str, lem: dict) -> str:
    s = lem["source"]
    return os.path.join(output_dir, "decomposition", f"attempt_{s['attempt']}",
                        f"revision_{s['revision']}", f"proof_{s['proof']}", "proof.md")


def _line(lem: dict) -> str:
    return f"- **{lem['id']}** ({lem['status']}, {lem['scope']}): {lem['statement']}"


# ---------------------------------------------------------------------------
# Prompt sections (each is empty when there is nothing to say)
# ---------------------------------------------------------------------------

def _cli(output_dir: str) -> str:
    py = sys.executable.replace("\\", "/")
    script = os.path.abspath(__file__).replace("\\", "/")
    return f'"{py}" "{script}" --dir "{os.path.abspath(output_dir).replace(chr(92), "/")}"'


def prover_section(output_dir: str, handle: str, attempt: int, revision: int, proof: int,
                   can_search: bool = True, can_add: bool = True, max_adds: int = 2,
                   hide_on_rewrite: bool = True) -> str:
    """Bank instructions for a planning/proving agent. Empty bank and no adding
    rights → empty string (zero tokens)."""
    lemmas = visible(load(output_dir), attempt, hide_on_rewrite)
    new = new_for(output_dir, handle, attempt, hide_on_rewrite)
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
            "step needs a result it might hold:",
            "```bash",
            f'{cli} search --attempt {attempt} "<keywords>"',
            f"{cli} show L3",
            "```",
            "Cite a bank lemma as `[[bank:L3]]`. Only **verified** lemmas may be cited as "
            "established; a **proposed** lemma is an idea: if you use it, prove it in full.",
        ]
        if new:
            parts += ["", "New in the bank since your last call:"] + [_line(l) for l in new[:10]]
    if can_add:
        parts += [
            "",
            f"If you prove an intermediate result of independent interest (useful beyond this "
            f"proof), you may add it, at most {max_adds} per call. Its exact statement and full "
            f"proof must be in your output file; a verifier will judge it.",
            "```bash",
            f"{cli} add --from {handle} --attempt {attempt} --revision {revision} --proof {proof} "
            f"--max {max_adds} --step STEP_ID --scope <general|strategy> <<'EOF'",
            "<exact statement>",
            "EOF",
            "```",
            "`general`: true independently of this proof strategy (e.g. a standard fact about "
            "planar graphs). `strategy`: only useful within this approach.",
        ]
    return "\n".join(parts)


def cited_section(output_dir: str, text: str, audience: str = "prover") -> str:
    """Statements of the bank lemmas cited in ``text``.

    ``audience="verifier"`` adds how to treat them: verified lemmas are
    established (their earlier verification is referenced), others are not.
    """
    lems = [l for l in (get(output_dir, i) for i in cited_ids(text)) if l]
    if not lems:
        return ""
    if audience == "verifier":
        rows = []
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
            + "\n".join(_line(l) for l in lems))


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


def _render(output_dir: str, lemmas: list[dict]) -> None:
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
        lines += [f"## {l['id']} · {l['status']} · {l['scope']}",
                  f"From @{l['author']}, {s['tag']} step {s['step'] or '?'}. "
                  f"Passing proofs: {len(l['used_in_passing'])}, failing: {len(l['used_in_failing'])}."
                  + (f" {l['note']}." if l["note"] else ""),
                  "", l["statement"], ""]
    with open(_path(output_dir, "LEMMAS.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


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
    a.add_argument("statement", nargs="*")
    s = sub.add_parser("search")
    s.add_argument("--attempt", type=int, required=True)
    s.add_argument("query", nargs="*")
    sh = sub.add_parser("show")
    sh.add_argument("id")
    sub.add_parser("list")
    args = ap.parse_args(argv)

    if args.cmd == "add":
        text = " ".join(args.statement) if args.statement else sys.stdin.read()
        try:
            lem = add(args.dir, args.author, text, args.attempt, args.revision, args.proof,
                      args.step, args.scope, args.max)
        except ValueError as exc:
            print(f"not added: {exc}", file=sys.stderr)
            return 2
        print(f"{lem['id']} ({lem['status']}): {lem['statement'][:80]}")
        return 0
    if args.cmd == "search":
        hits = search(args.dir, " ".join(args.query), args.attempt)
        print("\n".join(_line(l) for l in hits) or "(no matching lemmas)")
        return 0
    if args.cmd == "show":
        lem = get(args.dir, args.id.upper())
        if not lem:
            print("no such lemma")
            return 1
        print(_line(lem))
        print(f"Proof: step {lem['source']['step'] or '?'} of {source_file(args.dir, lem)}")
        if lem["note"]:
            print(f"Note: {lem['note']}")
        return 0
    print("\n".join(_line(l) for l in load(args.dir)) or "(empty bank)")
    return 0


if __name__ == "__main__":
    sys.exit(_main())

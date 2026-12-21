"""Deterministic checks on a written proof, run before any verifier (no tokens),
and the section diff used for incremental screening.

The pre-checks are deliberately conservative: they reject only defects that
are certain from the text alone, because a false rejection costs a whole
proof attempt. Anything debatable is left to the verifiers.
"""

from __future__ import annotations

import difflib
import re

from shared import lemma_bank

PROBLEM = "PROBLEM_STATEMENT"
CITATIONS = "CITATIONS"
PSEUDO_STEPS = (PROBLEM, CITATIONS)

_HEADING = re.compile(r"^(#{2,3})\s+(.+?)\s*$", re.M)
_MARKERS = re.compile(r"\b(BLOCKED|TODO|TBD|FIXME)\b|\[\s*to be (?:completed|filled in|proved)\s*\]")
_CITE = re.compile(r"<cite>(.*?)</cite>", re.S)


def _norm(text: str) -> str:
    text = re.sub(r"^\s*>\s?", "", text or "", flags=re.M)      # markdown quotes
    text = re.sub(r"[`*_]", "", text)                           # emphasis / code marks
    return re.sub(r"\s+", " ", text).strip()


def sections(proof: str) -> dict[str, str]:
    """Split a proof into sections keyed by step id (``### S3: title`` → S3),
    ``PROBLEM_STATEMENT``, ``GOAL`` or the upper-cased heading."""
    out: dict[str, str] = {}
    matches = list(_HEADING.finditer(proof or ""))
    for i, m in enumerate(matches):
        title = m.group(2)
        if re.match(r"problem\s+statement", title, re.I):
            key = PROBLEM
        else:
            key = re.split(r"[:\s]", title.strip(), maxsplit=1)[0].strip("*`[]") or title.upper()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(proof)
        out.setdefault(key, proof[m.end():end])
    return out


def _section_of(proof: str, pos: int, step_ids: set[str]) -> str | None:
    """Step id of the ``###`` section containing character ``pos``."""
    current = None
    for m in _HEADING.finditer(proof):
        if m.start() > pos:
            break
        key = re.split(r"[:\s]", m.group(2).strip(), maxsplit=1)[0].strip("*`[]")
        current = key if key in step_ids else None
    return current


def run(proof: str, problem: str, plan: dict | None, output_dir: str | None = None,
        *, attempt: int | None = None) -> dict:
    """Return ``{passed, needs_regulator, failing, findings, report}``.

    ``needs_regulator`` is True when the prover itself declared an outcome
    other than a proof (``## Outcome``): that is a judgement call, not a
    formatting slip, so it goes to the regulator instead of an automatic
    REVISE_PROOF.
    """
    plan = plan or {}
    steps = [s for s in plan.get("steps", []) if isinstance(s, dict) and s.get("id") is not None]
    step_ids = {str(s["id"]) for s in steps}
    key_ids = {str(k) for k in plan.get("key_steps") or []} | {
        str(s["id"]) for s in steps if s.get("is_key_step")}
    secs = sections(proof)
    findings: list[tuple[str, str, str | None]] = []

    if not (proof or "").strip():
        findings.append(("empty", "The proof file is empty.", None))

    # 1. Problem statement restated (only clear failures).
    prob_n, sec = _norm(problem), secs.get(PROBLEM)
    if prob_n:
        if sec is None and prob_n not in _norm(proof):
            findings.append(("problem", "No '## Problem Statement' section, and the problem "
                             "statement does not appear in the proof.", PROBLEM))
        elif sec is not None:
            ratio = difflib.SequenceMatcher(None, prob_n, _norm(sec)[: len(prob_n) * 2]).ratio()
            if ratio < 0.6:
                findings.append(("problem", f"The restated problem differs substantially from "
                                 f"the original (similarity {ratio:.2f}); it must be copied verbatim.",
                                 PROBLEM))

    # 2. Plan steps present (key steps always; others unless deviations are declared).
    mentioned = {sid for sid in step_ids if re.search(rf"(?<![\w-]){re.escape(sid)}(?![\w-])", proof or "")}
    missing = sorted(step_ids - mentioned)
    declared = re.search(r"deviation", proof or "", re.I)
    missing_keys = [s for s in missing if s in key_ids]
    if missing_keys or (missing and not declared):
        findings.append(("steps", "Plan steps never mentioned in the proof"
                         + ("" if declared else " (and no deviation is declared)")
                         + f": {', '.join(missing_keys if declared else missing)}.", None))

    # 3. Placeholders left in the text.
    for m in _MARKERS.finditer(proof or ""):
        line = (proof[: m.start()].count("\n") + 1)
        findings.append(("marker", f"Placeholder `{m.group(0)}` left at line {line}.",
                         _section_of(proof, m.start(), step_ids)))

    # 4. Citation tags well formed.
    if (proof or "").count("<cite>") != (proof or "").count("</cite>"):
        findings.append(("cite", "Unbalanced <cite> tags.", CITATIONS))
    for m in _CITE.finditer(proof or ""):
        body = m.group(1).strip()
        if body in ("", "...", "…") or not re.search(r"\blabel\s*=", body) or not re.search(r"\bstatement\s*=", body):
            findings.append(("cite", f"Citation without label/statement: <cite>{body[:80]}</cite>",
                             CITATIONS))

    # 5. Bank citations must exist and must be verified (not refuted or unverified proposed).
    if output_dir and (ids := lemma_bank.cited_ids(proof)):
        available = lemma_bank.lookup(output_dir, attempt)
        for lid in ids:
            lem = available.get(lid)
            if lem is None:
                findings.append(("bank", f"[[bank:{lid}]] is unavailable in the lemma bank for this proof.", None))
            elif lem["status"] == "refuted":
                findings.append(("bank", f"[[bank:{lid}]] was refuted by a verifier and cannot be used.", None))
            elif lem["status"] not in ("verified", "adopted"):
                findings.append(("bank", f"[[bank:{lid}]] has status '{lem['status']}' (not yet verified) and cannot be cited as proved.", None))

    outcome = re.search(r"^##\s+Outcome\b", proof or "", re.M) is not None
    passed = not findings and not outcome
    failing = sorted({f[2] for f in findings if f[2]}) if all(f[2] for f in findings) else []
    lines = ["# Pre-check failure" if findings else "# Prover declared an outcome", "",
             "Deterministic checks run before verification (no model calls)."]
    if findings:
        lines += ["", "| Check | Finding | Section |", "|---|---|---|"]
        lines += [f"| {k} | {msg.replace('|', '/')} | {sid or '-'} |" for k, msg, sid in findings]
    if outcome:
        lines += ["", "The proof contains a `## Outcome` section: the prover reports a "
                  "counterexample or an incomplete attempt instead of a proof."]
    lines += ["", "### Overall Verdict: FAIL", ""]
    return {"passed": passed, "needs_regulator": outcome, "failing": failing,
            "findings": findings, "report": "\n".join(lines)}


# ---------------------------------------------------------------------------
# Incremental screening
# ---------------------------------------------------------------------------

def changed_sections(prev_proof: str, new_proof: str) -> list[str]:
    a, b = sections(prev_proof), sections(new_proof)
    return sorted(k for k in set(a) | set(b) if _norm(a.get(k, "")) != _norm(b.get(k, "")))


def dependents(plan: dict, changed: list[str]) -> list[str]:
    """Steps that (transitively) take a changed step as input."""
    steps = [s for s in (plan or {}).get("steps", []) if isinstance(s, dict)]
    out, frontier = set(), set(changed)
    while frontier:
        nxt = {str(s["id"]) for s in steps
               if {str(i) for i in s.get("inputs") or []} & frontier} - out - set(changed)
        out |= nxt
        frontier = nxt
    return sorted(out)

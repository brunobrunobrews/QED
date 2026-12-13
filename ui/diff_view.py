"""Proof-to-proof diff viewer for QED (Cursor-style hunk & section review).

Splits two ``proof.md`` files by step headings (``### STEPk: ...`` / ``## ...``),
computes line-level unified diffs per section, and pairs changed steps with the
previous proof's verifier findings and the current proof's ``FIXED`` / ``DISAGREE``
responses.
"""

from __future__ import annotations

import difflib
import html as html_lib
import os
import re

from utils import read_file

_HEADING_RE = re.compile(r"^(#{2,3})\s+(.+?)\s*$", re.M)
_STEP_ID_RE = re.compile(r"\b(STEP\s*\d+|LEMMA\s*\d+|PROP(?:OSITION)?\s*\d+|GOAL)\b", re.I)
_VERIFIER_SEC_RE = re.compile(r"^#{3,4}\s+(.+?)\s*$", re.M)


def step_id(heading: str) -> str:
    """Extract canonical step token (e.g. ``STEP2``, ``GOAL``) from a heading."""
    m = _STEP_ID_RE.search(heading or "")
    return re.sub(r"\s+", "", m.group(1).upper()) if m else ""


def split_sections(text: str) -> list[tuple[str, str]]:
    """Split markdown proof text into ordered ``(heading, body)`` sections."""
    if not (text or "").strip():
        return []
    matches = list(_HEADING_RE.finditer(text))
    if not matches:
        return [("Proof", text.strip())]
    out: list[tuple[str, str]] = []
    preamble = text[: matches[0].start()].strip()
    if preamble:
        out.append(("Preamble", preamble))
    for i, m in enumerate(matches):
        title = m.group(2).strip()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[m.end() : end].strip()
        # Skip container headings like "## Proof" that immediately precede "### STEP1"
        if not body and i + 1 < len(matches):
            continue
        out.append((title, body))
    return out


def parse_verifier_findings(report_md: str) -> dict[str, dict]:
    """Extract per-step verdict and issue notes from detailed/structural verification reports."""
    if not (report_md or "").strip():
        return {}
    findings: dict[str, dict] = {}
    matches = list(_VERIFIER_SEC_RE.finditer(report_md))
    for i, m in enumerate(matches):
        heading = m.group(1).strip()
        sid = step_id(heading)
        if not sid:
            continue
        end = matches[i + 1].start() if i + 1 < len(matches) else len(report_md)
        body = report_md[m.end() : end]
        verdict_m = re.search(r"\*\*Verdict:\*\*\s*([A-Z_ -]+)", body)
        verdict = verdict_m.group(1).strip() if verdict_m else ""
        issues_m = re.search(r"\*\*Issues?:\*\*\s*(.+?)(?:\n\*\*|\n---|\Z)", body, re.S)
        issues = " ".join(issues_m.group(1).split()) if issues_m else ""
        kind = ""
        if re.search(r"Critical Error", body, re.I):
            kind = "Critical Error"
        elif re.search(r"Justification Gap", body, re.I):
            kind = "Justification Gap"
        if verdict or (issues and issues.lower() not in ("none", "none.")):
            findings[sid] = {"verdict": verdict, "issues": issues[:320], "kind": kind}
    return findings


def parse_prover_responses(response_md: str) -> dict[str, dict]:
    """Extract per-step FIXED / DISAGREE responses from ``prover_response.md``."""
    if not (response_md or "").strip():
        return {}
    out: dict[str, dict] = {}
    for line in response_md.splitlines():
        m = re.search(r"\b(FIXED|DISAGREE)\b[:\s—-]*(.*)", line)
        if not m:
            continue
        sid = step_id(line)
        if sid:
            out[sid] = {"status": m.group(1).upper(), "note": m.group(2).strip()[:240]}
    return out


def _sec_key(title: str) -> str:
    return step_id(title) or title.strip().lower()


def section_diffs(old_md: str, new_md: str) -> list[dict]:
    """Compare two proofs section-by-section and return structured diff hunks."""
    old_secs = split_sections(old_md)
    new_secs = split_sections(new_md)
    old_by_key = {_sec_key(t): (t, b) for t, b in old_secs}
    seen_old: set[str] = set()
    results: list[dict] = []

    for title, new_body in new_secs:
        k = _sec_key(title)
        sid = step_id(title)
        if k in old_by_key:
            seen_old.add(k)
            _, old_body = old_by_key[k]
            if old_body == new_body:
                results.append({"title": title, "step_id": sid, "status": "unchanged",
                                "added": 0, "removed": 0, "lines": []})
                continue
            diff_lines = list(difflib.unified_diff(
                old_body.splitlines(), new_body.splitlines(), lineterm="", n=2
            ))[2:]  # drop --- / +++ header lines
            added = sum(1 for ln in diff_lines if ln.startswith("+"))
            removed = sum(1 for ln in diff_lines if ln.startswith("-"))
            results.append({"title": title, "step_id": sid, "status": "changed",
                            "added": added, "removed": removed, "lines": diff_lines})
        else:
            lines = ["+" + ln for ln in new_body.splitlines()]
            results.append({"title": title, "step_id": sid, "status": "added",
                            "added": len(lines), "removed": 0, "lines": lines})

    for title, old_body in old_secs:
        k = _sec_key(title)
        if k not in seen_old:
            lines = ["-" + ln for ln in old_body.splitlines()]
            results.append({"title": title, "step_id": step_id(title), "status": "removed",
                            "added": 0, "removed": len(lines), "lines": lines})
    return results


def _render_hunk_html(lines: list[str]) -> str:
    rows = []
    for ln in lines:
        esc = html_lib.escape(ln) or " "
        if ln.startswith("@@"):
            cls = "hunk"
        elif ln.startswith("+"):
            cls = "add"
        elif ln.startswith("-"):
            cls = "del"
        else:
            cls = "ctx"
        rows.append(f'<div class="qed-dl {cls}">{esc}</div>')
    return '<div class="qed-diff-code">' + "".join(rows) + "</div>"


def render_proof_diff(
    old_proof_dir: str,
    new_proof_dir: str,
    old_label: str,
    new_label: str,
    key: str,
) -> None:
    """Render an interactive section-by-section proof diff paired with verifier findings."""
    import streamlit as st
    old_md = read_file(os.path.join(old_proof_dir, "proof.md"))
    new_md = read_file(os.path.join(new_proof_dir, "proof.md"))
    if not old_md.strip() or not new_md.strip():
        st.caption("Both proofs need non-empty `proof.md` files to compute a diff.")
        return

    secs = section_diffs(old_md, new_md)
    findings = parse_verifier_findings(read_file(os.path.join(old_proof_dir, "detailed_verification.md")))
    if not findings:
        findings = parse_verifier_findings(read_file(os.path.join(old_proof_dir, "structural_verification.md")))
    responses = parse_prover_responses(read_file(os.path.join(new_proof_dir, "prover_response.md")))

    changed = [s for s in secs if s["status"] != "unchanged"]
    unchanged = [s for s in secs if s["status"] == "unchanged"]
    tot_add = sum(s["added"] for s in changed)
    tot_del = sum(s["removed"] for s in changed)

    c1, c2 = st.columns([3, 1], vertical_alignment="center")
    c1.html(
        f'<div class="qed-diff-bar">'
        f'<span class="qed-diff-vs">{html_lib.escape(old_label)} → {html_lib.escape(new_label)}</span>'
        f'<span class="qed-diff-stat add">+{tot_add}</span>'
        f'<span class="qed-diff-stat del">−{tot_del}</span>'
        f'<span class="qed-diff-stat">{len(changed)}/{len(secs)} sections changed</span>'
        f'</div>'
    )
    show_unchanged = c2.toggle("Unchanged", value=False, key=f"diff_unch_{key}") if unchanged else False

    if not changed:
        st.caption("No textual differences between these two proofs.")
        return

    status_badge = {
        "changed": ("accent", "Modified"),
        "added": ("ok", "Added"),
        "removed": ("bad", "Removed"),
        "unchanged": ("neutral", "Unchanged"),
    }

    for sec in secs:
        if sec["status"] == "unchanged" and not show_unchanged:
            continue
        tone, lbl = status_badge[sec["status"]]
        sid = sec["step_id"]
        fnd = findings.get(sid) if sid else None
        rsp = responses.get(sid) if sid else None

        meta_html = (
            f'<div class="qed-diff-sec">'
            f'<div class="qed-diff-head">'
            f'<span class="qed-diff-title">{html_lib.escape(sec["title"])}</span>'
            f'<span class="qed-badge {tone}"><i></i>{lbl}</span>'
            + (f'<span class="qed-diff-stat add">+{sec["added"]}</span>' if sec["added"] else "")
            + (f'<span class="qed-diff-stat del">−{sec["removed"]}</span>' if sec["removed"] else "")
            + "</div>"
        )
        if fnd and (fnd.get("verdict", "").upper() != "PASS" or fnd.get("kind")):
            tag = fnd.get("kind") or fnd.get("verdict") or "Finding"
            meta_html += (
                f'<div class="qed-diff-note warn">'
                f'<b>Previous verifier ({html_lib.escape(tag)}):</b> '
                f'{html_lib.escape(fnd.get("issues") or fnd.get("verdict", ""))}'
                f'</div>'
            )
        if rsp:
            rcls = "ok" if rsp["status"] == "FIXED" else "warn"
            meta_html += (
                f'<div class="qed-diff-note {rcls}">'
                f'<b>Prover {html_lib.escape(rsp["status"])}:</b> '
                f'{html_lib.escape(rsp["note"])}'
                f'</div>'
            )
        if sec["lines"]:
            meta_html += _render_hunk_html(sec["lines"])
        else:
            meta_html += '<div class="qed-diff-unch">No changes in this section.</div>'
        meta_html += "</div>"
        st.html(meta_html)

"""Living Counterexample Petri Dish: executable counterexample specimens harvested from
refuted claims and immune assays for zero-token substrate screening before Referee calls.

Layer 0 (store): pure on-disk state and deterministic execution via caller-supplied sandbox runner.
"""
from __future__ import annotations

from pathlib import Path
import re
import time

from shared import knowledge
from store import jobs as db

_PY_FENCE_RE = re.compile(r"```(?:python|py)[ \t]*\r?\n(.*?)\r?\n```", re.S | re.I)
_SPECIMEN_ID_RE = re.compile(r"^P[1-9]\d*$")
_CANDIDATE_FN_RE = re.compile(r"^\s*def\s+(test_claim|check_specimen)\s*\(", re.M)
_SPECIMEN_DEF_RE = re.compile(r"(?:^\s*def\s+specimen\s*\(|^\s*SPECIMEN\s*=)", re.M)
MAX_CODE_CHARS = 16000


def _base(out):
    return out if knowledge.independent(out) else db.root(out)


def norm(text: str | None) -> str:
    return " ".join(str(text or "").split())


def clean_id(value: str | None) -> str:
    tok = str(value or "").strip().upper()
    return tok if _SPECIMEN_ID_RE.fullmatch(tok) else ""


def harvest_code(text: str | None) -> str:
    """Extract the first fenced Python code block from a refutation or witness note, if any."""
    m = _PY_FENCE_RE.search(str(text or ""))
    return m.group(1).strip() if m else ""


def all_specimens(out) -> list[dict]:
    base = _base(out)
    rows = db.rows(base, "petri")
    rows.sort(key=lambda s: int(s["id"][1:]) if clean_id(s.get("id")) else 10**9)
    return rows


def get_specimen(out, pid: str) -> dict | None:
    key = clean_id(pid)
    if not key:
        return None
    return db.read(_base(out), "petri/" + key) or None


def add(
    out,
    actor: str,
    *,
    title: str,
    code: str,
    source: str = "",
    summary: str = "",
    track: str = "",
) -> dict:
    """Culture a reusable executable counterexample specimen (deduped by code digest)."""
    t = norm(title)
    src_code = str(code or "").strip()
    if not t or not src_code:
        raise ValueError("petri add requires title: and code: (or assay: pointing to a Python file).")
    if len(src_code) > MAX_CODE_CHARS:
        raise ValueError(f"Specimen exceeds {MAX_CODE_CHARS} characters.")
    code_hash = db.key("petri-code", src_code)
    base = _base(out)
    now = time.time()
    with db.lock(base):
        existing = all_specimens(base)
        for item in existing:
            if item.get("code") == src_code:
                return item
        nums = [int(s["id"][1:]) for s in existing if clean_id(s.get("id"))]
        pid = f"P{(max(nums) if nums else 0) + 1}"
        record = dict(
            id=pid,
            title=t[:160],
            source=norm(source),
            summary=norm(summary)[:400],
            track=norm(track).upper(),
            code=src_code,
            code_hash=code_hash,
            executable=bool(_SPECIMEN_DEF_RE.search(src_code)),
            author=actor,
            hits=0,
            created=now,
            updated=now,
        )
        db.write(base, "petri/" + pid, record)
    return record


def load_assay_file(out, assay_path: str) -> str:
    """Read an assay Python file if it sits safely inside the project root."""
    rel = str(assay_path or "").strip()
    if not rel:
        return ""
    root = Path(out).resolve()
    cand = (root / rel).resolve() if not Path(rel).is_absolute() else Path(rel).resolve()
    if not cand.is_relative_to(root) or not cand.is_file():
        return ""
    try:
        return cand.read_text("utf8").strip()
    except (OSError, UnicodeError):
        return ""


def screen(out, candidate_code: str, runner) -> dict:
    """Zero-token screening: run candidate test_claim(specimen)/check_specimen(specimen)
    against every executable specimen cultured in the Petri Dish."""
    code = str(candidate_code or "").strip()
    m = _CANDIDATE_FN_RE.search(code)
    if not m:
        return dict(ok=True, tested=0, skipped="no_test_claim_fn")
    fn_name = m.group(1)
    specimens = [s for s in all_specimens(out) if s.get("executable") and s.get("code")]
    if not specimens:
        return dict(ok=True, tested=0)

    tested = 0
    inconclusive = []
    base = _base(out)
    for spec in specimens:
        src = spec["code"]
        build = "specimen()" if re.search(r"^def\s+specimen\s*\(", src, re.M) else "SPECIMEN"
        # Capture the fixture before loading the candidate. Titles never enter executable code.
        harness = f"{src}\n\n_qed_fixture = {build}\n\n{code}\n\n{fn_name}(_qed_fixture)"
        res = runner(harness, predicate=True)
        if not res.get("ok") or type(res.get("value")) is not bool:
            inconclusive.append(dict(specimen=spec["id"], detail=(res.get("error") or "No boolean result.")[:300]))
            continue
        tested += 1
        if res["value"] is False:
            with db.lock(base):
                cur = db.read(base, "petri/" + spec["id"])
                if cur:
                    db.write(base, "petri/" + spec["id"], dict(cur, hits=int(cur.get("hits") or 0) + 1, updated=time.time()))
            return dict(ok=False, outcome="counterexample", tested=tested, inconclusive=inconclusive,
                        specimen=spec["id"], title=spec["title"], source=spec.get("source", ""),
                        detail=f"{fn_name} returned False.")
    return dict(ok=True, outcome="inconclusive" if inconclusive else "passed",
                tested=tested, inconclusive=inconclusive)


def digest(out, limit: int = 8) -> list[dict]:
    """Compact summary of living Petri Dish specimens for Explorer prompts and STATE.md."""
    return [
        dict(
            id=s["id"],
            title=s["title"],
            source=s.get("source", ""),
            summary=s.get("summary", ""),
            executable=bool(s.get("executable")),
            hits=int(s.get("hits") or 0),
        )
        for s in all_specimens(out)[:limit]
    ]

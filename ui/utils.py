"""Shared constants and helper functions for the QED decomposition-mode UI."""

import json
import os
import re
from pathlib import Path

import yaml

# ---------------------------------------------------------------------------
# Path constants
# ---------------------------------------------------------------------------

UI_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(UI_DIR)
RUN_SH = os.path.join(PROJECT_ROOT, "run.sh")
HUMAN_HELP_DIR = os.path.join(PROJECT_ROOT, "human_help")
DEFAULT_OUTPUT_ROOT = os.path.join(UI_DIR, "proof_runs")
ORIGINAL_CONFIG_PATH = os.path.join(PROJECT_ROOT, "config.yaml")

GLOBAL_PROVE_HH = os.path.join(HUMAN_HELP_DIR, "additional_prove_human_help_global.md")
GLOBAL_VERIFY_HH = os.path.join(HUMAN_HELP_DIR, "additional_verify_rule_global.md")

MODEL_PROVIDERS = ("claude", "codex", "gemini")

DECOMP_DIR_NAME = "decomposition"

# Six decomposition-stage agents (config.yaml: decomposition.models.*)
AGENT_NAMES = (
    "strategist",
    "strategy_judge",
    "decomposer",
    "key_prover",
    "detail_prover",
    "single_prover",
    "regulator",
    "structural_verifier",
    "detailed_verifier",
)

# Stage 0 and Stage 2 agents (config.yaml: pipeline.*)
PIPELINE_AGENT_NAMES = ("literature_survey", "proof_summary")

CODEX_REASONING_LEVELS = ("ultra", "max", "xhigh", "high", "medium", "low")


# ---------------------------------------------------------------------------
# YAML I/O
# ---------------------------------------------------------------------------

def load_config(path: str) -> dict:
    """Read a YAML config file and return the parsed dict."""
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


# ---------------------------------------------------------------------------
# File I/O
# ---------------------------------------------------------------------------

def read_file(path: str) -> str:
    """Read a text file. Return ``""`` if missing."""
    if not os.path.exists(path):
        return ""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def write_file(path: str, content: str) -> None:
    """Write *content* to *path*, creating parent directories if needed."""
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def file_nonempty(path: str) -> bool:
    """Return True if *path* exists and has non-whitespace content."""
    if not os.path.exists(path):
        return False
    try:
        with open(path, encoding="utf-8") as f:
            return bool(f.read().strip())
    except OSError:
        return False


# ---------------------------------------------------------------------------
# Survey helpers
# ---------------------------------------------------------------------------

def is_survey_complete(output_dir: str) -> bool:
    """True if Stage 0 finished. Mirrors ``pipeline.literature_survey_complete``:
    Easy → difficulty_evaluation.md + proof.md (no related_work.md required);
    otherwise → difficulty_evaluation.md + related_work.md.
    """
    ri = os.path.join(output_dir, "related_info")
    if not file_nonempty(os.path.join(ri, "difficulty_evaluation.md")):
        return False
    if parse_difficulty(output_dir) == "easy":
        return file_nonempty(os.path.join(output_dir, "proof.md"))
    return file_nonempty(os.path.join(ri, "related_work.md"))


_DIFFICULTY_RE = re.compile(
    r"^\s*(?:#{1,4}\s*)?\*{0,2}(?:classification|difficulty)\*{0,2}\s*:\*{0,2}\s*\*{0,2}(easy|medium|hard)\b",
    re.IGNORECASE,
)


def parse_difficulty(output_dir: str) -> str:
    """Parse difficulty classification. Returns easy/medium/hard/unknown."""
    path = os.path.join(output_dir, "related_info", "difficulty_evaluation.md")
    if not os.path.exists(path):
        return "unknown"
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                m = _DIFFICULTY_RE.match(line)
                if m:
                    return m.group(1).lower()
    except OSError:
        pass
    return "unknown"


# ---------------------------------------------------------------------------
# Decomposition path enumerators
# ---------------------------------------------------------------------------

def _numeric_dirs(parent: str, prefix: str) -> list[int]:
    if not os.path.isdir(parent):
        return []
    nums: list[int] = []
    for name in os.listdir(parent):
        if not name.startswith(prefix):
            continue
        tail = name[len(prefix):]
        try:
            nums.append(int(tail))
        except ValueError:
            continue
    nums.sort()
    return nums


def decomp_root(output_dir: str) -> str:
    return os.path.join(output_dir, DECOMP_DIR_NAME)


def attempt_dir(output_dir: str, n: int) -> str:
    from modes.tight import attempt_store
    return attempt_store.attempt_dir(output_dir, n)


def revision_dir(output_dir: str, n: int, m: int) -> str:
    return os.path.join(attempt_dir(output_dir, n), f"revision_{m}")


def proof_dir(output_dir: str, n: int, m: int, k: int) -> str:
    return os.path.join(revision_dir(output_dir, n, m), f"proof_{k}")


def list_attempt_dirs(output_dir: str) -> list[int]:
    """Return sorted list of attempt numbers in ``decomposition/``."""
    return _numeric_dirs(decomp_root(output_dir), "attempt_")


def list_revision_dirs(attempt_path: str) -> list[int]:
    """Return sorted list of revision numbers inside an attempt directory."""
    return _numeric_dirs(attempt_path, "revision_")


def list_proof_dirs(revision_path: str) -> list[int]:
    """Return sorted list of proof numbers inside a revision directory."""
    return _numeric_dirs(revision_path, "proof_")


# ---------------------------------------------------------------------------
# Decomposition status / completion
# ---------------------------------------------------------------------------

_STATUS_ROW_RE = re.compile(r"^\|\s*([^|]+?)\s*\|\s*(.*?)\s*\|\s*$")
_LAST_UPDATED_RE = re.compile(r"\*\*Last Updated:\*\*\s*(.+)")


def parse_status_md(output_dir: str) -> dict:
    """The proof line's status (attempt_store.status) in the UI's field names."""
    from modes.tight import attempt_store
    s = attempt_store.status(output_dir)
    return {"state": s["state"], "attempt": s["attempt"], "revision": s["revision"], "proof": s["proof"],
            "last_updated": s["last_update"], "recent_activity": s["recent_activity"]}


def is_summary_complete(output_dir: str) -> bool:
    """True if Stage 2 wrote ``proof_effort_summary.md``, OR if the pipeline
    took the Easy short-circuit (Stage 2 is intentionally skipped for Easy
    problems — the survey agent writes proof.md directly and the pipeline
    returns without invoking the summary agent).
    """
    if file_nonempty(os.path.join(output_dir, "proof_effort_summary.md")):
        return True
    return parse_difficulty(output_dir) == "easy" and proof_succeeded(output_dir)


def is_pipeline_complete(output_dir: str) -> bool:
    """Alias for ``is_summary_complete`` (Stage 2 / Easy short-circuit is final)."""
    return is_summary_complete(output_dir)


def _loose_state(output_dir: str) -> dict | None:
    path = os.path.join(output_dir, "loose", "state.json")
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def proof_succeeded(output_dir: str) -> bool:
    """True iff a verified ``proof.md`` was produced (Tight Mode, Loose Mode, or verified Easy path)."""
    if not file_nonempty(os.path.join(output_dir, "proof.md")):
        return False
    from shared import subprojects
    hybrid = Path(output_dir, "research", "hybrid")
    if subprojects.read_object(hybrid / "sitting.json").get("mode") == "hybrid":
        return subprojects.read_object(hybrid / "closure.json").get("state") == "complete"
    lst = _loose_state(output_dir)
    if lst is not None:
        if "verified" in lst:
            return bool(lst["verified"])
        return str(lst.get("status", "")).lower() == "completed"
    if os.path.isdir(os.path.join(output_dir, "loose")):
        # Loose directory exists without verified state.json: check milestones for explicit PASS
        mpath = os.path.join(output_dir, "loose", "milestones.jsonl")
        if os.path.isfile(mpath):
            try:
                for line in open(mpath, encoding="utf-8", errors="replace"):
                    if '"verified"' in line or '"verify_pass"' in line:
                        return True
            except OSError:
                pass
        return False
    decomp_status_path = os.path.join(decomp_root(output_dir), "STATUS.md")
    if not os.path.exists(decomp_status_path):
        # No decomposition stage: the survey's own proof, judged by its independent report.
        report = os.path.join(output_dir, "related_info", "easy_verification.md")
        if file_nonempty(report):
            from shared.proof_writeup import parse_verdict
            return parse_verdict(Path(report).read_text(encoding="utf-8", errors="replace"))
        return parse_difficulty(output_dir) == "easy"
    return parse_status_md(output_dir).get("state", "").upper() == "COMPLETED"


def decomp_failed(output_dir: str) -> bool:
    """True if Tight Mode wrote failure_analysis.md or Loose Mode finished unverified."""
    if os.path.exists(os.path.join(decomp_root(output_dir), "failure_analysis.md")):
        return True
    lst = _loose_state(output_dir)
    if lst is not None and str(lst.get("status", "")).lower() == "failed" and not lst.get("verified"):
        return True
    return False


# ---------------------------------------------------------------------------
# Token usage
# ---------------------------------------------------------------------------

def parse_token_usage(output_dir: str) -> dict | None:
    """Read ``token_usage.json`` if present. Return dict or None."""
    path = os.path.join(output_dir, "token_usage.json")
    try:
        stat = os.stat(path)
        return _usage_snapshot(str(output_dir), stat.st_mtime_ns, stat.st_size)
    except (json.JSONDecodeError, OSError):
        return None


from functools import lru_cache


@lru_cache(maxsize=24)
def _usage_snapshot(output_dir, modified, size):
    # Old live runners keep their original counters in memory. Never rewrite
    # a live ledger underneath them. Reconcile the display on every new receipt.
    with open(os.path.join(output_dir, "token_usage.json"), encoding="utf8") as f:
        raw = json.load(f)
    if raw.get("usage_format") != "incremental-v1" and any(
           isinstance(c, dict) and c.get("provider") == "codex" and not c.get("codex_meter")
           for c in raw.get("calls") or []):
        from pipeline import TokenTracker
        snapshot = TokenTracker(output_dir, raw.get("model", "")).snapshot()
        return {**raw, **snapshot, "last_updated": raw.get("last_updated")}
    return raw

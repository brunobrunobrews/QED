"""Pure on-disk run progress & smoke-test status scanners (no Streamlit)."""
from __future__ import annotations

import glob
import os
import re

from utils import (
    attempt_dir,
    decomp_failed,
    decomp_root,
    file_nonempty,
    is_summary_complete,
    is_survey_complete,
    list_attempt_dirs,
    list_proof_dirs,
    list_revision_dirs,
    parse_difficulty,
    parse_status_md,
    parse_token_usage,
    proof_dir,
    proof_succeeded,
    read_file,
    revision_dir,
)


# ---------------------------------------------------------------------------
# Scan
# ---------------------------------------------------------------------------

_PROOF_FILES = {
    "proof_md": "proof.md",
    "prover_response": "prover_response.md",
    "scratchpad": "scratchpad.md",

    "structural_verification": "structural_verification.md",
    "detailed_verification": "detailed_verification.md",
    "regulator_decision": "regulator_decision.md",
}


def _scan_proof(proof_path: str, num: int) -> dict:
    files = {key: file_nonempty(os.path.join(proof_path, name))
             for key, name in _PROOF_FILES.items()}
    error_files: list[str] = []
    if os.path.isdir(proof_path):
        for name in sorted(os.listdir(proof_path)):
            if name.startswith("error_") and name.endswith(".md"):
                if file_nonempty(os.path.join(proof_path, name)):
                    error_files.append(name)
    return {
        "num": num,
        "dir": proof_path,
        **files,
        "error_files": error_files,
    }


def _scan_revision(output_dir: str, n: int, m: int) -> dict:
    r_path = revision_dir(output_dir, n, m)
    decomp_yaml = os.path.join(r_path, "decomposition.yaml")
    decomp_resp = os.path.join(r_path, "decomposer_response.md")
    proofs = [
        _scan_proof(os.path.join(r_path, f"proof_{k}"), k)
        for k in list_proof_dirs(r_path)
    ]
    return {
        "num": m,
        "dir": r_path,
        "decomposition_yaml": decomp_yaml if file_nonempty(decomp_yaml) else None,
        "decomposer_response": decomp_resp if file_nonempty(decomp_resp) else None,
        "proofs": proofs,
    }


def _scan_attempt(output_dir: str, n: int) -> dict:
    a_path = attempt_dir(output_dir, n)
    revisions = [
        _scan_revision(output_dir, n, m) for m in list_revision_dirs(a_path)
    ]
    return {"num": n, "dir": a_path, "revisions": revisions}


def scan_progress(output_dir: str) -> dict:
    """Scan an output directory and return a snapshot of decomposition-mode progress."""
    result = {
        "exists": False,
        "survey_complete": False,
        "difficulty": "unknown",
        "summary_complete": False,
        "pipeline_complete": False,
        "proof_succeeded": False,
        "decomp_failed": False,
        "current_stage": "idle",
        "decomposition_state": {
            "state_label": "",
            "current_attempt": None,
            "current_revision": None,
            "current_proof": None,
            "last_updated": "",
            "recent_activity": "",
        },
        "attempts": [],
        "token_usage": None,
        "final_proof": "",
        "failure_analysis": "",
    }

    if not os.path.isdir(output_dir):
        return result

    result["exists"] = True
    result["survey_complete"] = is_survey_complete(output_dir)
    result["difficulty"] = parse_difficulty(output_dir)
    result["summary_complete"] = is_summary_complete(output_dir)
    result["pipeline_complete"] = result["summary_complete"]
    result["proof_succeeded"] = proof_succeeded(output_dir)
    result["decomp_failed"] = decomp_failed(output_dir)

    status = parse_status_md(output_dir)
    result["decomposition_state"] = {
        "state_label": status["state"],
        "current_attempt": status["attempt"],
        "current_revision": status["revision"],
        "current_proof": status["proof"],
        "last_updated": status["last_updated"],
        "recent_activity": status["recent_activity"],
    }

    result["attempts"] = [
        _scan_attempt(output_dir, n) for n in list_attempt_dirs(output_dir)
    ]

    result["token_usage"] = parse_token_usage(output_dir)
    result["final_proof"] = read_file(os.path.join(output_dir, "proof.md"))
    result["failure_analysis"] = read_file(
        os.path.join(decomp_root(output_dir), "failure_analysis.md")
    )

    # Stage classification
    if result["summary_complete"]:
        result["current_stage"] = "complete"
    elif result["decomp_failed"]:
        result["current_stage"] = "failed"
    elif result["proof_succeeded"]:
        result["current_stage"] = "summary"
    elif result["attempts"] or result["survey_complete"]:
        result["current_stage"] = "decomp_loop"
    elif result["exists"]:
        result["current_stage"] = "survey"
    else:
        result["current_stage"] = "idle"

    return result


# ---------------------------------------------------------------------------
# Smoke test (reused from archived progress_monitor.py)
# ---------------------------------------------------------------------------

def parse_smoke_test_status(output_dir: str) -> dict:
    result = {
        "started": False,
        "finished": False,
        "passed": 0,
        "failed": 0,
        "ok": False,
        "log": "",
    }
    log_path = os.path.join(output_dir, "pipeline_stdout.log")
    content = read_file(log_path)
    if not content.strip():
        return result

    # A resume appends another run to the same log.
    content = content.rsplit("  Running smoke tests...\n", 1)[-1]
    # Older runs could print the original config after the smoke test.
    content = content.partition("\nCONFIGURATION\n")[0]
    result["started"] = True

    match = re.search(
        r"SMOKE TEST RESULTS:\s*(\d+)\s*passed,\s*(\d+)\s*failed", content
    )
    if match:
        result["finished"] = True
        result["passed"] = int(match.group(1))
        result["failed"] = int(match.group(2))
        result["ok"] = result["failed"] == 0
        result["log"] = content[:match.end()]
    else:
        result["log"] = content

    return result


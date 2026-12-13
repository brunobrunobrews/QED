"""File-system scanner and Streamlit renderer for decomposition-mode progress."""

import os
import re

try:
    import streamlit as st
    import theme
except ImportError:
    st = None
    theme = None
import diff_view
import telemetry
import tex
import yaml

from model_runner import redact_config
from utils import (
    decomp_root,
    attempt_dir,
    revision_dir,
    proof_dir,
    list_attempt_dirs,
    list_revision_dirs,
    list_proof_dirs,
    parse_status_md,
    is_survey_complete,
    is_summary_complete,
    proof_succeeded,
    decomp_failed,
    parse_difficulty,
    parse_token_usage,
    read_file,
    file_nonempty,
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


def render_smoke_test(output_dir: str, run_active: bool) -> dict:
    status = parse_smoke_test_status(output_dir)
    if not status["started"]:
        if run_active:
            st.info("Starting pipeline...")
        return status

    if status["finished"]:
        if status["ok"]:
            st.success(
                f"Smoke test **passed** ({status['passed']} checks)"
            )
        else:
            st.error(
                f"Smoke test **failed** ({status['passed']} passed, "
                f"{status['failed']} failed)"
            )
            with st.expander("Smoke Test Log", expanded=True):
                st.code(status["log"], language="text")
    else:
        if run_active:
            st.info("Running smoke tests...")
            with st.expander("Smoke Test Output (live)", expanded=True):
                st.code(status["log"], language="text")

    return status


# ---------------------------------------------------------------------------
# Display helpers (reused shape from archived)
# ---------------------------------------------------------------------------

def _tail_file(path: str, max_bytes: int = 20_000, max_lines: int = 80) -> str:
    if not os.path.exists(path):
        return ""
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            read_from = max(0, size - max_bytes)
            f.seek(read_from)
            raw = f.read().decode("utf-8", errors="replace")
        lines = raw.splitlines()
        if read_from > 0:
            lines = lines[1:]
        return "\n".join(lines[-max_lines:])
    except OSError:
        return ""


def _file_link(path: str, output_dir: str) -> str:
    try:
        return os.path.relpath(path, output_dir)
    except ValueError:
        return path


def _show_file(
    label: str,
    path: str,
    output_dir: str,
    expanded: bool = False,
    as_code: bool = False,
    tail: bool = False,
) -> None:
    if tail:
        content = _tail_file(path)
    else:
        content = read_file(path)
    if not content.strip():
        return
    rel = _file_link(path, output_dir)
    with st.expander(label, expanded=expanded):
        st.caption(f"`{rel}`")
        if as_code:
            st.code(content, language="text")
        else:
            st.markdown(tex.md(content))


def _badge(done: bool, label: str) -> str:
    return theme.status_badge_html(f"{label}: {'Done' if done else 'Pending'}", "ok" if done else "warn")


def _render_run_config(output_dir: str) -> None:
    """Display the run configuration. Older snapshots can contain API keys."""
    path = os.path.join(output_dir, "config_used.yaml")
    content = read_file(path)
    if not content.strip():
        return
    rel = _file_link(path, output_dir)
    with st.expander("Configuration used", expanded=False):
        try:
            config = yaml.safe_load(content)
        except yaml.YAMLError:
            config = None
        if not isinstance(config, dict):
            st.warning("The configuration snapshot must contain a YAML mapping.")
            return
        st.caption(f"Settings applied when the pipeline started (`{rel}`).")
        st.code(yaml.safe_dump(redact_config(config), sort_keys=False), language="yaml")


# ---------------------------------------------------------------------------
# Stage indicator + metrics
# ---------------------------------------------------------------------------

def _render_stage_indicator(scan: dict) -> None:
    """Circular PROGRESS ring + compact 3-stage strip."""
    stage = scan["current_stage"]
    stages = [
        ("Literature Survey", "survey", scan["survey_complete"]),
        ("Decomposition Loop", "decomp_loop", bool(scan["attempts"]) or scan["proof_succeeded"]),
        ("Summary", "summary", scan["summary_complete"]),
    ]
    if stage == "complete":
        pct, ring_title, ring_sub, ring_done = 100, "Complete", "Verified & summarized", True
    elif scan["proof_succeeded"]:
        pct, ring_title, ring_sub, ring_done = 85, "Proof verified", "Writing summary", True
    elif stage == "failed":
        pct, ring_title, ring_sub, ring_done = 100, "Stopped", "No verified proof", False
    elif scan["attempts"]:
        pct, ring_title, ring_sub, ring_done = 55, "Proving", f"{len(scan['attempts'])} attempt(s)", False
    elif scan["survey_complete"]:
        pct, ring_title, ring_sub, ring_done = 30, "Survey done", "Starting decomposition", False
    else:
        pct, ring_title, ring_sub, ring_done = 12, "Surveying", "Literature & difficulty", False

    cells = []
    for label, key, done in stages:
        if stage == "complete":
            cls, state_txt = "done", "Done"
        elif stage == "failed" and key == "decomp_loop":
            cls, state_txt = "failed", "Failed"
        elif stage == key:
            cls, state_txt = "active", "Running…"
        elif done or (stage in ("summary", "complete") and key != "summary"):
            cls, state_txt = "done", "Done"
        else:
            cls, state_txt = "", "Pending"
        dot = theme.spinner_html() if cls == "active" else '<span class="qed-stage-dot"></span>'
        cells.append(
            f'<div class="qed-stage {cls}">'
            f'{dot}'
            f'<span>{label}</span>'
            f'<span class="qed-stage-state">{state_txt}</span>'
            f'</div>'
        )
    st.html(
        '<div style="display:flex;flex-wrap:wrap;align-items:center;gap:0.75rem;margin:0.45rem 0 0.85rem">'
        + theme.progress_ring_html(pct, ring_title, ring_sub, done=ring_done)
        + '<div class="qed-stages" style="flex:1;min-width:18rem;margin:0">' + "".join(cells) + "</div>"
        + "</div>"
    )


def _render_metrics(scan: dict, output_dir: str) -> None:
    u = telemetry.usage_summary(output_dir)
    cols = st.columns(4)
    cols[0].metric("Attempts", len(scan["attempts"]),
                   delta=scan["difficulty"].capitalize() if scan["difficulty"] != "unknown" else None,
                   delta_color="off")
    if u["has_data"] and (u["output_tokens"] or u["cache_read"] or u["cost_usd"]):
        think_note = f"{telemetry.fmt_tokens(u['thinking_tokens'])} thinking" if u["thinking_tokens"] else None
        cols[1].metric("Output Tokens", telemetry.fmt_tokens(u["output_tokens"]),
                       delta=think_note, delta_color="off")
        cols[2].metric("Cache Hit", f"{u['cache_hit_pct']}%" if u["cache_read"] else "—",
                       delta=f"{telemetry.fmt_tokens(u['cache_read'])} read" if u["cache_read"] else None,
                       delta_color="off")
        cols[3].metric("Est. Cost", f"${u['cost_usd']:.2f}",
                       delta=f"{u['calls']} calls · {telemetry.fmt_duration(u['elapsed_s'])}" if u["calls"] else None,
                       delta_color="off")
    else:
        cols[1].metric("Difficulty", scan["difficulty"].capitalize())
        cols[2].metric("Output Tokens", "—")
        cols[3].metric("Est. Cost", "—")


# ---------------------------------------------------------------------------
# Status + history
# ---------------------------------------------------------------------------

def _render_status_and_history(output_dir: str) -> None:
    decomp_status_path = os.path.join(decomp_root(output_dir), "STATUS.md")
    decomp_status = read_file(decomp_status_path).strip()
    if decomp_status:
        rel = _file_link(decomp_status_path, output_dir)
        with st.expander("Decomposition current state", expanded=True):
            st.caption(f"`{rel}`")
            st.markdown(tex.md(decomp_status))

    for sf in (
        os.path.join(output_dir, "literature_survey_log", "AUTO_RUN_STATUS.md"),
        os.path.join(output_dir, "summary_log", "AUTO_RUN_STATUS.md"),
    ):
        content = read_file(sf).strip()
        if content:
            rel = _file_link(sf, output_dir)
            stage_name = "Literature survey status" if "literature_survey" in sf else "Summary status"
            with st.expander(stage_name, expanded=False):
                st.caption(f"`{rel}`")
                st.markdown(tex.md(content))

    history_files = [
        os.path.join(output_dir, "literature_survey_log", "AUTO_RUN_STATUS.md.history"),
        os.path.join(output_dir, "summary_log", "AUTO_RUN_STATUS.md.history"),
    ]
    parts: list[str] = []
    for hf in history_files:
        content = read_file(hf).strip()
        if content:
            parts.append(f"# {_file_link(hf, output_dir)}\n{content}")
    if parts:
        with st.expander("Event History", expanded=False):
            st.code("\n\n".join(parts), language="text")


# ---------------------------------------------------------------------------
# Stage 0: Survey
# ---------------------------------------------------------------------------

def _render_survey(output_dir: str, scan: dict) -> None:
    ri_dir = os.path.join(output_dir, "related_info")
    log_dir = os.path.join(output_dir, "literature_survey_log")
    if not (os.path.isdir(ri_dir) or os.path.isdir(log_dir)):
        return

    st.subheader("Stage 0: Literature Survey")
    _show_file("Difficulty Evaluation",
               os.path.join(ri_dir, "difficulty_evaluation.md"), output_dir)
    _show_file("Related Work",
               os.path.join(ri_dir, "related_work.md"), output_dir)
    _show_file("Survey Error",
               os.path.join(ri_dir, "error_literature_survey.md"), output_dir,
               as_code=True)
    _show_file("Survey Log (tail)",
               os.path.join(log_dir, "AUTO_RUN_LOG.txt"),
               output_dir, as_code=True, tail=True)


# ---------------------------------------------------------------------------
# Stage 1: Attempt → Revision → Proof tree
# ---------------------------------------------------------------------------

def _proof_label(proof: dict, is_current: bool) -> str:
    if is_current:
        return f"Proof {proof['num']} — current"
    if proof["detailed_verification"]:
        return f"Proof {proof['num']} — detailed verified"
    if proof["structural_verification"]:
        return f"Proof {proof['num']} — structural verified"
    if proof["proof_md"]:
        return f"Proof {proof['num']} — written"
    return f"Proof {proof['num']} — empty"


def _render_proof(
    proof: dict,
    output_dir: str,
    is_current: bool,
    prev_proof: tuple[str, str] | None = None,
    proof_tag: str = "",
) -> None:
    label = _proof_label(proof, is_current)
    rel = _file_link(proof["dir"], output_dir)
    with st.expander(label, expanded=is_current):
        checks = theme.checklist_html(
            [
                ("Proof", proof["proof_md"]),
                ("Structural", proof["structural_verification"]),
                ("Detailed", proof["detailed_verification"]),
            ],
            all_done_label="All checks complete",
        )
        c_left, c_right = st.columns([3, 1], vertical_alignment="center")
        c_left.html(
            '<div style="display:flex;flex-wrap:wrap;gap:0.55rem;align-items:center">'
            + checks
            + f'<span class="qed-mono" style="font-size:0.72rem;color:var(--text-dim)">{rel}/</span>'
            + "</div>"
        )
        show_diff = False
        if prev_proof and proof["proof_md"]:
            prev_dir, prev_lbl = prev_proof
            show_diff = c_right.toggle(
                f"Diff vs. {prev_lbl}",
                value=False,
                key=f"diff_tog_{rel}",
                help="Compare changed sections against the previous proof, paired with verifier findings.",
            )
        if show_diff and prev_proof:
            diff_view.render_proof_diff(prev_proof[0], proof["dir"], prev_proof[1], proof_tag or label, key=rel)

        _show_file("Proof",
                   os.path.join(proof["dir"], "proof.md"), output_dir)
        _show_file("Prover Response",
                   os.path.join(proof["dir"], "prover_response.md"), output_dir)
        _show_file("Scratchpad",
                   os.path.join(proof["dir"], "scratchpad.md"), output_dir)
        _show_file("Structural Verification",
                   os.path.join(proof["dir"], "structural_verification.md"), output_dir)
        _show_file("Detailed Verification",
                   os.path.join(proof["dir"], "detailed_verification.md"), output_dir)
        _show_file("Regulator Decision",
                   os.path.join(proof["dir"], "regulator_decision.md"), output_dir)
        for name in proof["error_files"]:
            _show_file(name.replace(".md", "").replace("_", " ").title(),
                       os.path.join(proof["dir"], name),
                       output_dir, as_code=True)


def _render_revision(revision: dict, output_dir: str,
                     current_revision: int | None,
                     current_proof: int | None,
                     prev_map: dict[str, tuple[str, str]],
                     attempt_num: int) -> None:
    is_current_rev = (current_revision is not None
                      and current_revision == revision["num"])
    rel = _file_link(revision["dir"], output_dir)

    label = f"Revision {revision['num']}"
    if is_current_rev:
        label += " — current"
    elif revision["proofs"]:
        label += f" — {len(revision['proofs'])} proof(s)"

    with st.expander(label, expanded=is_current_rev):
        st.caption(f"`{rel}/`")
        if revision["decomposition_yaml"]:
            _show_file("Decomposition YAML",
                       revision["decomposition_yaml"], output_dir,
                       as_code=True)
        if revision["decomposer_response"]:
            _show_file("Decomposer Response",
                       revision["decomposer_response"], output_dir)
        if not revision["proofs"]:
            st.caption("No proofs yet.")
            return
        for proof in revision["proofs"]:
            is_current_proof = (
                is_current_rev
                and current_proof is not None
                and current_proof == proof["num"]
            )
            tag = f"A{attempt_num}·R{revision['num']}·P{proof['num']}"
            _render_proof(proof, output_dir, is_current_proof, prev_map.get(proof["dir"]), tag)


def _render_attempt(attempt: dict, output_dir: str,
                    state: dict,
                    prev_map: dict[str, tuple[str, str]]) -> None:
    is_current = (state["current_attempt"] is not None
                  and state["current_attempt"] == attempt["num"])

    n_rev = len(attempt["revisions"])
    label = f"Attempt {attempt['num']}"
    if is_current:
        label += f" — current ({state['state_label'] or 'in progress'})"
    elif n_rev:
        label += f" — {n_rev} revision(s)"

    rel = _file_link(attempt["dir"], output_dir)
    with st.expander(label, expanded=is_current):
        st.caption(f"`{rel}/`")
        if not attempt["revisions"]:
            st.caption("No revisions yet.")
            return
        for revision in attempt["revisions"]:
            _render_revision(
                revision, output_dir,
                state["current_revision"] if is_current else None,
                state["current_proof"] if is_current else None,
                prev_map,
                attempt["num"],
            )


def _build_prev_proof_map(attempts: list[dict]) -> dict[str, tuple[str, str]]:
    """Map each proof directory to its immediate chronological predecessor ``(dir, short_label)``."""
    prev_map: dict[str, tuple[str, str]] = {}
    last: tuple[str, str] | None = None
    for att in attempts:
        for rev in att["revisions"]:
            for prf in rev["proofs"]:
                if not prf["proof_md"]:
                    continue
                lbl = f"A{att['num']}·R{rev['num']}·P{prf['num']}"
                if last is not None:
                    prev_map[prf["dir"]] = last
                last = (prf["dir"], lbl)
    return prev_map


def _render_decomposition_tree(scan: dict, output_dir: str) -> None:
    if not (scan["attempts"]
            or os.path.isdir(decomp_root(output_dir))):
        return

    st.subheader("Stage 1: Decomposition Loop")

    state = scan["decomposition_state"]
    if not scan["attempts"]:
        st.caption("Decomposition directory exists but no attempts have been written yet.")
    else:
        prev_map = _build_prev_proof_map(scan["attempts"])
        for attempt in scan["attempts"]:
            _render_attempt(attempt, output_dir, state, prev_map)

    decomp_dir = decomp_root(output_dir)
    _show_file("Decomposition Log (tail)",
               os.path.join(decomp_dir, "log.txt"), output_dir,
               as_code=True, tail=True)
    _show_file("Plan History",
               os.path.join(decomp_dir, "plan_history.md"), output_dir)


# ---------------------------------------------------------------------------
# Final outputs
# ---------------------------------------------------------------------------

def _render_final(output_dir: str, scan: dict) -> None:
    st.subheader("Final Outputs")
    if scan["final_proof"].strip():
        proof_path = os.path.join(output_dir, "proof.md")
        rel = _file_link(proof_path, output_dir)
        with st.expander("Final Proof", expanded=scan["pipeline_complete"]):
            st.caption(f"`{rel}`")
            st.markdown(tex.md(scan["final_proof"]))
    _show_file("Proof Effort Summary",
               os.path.join(output_dir, "proof_effort_summary.md"),
               output_dir, expanded=scan["pipeline_complete"])
    _show_file("Summary Error",
               os.path.join(output_dir, "error_proof_effort_summary.md"),
               output_dir, as_code=True)
    if scan["failure_analysis"].strip():
        rel = _file_link(
            os.path.join(decomp_root(output_dir), "failure_analysis.md"),
            output_dir,
        )
        with st.expander("Failure Analysis", expanded=True):
            st.caption(f"`{rel}`")
            st.markdown(tex.md(scan["failure_analysis"]))
    _show_file("Summary Log (tail)",
               os.path.join(output_dir, "summary_log", "AUTO_RUN_LOG.txt"),
               output_dir, as_code=True, tail=True)
    _show_file("Token Usage",
               os.path.join(output_dir, "TOKEN_USAGE.md"),
               output_dir)


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def render_progress(output_dir: str, run_active: bool = False) -> dict:
    """Render the full progress view and return the scan dict."""
    theme.section_header("Progress", "Stages, token usage, proof attempts, and verification reports.")
    scan = scan_progress(output_dir)

    if not scan["exists"]:
        if run_active:
            theme.empty_state("Starting pipeline…", "Initializing the run directory and checking models.")
        else:
            theme.empty_state("Not started yet", "Press Start below to begin the proof search.")
        return scan

    smoke = render_smoke_test(output_dir, run_active)
    # Runs started outside the UI have no smoke-test log: show their progress anyway.
    if smoke["started"] and not smoke["finished"] and run_active:
        return scan
    if smoke["finished"] and not smoke["ok"]:
        return scan

    _render_run_config(output_dir)
    _render_stage_indicator(scan)
    _render_metrics(scan, output_dir)
    _render_status_and_history(output_dir)
    _render_survey(output_dir, scan)
    _render_decomposition_tree(scan, output_dir)
    _render_final(output_dir, scan)

    return scan

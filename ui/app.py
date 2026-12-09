"""QED Decomposition-mode Pipeline UI.

Launch with:  streamlit run ui/app.py
"""

import datetime
import os
import sys

ui_dir = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [ui_dir, os.path.join(os.path.dirname(ui_dir), "code")]

import streamlit as st
from streamlit_autorefresh import st_autorefresh

from utils import (
    DEFAULT_OUTPUT_ROOT,
    read_file,
    write_file,
)
from config_panel import render_config_panel
from progress_monitor import render_progress, scan_progress
from board_panel import render_board
import guidance
import graphs
import ledger
import lemma_bank
import strategies
from ledger_panel import render_ledger
from process_manager import (
    start_pipeline,
    kill_pipeline,
    is_alive,
    get_resume_options,
    prepare_resume,
)


# ---------------------------------------------------------------------------
# Path helpers for human-help files (inside the output dir)
# ---------------------------------------------------------------------------

def _prove_hh_path(out_dir: str) -> str:
    return os.path.join(out_dir, "human_help",
                        "additional_prove_human_help_global.md")


def _brief_path(out_dir: str) -> str:
    return os.path.join(out_dir, "human_help", "strategist_brief.md")


def _verify_hh_path(out_dir: str) -> str:
    return os.path.join(out_dir, "human_help",
                        "additional_verify_rule_global.md")


# ---------------------------------------------------------------------------
# Page config
# ---------------------------------------------------------------------------

st.set_page_config(
    page_title="QED",
    page_icon="Q",
    layout="wide",
)


# ---------------------------------------------------------------------------
# Session state defaults
# ---------------------------------------------------------------------------

_DEFAULTS = {
    "process": None,
    "output_dir": "",
    "problem_text": "",
    "strategist_brief": "",
    "global_prove_hh": "",
    "global_verify_hh": "",
    "run_active": False,
    "show_resume": False,
}
for key, default in _DEFAULTS.items():
    if key not in st.session_state:
        st.session_state[key] = default


# ---------------------------------------------------------------------------
# Auto-refresh while pipeline is running
# ---------------------------------------------------------------------------

if st.session_state.run_active:
    st_autorefresh(interval=4000, key="auto_refresh")
    if not is_alive(st.session_state.process):
        st.session_state.run_active = False
        st.session_state.process = None


# ---------------------------------------------------------------------------
# Sidebar: configuration
# ---------------------------------------------------------------------------

config = render_config_panel()


# ---------------------------------------------------------------------------
# Status: one word for the run, with the numbers that matter
# ---------------------------------------------------------------------------

def _run_status(out: str) -> tuple[str, str, str]:
    """(label, color, detail) of the run in ``out``."""
    if st.session_state.run_active:
        scan = scan_progress(out)
        return "Running", "blue", _status_summary(scan)
    if not out or not os.path.isdir(out) or not os.path.exists(os.path.join(out, "problem.tex")):
        return "Not started", "gray", ""
    if strategies.paused(out):
        return "Paused", "orange", "waiting for you: strategy budget exhausted"
    scan = scan_progress(out)
    if scan["pipeline_complete"]:
        return "Complete", "green", "proof verified and summarized"
    if scan["proof_succeeded"]:
        return "Proof verified", "green", "summary stage pending"
    if scan["decomp_failed"]:
        return "Failed", "red", "retry limits exhausted"
    return "Stopped", "orange", _status_summary(scan)


def _status_summary(scan: dict) -> str:
    state = scan.get("decomposition_state", {})
    coord = " · ".join(f"{name} {val}" for name, val in (
        ("attempt", state.get("current_attempt")), ("revision", state.get("current_revision")),
        ("proof", state.get("current_proof"))) if val is not None)
    return " — ".join(p for p in (state.get("state_label", ""), coord) if p)


def _metrics(out: str) -> list[tuple[str, str, str]]:
    """(label, value, help) for the header strip; empty before a run."""
    if not out or not os.path.isdir(out):
        return []
    m = []
    smap = strategies.load_map(out) if os.path.exists(strategies.map_file(out)) else {}
    if smap.get("strategies"):
        stat = strategies.statuses(out)
        tried = sum(1 for v in stat.values() if v["attempts"])
        live = sum(1 for v in stat.values() if v["status"] in ("active", "viable"))
        m.append(("Strategies", f"{tried} / {len(stat)}", f"tried / in the map; {live} still alive"))
    dec = os.path.join(out, "decomposition")
    n_att = len([d for d in os.listdir(dec) if d.startswith("attempt_")]) if os.path.isdir(dec) else 0
    if n_att:
        m.append(("Attempts", str(n_att), "proof attempts so far, all branches (each pursues one strategy)"))
    try:
        bank = lemma_bank.load(out)
    except Exception:
        bank = []
    if bank:
        ver = sum(1 for l in bank if l.get("status") == "verified")
        m.append(("Bank", f"{ver} / {len(bank)}", "verified entries / all entries (lemmas, partial results, "
                                                   "counterexamples, failed approaches)"))
    calls = ledger.entries(out)
    if calls:
        m.append(("Agent calls", str(len(calls)), "finished agent calls (see the Provenance tab)"))
    return m


# The folder field is rendered further down; read its latest value now so the
# header and the tabs describe the folder the user just typed.
if st.session_state.get("output_dir_input"):
    st.session_state.output_dir = st.session_state.output_dir_input
out_dir = st.session_state.output_dir
label, color, detail = _run_status(out_dir)

head_l, head_r = st.columns([3, 2], vertical_alignment="bottom")
with head_l:
    st.title("QED")
    st.caption("Natural-language proof harness — strategist, provers, verifiers, and a shared bank.")
with head_r:
    with st.container(horizontal=True, horizontal_alignment="right", vertical_alignment="center"):
        st.badge(label, color=color, icon={"Running": ":material/autorenew:",
                                           "Paused": ":material/pause:",
                                           "Complete": ":material/check_circle:",
                                           "Proof verified": ":material/check_circle:",
                                           "Failed": ":material/error:"}.get(label))
        if detail:
            st.caption(detail)

metrics = _metrics(out_dir)
if metrics:
    for col, (name, value, hlp) in zip(st.columns(len(metrics)), metrics):
        col.metric(name, value, help=hlp, border=True)


# ---------------------------------------------------------------------------
# Setup: output directory, problem, brief, guidance
# ---------------------------------------------------------------------------

started = bool(out_dir and os.path.exists(os.path.join(out_dir, "problem.tex")))
setup = st.expander("Problem, brief & guidance", expanded=not started) if started else st.container(border=True)

with setup:
    if not started:
        st.markdown("#### Set up a run")
        st.caption("Write the problem, optionally tell the strategist how you see it, then start the run. "
                   "Model and architecture settings are in the sidebar.")
    default_out = os.path.join(DEFAULT_OUTPUT_ROOT, datetime.datetime.now().strftime("run_%Y%m%d_%H%M%S"))
    dir_col, load_col = st.columns([4, 1], vertical_alignment="bottom")
    with dir_col:
        output_dir = st.text_input(
            "Run folder", value=st.session_state.output_dir or default_out, key="output_dir_input",
            disabled=st.session_state.run_active, autocomplete="off",
            help="Every file of the run lives here. Open an existing folder to watch or resume that run.")
    with load_col:
        load_clicked = st.button("Open Run", disabled=st.session_state.run_active, use_container_width=True)
    st.session_state.output_dir = output_dir

    if load_clicked:
        out = st.session_state.output_dir
        if out and os.path.isdir(out):
            existing_problem = os.path.join(out, "problem.tex")
            if os.path.exists(existing_problem):
                loaded = read_file(existing_problem)
                if loaded.strip():
                    st.session_state.problem_text = loaded
                    st.session_state.problem_input = loaded
            st.session_state.global_prove_hh = read_file(_prove_hh_path(out))
            st.session_state.prove_hh_input = st.session_state.global_prove_hh
            st.session_state.global_verify_hh = read_file(_verify_hh_path(out))
            st.session_state.verify_hh_input = st.session_state.global_verify_hh
            st.session_state.strategist_brief = read_file(_brief_path(out))
            st.session_state.brief_input = st.session_state.strategist_brief
            st.rerun()
        else:
            st.warning("That folder does not exist. Check the path, or press Start Run to create it.")

    p_col, b_col = st.columns([3, 2])
    with p_col:
        problem_text = st.text_area(
            "1 · Problem statement (LaTeX)", value=st.session_state.problem_text, height=220,
            key="problem_input", disabled=st.session_state.run_active or started,
            placeholder="\\begin{theorem} Every planar graph is 4-colorable. \\end{theorem}…",
            help="Locked once the run starts. To change it, use a new run folder.")
        st.session_state.problem_text = problem_text
    _brief_locked = st.session_state.run_active or bool(
        st.session_state.output_dir and os.path.exists(
            os.path.join(st.session_state.output_dir, "strategies", "strategies.yaml")))
    with b_col:
        st.session_state.strategist_brief = st.text_area(
            "2 · Brief for the strategist (optional)", value=st.session_state.strategist_brief,
            height=220, key="brief_input", disabled=_brief_locked,
            placeholder="Your view of the problem, routes to include or avoid, attempts known to fail…",
            help="Read with the problem before the strategy map is written. Locked once the map exists; "
                 "after that, use Guidance (the strategist reads it when expanding).")

    with st.expander("3 · Guidance (optional, editable during the run)", expanded=False):
        st.caption("A saved change applies from each agent's next call and is announced on the board.")
        g_prove, g_verify = st.columns(2)
        prove_hh = g_prove.text_area(
            "For the decomposer, provers and regulator", value=st.session_state.global_prove_hh,
            height=150, key="prove_hh_input")
        st.session_state.global_prove_hh = prove_hh
        verify_hh = g_verify.text_area(
            "Rules for the verifiers", value=st.session_state.global_verify_hh, height=150,
            key="verify_hh_input")
        st.session_state.global_verify_hh = verify_hh
        _out = st.session_state.output_dir
        if _out and os.path.isdir(_out):
            g1, g2 = st.columns([1, 3], vertical_alignment="center")
            if g1.button("Save Guidance", use_container_width=True,
                         help="Writes both texts; agents read them at their next call."):
                changed = [k for k, txt in (("prove", prove_hh), ("verify", verify_hh))
                           if guidance.save(_out, k, txt)]
                st.toast("Saved: " + ", ".join(guidance.LABELS[k] for k in changed)
                         if changed else "Nothing changed since the last save.")
            versions = guidance.history(_out, "prove") + guidance.history(_out, "verify")
            if versions:
                g2.caption(f"{len(versions)} earlier version(s) kept in human_help/history/.")


# ---------------------------------------------------------------------------
# Actions
# ---------------------------------------------------------------------------

c_run, c_stop, c_resume, _sp = st.columns([1.2, 1, 1, 2.8])
run_clicked = c_run.button("Continue Run" if started else "Start Run", type="primary",
                           icon=":material/play_arrow:", disabled=st.session_state.run_active,
                           use_container_width=True,
                           help="Picks up where this run stopped (finished work is kept)." if started
                           else "Starts a new run in the run folder.")
stop_clicked = False
with c_stop.popover("Stop Run", icon=":material/stop:", disabled=not st.session_state.run_active,
                    use_container_width=True):
    st.markdown("Stop the run? Agent calls in flight are cancelled. Everything finished so far is kept "
                "and you can resume later.")
    stop_clicked = st.button("Stop Run Now", type="primary", key="stop_confirm")
with c_resume.popover("Resume…", icon=":material/replay:",
                      disabled=st.session_state.run_active or not started, use_container_width=True):
    options = get_resume_options(out_dir) if started else []
    if options:
        labels = [o["label"] for o in options]
        choice = st.selectbox("Resume from", labels, key="resume_choice")
        selected = options[labels.index(choice)]
        st.caption("Later work after this point is discarded.")
        if st.button("Resume Run", type="primary", key="resume_go"):
            prepare_resume(out_dir, selected)
            problem_file = os.path.join(out_dir, "problem.tex")
            if not os.path.exists(problem_file):
                write_file(problem_file, st.session_state.problem_text)
            write_file(_prove_hh_path(out_dir), st.session_state.global_prove_hh)
            write_file(_verify_hh_path(out_dir), st.session_state.global_verify_hh)
            st.session_state.process = start_pipeline(problem_file, out_dir, config)
            st.session_state.run_active = True
            st.rerun()
    else:
        st.caption("No resume points in this run folder yet.")

if run_clicked:
    if not st.session_state.problem_text.strip():
        st.error("Write the problem statement first (step 1), then press Start Run.")
        st.stop()
    out_dir = st.session_state.output_dir
    os.makedirs(out_dir, exist_ok=True)
    problem_file = os.path.join(out_dir, "problem.tex")
    write_file(problem_file, st.session_state.problem_text)
    if not os.path.exists(os.path.join(out_dir, "strategies", "strategies.yaml")):
        write_file(_brief_path(out_dir), st.session_state.strategist_brief)
    # Initial guidance: written quietly (the board starts with it in place).
    guidance.save(out_dir, "prove", st.session_state.global_prove_hh, notify=False)
    guidance.save(out_dir, "verify", st.session_state.global_verify_hh, notify=False)
    st.session_state.process = start_pipeline(problem_file, out_dir, config)
    st.session_state.run_active = True
    st.rerun()

if stop_clicked:
    kill_pipeline(st.session_state.process)
    st.session_state.run_active = False
    st.session_state.process = None
    st.rerun()


# ---------------------------------------------------------------------------
# Paused run: the strategy budget is exhausted and the pipeline waits for you
# ---------------------------------------------------------------------------

_pause = strategies.paused(out_dir) if out_dir and os.path.isdir(out_dir) else None
if _pause and not st.session_state.run_active:
    with st.container(border=True):
        st.markdown(f"#### :orange[Paused — strategy budget exhausted]")
        st.markdown(f"{_pause.get('reason', '')}. No strategy has produced a verified proof yet. "
                    "Read the report, add guidance if you like, then continue or stop.")
        with st.expander("Exhaustion report", expanded=False):
            st.markdown(read_file(_pause.get("report", "")) or "(report missing)")
        c1, c2, c3 = st.columns([1, 1, 2], vertical_alignment="bottom")
        extra = c1.number_input("More strategies", 0, 50, 3, key="pause_extra")
        expand = c2.checkbox("New EXPAND round", value=True, key="pause_expand",
                             help="The strategist proposes new routes and may reopen blocked ones.")
        b1, b2 = c3.columns(2)
        if b1.button("Continue Run", type="primary", key="pause_continue", use_container_width=True):
            strategies.request_continue(out_dir, extra, expand)
            st.session_state.process = start_pipeline(os.path.join(out_dir, "problem.tex"), out_dir, config)
            st.session_state.run_active = True
            st.rerun()
        if b2.button("Stop Here", key="pause_stop", use_container_width=True):
            os.remove(strategies.pause_file(out_dir))
            st.rerun()


# ---------------------------------------------------------------------------
# Monitoring
# ---------------------------------------------------------------------------

tabs = st.tabs(["Progress", "Board", "Strategies", "Project Graph", "Provenance", "Pipeline", "Agents"])
if not started:
    for t in tabs:
        with t:
            st.info("Nothing to show yet. Set up the run above and press Start Run, or open an existing "
                    "run folder.")
else:
    tab_progress, tab_board, tab_strat, tab_proof, tab_ledger, tab_pipeline, tab_agents = tabs
    with tab_progress:
        render_progress(out_dir, run_active=st.session_state.run_active)
    with tab_board:
        render_board(out_dir)
    with tab_strat:
        graphs.render_strategies(out_dir)
    with tab_proof:
        graphs.render_project_graph(out_dir)
    with tab_ledger:
        render_ledger(out_dir)
    with tab_pipeline:
        graphs.render_pipeline(out_dir, config)
    with tab_agents:
        graphs.render_comm(out_dir)

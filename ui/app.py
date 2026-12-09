"""QED UI: projects in the sidebar, the project's constellation in the middle,
one input bar at the bottom.

Launch with:  streamlit run ui/app.py   (or double-click start_ui.cmd)
"""

import os
import sys

ui_dir = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [ui_dir, os.path.join(os.path.dirname(ui_dir), "code")]

import streamlit as st
from streamlit_autorefresh import st_autorefresh

from utils import read_file, write_file
from config_panel import render_config_panel
from progress_monitor import render_progress
from board_panel import render_board
import constellation
import guidance
import graphs
import ledger
import lemma_bank
import projects
import strategies
from ledger_panel import render_ledger
from process_manager import start_pipeline, get_resume_options, prepare_resume

st.set_page_config(page_title="QED", page_icon="Q", layout="wide", initial_sidebar_state="expanded")

st.html("""<style>
:root { --ease-out: cubic-bezier(0.23, 1, 0.32, 1); --mono: "JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
.block-container { padding-top: 1.2rem; padding-bottom: 1rem; }
/* Pressables answer the press. */
.stButton button, [data-testid="stPopover"] button { transition: transform 160ms var(--ease-out), background-color 160ms ease, border-color 160ms ease; }
.stButton button:active, [data-testid="stPopover"] button:active { transform: scale(0.97); }
/* Sidebar: a quiet list of projects. */
section[data-testid="stSidebar"] .stButton button { justify-content: flex-start; text-align: left; width: 100%; min-height: 0; padding: 0.42rem 0.6rem; }
section[data-testid="stSidebar"] .stButton button p { text-align: left; }
section[data-testid="stSidebar"] [data-testid="stButtonGroup"] button { padding: 0.15rem 0.5rem; min-height: 0; font-size: 0.75rem; }
section[data-testid="stSidebar"] [data-testid="stButtonGroup"] > div { flex-wrap: nowrap; }
section[data-testid="stSidebar"] .qed-brand { font-family: var(--mono); font-size: 1.05rem; letter-spacing: 0.04em; color: #E4E6EB; }
section[data-testid="stSidebar"] .qed-section { font-family: var(--mono); font-size: 0.68rem; letter-spacing: 0.12em; text-transform: uppercase; color: #7d8596; margin: 0.6rem 0 -0.4rem; }
.qed-row-meta { font-family: var(--mono); font-size: 0.7rem; color: #7d8596; margin: -0.85rem 0 0.25rem 0.62rem; pointer-events: none; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.qed-row-meta.on { color: #a9b4c8; }
/* The input bar: isolated, centred, with its chips underneath. */
[data-testid="stBottomBlockContainer"] { max-width: 820px; margin: 0 auto; padding-bottom: 0.9rem; }
[data-testid="stBottomBlockContainer"] [data-testid="stSelectbox"] label, [data-testid="stBottomBlockContainer"] .stButton { font-family: var(--mono); }
[data-testid="stBottomBlockContainer"] [data-baseweb="select"] > div { min-height: 30px; font-family: var(--mono); font-size: 0.75rem; }
[data-testid="stBottomBlockContainer"] .stButton button { min-height: 30px; padding: 0 0.8rem; font-size: 0.78rem; }
.qed-hero { text-align: center; margin-top: 22vh; }
.qed-hero h1 { font-family: var(--mono); font-weight: 500; font-size: 2.6rem; letter-spacing: 0.06em; margin: 0; }
.qed-hero p { font-family: var(--mono); color: #8b93a3; font-size: 0.9rem; }
.qed-title { font-family: var(--mono); font-size: 1rem; color: #E4E6EB; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.qed-sub { font-family: var(--mono); font-size: 0.72rem; color: #7d8596; }
@media (prefers-reduced-motion: reduce) { .stButton button:active, [data-testid="stPopover"] button:active { transform: none; } }
</style>""")

for key, default in {"project": None, "view": "Graph"}.items():
    st.session_state.setdefault(key, default)

out = st.session_state.project
if out and not os.path.isdir(out):
    out = st.session_state.project = None

STATUS_COLOR = {"Running": "blue", "Paused": "orange", "Stopped": "gray", "Not started": "gray",
                "Failed": "red", "Proof verified": "green", "Complete": "green"}
STATUS_ICON = {"Running": ":material/autorenew:", "Paused": ":material/pause:", "Failed": ":material/error:",
               "Proof verified": ":material/check_circle:", "Complete": ":material/check_circle:"}
VIEWS = ["Graph", "Progress", "Board", "Strategies", "Provenance", "Pipeline", "Agents"]


def open_project(path):
    st.session_state.project = path
    st.session_state.view = "Graph"


# ---------------------------------------------------------------------------
# Sidebar: projects
# ---------------------------------------------------------------------------

with st.sidebar:
    st.html('<div class="qed-brand">QED</div>')
    if st.button("New project", icon=":material/add:", type="tertiary", key="new_project"):
        open_project(None)
        st.rerun()
    query = st.text_input("Search projects", placeholder="Search…", label_visibility="collapsed",
                          icon=":material/search:", key="project_query")
    group = st.segmented_control("Show", ["All", "Running", "Open", "Proved"], default="All",
                                 label_visibility="collapsed", key="project_filter") or "All"
    st.html('<div class="qed-section">Projects</div>')
    rows = []
    for d in projects.all_dirs():
        nm, stt = projects.name(d), projects.status(d)
        if query and query.lower() not in (nm + " " + projects.statement(d)).lower():
            continue
        if group != "All" and projects.STATUS_GROUP.get(stt) != group.lower():
            continue
        rows.append((projects.last_change(d), d, nm, stt))
    rows.sort(reverse=True)
    if not rows:
        st.caption("No projects match." if (query or group != "All") else "No projects yet.")
    for ts, d, nm, stt in rows:
        current = out and os.path.abspath(d) == os.path.abspath(out)
        if st.button(nm, key=f"proj_{d}", type="secondary" if current else "tertiary", help=nm if len(nm) > 34 else None):
            open_project(d)
            st.rerun()
        st.html(f'<div class="qed-row-meta{" on" if current else ""}">{stt} · {projects.ago(ts)}</div>')
    st.divider()
    if st.button("Settings", icon=":material/settings:", type="tertiary", key="defaults_btn",
                 help="Default settings for new projects"):
        st.session_state.project, st.session_state.view = None, "Defaults"
        st.rerun()

running = bool(out) and projects.running(out)
if running:
    st_autorefresh(interval=4000, key="auto_refresh")


def start_run(path: str) -> None:
    cfg = projects.config(path)
    proc = start_pipeline(os.path.join(path, "problem.tex"), path, cfg)
    projects.save_pid(path, proc.pid)


# ---------------------------------------------------------------------------
# Default settings page
# ---------------------------------------------------------------------------

def settings_page(title: str, base: dict, on_save, note: str) -> None:
    st.markdown(f"### {title}")
    st.caption(note)
    box = st.container()
    cfg = render_config_panel(box, base)
    if st.button("Save settings", type="primary", icon=":material/save:", key="save_settings"):
        on_save(cfg)
        st.toast("Settings saved.")


if not out and st.session_state.view == "Defaults":
    settings_page("Default settings", projects.defaults(), projects.save_defaults,
                  "New projects start from these. Each project keeps its own copy, changed in its own settings.")
    st.stop()


# ---------------------------------------------------------------------------
# No project: start one from the input bar
# ---------------------------------------------------------------------------

if not out:
    st.html('<div class="qed-hero"><h1>QED</h1><p>State a theorem to start a project.</p></div>')
    with st.columns([1, 2, 1])[1]:
        with st.popover("Open a folder from another place", icon=":material/folder_open:", width="stretch"):
            path = st.text_input("Run folder", placeholder="D:/…/my_run", key="external_path")
            if st.button("Add to projects", key="external_add"):
                if projects.add_external(path):
                    open_project(os.path.abspath(path))
                    st.rerun()
                st.error("No problem.tex in that folder.")
    text = st.chat_input("State a theorem — plain text or LaTeX…", key="new_problem")
    if text and text.strip():
        open_project(projects.create(text))
        st.toast("Project created. Add a brief or guidance in the input bar, then press Start.")
        st.rerun()
    st.stop()


# ---------------------------------------------------------------------------
# A project
# ---------------------------------------------------------------------------

status = projects.status(out)
# Top: the views bar. Whatever view is picked unfolds below it, above the input bar.
with st.container(horizontal=True, vertical_alignment="center"):
    view = st.segmented_control("View", VIEWS + ["Settings"], key="view", label_visibility="collapsed",
                                format_func=lambda v: ":material/settings:" if v == "Settings" else v)
    st.space("stretch")
    st.badge(status, color=STATUS_COLOR.get(status, "gray"), icon=STATUS_ICON.get(status))
st.html(f'<div class="qed-title">{projects.name(out)}</div>')
view = view or "Graph"

# Paused: the strategy budget is exhausted and the pipeline waits for you.
_pause = strategies.paused(out)
if _pause and not running:
    with st.container(border=True):
        st.markdown("#### :orange[Paused — strategy budget exhausted]")
        st.markdown(f"{_pause.get('reason', '')}. No strategy has produced a verified proof yet. "
                    "Read the report, add guidance if you like, then continue or stop.")
        with st.expander("Exhaustion report", expanded=False):
            st.markdown(read_file(_pause.get("report", "")) or "(report missing)")
        c1, c2, c3 = st.columns([1, 1, 2], vertical_alignment="bottom")
        extra = c1.number_input("More strategies", 0, 50, 3, key="pause_extra")
        expand = c2.checkbox("New EXPAND round", value=True, key="pause_expand",
                             help="The strategist proposes new routes and may reopen blocked ones.")
        b1, b2 = c3.columns(2)
        if b1.button("Continue Run", type="primary", key="pause_continue", width="stretch"):
            strategies.request_continue(out, extra, expand)
            start_run(out)
            st.rerun()
        if b2.button("Stop Here", key="pause_stop", width="stretch"):
            os.remove(strategies.pause_file(out))
            st.rerun()

started = os.path.isdir(os.path.join(out, "decomposition")) or os.path.isdir(os.path.join(out, "related_info"))
map_exists = os.path.exists(os.path.join(out, "strategies", "strategies.yaml"))

if view == "Graph":
    constellation.render(out, height=620)
    calls, bank = ledger.entries(out), []
    try:
        bank = lemma_bank.load(out)
    except Exception:
        pass
    stat = strategies.statuses(out) if map_exists else {}
    bits = [f"{sum(1 for v in stat.values() if v['attempts'])}/{len(stat)} strategies tried" if stat else "",
            f"{sum(1 for l in bank if l.get('status') == 'verified')}/{len(bank)} bank entries verified" if bank else "",
            f"{len(calls)} agent calls" if calls else ""]
    st.html(f'<div class="qed-sub">{" · ".join(b for b in bits if b) or "Not started yet"}</div>')
elif view == "Progress":
    render_progress(out, run_active=running)
elif view == "Board":
    render_board(out)
elif view == "Strategies":
    graphs.render_strategies(out)
elif view == "Provenance":
    render_ledger(out)
elif view == "Pipeline":
    graphs.render_pipeline(out, projects.config(out))
elif view == "Agents":
    graphs.render_comm(out)
elif view == "Settings":
    st.markdown("### Project settings")
    name_col, save_col = st.columns([4, 1], vertical_alignment="bottom")
    new_name = name_col.text_input("Name", value=projects.name(out), key=f"name_{out}")
    if save_col.button("Rename", width="stretch", key="rename"):
        projects.rename(out, new_name)
        st.rerun()
    st.text_input("Folder", value=os.path.abspath(out), disabled=True, key=f"folder_{out}",
                  help="Every file of the project lives here.")
    if os.name == "nt" and st.button("Show in Explorer", icon=":material/folder_open:", key="reveal"):
        os.startfile(os.path.abspath(out))
    with st.expander("Problem statement", expanded=False):
        st.code(read_file(os.path.join(out, "problem.tex")), language="latex")
    brief_path = os.path.join(out, "human_help", "strategist_brief.md")
    with st.expander("Brief and guidance", expanded=False):
        brief = st.text_area("Brief for the strategist", value=read_file(brief_path), height=140,
                             disabled=map_exists or running, key=f"brief_{out}",
                             help="Read before the strategy map is written; locked once the map exists.")
        g1, g2 = st.columns(2)
        prove = g1.text_area("Guidance for the decomposer, provers and regulator",
                             value=guidance.read(out, "prove"), height=140, key=f"gp_{out}")
        verify = g2.text_area("Rules for the verifiers", value=guidance.read(out, "verify"), height=140,
                              key=f"gv_{out}")
        if st.button("Save brief and guidance", key="save_guidance"):
            if not map_exists:
                write_file(brief_path, brief)
            changed = [k for k, t in (("prove", prove), ("verify", verify)) if guidance.save(out, k, t)]
            st.toast("Saved." + (" Agents read it at their next call." if changed else ""))
    with st.expander("Resume from an earlier point", expanded=False):
        options = get_resume_options(out) if started else []
        if options and not running:
            labels = [o["label"] for o in options]
            choice = st.selectbox("Resume from", labels, key="resume_choice")
            st.caption("Later work after this point is discarded.")
            if st.button("Resume Run", type="primary", key="resume_go"):
                prepare_resume(out, options[labels.index(choice)])
                start_run(out)
                st.rerun()
        else:
            st.caption("Stop the run first." if running else "No resume points yet.")
    st.divider()
    settings_page("Run settings", projects.config(out), lambda c: projects.save_config(out, c),
                  "Models, tiers and architecture for this project only. Saved settings apply at the next "
                  "start or continue. The chips under the input bar change the main ones quickly.")


# ---------------------------------------------------------------------------
# The input bar and its chips
# ---------------------------------------------------------------------------

with st.bottom:
    msg = st.chat_input("Guide the agents — read at their next call…" if started
                        else "Brief for the strategist (optional), then press Start…", key=f"bar_{out}")
    cfg = projects.config(out)
    q = projects.quick(cfg)

    def _chip(field):
        val = st.session_state[f"chip_{field}_{out}"]
        projects.save_config(out, projects.apply_quick(projects.config(out), **{field: val}))

    with st.container(horizontal=True, vertical_alignment="center", gap="small"):
        models = list(projects.MODELS) + ([q["model"]] if q["model"] not in projects.MODELS else [])
        st.selectbox("Model", models, index=models.index(q["model"]), key=f"chip_model_{out}", on_change=_chip,
                     args=("model",), label_visibility="collapsed", width=130, disabled=running)
        efforts = list(projects.EFFORTS) + ([q["effort"]] if q["effort"] not in projects.EFFORTS else [])
        st.selectbox("Effort", efforts, index=efforts.index(q["effort"]), key=f"chip_effort_{out}", on_change=_chip,
                     args=("effort",), label_visibility="collapsed", width=100, disabled=running)
        st.selectbox("Branches", [1, 2, 3, 4], index=min(q["branches"], 4) - 1, key=f"chip_branches_{out}",
                     on_change=_chip, args=("branches",), label_visibility="collapsed", width=110,
                     format_func=lambda b: f"{b} branch" + ("es" if b > 1 else ""), disabled=running)
        st.space("stretch")
        if running:
            with st.popover("Stop", icon=":material/stop:"):
                st.markdown("Stop the run? Agent calls in flight are cancelled; finished work is kept and "
                            "you can continue later.")
                if st.button("Stop now", type="primary", key="stop_confirm"):
                    projects.kill(out)
                    st.rerun()
        else:
            if st.button("Continue" if started else "Start", type="primary", icon=":material/play_arrow:",
                         key="run_btn", help="Picks up where the run stopped (finished work is kept)."
                         if started else "Starts the run with this project's settings."):
                start_run(out)
                st.rerun()

if msg and msg.strip():
    if not map_exists:
        bp = os.path.join(out, "human_help", "strategist_brief.md")
        write_file(bp, (read_file(bp).rstrip() + "\n\n" if read_file(bp).strip() else "") + msg.strip() + "\n")
    if started:
        old = guidance.read(out, "prove")
        guidance.save(out, "prove", (old.rstrip() + "\n\n" if old.strip() else "") + msg.strip() + "\n")
    st.toast("Added to the strategist's brief." if not started else "Sent — agents read it at their next call.")

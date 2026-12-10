"""QED UI: projects in the sidebar, the project's constellation in the middle,
one input bar at the bottom.

Launch with:  streamlit run ui/app.py   (or double-click start_ui.cmd)
"""

import html as html_lib
import json
import os
import sys

ui_dir = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [ui_dir, os.path.join(os.path.dirname(ui_dir), "code")]

import streamlit as st
import streamlit.components.v1 as components
from streamlit_autorefresh import st_autorefresh

from utils import read_file, write_file
from config_panel import render_config_panel
from progress_monitor import render_progress
from board_panel import render_board
import board
import constellation
import guidance
import graphs
import agents_panel
import ledger
import lemma_bank
import projects
import strategies
import tex
import events
from widgets import model_wheel, notify, render_toasts, save_button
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
[data-testid="stBottomBlockContainer"] { max-width: 1080px; margin: 0 auto; padding: 1rem 24px 20px; }
/* Sidebar footer (Settings) pinned to the bottom, level with the last row under the pills. */
section[data-testid="stSidebar"] [data-testid="stSidebarContent"] { display: flex; flex-direction: column; }
section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] { flex: 1 0 auto; display: flex; flex-direction: column; padding-bottom: 20px !important; }
section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] > div { flex: 1 0 auto; display: flex; flex-direction: column; }
section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] > div > [data-testid="stVerticalBlock"] { flex: 1 0 auto; }
section[data-testid="stSidebar"] [data-testid="stLayoutWrapper"]:has(> .st-key-sb_footer) { margin-top: auto; padding-top: 0; border-top: 1px solid #2A2F3A; }
/* Its line sits level with the top edge of the chips, the button fills the chips' height. */
section[data-testid="stSidebar"] .st-key-defaults_btn button { height: 39px; padding-top: 0; padding-bottom: 0; align-items: center; }
[data-testid="stBottomBlockContainer"] [data-testid="stSelectbox"] label, [data-testid="stBottomBlockContainer"] .stButton { font-family: var(--mono); }
[data-testid="stBottomBlockContainer"] [data-baseweb="select"] > div { min-height: 30px; font-family: var(--mono); font-size: 0.75rem; }
[data-testid="stBottomBlockContainer"] .stButton button { min-height: 30px; padding: 0 0.8rem; font-size: 0.78rem; }
/* Prompt pills: rounded fields with a small mono caption. */
[data-testid="stBottomBlockContainer"] [data-testid="stForm"] { border: 0; padding: 0; }
[data-testid="stBottomBlockContainer"] [data-testid="stTextArea"] label p { font-family: var(--mono); font-size: 0.64rem; letter-spacing: 0.12em; text-transform: uppercase; color: #7d8596; }
[data-testid="stBottomBlockContainer"] [data-testid="stTextArea"] [data-baseweb="textarea"] { border-radius: 16px; background: #1A1D24; border-color: #2A2F3A; transition: border-color 160ms ease; }
[data-testid="stBottomBlockContainer"] [data-testid="stTextArea"] [data-baseweb="textarea"]:focus-within { border-color: #7AA2F7; }
[data-testid="stBottomBlockContainer"] [data-testid="stTextArea"] textarea { padding: 0.55rem 0.9rem; font-size: 0.9rem; }
[data-testid="stBottomBlockContainer"] [data-testid="stFormSubmitButton"] button { border-radius: 999px; min-height: 38px; width: 38px; padding: 0; }
/* Markdown tables (they keep LaTeX typeset): compact, header stays in view. */
[data-testid="stMarkdownContainer"] table { font-size: 0.82rem; width: 100%; }
[data-testid="stMarkdownContainer"] td { vertical-align: top; overflow-wrap: break-word; }
[data-testid="stMarkdownContainer"] thead th { position: sticky; top: 0; background: #1A1D24; z-index: 1; }
/* Metric values: room for descenders at any zoom (Streamlit clips them). */
[data-testid="stMetricValue"] > div { line-height: 1.3; overflow: visible; padding-bottom: 0.1em; }
/* The theorem once the run started: whole, scrolling when long. */
.qed-pill-ro { border: 1px solid #2A2F3A; border-radius: 16px; background: #15181E; color: #C9CED8; padding: 0.5rem 0.9rem; font-size: 0.88rem; line-height: 1.55; white-space: pre-wrap; overflow-wrap: anywhere; max-height: 9.5em; overflow-y: auto; overscroll-behavior: contain; }
.qed-attached { font-family: var(--mono); font-size: 0.7rem; color: #7d8596; margin-top: -0.6rem; }
/* Chips: tiny mono caption over each select. */
.st-key-chips_row [data-testid="stWidgetLabel"] p { font-family: var(--mono); font-size: 0.6rem; letter-spacing: 0.1em; text-transform: uppercase; color: #7d8596; }
.st-key-chips_row [data-testid="stWidgetLabel"] { min-height: 0; margin-bottom: 2px; }
/* Model + effort of one tier read as one control: joined edges. */
/* The run button matches the chips' height. */
.st-key-chips_row .stButton button, .st-key-chips_row [data-testid="stPopover"] button { height: 40px; }
/* Attachments: a slim drop row under the brief. */
[data-testid="stBottomBlockContainer"] [data-testid="stFileUploader"] { margin-top: -0.5rem; }
[data-testid="stBottomBlockContainer"] [data-testid="stFileUploaderDropzone"] { padding: 0.25rem 0.6rem; border-radius: 12px; background: transparent; border: 1px dashed #2A2F3A; min-height: 0; }
[data-testid="stBottomBlockContainer"] [data-testid="stFileUploaderDropzone"] button { min-height: 26px; padding: 0 0.7rem; font-size: 0.75rem; }
[data-testid="stBottomBlockContainer"] [data-testid="stFileUploaderDropzoneInstructions"] span { display: none; }
[data-testid="stBottomBlockContainer"] [data-testid="stFileUploaderDropzoneInstructions"] > div::after { content: "Attach papers or notes for the strategist"; font-family: var(--mono); font-size: 0.7rem; color: #7d8596; }
.qed-pill-cap { font-family: var(--mono); font-size: 0.64rem; letter-spacing: 0.12em; text-transform: uppercase; color: #7d8596; margin-bottom: 0.25rem; }
/* @-mention menu (opens above the pill, from its caret). */
.qed-mention { position: fixed; z-index: 1000; display: none; max-height: 300px; overflow-y: auto; min-width: 260px; max-width: 360px; background: #1A1D24; border: 1px solid #2A2F3A; border-radius: 10px; padding: 4px; box-shadow: 0 8px 28px rgba(0,0,0,.45); font-family: var(--mono); font-size: 0.78rem; transform-origin: bottom left; animation: qed-pop 140ms var(--ease-out); }
.qed-mention div { display: flex; gap: 10px; justify-content: space-between; padding: 5px 9px; border-radius: 7px; cursor: pointer; color: #E4E6EB; }
.qed-mention div span { color: #7d8596; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.qed-mention div.on { background: #24365E; }
/* KaTeX preview of the pill being typed in. */
.qed-tex { position: fixed; z-index: 999; display: none; box-sizing: border-box; overflow: auto; background: #15181E; border: 1px solid #2A2F3A; border-radius: 14px; padding: 8px 14px 10px; box-shadow: 0 8px 28px rgba(0,0,0,.45); color: #E4E6EB; font-size: 0.95rem; line-height: 1.6; animation: qed-pop 140ms var(--ease-out); }
.qed-tex-cap { font-family: var(--mono); font-size: 0.62rem; letter-spacing: 0.12em; text-transform: uppercase; color: #7d8596; margin-bottom: 2px; }
.qed-tex-body { white-space: pre-wrap; overflow-wrap: anywhere; }
.qed-tex .katex-display { margin: 0.4em 0; overflow-x: auto; overflow-y: hidden; }
@keyframes qed-pop { from { opacity: 0; transform: scale(0.97); } }
@media (prefers-reduced-motion: reduce) { .qed-mention { animation: none; } }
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

STATUS_COLOR = {"Running": "blue", "Waiting for quota": "orange", "Paused": "orange", "Stopped": "gray", "Not started": "gray",
                "Failed": "red", "Usage limit": "orange", "No proof": "gray",
                "Proof verified": "green", "Complete": "green"}
STATUS_ICON = {"Running": ":material/autorenew:", "Waiting for quota": ":material/schedule:", "Paused": ":material/pause:", "Failed": ":material/error:",
               "Usage limit": ":material/hourglass_empty:",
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
    with st.container(key="sb_footer"):   # pinned to the bottom, level with the pills (CSS)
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

def save_guidance(out: str, run_active: bool) -> bool:
    """Save the brief and guidance boxes; toast says exactly when each change takes effect."""
    ss = st.session_state
    brief_changed = save_brief(out, ss.get(f"brief_{out}", ""), [])
    changed = [k for k, t in (("prove", ss.get(f"gp_{out}", "")), ("verify", ss.get(f"gv_{out}", "")))
               if guidance.save(out, k, t)]
    if not (brief_changed or changed):
        return False
    when = "at their next call" if run_active else "when you start or continue the run"
    if changed:
        who = " and ".join({"prove": "decomposer, provers and regulator", "verify": "verifiers"}[k] for k in changed)
        notify("Guidance saved", f"The {who} read it {when}; each agent reads these files at every call.",
               {"tone": "ok"})
    if brief_changed:
        notify("Brief saved",
               ("Before the composer's next plan (a new attempt or a revision), the librarian moves any "
                "notes for the provers or rules for the verifiers out of it. " if run_active else
                "When the run starts or continues, the librarian sorts it first. ")
               + "The strategist reads the rest the next time it maps routes: at the start, when the "
                 "strategies run out, or when progress stalls.", {"tone": "ok"}, seconds=12)
    return True


def settings_page(title: str, base: dict, on_save, note: str) -> None:
    st.markdown(f"### {title}")
    st.caption(note)
    box = st.container()
    cfg = render_config_panel(box, base)
    if st.button("Save settings", type="primary", icon=":material/save:", key="save_settings"):
        on_save(cfg)
        notify("Settings saved.")


if not out and st.session_state.view == "Defaults":
    settings_page("Default settings", projects.defaults(), projects.save_defaults,
                  "New projects start from these. Each project keeps its own copy, changed in its own settings.")
    render_toasts()
    st.stop()


GUIDE_LABEL = "Guidance for the agents"
MENTION_HANDLES = [
    ("all", "every agent"), ("architect", "strategist, decomposer, key prover, regulator"),
    ("provers", "key, detail and single prover"), ("verifiers", "structural and detailed verifier"),
    ("worker", "detail and single prover"), ("strategist", "the strategy map"),
    ("strategy_judge", "verdicts on strategies"), ("decomposer", "writes the plans"),
    ("key_prover", "key steps"), ("detail_prover", "routine steps"), ("single_prover", "whole proofs"),
    ("regulator", "decides after a failure"), ("structural_verifier", "checks the plan's logic"),
    ("detailed_verifier", "checks every step"), ("literature_survey", "related work"),
    ("proof_summary", "final write-up"), ("manager", "the orchestrator"),
]

# Autocomplete @handles in the guidance pill (runs in the page itself).
# st.html drops <script> here, so a zero-height component installs the menu in
# the page (its iframe shares the page's origin).
_MENTION_JS = """<script>
(function (window, document) {
  if (window.__qedMention) return; window.__qedMention = true;
  const HTMLTextAreaElement = window.HTMLTextAreaElement, Event = window.Event;
  const HANDLES = %s, LABEL = %s;
  const menu = document.createElement("div"); menu.className = "qed-mention"; document.body.appendChild(menu);
  // Typing @ shows the names; Tab / Shift+Tab cycle them in place (shell style).
  let ta = null, start = -1, items = [], sel = -1, own = false;
  const close = () => { menu.style.display = "none"; start = -1; sel = -1; };
  const setValue = (el, v) => { Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set.call(el, v);
    el.dispatchEvent(new Event("input", {bubbles: true})); };
  function render() {
    menu.innerHTML = items.map(([n, d], i) => `<div data-i="${i}" class="${i === sel ? "on" : ""}">@${n}<span>${d}</span></div>`).join("");
    const on = menu.querySelector(".on"); if (on) on.scrollIntoView({block: "nearest"});
    const r = ta.getBoundingClientRect();
    menu.style.left = r.left + "px"; menu.style.bottom = (window.innerHeight - r.top + 6) + "px"; menu.style.display = "block";
  }
  // Write candidate i over the word after "@" and keep the list open.
  function put(i) { sel = i; const [n] = items[i], v = ta.value, caret = ta.selectionStart;
    own = true; setValue(ta, v.slice(0, start) + n + v.slice(caret)); own = false;
    const at = start + n.length; ta.setSelectionRange(at, at); render(); ta.focus(); }
  document.addEventListener("input", e => {
    const t = e.target; if (own || !(t instanceof HTMLTextAreaElement) || t.getAttribute("aria-label") !== LABEL) return;
    const m = t.value.slice(0, t.selectionStart).match(/(^|[^\\w@])@(\\w*)$/);
    if (!m) { close(); return; }
    ta = t; start = t.selectionStart - m[2].length; const q = m[2].toLowerCase();
    items = HANDLES.filter(([n]) => n.startsWith(q) || n.includes("_" + q));
    if (!items.length) { close(); return; } sel = -1; render();
  }, true);
  document.addEventListener("keydown", e => {
    if (menu.style.display !== "block" || e.target !== ta) return;
    const n = items.length;
    if (e.key === "Tab") put(e.shiftKey ? (sel <= 0 ? n - 1 : sel - 1) : (sel + 1) %% n);
    else if (e.key === "Escape") close();
    else { if (e.key === " " || e.key === "Enter") close(); return; }
    e.preventDefault(); e.stopPropagation();
  }, true);
  menu.addEventListener("mousedown", e => { const d = e.target.closest("[data-i]"); if (d) { e.preventDefault(); put(+d.dataset.i); close(); } });
  document.addEventListener("focusout", e => { if (e.target === ta) window.setTimeout(close, 120); }, true);
})(window.parent, window.parent.document);
</script>""" % (json.dumps(MENTION_HANDLES), json.dumps(GUIDE_LABEL))


# Live KaTeX preview of whatever is typed in a pill, shown above the pill (or
# below, when there is more room there). KaTeX loads once from jsDelivr.
KATEX = "https://cdn.jsdelivr.net/npm/katex@0.16.11/dist"
_PREVIEW_JS = """<script>
(function (window, document) {
  if (window.__qedPreview) return; window.__qedPreview = true;
  const BASE = %s, PILLS = '[data-testid="stBottomBlockContainer"] textarea';
  const css = document.createElement("link"); css.rel = "stylesheet"; css.href = BASE + "/katex.min.css"; document.head.appendChild(css);
  const load = src => new window.Promise((ok, no) => { const s = document.createElement("script"); s.src = src;
    s.onload = ok; s.onerror = no; document.head.appendChild(s); });
  const ready = load(BASE + "/katex.min.js").then(() => load(BASE + "/contrib/auto-render.min.js")).catch(() => null);
  const box = document.createElement("div"); box.className = "qed-tex"; document.body.appendChild(box);
  const DELIMS = [{left: "$$", right: "$$", display: true}, {left: "\\\\[", right: "\\\\]", display: true},
                  {left: "$", right: "$", display: false}, {left: "\\\\(", right: "\\\\)", display: false}];
  const ENV = /\\\\(begin|end)\\{(theorem|lemma|proposition|corollary|conjecture|claim|definition|remark|proof)\\*?\\}/g;
  const isTex = t => /\\$|\\\\[a-zA-Z]|\\\\\\(|\\\\\\[/.test(t);
  let cur = null;
  function hide() { box.style.display = "none"; cur = null; }
  function place(ta) {
    const r = ta.getBoundingClientRect(), h = box.offsetHeight, above = r.top - 8, below = window.innerHeight - r.bottom - 8;
    box.style.left = r.left + "px"; box.style.width = r.width + "px";
    const menu = document.querySelector(".qed-mention"), menuOn = menu && menu.style.display === "block";
    if (!menuOn && (above >= h || above >= below)) { box.style.top = ""; box.style.bottom = (window.innerHeight - r.top + 8) + "px"; box.style.maxHeight = Math.max(80, above - 8) + "px"; }
    else { box.style.bottom = ""; box.style.top = (r.bottom + 8) + "px"; box.style.maxHeight = Math.max(80, below - 8) + "px"; }
  }
  async function show(ta) {
    const text = ta.value;
    if (!isTex(text)) { hide(); return; }
    await ready; if (!window.katex || !window.renderMathInElement) { hide(); return; }
    let src = text.replace(ENV, (m, be, env) => be === "begin" ? "\\n" + env[0].toUpperCase() + env.slice(1) + ". " : "\\n").trim();
    box.innerHTML = '<div class="qed-tex-cap">Preview</div><div class="qed-tex-body"></div>';
    const body = box.lastChild; body.textContent = src;
    const hasDelims = /\\$|\\\\\\(|\\\\\\[/.test(src);
    if (hasDelims) window.renderMathInElement(body, {delimiters: DELIMS, throwOnError: false, errorColor: "#F7768E"});
    else { try { window.katex.render(src, body, {displayMode: true, throwOnError: false, errorColor: "#F7768E"}); } catch (e) {} }
    cur = ta; box.style.display = "block"; place(ta);
  }
  let t = null;
  const later = ta => { window.clearTimeout(t); t = window.setTimeout(() => show(ta), 60); };
  document.addEventListener("input", e => { if (e.target.matches && e.target.matches(PILLS)) later(e.target); }, true);
  document.addEventListener("focusin", e => { if (e.target.matches && e.target.matches(PILLS)) later(e.target); }, true);
  document.addEventListener("focusout", e => { if (e.target === cur) window.setTimeout(() => { if (document.activeElement !== cur) hide(); }, 150); }, true);
  document.addEventListener("keydown", e => { if (e.key === "Escape" && cur) hide(); }, true);
  window.addEventListener("resize", () => cur && place(cur));
  // The read-only theorem pill: render its math too.
  const ro = () => ready.then(() => { if (!window.renderMathInElement) return;
    document.querySelectorAll(".qed-pill-ro:not([data-tex])").forEach(el => { el.dataset.tex = "1";
      window.renderMathInElement(el, {delimiters: DELIMS, throwOnError: false}); }); });
  // Graphviz labels: typeset the math of each SVG text in place (a foreignObject over it).
  const NS = "http://www.w3.org/2000/svg";
  const svgMath = () => ready.then(() => { if (!window.renderMathInElement) return;
    document.querySelectorAll('[data-testid="stGraphVizChart"] svg text:not([data-tex])').forEach(t => {
      const s = t.textContent;
      if (!(s.split("$").length > 2 || s.indexOf("\\\\(") >= 0)) { t.dataset.tex = "0"; return; }
      const b = t.getBBox(); if (!b.width) return;          // hidden (closed expander): retry later
      t.dataset.tex = "1";
      const anchor = t.getAttribute("text-anchor") || "start";
      const w = Math.max(b.width + 16, 40), h = b.height + 8;
      const x = anchor === "middle" ? b.x + b.width / 2 - w / 2 : anchor === "end" ? b.x + b.width - w : b.x;
      const fo = document.createElementNS(NS, "foreignObject");
      for (const [k, v] of [["x", x], ["y", b.y - 4], ["width", w], ["height", h], ["overflow", "visible"]]) fo.setAttribute(k, v);
      const d = document.createElement("div"); d.textContent = s;
      d.style.cssText = "white-space:nowrap;text-align:" + (anchor === "middle" ? "center" : anchor === "end" ? "right" : "left")
        + ";font-family:" + (t.getAttribute("font-family") || "sans-serif") + ";font-size:" + (t.getAttribute("font-size") || 14)
        + "px;font-weight:" + (t.getAttribute("font-weight") || "normal")
        + ";color:" + (t.getAttribute("fill") || "#E4E6EB") + ";line-height:" + h + "px";
      fo.appendChild(d); t.parentNode.insertBefore(fo, t); t.style.display = "none";
      window.renderMathInElement(d, {delimiters: DELIMS, throwOnError: false});
    }); });
  new window.MutationObserver(() => { ro(); svgMath(); }).observe(document.body, {childList: true, subtree: true}); ro(); svgMath();
})(window.parent, window.parent.document);
</script>""" % json.dumps(KATEX)


BRIEF_FILES = "## Attached files"


def brief_text(raw: str) -> str:
    """The brief as the user wrote it, without the list of attachments."""
    return raw.split(BRIEF_FILES, 1)[0].rstrip()


def attachments(out_dir) -> list[str]:
    d = os.path.join(out_dir, "human_help", "brief_files") if out_dir else ""
    return sorted(os.listdir(d)) if d and os.path.isdir(d) else []


def save_brief(out_dir, text: str, files) -> bool:
    """Write the brief and any new attachments; returns True if anything changed."""
    d = os.path.join(out_dir, "human_help", "brief_files")
    for f in files or []:
        os.makedirs(d, exist_ok=True)
        name = os.path.basename(f.name).replace("..", "_")
        with open(os.path.join(d, name), "wb") as fh:
            fh.write(f.getbuffer())
    have = attachments(out_dir)
    body = text.strip()
    if have:
        body += ("\n\n" if body else "") + BRIEF_FILES + "\n\nRead these files (in this project) before mapping the routes:\n\n" \
            + "\n".join(f"- {os.path.join(d, h)}" for h in have)
    path = os.path.join(out_dir, "human_help", "strategist_brief.md")
    new = body + "\n" if body else ""
    if new == read_file(path):
        return False
    write_file(path, new)
    return True


BRIEF_HELP = ("Read by the strategist when it maps routes: at the start, when the strategies run out, "
              "and when progress stalls. The librarian (a cheap model) first moves any guidance for the "
              "decomposer, provers and regulator, and any rules for the verifiers, into those boxes under "
              "Settings › Brief and guidance; the rest stays here. Editable during the run: a change is "
              "sorted before the composer's next plan.")


CHIP_HELP = {
    **{t: d + " Left: model, Claude, Gemini (via agy) or GPT (via codex), or type a model id; the "
              "provider follows the model. Right: thinking effort, with the levels that provider takes "
              "(older Claude models take fewer: 4.6 no xhigh, Haiku 4.5 none)." for t, d in projects.TIERS.items()},
    "effort": "Thinking effort for this tier's agents. Older models take fewer levels "
              "(4.6: no xhigh; Haiku 4.5: none).",
    "branches": "How many strategies are attempted at the same time, each on its own proof line. "
                "The first verified proof stops the others; cost grows with the number.",
}


def chips(load, save, key: str, disabled: bool = False) -> None:
    """Quick settings under the pills: the model wheel (Role | Model | Effort) in a
    popover, and how many strategies run at once.
    ``load()`` gives the current config, ``save(cfg)`` stores it."""
    cfg = load()
    q = projects.quick(cfg)

    def _pick(role, field, value):
        try:
            save(projects.apply_quick(load(), **{role if field == "model" else f"{role}_effort": value}))
        except ValueError as e:
            notify("Model not changed", str(e), {"tone": "bad"})

    def _branches():
        save(projects.apply_quick(load(), branches=st.session_state[f"chip_branches_{key}"]))

    models = list(projects.CATALOG)
    roles = []
    for r, desc in projects.ROLES.items():
        if q[r] not in models:
            models.append(q[r])
        prov = q[f"{r}_provider"]
        effs = list(projects.efforts(prov, q[f"{r}_model_id"], cfg))
        if q[f"{r}_effort"] not in effs:
            effs.append(q[f"{r}_effort"])
        roles.append({"id": r, "label": r.capitalize(), "model": q[r], "model_id": q[f"{r}_model_id"],
                      "effort": q[f"{r}_effort"],
                      "efforts": [[e, projects.effort_label(prov, e)] for e in effs], "help": desc})
    # The button names the models in use: "Opus 5.5 ×3 · Haiku 5.5"
    used = [q[r] for r in projects.ROLES]
    label = " · ".join(f"{m} ×{used.count(m)}" if used.count(m) > 1 else m for m in dict.fromkeys(used))
    with st.popover(label, icon=":material/tune:", disabled=disabled, key=f"wheel_pop_{key}",
                    help="Model and effort per role. Scroll or click a column; the role on the left "
                         "picks whose model and effort you change. Double-click the model to type any model id."):
        model_wheel(f"wheel_{key}", roles, models, disabled, _pick)
    st.selectbox("Strategies", [1, 2, 3, 4], index=min(q["branches"], 4) - 1, key=f"chip_branches_{key}",
                 on_change=_branches, width=120, disabled=disabled, help=CHIP_HELP["branches"],
                 format_func=lambda b: "1 at a time" if b == 1 else f"{b} in parallel")


def pills(out_dir):
    """Two prompt pills: the theorem and the brief. Once the run starts the
    theorem is shown read-only; once the strategy map exists the second pill
    talks to the agents (guidance, with @mentions) instead of the strategist.
    Returns (submitted, theorem or None, second pill, map exists)."""
    has_run = bool(out_dir) and (os.path.isdir(os.path.join(out_dir, "decomposition"))
                                 or os.path.isdir(os.path.join(out_dir, "related_info")))
    has_map = bool(out_dir) and os.path.exists(os.path.join(out_dir, "strategies", "strategies.yaml"))
    brief_file = os.path.join(out_dir, "human_help", "strategist_brief.md") if out_dir else ""
    with st.form(f"pills_{out_dir or 'new'}", border=False, clear_on_submit=has_map):
        components.html(_PREVIEW_JS, height=0)
        if has_run:
            stmt = html_lib.escape(projects.statement(out_dir))
            st.html(f'<div class="qed-pill-cap">Theorem</div><div class="qed-pill-ro" title="{stmt}">{stmt}</div>')
            thm = None
        else:
            thm = st.text_area("Theorem", value=read_file(os.path.join(out_dir, "problem.tex")) if out_dir else "",
                               placeholder="State a theorem — plain text or LaTeX…", height=68,
                               key=f"pill_thm_{out_dir}")
        left, right = st.columns([30, 1], vertical_alignment="bottom", gap="small")
        if has_map:
            components.html(_MENTION_JS, height=0)
            second = left.text_area(GUIDE_LABEL, height=68, key=f"pill_guide_{out_dir}",
                                    placeholder="Type @ to address one agent; otherwise every prover reads it…")
        else:
            second = left.text_area("Brief for the strategist (optional)",
                                    value=brief_text(read_file(brief_file)) if out_dir else "", height=68,
                                    placeholder="How you see the problem, routes to try or avoid… Notes for the "
                                                "provers or rules for the verifiers can go here too.",
                                    key=f"pill_brief_{out_dir}", help=BRIEF_HELP)
        sent = right.form_submit_button("", icon=":material/arrow_upward:", type="primary",
                                        help="Send (Ctrl+Enter)")
        files = []
        if not has_map:
            have = attachments(out_dir)
            files = st.file_uploader("Attach files to the brief", accept_multiple_files=True,
                                     key=f"pill_files_{out_dir}", label_visibility="collapsed",
                                     help="Papers, notes or earlier attempts. They are saved in the project "
                                          "and the strategist reads them before mapping routes.")
            if have:
                st.html('<div class="qed-attached">Attached: ' + ", ".join(html_lib.escape(h) for h in have) + "</div>")
    return sent, thm, second, has_map, files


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
    if "new_cfg" not in st.session_state:
        st.session_state.new_cfg = projects.defaults()
    with st.bottom:
        sent, thm, brief, _, files = pills(None)
        with st.container(horizontal=True, vertical_alignment="bottom", gap="xsmall", key="chips_row"):
            chips(lambda: st.session_state.new_cfg, lambda c: st.session_state.update(new_cfg=c), "new")
    if sent:
        if not (thm or "").strip():
            notify("Write the theorem first.")
        else:
            new = projects.create(thm, cfg=st.session_state.pop("new_cfg"))
            if brief.strip() or files:
                save_brief(new, brief, files)
            open_project(new)
            notify("Project created with these settings. Press Start when ready.")
            st.rerun()
    render_toasts()
    st.stop()


# ---------------------------------------------------------------------------
# A project
# ---------------------------------------------------------------------------

status = projects.status(out)
events.check(out)   # what changed since the last rerun, as toasts
# Top: the views bar. Whatever view is picked unfolds below it, above the input bar.
with st.container(horizontal=True, vertical_alignment="center"):
    view = st.segmented_control("View", VIEWS + ["Settings"], key="view", label_visibility="collapsed",
                                format_func=lambda v: ":material/settings:" if v == "Settings" else v)
    st.space("stretch")
    if running:   # the heartbeat: is the run alive, and how many agents are working
        st.html(agents_panel._CSS + agents_panel.heartbeat_html(projects.heartbeat(out, alive=True), compact=True)
                .replace('class="qa-hb"', 'class="qa-hb" style="margin:0;font-size:12.5px"'))
    st.badge(status, color=STATUS_COLOR.get(status, "gray"), icon=STATUS_ICON.get(status))
st.html(f'<div class="qed-title">{projects.name(out)}</div>')
view = view or "Graph"

# Paused: the strategy budget is exhausted and the pipeline waits for you.
_pause = strategies.paused(out)
if _pause and not running:
    with st.container(border=True):
        st.markdown("#### :orange[Paused — strategy budget exhausted]")
        st.markdown(tex.md(_pause.get('reason', '')) + f". No strategy has produced a verified proof yet. "
                    "Read the report, add guidance if you like, then continue or stop.")
        with st.expander("Exhaustion report", expanded=False):
            st.markdown(tex.md(read_file(_pause.get("report", ""))) or "(report missing)")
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
    constellation.render(out, height=520)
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
    agents_panel.render(out, projects.config(out))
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
        st.markdown(tex.md(read_file(os.path.join(out, "problem.tex"))))
        st.code(read_file(os.path.join(out, "problem.tex")), language="latex")
    brief_path = os.path.join(out, "human_help", "strategist_brief.md")
    with st.expander("Brief and guidance", expanded=False):
        st.text_area("Brief for the strategist", value=brief_text(read_file(brief_path)), height=140,
                     key=f"brief_{out}", help=BRIEF_HELP)
        if attachments(out):
            st.caption("Attached: " + ", ".join(attachments(out)))
        g1, g2 = st.columns(2)
        g1.text_area("Guidance for the decomposer, provers and regulator",
                     value=guidance.read(out, "prove"), height=140, key=f"gp_{out}")
        g2.text_area("Rules for the verifiers", value=guidance.read(out, "verify"), height=140, key=f"gv_{out}")
        save_button(f"save_guidance_{out}", "Save", lambda: save_guidance(out, running))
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
    sent, thm, second, has_map, files = pills(out)
    with st.container(horizontal=True, vertical_alignment="bottom", gap="xsmall", key="chips_row"):
        chips(lambda: projects.config(out), lambda c: projects.save_config(out, c), out, disabled=running)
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

if sent:
    notes = []
    problem_file = os.path.join(out, "problem.tex")
    if thm is not None and thm.strip() and thm != read_file(problem_file):
        write_file(problem_file, thm if "\\begin{" in thm else f"\\begin{{theorem}}\n{thm.strip()}\n\\end{{theorem}}\n")
        notes.append("theorem")
    if has_map:
        text = second.strip()
        if text and board.mentions(text):
            board.post(out, "human", text)   # reaches each @agent at its next call
            notes.append("message to " + ", ".join("@" + h for h in board.mentions(text)))
        elif text:
            old = guidance.read(out, "prove")
            guidance.save(out, "prove", (old.rstrip() + "\n\n" if old.strip() else "") + text + "\n")
            notes.append("guidance for the provers (read at their next call)")
    else:
        if save_brief(out, second, files):
            notes.append("brief" + (f" and {len(files)} file(s)" if files else ""))
    notify("Saved: " + ", ".join(notes) + "." if notes else "Nothing changed.")

render_toasts()

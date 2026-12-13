"""QED UI: projects in the sidebar, the active view in the middle,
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
import hitl
import agents_panel
import ledger
import lemma_bank
import projects
import strategies
import telemetry
import tex
import theme
import events
from widgets import copy_pill, inline_title, model_wheel, notify, render_toasts, save_button, ui_slider
from ledger_panel import render_ledger
from process_manager import start_pipeline, get_resume_options, prepare_resume

st.set_page_config(page_title="QED", page_icon="Q", layout="wide", initial_sidebar_state="expanded")

_ui_scale = projects.ui_scale()
theme.inject(ui_scale=_ui_scale)

for key, default in {"project": None, "view": "Graph", "last_view": "Graph", "top_nav": "Graph"}.items():
    st.session_state.setdefault(key, default)

out = st.session_state.project
if out and not os.path.isdir(out):
    out = st.session_state.project = None

STATUS_TONE = {
    "Running": "accent",
    "Waiting for quota": "warn",
    "Awaiting approval": "accent",
    "Paused": "warn",
    "Stopped": "neutral",
    "Not started": "neutral",
    "Failed": "bad",
    "Usage limit": "warn",
    "No proof": "neutral",
    "Proof verified": "ok",
    "Complete": "ok",
}
VIEWS = ["Graph", "Progress", "Board", "Strategies", "Provenance", "Pipeline", "Agents"]


def open_project(path) -> None:
    st.session_state.project = path
    st.session_state.view = "Graph"
    st.session_state.last_view = "Graph"


# ---------------------------------------------------------------------------
# Sidebar: projects
# ---------------------------------------------------------------------------

with st.sidebar:
    st.html('<div class="qed-brand">QED</div>')
    if st.button("New project", icon=":material/add:", type="tertiary", key="new_project"):
        open_project(None)
        st.rerun()
    query = st.text_input("Search projects", placeholder="Search…  ( / )", label_visibility="collapsed",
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
    else:
        with st.container(key="sb_projects"):
            for idx, (ts, d, nm, stt) in enumerate(rows):
                current = bool(out) and os.path.abspath(d) == os.path.abspath(out)
                row_key = "proj_on" if current else f"proj_off_{idx}"
                with st.container(key=row_key):
                    if st.button(nm, key=f"proj_{d}", type="secondary" if current else "tertiary",
                                 help=nm if len(nm) > 30 else None):
                        open_project(d)
                        st.rerun()
                    st.html(
                        f'<div class="qed-row-meta{" on" if current else ""}">'
                        f'{html_lib.escape(stt)} · {html_lib.escape(projects.ago(ts))}</div>'
                    )
    in_defaults = (not out) and st.session_state.view == "Defaults"
    with st.container(key="sb_footer"):
        if st.button("Settings", icon=":material/settings:", type="tertiary",
                     key="defaults_btn_on" if in_defaults else "defaults_btn_off",
                     help="Interface preferences and default settings for new projects"):
            st.session_state.project = None
            st.session_state.view = "Defaults"
            st.rerun()

running = bool(out) and projects.running(out)
if running:
    st_autorefresh(interval=4000, key="auto_refresh")


def start_run(path: str) -> None:
    cfg = projects.config(path)
    proc = start_pipeline(os.path.join(path, "problem.tex"), path, cfg)
    projects.save_pid(path, proc.pid)


# ---------------------------------------------------------------------------
# Settings helpers
# ---------------------------------------------------------------------------

def save_guidance(out: str, run_active: bool) -> bool:
    """Save the brief and guidance boxes; keep result toasts concise."""
    ss = st.session_state
    brief_changed = save_brief(out, ss.get(f"brief_{out}", ""), [])
    changed = [k for k, t in (("prove", ss.get(f"gp_{out}", "")), ("verify", ss.get(f"gv_{out}", "")))
               if guidance.save(out, k, t)]
    if not (brief_changed or changed):
        return False
    when = "at their next call" if run_active else "on the next run"
    if changed:
        who = " and ".join({"prove": "decomposer, provers and regulator", "verify": "verifiers"}[k] for k in changed)
        notify("Guidance saved", f"Read by {who} {when}.", {"tone": "ok"})
    if brief_changed:
        notify("Brief saved", f"The librarian sorts it and routes notes {when}.", {"tone": "ok"}, seconds=6)
    return True


def settings_page(title: str, base: dict, on_save, note: str, key_prefix: str) -> None:
    theme.section_header(title, note)
    box = st.container()
    cfg = render_config_panel(box, base)

    def _save() -> bool:
        on_save(cfg)
        notify("Settings saved", "Applied cleanly.", {"tone": "ok"}, seconds=4)
        return True

    save_button(f"save_settings_{key_prefix}", "Save settings", _save)


if not out and st.session_state.view == "Defaults":
    theme.section_header("Interface", "Scales typography and spacing globally via root rem.")

    def _on_scale(pct: float) -> None:
        projects.save_ui_scale(pct / 100.0)
        st.rerun()

    ui_slider("ui_scale_slider", round(_ui_scale * 100), 80, 125, 5, "%", _on_scale)
    st.divider()
    settings_page(
        "Default run settings",
        projects.defaults(),
        projects.save_defaults,
        "New projects start from these defaults. Each project keeps its own copy.",
        key_prefix="defaults",
    )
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

# Autocomplete @handles in the guidance pill, anchored adjacent to trigger
# and clamped inside window.visualViewport with popMenu enter/exit motion.
_MENTION_JS = """<script>
(function (window, document) {
  if (window.__qedMention) return; window.__qedMention = true;
  const HTMLTextAreaElement = window.HTMLTextAreaElement, Event = window.Event;
  const HANDLES = %s, LABEL = %s;
  const menu = document.createElement("div"); menu.className = "qed-mention"; document.body.appendChild(menu);
  let ta = null, start = -1, items = [], sel = -1, own = false;
  const isOpen = () => menu.classList.contains("open");
  const close = () => { menu.classList.remove("open", "has-sel"); start = -1; sel = -1; };
  const setValue = (el, v) => {
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set.call(el, v);
    el.dispatchEvent(new Event("input", {bubbles: true}));
  };
  function place() {
    if (!ta) return;
    const r = ta.getBoundingClientRect();
    const vv = window.visualViewport;
    const vw = vv ? vv.width : window.innerWidth;
    const vh = vv ? vv.height : window.innerHeight;
    const ox = vv ? vv.offsetLeft : 0;
    const oy = vv ? vv.offsetTop : 0;
    const mw = Math.min(368, Math.max(256, menu.offsetWidth || 280));
    const left = Math.max(ox + 8, Math.min(r.left, ox + vw - mw - 8));
    menu.style.left = left + "px";
    const above = r.top - oy - 12;
    const below = oy + vh - r.bottom - 12;
    if (above >= 140 || above >= below) {
      menu.style.top = "";
      menu.style.bottom = (window.innerHeight - r.top + 6) + "px";
      menu.style.maxHeight = Math.max(100, Math.min(288, above)) + "px";
      menu.style.transformOrigin = "bottom left";
    } else {
      menu.style.bottom = "";
      menu.style.top = (r.bottom + 6) + "px";
      menu.style.maxHeight = Math.max(100, Math.min(288, below)) + "px";
      menu.style.transformOrigin = "top left";
    }
  }
  function render() {
    menu.innerHTML = items.map(([n, d], i) => `<div data-i="${i}" class="${i === sel ? "on" : ""}">@${n}<span>${d}</span></div>`).join("");
    menu.classList.toggle("has-sel", sel >= 0);
    menu.classList.add("open");
    place();
    const on = menu.querySelector(".on"); if (on) on.scrollIntoView({block: "nearest"});
  }
  function put(i) {
    sel = i; const [n] = items[i], v = ta.value, caret = ta.selectionStart;
    own = true; setValue(ta, v.slice(0, start) + n + v.slice(caret)); own = false;
    const at = start + n.length; ta.setSelectionRange(at, at); render(); ta.focus();
  }
  document.addEventListener("input", e => {
    const t = e.target; if (own || !(t instanceof HTMLTextAreaElement) || t.getAttribute("aria-label") !== LABEL) return;
    const m = t.value.slice(0, t.selectionStart).match(/(^|[^\\w@])@(\\w*)$/);
    if (!m) { close(); return; }
    ta = t; start = t.selectionStart - m[2].length; const q = m[2].toLowerCase();
    items = HANDLES.filter(([n]) => n.startsWith(q) || n.includes("_" + q));
    if (!items.length) { close(); return; } sel = -1; render();
  }, true);
  document.addEventListener("keydown", e => {
    if (!isOpen() || e.target !== ta) return;
    const n = items.length;
    if (e.key === "Tab") put(e.shiftKey ? (sel <= 0 ? n - 1 : sel - 1) : (sel + 1) %% n);
    else if (e.key === "Escape") close();
    else { if (e.key === " " || e.key === "Enter") close(); return; }
    e.preventDefault(); e.stopPropagation();
  }, true);
  menu.addEventListener("mousedown", e => { const d = e.target.closest("[data-i]"); if (d) { e.preventDefault(); put(+d.dataset.i); close(); } });
  document.addEventListener("focusout", e => { if (e.target === ta) window.setTimeout(close, 120); }, true);
  if (window.visualViewport) window.visualViewport.addEventListener("resize", () => isOpen() && place());
  window.addEventListener("resize", () => isOpen() && place());
})(window.parent, window.parent.document);
</script>""" % (json.dumps(MENTION_HANDLES), json.dumps(GUIDE_LABEL))


# Live KaTeX preview anchored to active pill and clamped to window.visualViewport
# with snappy popMenu enter and exit transitions.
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
  function hide() { box.classList.remove("open"); cur = null; }
  function place(ta) {
    const r = ta.getBoundingClientRect();
    const vv = window.visualViewport;
    const vw = vv ? vv.width : window.innerWidth;
    const vh = vv ? vv.height : window.innerHeight;
    const ox = vv ? vv.offsetLeft : 0;
    const oy = vv ? vv.offsetTop : 0;
    const w = Math.min(r.width, vw - 16);
    const left = Math.max(ox + 8, Math.min(r.left, ox + vw - w - 8));
    box.style.left = left + "px"; box.style.width = w + "px";
    const h = box.offsetHeight || 120;
    const above = r.top - oy - 12, below = oy + vh - r.bottom - 12;
    const menu = document.querySelector(".qed-mention"), menuOn = menu && menu.classList.contains("open");
    if (!menuOn && (above >= h || above >= below)) {
      box.style.top = ""; box.style.bottom = (window.innerHeight - r.top + 8) + "px";
      box.style.maxHeight = Math.max(80, above - 8) + "px";
      box.style.transformOrigin = "bottom center";
    } else {
      box.style.bottom = ""; box.style.top = (r.bottom + 8) + "px";
      box.style.maxHeight = Math.max(80, below - 8) + "px";
      box.style.transformOrigin = "top center";
    }
  }
  async function show(ta) {
    const text = ta.value;
    if (!isTex(text)) { hide(); return; }
    await ready; if (!window.katex || !window.renderMathInElement) { hide(); return; }
    let src = text.replace(ENV, (m, be, env) => be === "begin" ? "\\n" + env[0].toUpperCase() + env.slice(1) + ". " : "\\n").trim();
    box.innerHTML = '<div class="qed-tex-cap">Preview</div><div class="qed-tex-body"></div>';
    const body = box.lastChild; body.textContent = src;
    const hasDelims = /\\$|\\\\\\(|\\\\\\[/.test(src);
    if (hasDelims) window.renderMathInElement(body, {delimiters: DELIMS, throwOnError: false, errorColor: "#FF6B6B"});
    else { try { window.katex.render(src, body, {displayMode: true, throwOnError: false, errorColor: "#FF6B6B"}); } catch (e) {} }
    cur = ta; box.classList.add("open"); place(ta);
  }
  let t = null;
  const later = ta => { window.clearTimeout(t); t = window.setTimeout(() => show(ta), 60); };
  document.addEventListener("input", e => { if (e.target.matches && e.target.matches(PILLS)) later(e.target); }, true);
  document.addEventListener("focusin", e => { if (e.target.matches && e.target.matches(PILLS)) later(e.target); }, true);
  document.addEventListener("focusout", e => { if (e.target === cur) window.setTimeout(() => { if (document.activeElement !== cur) hide(); }, 150); }, true);
  document.addEventListener("keydown", e => { if (e.key === "Escape" && cur) hide(); }, true);
  if (window.visualViewport) window.visualViewport.addEventListener("resize", () => cur && place(cur));
  window.addEventListener("resize", () => cur && place(cur));
  const ro = () => ready.then(() => { if (!window.renderMathInElement) return;
    document.querySelectorAll(".qed-pill-ro:not([data-tex])").forEach(el => { el.dataset.tex = "1";
      window.renderMathInElement(el, {delimiters: DELIMS, throwOnError: false}); }); });
  const NS = "http://www.w3.org/2000/svg";
  const svgMath = () => ready.then(() => { if (!window.renderMathInElement) return;
    document.querySelectorAll('[data-testid="stGraphVizChart"] svg text:not([data-tex])').forEach(t => {
      const s = t.textContent;
      if (!(s.split("$").length > 2 || s.indexOf("\\\\(") >= 0)) { t.dataset.tex = "0"; return; }
      const b = t.getBBox(); if (!b.width) return;
      t.dataset.tex = "1";
      const anchor = t.getAttribute("text-anchor") || "start";
      const w = Math.max(b.width + 16, 40), h = b.height + 8;
      const x = anchor === "middle" ? b.x + b.width / 2 - w / 2 : anchor === "end" ? b.x + b.width - w : b.x;
      const fo = document.createElementNS(NS, "foreignObject");
      for (const [k, v] of [["x", x], ["y", b.y - 4], ["width", w], ["height", h], ["overflow", "visible"]]) fo.setAttribute(k, v);
      const d = document.createElement("div"); d.textContent = s;
      d.style.cssText = "white-space:nowrap;text-align:" + (anchor === "middle" ? "center" : anchor === "end" ? "right" : "left")
        + ";font-family:" + (t.getAttribute("font-family") || "Open Sans, sans-serif") + ";font-size:" + (t.getAttribute("font-size") || 14)
        + "px;font-weight:" + (t.getAttribute("font-weight") || "normal")
        + ";color:" + (t.getAttribute("fill") || "#E6E8EC") + ";line-height:" + h + "px";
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


BRIEF_HELP = ("Read by the strategist when mapping routes. The librarian first moves any notes for the "
              "decomposer, provers, or regulator and rules for the verifiers into Project settings › Brief and "
              "guidance; the rest stays here. Editable during a run.")


CHIP_HELP = {
    **{t: d + " Pick a model (Claude, Gemini, or GPT) or double-click to type a model id. "
              "Effort options follow the selected provider." for t, d in projects.TIERS.items()},
    "branches": "How many strategies run in parallel, each on its own proof line. "
                "The first verified proof stops the others.",
}


def chips(load, save, key: str, disabled: bool = False) -> None:
    """Quick settings under the pills: model wheel popover and parallel strategies."""
    cfg = load()
    q = projects.quick(cfg)

    def _pick(role, field, value):
        try:
            save(projects.apply_quick(load(), **{role if field == "model" else f"{role}_effort": value}))
        except ValueError as e:
            notify("Model not changed", str(e), {"tone": "bad"})

    def _branches():
        save(projects.apply_quick(load(), branches=st.session_state[f"chip_branches_{key}"]))

    def _hitl_mode():
        save(projects.apply_quick(load(), hitl_mode=st.session_state[f"chip_hitl_{key}"]))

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
    used = [q[r] for r in projects.ROLES]
    label = " · ".join(f"{m} ×{used.count(m)}" if used.count(m) > 1 else m for m in dict.fromkeys(used))
    with st.popover(label, icon=":material/memory:", disabled=disabled, key=f"wheel_pop_{key}",
                    help="Model and effort per role. Scroll or click a column; double-click the model to type an id."):
        model_wheel(f"wheel_{key}", roles, models, disabled, _pick)
    st.selectbox("Parallel", [1, 2, 3, 4], index=min(q["branches"], 4) - 1, key=f"chip_branches_{key}",
                 on_change=_branches, width=128, disabled=disabled, label_visibility="collapsed",
                 help=CHIP_HELP["branches"],
                 format_func=lambda b: "1 strategy" if b == 1 else f"{b} parallel")
    st.selectbox("Mode", ["auto", "hitl"], index=0 if q.get("hitl_mode", "auto") == "auto" else 1,
                 key=f"chip_hitl_{key}", on_change=_hitl_mode, width=106, disabled=disabled,
                 label_visibility="collapsed",
                 help="Auto runs uninterrupted. HITL pauses after the strategy map and each plan for your approval.",
                 format_func=lambda m: "Auto" if m == "auto" else "HITL")


def pills(out_dir):
    """Two prompt pills: theorem and brief (or agent guidance once the map exists)."""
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
                                    placeholder="Type @ to address an agent on the board; otherwise every prover reads it…")
        else:
            second = left.text_area("Brief for the strategist (optional)",
                                    value=brief_text(read_file(brief_file)) if out_dir else "", height=68,
                                    placeholder="How you see the problem, routes to try or avoid, or rules for verifiers…",
                                    key=f"pill_brief_{out_dir}", help=BRIEF_HELP)
        sent = right.form_submit_button("", icon=":material/arrow_upward:", type="primary",
                                        help="Send (Ctrl+Enter)")
        files = []
        if not has_map:
            have = attachments(out_dir)
            files = st.file_uploader("Attach files to the brief", accept_multiple_files=True,
                                     key=f"pill_files_{out_dir}", label_visibility="collapsed",
                                     help="Papers, notes, or earlier attempts saved for the strategist.")
            if have:
                st.html('<div class="qed-attached">Attached: ' + ", ".join(html_lib.escape(h) for h in have) + "</div>")
    return sent, thm, second, has_map, files


# ---------------------------------------------------------------------------
# No project: start one from the input bar
# ---------------------------------------------------------------------------

if not out:
    st.html('<div class="qed-hero"><h1>QED</h1><p>State a theorem to start a project.</p></div>')
    with st.columns([1, 2, 1])[1]:
        with st.popover("Open existing run folder", icon=":material/folder_open:", width="stretch"):
            path = st.text_input("Run folder", placeholder="D:/…/my_run", key="external_path")
            if st.button("Add to projects", key="external_add"):
                if projects.add_external(path):
                    open_project(os.path.abspath(path))
                    st.rerun()
                st.error("No problem.tex found in that folder.")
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
            notify("Project created", "Press Start when ready.", {"tone": "ok"})
            st.rerun()
    render_toasts()
    st.stop()


# ---------------------------------------------------------------------------
# Active project workspace
# ---------------------------------------------------------------------------

status = projects.status(out)
events.check(out)


def _on_nav_change() -> None:
    picked = st.session_state.get("top_nav")
    if picked in VIEWS:
        st.session_state.view = picked
        st.session_state.last_view = picked
    elif st.session_state.view != "Settings":
        # Keep the current view active if user clicks an already-selected pill.
        st.session_state.top_nav = st.session_state.last_view


if st.session_state.view in VIEWS:
    st.session_state.last_view = st.session_state.view
    st.session_state.top_nav = st.session_state.view
else:
    st.session_state.top_nav = None

# Top bar: inline-editable project title + status badge on the left, primary
# mode switcher absolutely centered, live agents + Attention Inbox + settings on right.
with st.container(horizontal=True, vertical_alignment="center", key="top_bar"):
    with st.container(horizontal=True, vertical_alignment="center", gap="xsmall", key="top_left"):
        def _rename_inline(new_nm: str) -> None:
            projects.rename(out, new_nm)
            notify("Project renamed", new_nm, {"tone": "ok"}, seconds=4)

        inline_title(f"inline_title_{out}", projects.name(out), _rename_inline)
        st.html(theme.status_badge_html(status, STATUS_TONE.get(status, "neutral")))
    with st.container(key="top_center"):
        st.segmented_control(
            "View",
            VIEWS,
            key="top_nav",
            on_change=_on_nav_change,
            label_visibility="collapsed",
        )
    with st.container(horizontal=True, vertical_alignment="center", gap="xsmall", key="top_right"):
        if running:
            hb = projects.heartbeat(out, alive=True)
            active_avatars = []
            for a in hb.get("active", []):
                role = agents_panel.role_of(a.get("call", ""))
                rname = agents_panel.NAME.get(role, role)
                active_avatars.append((rname[:1].upper(), rname, graphs._role_color(role)))
            stack_html = theme.agent_stack_html(active_avatars)
            spin = theme.spinner_html() if hb["state"] in ("alive", "starting") and not hb.get("waiting_until") else ""
            if stack_html:
                st.html(f'<div style="display:inline-flex;align-items:center;gap:0.45rem">{spin}{stack_html}</div>')
            else:
                st.html(
                    agents_panel._CSS
                    + agents_panel.heartbeat_html(hb, compact=True)
                    .replace('class="qa-hb"', 'class="qa-hb" style="margin:0;font-size:0.78rem"')
                )
        inbox = telemetry.inbox_items(out, running=running)
        inbox_label = f"{len(inbox)}" if inbox else "Inbox"
        with st.container(key="inbox_pop_alert" if inbox else "inbox_pop_idle"):
            with st.popover(
                inbox_label,
                icon=":material/notifications_active:" if inbox else ":material/notifications:",
                help="Attention Inbox: approval gates, questions for you, escalations, pauses, and quota alerts",
            ):
                if not inbox:
                    st.caption("All clear — no pending approvals, questions, escalations, or pauses.")
                else:
                    for item in inbox:
                        st.html(
                            f'<div class="qed-inbox-card {item["severity"]}">'
                            f'<div class="qed-inbox-title">{html_lib.escape(item["title"])}</div>'
                            f'<div class="qed-inbox-detail">{html_lib.escape(item["detail"])}</div>'
                            f'</div>'
                        )
                        if item["kind"] == "question":
                            with st.form(f"inbox_reply_{item['msg_id']}", border=False, clear_on_submit=True):
                                rc1, rc2 = st.columns([4, 1], vertical_alignment="bottom", gap="small")
                                ans = rc1.text_input(
                                    f"Reply to @{item['from']}",
                                    placeholder=f"Answer @{item['from']}…",
                                    label_visibility="collapsed",
                                    key=f"inbox_ans_{item['msg_id']}",
                                )
                                if rc2.form_submit_button("Send", type="primary") and ans.strip():
                                    board.post(out, "human", ans.strip(), to=[item["from"]],
                                               type="answer", reply_to=item["msg_id"])
                                    notify("Reply sent", f"Delivered to @{item['from']}.", {"tone": "ok"}, seconds=4)
                                    st.rerun()
                        elif item.get("target_view"):
                            tv = item["target_view"]
                            if st.button(f"Open {tv}", key=f"inbox_go_{item['id']}", type="tertiary"):
                                st.session_state.view = tv
                                st.session_state.last_view = tv
                                st.rerun()
        in_settings = st.session_state.view == "Settings"
        if st.button(
            "",
            icon=":material/tune:",
            type="secondary",
            key="top_settings_on" if in_settings else "top_settings_off",
            help="Project settings ( , )" if not in_settings else "Return to workspace ( , )",
        ):
            st.session_state.view = st.session_state.last_view if in_settings else "Settings"
            st.rerun()

view = st.session_state.view or "Graph"

# HITL Approval Gate banner (when HITL mode paused after strategy map or plan)
_gate = hitl.active_gate(out)
if _gate and not running:
    gkind = _gate.get("kind", "plan")
    gtitle = "Approval gate — strategy map ready" if gkind == "map" else "Approval gate — proof plan ready"
    st.html(
        f'<div class="qed-banner" style="background:var(--accent-bg);border-color:var(--accent-border)">'
        f'<div class="qed-banner-title" style="color:var(--accent-text)">{gtitle}</div>'
        f'<div class="qed-inbox-detail" style="color:var(--text-secondary)">'
        f'{html_lib.escape(_gate.get("summary", ""))}</div></div>'
    )
    if gkind == "plan" and _gate.get("attempt") and _gate.get("revision"):
        plan_path = os.path.join(
            out, "decomposition", f"attempt_{_gate['attempt']}", f"revision_{_gate['revision']}", "decomposition.yaml"
        )
        if os.path.exists(plan_path):
            with st.expander("Preview proposed plan", expanded=False):
                st.code(read_file(plan_path), language="yaml")
    gc1, gc2, gc3 = st.columns([2, 2, 1])
    if gc1.button("Approve & Continue", type="primary", icon=":material/check:", key="gate_approve", width="stretch"):
        hitl.approve(out, _gate.get("gate_id"))
        start_run(out)
        notify("Approved", "Resuming pipeline.", {"tone": "ok"}, seconds=4)
        st.rerun()
    if gc2.button("Switch to Auto & Continue", icon=":material/bolt:", key="gate_auto", width="stretch"):
        projects.save_config(out, projects.apply_quick(projects.config(out), hitl_mode="auto"))
        hitl.approve(out, _gate.get("gate_id"))
        start_run(out)
        notify("Automatic mode enabled", "Resuming without further approval gates.", {"tone": "ok"}, seconds=5)
        st.rerun()
    if gc3.button("Dismiss", key="gate_dismiss", width="stretch"):
        hitl.clear(out)
        st.rerun()
    st.divider()

# Paused banner: calm theme tokens (no crisp white border or heavy chrome)
_pause = strategies.paused(out)
if _pause and not running:
    st.html(
        '<div class="qed-banner">'
        '<div class="qed-banner-title">Paused — strategy budget exhausted</div>'
        '</div>'
    )
    st.markdown(tex.md(_pause.get("reason", "")) + ". No strategy has produced a verified proof yet. "
                "Review the report, add guidance if needed, then continue or stop.")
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
    st.divider()

started = os.path.isdir(os.path.join(out, "decomposition")) or os.path.isdir(os.path.join(out, "related_info"))
map_exists = os.path.exists(os.path.join(out, "strategies", "strategies.yaml"))

if view == "Graph":
    constellation.render(out, height=520, ui_scale=_ui_scale)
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
    render_board(out, has_map=map_exists)
elif view == "Strategies":
    graphs.render_strategies(out)
elif view == "Provenance":
    render_ledger(out)
elif view == "Pipeline":
    graphs.render_pipeline(out, projects.config(out))
elif view == "Agents":
    agents_panel.render(out, projects.config(out))
elif view == "Settings":
    theme.section_header("Project settings", "Guidance, checkpoints, and project-specific run config. Click the title above to rename in place.")
    copy_pill(f"folder_copy_{out}", os.path.abspath(out), label="Project folder")
    if os.name == "nt" and st.button("Show in Explorer", icon=":material/folder_open:", key="reveal"):
        os.startfile(os.path.abspath(out))
    with st.expander("Problem statement", expanded=False):
        prob_src = read_file(os.path.join(out, "problem.tex"))
        st.markdown(tex.md(prob_src))
        copy_pill(f"problem_copy_{out}", projects.statement(out) or prob_src.strip(), label="LaTeX source", copy_text=prob_src)
        st.code(prob_src, language="latex")
    brief_path = os.path.join(out, "human_help", "strategist_brief.md")
    with st.expander("Brief and guidance", expanded=False):
        st.text_area("Brief for the strategist", value=brief_text(read_file(brief_path)), height=140,
                     key=f"brief_{out}", help=BRIEF_HELP)
        if attachments(out):
            st.caption("Attached: " + ", ".join(attachments(out)))
        g1, g2 = st.columns(2)
        g1.text_area("Guidance for the decomposer, provers, and regulator",
                     value=guidance.read(out, "prove"), height=140, key=f"gp_{out}")
        g2.text_area("Rules for the verifiers", value=guidance.read(out, "verify"), height=140, key=f"gv_{out}")
        save_button(f"save_guidance_{out}", "Save", lambda: save_guidance(out, running))
    with st.expander("Resume from an earlier point", expanded=False):
        options = get_resume_options(out) if started else []
        if options and not running:
            labels = [o["label"] for o in options]
            choice = st.selectbox("Resume from", labels, key="resume_choice")
            st.caption("Resuming from an earlier checkpoint permanently discards later attempts and files.")
            with st.popover("Resume from checkpoint…", icon=":material/history:"):
                st.markdown(
                    f"Discard all work recorded after **{choice}** and restart the run from that point? "
                    "Deleted attempts cannot be undone."
                )
                if st.button("Discard later work & resume", type="primary", key="resume_go"):
                    prepare_resume(out, options[labels.index(choice)])
                    start_run(out)
                    st.rerun()
        else:
            st.caption("Stop the run first." if running else "No resume checkpoints yet.")
    st.divider()
    settings_page(
        "Run settings",
        projects.config(out),
        lambda c: projects.save_config(out, c),
        "Applies to this project only on next Start or Continue. Quick chips below edit the main models.",
        key_prefix=f"proj_{out}",
    )


# ---------------------------------------------------------------------------
# Bottom input bar and chips
# ---------------------------------------------------------------------------

with st.bottom:
    sent, thm, second, has_map, files = pills(out)
    with st.container(horizontal=True, vertical_alignment="bottom", gap="xsmall", key="chips_row"):
        chips(lambda: projects.config(out), lambda c: projects.save_config(out, c), out, disabled=running)

        # Active human/system context popover (Claude Code pattern)
        ctx = telemetry.active_context(out)
        ctx_lbl = f"Context · {ctx['count']}" if ctx["count"] else "Context"
        with st.popover(
            ctx_lbl,
            icon=":material/layers:",
            key=f"ctx_pop_{out}",
            help="Active brief, prover guidance, verifier rules, pitfalls, and verified lemmas injected into runs",
        ):
            if not ctx["items"]:
                st.caption("No active brief, guidance, or pitfalls yet.")
            else:
                for ci in ctx["items"]:
                    st.html(
                        f'<div class="qed-ctx-row">'
                        f'<div class="qed-ctx-top">{theme.status_badge_html(ci["label"], ci["tone"])}'
                        f'<span class="qed-ctx-scope">{html_lib.escape(ci["scope"])}</span></div>'
                        f'<div class="qed-inbox-detail">{html_lib.escape(ci["preview"])}</div>'
                        f'</div>'
                    )
            if st.button("Edit brief & guidance", icon=":material/tune:", key=f"ctx_edit_{out}", type="tertiary"):
                st.session_state.view = "Settings"
                st.rerun()

        # Live token / cost burn & quota countdown pill
        qwait = telemetry.quota_countdown(out, alive=running)
        u = telemetry.usage_summary(out)
        if qwait and qwait.get("waiting") and qwait.get("until_hm"):
            rem = f" · ~{qwait['remaining_text']}" if qwait.get("remaining_text") else ""
            st.html(f'<div class="qed-telem warn">Quota resumes <b>{html_lib.escape(qwait["until_hm"])}</b>{html_lib.escape(rem)}</div>')
        elif u["has_data"]:
            bits = []
            if u["output_tokens"]:
                bits.append(f"<b>{telemetry.fmt_tokens(u['output_tokens'])}</b> out")
            if u["cache_read"]:
                bits.append(f"{u['cache_hit_pct']}% cache")
            if u["cost_usd"] > 0:
                bits.append(f"<b>${u['cost_usd']:.2f}</b>")
            if u["calls"]:
                bits.append(f"{u['calls']} call{'s' if u['calls'] != 1 else ''}")
            if bits:
                st.html(f'<div class="qed-telem" title="Live run telemetry from token_usage.json">{" · ".join(bits)}</div>')

        st.space("stretch")
        if running:
            with st.popover("Stop", icon=":material/stop:"):
                st.markdown("Stop the active run? In-flight agent calls are cancelled, finished work is kept, "
                            "and Continue resumes from here.")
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
            board.post(out, "human", text)
            notes.append("message to " + ", ".join("@" + h for h in board.mentions(text)))
        elif text:
            old = guidance.read(out, "prove")
            guidance.save(out, "prove", (old.rstrip() + "\n\n" if old.strip() else "") + text + "\n")
            notes.append("prover guidance")
    else:
        if save_brief(out, second, files):
            notes.append("brief" + (f" and {len(files)} file(s)" if files else ""))
    notify("Saved" if notes else "Nothing changed", ", ".join(notes) if notes else "", {"tone": "ok" if notes else "info"}, seconds=5)

render_toasts()

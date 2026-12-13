"""Shared design system for the QED Harness UI.

Combines Politodo's warm charcoal palette, typography roles, root ``rem``
scaling, and calm ergonomics with the tactile capsule UI elements from the
reference showcase (FILTERS, SEARCH, TOGGLE, COPY, SLIDER, PROGRESS, REFRESH,
CHECKLIST, STACK, NOTIFY, and BATTERY meters).
"""

from __future__ import annotations

import html as html_lib
import json

import streamlit as st
import streamlit.components.v1 as components

# ---------------------------------------------------------------------------
# Palette tokens (warm obsidian-charcoal from Politodo — never crisp #fff outlines)
# ---------------------------------------------------------------------------

TOKENS: dict[str, str] = {
    "bg": "#141413",
    "bg_sidebar": "#181816",
    "panel": "#1A1A18",
    "panel2": "#222220",
    "surface": "#1C1C1A",
    "surface_2": "#242421",
    "surface_hover": "#2C2C29",
    "line": "#343430",
    "border": "#343430",
    "border_subtle": "#262623",
    "text": "#ECEBE4",
    "text_secondary": "#B4B2A9",
    "mute": "#9A998F",
    "dim": "#6F6E68",
    "accent": "#9DD3F5",
    "accent_bg": "#173A52",
    "accent_bg_strong": "#1E4B6A",
    "accent_border": "rgba(157, 211, 245, 0.38)",
    "accent_text": "#9DD3F5",
    "pill_fill": "#ECEBE4",
    "pill_ink": "#141413",
    "ok": "#5FD38D",
    "ok_bg": "rgba(95, 211, 141, 0.14)",
    "ok_border": "rgba(95, 211, 141, 0.34)",
    "warn": "#F0B956",
    "warn_bg": "rgba(240, 185, 86, 0.14)",
    "warn_border": "rgba(240, 185, 86, 0.36)",
    "bad": "#F2867C",
    "bad_bg": "#3D1D1B",
    "bad_border": "rgba(242, 134, 124, 0.38)",
    "violet": "#C2A3F5",
    "teal": "#67D5C8",
}

FONTS_URL = (
    "https://fonts.googleapis.com/css2?"
    "family=JetBrains+Mono:wght@400;500;600&"
    "family=Molengo&"
    "family=Open+Sans:ital,wght@0,400;0,500;0,600;0,700;1,400&"
    "family=Quicksand:wght@500;600;700&display=swap"
)


def clamp_scale(value) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return 1.0
    return max(0.8, min(1.25, round(v, 2)))


# ---------------------------------------------------------------------------
# Global CSS: warm charcoal tokens, typography roles, rem scaling, capsule
# FILTERS/SEARCH/TOGGLE controls, understated accordions with sibling dimming,
# tactile press motion, and Politodo touch/a11y ergonomics.
# ---------------------------------------------------------------------------

def _css(ui_scale: float) -> str:
    t = TOKENS
    return f"""<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="{FONTS_URL}">
<style>
:root {{
  --ui: {ui_scale};
  --ease-out: cubic-bezier(0.23, 1, 0.32, 1);
  --ease-drawer: cubic-bezier(0.32, 0.72, 0, 1);
  --font-display: "Quicksand", "Open Sans", system-ui, sans-serif;
  --font-ui: "Molengo", "Open Sans", system-ui, sans-serif;
  --font-body: "Open Sans", system-ui, -apple-system, "Segoe UI", sans-serif;
  --font-mono: "JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;

  --bg: {t["bg"]};
  --bg-sidebar: {t["bg_sidebar"]};
  --surface: {t["surface"]};
  --surface-2: {t["surface_2"]};
  --surface-hover: {t["surface_hover"]};
  --border: {t["border"]};
  --border-subtle: {t["border_subtle"]};
  --text: {t["text"]};
  --text-secondary: {t["text_secondary"]};
  --text-muted: {t["mute"]};
  --text-dim: {t["dim"]};
  --accent: {t["accent"]};
  --accent-bg: {t["accent_bg"]};
  --accent-bg-strong: {t["accent_bg_strong"]};
  --accent-border: {t["accent_border"]};
  --accent-text: {t["accent_text"]};
  --pill-fill: {t["pill_fill"]};
  --pill-ink: {t["pill_ink"]};
  --ok: {t["ok"]};
  --ok-bg: {t["ok_bg"]};
  --ok-border: {t["ok_border"]};
  --warn: {t["warn"]};
  --warn-bg: {t["warn_bg"]};
  --warn-border: {t["warn_border"]};
  --bad: {t["bad"]};
  --bad-bg: {t["bad_bg"]};
  --bad-border: {t["bad_border"]};
  --violet: {t["violet"]};
  --teal: {t["teal"]};
}}

/* Global root scaling via rem + Politodo numeric & touch foundations */
html {{
  font-size: calc(16px * var(--ui, 1));
  -webkit-tap-highlight-color: transparent;
  -webkit-text-size-adjust: 100%;
}}
body, .stApp {{
  font-family: var(--font-body);
  color: var(--text);
  background-color: var(--bg);
  font-variant-numeric: tabular-nums;
}}

/* Strict typography roles + balanced headings */
h1, h2, h3, h4 {{
  text-wrap: balance;
}}
h1, h2, h3, .qed-brand, .qed-hero h1, .qed-title {{
  font-family: var(--font-display) !important;
  letter-spacing: -0.01em;
}}
h4, h5, h6,
.stButton button,
[data-testid="stPopover"] button,
[data-testid="stButtonGroup"] button,
[data-testid="stExpander"] summary,
[data-testid="stExpander"] summary p,
[data-testid="stWidgetLabel"] p,
.qed-section,
.qed-pill-cap,
.qed-badge {{
  font-family: var(--font-ui) !important;
}}
p, li, textarea, input, [data-baseweb="select"], .stMarkdown {{
  font-family: var(--font-body);
}}
code, pre, [data-testid="stCode"], .qed-mono {{
  font-family: var(--font-mono) !important;
}}

/* Suppress accidental text selection & touch callouts on chrome; instant taps */
.stButton button,
[data-testid="stPopover"] button,
[data-testid="stButtonGroup"] button,
[data-testid="stExpander"] summary,
.qed-brand,
.qed-section,
.qed-pill-cap,
.qed-row-meta,
.qed-stack,
.qed-badge {{
  user-select: none;
  -webkit-user-select: none;
  -webkit-touch-callout: none;
  touch-action: manipulation;
}}

.block-container {{
  padding-top: 1.05rem;
  padding-bottom: 1rem;
}}

/* Tactile press feedback everywhere: scale(0.97) over 150ms --ease-out */
.stButton button,
[data-testid="stPopover"] button,
[data-testid="stButtonGroup"] button,
[data-testid="stExpander"] summary,
[data-testid="stFormSubmitButton"] button {{
  transition: transform 150ms var(--ease-out),
              background-color 150ms ease,
              border-color 150ms ease,
              color 150ms ease,
              opacity 160ms ease !important;
}}
.stButton button:active,
[data-testid="stPopover"] button:active,
[data-testid="stButtonGroup"] button:active,
[data-testid="stExpander"] summary:active,
[data-testid="stFormSubmitButton"] button:active {{
  transform: scale(0.97) !important;
}}

/* Calm visible keyboard focus — theme accent, never crisp white */
:is(button, summary, input, textarea, select, [tabindex]:not([tabindex="-1"])):focus-visible {{
  outline: 2px solid var(--accent-border) !important;
  outline-offset: 1px;
}}

/* Matte pill buttons (matching UI_changes.mp4) */
.stButton button[kind="secondary"],
[data-testid="stPopover"] button {{
  background-color: var(--surface);
  border: 1px solid var(--border-subtle);
  border-radius: 999px;
  color: var(--text);
}}
.stButton button[kind="secondary"]:hover,
[data-testid="stPopover"] button:hover {{
  background-color: var(--surface-hover);
  border-color: var(--border);
  color: var(--text);
}}
.stButton button[kind="primary"] {{
  background-color: var(--pill-fill);
  border: 1px solid transparent;
  border-radius: 999px;
  color: var(--pill-ink);
  font-weight: 600;
}}
.stButton button[kind="primary"]:hover {{
  background-color: var(--accent-text);
  border-color: transparent;
  color: var(--pill-ink);
}}

/* ------------------------------------------------------------------------- */
/* FILTERS (UI_changes.mp4): recessed capsule track + borderless slidingPill */
/* ------------------------------------------------------------------------- */
[data-testid="stButtonGroup"] {{
  position: relative;
  background: var(--surface);
  border: 1px solid var(--border-subtle);
  border-radius: 999px;
  padding: 0.2rem;
  display: inline-flex;
}}
[data-testid="stButtonGroup"] > div {{
  position: relative;
  gap: 0.12rem !important;
  flex-wrap: nowrap;
}}
[data-testid="stButtonGroup"] button {{
  position: relative;
  z-index: 1;
  border: 0 !important;
  background: transparent !important;
  color: var(--text-muted) !important;
  border-radius: 999px !important;
  padding: 0.28rem 0.8rem !important;
  min-height: 0 !important;
  font-size: 0.86rem !important;
  letter-spacing: 0.01em;
}}
[data-testid="stButtonGroup"] button:hover {{
  color: var(--text) !important;
}}
[data-testid="stButtonGroup"] button[aria-checked="true"],
[data-testid="stButtonGroup"] button[aria-pressed="true"],
[data-testid="stButtonGroup"] button[kind="segmented_controlActive"] {{
  color: var(--accent-text) !important;
  background: var(--accent-bg) !important;
  font-weight: 600 !important;
}}
[data-testid="stButtonGroup"].qed-has-pill button[aria-checked="true"],
[data-testid="stButtonGroup"].qed-has-pill button[aria-pressed="true"],
[data-testid="stButtonGroup"].qed-has-pill button[kind="segmented_controlActive"] {{
  background: transparent !important;
}}
.qed-slide-pill {{
  position: absolute;
  top: 0;
  left: 0;
  z-index: 0;
  border-radius: 999px;
  background: var(--accent-bg);
  pointer-events: none;
  opacity: 0;
  will-change: transform, width;
  transition: transform 210ms var(--ease-out), width 210ms var(--ease-out), height 210ms var(--ease-out), opacity 140ms ease;
}}

/* ------------------------------------------------------------------------- */
/* SEARCH (UI_changes.mp4): recessed capsule search inputs                   */
/* ------------------------------------------------------------------------- */
section[data-testid="stSidebar"] [data-testid="stTextInput"] [data-baseweb="input"],
.st-key-ledger_lookup [data-baseweb="input"] {{
  border-radius: 999px !important;
  background: var(--surface) !important;
  border: 1px solid var(--border-subtle) !important;
  padding-inline: 0.35rem !important;
  transition: border-color 160ms ease, background-color 160ms ease, box-shadow 160ms ease;
}}
section[data-testid="stSidebar"] [data-testid="stTextInput"] [data-baseweb="input"]:focus-within,
.st-key-ledger_lookup [data-baseweb="input"]:focus-within {{
  border-color: var(--accent-border) !important;
  background: var(--surface-2) !important;
}}
section[data-testid="stSidebar"] [data-testid="stTextInput"] input,
.st-key-ledger_lookup input {{
  background: transparent !important;
  color: var(--text) !important;
}}

/* ------------------------------------------------------------------------- */
/* TOGGLE (UI_changes.mp4 + Politodo Switch.svelte): fat capsule + stretch   */
/* ------------------------------------------------------------------------- */
[data-testid="stCheckbox"] label:has(input[role="switch"]) {{
  align-items: center;
  gap: 0.55rem;
}}
[data-testid="stCheckbox"] label:has(input[role="switch"]) > div:first-of-type {{
  width: 2.6rem !important;
  height: 1.45rem !important;
  border-radius: 999px !important;
  background: var(--surface-2) !important;
  border: 1px solid var(--border) !important;
  padding: 0.14rem !important;
  transition: background-color 180ms var(--ease-out), border-color 180ms var(--ease-out) !important;
}}
[data-testid="stCheckbox"] label:has(input[role="switch"]:checked) > div:first-of-type {{
  background: var(--accent-bg) !important;
  border-color: var(--accent-border) !important;
}}
[data-testid="stCheckbox"] label:has(input[role="switch"]) > div:first-of-type > div {{
  width: 1.05rem !important;
  height: 1.05rem !important;
  border-radius: 999px !important;
  background: var(--text-muted) !important;
  transition: transform 200ms var(--ease-out), width 140ms var(--ease-out), background-color 180ms ease !important;
}}
[data-testid="stCheckbox"] label:has(input[role="switch"]:checked) > div:first-of-type > div {{
  background: var(--accent-text) !important;
}}
[data-testid="stCheckbox"] label:has(input[role="switch"]):active > div:first-of-type > div {{
  width: 1.28rem !important;
}}

/* Native Streamlit sliders aligned with UI_changes.mp4 */
[data-testid="stSlider"] [role="slider"] {{
  background: var(--bg) !important;
  border: 2.5px solid var(--accent-text) !important;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.38) !important;
}}

/* ------------------------------------------------------------------------- */
/* Top header bar: primary view switcher absolutely centered to workspace    */
/* ------------------------------------------------------------------------- */
.st-key-top_bar {{
  position: relative;
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 2.8rem;
  margin-bottom: 0.7rem;
  padding-bottom: 0.6rem;
  border-bottom: 1px solid var(--border-subtle);
  gap: 0.6rem;
}}
.st-key-top_center {{
  position: absolute;
  left: 50%;
  top: 0;
  transform: translateX(-50%);
  z-index: 2;
  width: auto !important;
}}
.st-key-top_left {{
  max-width: 24%;
  min-width: 0;
  z-index: 1;
}}
.st-key-top_right {{
  margin-left: auto;
  z-index: 1;
  width: auto !important;
}}
.st-key-top_settings_off button,
.st-key-top_settings_on button {{
  width: 2.25rem !important;
  height: 2.25rem !important;
  min-height: 0 !important;
  padding: 0 !important;
  border-radius: 999px !important;
  justify-content: center !important;
}}
.st-key-top_settings_on button {{
  background: var(--accent-bg) !important;
  border: 1px solid var(--accent-border) !important;
  color: var(--accent-text) !important;
}}
@media (max-width: 1140px) {{
  .st-key-top_bar {{
    flex-wrap: wrap;
    row-gap: 0.45rem;
  }}
  .st-key-top_center {{
    position: static;
    transform: none;
    order: 3;
    width: 100% !important;
    display: flex;
    justify-content: center;
  }}
  .st-key-top_left {{
    max-width: 58%;
  }}
}}

.qed-title {{
  font-size: 1.05rem;
  font-weight: 600;
  color: var(--text);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  line-height: 1.3;
}}
.qed-sub {{
  font-family: var(--font-mono);
  font-size: 0.74rem;
  color: var(--text-muted);
  margin-top: 0.25rem;
}}

/* ------------------------------------------------------------------------- */
/* Sidebar: matte project list with sibling dimming on active selection      */
/* ------------------------------------------------------------------------- */
section[data-testid="stSidebar"] {{
  background-color: var(--bg-sidebar);
  border-right: 1px solid var(--border-subtle);
}}
section[data-testid="stSidebar"] .qed-brand {{
  font-size: 1.32rem;
  font-weight: 700;
  letter-spacing: 0.05em;
  color: var(--text);
  margin-bottom: 0.1rem;
}}
section[data-testid="stSidebar"] .qed-section {{
  font-size: 0.72rem;
  letter-spacing: 0.11em;
  text-transform: uppercase;
  color: var(--text-muted);
  margin: 0.65rem 0 -0.35rem;
}}
section[data-testid="stSidebar"] .stButton button {{
  justify-content: flex-start;
  text-align: left;
  width: 100%;
  min-height: 0;
  padding: 0.46rem 0.72rem;
  border-radius: 0.75rem;
  font-size: 0.9rem;
}}
section[data-testid="stSidebar"] .stButton button p {{
  text-align: left;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}}
section[data-testid="stSidebar"] [data-testid="stButtonGroup"] {{
  width: 100%;
  padding: 0.16rem;
}}
section[data-testid="stSidebar"] [data-testid="stButtonGroup"] button {{
  padding: 0.2rem 0.5rem !important;
  font-size: 0.78rem !important;
}}
.st-key-sb_projects:has([class*="st-key-proj_on"]) [class*="st-key-proj_off_"] {{
  opacity: 0.54;
  transition: opacity 160ms var(--ease-out);
}}
.st-key-sb_projects:has([class*="st-key-proj_on"]) [class*="st-key-proj_off_"]:hover,
.st-key-sb_projects:has([class*="st-key-proj_on"]) [class*="st-key-proj_off_"]:focus-within {{
  opacity: 1;
}}
[class*="st-key-proj_on"] .stButton button {{
  background: var(--accent-bg) !important;
  border: 1px solid transparent !important;
  color: var(--accent-text) !important;
}}
.qed-row-meta {{
  font-family: var(--font-mono);
  font-size: 0.7rem;
  color: var(--text-dim);
  margin: -0.82rem 0 0.28rem 0.75rem;
  pointer-events: none;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}}
.qed-row-meta.on {{
  color: var(--accent-text);
}}

/* Sidebar footer pinned to bottom */
section[data-testid="stSidebar"] [data-testid="stSidebarContent"] {{
  display: flex;
  flex-direction: column;
}}
section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] {{
  flex: 1 0 auto;
  display: flex;
  flex-direction: column;
  padding-bottom: 20px !important;
}}
section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] > div {{
  flex: 1 0 auto;
  display: flex;
  flex-direction: column;
}}
section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] > div > [data-testid="stVerticalBlock"] {{
  flex: 1 0 auto;
}}
section[data-testid="stSidebar"] [data-testid="stLayoutWrapper"]:has(> .st-key-sb_footer) {{
  margin-top: auto;
  padding-top: 0.45rem;
  border-top: 1px solid var(--border-subtle);
}}
section[data-testid="stSidebar"] .st-key-defaults_btn_off button,
section[data-testid="stSidebar"] .st-key-defaults_btn_on button {{
  height: 2.45rem;
  padding-top: 0;
  padding-bottom: 0;
  align-items: center;
}}
section[data-testid="stSidebar"] .st-key-defaults_btn_on button {{
  background: var(--accent-bg) !important;
  border: 1px solid transparent !important;
  color: var(--accent-text) !important;
}}

/* ------------------------------------------------------------------------- */
/* Unified understated disclosures (Politodo Accordion + sibling dimming)    */
/* ------------------------------------------------------------------------- */
[data-testid="stExpander"] {{
  background: transparent !important;
  border: 0 !important;
  border-bottom: 1px solid var(--border-subtle) !important;
  border-radius: 0 !important;
  transition: opacity 180ms var(--ease-out);
}}
[data-testid="stExpander"] details {{
  border: 0 !important;
  background: transparent !important;
}}
[data-testid="stExpander"] summary {{
  padding: 0.56rem 0.48rem !important;
  border-radius: 0.55rem !important;
  color: var(--text) !important;
  background: transparent !important;
  font-size: 0.94rem !important;
}}
[data-testid="stExpander"] summary:hover {{
  background: var(--surface-hover) !important;
}}
[data-testid="stExpander"] details[open] > summary {{
  color: var(--accent-text) !important;
}}
[data-testid="stExpander"] summary svg {{
  transition: transform 200ms var(--ease-out);
  color: var(--text-muted);
}}
[data-testid="stExpander"] details[open] > summary svg {{
  color: var(--accent-text);
}}
[data-testid="stExpanderDetails"] {{
  padding: 0.35rem 0.5rem 0.78rem 0.95rem !important;
  border-left: 1px solid var(--border-subtle);
  margin-left: 0.55rem;
  animation: qed-accordion-slide 210ms var(--ease-out);
}}
@keyframes qed-accordion-slide {{
  from {{
    opacity: 0;
    transform: translate3d(0, -4px, 0);
  }}
  to {{
    opacity: 1;
    transform: translate3d(0, 0, 0);
  }}
}}

/* Sibling dimming in dense multi-expander stacks */
[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] [data-testid="stExpander"] > details[open])
  > [data-testid="stElementContainer"]:has([data-testid="stExpander"] > details:not([open])) {{
  opacity: 0.52;
  transition: opacity 180ms var(--ease-out);
}}
[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] [data-testid="stExpander"] > details[open])
  > [data-testid="stElementContainer"]:has([data-testid="stExpander"] > details:not([open])):hover,
[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] [data-testid="stExpander"] > details[open])
  > [data-testid="stElementContainer"]:has([data-testid="stExpander"] > details:not([open])):focus-within {{
  opacity: 1;
}}

/* ------------------------------------------------------------------------- */
/* Video-matched primitives: PROGRESS ring, REFRESH arc, CHECKLIST, STACK,   */
/* NOTIFY badge, BATTERY meter, matte cards                                  */
/* ------------------------------------------------------------------------- */
.qed-card {{
  background: var(--surface);
  border: 1px solid var(--border-subtle);
  border-radius: 0.95rem;
  padding: 0.85rem 1rem;
}}

/* REFRESH minimal rotating arc spinner (UI_changes.mp4 00:10-00:15) */
.qed-spin {{
  display: inline-block;
  width: 0.9rem;
  height: 0.9rem;
  border-radius: 50%;
  border: 2px solid var(--border);
  border-top-color: var(--accent-text);
  animation: qed-rot 800ms linear infinite;
  flex: none;
}}
@keyframes qed-rot {{ to {{ transform: rotate(360deg); }} }}

/* PROGRESS circular SVG ring (UI_changes.mp4 00:00-00:05) */
.qed-ring-wrap {{
  display: inline-flex;
  align-items: center;
  gap: 0.75rem;
  padding: 0.55rem 0.9rem;
  border-radius: 0.95rem;
  background: var(--surface);
  border: 1px solid var(--border-subtle);
}}
.qed-ring {{
  position: relative;
  width: 2.9rem;
  height: 2.9rem;
  flex: none;
}}
.qed-ring svg {{
  width: 100%;
  height: 100%;
  transform: rotate(-90deg);
}}
.qed-ring-bg {{ fill: none; stroke: var(--surface-hover); stroke-width: 3.4; }}
.qed-ring-fg {{
  fill: none;
  stroke: var(--accent-text);
  stroke-width: 3.4;
  stroke-linecap: round;
  transition: stroke-dashoffset 260ms var(--ease-out), stroke 200ms ease;
}}
.qed-ring.done .qed-ring-fg {{ stroke: var(--ok); }}
.qed-ring-val {{
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  font-family: var(--font-mono);
  font-size: 0.76rem;
  font-weight: 600;
  color: var(--text);
}}
.qed-ring.done .qed-ring-val {{ color: var(--ok); }}
.qed-ring-meta {{
  display: flex;
  flex-direction: column;
  gap: 0.1rem;
}}
.qed-ring-title {{
  font-family: var(--font-ui);
  font-size: 0.92rem;
  color: var(--text);
}}
.qed-ring-sub {{
  font-family: var(--font-mono);
  font-size: 0.72rem;
  color: var(--text-muted);
}}

/* STACK overlapping circular avatar cluster that fans out on hover (UI_changes.mp4 00:13-00:18) */
.qed-stack {{
  display: inline-flex;
  align-items: center;
  padding: 0.15rem 0.35rem;
  border-radius: 999px;
  background: var(--surface);
  border: 1px solid var(--border-subtle);
}}
.qed-av {{
  width: 1.55rem;
  height: 1.55rem;
  border-radius: 50%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-family: var(--font-ui);
  font-size: 0.72rem;
  font-weight: 700;
  color: #141413;
  border: 2px solid var(--bg);
  margin-left: -0.42rem;
  transition: margin-left 200ms var(--ease-out), transform 180ms var(--ease-out);
}}
.qed-av:first-child {{ margin-left: 0; }}
.qed-stack:hover .qed-av {{ margin-left: 0.16rem; }}
.qed-stack:hover .qed-av:first-child {{ margin-left: 0; }}
.qed-av-more {{
  background: var(--surface-hover);
  color: var(--text-secondary);
  font-family: var(--font-mono);
  font-size: 0.66rem;
}}

/* NOTIFY circular pill badge (UI_changes.mp4 00:09-00:15) */
.qed-notify {{
  display: inline-flex;
  align-items: center;
  gap: 0.35rem;
  padding: 0.18rem 0.55rem 0.18rem 0.42rem;
  border-radius: 999px;
  background: var(--warn-bg);
  border: 1px solid var(--warn-border);
  color: var(--warn);
  font-family: var(--font-ui);
  font-size: 0.78rem;
  white-space: nowrap;
}}
.qed-notify-n {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 1.15rem;
  height: 1.15rem;
  padding: 0 0.25rem;
  border-radius: 999px;
  background: var(--warn);
  color: #141413;
  font-family: var(--font-mono);
  font-size: 0.68rem;
  font-weight: 700;
}}

/* CHECKLIST rounded-square checks + ALL DONE pill (UI_changes.mp4 00:00-00:02, 00:17-00:18) */
.qed-checks {{
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.55rem;
}}
.qed-chk {{
  display: inline-flex;
  align-items: center;
  gap: 0.38rem;
  font-family: var(--font-ui);
  font-size: 0.84rem;
  color: var(--text-muted);
}}
.qed-chk.on {{ color: var(--text); }}
.qed-chk-box {{
  width: 1.08rem;
  height: 1.08rem;
  border-radius: 0.32rem;
  border: 1.5px solid var(--border);
  background: var(--surface-2);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 0.72rem;
  line-height: 1;
}}
.qed-chk.on .qed-chk-box {{
  background: var(--ok);
  border-color: var(--ok);
  color: #141413;
  font-weight: 700;
}}
.qed-all-done {{
  display: inline-flex;
  align-items: center;
  gap: 0.38rem;
  padding: 0.22rem 0.72rem;
  border-radius: 999px;
  background: var(--ok-bg);
  border: 1px solid var(--ok-border);
  color: var(--ok);
  font-family: var(--font-ui);
  font-size: 0.82rem;
  font-weight: 600;
}}

/* BATTERY-style compact telemetry meter (UI_changes.mp4 00:13-00:18) */
.qed-meter {{
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
  padding: 0.24rem 0.6rem;
  border-radius: 999px;
  background: var(--surface);
  border: 1px solid var(--border-subtle);
  font-family: var(--font-mono);
  font-size: 0.72rem;
  color: var(--text-secondary);
}}
.qed-meter-bar {{
  width: 3.4rem;
  height: 0.52rem;
  border-radius: 999px;
  background: var(--surface-hover);
  overflow: hidden;
}}
.qed-meter-fill {{
  height: 100%;
  border-radius: 999px;
  background: var(--accent-text);
  transition: width 260ms var(--ease-out);
}}
.qed-meter.ok .qed-meter-fill {{ background: var(--ok); }}

/* Calm banners (Paused / alerts — theme palette, never stark white) */
.qed-banner {{
  background: var(--warn-bg);
  border: 1px solid var(--warn-border);
  border-radius: 0.9rem;
  padding: 0.82rem 1.05rem;
  margin-bottom: 0.9rem;
}}
.qed-banner-title {{
  font-family: var(--font-display);
  font-size: 1.02rem;
  font-weight: 600;
  color: var(--warn);
  margin-bottom: 0.15rem;
}}

/* Unified empty states and section headers */
.qed-empty {{
  text-align: center;
  padding: 2.5rem 1.2rem;
  color: var(--text-muted);
}}
.qed-empty-title {{
  font-family: var(--font-display);
  font-size: 1.08rem;
  font-weight: 600;
  color: var(--text-secondary);
  margin-bottom: 0.28rem;
}}
.qed-empty-sub {{
  font-family: var(--font-body);
  font-size: 0.88rem;
  color: var(--text-muted);
  max-width: 44ch;
  margin: 0 auto;
  line-height: 1.5;
}}
.qed-sec-head {{
  margin: 0.15rem 0 0.75rem;
}}
.qed-sec-head h3 {{
  font-size: 1.15rem;
  font-weight: 600;
  margin: 0 0 0.14rem;
  color: var(--text);
}}
.qed-sec-head p {{
  font-size: 0.84rem;
  color: var(--text-muted);
  margin: 0;
}}

/* Compact stage strip in Progress */
.qed-stages {{
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 0.6rem;
  margin: 0.5rem 0 0.9rem;
}}
.qed-stage {{
  display: flex;
  align-items: center;
  gap: 0.55rem;
  padding: 0.58rem 0.85rem;
  border-radius: 0.8rem;
  background: var(--surface);
  border: 1px solid var(--border-subtle);
  font-family: var(--font-ui);
  font-size: 0.88rem;
  color: var(--text-muted);
}}
.qed-stage.done {{
  background: var(--ok-bg);
  border-color: var(--ok-border);
  color: var(--text);
}}
.qed-stage.active {{
  background: var(--accent-bg);
  border-color: var(--accent-border);
  color: var(--accent-text);
}}
.qed-stage.failed {{
  background: var(--bad-bg);
  border-color: var(--bad-border);
  color: var(--bad);
}}
.qed-stage-dot {{
  width: 0.52rem;
  height: 0.52rem;
  border-radius: 50%;
  background: var(--text-dim);
  flex: none;
}}
.qed-stage.done .qed-stage-dot {{ background: var(--ok); }}
.qed-stage.active .qed-stage-dot {{ background: var(--accent); }}
.qed-stage.failed .qed-stage-dot {{ background: var(--bad); }}
.qed-stage-state {{
  margin-left: auto;
  font-family: var(--font-mono);
  font-size: 0.74rem;
  color: var(--text-muted);
}}

/* Status badge pill */
.qed-badge {{
  display: inline-flex;
  align-items: center;
  gap: 0.38rem;
  padding: 0.2rem 0.64rem;
  border-radius: 999px;
  font-size: 0.79rem;
  line-height: 1.25;
  white-space: nowrap;
  border: 1px solid var(--border-subtle);
  background: var(--surface);
  color: var(--text-secondary);
}}
.qed-badge i {{
  width: 0.44rem;
  height: 0.44rem;
  border-radius: 50%;
  background: var(--text-dim);
  display: inline-block;
}}
.qed-badge.ok {{ background: var(--ok-bg); border-color: var(--ok-border); color: var(--ok); }}
.qed-badge.ok i {{ background: var(--ok); }}
.qed-badge.accent {{ background: var(--accent-bg); border-color: var(--accent-border); color: var(--accent-text); }}
.qed-badge.accent i {{ background: var(--accent); }}
.qed-badge.warn {{ background: var(--warn-bg); border-color: var(--warn-border); color: var(--warn); }}
.qed-badge.warn i {{ background: var(--warn); }}
.qed-badge.bad {{ background: var(--bad-bg); border-color: var(--bad-border); color: var(--bad); }}
.qed-badge.bad i {{ background: var(--bad); }}

/* Board message rows (clean matte cards with role accent bar) */
.qed-msg {{
  padding: 0.68rem 0.9rem;
  margin-bottom: 0.52rem;
  border-radius: 0.85rem;
  background: var(--surface);
  border: 1px solid var(--border-subtle);
  border-left: 3px solid var(--role-color, var(--border));
}}
.qed-msg-head {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.45rem;
  font-family: var(--font-ui);
  font-size: 0.84rem;
  color: var(--text-muted);
  margin-bottom: 0.3rem;
}}
.qed-msg-from {{ color: var(--text); font-weight: 600; }}
.qed-msg-to {{ font-family: var(--font-mono); font-size: 0.74rem; color: var(--accent-text); }}
.qed-msg-ts {{ margin-left: auto; font-family: var(--font-mono); font-size: 0.72rem; color: var(--text-dim); }}

/* ------------------------------------------------------------------------- */
/* Input bar & prompt pills                                                  */
/* ------------------------------------------------------------------------- */
[data-testid="stBottomBlockContainer"] {{
  max-width: 1080px;
  margin: 0 auto;
  padding: 0.85rem 24px 18px;
}}
[data-testid="stBottomBlockContainer"] [data-testid="stForm"] {{
  border: 0;
  padding: 0;
}}
[data-testid="stBottomBlockContainer"] [data-testid="stTextArea"] label p,
.qed-pill-cap {{
  font-size: 0.72rem;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--text-muted);
  margin-bottom: 0.22rem;
}}
[data-testid="stBottomBlockContainer"] [data-testid="stTextArea"] [data-baseweb="textarea"] {{
  border-radius: 1.05rem;
  background: var(--surface);
  border: 1px solid var(--border-subtle);
  transition: border-color 150ms ease, background-color 150ms ease;
}}
[data-testid="stBottomBlockContainer"] [data-testid="stTextArea"] [data-baseweb="textarea"]:focus-within {{
  border-color: var(--accent-border);
  background: var(--surface-2);
}}
[data-testid="stBottomBlockContainer"] [data-testid="stTextArea"] textarea {{
  padding: 0.55rem 0.9rem;
  font-size: 0.92rem;
  color: var(--text);
}}
[data-testid="stBottomBlockContainer"] [data-testid="stFormSubmitButton"] button {{
  border-radius: 999px;
  min-height: 2.4rem;
  width: 2.4rem;
  padding: 0;
}}
.qed-pill-ro {{
  border: 1px solid var(--border-subtle);
  border-radius: 1.05rem;
  background: var(--bg-sidebar);
  color: var(--text-secondary);
  padding: 0.54rem 0.92rem;
  font-size: 0.9rem;
  line-height: 1.55;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  max-height: 9.5em;
  overflow-y: auto;
  overscroll-behavior: contain;
}}
.qed-attached {{
  font-family: var(--font-mono);
  font-size: 0.72rem;
  color: var(--text-muted);
  margin-top: -0.5rem;
}}

/* Chips row: pill controls aligned cleanly */
.st-key-chips_row {{
  align-items: flex-end !important;
}}
.st-key-chips_row .stButton button,
.st-key-chips_row [data-testid="stPopover"] button {{
  height: 2.35rem;
  min-height: 0;
  padding: 0 0.95rem;
  font-size: 0.85rem;
  border-radius: 999px;
}}
.st-key-chips_row [data-baseweb="select"] > div {{
  min-height: 2.35rem;
  font-family: var(--font-ui);
  font-size: 0.85rem;
  background: var(--surface);
  border-color: var(--border-subtle);
  border-radius: 999px;
  padding-inline: 0.35rem;
}}

/* Slim attachment drop row */
[data-testid="stBottomBlockContainer"] [data-testid="stFileUploader"] {{
  margin-top: -0.45rem;
}}
[data-testid="stBottomBlockContainer"] [data-testid="stFileUploaderDropzone"] {{
  padding: 0.25rem 0.7rem;
  border-radius: 999px;
  background: transparent;
  border: 1px dashed var(--border);
  min-height: 0;
}}
[data-testid="stBottomBlockContainer"] [data-testid="stFileUploaderDropzone"] button {{
  min-height: 1.65rem;
  padding: 0 0.72rem;
  border-radius: 999px;
  font-size: 0.78rem;
}}
[data-testid="stBottomBlockContainer"] [data-testid="stFileUploaderDropzoneInstructions"] span {{
  display: none;
}}
[data-testid="stBottomBlockContainer"] [data-testid="stFileUploaderDropzoneInstructions"] > div::after {{
  content: "Attach papers or notes for the strategist";
  font-family: var(--font-ui);
  font-size: 0.78rem;
  color: var(--text-muted);
}}

/* Markdown tables & metrics */
[data-testid="stMarkdownContainer"] table {{
  font-size: 0.86rem;
  width: 100%;
  border-collapse: collapse;
}}
[data-testid="stMarkdownContainer"] td {{
  vertical-align: top;
  overflow-wrap: break-word;
  border-color: var(--border-subtle) !important;
}}
[data-testid="stMarkdownContainer"] thead th {{
  position: sticky;
  top: 0;
  background: var(--surface);
  z-index: 1;
  font-family: var(--font-ui);
  color: var(--text-muted);
  border-color: var(--border) !important;
}}
[data-testid="stMetricValue"] > div {{
  line-height: 1.3;
  overflow: visible;
  padding-bottom: 0.1em;
  font-family: var(--font-display);
}}

/* Popovers: matte rounded card with snappy popMenu motion */
[data-testid="stPopoverBody"] {{
  background: var(--surface) !important;
  border: 1px solid var(--border-subtle) !important;
  border-radius: 0.95rem !important;
  box-shadow: 0 12px 32px rgba(0, 0, 0, 0.5) !important;
  animation: qed-pop 150ms var(--ease-out);
}}

/* @-mention menu & KaTeX preview: snappy popMenu enter AND exit */
.qed-mention {{
  position: fixed;
  z-index: 1000;
  max-height: 18rem;
  overflow-y: auto;
  min-width: 16rem;
  max-width: 23rem;
  background: var(--surface);
  border: 1px solid var(--border-subtle);
  border-radius: 0.85rem;
  padding: 0.3rem;
  box-shadow: 0 10px 30px rgba(0, 0, 0, 0.5);
  font-family: var(--font-ui);
  font-size: 0.86rem;
  transform-origin: bottom left;
  opacity: 0;
  transform: scale(0.96) translateY(4px);
  pointer-events: none;
  visibility: hidden;
  transition: opacity 130ms var(--ease-out), transform 130ms var(--ease-out), visibility 130ms;
}}
.qed-mention.open {{
  opacity: 1;
  transform: none;
  pointer-events: auto;
  visibility: visible;
}}
.qed-mention div {{
  display: flex;
  gap: 0.65rem;
  justify-content: space-between;
  align-items: baseline;
  padding: 0.36rem 0.62rem;
  border-radius: 0.55rem;
  cursor: pointer;
  color: var(--text);
  transition: transform 150ms var(--ease-out), background-color 120ms ease, opacity 140ms ease;
}}
.qed-mention div:active {{ transform: scale(0.97); }}
.qed-mention div span {{
  font-family: var(--font-body);
  font-size: 0.76rem;
  color: var(--text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}}
.qed-mention div.on {{ background: var(--accent-bg); color: var(--accent-text); }}
.qed-mention.has-sel div:not(.on) {{ opacity: 0.62; }}
.qed-mention.has-sel div:not(.on):hover {{ opacity: 1; background: var(--surface-hover); }}

.qed-tex {{
  position: fixed;
  z-index: 999;
  box-sizing: border-box;
  overflow: auto;
  background: var(--surface);
  border: 1px solid var(--border-subtle);
  border-radius: 0.95rem;
  padding: 0.58rem 0.92rem 0.68rem;
  box-shadow: 0 10px 30px rgba(0, 0, 0, 0.5);
  color: var(--text);
  font-family: var(--font-body);
  font-size: 0.95rem;
  line-height: 1.6;
  opacity: 0;
  transform: scale(0.97) translateY(4px);
  pointer-events: none;
  visibility: hidden;
  transition: opacity 130ms var(--ease-out), transform 130ms var(--ease-out), visibility 130ms;
}}
.qed-tex.open {{ opacity: 1; transform: none; pointer-events: auto; visibility: visible; }}
.qed-tex-cap {{
  font-family: var(--font-ui);
  font-size: 0.7rem;
  letter-spacing: 0.1em;
  text-transform: uppercase;
  color: var(--text-muted);
  margin-bottom: 0.15rem;
}}
.qed-tex-body {{ white-space: pre-wrap; overflow-wrap: anywhere; }}
.qed-tex .katex-display {{ margin: 0.4em 0; overflow-x: auto; overflow-y: hidden; }}

/* Proof-to-proof diff viewer (Cursor-style section & hunk review) */
.qed-diff-bar {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.45rem;
  margin: 0.25rem 0 0.55rem;
}}
.qed-diff-vs {{
  font-family: var(--font-ui);
  font-size: 0.84rem;
  color: var(--text-secondary);
  margin-right: 0.2rem;
}}
.qed-diff-stat {{
  font-family: var(--font-mono);
  font-size: 0.72rem;
  padding: 0.12rem 0.48rem;
  border-radius: 999px;
  background: var(--surface);
  border: 1px solid var(--border-subtle);
  color: var(--text-muted);
}}
.qed-diff-stat.add {{ background: var(--ok-bg); border-color: var(--ok-border); color: var(--ok); }}
.qed-diff-stat.del {{ background: var(--bad-bg); border-color: var(--bad-border); color: var(--bad); }}
.qed-diff-sec {{
  background: var(--surface);
  border: 1px solid var(--border-subtle);
  border-radius: 0.85rem;
  margin-bottom: 0.65rem;
  overflow: hidden;
}}
.qed-diff-head {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.45rem;
  padding: 0.52rem 0.82rem;
  background: var(--surface-2);
  border-bottom: 1px solid var(--border-subtle);
}}
.qed-diff-title {{
  font-family: var(--font-ui);
  font-size: 0.88rem;
  font-weight: 600;
  color: var(--text);
  margin-right: auto;
}}
.qed-diff-note {{
  padding: 0.45rem 0.82rem;
  font-family: var(--font-body);
  font-size: 0.8rem;
  line-height: 1.45;
  border-bottom: 1px solid var(--border-subtle);
}}
.qed-diff-note.warn {{ background: var(--warn-bg); color: var(--text); }}
.qed-diff-note.warn b {{ color: var(--warn); }}
.qed-diff-note.ok {{ background: var(--ok-bg); color: var(--text); }}
.qed-diff-note.ok b {{ color: var(--ok); }}
.qed-diff-code {{
  font-family: var(--font-mono);
  font-size: 0.76rem;
  line-height: 1.5;
  overflow-x: auto;
  padding: 0.35rem 0;
  user-select: text;
}}
.qed-dl {{
  padding: 0.04rem 0.82rem;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}}
.qed-dl.add {{ background: rgba(95, 211, 141, 0.11); color: #A8ECC2; }}
.qed-dl.del {{ background: rgba(242, 134, 124, 0.12); color: #F7B4AE; }}
.qed-dl.hunk {{ color: var(--accent-text); background: rgba(23, 58, 82, 0.45); padding-block: 0.16rem; margin-top: 0.15rem; }}
.qed-dl.ctx {{ color: var(--text-muted); }}
.qed-diff-unch {{
  padding: 0.5rem 0.82rem;
  font-size: 0.8rem;
  color: var(--text-dim);
}}

/* Live telemetry footer pills & Attention Inbox cards */
.qed-telem {{
  display: inline-flex;
  align-items: center;
  gap: 0.45rem;
  height: 2.35rem;
  padding: 0 0.78rem;
  border-radius: 999px;
  background: var(--surface);
  border: 1px solid var(--border-subtle);
  font-family: var(--font-mono);
  font-size: 0.72rem;
  color: var(--text-muted);
  white-space: nowrap;
}}
.qed-telem b {{ color: var(--text-secondary); font-weight: 600; }}
.qed-telem.warn {{ background: var(--warn-bg); border-color: var(--warn-border); color: var(--warn); }}
.st-key-inbox_pop_alert [data-testid="stPopover"] button,
.st-key-inbox_pop_alert button {{
  background: var(--warn-bg) !important;
  border-color: var(--warn-border) !important;
  color: var(--warn) !important;
}}
.qed-inbox-card {{
  padding: 0.58rem 0.74rem;
  border-radius: 0.75rem;
  background: var(--surface-2);
  border: 1px solid var(--border-subtle);
  border-left: 3px solid var(--border);
  margin-bottom: 0.45rem;
}}
.qed-inbox-card.bad {{ border-left-color: var(--bad); }}
.qed-inbox-card.warn {{ border-left-color: var(--warn); }}
.qed-inbox-card.accent {{ border-left-color: var(--accent); }}
.qed-inbox-title {{
  font-family: var(--font-ui);
  font-size: 0.86rem;
  font-weight: 600;
  color: var(--text);
  margin-bottom: 0.14rem;
}}
.qed-inbox-detail {{
  font-family: var(--font-body);
  font-size: 0.78rem;
  color: var(--text-muted);
  line-height: 1.42;
}}
.qed-ctx-row {{
  padding: 0.48rem 0.65rem;
  border-radius: 0.65rem;
  background: var(--surface-2);
  border: 1px solid var(--border-subtle);
  margin-bottom: 0.4rem;
}}
.qed-ctx-top {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
  margin-bottom: 0.16rem;
}}
.qed-ctx-scope {{
  font-family: var(--font-mono);
  font-size: 0.68rem;
  color: var(--text-dim);
}}

/* Hero (new project view) */
.qed-hero {{ text-align: center; margin-top: 20dvh; margin-bottom: 1.2rem; }}
.qed-hero h1 {{ font-weight: 600; font-size: 2.8rem; letter-spacing: 0.06em; margin: 0 0 0.3rem; color: var(--text); }}
.qed-hero p {{ font-family: var(--font-body); color: var(--text-muted); font-size: 0.96rem; margin: 0; }}

@keyframes qed-pop {{
  from {{ opacity: 0; transform: scale(0.97); }}
  to {{ opacity: 1; transform: none; }}
}}

@media (prefers-reduced-motion: reduce) {{
  *, *::before, *::after {{
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.01ms !important;
  }}
  .stButton button:active,
  [data-testid="stPopover"] button:active,
  [data-testid="stButtonGroup"] button:active,
  [data-testid="stExpander"] summary:active,
  [data-testid="stFormSubmitButton"] button:active {{
    transform: none !important;
  }}
}}
</style>"""


# Politodo-inspired ResizeObserver slidingPill (GPU translate3d, instant first
# paint) + global '/' search shortcut outside inputs.
_UX_JS = """<script>
(function (window, document) {
  if (window.__qedUx) return;
  window.__qedUx = true;

  const isTextInput = el => {
    if (!el) return false;
    const tag = el.tagName;
    return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || el.isContentEditable;
  };

  function placePill(group, animate) {
    const inner = group.firstElementChild;
    if (!inner) return;
    const active = inner.querySelector('button[aria-checked="true"], button[aria-pressed="true"], button[kind="segmented_controlActive"]');
    let pill = inner.querySelector(':scope > .qed-slide-pill');
    if (!active) {
      if (pill) pill.style.opacity = "0";
      group.classList.remove("qed-has-pill");
      return;
    }
    const isNew = !pill;
    if (!pill) {
      pill = document.createElement("div");
      pill.className = "qed-slide-pill";
      pill.setAttribute("aria-hidden", "true");
      inner.prepend(pill);
    }
    group.classList.add("qed-has-pill");
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const instant = !animate || isNew || reduced;
    if (instant) pill.style.transition = "none";
    pill.style.opacity = "1";
    pill.style.width = active.offsetWidth + "px";
    pill.style.height = active.offsetHeight + "px";
    pill.style.transform = "translate3d(" + active.offsetLeft + "px, " + active.offsetTop + "px, 0)";
    if (instant) { void pill.offsetWidth; pill.style.transition = ""; }
  }

  const observed = new WeakSet();
  const ro = new window.ResizeObserver(entries => {
    for (const ent of entries) {
      const g = ent.target.closest('[data-testid="stButtonGroup"]');
      if (g) placePill(g, false);
    }
  });

  function syncPills(animate) {
    document.querySelectorAll('[data-testid="stButtonGroup"]').forEach(g => {
      if (!observed.has(g)) { observed.add(g); ro.observe(g); }
      placePill(g, animate);
    });
  }

  let raf = 0;
  const scheduleSync = () => {
    if (raf) return;
    raf = window.requestAnimationFrame(() => { raf = 0; syncPills(true); });
  };
  new window.MutationObserver(scheduleSync).observe(document.body, {
    childList: true, subtree: true, attributes: true,
    attributeFilter: ["aria-checked", "aria-pressed", "kind", "class"]
  });
  window.addEventListener("resize", () => syncPills(false));
  window.setTimeout(() => syncPills(false), 60);
  syncPills(false);

  document.addEventListener("keydown", e => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const inInput = isTextInput(document.activeElement);
    if (e.key === "Escape" && inInput && document.activeElement.placeholder && document.activeElement.placeholder.includes("Search")) {
      document.activeElement.blur();
      return;
    }
    if (inInput) return;
    if (e.key === "/") {
      const search = document.querySelector('section[data-testid="stSidebar"] input[placeholder*="Search"]');
      if (search) { e.preventDefault(); search.focus(); search.select(); }
    } else if (e.key >= "1" && e.key <= "7") {
      const btns = document.querySelectorAll('.st-key-top_center [data-testid="stButtonGroup"] button');
      const idx = Number(e.key) - 1;
      if (btns[idx]) { e.preventDefault(); btns[idx].click(); }
    } else if (e.key === ",") {
      const btn = document.querySelector('.st-key-top_settings_off button, .st-key-top_settings_on button');
      if (btn) { e.preventDefault(); btn.click(); }
    }
  });
})(window.parent, window.parent.document);
</script>"""


def inject(ui_scale: float = 1.0) -> None:
    """Inject global theme tokens, fonts, rem scaling, surfaces, and motion."""
    st.html(_css(clamp_scale(ui_scale)))
    components.html(_UX_JS, height=0)


# ---------------------------------------------------------------------------
# Shared UI primitives (matching UI_changes.mp4)
# ---------------------------------------------------------------------------

def empty_state(title: str, detail: str = "") -> None:
    """Unified, calm empty state used across every view."""
    sub = f'<div class="qed-empty-sub">{html_lib.escape(detail)}</div>' if detail else ""
    st.html(f'<div class="qed-empty"><div class="qed-empty-title">{html_lib.escape(title)}</div>{sub}</div>')


def section_header(title: str, subtitle: str = "") -> None:
    """Consistent view/section header with Quicksand display title + body caption."""
    sub = f"<p>{html_lib.escape(subtitle)}</p>" if subtitle else ""
    st.html(f'<div class="qed-sec-head"><h3>{html_lib.escape(title)}</h3>{sub}</div>')


def status_badge_html(label: str, tone: str = "neutral") -> str:
    """Calm themed status pill."""
    cls = tone if tone in ("ok", "accent", "warn", "bad") else ""
    return f'<span class="qed-badge {cls}"><i></i>{html_lib.escape(label)}</span>'


def spinner_html() -> str:
    """Minimal rotating arc spinner (REFRESH in UI_changes.mp4)."""
    return '<span class="qed-spin" aria-hidden="true"></span>'


def progress_ring_html(percent: int, title: str, subtitle: str = "", done: bool = False) -> str:
    """Circular SVG progress ring that morphs to a checkmark at completion (PROGRESS)."""
    pct = max(0, min(100, int(percent)))
    circ = 2 * 3.14159 * 18
    offset = circ * (1 - pct / 100.0)
    center = "✓" if done else f"{pct}%"
    cls = "qed-ring done" if done else "qed-ring"
    sub = f'<span class="qed-ring-sub">{html_lib.escape(subtitle)}</span>' if subtitle else ""
    return (
        f'<div class="qed-ring-wrap">'
        f'<div class="{cls}">'
        f'<svg viewBox="0 0 44 44">'
        f'<circle class="qed-ring-bg" cx="22" cy="22" r="18"/>'
        f'<circle class="qed-ring-fg" cx="22" cy="22" r="18" '
        f'stroke-dasharray="{circ:.2f}" stroke-dashoffset="{offset:.2f}"/>'
        f'</svg>'
        f'<span class="qed-ring-val">{center}</span>'
        f'</div>'
        f'<div class="qed-ring-meta"><span class="qed-ring-title">{html_lib.escape(title)}</span>{sub}</div>'
        f'</div>'
    )


def checklist_html(items: list[tuple[str, bool]], all_done_label: str = "All verified") -> str:
    """Rounded-square checklist that collapses to a crisp pill when complete (CHECKLIST)."""
    if items and all(done for _, done in items):
        return f'<span class="qed-all-done">✓ {html_lib.escape(all_done_label)}</span>'
    parts = []
    for label, done in items:
        mark = "✓" if done else ""
        parts.append(
            f'<span class="qed-chk{" on" if done else ""}">'
            f'<span class="qed-chk-box">{mark}</span>{html_lib.escape(label)}</span>'
        )
    return '<div class="qed-checks">' + "".join(parts) + "</div>"


def agent_stack_html(agents: list[tuple[str, str, str]], max_show: int = 4) -> str:
    """Overlapping role avatar cluster that fans out on hover (STACK).
    Each entry is ``(initial, full_name, hex_color)``."""
    if not agents:
        return ""
    shown = agents[:max_show]
    extra = len(agents) - len(shown)
    avs = [
        f'<span class="qed-av" style="background:{color}" title="{html_lib.escape(name)}">'
        f'{html_lib.escape(init)}</span>'
        for init, name, color in shown
    ]
    if extra > 0:
        avs.append(f'<span class="qed-av qed-av-more" title="{extra} more working">+{extra}</span>')
    return '<span class="qed-stack">' + "".join(avs) + "</span>"


def notify_badge_html(count: int, label: str = "needs input") -> str:
    """Compact pill badge with circular count (NOTIFY)."""
    if count <= 0:
        return ""
    return (
        f'<span class="qed-notify">'
        f'<span class="qed-notify-n">{count}</span>'
        f'<span>{html_lib.escape(label)}</span>'
        f'</span>'
    )


def meter_html(used: int, total: int, label: str = "") -> str:
    """Compact horizontal fill meter (BATTERY)."""
    pct = max(0, min(100, round(100 * used / total))) if total > 0 else 0
    cls = "qed-meter ok" if pct >= 100 else "qed-meter"
    lbl = f"<span>{html_lib.escape(label)}</span>" if label else ""
    return (
        f'<span class="{cls}">{lbl}'
        f'<span class="qed-meter-bar"><span class="qed-meter-fill" style="width:{pct}%"></span></span>'
        f'<span>{used}/{total}</span></span>'
    )


def css_vars_json(ui_scale: float = 1.0) -> str:
    """Export tokens and scale as JSON for isolated iframe components."""
    return json.dumps({"tokens": TOKENS, "ui_scale": clamp_scale(ui_scale), "fonts_url": FONTS_URL})

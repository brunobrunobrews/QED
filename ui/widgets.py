"""Custom widgets: model wheel, rolling save pill, copy pill, tactile slider,
and toast stack.

Built on ``st.components.v2`` (JS runs in the app page, no iframe). Styled with
the shared CSS variables from ``ui/theme.py`` to match Politodo's warm palette
and the tactile controls from the UI reference showcase.
"""

import time

import streamlit as st

# ---------------------------------------------------------------------------
# Model wheel: Role | Model | Effort, three snapping columns
# ---------------------------------------------------------------------------

_WHEEL_CSS = """
.qw { position: relative; display: grid; grid-template-columns: 7.2rem 9.8rem 6.6rem; gap: 0.25rem;
      padding: 0 0.5rem; user-select: none; -webkit-touch-callout: none;
      font-family: var(--font-ui, "Molengo", sans-serif); font-size: 0.86rem; line-height: 1;
      color: var(--text, #ECEBE4); }
.qw-band { position: absolute; left: 0.25rem; right: 0.25rem; top: 84px; height: 28px; border-radius: 999px;
           background: var(--accent-bg, #173A52);
           border: 1px solid var(--accent-border, rgba(157,211,245,.38));
           pointer-events: none; box-sizing: border-box; }
.qw-col { height: 196px; overflow-y: scroll; scroll-snap-type: y mandatory; scrollbar-width: none;
          outline: none; perspective: 400px;
          -webkit-mask-image: linear-gradient(transparent, #000 32%, #000 68%, transparent);
                  mask-image: linear-gradient(transparent, #000 32%, #000 68%, transparent); }
.qw-col::-webkit-scrollbar { display: none; }
.qw-pad { height: 84px; }
.qw-it { height: 28px; line-height: 28px; scroll-snap-align: center; white-space: nowrap;
         overflow: hidden; text-overflow: ellipsis; padding: 0 0.55rem; cursor: pointer;
         transform-origin: center; will-change: transform, opacity; }
.qw-col:focus-visible { box-shadow: inset 0 0 0 1px var(--accent-border, rgba(157,211,245,.4)); border-radius: 0.65rem; }
.qw-head { display: grid; grid-template-columns: 7.2rem 9.8rem 6.6rem; gap: 0.25rem; padding: 0 0.5rem 0.4rem;
           font-family: var(--font-ui, "Molengo", sans-serif); font-weight: 600; font-size: 0.68rem;
           letter-spacing: 0.08em; text-transform: uppercase; color: var(--text-muted, #9A998F); }
.qw-head span { padding: 0 0.55rem; }
.qw-note { padding: 0.55rem 0.9rem 0; font-family: var(--font-body, "Open Sans", sans-serif);
           font-size: 0.78rem; line-height: 1.45; color: var(--text-muted, #9A998F); min-height: 2.8em; }
.qw.off { opacity: 0.48; pointer-events: none; }
.qw-edit { position: absolute; top: 84px; height: 28px; box-sizing: border-box; z-index: 2;
           padding: 0 0.6rem; border-radius: 999px;
           border: 1px solid var(--accent-border, rgba(157,211,245,.45));
           background: var(--bg-sidebar, #181816); color: var(--text, #ECEBE4);
           font-family: var(--font-mono, monospace); font-weight: 600; font-size: 0.8rem; outline: none; }
"""

_WHEEL_JS = """
const ROW = 28;
export default function(component) {
  const { data, parentElement, setTriggerValue } = component;
  let root = parentElement.querySelector('.qw-root');
  if (!root) {
    root = document.createElement('div');
    root.className = 'qw-root';
    root.innerHTML = '<div class="qw-head"><span>Role</span><span>Model</span><span>Effort</span></div>' +
      '<div class="qw"><div class="qw-band"></div>' +
      '<div class="qw-col" tabindex="0" data-c="role"></div>' +
      '<div class="qw-col" tabindex="0" data-c="model"></div>' +
      '<div class="qw-col" tabindex="0" data-c="effort"></div></div><div class="qw-note"></div>';
    parentElement.appendChild(root);
    root._st = { role: null, lists: {}, quiet: {} };
    root.querySelectorAll('.qw-col').forEach(col => setup(root, col));
  }
  root._data = data;
  root._send = setTriggerValue;
  root.querySelector('.qw').classList.toggle('off', !!data.disabled);
  const st = root._st;
  const roles = data.roles;
  if (!st.role || !roles.find(r => r.id === st.role)) st.role = data.role || roles[0].id;
  fill(root, 'role', roles.map(r => [r.id, r.label]));
  fill(root, 'model', data.models.map(m => [m, m]));
  showRole(root, false);
}

function cur(root) { return root._data.roles.find(r => r.id === root._st.role); }

function fill(root, c, items) {
  const st = root._st, key = JSON.stringify(items);
  if (st.lists[c] === key) return;
  st.lists[c] = key;
  const col = root.querySelector(`[data-c="${c}"]`);
  col.innerHTML = '<div class="qw-pad"></div>' +
    items.map(([v, l]) => `<div class="qw-it" data-v="${encodeURIComponent(v)}">${l}</div>`).join('') +
    '<div class="qw-pad"></div>';
  col.querySelectorAll('.qw-it').forEach((it, i) => {
    it.onclick = () => go(root, col, i, true);
    if (c === 'model') it.ondblclick = () => { go(root, col, i, true); edit(root, col); };
  });
}

function values(col) { return [...col.querySelectorAll('.qw-it')].map(it => decodeURIComponent(it.dataset.v)); }

function go(root, col, i, smooth) {
  root._st.quiet[col.dataset.c] = !smooth ? 2 : 0;
  col.scrollTo({ top: i * ROW, behavior: smooth ? 'smooth' : 'instant' });
  shade(col);
}

function showRole(root, smooth) {
  const r = cur(root), st = root._st;
  fill(root, 'effort', r.efforts.map(e => [e[0], e[1]]));
  for (const [c, v] of [['role', r.id], ['model', r.model], ['effort', r.effort]]) {
    const col = root.querySelector(`[data-c="${c}"]`), i = values(col).indexOf(v);
    if (i >= 0 && Math.round(col.scrollTop / ROW) !== i) { st.quiet[c] = 1; col.scrollTo({ top: i * ROW, behavior: smooth ? 'smooth' : 'instant' }); }
    shade(col);
  }
  root.querySelector('.qw-note').textContent = r.help || '';
}

function shade(col) {
  const mid = col.scrollTop + 84 + ROW / 2;
  col.querySelectorAll('.qw-it').forEach((it, i) => {
    const d = (84 + i * ROW + ROW / 2 - mid) / ROW, a = Math.min(Math.abs(d), 4);
    it.style.opacity = Math.max(.16, 1 - a * .26);
    it.style.transform = `rotateX(${-d * 14}deg) scale(${1 - a * .035})`;
    it.style.fontWeight = a < .5 ? 600 : 400;
    it.style.color = a < .5 ? 'var(--accent-text, #9DD3F5)' : 'var(--text, #ECEBE4)';
  });
}

function setup(root, col) {
  let t = null, last = col.scrollTop, lastT = performance.now(), raf = 0;
  col.addEventListener('scroll', () => {
    const now = performance.now(), v = Math.abs(col.scrollTop - last) / Math.max(1, now - lastT);
    last = col.scrollTop; lastT = now;
    col.style.filter = v > .4 ? `blur(${Math.min(1.1, v * .45)}px)` : '';
    if (!raf) raf = requestAnimationFrame(() => { raf = 0; shade(col); });
    clearTimeout(t);
    t = setTimeout(() => { col.style.filter = ''; settle(root, col); }, 130);
  }, { passive: true });
  col.addEventListener('keydown', e => {
    const i = Math.round(col.scrollTop / ROW), n = col.querySelectorAll('.qw-it').length;
    if (e.key === 'ArrowDown' && i < n - 1) { go(root, col, i + 1, true); e.preventDefault(); }
    if (e.key === 'ArrowUp' && i > 0) { go(root, col, i - 1, true); e.preventDefault(); }
  });
}

function edit(root, col) {
  const r = cur(root), box = root.querySelector('.qw');
  root.querySelector('.qw-edit')?.remove();
  const inp = document.createElement('input');
  inp.className = 'qw-edit'; inp.spellcheck = false;
  inp.value = r.model_id || r.model; inp.placeholder = 'claude-… / gemini-… / gpt-…';
  inp.style.left = col.offsetLeft + 'px'; inp.style.width = col.offsetWidth + 'px';
  box.appendChild(inp); inp.focus(); inp.select();
  let done = false;
  const close = (save) => {
    if (done) return; done = true;
    const v = inp.value.trim(); inp.remove();
    if (save && v && v !== r.model_id && v !== r.model) root._send('pick', { role: r.id, field: 'model', value: v, t: Date.now() });
  };
  inp.onkeydown = e => { if (e.key === 'Enter') close(true); if (e.key === 'Escape') { e.stopPropagation(); close(false); } };
  inp.onblur = () => close(false);
}

function settle(root, col) {
  const c = col.dataset.c, st = root._st, vals = values(col);
  const v = vals[Math.max(0, Math.min(vals.length - 1, Math.round(col.scrollTop / ROW)))];
  if (st.quiet[c]) { st.quiet[c] = 0; return; }
  const r = cur(root);
  if (c === 'role') { if (v !== st.role) { st.role = v; showRole(root, true); } return; }
  const field = c === 'model' ? 'model' : 'effort';
  if (v === r[field]) return;
  r[field] = v;
  root._send('pick', { role: r.id, field, value: v, t: Date.now() });
}
"""

_wheel = None


def model_wheel(key: str, roles: list[dict], models: list[str], disabled: bool, on_pick) -> None:
    """Three snapping columns: Role | Model | Effort."""
    global _wheel
    if _wheel is None:
        _wheel = st.components.v2.component("qed_model_wheel", css=_WHEEL_CSS, js=_WHEEL_JS,
                                            isolate_styles=False)

    def _cb():
        v = st.session_state.get(key)
        pick = (v.get("pick") if hasattr(v, "get") else getattr(v, "pick", None)) if v else None
        if pick:
            on_pick(pick["role"], pick["field"], pick["value"])

    _wheel(key=key, data={"roles": roles, "models": models, "disabled": disabled},
           on_pick_change=_cb)


# ---------------------------------------------------------------------------
# Save button: a capsule pill whose label rolls between states (Save -> Saved)
# ---------------------------------------------------------------------------

_SAVE_CSS = """
.qs { display: inline-flex; align-items: center; gap: 0.5rem; height: 2.35rem; padding: 0 1.15rem;
      border-radius: 999px; border: 1px solid var(--accent-border, rgba(157,211,245,.38)); cursor: pointer;
      background: var(--accent-bg, #173A52); color: var(--accent-text, #9DD3F5);
      font-family: var(--font-ui, "Molengo", sans-serif); font-weight: 600; font-size: 0.9rem;
      user-select: none; -webkit-touch-callout: none; touch-action: manipulation;
      transition: transform 150ms var(--ease-out, cubic-bezier(0.23,1,0.32,1)),
                  background-color 220ms ease, color 220ms ease, border-color 220ms ease, width 240ms ease;
      overflow: hidden; }
.qs:hover { background: var(--accent-bg-strong, #1E4B6A); }
.qs:active { transform: scale(0.97); }
.qs[data-s="saved"] { background: var(--ok-bg, rgba(95,211,141,.14));
                      border-color: var(--ok-border, rgba(95,211,141,.34));
                      color: var(--ok, #5FD38D); }
.qs[data-s="same"] { background: var(--surface, #1C1C1A);
                     border-color: var(--border-subtle, #262623);
                     color: var(--text-muted, #9A998F); }
.qs-ic { width: 1rem; height: 1rem; flex: none; }
.qs-win { position: relative; display: inline-block; height: 1.25rem; overflow: hidden;
          vertical-align: middle; transition: width 240ms var(--ease-out, cubic-bezier(0.23,1,0.32,1)); }
.qs-lab { display: inline-block; height: 1.25rem; line-height: 1.25rem; white-space: nowrap; }
.qs-win .out { position: absolute; left: 0; top: 0; animation: qsOut 240ms var(--ease-out, cubic-bezier(0.23,1,0.32,1)) forwards; }
.qs-win .in { animation: qsIn 240ms var(--ease-out, cubic-bezier(0.23,1,0.32,1)); }
@keyframes qsOut { to { transform: translateY(-100%); opacity: 0; filter: blur(1.2px); } }
@keyframes qsIn { from { transform: translateY(100%); opacity: 0; filter: blur(1.2px); } }
@media (prefers-reduced-motion: reduce) {
  .qs:active { transform: none; }
  .qs-win .out, .qs-win .in { animation: none; }
  .qs-win .out { display: none; }
}
"""

_SAVE_JS = """
const ICON = {
  idle: '<svg class="qs-ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M5 3h11l3 3v15H5z"/><path d="M8 3v5h7V3M8 21v-7h8v7"/></svg>',
  saved: '<svg class="qs-ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
  same: '<svg class="qs-ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="8"/><path d="M8 12h8"/></svg>',
};
export default function(component) {
  const { data, parentElement, setTriggerValue } = component;
  let b = parentElement.querySelector('.qs');
  if (!b) {
    b = document.createElement('button');
    b.className = 'qs'; b.type = 'button';
    b.innerHTML = '<span class="qs-icw"></span><span class="qs-win"><span class="qs-lab in"></span></span>';
    parentElement.appendChild(b);
    b._seen = data.nonce;
    set(b, 'idle', data.label, false);
    b.onclick = () => { if (!b.disabled) { set(b, 'idle', 'Saving…', true); b._send('click', Date.now()); } };
  }
  b._send = setTriggerValue;
  b._label = data.label;
  b.disabled = !!data.disabled;
  b.style.opacity = data.disabled ? .5 : 1;
  if (data.nonce && data.nonce !== b._seen) {
    b._seen = data.nonce;
    set(b, data.result, data.result_label, true);
    clearTimeout(b._t);
    b._t = setTimeout(() => set(b, 'idle', b._label, true), 2000);
  }
}
function set(b, s, text, roll) {
  b.dataset.s = s;
  b.querySelector('.qs-icw').innerHTML = ICON[s] || ICON.idle;
  const win = b.querySelector('.qs-win'), old = win.querySelector('.qs-lab:not(.out)');
  if (old && old.textContent === text) return;
  const n = document.createElement('span');
  n.className = 'qs-lab' + (roll ? ' in' : ''); n.textContent = text;
  if (old && roll) { old.classList.add('out'); setTimeout(() => old.remove(), 260); } else if (old) old.remove();
  win.querySelectorAll('.out').forEach(o => { if (o !== old) o.remove(); });
  win.appendChild(n);
  win.style.width = Math.ceil(n.scrollWidth) + 'px';
}
"""

_save = None


def save_button(key: str, label: str, on_click, disabled: bool = False) -> None:
    """A pill button whose label rolls to "Saved" (or "No changes") after ``on_click()``."""
    global _save
    if _save is None:
        _save = st.components.v2.component("qed_save_button", css=_SAVE_CSS, js=_SAVE_JS,
                                           isolate_styles=False)
    rk = f"{key}__result"

    def _cb():
        st.session_state[rk] = {"nonce": time.time(), "saved": bool(on_click())}

    r = st.session_state.get(rk) or {}
    _save(key=key, width="content", on_click_change=_cb,
          data={"label": label, "disabled": disabled, "nonce": r.get("nonce"),
                "result": "saved" if r.get("saved") else "same",
                "result_label": "Saved" if r.get("saved") else "No changes"})


# ---------------------------------------------------------------------------
# COPY pill (UI_changes.mp4 00:06-00:12): monospace field + copy icon morphing
# to checkmark with floating COPIED badge above
# ---------------------------------------------------------------------------

_COPY_CSS = """
.qcp-wrap { position: relative; display: flex; flex-direction: column; gap: 0.25rem; width: 100%; }
.qcp-lbl { font-family: var(--font-ui, "Molengo", sans-serif); font-size: 0.72rem;
           letter-spacing: 0.08em; text-transform: uppercase; color: var(--text-muted, #9A998F); }
.qcp { position: relative; display: flex; align-items: center; justify-content: space-between; gap: 0.6rem;
       padding: 0.34rem 0.38rem 0.34rem 0.85rem; border-radius: 0.85rem;
       background: var(--surface, #1C1C1A); border: 1px solid var(--border-subtle, #262623); }
.qcp-val { font-family: var(--font-mono, monospace); font-size: 0.8rem; color: var(--text-secondary, #B4B2A9);
           white-space: nowrap; overflow: hidden; text-overflow: ellipsis; user-select: text; min-width: 0; }
.qcp-btn { position: relative; flex: none; width: 2rem; height: 2rem; border-radius: 0.58rem;
           border: 1px solid var(--border-subtle, #262623); background: var(--surface-2, #242421);
           color: var(--text, #ECEBE4); display: inline-flex; align-items: center; justify-content: center;
           cursor: pointer; touch-action: manipulation;
           transition: transform 150ms var(--ease-out, cubic-bezier(0.23,1,0.32,1)),
                       background-color 150ms ease, color 150ms ease, border-color 150ms ease; }
.qcp-btn:hover { background: var(--surface-hover, #2C2C29); border-color: var(--border, #343430); }
.qcp-btn:active { transform: scale(0.95); }
.qcp-btn.done { background: var(--ok-bg, rgba(95,211,141,.14)); border-color: var(--ok-border, rgba(95,211,141,.34));
                color: var(--ok, #5FD38D); }
.qcp-btn svg { width: 0.98rem; height: 0.98rem; }
.qcp-pop { position: absolute; right: 0; bottom: calc(100% + 0.4rem); pointer-events: none;
           padding: 0.16rem 0.55rem; border-radius: 999px;
           background: var(--pill-fill, #ECEBE4); color: var(--pill-ink, #141413);
           font-family: var(--font-mono, monospace); font-size: 0.66rem; font-weight: 700;
           letter-spacing: 0.08em; text-transform: uppercase;
           opacity: 0; transform: translateY(4px) scale(0.92);
           transition: opacity 150ms var(--ease-out, cubic-bezier(0.23,1,0.32,1)),
                       transform 170ms var(--ease-out, cubic-bezier(0.23,1,0.32,1)); }
.qcp-btn.done .qcp-pop { opacity: 1; transform: translateY(0) scale(1); }
@media (prefers-reduced-motion: reduce) { .qcp-btn:active { transform: none; } .qcp-pop { transition: opacity 100ms; } }
"""

_COPY_JS = """
const IC_COPY = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2.5"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>';
const IC_DONE = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>';
export default function(component) {
  const { data, parentElement } = component;
  let wrap = parentElement.querySelector('.qcp-wrap');
  if (!wrap) {
    wrap = document.createElement('div');
    wrap.className = 'qcp-wrap';
    wrap.innerHTML = '<div class="qcp-lbl"></div><div class="qcp"><span class="qcp-val"></span>' +
      '<button type="button" class="qcp-btn" aria-label="Copy"><span class="qcp-ic"></span><span class="qcp-pop">Copied</span></button></div>';
    parentElement.appendChild(wrap);
    const btn = wrap.querySelector('.qcp-btn');
    btn.querySelector('.qcp-ic').innerHTML = IC_COPY;
    btn.onclick = () => {
      const text = wrap._val || '';
      const ok = () => {
        btn.classList.add('done');
        btn.querySelector('.qcp-ic').innerHTML = IC_DONE;
        clearTimeout(btn._t);
        btn._t = setTimeout(() => { btn.classList.remove('done'); btn.querySelector('.qcp-ic').innerHTML = IC_COPY; }, 1600);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(ok).catch(() => { fallbackCopy(text); ok(); });
      } else { fallbackCopy(text); ok(); }
    };
  }
  wrap._val = data.copy_text || data.value || '';
  const lbl = wrap.querySelector('.qcp-lbl');
  lbl.textContent = data.label || '';
  lbl.style.display = data.label ? 'block' : 'none';
  const valEl = wrap.querySelector('.qcp-val');
  valEl.textContent = data.value || '';
  valEl.title = data.value || '';
}
function fallbackCopy(t) {
  const ta = document.createElement('textarea'); ta.value = t; ta.style.position = 'fixed'; ta.style.opacity = '0';
  document.body.appendChild(ta); ta.select(); try { document.execCommand('copy'); } catch (e) {} ta.remove();
}
"""

_copy = None


def copy_pill(key: str, value: str, label: str = "", copy_text: str | None = None) -> None:
    """Matte monospace copy pill with checkmark morph and floating COPIED badge."""
    global _copy
    if _copy is None:
        _copy = st.components.v2.component("qed_copy_pill", css=_COPY_CSS, js=_COPY_JS,
                                           isolate_styles=False)
    _copy(key=key, data={"value": value, "label": label, "copy_text": copy_text if copy_text is not None else value})


# ---------------------------------------------------------------------------
# SLIDER (UI_changes.mp4 00:00-00:02, 00:16-00:19 + Politodo Slider.svelte):
# end-cap ticks, filled track, hollow-ring thumb, floating percentage pill
# ---------------------------------------------------------------------------

_SLIDER_CSS = """
.qsl { position: relative; padding: 1.7rem 0.25rem 0.35rem; max-width: 24rem; user-select: none; }
.qsl-rail { position: relative; height: 1.5rem; display: flex; align-items: center; }
.qsl-track { position: absolute; left: 0; right: 0; height: 0.26rem; border-radius: 999px;
             background: var(--surface-hover, #2C2C29); pointer-events: none; }
.qsl-tick { position: absolute; top: 50%; width: 2px; height: 0.72rem; border-radius: 2px;
            background: var(--border, #343430); transform: translateY(-50%); pointer-events: none; }
.qsl-tick.l { left: 0; } .qsl-tick.r { right: 0; }
.qsl-fill { position: absolute; left: 0; top: 50%; height: 0.26rem; transform: translateY(-50%);
            border-radius: 999px; background: var(--accent-text, #9DD3F5); pointer-events: none; }
.qsl-pill { position: absolute; top: 0; transform: translateX(-50%);
            padding: 0.14rem 0.52rem; border-radius: 999px;
            background: var(--surface-2, #242421); border: 1px solid var(--border, #343430);
            color: var(--text, #ECEBE4); font-family: var(--font-mono, monospace);
            font-size: 0.72rem; font-weight: 600; white-space: nowrap; pointer-events: none;
            transition: background-color 140ms ease, color 140ms ease, border-color 140ms ease, transform 140ms var(--ease-out); }
.qsl.drag .qsl-pill { background: var(--accent-bg, #173A52); border-color: var(--accent-border, rgba(157,211,245,.4));
                      color: var(--accent-text, #9DD3F5); transform: translateX(-50%) scale(1.06); }
.qsl input[type="range"] { position: relative; z-index: 2; width: 100%; height: 1.5rem; margin: 0;
                           background: transparent; -webkit-appearance: none; appearance: none; cursor: pointer; }
.qsl input[type="range"]::-webkit-slider-runnable-track { height: 0.26rem; background: transparent; }
.qsl input[type="range"]::-webkit-slider-thumb {
  -webkit-appearance: none; appearance: none; width: 1.1rem; height: 1.1rem; margin-top: -0.42rem;
  border-radius: 50%; background: var(--bg, #141413); border: 3px solid var(--accent-text, #9DD3F5);
  box-shadow: 0 2px 8px rgba(0,0,0,.45);
  transition: transform 140ms var(--ease-out), box-shadow 140ms ease; }
.qsl.drag input[type="range"]::-webkit-slider-thumb {
  transform: scale(1.14); box-shadow: 0 0 0 5px rgba(157,211,245,.16); }
.qsl input[type="range"]::-moz-range-thumb {
  width: 1.1rem; height: 1.1rem; border-radius: 50%; background: var(--bg, #141413);
  border: 3px solid var(--accent-text, #9DD3F5); box-shadow: 0 2px 8px rgba(0,0,0,.45); }
.qsl-ends { display: flex; justify-content: space-between; margin-top: 0.2rem;
            font-family: var(--font-mono, monospace); font-size: 0.68rem; color: var(--text-dim, #6F6E68); }
"""

_SLIDER_JS = """
export default function(component) {
  const { data, parentElement, setTriggerValue } = component;
  let root = parentElement.querySelector('.qsl');
  if (!root) {
    root = document.createElement('div');
    root.className = 'qsl';
    root.innerHTML = '<div class="qsl-pill"></div>' +
      '<div class="qsl-rail"><div class="qsl-track"></div><span class="qsl-tick l"></span><span class="qsl-tick r"></span>' +
      '<div class="qsl-fill"></div><input type="range"></div>' +
      '<div class="qsl-ends"><span class="qsl-min"></span><span class="qsl-max"></span></div>';
    parentElement.appendChild(root);
    const inp = root.querySelector('input');
    inp.addEventListener('pointerdown', () => root.classList.add('drag'));
    const endDrag = () => root.classList.remove('drag');
    inp.addEventListener('pointerup', endDrag);
    inp.addEventListener('pointercancel', endDrag);
    inp.addEventListener('blur', endDrag);
    inp.addEventListener('input', () => paint(root, Number(inp.value)));
    inp.addEventListener('change', () => {
      const v = Number(inp.value);
      paint(root, v);
      if (root._send) root._send('val', { value: v, t: Date.now() });
    });
  }
  root._data = data;
  root._send = setTriggerValue;
  const inp = root.querySelector('input');
  inp.min = data.min; inp.max = data.max; inp.step = data.step;
  if (!root.classList.contains('drag')) { inp.value = data.value; paint(root, Number(data.value)); }
  root.querySelector('.qsl-min').textContent = data.min + (data.unit || '');
  root.querySelector('.qsl-max').textContent = data.max + (data.unit || '');
}
function paint(root, v) {
  const d = root._data, pct = d.max > d.min ? Math.max(0, Math.min(100, (v - d.min) / (d.max - d.min) * 100)) : 0;
  root.querySelector('.qsl-fill').style.width = pct + '%';
  const pill = root.querySelector('.qsl-pill');
  pill.style.left = pct + '%';
  pill.textContent = Math.round(v) + (d.unit || '');
}
"""

_slider = None


def ui_slider(key: str, value: float, min_val: float, max_val: float, step: float,
              unit: str, on_change) -> None:
    """Tactile slider with end ticks, hollow-ring thumb, and floating value pill."""
    global _slider
    if _slider is None:
        _slider = st.components.v2.component("qed_ui_slider", css=_SLIDER_CSS, js=_SLIDER_JS,
                                             isolate_styles=False)

    def _cb():
        v = st.session_state.get(key)
        payload = (v.get("val") if hasattr(v, "get") else getattr(v, "val", None)) if v else None
        if payload and "value" in payload:
            on_change(payload["value"])

    _slider(key=key, on_val_change=_cb,
            data={"value": value, "min": min_val, "max": max_val, "step": step, "unit": unit})


# ---------------------------------------------------------------------------
# Inline editable project title (Politodo .titlefield pattern)
# ---------------------------------------------------------------------------

_TITLE_CSS = """
.qtf { width: 100%; padding: 0.1rem 0; border: 0; border-bottom: 1.5px solid transparent;
       border-radius: 0; background: transparent; color: var(--text, #ECEBE4);
       font-family: var(--font-display, "Quicksand", sans-serif); font-size: 1.05rem;
       font-weight: 600; line-height: 1.3; outline: none; box-sizing: border-box;
       text-overflow: ellipsis; transition: border-color 150ms ease; }
.qtf:hover { border-bottom-color: var(--border, #343430); }
.qtf:focus { border-bottom-color: var(--accent-text, #9DD3F5); }
"""

_TITLE_JS = """
export default function(component) {
  const { data, parentElement, setTriggerValue } = component;
  let inp = parentElement.querySelector('.qtf');
  if (!inp) {
    inp = document.createElement('input');
    inp.className = 'qtf'; inp.type = 'text'; inp.spellcheck = false;
    parentElement.appendChild(inp);
    const commit = () => {
      const v = inp.value.trim();
      if (!v) { inp.value = inp._orig; return; }
      if (v !== inp._orig && inp._send) { inp._orig = v; inp._send('save', { value: v, t: Date.now() }); }
    };
    inp.addEventListener('keydown', e => {
      if (e.key === 'Enter') { e.preventDefault(); inp.blur(); }
      else if (e.key === 'Escape') { e.preventDefault(); inp.value = inp._orig; inp.blur(); }
    });
    inp.addEventListener('blur', commit);
  }
  inp._send = setTriggerValue;
  inp._orig = data.value || '';
  inp.title = (data.value || '') + ' (click to rename)';
  if (document.activeElement !== inp) inp.value = data.value || '';
}
"""

_title = None


def inline_title(key: str, value: str, on_save) -> None:
    """Click-to-edit project title in place (Enter/blur saves, Escape cancels)."""
    global _title
    if _title is None:
        _title = st.components.v2.component("qed_inline_title", css=_TITLE_CSS, js=_TITLE_JS,
                                            isolate_styles=False)

    def _cb():
        v = st.session_state.get(key)
        payload = (v.get("save") if hasattr(v, "get") else getattr(v, "save", None)) if v else None
        if payload and payload.get("value"):
            on_save(payload["value"])

    _title(key=key, on_save_change=_cb, data={"value": value})


# ---------------------------------------------------------------------------
# Toast stack: compact matte cards with visual, title, subtitle, and close
# ---------------------------------------------------------------------------

_TOAST_CSS = """
#qed-toasts { position: fixed; top: 58px; right: 18px; z-index: 999999; width: 20.5rem;
              max-width: calc(100vw - 24px); font-family: var(--font-body, "Open Sans", sans-serif); }
#qed-toasts .qt { position: absolute; right: 0; width: 100%; box-sizing: border-box;
  display: grid; grid-template-columns: auto 1fr 1.25rem; align-items: center; gap: 0.7rem;
  padding: 0.72rem 0.88rem; border-radius: 0.9rem;
  background: var(--surface, #1C1C1A); color: var(--text, #ECEBE4);
  border: 1px solid var(--border-subtle, #262623); box-shadow: 0 10px 28px rgba(0,0,0,.48);
  transition: transform 230ms var(--ease-out, cubic-bezier(0.23,1,0.32,1)), opacity 210ms ease, filter 210ms ease;
  transform-origin: top center; }
#qed-toasts .qt.enter { opacity: 0; transform: translateY(-12px) scale(.97); }
#qed-toasts .qt.leave { opacity: 0; transform: translateX(32px) scale(.97); }
#qed-toasts .qt-t { font-family: var(--font-ui, "Molengo", sans-serif); font-size: 0.9rem; font-weight: 600; line-height: 1.25; }
#qed-toasts .qt-s { font-size: 0.78rem; line-height: 1.38; color: var(--text-muted, #9A998F); margin-top: 0.14rem; }
#qed-toasts .qt-x { background: none; border: 0; color: var(--text-dim, #6F6E68); cursor: pointer;
                    font-size: 1rem; padding: 0; line-height: 1; border-radius: 999px;
                    transition: transform 150ms var(--ease-out, cubic-bezier(0.23,1,0.32,1)), color 140ms ease; }
#qed-toasts .qt-x:hover { color: var(--text, #ECEBE4); }
#qed-toasts .qt-x:active { transform: scale(0.92); }
#qed-toasts .qt-v { display: flex; align-items: center; justify-content: center; height: 1.65rem; min-width: 0.9rem; }
#qed-toasts .g { display: grid; grid-template-columns: repeat(8, 6px); gap: 2px; }
#qed-toasts .g i { width: 6px; height: 6px; border-radius: 1.5px; background: var(--border, #343430); }
#qed-toasts .d { display: flex; align-items: center; gap: 0; }
#qed-toasts .d i { width: 8px; height: 8px; border-radius: 50%; background: var(--border, #343430); }
#qed-toasts .d b { width: 6px; height: 2px; background: var(--border, #343430); }
#qed-toasts .c-ok { background: var(--ok, #5FD38D) !important; }
#qed-toasts .c-bad { background: var(--bad, #F2867C) !important; }
#qed-toasts .c-run { background: var(--warn, #F0B956) !important; }
#qed-toasts .c-info { background: var(--accent, #9DD3F5) !important; }
#qed-toasts .bars { display: flex; align-items: flex-end; gap: 2px; height: 20px; }
#qed-toasts .bars i { width: 4px; border-radius: 1px; background: var(--border, #343430); }
@media (prefers-reduced-motion: reduce) {
  #qed-toasts .qt { transition: opacity 150ms ease; }
  #qed-toasts .qt-x:active { transform: none; }
}
"""

_TOAST_JS = """
export default function(component) {
  const { data } = component;
  let host = document.getElementById('qed-toasts');
  if (!host) {
    host = document.createElement('div'); host.id = 'qed-toasts';
    host.onmouseenter = () => { host._open = true; layout(host); };
    host.onmouseleave = () => { host._open = false; layout(host); };
    document.body.appendChild(host);
  }
  const seen = JSON.parse(sessionStorage.getItem('qed-toasts-seen') || '[]');
  for (const t of data.toasts || []) {
    if (seen.includes(t.id)) continue;
    seen.push(t.id);
    add(host, t);
  }
  sessionStorage.setItem('qed-toasts-seen', JSON.stringify(seen.slice(-300)));
}
function esc(s) { return String(s || '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])); }
function visual(v) {
  v = v || {};
  if (v.kind === 'grid') {
    const cells = (v.cells || []).slice(0, 24);
    return '<div class="g">' + cells.map(c => `<i class="c-${c}"></i>`).join('') + '</div>';
  }
  if (v.kind === 'dots') {
    return '<div class="d">' + (v.cells || []).map((c, i) => (i ? '<b class="c-' + c + '"></b>' : '') +
      `<i class="c-${c}"></i>`).join('') + '</div>';
  }
  if (v.kind === 'bars') {
    const m = Math.max(1, ...(v.values || [1]));
    return '<div class="bars">' + (v.values || []).map((x, i, a) =>
      `<i class="${i === a.length - 1 ? 'c-' + (v.tone || 'info') : ''}" style="height:${4 + 16 * x / m}px"></i>`).join('') + '</div>';
  }
  return '<div class="d"><i class="c-' + (v.tone || 'info') + '" style="width:9px;height:9px"></i></div>';
}
function add(host, t) {
  const el = document.createElement('div');
  el.className = 'qt enter';
  el.innerHTML = `<div class="qt-v">${visual(t.visual)}</div><div><div class="qt-t">${esc(t.title)}</div>` +
    (t.sub ? `<div class="qt-s">${esc(t.sub)}</div>` : '') + '</div><button class="qt-x" aria-label="Dismiss">×</button>';
  el.querySelector('.qt-x').onclick = () => drop(host, el);
  host.prepend(el);
  requestAnimationFrame(() => { el.classList.remove('enter'); layout(host); });
  layout(host);
  if (!t.sticky) {
    let left = (t.seconds || 6) * 1000, start = Date.now(), timer = null;
    const run = () => { start = Date.now(); timer = setTimeout(() => drop(host, el), left); };
    el.onmouseenter = () => { clearTimeout(timer); left -= Date.now() - start; };
    el.onmouseleave = () => run();
    run();
  }
}
function drop(host, el) {
  el.classList.add('leave');
  setTimeout(() => { el.remove(); layout(host); }, 230);
}
function layout(host) {
  const cards = [...host.querySelectorAll('.qt:not(.leave)')];
  let y = 0;
  cards.forEach((c, i) => {
    if (host._open) {
      c.style.transform = `translateY(${y}px)`; c.style.opacity = 1; c.style.filter = '';
      y += c.offsetHeight + 8;
    } else {
      const k = Math.min(i, 3);
      c.style.transform = `translateY(${k * 8}px) scale(${1 - k * .045})`;
      c.style.opacity = i > 2 ? 0 : 1 - k * .16;
      c.style.filter = k ? `blur(${k * .5}px)` : '';
    }
    c.style.zIndex = 100 - i;
    c.style.pointerEvents = host._open || i === 0 ? 'auto' : 'none';
  });
  host.style.height = (host._open ? y : (cards[0] ? cards[0].offsetHeight + 24 : 0)) + 'px';
}
"""

_toasts = None


def notify(title: str, sub: str = "", visual: dict | None = None, sticky: bool = False,
           seconds: int = 6, id: str | None = None) -> None:
    """Queue a toast; ``render_toasts()`` shows the queue at the end of the run."""
    q = st.session_state.setdefault("_qed_toasts", [])
    q.append({"id": id or f"t{time.time_ns()}", "title": title, "sub": sub, "visual": visual or {},
              "sticky": sticky, "seconds": seconds})


def render_toasts() -> None:
    global _toasts
    if _toasts is None:
        _toasts = st.components.v2.component("qed_toasts", css=_TOAST_CSS, js=_TOAST_JS, isolate_styles=False)
    q = st.session_state.get("_qed_toasts", [])
    now = time.time()
    q[:] = [t for t in q if now - t.setdefault("ts", now) < 30]
    _toasts(key="qed_toasts", data={"toasts": q}, width=1, height=1)

"""Custom widgets: the model wheel, the rolling save button and the toast stack.

Built on ``st.components.v2`` (JS runs in the app page, no iframe). Each JS
entry point can run again on every rerun with new data, so it builds its DOM
once per mount and then only updates it.
"""

import time

import streamlit as st

# ---------------------------------------------------------------------------
# Model wheel: Role | Model | Effort, three snapping columns
# ---------------------------------------------------------------------------

_WHEEL_CSS = """
.qw { position: relative; display: grid; grid-template-columns: 112px 150px 104px; gap: 4px;
      padding: 0 8px; user-select: none; font: 13px/1 "Source Sans Pro", sans-serif;
      color: var(--st-text-color, #e6e6e6); }
.qw-band { position: absolute; left: 4px; right: 4px; top: 84px; height: 28px; border-radius: 8px;
           background: rgba(255,255,255,.08); pointer-events: none; }
.qw-col { height: 196px; overflow-y: scroll; scroll-snap-type: y mandatory; scrollbar-width: none;
          outline: none; perspective: 400px;
          -webkit-mask-image: linear-gradient(transparent, #000 32%, #000 68%, transparent);
                  mask-image: linear-gradient(transparent, #000 32%, #000 68%, transparent); }
.qw-col::-webkit-scrollbar { display: none; }
.qw-pad { height: 84px; }
.qw-it { height: 28px; line-height: 28px; scroll-snap-align: center; white-space: nowrap;
         overflow: hidden; text-overflow: ellipsis; padding: 0 8px; cursor: pointer;
         transform-origin: center; will-change: transform, opacity; }
.qw-col:focus-visible { box-shadow: inset 0 0 0 1px rgba(255,255,255,.25); border-radius: 8px; }
.qw-head { display: grid; grid-template-columns: 112px 150px 104px; gap: 4px; padding: 0 8px 6px;
           font: 600 10px/1 "Source Code Pro", monospace; letter-spacing: .08em; text-transform: uppercase;
           color: rgba(250,250,250,.45); }
.qw-head span { padding: 0 8px; }
.qw-note { padding: 8px 16px 0; font-size: 12px; line-height: 1.4; color: rgba(250,250,250,.55);
           min-height: 2.8em; }
.qw.off { opacity: .5; pointer-events: none; }
.qw-edit { position: absolute; top: 84px; height: 28px; box-sizing: border-box; z-index: 2;
           padding: 0 8px; border-radius: 8px; border: 1px solid rgba(255,255,255,.35);
           background: #14161c; color: #fff; font: 600 13px "Source Code Pro", monospace; outline: none; }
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
    it.style.opacity = Math.max(.12, 1 - a * .24);
    it.style.transform = `rotateX(${-d * 16}deg) scale(${1 - a * .035})`;
    it.style.fontWeight = a < .5 ? 600 : 400;
  });
}

function setup(root, col) {
  let t = null, last = col.scrollTop, lastT = performance.now(), raf = 0;
  col.addEventListener('scroll', () => {
    const now = performance.now(), v = Math.abs(col.scrollTop - last) / Math.max(1, now - lastT);
    last = col.scrollTop; lastT = now;
    col.style.filter = v > .4 ? `blur(${Math.min(1.2, v * .5)}px)` : '';   // motion blur when flung
    if (!raf) raf = requestAnimationFrame(() => { raf = 0; shade(col); });
    clearTimeout(t);
    t = setTimeout(() => { col.style.filter = ''; settle(root, col); }, 140);
  }, { passive: true });
  col.addEventListener('keydown', e => {
    const i = Math.round(col.scrollTop / ROW), n = col.querySelectorAll('.qw-it').length;
    if (e.key === 'ArrowDown' && i < n - 1) { go(root, col, i + 1, true); e.preventDefault(); }
    if (e.key === 'ArrowUp' && i > 0) { go(root, col, i - 1, true); e.preventDefault(); }
  });
}

// Double-click the model: type any model id in place (Enter saves, Escape cancels).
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
    """Three snapping columns: Role | Model | Effort. ``roles`` items: id, label, model,
    effort, efforts [(value, label)], help. ``on_pick(role, field, value)`` saves a change."""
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
           on_pick_change=_cb, isolate_styles=False)


# ---------------------------------------------------------------------------
# Save button: a pill whose label rolls between states (Save -> Saved)
# ---------------------------------------------------------------------------

_SAVE_CSS = """
.qs { display: inline-flex; align-items: center; gap: 8px; height: 38px; padding: 0 18px;
      border-radius: 999px; border: 1px solid rgba(250,250,250,.16); cursor: pointer;
      background: rgba(250,250,250,.06); color: #e6e6e6; font: 600 14px "Source Sans Pro", sans-serif;
      transition: background-color .35s ease, color .35s ease, border-color .35s ease, width .35s ease;
      overflow: hidden; }
.qs:hover { background: rgba(250,250,250,.10); }
.qs:active { transform: scale(.97); }
.qs[data-s="saved"] { background: rgba(33,195,84,.16); border-color: rgba(33,195,84,.35); color: #5fe08a; }
.qs[data-s="same"] { color: rgba(250,250,250,.6); }
.qs-ic { width: 16px; height: 16px; flex: none; }
.qs-win { position: relative; display: inline-block; height: 20px; overflow: hidden;
          vertical-align: middle; transition: width .32s cubic-bezier(.2,.7,.2,1); }
.qs-lab { display: inline-block; height: 20px; line-height: 20px; white-space: nowrap; }
/* the old label leaves upward as the new one arrives from below: one full row apart, never overlapping */
.qs-win .out { position: absolute; left: 0; top: 0; animation: qsOut .32s cubic-bezier(.2,.7,.2,1) forwards; }
.qs-win .in { animation: qsIn .32s cubic-bezier(.2,.7,.2,1); }
@keyframes qsOut { to { transform: translateY(-100%); opacity: 0; filter: blur(1.5px); } }
@keyframes qsIn { from { transform: translateY(100%); opacity: 0; filter: blur(1.5px); } }
@media (prefers-reduced-motion: reduce) { .qs-win .out, .qs-win .in { animation: none; } .qs-win .out { display: none; } }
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
    b._seen = data.nonce;          // a result from before this mount is not shown again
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
    b._t = setTimeout(() => set(b, 'idle', b._label, true), 2200);
  }
}
function set(b, s, text, roll) {
  b.dataset.s = s;
  b.querySelector('.qs-icw').innerHTML = ICON[s] || ICON.idle;
  const win = b.querySelector('.qs-win'), old = win.querySelector('.qs-lab:not(.out)');
  if (old && old.textContent === text) return;
  const n = document.createElement('span');
  n.className = 'qs-lab' + (roll ? ' in' : ''); n.textContent = text;
  if (old && roll) { old.classList.add('out'); setTimeout(() => old.remove(), 340); } else if (old) old.remove();
  win.querySelectorAll('.out').forEach(o => { if (o !== old) o.remove(); });
  win.appendChild(n);
  win.style.width = Math.ceil(n.scrollWidth) + 'px';   // inline-block: its own width, not the window's
}
"""

_save = None


def save_button(key: str, label: str, on_click, disabled: bool = False) -> None:
    """A pill button whose label rolls to "Saved" (or "No changes") after ``on_click()``,
    which returns True when something was saved."""
    global _save
    if _save is None:
        _save = st.components.v2.component("qed_save_button", css=_SAVE_CSS, js=_SAVE_JS,
                                           isolate_styles=False)
    rk = f"{key}__result"

    def _cb():
        st.session_state[rk] = {"nonce": time.time(), "saved": bool(on_click())}

    r = st.session_state.get(rk) or {}
    _save(key=key, width="content", on_click_change=_cb, isolate_styles=False,
          data={"label": label, "disabled": disabled, "nonce": r.get("nonce"),
                "result": "saved" if r.get("saved") else "same",
                "result_label": "Saved" if r.get("saved") else "No changes"})


# ---------------------------------------------------------------------------
# Toast stack: cards with a small visual, a title, a line, and a close button
# ---------------------------------------------------------------------------

_TOAST_CSS = """
#qed-toasts { position: fixed; top: 64px; right: 20px; z-index: 999999; width: 340px;
              font-family: "Source Sans Pro", sans-serif; }
#qed-toasts .qt { position: absolute; right: 0; width: 340px; box-sizing: border-box;
  display: grid; grid-template-columns: auto 1fr 20px; align-items: center; gap: 12px;
  padding: 12px 14px; border-radius: 14px; background: #1f2128; color: #eaeaea;
  border: 1px solid rgba(255,255,255,.08); box-shadow: 0 8px 28px rgba(0,0,0,.45);
  transition: transform .4s cubic-bezier(.2,.8,.2,1), opacity .4s ease, filter .4s ease;
  transform-origin: top center; }
#qed-toasts .qt.enter { opacity: 0; transform: translateY(-18px) scale(.96); }
#qed-toasts .qt.leave { opacity: 0; transform: translateX(40px); }
#qed-toasts .qt-t { font-size: 14px; font-weight: 600; line-height: 1.25; }
#qed-toasts .qt-s { font-size: 12.5px; line-height: 1.35; color: rgba(234,234,234,.62); margin-top: 2px; }
#qed-toasts .qt-x { background: none; border: 0; color: rgba(234,234,234,.45); cursor: pointer;
                    font-size: 16px; padding: 0; line-height: 1; }
#qed-toasts .qt-x:hover { color: #fff; }
#qed-toasts .qt-v { display: flex; align-items: center; justify-content: center; height: 28px; min-width: 14px; }
#qed-toasts .g { display: grid; grid-template-columns: repeat(8, 6px); gap: 2px; }
#qed-toasts .g i { width: 6px; height: 6px; border-radius: 1.5px; background: rgba(255,255,255,.14); }
#qed-toasts .d { display: flex; align-items: center; gap: 0; }
#qed-toasts .d i { width: 8px; height: 8px; border-radius: 50%; background: rgba(255,255,255,.18); }
#qed-toasts .d b { width: 6px; height: 2px; background: rgba(255,255,255,.18); }
#qed-toasts .c-ok { background: #3ddc6f !important; } #qed-toasts .c-bad { background: #ff5b5b !important; }
#qed-toasts .c-run { background: #f2b33d !important; } #qed-toasts .c-info { background: #6c9cff !important; }
#qed-toasts .bars { display: flex; align-items: flex-end; gap: 2px; height: 22px; }
#qed-toasts .bars i { width: 4px; border-radius: 1px; background: rgba(255,255,255,.22); }
@media (prefers-reduced-motion: reduce) { #qed-toasts .qt { transition: opacity .2s; } }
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
      `<i class="${i === a.length - 1 ? 'c-' + (v.tone || 'info') : ''}" style="height:${4 + 18 * x / m}px"></i>`).join('') + '</div>';
  }
  return '<div class="d"><i class="c-' + (v.tone || 'info') + '" style="width:10px;height:10px"></i></div>';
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
    let left = (t.seconds || 7) * 1000, start = Date.now(), timer = null;
    const run = () => { start = Date.now(); timer = setTimeout(() => drop(host, el), left); };
    el.onmouseenter = () => { clearTimeout(timer); left -= Date.now() - start; };
    el.onmouseleave = () => run();
    run();
  }
}
function drop(host, el) {
  el.classList.add('leave');
  setTimeout(() => { el.remove(); layout(host); }, 300);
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
      c.style.transform = `translateY(${k * 9}px) scale(${1 - k * .05})`;
      c.style.opacity = i > 2 ? 0 : 1 - k * .15;
      c.style.filter = k ? `blur(${k * .6}px)` : '';
    }
    c.style.zIndex = 100 - i;
    c.style.pointerEvents = host._open || i === 0 ? 'auto' : 'none';
  });
  host.style.height = (host._open ? y : (cards[0] ? cards[0].offsetHeight + 27 : 0)) + 'px';
}
"""

_toasts = None


def notify(title: str, sub: str = "", visual: dict | None = None, sticky: bool = False,
           seconds: int = 7, id: str | None = None) -> None:
    """Queue a toast; ``render_toasts()`` shows the queue at the end of the run."""
    q = st.session_state.setdefault("_qed_toasts", [])
    q.append({"id": id or f"t{time.time_ns()}", "title": title, "sub": sub, "visual": visual or {},
              "sticky": sticky, "seconds": seconds})


def render_toasts() -> None:
    global _toasts
    if _toasts is None:
        _toasts = st.components.v2.component("qed_toasts", css=_TOAST_CSS, js=_TOAST_JS, isolate_styles=False)
    q = st.session_state.get("_qed_toasts", [])
    # Toasts stay in the queue for a while: the browser skips ids it has shown, and a
    # rerun that replaces the page before the component mounts does not lose them.
    now = time.time()
    q[:] = [t for t in q if now - t.setdefault("ts", now) < 30]
    _toasts(key="qed_toasts", data={"toasts": q}, width=1, height=1, isolate_styles=False)


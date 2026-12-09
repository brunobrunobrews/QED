"""Constellation view of a project: every strategy is a glowing cluster of its
plan steps and bank records, all orbiting the theorem.

``graph_data`` is pure (testable); ``render`` draws it on a canvas in an
iframe (pan, zoom, hover, node search), with no external scripts.
"""

from __future__ import annotations

import json
import os

import tex

KATEX = "https://cdn.jsdelivr.net/npm/katex@0.16.11/dist"
# The architecture doc's palette (docs/architecture.html): teal, amber, violet, blue,
# green, then softer tones; status colours as in the graphs (graphs.STATUS_COLOR).
PALETTE = ["#4fd1c5", "#f2b33d", "#b48cff", "#7aa2ff", "#3ddc84", "#ff8fa3", "#e0915a", "#8fb8d8"]
STEP_COLOR = {"verified": "#3ddc84", "failing": "#ff6b6b", "blocked": "#f2b33d", "key": "#ffe08a",
              "proved": "#ffe08a", "": "#e6e8ec"}
BANK_COLOR = {"verified": "#3ddc84", "refuted": "#ff6b6b", "proposed": "#b48cff"}


def _short(text: str, n: int = 80) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def graph_data(out_dir: str) -> dict:
    import branches  # noqa: F401  (keeps the import graph identical to graphs.py)
    import lemma_bank
    import strategies
    from graphs import _plan_state, plans
    from projects import statement

    nodes, links, clusters = [], [], []
    nodes.append({"id": "T", "label": "Theorem", "text": statement(out_dir), "cluster": "", "kind": "theorem",
                  "status": ""})
    try:
        smap = strategies.load_map(out_dir) if os.path.exists(strategies.map_file(out_dir)) else {}
        stat = strategies.statuses(out_dir)
    except Exception:
        smap, stat = {}, {}
    avail = plans(out_dir)
    latest: dict[int, int] = {}
    for a, r in avail:
        latest[a] = max(r, latest.get(a, 0))
    owner = {a: strategies.assigned(out_dir, a) or "__none" for a in latest}

    groups = [(s["id"], s.get("name") or s["id"], s.get("core_idea", "")) for s in smap.get("strategies", [])]
    if any(o == "__none" for o in owner.values()):
        groups.append(("__none", "Plans", "plans made without a strategy map"))
    for i, (sid, name, idea) in enumerate(groups):
        st = stat.get(sid, {}).get("status", "untried") if sid != "__none" else "active"
        clusters.append({"id": sid, "label": name, "color": PALETTE[i % len(PALETTE)], "status": st})
        hub = f"S:{sid}"
        js = stat.get(sid, {}).get("judgments", []) if sid != "__none" else []
        nodes.append({"id": hub, "label": name, "text": idea, "cluster": sid, "kind": "strategy", "status": st,
                      "detail": (f"last verdict: {js[-1].get('verdict')}" if js else "")})
        links.append([hub, "T"])
        for a in sorted(x for x, o in owner.items() if o == sid):
            state = _plan_state(out_dir, a, latest[a])
            steps = [s for s in state["plan"].get("steps", []) if isinstance(s, dict) and s.get("id") is not None]
            keys = {str(k) for k in state["plan"].get("key_steps") or []} | {
                str(s["id"]) for s in steps if s.get("is_key_step")}
            used = set()
            for s in steps:
                step = str(s["id"])
                nid = f"a{a}:{step}"
                status = ("verified" if state["accepted"] else "failing" if step in state["failing"]
                          else "blocked" if step in state["blocked"] else "key" if step in keys else "")
                nodes.append({"id": nid, "label": f"{step} · attempt {a}", "text": _short(s.get("statement", ""), 400),
                              "cluster": sid, "kind": "step", "status": status})
                for inp in s.get("inputs") or []:
                    used.add(str(inp))
                    links.append([f"a{a}:{inp}", nid])
            for s in steps:
                if str(s["id"]) not in used:
                    links.append([f"a{a}:{s['id']}", hub])
    ids = {n["id"] for n in nodes}
    try:
        bank = lemma_bank.load(out_dir)
    except Exception:
        bank = []
    for lem in bank:
        if lem.get("status") == "archived":
            continue
        src = lem.get("source", {})
        a = src.get("attempt")
        sid = owner.get(a) if isinstance(a, int) else None
        if not sid:
            continue
        nid = f"B:{lem['id']}"
        kind = lemma_bank.KIND_LABEL.get(lem.get("kind", "lemma"), "lemma")
        nodes.append({"id": nid, "label": f"{lem['id']} · {kind}", "text": _short(lem.get("statement", ""), 400),
                      "cluster": sid, "kind": "bank", "status": lem.get("status", "")})
        step = f"a{a}:{src.get('step')}"
        links.append([nid, step if step in ids else f"S:{sid}"])
    ids = {n["id"] for n in nodes}
    links = [l for l in links if l[0] in ids and l[1] in ids]
    # The canvas cannot typeset: labels get Unicode; the tooltip (HTML) gets KaTeX.
    for n in nodes:
        n["tlabel"] = tex.auto(n["label"])
        n["label"] = tex.plain(n["label"])
        n["text"] = tex.auto(n.get("text") or "")
        n["detail"] = tex.auto(n.get("detail") or "")
    for c in clusters:
        c["label"] = tex.plain(c["label"])
    return {"nodes": nodes, "links": links, "clusters": clusters}


_HTML = r"""<!doctype html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="__KATEX__/katex.min.css">
<script defer src="__KATEX__/katex.min.js"></script>
<script defer src="__KATEX__/contrib/auto-render.min.js"></script><style>
:root{--mono:"JetBrains Mono",ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
--ease-out:cubic-bezier(0.23,1,0.32,1)}
html,body{margin:0;height:100%;background:transparent;overflow:hidden;color:#cfd3dc;
 font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
canvas{display:block;width:100%;height:100%;cursor:grab}
canvas.drag{cursor:grabbing}
.bar{position:absolute;top:10px;right:12px;display:flex;gap:6px}
.bar input,.bar button{font:12px var(--mono);color:#cfd3dc;background:rgba(22,24,30,.78);
 border:1px solid rgba(255,255,255,.12);border-radius:8px;height:30px;padding:0 10px;outline:none}
.bar input{width:190px}
.bar input:focus{border-color:rgba(255,255,255,.32)}
.bar button{cursor:pointer;transition:transform 160ms var(--ease-out),background 160ms ease}
.bar button:active{transform:scale(.97)}
@media (hover:hover) and (pointer:fine){.bar button:hover{background:rgba(40,43,52,.9)}}
.tip{position:absolute;max-width:340px;pointer-events:none;background:rgba(16,18,23,.94);
 border:1px solid rgba(255,255,255,.12);border-radius:8px;padding:8px 10px;font-size:11.5px;line-height:1.45;
 opacity:0;transform:scale(.97);transform-origin:top left;
 transition:opacity 125ms var(--ease-out),transform 125ms var(--ease-out)}
.tip.on{opacity:1;transform:none}
.tip b{color:#fff;font-weight:600}.tip .katex{font-size:1.05em}.tip .k{color:#8b93a3;font-size:10.5px;text-transform:uppercase;letter-spacing:.06em}
.legend{position:absolute;left:12px;top:10px;font-size:12px;line-height:1.75;color:#e4e6eb;
 background:rgba(18,20,26,.88);border:1px solid rgba(255,255,255,.1);border-radius:10px;padding:8px 12px;max-width:280px}
.legend .row{display:flex;align-items:center;gap:7px;white-space:nowrap}
.legend .row span:not(.n){min-width:0;overflow:hidden;text-overflow:ellipsis}
.legend .n{color:#8b93a3;margin-left:auto;padding-left:10px;font-variant-numeric:tabular-nums}
.legend i{flex:none;display:inline-block;width:9px;height:9px;border-radius:50%}
.legend .ring{background:transparent;border:2px solid}
.legend hr{border:0;border-top:1px solid rgba(255,255,255,.1);margin:5px 0}
.empty{position:absolute;left:0;right:0;top:62%;text-align:center;color:#7d8596;font-size:12px}
@media (prefers-reduced-motion:reduce){.tip,.bar button{transition:opacity 125ms ease}}
</style></head><body>
<canvas id="c"></canvas>
<div class="bar"><input id="q" placeholder="Search nodes…" autocomplete="off" spellcheck="false">
<button id="fit" title="Fit the whole graph">Fit</button></div>
<div class="legend" id="legend"></div>
<div class="tip" id="tip"></div>
<script>
const DATA = __DATA__, KEY = "qed-view-" + __KEY__;
const STEP = __STEP__, BANK = __BANK__;
function esc(s) { return String(s || "").replace(/[&<>]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;"})[c]); }
const cv = document.getElementById("c"), ctx = cv.getContext("2d"), tip = document.getElementById("tip");
let W = 0, H = 0, dpr = window.devicePixelRatio || 1;
let seed = 7; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
const nodes = DATA.nodes.map(n => Object.assign({}, n)), byId = {};
nodes.forEach(n => byId[n.id] = n);
const links = DATA.links.map(([a, b]) => [byId[a], byId[b]]);
const clusters = {}; DATA.clusters.forEach((c, i) => clusters[c.id] = Object.assign({i}, c));
const K = Math.max(1, DATA.clusters.length);
// Anchors: clusters on a ring around the theorem.
DATA.clusters.forEach((c, i) => { const a = -Math.PI / 2 + 2 * Math.PI * i / K, R = K > 1 ? 260 : 0;
  clusters[c.id].ax = R * Math.cos(a); clusters[c.id].ay = R * Math.sin(a); });
nodes.forEach(n => { const c = clusters[n.cluster];
  n.x = (c ? c.ax : 0) + (rnd() - .5) * 120; n.y = (c ? c.ay : 0) + (rnd() - .5) * 120; n.vx = n.vy = 0;
  n.r = n.kind === "theorem" ? 5 : n.kind === "strategy" ? 4 : n.kind === "bank" ? 2.6 : 2.2; });
const T = byId["T"]; if (T) { T.x = 0; T.y = 0; T.fixed = true; }
// Layout: repulsion, springs, pull to the cluster anchor. Computed once, then static.
for (let it = 0; it < 320; it++) {
  const alpha = 1 - it / 320;
  for (let i = 0; i < nodes.length; i++) for (let j = i + 1; j < nodes.length; j++) {
    const a = nodes[i], b = nodes[j]; let dx = b.x - a.x, dy = b.y - a.y, d2 = dx * dx + dy * dy + .01;
    if (d2 > 90000) continue; const f = (a.cluster === b.cluster ? 260 : 900) / d2 * alpha;
    a.vx -= dx * f; a.vy -= dy * f; b.vx += dx * f; b.vy += dy * f; }
  links.forEach(([a, b]) => { const dx = b.x - a.x, dy = b.y - a.y, d = Math.sqrt(dx * dx + dy * dy) + .01;
    const L = (a.kind === "strategy" && b.kind === "theorem") || (b.kind === "theorem") ? 230 : 26;
    const f = (d - L) / d * .06 * alpha; a.vx += dx * f; a.vy += dy * f; b.vx -= dx * f; b.vy -= dy * f; });
  nodes.forEach(n => { const c = clusters[n.cluster]; if (c) { n.vx += (c.ax - n.x) * .012 * alpha; n.vy += (c.ay - n.y) * .012 * alpha; }
    if (n.fixed) { n.vx = n.vy = 0; return; } n.x += n.vx; n.y += n.vy; n.vx *= .55; n.vy *= .55; });
}
// Cluster centroid and spread (for the glow and the label).
Object.values(clusters).forEach(c => { const m = nodes.filter(n => n.cluster === c.id);
  c.cx = m.reduce((s, n) => s + n.x, 0) / m.length; c.cy = m.reduce((s, n) => s + n.y, 0) / m.length;
  c.sp = Math.max(60, Math.sqrt(m.reduce((s, n) => s + (n.x - c.cx) ** 2 + (n.y - c.cy) ** 2, 0) / m.length) * 1.9); });
// Legend: one row per strategy with its node count, then the status rings.
(function () { const el = document.getElementById("legend"); if (!DATA.clusters.length) { el.remove(); return; }
  const count = id => nodes.filter(n => n.cluster === id).length;
  el.innerHTML = DATA.clusters.map(c => `<div class="row"><i style="background:${c.color}"></i><span>${esc(c.label)}</span>`
    + `<span class="n">${c.status === "untried" ? "untried" : count(c.id)}</span></div>`).join("")
    + `<hr><div class="row"><i class="ring" style="border-color:${STEP.verified}"></i><span>verified</span></div>`
    + `<div class="row"><i class="ring" style="border-color:${STEP.failing}"></i><span>failing or refuted</span></div>`
    + `<div class="row"><i style="background:#9aa3b2;border-radius:2px"></i><span>bank record</span></div>`; })();
let view = {x: 0, y: 0, k: 1}, saved = false;
try { const v = JSON.parse(localStorage.getItem(KEY) || "null"); if (v && v.k) { Object.assign(view, v); saved = true; } } catch (e) {}
let hover = null, query = "";
function fit() { const xs = nodes.map(n => n.x), ys = nodes.map(n => n.y);
  const x0 = Math.min(...xs) - 80, x1 = Math.max(...xs) + 80, y0 = Math.min(...ys) - 60, y1 = Math.max(...ys) + 60;
  const padL = Math.min(300, W * .25);
  view.k = Math.min(2.2, Math.min((W - padL) / (x1 - x0), (H - 50) / (y1 - y0)));
  view.x = -(x0 + x1) / 2 + padL / 2 / view.k; view.y = -(y0 + y1) / 2 + 25 / view.k; save(); draw(); }
function save() { try { localStorage.setItem(KEY, JSON.stringify(view)); } catch (e) {} }
const sx = x => (x + view.x) * view.k + W / 2, sy = y => (y + view.y) * view.k + H / 2;
function match(n) { if (!query) return true; const q = query.toLowerCase();
  return (n.label + " " + (n.text || "")).toLowerCase().includes(q) || (clusters[n.cluster] || {label: ""}).label.toLowerCase().includes(q); }
function color(n) { if (n.kind === "theorem") return "#ffffff"; return (clusters[n.cluster] || {}).color || "#9aa3b2"; }
function ring(n) { const st = n.status;
  if (st === "verified" || st === "succeeded") return STEP.verified;
  if (st === "failing" || st === "refuted" || st === "failed") return STEP.failing;
  if (st === "blocked") return STEP.blocked; return null; }
function label(text, x, y, size, weight) { ctx.font = `${weight} ${size}px ` + getComputedStyle(document.body).fontFamily;
  ctx.lineWidth = 3; ctx.strokeStyle = "rgba(10,11,14,.85)"; ctx.strokeText(text, x, y); ctx.fillStyle = "#f2f3f5"; ctx.fillText(text, x, y); }
function draw() {
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, W, H);
  const hit = new Set(); if (hover) { hit.add(hover); links.forEach(([a, b]) => { if (a === hover) hit.add(b); if (b === hover) hit.add(a); }); }
  links.forEach(([a, b]) => { const on = hover && (a === hover || b === hover), dim = query && !(match(a) && match(b));
    ctx.strokeStyle = on ? "rgba(235,238,245,.85)" : dim ? "rgba(120,125,135,.12)" : "rgba(120,125,135,.45)";
    ctx.lineWidth = on ? 1.4 : 1; ctx.beginPath(); ctx.moveTo(sx(a.x), sy(a.y)); ctx.lineTo(sx(b.x), sy(b.y)); ctx.stroke(); });
  nodes.forEach(n => { const m = match(n), r = (n.r + 1) * Math.max(.8, Math.min(1.6, view.k)), x = sx(n.x), y = sy(n.y);
    ctx.globalAlpha = query && !m ? .2 : hover && !hit.has(n) ? .4 : 1;
    ctx.fillStyle = color(n); ctx.beginPath();
    if (n.kind === "bank") ctx.rect(x - r, y - r, 2 * r, 2 * r); else ctx.arc(x, y, r, 0, 7);
    ctx.fill(); const rg = ring(n);
    if (rg) { ctx.strokeStyle = rg; ctx.lineWidth = 1.8; ctx.beginPath(); ctx.arc(x, y, r + 2.5, 0, 7); ctx.stroke(); }
    if (query && m) { ctx.strokeStyle = "#fff"; ctx.lineWidth = 1; ctx.beginPath(); ctx.arc(x, y, r + 5, 0, 7); ctx.stroke(); } });
  ctx.globalAlpha = 1; ctx.textAlign = "center";
  nodes.forEach(n => { if (n.kind !== "strategy" && n.kind !== "theorem") return;
    const t = n.kind === "theorem" ? "Theorem" : (n.label.length > 32 ? n.label.slice(0, 31) + "…" : n.label);
    ctx.globalAlpha = query && !match(n) ? .3 : 1; label(t, sx(n.x), sy(n.y) - 10, n.kind === "theorem" ? 14 : 13, 600); });
  ctx.globalAlpha = 1;
}
function resize() { W = cv.clientWidth; H = cv.clientHeight; cv.width = W * dpr; cv.height = H * dpr;
  // A saved view that shows fewer than half the nodes (the graph changed since) is refit.
  const seen = nodes.filter(n => sx(n.x) > 0 && sx(n.x) < W && sy(n.y) > 0 && sy(n.y) < H).length;
  if (!saved || seen * 2 < nodes.length) { saved = true; fit(); } else draw(); }
function at(px, py) { let best = null, bd = 12; nodes.forEach(n => { const d = Math.hypot(sx(n.x) - px, sy(n.y) - py); if (d < bd) { bd = d; best = n; } }); return best; }
function show(n, px, py) { if (!n) { tip.classList.remove("on"); return; }
  const c = clusters[n.cluster], kind = {theorem: "theorem", strategy: "strategy", step: "plan step", bank: "bank record"}[n.kind];
  tip.innerHTML = `<div class="k">${kind}${n.status ? " · " + esc(n.status) : ""}${c && n.kind !== "strategy" ? " · " + esc(c.label) : ""}</div>`
    + `<b>${esc(n.tlabel || n.label)}</b>${n.text ? "<div>" + esc(n.text) + "</div>" : ""}${n.detail ? `<div class="k" style="margin-top:4px">${esc(n.detail)}</div>` : ""}`;
  if (window.renderMathInElement) window.renderMathInElement(tip, {throwOnError: false, delimiters: [
    {left: "$$", right: "$$", display: true}, {left: "\\[", right: "\\]", display: true},
    {left: "$", right: "$", display: false}, {left: "\\(", right: "\\)", display: false}]});
  tip.style.left = Math.min(px + 14, W - 350) + "px"; tip.style.top = Math.min(py + 14, H - 140) + "px"; tip.classList.add("on"); }
let drag = null;
cv.addEventListener("pointerdown", e => { drag = {x: e.clientX, y: e.clientY, vx: view.x, vy: view.y}; cv.setPointerCapture(e.pointerId); cv.classList.add("drag"); });
cv.addEventListener("pointermove", e => { if (drag) { view.x = drag.vx + (e.clientX - drag.x) / view.k; view.y = drag.vy + (e.clientY - drag.y) / view.k; draw(); return; }
  const n = at(e.offsetX, e.offsetY); if (n !== hover) { hover = n; draw(); } show(n, e.offsetX, e.offsetY); });
cv.addEventListener("pointerup", () => { drag = null; cv.classList.remove("drag"); save(); });
cv.addEventListener("pointerleave", () => { hover = null; show(null); draw(); });
cv.addEventListener("wheel", e => { e.preventDefault(); const k0 = view.k, k = Math.max(.25, Math.min(5, k0 * Math.exp(-e.deltaY * .0015)));
  const wx = (e.offsetX - W / 2) / k0 - view.x, wy = (e.offsetY - H / 2) / k0 - view.y;
  view.k = k; view.x = (e.offsetX - W / 2) / k - wx; view.y = (e.offsetY - H / 2) / k - wy; save(); draw(); }, {passive: false});
document.getElementById("q").addEventListener("input", e => { query = e.target.value.trim(); draw(); });
document.getElementById("q").addEventListener("keydown", e => { if (e.key !== "Enter") return; const n = nodes.find(match);
  if (n) { view.x = -n.x; view.y = -n.y; view.k = Math.max(view.k, 1.6); save(); draw(); show(n, W / 2, H / 2); } });
document.getElementById("fit").addEventListener("click", fit);
window.addEventListener("resize", resize);
if (nodes.length <= 1) { const d = document.createElement("div"); d.className = "empty";
  d.textContent = "The graph appears once the strategist has mapped routes."; document.body.appendChild(d); }
resize();
</script></body></html>"""


def html(data: dict, key: str) -> str:
    return (_HTML.replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
            .replace("__KEY__", json.dumps(key)).replace("__STEP__", json.dumps(STEP_COLOR))
            .replace("__BANK__", json.dumps(BANK_COLOR)).replace("__KATEX__", KATEX))


def render(out_dir: str, height: int = 640) -> None:
    import streamlit.components.v1 as components
    components.html(html(graph_data(out_dir), os.path.basename(out_dir)), height=height)

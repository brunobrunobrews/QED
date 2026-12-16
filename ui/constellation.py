"""Constellation view of a project: every strategy is a glowing cluster of its
plan steps and bank records, all orbiting the theorem.

Includes a Control-Room Split Inspector drawer (OpenHands/Politodo pattern):
clicking any node opens a smooth right-side inspector with full KaTeX-typeset
details, verifier status, and a 1-click @mention prompt copy button.
"""

from __future__ import annotations

import json
import os

import diff_view
import tex
import theme
from utils import read_file

KATEX = "https://cdn.jsdelivr.net/npm/katex@0.16.11/dist"
T = theme.TOKENS
PALETTE = [T["teal"], T["warn"], T["violet"], T["accent"], T["ok"], "#FF8FA3", "#E0915A", "#8FB8D8"]
STEP_COLOR = {"verified": T["ok"], "failing": T["bad"], "blocked": T["warn"], "key": "#FFE08A",
              "proved": "#FFE08A", "": T["text"]}
BANK_COLOR = {"verified": T["ok"], "refuted": T["bad"], "proposed": T["violet"]}


def _short(text: str, n: int = 80) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def graph_data(out_dir: str) -> dict:
    import branches  # noqa: F401
    import lemma_bank
    import strategies
    from graphs import _plan_state, plans
    from projects import statement

    nodes, links, clusters = [], [], []
    stmt = statement(out_dir)
    nodes.append({
        "id": "T", "label": "Theorem", "text": _short(stmt, 280), "full": _short(stmt, 1600),
        "cluster": "", "kind": "theorem", "status": "", "meta": [],
        "steer": "@all Regarding the main theorem: ",
    })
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

    strat_map = {s["id"]: s for s in smap.get("strategies", [])}
    groups = [(s["id"], s.get("name") or s["id"], s.get("core_idea", "")) for s in smap.get("strategies", [])]
    if any(o == "__none" for o in owner.values()):
        groups.append(("__none", "Plans", "plans made without a strategy map"))
    for i, (sid, name, idea) in enumerate(groups):
        st = stat.get(sid, {}).get("status", "untried") if sid != "__none" else "active"
        clusters.append({"id": sid, "label": name, "color": PALETTE[i % len(PALETTE)], "status": st})
        hub = f"S:{sid}"
        js = stat.get(sid, {}).get("judgments", []) if sid != "__none" else []
        sinfo = strat_map.get(sid, {})
        meta = []
        if sinfo.get("family"):
            meta.append(["Family", str(sinfo["family"])])
        if sinfo.get("main_obstacle"):
            meta.append(["Main obstacle", _short(sinfo["main_obstacle"], 260)])
        if sinfo.get("kill_criteria"):
            meta.append(["Kill criteria", _short(sinfo["kill_criteria"], 240)])
        if js:
            last_j = js[-1]
            meta.append(["Last verdict", f"{last_j.get('verdict', '')} (attempt {last_j.get('attempt', '')})"])
            if last_j.get("gap"):
                meta.append(["Remaining gap", _short(last_j["gap"], 260)])
        nodes.append({
            "id": hub, "label": name, "text": _short(idea, 260), "full": _short(idea, 1200),
            "cluster": sid, "kind": "strategy", "status": st,
            "detail": (f"last verdict: {js[-1].get('verdict')}" if js else ""),
            "meta": meta,
            "steer": f"@decomposer Regarding strategy {sid} ({name}): ",
        })
        links.append([hub, "T"])
        for a in sorted(x for x, o in owner.items() if o == sid):
            r_num = latest[a]
            state = _plan_state(out_dir, a, r_num)
            # Parse verifier findings from the latest proof of this revision if available
            v_findings = {}
            if state.get("proof"):
                pdir = os.path.join(out_dir, "decomposition", f"attempt_{a}", f"revision_{r_num}", f"proof_{state['proof']}")
                v_findings = diff_view.parse_verifier_findings(read_file(os.path.join(pdir, "detailed_verification.md")))
            steps = [s for s in state["plan"].get("steps", []) if isinstance(s, dict) and s.get("id") is not None]
            keys = {str(k) for k in state["plan"].get("key_steps") or []} | {
                str(s["id"]) for s in steps if s.get("is_key_step")}
            used = set()
            for s in steps:
                step = str(s["id"])
                nid = f"a{a}:{step}"
                status = ("verified" if state["accepted"] else "failing" if step in state["failing"]
                          else "blocked" if step in state["blocked"] else "key" if step in keys else "")
                s_meta = [["Plan", f"Attempt {a} · Revision {r_num}" + (" · Key step" if step in keys else "")]]
                inps = [str(x) for x in (s.get("inputs") or [])]
                if inps:
                    s_meta.append(["Depends on", ", ".join(inps)])
                fnd = v_findings.get(diff_view.step_id(step))
                if fnd:
                    s_meta.append(["Verifier", fnd.get("verdict") or fnd.get("kind") or "Checked"])
                    if fnd.get("issues") and fnd["issues"].lower() not in ("none", "none."):
                        s_meta.append(["Issues", _short(fnd["issues"], 260)])
                nodes.append({
                    "id": nid, "label": f"{step} · attempt {a}",
                    "text": _short(s.get("statement", ""), 260),
                    "full": _short(s.get("statement", ""), 1400),
                    "cluster": sid, "kind": "step", "status": status, "revision": r_num,
                    "meta": s_meta,
                    "steer": f"@provers Regarding {step} (attempt {a}): ",
                })
                for inp in inps:
                    used.add(inp)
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
        b_meta = [
            ["Address", f"qed:bank/{lem['id']}"],
            ["Author", f"@{lem.get('author', 'prover')}"],
            ["Scope", str(lem.get("scope", "general"))],
        ]
        nodes.append({
            "id": nid, "label": f"{lem['id']} · {kind}",
            "text": _short(lem.get("statement", ""), 260),
            "full": _short(lem.get("statement", ""), 1400),
            "cluster": sid, "kind": "bank", "status": lem.get("status", ""),
            "meta": b_meta,
            "steer": f"@decomposer Use or inspect [[bank:{lem['id']}]]: ",
        })
        step = f"a{a}:{src.get('step')}"
        links.append([nid, step if step in ids else f"S:{sid}"])
    ids = {n["id"] for n in nodes}
    links = [l for l in links if l[0] in ids and l[1] in ids]
    for n in nodes:
        n["tlabel"] = tex.auto(n["label"])
        n["label"] = tex.plain(n["label"])
        n["text"] = tex.auto(n.get("text") or "")
        n["full"] = tex.auto(n.get("full") or n["text"])
        n["detail"] = tex.auto(n.get("detail") or "")
        n["meta"] = [[k, tex.auto(v)] for k, v in (n.get("meta") or [])]
    for c in clusters:
        c["label"] = tex.plain(c["label"])
    return {"nodes": nodes, "links": links, "clusters": clusters}


_HTML = r"""<!doctype html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="__FONTS__">
<link rel="stylesheet" href="__KATEX__/katex.min.css">
<script defer src="__KATEX__/katex.min.js"></script>
<script defer src="__KATEX__/contrib/auto-render.min.js"></script><style>
:root{
  --ui:__SCALE__;
  --font-display:"Quicksand","Open Sans",system-ui,sans-serif;
  --font-ui:"Molengo","Open Sans",system-ui,sans-serif;
  --font-body:"Open Sans",system-ui,-apple-system,"Segoe UI",sans-serif;
  --font-mono:"JetBrains Mono",ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
  --ease-out:cubic-bezier(0.23,1,0.32,1);
  --ease-drawer:cubic-bezier(0.32,0.72,0,1);
  --surface:__SURFACE__;
  --surface-2:__SURFACE_2__;
  --surface-hover:__SURFACE_HOVER__;
  --border:__BORDER__;
  --border-subtle:__BORDER_SUBTLE__;
  --text:__TEXT__;
  --text-sec:__TEXT_SEC__;
  --mute:__MUTE__;
  --dim:__DIM__;
  --accent:__ACCENT__;
  --accent-bg:__ACCENT_BG__;
  --accent-border:__ACCENT_BORDER__;
  --accent-text:__ACCENT_TEXT__;
  --ok:__OK__;
  --ok-bg:__OK_BG__;
  --ok-border:__OK_BORDER__;
}
html{font-size:calc(16px * var(--ui,1))}
html,body{margin:0;height:100%;background:transparent;overflow:hidden;color:var(--text);
 font-family:var(--font-body);user-select:none}
canvas{display:block;width:100%;height:100%;cursor:grab}
canvas.drag{cursor:grabbing}
.bar{position:absolute;top:10px;right:12px;display:flex;gap:0.42rem;z-index:3;
 transition:right 220ms var(--ease-drawer)}
body.has-ins .bar{right:22.2rem}
.bar input,.bar button{font-family:var(--font-ui);font-size:0.84rem;color:var(--text);
 background:rgba(28,28,26,.92);border:1px solid var(--border);border-radius:999px;
 height:2.1rem;padding:0 0.85rem;outline:none;box-sizing:border-box}
.bar input{width:11.5rem;font-family:var(--font-body);font-size:0.82rem;user-select:text;
 transition:border-color 150ms ease,background-color 150ms ease,width 200ms var(--ease-out)}
.bar input::placeholder{color:var(--dim)}
.bar input:focus{border-color:var(--accent-border);background:var(--surface);width:13.8rem}
.bar button{cursor:pointer;transition:transform 150ms var(--ease-out),background-color 150ms ease,border-color 150ms ease}
.bar button:active{transform:scale(.97)}
.bar button:hover{background:var(--surface-hover);border-color:var(--accent-border)}
.tip{position:absolute;max-width:21rem;pointer-events:none;background:rgba(28,28,26,.96);
 border:1px solid var(--border);border-radius:0.85rem;padding:0.58rem 0.78rem;
 font-family:var(--font-body);font-size:0.78rem;line-height:1.48;color:var(--text);
 box-shadow:0 10px 28px rgba(0,0,0,.5);z-index:4;
 opacity:0;transform:scale(.97);transform-origin:top left;
 transition:opacity 130ms var(--ease-out),transform 130ms var(--ease-out)}
.tip.on{opacity:1;transform:none}
.tip b{font-family:var(--font-display);color:var(--text);font-weight:600;font-size:0.86rem;display:block;margin:0.1rem 0 0.2rem}
.tip .katex{font-size:1.02em}
.tip .k{font-family:var(--font-ui);color:var(--mute);font-size:0.7rem;text-transform:uppercase;letter-spacing:.06em}
.tip .body{max-height:6.5em;overflow:hidden;color:var(--text-sec)}
.tip .hint{margin-top:0.32rem;font-family:var(--font-mono);font-size:0.66rem;color:var(--dim)}
.legend{position:absolute;left:12px;top:10px;font-family:var(--font-ui);font-size:0.8rem;line-height:1.7;
 color:var(--text);background:rgba(28,28,26,.92);border:1px solid var(--border);
 border-radius:0.9rem;padding:0.55rem 0.8rem;max-width:17.5rem;z-index:2}
.legend .row{display:flex;align-items:center;gap:0.45rem;white-space:nowrap}
.legend .row span:not(.n){min-width:0;overflow:hidden;text-overflow:ellipsis}
.legend .n{font-family:var(--font-mono);font-size:0.72rem;color:var(--mute);margin-left:auto;padding-left:0.65rem;font-variant-numeric:tabular-nums}
.legend i{flex:none;display:inline-block;width:0.55rem;height:0.55rem;border-radius:50%}
.legend .ring{background:transparent;border:2px solid;box-sizing:border-box}
.legend hr{border:0;border-top:1px solid var(--border);margin:0.32rem 0}
/* Control-Room Split Inspector Drawer (slides cleanly on node click) */
.ins{position:absolute;top:10px;right:10px;bottom:10px;width:21rem;z-index:5;
 background:rgba(28,28,26,.97);border:1px solid var(--border);border-radius:0.95rem;
 box-shadow:0 12px 32px rgba(0,0,0,.52);display:flex;flex-direction:column;overflow:hidden;
 opacity:0;transform:translate3d(20px,0,0) scale(.985);pointer-events:none;
 transition:opacity 180ms var(--ease-drawer),transform 220ms var(--ease-drawer)}
.ins.open{opacity:1;transform:none;pointer-events:auto}
.ins-head{display:flex;align-items:flex-start;justify-content:space-between;gap:0.5rem;
 padding:0.75rem 0.85rem 0.6rem;border-bottom:1px solid var(--border-subtle)}
.ins-k{font-family:var(--font-ui);font-size:0.7rem;text-transform:uppercase;letter-spacing:.08em;color:var(--mute)}
.ins-title{font-family:var(--font-display);font-size:0.98rem;font-weight:600;color:var(--text);line-height:1.3;margin-top:0.12rem}
.ins-x{background:none;border:0;color:var(--mute);cursor:pointer;font-size:1.15rem;line-height:1;
 width:1.75rem;height:1.75rem;border-radius:999px;flex:none;
 transition:transform 150ms var(--ease-out),background-color 140ms ease,color 140ms ease}
.ins-x:hover{background:var(--surface-hover);color:var(--text)}
.ins-x:active{transform:scale(.94)}
.ins-body{flex:1;overflow-y:auto;padding:0.7rem 0.85rem;font-size:0.82rem;line-height:1.55;color:var(--text-sec);user-select:text}
.ins-body .katex{font-size:1.02em}
.ins-meta{margin-top:0.75rem;display:flex;flex-direction:column;gap:0.45rem}
.ins-mrow{padding:0.45rem 0.6rem;border-radius:0.65rem;background:var(--surface-2);border:1px solid var(--border-subtle)}
.ins-mk{font-family:var(--font-ui);font-size:0.68rem;text-transform:uppercase;letter-spacing:.07em;color:var(--mute);margin-bottom:0.1rem}
.ins-mv{font-size:0.79rem;color:var(--text);line-height:1.45;word-break:break-word}
.ins-foot{padding:0.58rem 0.85rem;border-top:1px solid var(--border-subtle);display:flex;align-items:center;gap:0.45rem}
.ins-act{flex:1;height:2.05rem;border-radius:999px;border:1px solid var(--accent-border);
 background:var(--accent-bg);color:var(--accent-text);font-family:var(--font-ui);font-size:0.8rem;font-weight:600;
 cursor:pointer;transition:transform 150ms var(--ease-out),background-color 150ms ease,color 150ms ease}
.ins-act:hover{background:#1E4B6A}
.ins-act:active{transform:scale(.97)}
.ins-act.done{background:var(--ok-bg);border-color:var(--ok-border);color:var(--ok)}
.empty{position:absolute;left:0;right:0;top:60%;text-align:center;color:var(--mute);
 font-family:var(--font-body);font-size:0.86rem}
@media (prefers-reduced-motion:reduce){.tip,.bar,.bar button,.ins,.ins-act{transition:opacity 125ms ease}.bar button:active,.ins-act:active{transform:none}}
</style></head><body>
<canvas id="c"></canvas>
<div class="bar"><input id="q" placeholder="Search nodes…" autocomplete="off" spellcheck="false">
<button id="fit" title="Fit the whole graph">Fit</button></div>
<div class="legend" id="legend"></div>
<div class="tip" id="tip"></div>
<aside class="ins" id="ins" aria-label="Node inspector">
  <div class="ins-head"><div><div class="ins-k" id="ins-k"></div><div class="ins-title" id="ins-t"></div></div>
  <button class="ins-x" id="ins-x" title="Close (Esc)">×</button></div>
  <div class="ins-body" id="ins-b"></div>
  <div class="ins-foot"><button class="ins-act" id="ins-copy">Copy @mention prompt</button></div>
</aside>
<script>
const DATA = __DATA__, KEY = "qed-view-" + __KEY__, SCALE = __SCALE__;
const STEP = __STEP__, BANK = __BANK__;
const TOK = { text: "__TEXT__", accent: "__ACCENT__", mute: "__MUTE__", border: "__BORDER__" };
const DELIMS = [
  {left: "$$", right: "$$", display: true}, {left: "\\[", right: "\\]", display: true},
  {left: "$", right: "$", display: false}, {left: "\\(", right: "\\)", display: false}
];
function esc(s) { return String(s || "").replace(/[&<>]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;"})[c]); }
const cv = document.getElementById("c"), ctx = cv.getContext("2d"), tip = document.getElementById("tip");
const ins = document.getElementById("ins"), insK = document.getElementById("ins-k"), insT = document.getElementById("ins-t"),
      insB = document.getElementById("ins-b"), insCopy = document.getElementById("ins-copy");
let W = 0, H = 0, dpr = window.devicePixelRatio || 1;
let seed = 7; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
const nodes = DATA.nodes.map(n => Object.assign({}, n)), byId = {};
nodes.forEach(n => byId[n.id] = n);
const links = DATA.links.map(([a, b]) => [byId[a], byId[b]]);
const clusters = {}; DATA.clusters.forEach((c, i) => clusters[c.id] = Object.assign({i}, c));
const K = Math.max(1, DATA.clusters.length);
DATA.clusters.forEach((c, i) => { const a = -Math.PI / 2 + 2 * Math.PI * i / K, R = K > 1 ? 260 : 0;
  clusters[c.id].ax = R * Math.cos(a); clusters[c.id].ay = R * Math.sin(a); });
nodes.forEach(n => { const c = clusters[n.cluster];
  n.x = (c ? c.ax : 0) + (rnd() - .5) * 120; n.y = (c ? c.ay : 0) + (rnd() - .5) * 120; n.vx = n.vy = 0;
  n.r = n.kind === "theorem" ? 5.5 : n.kind === "strategy" ? 4.2 : n.kind === "bank" ? 2.8 : 2.3; });
const T = byId["T"]; if (T) { T.x = 0; T.y = 0; T.fixed = true; }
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
Object.values(clusters).forEach(c => { const m = nodes.filter(n => n.cluster === c.id);
  c.cx = m.reduce((s, n) => s + n.x, 0) / m.length; c.cy = m.reduce((s, n) => s + n.y, 0) / m.length;
  c.sp = Math.max(60, Math.sqrt(m.reduce((s, n) => s + (n.x - c.cx) ** 2 + (n.y - c.cy) ** 2, 0) / m.length) * 1.9); });
const legendEl = document.getElementById("legend");
(function () { if (!DATA.clusters.length) { legendEl.remove(); return; }
  const count = id => nodes.filter(n => n.cluster === id).length;
  legendEl.innerHTML = DATA.clusters.map(c => `<div class="row"><i style="background:${c.color}"></i><span>${esc(c.label)}</span>`
    + `<span class="n">${c.status === "untried" ? "untried" : count(c.id)}</span></div>`).join("")
    + `<hr><div class="row"><i class="ring" style="border-color:${STEP.verified}"></i><span>verified</span></div>`
    + `<div class="row"><i class="ring" style="border-color:${STEP.failing}"></i><span>failing or refuted</span></div>`
    + `<div class="row"><i style="background:${TOK.mute};border-radius:2px"></i><span>bank record</span></div>`; })();
let view = {x: 0, y: 0, k: 1}, saved = false;
try { const v = JSON.parse(localStorage.getItem(KEY) || "null"); if (v && v.k) { Object.assign(view, v); saved = true; } } catch (e) {}
let hover = null, selected = null, query = "";
function fit() { const xs = nodes.map(n => n.x), ys = nodes.map(n => n.y);
  const x0 = Math.min(...xs) - 80, x1 = Math.max(...xs) + 80, y0 = Math.min(...ys) - 60, y1 = Math.max(...ys) + 60;
  const padL = DATA.clusters.length ? Math.min(300, W * .26) : 40;
  view.k = Math.min(2.2, Math.min((W - padL) / (x1 - x0), (H - 50) / (y1 - y0)));
  view.x = -(x0 + x1) / 2 + padL / 2 / view.k; view.y = -(y0 + y1) / 2 + 25 / view.k; save(); draw(); }
function save() { try { localStorage.setItem(KEY, JSON.stringify(view)); } catch (e) {} }
const sx = x => (x + view.x) * view.k + W / 2, sy = y => (y + view.y) * view.k + H / 2;
function match(n) { if (!query) return true; const q = query.toLowerCase();
  return (n.label + " " + (n.text || "")).toLowerCase().includes(q) || (clusters[n.cluster] || {label: ""}).label.toLowerCase().includes(q); }
function color(n) { if (n.kind === "theorem") return TOK.text; return (clusters[n.cluster] || {}).color || TOK.mute; }
function ring(n) { const st = n.status;
  if (st === "verified" || st === "succeeded") return STEP.verified;
  if (st === "failing" || st === "refuted" || st === "failed") return STEP.failing;
  if (st === "blocked") return STEP.blocked;
  if (n.kind === "theorem") return TOK.accent; return null; }

function openInspector(n) {
  selected = n;
  if (!n) {
    ins.classList.remove("open");
    document.body.classList.remove("has-ins");
    draw();
    return;
  }
  const c = clusters[n.cluster];
  const kind = {theorem: "Theorem", strategy: "Strategy", step: "Plan step", bank: "Bank record"}[n.kind] || n.kind;
  insK.textContent = kind + (n.status ? " · " + n.status : "") + (c && n.kind !== "strategy" ? " · " + c.label : "");
  insT.textContent = n.tlabel || n.label;
  let bodyHtml = n.full ? `<div>${esc(n.full)}</div>` : '<div style="color:var(--dim)">No statement recorded.</div>';
  if (n.meta && n.meta.length) {
    bodyHtml += '<div class="ins-meta">' + n.meta.map(([k, v]) =>
      `<div class="ins-mrow"><div class="ins-mk">${esc(k)}</div><div class="ins-mv">${esc(v)}</div></div>`
    ).join("") + "</div>";
  }
  insB.innerHTML = bodyHtml;
  if (window.renderMathInElement) {
    window.renderMathInElement(insT, {throwOnError: false, delimiters: DELIMS});
    window.renderMathInElement(insB, {throwOnError: false, delimiters: DELIMS});
  }
  insCopy.classList.remove("done");
  insCopy.textContent = "Copy @mention prompt";
  insCopy.onclick = () => {
    const txt = n.steer || "";
    const ok = () => {
      insCopy.classList.add("done"); insCopy.textContent = "✓ Copied for Guidance bar";
      setTimeout(() => { insCopy.classList.remove("done"); insCopy.textContent = "Copy @mention prompt"; }, 1800);
    };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(txt).then(ok).catch(ok);
    else ok();
  };
  tip.classList.remove("on");
  ins.classList.add("open");
  document.body.classList.add("has-ins");
  draw();
}

function placeLabels(items) {
  const padX = 8, padY = 5;
  const boxes = items.map(it => {
    ctx.font = `${it.weight} ${it.size}px "Quicksand", "Open Sans", sans-serif`;
    const w = ctx.measureText(it.text).width + padX * 2;
    const h = it.size + padY * 2;
    return Object.assign({}, it, { w, h, lx: it.ax, ly: it.ay - 12 });
  });
  const legRect = legendEl && legendEl.parentNode ? legendEl.getBoundingClientRect() : null;
  const maxX = selected ? Math.max(180, W - 360) : W - 8;
  for (let pass = 0; pass < 14; pass++) {
    let moved = false;
    for (let i = 0; i < boxes.length; i++) {
      for (let j = i + 1; j < boxes.length; j++) {
        const a = boxes[i], b = boxes[j];
        const dx = b.lx - a.lx, dy = b.ly - a.ly;
        const ox = (a.w + b.w) / 2 + 6 - Math.abs(dx);
        const oy = (a.h + b.h) / 2 + 4 - Math.abs(dy);
        if (ox > 0 && oy > 0) {
          moved = true;
          if (oy < ox) { const push = oy / 2 + 1, sgn = dy >= 0 ? 1 : -1; a.ly -= sgn * push; b.ly += sgn * push; }
          else { const push = ox / 2 + 1, sgn = dx >= 0 ? 1 : -1; a.lx -= sgn * push; b.lx += sgn * push; }
        }
      }
      const a = boxes[i];
      a.lx = Math.max(a.w / 2 + 8, Math.min(maxX - a.w / 2, a.lx));
      a.ly = Math.max(a.h / 2 + 10, Math.min(H - a.h / 2 - 8, a.ly));
      if (legRect && a.lx - a.w / 2 < legRect.right + 8 && a.ly - a.h / 2 < legRect.bottom + 8) {
        a.lx = Math.min(maxX - a.w / 2, legRect.right + a.w / 2 + 10);
      }
    }
    if (!moved) break;
  }
  return boxes;
}

function draw() {
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, W, H);
  const focus = hover || selected;
  const hit = new Set(); if (focus) { hit.add(focus); links.forEach(([a, b]) => { if (a === focus) hit.add(b); if (b === focus) hit.add(a); }); }
  links.forEach(([a, b]) => { const on = focus && (a === focus || b === focus), dim = query && !(match(a) && match(b));
    ctx.strokeStyle = on ? "rgba(157,211,245,.82)" : dim ? "rgba(120,125,135,.10)" : "rgba(154,153,143,.34)";
    ctx.lineWidth = on ? 1.5 : 1; ctx.beginPath(); ctx.moveTo(sx(a.x), sy(a.y)); ctx.lineTo(sx(b.x), sy(b.y)); ctx.stroke(); });
  nodes.forEach(n => { const m = match(n), r = (n.r + 1) * Math.max(.8, Math.min(1.6, view.k)), x = sx(n.x), y = sy(n.y);
    ctx.globalAlpha = query && !m ? .18 : focus && !hit.has(n) ? .32 : 1;
    ctx.fillStyle = color(n); ctx.beginPath();
    if (n.kind === "bank") ctx.rect(x - r, y - r, 2 * r, 2 * r); else ctx.arc(x, y, r, 0, 7);
    ctx.fill(); const rg = ring(n);
    if (rg) { ctx.strokeStyle = rg; ctx.lineWidth = 1.7; ctx.beginPath(); ctx.arc(x, y, r + 2.6, 0, 7); ctx.stroke(); }
    if (n === selected) { ctx.strokeStyle = TOK.accent; ctx.lineWidth = 2.2; ctx.beginPath(); ctx.arc(x, y, r + 5.5, 0, 7); ctx.stroke(); }
    else if (query && m) { ctx.strokeStyle = TOK.accent; ctx.lineWidth = 1.4; ctx.beginPath(); ctx.arc(x, y, r + 5.2, 0, 7); ctx.stroke(); } });
  ctx.globalAlpha = 1; ctx.textAlign = "center"; ctx.textBaseline = "middle";
  const lblItems = [];
  nodes.forEach(n => {
    if (n.kind !== "strategy" && n.kind !== "theorem") return;
    const t = n.kind === "theorem" ? "Theorem" : (n.label.length > 30 ? n.label.slice(0, 29) + "…" : n.label);
    const dim = (query && !match(n)) || (focus && !hit.has(n));
    lblItems.push({
      n, text: t, ax: sx(n.x), ay: sy(n.y),
      size: Math.round((n.kind === "theorem" ? 14.5 : 13) * SCALE),
      weight: n.kind === "theorem" ? 700 : 600,
      alpha: dim ? .32 : 1,
    });
  });
  const placed = placeLabels(lblItems);
  placed.forEach(b => {
    ctx.globalAlpha = b.alpha;
    const dist = Math.hypot(b.lx - b.ax, b.ly - b.ay);
    if (dist > 18) {
      ctx.strokeStyle = "rgba(154,153,143,.32)"; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(b.ax, b.ay); ctx.lineTo(b.lx, b.ly + b.h / 2 - 2); ctx.stroke();
    }
    ctx.font = `${b.weight} ${b.size}px "Quicksand", "Open Sans", sans-serif`;
    ctx.lineWidth = 3.5; ctx.strokeStyle = "rgba(20,20,19,.92)";
    ctx.strokeText(b.text, b.lx, b.ly);
    ctx.fillStyle = b.n.kind === "theorem" ? TOK.text : "#E0DFD7";
    ctx.fillText(b.text, b.lx, b.ly);
  });
  ctx.globalAlpha = 1;
}

function resize() { W = cv.clientWidth; H = cv.clientHeight; cv.width = W * dpr; cv.height = H * dpr;
  const seen = nodes.filter(n => sx(n.x) > 0 && sx(n.x) < W && sy(n.y) > 0 && sy(n.y) < H).length;
  if (!saved || seen * 2 < nodes.length) { saved = true; fit(); } else draw(); }
function at(px, py) { let best = null, bd = 13; nodes.forEach(n => { const d = Math.hypot(sx(n.x) - px, sy(n.y) - py); if (d < bd) { bd = d; best = n; } }); return best; }
function show(n, px, py) {
  if (!n || n === selected) { tip.classList.remove("on"); return; }
  const c = clusters[n.cluster], kind = {theorem: "theorem", strategy: "strategy", step: "plan step", bank: "bank record"}[n.kind];
  tip.innerHTML = `<div class="k">${kind}${n.status ? " · " + esc(n.status) : ""}${c && n.kind !== "strategy" ? " · " + esc(c.label) : ""}</div>`
    + `<b>${esc(n.tlabel || n.label)}</b>${n.text ? '<div class="body">' + esc(n.text) + "</div>" : ""}`
    + `<div class="hint">Click to inspect</div>`;
  if (window.renderMathInElement) window.renderMathInElement(tip, {throwOnError: false, delimiters: DELIMS});
  const tw = tip.offsetWidth || 260, th = tip.offsetHeight || 96;
  const maxRight = selected ? Math.max(200, W - 360) : W - 8;
  let left = px + 14, top = py + 14;
  if (left + tw > maxRight) left = Math.max(8, px - tw - 14);
  if (top + th > H - 8) top = Math.max(8, py - th - 14);
  tip.style.left = Math.max(8, Math.min(left, maxRight - tw)) + "px";
  tip.style.top = Math.max(8, Math.min(top, H - th - 8)) + "px";
  tip.classList.add("on");
}
let drag = null;
cv.addEventListener("pointerdown", e => {
  drag = {x: e.clientX, y: e.clientY, vx: view.x, vy: view.y, moved: false};
  cv.setPointerCapture(e.pointerId); cv.classList.add("drag");
});
cv.addEventListener("pointermove", e => {
  if (drag) {
    if (Math.hypot(e.clientX - drag.x, e.clientY - drag.y) > 4) drag.moved = true;
    view.x = drag.vx + (e.clientX - drag.x) / view.k; view.y = drag.vy + (e.clientY - drag.y) / view.k;
    draw(); return;
  }
  const n = at(e.offsetX, e.offsetY);
  cv.style.cursor = n ? "pointer" : "grab";
  if (n !== hover) { hover = n; draw(); }
  show(n, e.offsetX, e.offsetY);
});
cv.addEventListener("pointerup", e => {
  const wasClick = drag && !drag.moved;
  drag = null; cv.classList.remove("drag"); save();
  if (wasClick) openInspector(at(e.offsetX, e.offsetY));
});
cv.addEventListener("pointerleave", () => { hover = null; show(null); draw(); });
cv.addEventListener("wheel", e => { e.preventDefault(); const k0 = view.k, k = Math.max(.25, Math.min(5, k0 * Math.exp(-e.deltaY * .0015)));
  const wx = (e.offsetX - W / 2) / k0 - view.x, wy = (e.offsetY - H / 2) / k0 - view.y;
  view.k = k; view.x = (e.offsetX - W / 2) / k - wx; view.y = (e.offsetY - H / 2) / k - wy; save(); draw(); }, {passive: false});
const qInput = document.getElementById("q");
qInput.addEventListener("input", e => { query = e.target.value.trim(); draw(); });
qInput.addEventListener("keydown", e => {
  if (e.key === "Escape") { query = ""; qInput.value = ""; qInput.blur(); show(null); draw(); return; }
  if (e.key !== "Enter") return;
  const n = nodes.find(match);
  if (n) { view.x = -n.x; view.y = -n.y; view.k = Math.max(view.k, 1.6); save(); openInspector(n); }
});
document.getElementById("ins-x").addEventListener("click", () => openInspector(null));
document.addEventListener("keydown", e => {
  if (e.key === "Escape") {
    if (selected) { openInspector(null); return; }
    query = ""; qInput.value = ""; hover = null; show(null); draw();
  }
});
document.getElementById("fit").addEventListener("click", fit);
window.addEventListener("resize", resize);
if (nodes.length <= 1) { const d = document.createElement("div"); d.className = "empty";
  d.textContent = "The graph appears once the strategist has mapped routes."; document.body.appendChild(d); }
if (document.fonts && document.fonts.ready) document.fonts.ready.then(draw);
resize();
</script></body></html>"""


def html(data: dict, key: str, ui_scale: float = 1.0) -> str:
    s = theme.clamp_scale(ui_scale)
    return (
        _HTML.replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
        .replace("__KEY__", json.dumps(key))
        .replace("__STEP__", json.dumps(STEP_COLOR))
        .replace("__BANK__", json.dumps(BANK_COLOR))
        .replace("__KATEX__", KATEX)
        .replace("__FONTS__", theme.FONTS_URL)
        .replace("__SCALE__", str(s))
        .replace("__SURFACE__", T["surface"])
        .replace("__SURFACE_2__", T["surface_2"])
        .replace("__SURFACE_HOVER__", T["surface_hover"])
        .replace("__BORDER__", T["border"])
        .replace("__BORDER_SUBTLE__", T["border_subtle"])
        .replace("__TEXT__", T["text"])
        .replace("__TEXT_SEC__", T["text_secondary"])
        .replace("__MUTE__", T["mute"])
        .replace("__DIM__", T["dim"])
        .replace("__ACCENT__", T["accent"])
        .replace("__ACCENT_BG__", T["accent_bg"])
        .replace("__ACCENT_BORDER__", T["accent_border"])
        .replace("__ACCENT_TEXT__", T["accent_text"])
        .replace("__OK__", T["ok"])
        .replace("__OK_BG__", T["ok_bg"])
        .replace("__OK_BORDER__", T["ok_border"])
    )


def render(out_dir: str, height: int = 640, ui_scale: float = 1.0) -> None:
    import streamlit.components.v1 as components
    components.html(html(graph_data(out_dir), os.path.basename(out_dir), ui_scale=ui_scale), height=height)

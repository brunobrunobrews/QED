import { useCallback, useEffect, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { ProgressRing } from '../components/ProgressRing';
import { MathText } from '../components/MathText';
import { SubagentsPanel } from '../components/SubagentsPanel';
import { LooseDbPanel } from '../components/LooseDbPanel';

interface OverviewViewProps {
  project: any;
  onOpenProof: () => void;
  onSteer: (prompt: string) => void;
}

export function OverviewView({ project, onOpenProof, onSteer }: OverviewViewProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const wrapRef = useRef<HTMLDivElement | null>(null);

  const [search, setSearch] = useState('');
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [hoverNode, setHoverNode] = useState<any>(null);
  const [tipPos, setTipPos] = useState({ x: 0, y: 0 });
  const [copiedSteer, setCopiedSteer] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [layoutTick, setLayoutTick] = useState(0);

  // Persistent pan/zoom camera & force layout in refs (60fps zero-re-render drag/zoom)
  const viewRef = useRef({ x: 0, y: 0, k: 1 });
  const fittedForIdRef = useRef('');
  const layoutNodesRef = useRef<any[]>([]);
  const layoutLinksRef = useRef<[any, any][]>([]);
  const clusterMapRef = useRef<Record<string, any>>({});
  const dragRef = useRef<{ x: number; y: number; vx: number; vy: number; moved: boolean } | null>(null);
  const sizeRef = useRef({ w: 800, h: 480 });
  const searchRef = useRef(search);
  const selectedIdRef = useRef(selectedId);
  const hoverNodeRef = useRef(hoverNode);

  searchRef.current = search;
  selectedIdRef.current = selectedId;
  hoverNodeRef.current = hoverNode;

  const stageFlow = project.stage_flow;
  const graph = project.graph;
  const isLoose = project.meta?.harness_mode === 'loose';
  const looseMilestones: any[] = project.loose?.milestones ?? [];
  const looseIdeas: string = project.loose?.ideas ?? '';
  const looseDb: { exists?: boolean; tables?: { name: string; rows: number }[]; total_rows?: number } =
    project.loose?.db ?? { exists: false, tables: [], total_rows: 0 };

  const sx = (x: number) => (x + viewRef.current.x) * viewRef.current.k + sizeRef.current.w / 2;
  const sy = (y: number) => (y + viewRef.current.y) * viewRef.current.k + sizeRef.current.h / 2;

  const matches = useCallback((n: any): boolean => {
    const q = searchRef.current.trim().toLowerCase();
    if (!q) return true;
    return (
      `${n.label} ${n.text || ''}`.toLowerCase().includes(q) ||
      (clusterMapRef.current[n.cluster]?.label || '').toLowerCase().includes(q)
    );
  }, []);

  const draw = useCallback(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    const { w: W, h: H } = sizeRef.current;
    const dpr = window.devicePixelRatio || 1;
    const cs = getComputedStyle(document.documentElement);
    const textCol = cs.getPropertyValue('--text').trim() || '#ecebe4';
    const bgCol = cs.getPropertyValue('--bg').trim() || '#141413';
    const accentCol = cs.getPropertyValue('--accent-text').trim() || '#9dd3f5';
    const muteCol = cs.getPropertyValue('--text-muted').trim() || '#9a998f';

    const ringColor = (n: any): string | null => {
      const st = n.status;
      if (st === 'verified' || st === 'succeeded') return cs.getPropertyValue('--ok').trim();
      if (st === 'failing' || st === 'refuted' || st === 'failed') return cs.getPropertyValue('--bad').trim();
      if (st === 'blocked') return cs.getPropertyValue('--warn').trim();
      if (n.kind === 'theorem') return accentCol;
      return null;
    };

    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);

    const nodes = layoutNodesRef.current;
    const links = layoutLinksRef.current;
    const clusters = clusterMapRef.current;
    const selObj = selectedIdRef.current ? nodes.find((n) => n.id === selectedIdRef.current) : null;
    const focus = hoverNodeRef.current || selObj;
    const hit = new Set<any>();
    if (focus) {
      hit.add(focus);
      for (const [a, b] of links) {
        if (a === focus) hit.add(b);
        if (b === focus) hit.add(a);
      }
    }

    const q = searchRef.current.trim();
    for (const [a, b] of links) {
      const on = focus && (a === focus || b === focus);
      const dim = q && !(matches(a) && matches(b));
      ctx.strokeStyle = on ? accentCol : dim ? 'rgba(140,140,130,0.1)' : 'rgba(140,140,130,0.34)';
      ctx.lineWidth = on ? 1.5 : 1;
      ctx.beginPath();
      ctx.moveTo(sx(a.x), sy(a.y));
      ctx.lineTo(sx(b.x), sy(b.y));
      ctx.stroke();
    }

    for (const n of nodes) {
      const m = matches(n);
      const r = (n.r + 1) * Math.max(0.8, Math.min(1.6, viewRef.current.k));
      const x = sx(n.x);
      const y = sy(n.y);
      ctx.globalAlpha = q && !m ? 0.16 : focus && !hit.has(n) ? 0.3 : 1;
      ctx.fillStyle = n.kind === 'theorem' ? textCol : clusters[n.cluster]?.color || muteCol;
      ctx.beginPath();
      if (n.kind === 'bank') ctx.rect(x - r, y - r, 2 * r, 2 * r);
      else ctx.arc(x, y, r, 0, Math.PI * 2);
      ctx.fill();
      const rg = ringColor(n);
      if (rg) {
        ctx.strokeStyle = rg;
        ctx.lineWidth = 1.7;
        ctx.beginPath();
        ctx.arc(x, y, r + 2.6, 0, Math.PI * 2);
        ctx.stroke();
      }
      if (n === selObj) {
        ctx.strokeStyle = accentCol;
        ctx.lineWidth = 2.2;
        ctx.beginPath();
        ctx.arc(x, y, r + 5.6, 0, Math.PI * 2);
        ctx.stroke();
      } else if (q && m) {
        ctx.strokeStyle = accentCol;
        ctx.lineWidth = 1.4;
        ctx.beginPath();
        ctx.arc(x, y, r + 5, 0, Math.PI * 2);
        ctx.stroke();
      }
    }

    // Non-overlapping nametags for theorem & strategy hubs
    ctx.globalAlpha = 1;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    const items = nodes
      .filter((n) => n.kind === 'theorem' || n.kind === 'strategy')
      .map((n) => {
        const text = n.kind === 'theorem' ? 'Theorem' : n.label.length > 28 ? n.label.slice(0, 27) + '…' : n.label;
        const size = n.kind === 'theorem' ? 14 : 12.5;
        ctx.font = `${n.kind === 'theorem' ? 700 : 600} ${size}px "Quicksand", sans-serif`;
        const w = ctx.measureText(text).width + 16;
        const h = size + 10;
        const dim = (q && !matches(n)) || (focus && !hit.has(n));
        return { n, text, size, w, h, ax: sx(n.x), ay: sy(n.y), lx: sx(n.x), ly: sy(n.y) - 14, alpha: dim ? 0.3 : 1 };
      });

    const maxX = selObj ? Math.max(200, W - 360) : W - 12;
    for (let pass = 0; pass < 14; pass++) {
      let moved = false;
      for (let i = 0; i < items.length; i++) {
        for (let j = i + 1; j < items.length; j++) {
          const a = items[i];
          const b = items[j];
          const dx = b.lx - a.lx;
          const dy = b.ly - a.ly;
          const ox = (a.w + b.w) / 2 + 6 - Math.abs(dx);
          const oy = (a.h + b.h) / 2 + 4 - Math.abs(dy);
          if (ox > 0 && oy > 0) {
            moved = true;
            if (oy < ox) {
              const p = oy / 2 + 1;
              const s = dy >= 0 ? 1 : -1;
              a.ly -= s * p;
              b.ly += s * p;
            } else {
              const p = ox / 2 + 1;
              const s = dx >= 0 ? 1 : -1;
              a.lx -= s * p;
              b.lx += s * p;
            }
          }
        }
        items[i].lx = Math.max(items[i].w / 2 + 12, Math.min(maxX - items[i].w / 2, items[i].lx));
        items[i].ly = Math.max(items[i].h / 2 + 52, Math.min(H - items[i].h / 2 - 12, items[i].ly));
      }
      if (!moved) break;
    }

    for (const b of items) {
      ctx.globalAlpha = b.alpha;
      if (Math.hypot(b.lx - b.ax, b.ly - b.ay) > 18) {
        ctx.strokeStyle = 'rgba(154,153,143,0.34)';
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(b.ax, b.ay);
        ctx.lineTo(b.lx, b.ly + b.h / 2 - 2);
        ctx.stroke();
      }
      ctx.font = `${b.n.kind === 'theorem' ? 700 : 600} ${b.size}px "Quicksand", sans-serif`;
      ctx.lineWidth = 3.5;
      ctx.strokeStyle = bgCol;
      ctx.strokeText(b.text, b.lx, b.ly);
      ctx.fillStyle = textCol;
      ctx.fillText(b.text, b.lx, b.ly);
    }
    ctx.globalAlpha = 1;
  }, [matches]);

  const fit = useCallback(() => {
    const nodes = layoutNodesRef.current;
    if (!nodes.length) return;
    const { w: W, h: H } = sizeRef.current;
    const xs = nodes.map((n) => n.x);
    const ys = nodes.map((n) => n.y);
    const x0 = Math.min(...xs) - 85;
    const x1 = Math.max(...xs) + 85;
    const y0 = Math.min(...ys) - 65;
    const y1 = Math.max(...ys) + 65;
    const padL = 36;
    const padR = selectedIdRef.current ? 330 : 36;
    const padT = Object.keys(clusterMapRef.current).length ? 56 : 24;
    const availW = Math.max(200, W - padL - padR);
    const availH = Math.max(160, H - padT - 24);
    const k = Math.min(2.2, Math.min(availW / Math.max(1, x1 - x0), availH / Math.max(1, y1 - y0)));
    const emptyOffset = Object.keys(clusterMapRef.current).length ? (padT - 12) / 2 : -54;
    viewRef.current = {
      k,
      x: -(x0 + x1) / 2 + (padL - padR) / 2 / k,
      y: -(y0 + y1) / 2 + emptyOffset / k,
    };
    draw();
  }, [draw]);

  // Compute deterministic force layout when graph changes
  useEffect(() => {
    let seed = 7;
    const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
    const nodes = (graph.nodes || []).map((n: any) => ({ ...n, vx: 0, vy: 0 }));
    const byId: Record<string, any> = {};
    nodes.forEach((n: any) => (byId[n.id] = n));
    const links: [any, any][] = (graph.links || [])
      .map(([a, b]: [string, string]) => [byId[a], byId[b]])
      .filter(([a, b]: [any, any]) => a && b);
    const clusters: Record<string, any> = {};
    const clist = graph.clusters || [];
    const K = Math.max(1, clist.length);
    clist.forEach((c: any, i: number) => {
      const a = -Math.PI / 2 + (2 * Math.PI * i) / K;
      const R = K > 1 ? 250 : 0;
      clusters[c.id] = { ...c, i, ax: R * Math.cos(a), ay: R * Math.sin(a) };
    });
    nodes.forEach((n: any) => {
      const c = clusters[n.cluster];
      n.x = (c ? c.ax : 0) + (rnd() - 0.5) * 110;
      n.y = (c ? c.ay : 0) + (rnd() - 0.5) * 110;
      n.r = n.kind === 'theorem' ? 6 : n.kind === 'strategy' ? 4.6 : n.kind === 'bank' ? 3 : 2.5;
    });
    if (byId['T']) {
      byId['T'].x = 0;
      byId['T'].y = 0;
      byId['T'].fixed = true;
    }
    for (let it = 0; it < 280; it++) {
      const alpha = 1 - it / 280;
      for (let i = 0; i < nodes.length; i++) {
        for (let j = i + 1; j < nodes.length; j++) {
          const a = nodes[i];
          const b = nodes[j];
          const dx = b.x - a.x;
          const dy = b.y - a.y;
          const d2 = dx * dx + dy * dy + 0.01;
          if (d2 > 90000) continue;
          const f = ((a.cluster === b.cluster ? 260 : 900) / d2) * alpha;
          a.vx -= dx * f;
          a.vy -= dy * f;
          b.vx += dx * f;
          b.vy += dy * f;
        }
      }
      for (const [a, b] of links) {
        const dx = b.x - a.x;
        const dy = b.y - a.y;
        const d = Math.hypot(dx, dy) + 0.01;
        const L = a.kind === 'theorem' || b.kind === 'theorem' ? 220 : 28;
        const f = ((d - L) / d) * 0.06 * alpha;
        a.vx += dx * f;
        a.vy += dy * f;
        b.vx -= dx * f;
        b.vy -= dy * f;
      }
      for (const n of nodes) {
        const c = clusters[n.cluster];
        if (c) {
          n.vx += (c.ax - n.x) * 0.012 * alpha;
          n.vy += (c.ay - n.y) * 0.012 * alpha;
        }
        if (n.fixed) {
          n.vx = n.vy = 0;
          continue;
        }
        n.x += n.vx;
        n.y += n.vy;
        n.vx *= 0.55;
        n.vy *= 0.55;
      }
    }
    layoutNodesRef.current = nodes;
    layoutLinksRef.current = links;
    clusterMapRef.current = clusters;
    setLayoutTick((t) => t + 1);

    const key = `${project.meta.id}:${nodes.length}`;
    if (fittedForIdRef.current !== key) {
      fittedForIdRef.current = key;
      fit();
    } else {
      draw();
    }
  }, [graph, project.meta.id, fit, draw]);

  // Redraw when search, selection, or hover changes
  useEffect(() => {
    draw();
  }, [search, selectedId, hoverNode, draw]);

  // ResizeObserver for crisp HiDPI canvas
  useEffect(() => {
    const wrap = wrapRef.current;
    const canvas = canvasRef.current;
    if (!wrap || !canvas) return;
    const resize = () => {
      const dpr = window.devicePixelRatio || 1;
      const w = wrap.clientWidth;
      const h = wrap.clientHeight;
      sizeRef.current = { w, h };
      canvas.width = w * dpr;
      canvas.height = h * dpr;
      draw();
    };
    const ro = new ResizeObserver(resize);
    ro.observe(wrap);
    resize();
    return () => ro.disconnect();
  }, [draw]);

  const hitTest = (px: number, py: number) => {
    let best: any = null;
    let bd = 14;
    for (const n of layoutNodesRef.current) {
      const d = Math.hypot(sx(n.x) - px, sy(n.y) - py);
      if (d < bd) {
        bd = d;
        best = n;
      }
    }
    return best;
  };

  const onPointerDown = (e: React.PointerEvent<HTMLCanvasElement>) => {
    dragRef.current = { x: e.clientX, y: e.clientY, vx: viewRef.current.x, vy: viewRef.current.y, moved: false };
    setDragging(true);
    e.currentTarget.setPointerCapture(e.pointerId);
  };

  const onPointerMove = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const d = dragRef.current;
    if (d) {
      if (Math.hypot(e.clientX - d.x, e.clientY - d.y) > 4) d.moved = true;
      viewRef.current.x = d.vx + (e.clientX - d.x) / viewRef.current.k;
      viewRef.current.y = d.vy + (e.clientY - d.y) / viewRef.current.k;
      draw();
      return;
    }
    const rect = e.currentTarget.getBoundingClientRect();
    const px = e.clientX - rect.left;
    const py = e.clientY - rect.top;
    const n = hitTest(px, py);
    if (n !== hoverNodeRef.current) setHoverNode(n);
    if (n) {
      setTipPos({
        x: Math.min(sizeRef.current.w - 300, Math.max(12, px + 16)),
        y: Math.min(sizeRef.current.h - 140, Math.max(12, py + 16)),
      });
    }
  };

  const onPointerUp = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const d = dragRef.current;
    dragRef.current = null;
    setDragging(false);
    if (!d || d.moved) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const n = hitTest(e.clientX - rect.left, e.clientY - rect.top);
    setSelectedId(n ? n.id : null);
  };

  const onWheel = (e: React.WheelEvent<HTMLCanvasElement>) => {
    e.preventDefault();
    const rect = e.currentTarget.getBoundingClientRect();
    const ox = e.clientX - rect.left;
    const oy = e.clientY - rect.top;
    const v = viewRef.current;
    const { w: W, h: H } = sizeRef.current;
    const wx = (ox - W / 2) / v.k - v.x;
    const wy = (oy - H / 2) / v.k - v.y;
    const k = Math.max(0.28, Math.min(4.5, v.k * Math.exp(-e.deltaY * 0.0014)));
    viewRef.current = {
      k,
      x: (ox - W / 2) / k - wx,
      y: (oy - H / 2) / k - wy,
    };
    draw();
  };

  const onSearchKey = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Escape') {
      setSearch('');
      e.currentTarget.blur();
      return;
    }
    if (e.key !== 'Enter') return;
    const n = layoutNodesRef.current.find(matches);
    if (n) {
      viewRef.current.x = -n.x;
      viewRef.current.y = -n.y;
      viewRef.current.k = Math.max(viewRef.current.k, 1.6);
      setSelectedId(n.id);
    }
  };

  void layoutTick;
  const selected = selectedId ? layoutNodesRef.current.find((n) => n.id === selectedId) ?? null : null;

  const displayStages = isLoose
    ? (() => {
        const hasSession =
          !!project.meta?.started || looseMilestones.length > 0 || (looseDb.total_rows ?? 0) > 0 || stageFlow.proved;
        const hasVerify =
          stageFlow.proved ||
          looseMilestones.some((m) => m.kind === 'verify_pass' || m.kind === 'verify_fail' || m.kind === 'verified');
        const running = !!project.meta?.running;
        return [
          {
            id: 'session',
            label: 'Unhobbled Session',
            done: hasSession && (!running || hasVerify || stageFlow.proved),
            active: running && !hasVerify && !stageFlow.proved,
          },
          {
            id: 'referee',
            label: 'Referee Verify',
            done: stageFlow.proved || looseMilestones.some((m) => m.kind === 'verify_pass' || m.kind === 'verified'),
            active: running && hasVerify && !stageFlow.proved,
          },
          {
            id: 'proved',
            label: 'Proved',
            done: !!stageFlow.proved,
            active: false,
          },
        ];
      })()
    : stageFlow.stages;

  return (
    <div className="ov">
      <div className="stage-bar card">
        <ProgressRing percent={stageFlow.percent} done={stageFlow.proved} size={40} />
        <div className="stages">
          {displayStages.map((st: any, i: number) => (
            <div key={st.id || st.label} style={{ display: 'contents' }}>
              <div className={`st-node${st.done ? ' done' : ''}${st.active ? ' active' : ''}`}>
                <span className="st-dot">
                  {st.active ? <span className="spin" style={{ width: '0.65rem', height: '0.65rem' }} /> : st.done ? '✓' : i + 1}
                </span>
                <span className="st-lbl">{st.label}</span>
              </div>
              {i < displayStages.length - 1 ? <span className={`st-line${st.done ? ' done' : ''}`} /> : null}
            </div>
          ))}
        </div>
        {stageFlow.live_detail ? (
          <span className="badge accent">{stageFlow.live_detail}</span>
        ) : stageFlow.proved ? (
          <button type="button" className="btn-pill accent stage-cta" onClick={onOpenProof}>
            Read proof →
          </button>
        ) : null}
      </div>

      <SubagentsPanel projectId={project.meta.id} running={!!project.meta.running} />

      {isLoose ? (
        <div className="loose-panel card">
          <div className="loose-head">
            <div>
              <span className="badge accent">
                <i />
                Loose Mode — Unhobbled Session
              </span>
              <p className="set-muted" style={{ marginTop: '0.3rem' }}>
                Direct proving tools (Bash/Python, WebSearch, SQLite workspace.db, qed_tool.py verify / ask-human / checkpoint) + independent referee gate.
              </p>
            </div>
          </div>
          <LooseDbPanel projectId={project.meta.id} running={!!project.meta.running} dbSummary={looseDb} />
          {looseMilestones.length ? (
            <div className="loose-feed">
              {looseMilestones.map((m, idx) => (
                <div key={idx} className={`lm-row ${m.kind || ''}`}>
                  <span className="mono dim">{m.ts}</span>
                  <span className="badge">{m.branch || 'main'}</span>
                  <strong className="lm-title">{m.title}</strong>
                  {m.detail ? <span className="lm-det">{m.detail}</span> : null}
                </div>
              ))}
            </div>
          ) : (
            <div className="loose-empty">
              {project.telemetry?.quota?.waiting ? (
                <>Waiting for quota reset ({project.telemetry.quota.until_hm || 'auto-resume'}) — session will resume automatically.</>
              ) : project.meta?.running ? (
                <>Session running — milestones, self-verifications, and referee checks will stream here live.</>
              ) : (
                <>Press <strong>Start</strong> below — session milestones, self-verifications, and referee checks will stream here live.</>
              )}
            </div>
          )}
          {looseIdeas ? (
            <div className="loose-ideas">
              <div className="sub-cap">Brainstorming Inspiration (strategies/IDEAS.md)</div>
              <MathText text={looseIdeas} block />
            </div>
          ) : null}
        </div>
      ) : (
      <div className="canvas-shell card">
      <div className="canvas-card" ref={wrapRef}>
        <canvas
          ref={canvasRef}
          className={`${dragging ? 'grabbing' : ''}${hoverNode ? ' pointer' : ''}`}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerLeave={() => setHoverNode(null)}
          onWheel={onWheel}
        />

        <div className="map-bar">
          <input
            className="ov-search-pill"
            value={search}
            onChange={(e) => setSearch(e.currentTarget.value)}
            placeholder="Find node or strategy…"
            onKeyDown={onSearchKey}
          />
          <button type="button" className="btn-pill" onClick={fit} title="Fit whole map">
            Fit
          </button>
        </div>

        {!graph.clusters?.length ? (() => {
          const running = !!project.meta?.running;
          const started = !!project.meta?.started;
          const quota = project.telemetry?.quota;
          const quotaWaiting = !!quota?.waiting;
          const stt = project.meta?.status || '';
          const liveDet = stageFlow?.live_detail || '';
          return (
            <div className="empty-hint">
              <div className="empty-hint-card">
                <div className="eh-title">
                  {quotaWaiting
                    ? `Waiting for quota reset${quota.until_hm ? ` (${quota.until_hm})` : ''}`
                    : running
                      ? 'Mapping proof space…'
                      : stt === 'Failed'
                        ? 'Run halted with an error'
                        : started
                          ? 'No routes mapped yet'
                          : 'Ready to map'}
                </div>
                <div className="eh-sub">
                  {quotaWaiting ? (
                    <>
                      Agents are paused until <strong>{quota.until_hm || 'quota refills'}</strong> and will resume
                      automatically to populate candidate routes.
                    </>
                  ) : running ? (
                    <>
                      {liveDet ? <>{liveDet} — </> : null}
                      Candidate routes and proof steps will appear live as soon as the strategy map completes.
                    </>
                  ) : stt === 'Failed' ? (
                    <>Check the crash banner above or the Activity tab, then click <strong>Continue</strong> below.</>
                  ) : started ? (
                    <>Click <strong>Continue</strong> below to resume proof search and populate the map.</>
                  ) : (
                    <>Press <strong>Start</strong> below — candidate routes and proof steps appear live as clusters orbiting the theorem.</>
                  )}
                </div>
              </div>
            </div>
          );
        })() : null}

        {hoverNode && hoverNode.id !== selectedId ? (
          <div className="tip" style={{ left: `${tipPos.x}px`, top: `${tipPos.y}px` }}>
            <div className="tip-k">
              {hoverNode.kind}
              {hoverNode.status ? ` · ${hoverNode.status}` : ''}
            </div>
            <div className="tip-t">
              <MathText text={hoverNode.tlabel || hoverNode.label} />
            </div>
            {hoverNode.text ? (
              <div className="tip-b">
                <MathText text={hoverNode.text} />
              </div>
            ) : null}
            <div className="tip-h">Click to inspect</div>
          </div>
        ) : null}

        <AnimatePresence>
          {selected ? (
            <motion.aside
              key={selected.id}
              className="inspector"
              initial={{ x: 24, opacity: 0 }}
              animate={{ x: 0, opacity: 1 }}
              exit={{ x: 24, opacity: 0 }}
              transition={{ duration: 0.2, ease: [0.32, 0.72, 0, 1] }}
            >
              <div className="ins-head">
                <div>
                  <div className="ins-k">
                    {selected.kind}
                    {selected.status ? ` · ${selected.status}` : ''}
                  </div>
                  <div className="ins-t">
                    <MathText text={selected.tlabel || selected.label} />
                  </div>
                </div>
                <button type="button" className="btn-icon" aria-label="Close inspector" onClick={() => setSelectedId(null)}>
                  ×
                </button>
              </div>
              <div className="ins-body">
                <MathText text={selected.full || selected.text || 'No statement recorded.'} block />
                {selected.meta?.length ? (
                  <div className="ins-meta">
                    {selected.meta.map(([k, v]: [string, string], idx: number) => (
                      <div key={idx} className="mrow">
                        <div className="mk">{k}</div>
                        <div className="mv">
                          <MathText text={v} />
                        </div>
                      </div>
                    ))}
                  </div>
                ) : null}
              </div>
              <div className="ins-foot">
                <button
                  type="button"
                  className="btn-pill accent"
                  style={{ width: '100%', justifyContent: 'center' }}
                  onClick={() => {
                    onSteer(selected.steer || '');
                    setCopiedSteer(true);
                    setTimeout(() => setCopiedSteer(false), 1400);
                  }}
                >
                  {copiedSteer ? '✓ Inserted in Guidance bar' : 'Steer agents about this →'}
                </button>
              </div>
            </motion.aside>
          ) : null}
        </AnimatePresence>
      </div>

      {graph.clusters?.length ? (
        <div className="legend-bar">
          <div className="legend-chips">
            {graph.clusters.map((c: any) => (
              <button
                key={c.id}
                type="button"
                className={`leg-chip${selectedId === `S:${c.id}` ? ' on' : ''}`}
                onClick={() => setSelectedId(`S:${c.id}`)}
                title={`${c.label} (${c.status}) — click to inspect`}
              >
                <i style={{ background: c.color }} />
                <span className="leg-name">{c.label}</span>
                <span className="leg-n">{c.status}</span>
              </button>
            ))}
          </div>
          <div className="leg-key">
            <span>
              <i className="leg-ring ok" />
              verified
            </span>
            <span>
              <i className="leg-ring bad" />
              failing
            </span>
            <span>
              <i className="leg-sq" />
              lemma
            </span>
          </div>
        </div>
      ) : null}
      </div>
      )}
    </div>
  );
}

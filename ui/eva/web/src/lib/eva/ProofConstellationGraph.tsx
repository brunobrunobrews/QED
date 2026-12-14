import { useCallback, useEffect, useRef, useState } from 'react';
import { MathText } from '../components/MathText';

interface ProofConstellationGraphProps {
  projectId: string;
  graph: {
    nodes?: any[];
    links?: [string, string][];
    clusters?: any[];
  };
  search: string;
  onSearchChange: (v: string) => void;
  selectedId: string | null;
  onSelect: (id: string | null) => void;
}

export function ProofConstellationGraph({
  projectId,
  graph,
  search,
  onSearchChange,
  selectedId,
  onSelect,
}: ProofConstellationGraphProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const wrapRef = useRef<HTMLDivElement | null>(null);

  const [hoverNode, setHoverNode] = useState<any>(null);
  const [tipPos, setTipPos] = useState({ x: 0, y: 0 });
  const [dragging, setDragging] = useState(false);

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

  const sx = (x: number) => (x + viewRef.current.x) * viewRef.current.k + sizeRef.current.w / 2;
  const sy = (y: number) => (y + viewRef.current.y) * viewRef.current.k + sizeRef.current.h / 2;

  const matches = useCallback((n: any): boolean => {
    const q = searchRef.current.trim().toLowerCase();
    if (!q) return true;
    return (
      `${n.label || ''} ${n.tlabel || ''} ${n.text || ''}`.toLowerCase().includes(q) ||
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
    const textCol = cs.getPropertyValue('--text').trim() || '#f7ebd4';
    const bgCol = cs.getPropertyValue('--bg').trim() || '#050302';
    const surfaceCol = cs.getPropertyValue('--surface').trim() || '#0e0904';
    const accentCol = cs.getPropertyValue('--accent-text').trim() || '#ffb338';
    const brightCol = cs.getPropertyValue('--accent-bright').trim() || '#ffd35c';
    const muteCol = cs.getPropertyValue('--text-muted').trim() || '#a67b46';
    const okCol = cs.getPropertyValue('--ok').trim() || '#5cf2b4';
    const badCol = cs.getPropertyValue('--bad').trim() || '#ff3b28';
    const warnCol = cs.getPropertyValue('--warn').trim() || '#ffb338';

    const ringColor = (n: any): string | null => {
      const st = n.status;
      if (st === 'verified' || st === 'succeeded') return okCol;
      if (st === 'failing' || st === 'refuted' || st === 'failed') return badCol;
      if (st === 'blocked') return warnCol;
      if (n.kind === 'theorem') return brightCol;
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

    // Subtle targeting crosshair centered on Theorem node
    const thm = nodes.find((n) => n.kind === 'theorem');
    if (thm) {
      const tx = sx(thm.x);
      const ty = sy(thm.y);
      ctx.save();
      ctx.strokeStyle = 'rgba(245, 158, 11, 0.14)';
      ctx.lineWidth = 1;
      ctx.setLineDash([4, 6]);
      ctx.beginPath();
      ctx.arc(tx, ty, 220 * viewRef.current.k, 0, Math.PI * 2);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.restore();
    }

    // Edges
    const q = searchRef.current.trim();
    for (const [a, b] of links) {
      const on = focus && (a === focus || b === focus);
      const dim = q && !(matches(a) && matches(b));
      ctx.strokeStyle = on
        ? brightCol
        : dim
          ? 'rgba(245, 158, 11, 0.08)'
          : 'rgba(245, 158, 11, 0.34)';
      ctx.lineWidth = on ? 1.8 : 1.1;
      ctx.beginPath();
      ctx.moveTo(sx(a.x), sy(a.y));
      ctx.lineTo(sx(b.x), sy(b.y));
      ctx.stroke();
    }

    // Nodes
    for (const n of nodes) {
      const m = matches(n);
      const r = (n.r + 1.4) * Math.max(0.85, Math.min(1.65, viewRef.current.k));
      const x = sx(n.x);
      const y = sy(n.y);
      ctx.globalAlpha = q && !m ? 0.16 : focus && !hit.has(n) ? 0.32 : 1;
      ctx.fillStyle = n.kind === 'theorem' ? brightCol : clusters[n.cluster]?.color || muteCol;
      ctx.beginPath();
      if (n.kind === 'bank') {
        ctx.rect(x - r, y - r, 2 * r, 2 * r);
      } else if (n.kind === 'theorem') {
        // Crisp NERV diamond core for the Theorem
        const dr = r * 1.25;
        ctx.moveTo(x, y - dr);
        ctx.lineTo(x + dr, y);
        ctx.lineTo(x, y + dr);
        ctx.lineTo(x - dr, y);
        ctx.closePath();
      } else {
        ctx.arc(x, y, r, 0, Math.PI * 2);
      }
      ctx.fill();

      const rg = ringColor(n);
      if (rg) {
        ctx.strokeStyle = rg;
        ctx.lineWidth = n.kind === 'theorem' ? 2 : 1.8;
        ctx.beginPath();
        ctx.arc(x, y, r + 3.2, 0, Math.PI * 2);
        ctx.stroke();
      }
      if (n === selObj) {
        ctx.strokeStyle = brightCol;
        ctx.lineWidth = 2.4;
        ctx.beginPath();
        ctx.arc(x, y, r + 6.4, 0, Math.PI * 2);
        ctx.stroke();
      } else if (q && m) {
        ctx.strokeStyle = accentCol;
        ctx.lineWidth = 1.6;
        ctx.beginPath();
        ctx.arc(x, y, r + 5.5, 0, Math.PI * 2);
        ctx.stroke();
      }
    }

    // Non-overlapping nametags for theorem & strategy hubs with dark HUD plates
    ctx.globalAlpha = 1;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    const items = nodes
      .filter((n) => n.kind === 'theorem' || n.kind === 'strategy')
      .map((n) => {
        const raw = n.kind === 'theorem' ? 'THEOREM' : String(n.label || n.id || '');
        const text = raw.length > 32 ? raw.slice(0, 31) + '…' : raw;
        const size = n.kind === 'theorem' ? 13.5 : 12.5;
        ctx.font = `${n.kind === 'theorem' ? 700 : 600} ${size}px "IBM Plex Sans", sans-serif`;
        const w = ctx.measureText(text).width + 18;
        const h = size + 10;
        const dim = (q && !matches(n)) || (focus && !hit.has(n));
        return {
          n,
          text,
          size,
          w,
          h,
          ax: sx(n.x),
          ay: sy(n.y),
          lx: sx(n.x),
          ly: sy(n.y) - 18,
          alpha: dim ? 0.28 : 1,
          border:
            n.kind === 'theorem'
              ? brightCol
              : ringColor(n) || clusters[n.cluster]?.color || accentCol,
        };
      });

    const maxX = selObj ? Math.max(200, W - 360) : W - 12;
    for (let pass = 0; pass < 16; pass++) {
      let moved = false;
      for (let i = 0; i < items.length; i++) {
        for (let j = i + 1; j < items.length; j++) {
          const a = items[i];
          const b = items[j];
          const dx = b.lx - a.lx;
          const dy = b.ly - a.ly;
          const ox = (a.w + b.w) / 2 + 8 - Math.abs(dx);
          const oy = (a.h + b.h) / 2 + 6 - Math.abs(dy);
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
      if (Math.hypot(b.lx - b.ax, b.ly - b.ay) > 20) {
        ctx.strokeStyle = 'rgba(245, 158, 11, 0.36)';
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(b.ax, b.ay);
        ctx.lineTo(b.lx, b.ly + b.h / 2 - 1);
        ctx.stroke();
      }
      // Crisp dark plate behind label for effortless legibility
      const rx = b.lx - b.w / 2;
      const ry = b.ly - b.h / 2;
      ctx.fillStyle = surfaceCol;
      ctx.fillRect(rx, ry, b.w, b.h);
      ctx.strokeStyle = b.border;
      ctx.lineWidth = b.n.kind === 'theorem' ? 1.5 : 1;
      ctx.strokeRect(rx, ry, b.w, b.h);

      ctx.font = `${b.n.kind === 'theorem' ? 700 : 600} ${b.size}px "IBM Plex Sans", sans-serif`;
      ctx.fillStyle = b.n.kind === 'theorem' ? brightCol : textCol;
      ctx.fillText(b.text, b.lx, b.ly + 0.5);
    }

    // Show hovered step/lemma mini-label cleanly on canvas too
    if (hoverNodeRef.current && hoverNodeRef.current.kind !== 'theorem' && hoverNodeRef.current.kind !== 'strategy') {
      const hn = hoverNodeRef.current;
      const hx = sx(hn.x);
      const hy = sy(hn.y) - 16;
      const htxt = String(hn.label || hn.id || '');
      ctx.globalAlpha = 1;
      ctx.font = '600 11.5px "JetBrains Mono", monospace';
      const hw = ctx.measureText(htxt).width + 14;
      const hh = 20;
      ctx.fillStyle = bgCol;
      ctx.fillRect(hx - hw / 2, hy - hh / 2, hw, hh);
      ctx.strokeStyle = brightCol;
      ctx.lineWidth = 1;
      ctx.strokeRect(hx - hw / 2, hy - hh / 2, hw, hh);
      ctx.fillStyle = brightCol;
      ctx.fillText(htxt, hx, hy + 0.5);
    }

    ctx.globalAlpha = 1;
  }, [matches]);

  const fit = useCallback(() => {
    const nodes = layoutNodesRef.current;
    if (!nodes.length) return;
    const { w: W, h: H } = sizeRef.current;
    const xs = nodes.map((n) => n.x);
    const ys = nodes.map((n) => n.y);
    const x0 = Math.min(...xs) - 90;
    const x1 = Math.max(...xs) + 90;
    const y0 = Math.min(...ys) - 70;
    const y1 = Math.max(...ys) + 70;
    const padL = 36;
    const padR = selectedIdRef.current ? 336 : 36;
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

  // Compute deterministic force layout when graph changes (exact standard UI layout)
  useEffect(() => {
    let seed = 7;
    const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
    const nodes = (graph?.nodes || []).map((n: any) => ({ ...n, vx: 0, vy: 0 }));
    const byId: Record<string, any> = {};
    nodes.forEach((n: any) => (byId[n.id] = n));
    const links: [any, any][] = (graph?.links || [])
      .map(([a, b]): [any, any] => [byId[a], byId[b]])
      .filter(([a, b]) => a && b);
    const clusters: Record<string, any> = {};
    const clist = graph?.clusters || [];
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
      n.r = n.kind === 'theorem' ? 6.5 : n.kind === 'strategy' ? 5 : n.kind === 'bank' ? 3.4 : 2.8;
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

    const key = `${projectId}:${nodes.length}`;
    if (fittedForIdRef.current !== key) {
      fittedForIdRef.current = key;
      fit();
    } else {
      draw();
    }
  }, [graph, projectId, fit, draw]);

  useEffect(() => {
    draw();
  }, [search, selectedId, hoverNode, draw]);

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
    let bd = 15;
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
    onSelect(n ? n.id : null);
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
      onSearchChange('');
      e.currentTarget.blur();
      return;
    }
    if (e.key !== 'Enter') return;
    const n = layoutNodesRef.current.find(matches);
    if (n) {
      viewRef.current.x = -n.x;
      viewRef.current.y = -n.y;
      viewRef.current.k = Math.max(viewRef.current.k, 1.6);
      onSelect(n.id);
    }
  };

  return (
    <div ref={wrapRef} style={{ position: 'absolute', inset: 0 }}>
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
          onChange={(e) => onSearchChange(e.currentTarget.value)}
          placeholder="Find node or strategy…"
          onKeyDown={onSearchKey}
        />
        <button type="button" className="btn-pill" onClick={fit} title="Fit whole map">
          Fit
        </button>
      </div>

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
    </div>
  );
}

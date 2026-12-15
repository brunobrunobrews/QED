import { Cartographer, type useCartography } from './Cartographer';
import { patterns, weights, symmetric } from '../cartography';
import { useCallback, useEffect, useRef, useState } from 'react';
import { MathText } from './MathText';
import {
  type Insets,
  type LabelRequest,
  type Layout,
  type Rect,
  type View,
  fitView,
  layoutGraph,
  nodeRadius,
  placeLabels,
  toScreen,
  truncate,
  wheelFactor,
  zoomAt,
  zoomLimits,
} from '../graphCamera';

/** The proof constellation: the theorem, its strategy clusters, their steps and
 *  bank lemmas, on a pannable, zoomable canvas. Shared by both themes; `look`
 *  only changes how it is painted. */
interface ConstellationGraphProps {
  projectId: string;
  maps: ReturnType<typeof useCartography>;
  graph: { nodes?: any[]; links?: [string, string][]; clusters?: any[] };
  search: string;
  onSearchChange: (v: string) => void;
  selectedId: string | null;
  onSelect: (id: string | null) => void;
  look?: 'default' | 'eva';
}

/** Width the inspector drawer covers on the right while a node is selected. */
const INSPECTOR_W = 340;
const BUTTON_STEP = 1.35;

const LOOKS = {
  default: {
    font: '"Quicksand", sans-serif',
    theorem: 'Theorem',
    fallback: { text: '#ecebe4', bg: '#141413', surface: '#1c1c1a', accent: '#9dd3f5', bright: '#9dd3f5', mute: '#9a998f', ok: '#7bd88f', bad: '#ff6b5b', warn: '#f2c14e' },
    edge: 'rgba(140,140,130,0.34)',
    edgeDim: 'rgba(140,140,130,0.1)',
    plates: false,
    diamond: false,
    crosshair: false,
  },
  eva: {
    font: '"IBM Plex Sans", sans-serif',
    theorem: 'THEOREM',
    fallback: { text: '#f7ebd4', bg: '#050302', surface: '#0e0904', accent: '#ffb338', bright: '#ffd35c', mute: '#a67b46', ok: '#5cf2b4', bad: '#ff3b28', warn: '#ffb338' },
    edge: 'rgba(245, 158, 11, 0.34)',
    edgeDim: 'rgba(245, 158, 11, 0.08)',
    plates: true,
    diamond: true,
    crosshair: true,
  },
};

export function ConstellationGraph({
  projectId,
  maps,
  graph,
  search,
  onSearchChange,
  selectedId,
  onSelect,
  look = 'default',
}: ConstellationGraphProps) {
  const L = LOOKS[look];
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const barRef = useRef<HTMLDivElement | null>(null);

  const [hoverNode, setHoverNode] = useState<any>(null);
  const [tipPos, setTipPos] = useState({ x: 0, y: 0 });
  const [dragging, setDragging] = useState(false);
  const [zoomPct, setZoomPct] = useState(100);

  const viewRef = useRef<View>({ x: 0, y: 0, k: 1 });
  const fitKRef = useRef(1);
  // Until the user pans or zooms, the camera keeps refitting as the canvas
  // resizes and the graph grows.
  const autoFitRef = useRef(true);
  const projectRef = useRef('');
  const graphRef = useRef(graph);
  graphRef.current = graph;
  const aspectRef = useRef(0);
  const layoutRef = useRef<Layout>({ nodes: [], links: [], clusters: {}, ringR: 0 });
  const dragRef = useRef<{ x: number; y: number; vx: number; vy: number; moved: boolean } | null>(null);
  const sizeRef = useRef({ w: 800, h: 480 });
  const searchRef = useRef(search);
  const selectedIdRef = useRef(selectedId);
  const hoverNodeRef = useRef(hoverNode);
  searchRef.current = search;
  selectedIdRef.current = selectedId;
  hoverNodeRef.current = hoverNode;

  const scr = (n: any) => toScreen(viewRef.current, sizeRef.current, n.x, n.y);

  const matches = useCallback((n: any): boolean => {
    const q = searchRef.current.trim().toLowerCase();
    if (!q) return true;
    return (
      `${n.label || ''} ${n.tlabel || ''} ${n.text || ''} ${n.cluster || ''}`.toLowerCase().includes(q) ||
      (layoutRef.current.clusters[n.cluster]?.label || '').toLowerCase().includes(q)
    );
  }, []);

  /** Toolbar area, in canvas pixels; the graph and its labels keep clear of it. */
  const toolbarRect = (): Rect => {
    const bar = barRef.current;
    const wrap = wrapRef.current;
    if (!bar || !wrap) return { x: 0, y: 0, w: 0, h: 0 };
    const b = bar.getBoundingClientRect();
    const w = wrap.getBoundingClientRect();
    return { x: b.left - w.left - 6, y: b.top - w.top - 6, w: b.width + 12, h: b.height + 12 };
  };

  /** How much of the canvas a scrolling ancestor hides above and below. The
   *  canvas can be taller than the page area that shows it; fitting into the
   *  hidden part would put nodes below the fold. */
  const hiddenBy = () => {
    const wrap = wrapRef.current;
    if (!wrap) return { top: 0, bottom: 0 };
    const c = wrap.getBoundingClientRect();
    let top = 0;
    let bottom = 0;
    for (let p = wrap.parentElement; p; p = p.parentElement) {
      const o = getComputedStyle(p).overflowY;
      if (o !== 'auto' && o !== 'scroll' && o !== 'hidden') continue;
      const r = p.getBoundingClientRect();
      top = Math.max(top, r.top - c.top);
      bottom = Math.max(bottom, c.bottom - r.bottom);
    }
    if (c.height - top - bottom < 160) return { top: 0, bottom: 0 };
    return { top, bottom };
  };

  const insets = (): Insets => {
    const tb = toolbarRect();
    const hidden = hiddenBy();
    return {
      top: Math.max(tb.y + tb.h, hidden.top + 12),
      right: selectedIdRef.current ? INSPECTOR_W : 12,
      bottom: hidden.bottom + 12,
      left: 12,
    };
  };

  const draw = useCallback(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    const { w: W, h: H } = sizeRef.current;
    const v = viewRef.current;
    const dpr = window.devicePixelRatio || 1;
    const cs = getComputedStyle(document.documentElement);
    const css = (name: string, fb: string) => cs.getPropertyValue(name).trim() || fb;
    const F = L.fallback;
    const textCol = css('--text', F.text);
    const bgCol = css('--bg', F.bg);
    const surfaceCol = css('--surface', F.surface);
    const accentCol = css('--accent-text', F.accent);
    const brightCol = L.diamond ? css('--accent-bright', F.bright) : accentCol;
    const muteCol = css('--text-muted', F.mute);
    const okCol = css('--ok', F.ok);
    const badCol = css('--bad', F.bad);
    const warnCol = css('--warn', F.warn);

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

    const { nodes, links, clusters, ringR } = layoutRef.current;
    const selObj = selectedIdRef.current ? nodes.find((n) => n.id === selectedIdRef.current) : null;
    const focus = nodes.find(n => n.id === hoverNodeRef.current?.id) || selObj;
    const hit = new Set<any>();
    if (focus) {
      hit.add(focus);
      for (const [a, b, edge] of links) {
        if (a === focus || b === focus || (edge && [a.reference, b.reference].includes(focus.id))) {
          hit.add(a);
          hit.add(b);
          if (edge) for (const n of nodes) {
            if (n.id === a.reference || n.id === b.reference) hit.add(n);
          }
        }
      }
    }
    const q = searchRef.current.trim();

    const thm = nodes.find((n) => n.kind === 'theorem');
    if (L.crosshair && thm && ringR) {
      const p = scr(thm);
      ctx.save();
      ctx.strokeStyle = 'rgba(245, 158, 11, 0.14)';
      ctx.lineWidth = 1;
      ctx.setLineDash([4, 6]);
      ctx.beginPath();
      ctx.arc(p.x, p.y, ringR * v.k, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();
    }

    // Thin leaders identify the local steps discussed by a longer claim.
    // These use the proof color, never a relationship pattern or arrow.
    for (const claim of nodes) {
      if (!claim.reference) continue;
      const ref = nodes.find(n => n.id === claim.reference);
      if (!ref) continue;
      const from = scr(ref), to = scr(claim);
      const on = focus && hit.has(claim) && hit.has(ref);
      ctx.strokeStyle = on ? clusters[ref.cluster]?.color || brightCol : focus ? L.edgeDim : L.edge;
      ctx.lineWidth = on ? 1.5 : 0.8;
      ctx.beginPath();
      ctx.moveTo(from.x, from.y);
      ctx.lineTo(to.x, to.y);
      ctx.stroke();
    }
    for (const [a, b, edge] of links) {
      const on = focus && (a === focus || b === focus || (edge && hit.has(a) && hit.has(b)));
      const dim = q && !(matches(a) && matches(b));
      ctx.strokeStyle = on ? brightCol : dim ? L.edgeDim : L.edge;
      ctx.lineWidth = on ? 1.7 : 1;
      const pa = scr(a);
      const pb = scr(b);
      if (edge) {
        ctx.save();
        ctx.globalAlpha = dim || (focus && !on) ? 0.16 : on ? 1 : 0.83;
        const ink = edge.relation === 'contradicts' ? badCol : brightCol;
        ctx.strokeStyle = ctx.fillStyle = ink;
        ctx.lineWidth = weights[edge.confidence];
        ctx.lineCap = 'round';
        ctx.setLineDash(patterns[edge.relation]);
        const angle = Math.atan2(pb.y - pa.y, pb.x - pa.x);
        const length = Math.hypot(pb.x - pa.x, pb.y - pa.y);
        ctx.translate(pa.x, pa.y);
        ctx.rotate(angle);
        const tip = length - nodeRadius(b, v.k) - 3;
        const start = nodeRadius(a, v.k) + 3;
        const both = symmetric(edge.relation);
        const head = Math.min(10, (tip - start) / (both ? 3 : 2));
        const arrow = (x: number, direction: number) => {
          ctx.beginPath();
          ctx.moveTo(x, 0);
          ctx.lineTo(x - direction * head, -head * 0.55);
          ctx.lineTo(x - direction * head, head * 0.55);
          ctx.fill();
        };
        ctx.beginPath();
        if (a === b) {
          ctx.arc(0, -13, 11, 0.68 * Math.PI, 2.32 * Math.PI);
        } else {
          ctx.moveTo(start + (both ? head * 0.85 : 0), 0);
          ctx.lineTo(tip - head * 0.85, 0);
        }
        ctx.stroke();
        if (head > 0) {
          arrow(tip, 1);
          if (both) arrow(start, -1);
        }
        ctx.restore();
        if (a.kind === 'claim' && b.kind === 'claim' && a.row === b.row &&
            length > 52 && (!focus || on)) {
          const label = edge.relation;
          ctx.save();
          ctx.font = '600 10px ' + L.font;
          ctx.textAlign = 'center';
          ctx.textBaseline = 'bottom';
          ctx.fillStyle = ink;
          ctx.strokeStyle = bgCol;
          ctx.lineWidth = 3;
          ctx.globalAlpha = dim ? 0.2 : 1;
          const x = (pa.x + pb.x) / 2;
          ctx.strokeText(label, x, pa.y - 5);
          ctx.fillText(label, x, pa.y - 5);
          ctx.restore();
        }
        continue;
      }
      ctx.beginPath();
      ctx.moveTo(pa.x, pa.y);
      ctx.lineTo(pb.x, pb.y);
      ctx.stroke();
    }

    const hubs: { x: number; y: number; r: number; node: any }[] = [];
    for (const n of nodes) {
      const m = matches(n);
      const r = nodeRadius(n, v.k);
      const { x, y } = scr(n);
      if (n.kind === 'theorem' || n.kind === 'strategy') hubs.push({ x, y, r: r + 3, node: n });
      ctx.globalAlpha = q && !m ? 0.16 : focus && !hit.has(n) ? 0.3 : 1;
      ctx.fillStyle = n.kind === 'theorem' ? (L.diamond ? brightCol : textCol) : clusters[n.cluster]?.color || muteCol;
      ctx.beginPath();
      if (n.kind === 'claim') {
        ctx.fillStyle = brightCol;
        ctx.moveTo(x, y - r - 1);
        ctx.lineTo(x + r + 1, y);
        ctx.lineTo(x, y + r + 1);
        ctx.lineTo(x - r - 1, y);
        ctx.closePath();
      } else if (n.kind === 'bank') {
        ctx.rect(x - r, y - r, 2 * r, 2 * r);
      } else if (n.kind === 'theorem' && L.diamond) {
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
        ctx.lineWidth = 1.8;
        ctx.beginPath();
        ctx.arc(x, y, r + 3, 0, Math.PI * 2);
        ctx.stroke();
      }
      if (n === selObj || (q && m)) {
        ctx.strokeStyle = n === selObj ? brightCol : accentCol;
        ctx.lineWidth = n === selObj ? 2.3 : 1.5;
        ctx.beginPath();
        ctx.arc(x, y, r + 6, 0, Math.PI * 2);
        ctx.stroke();
      }
    }
    ctx.globalAlpha = 1;

    // Nametags: the theorem, the focused node and search hits first, then
    // strategies with a verdict, then the rest. Labels that find no room
    // shorten to the strategy id or are left out until you zoom in.
    const size = 12.5;
    const fontFor = (n: any) => `${n.kind === 'theorem' ? 700 : 600} ${size}px ${L.font}`;
    const measure = (n: any, text: string) => {
      ctx.font = fontFor(n);
      return ctx.measureText(text).width + (L.plates ? 16 : 8);
    };
    const pinned = (n: any) => n.kind === 'theorem' || n === focus;
    const rank = (n: any) =>
      pinned(n) ? 0 : q && matches(n) ? 1 : n.kind === 'strategy' && ringColor(n) ? 2 : n.kind === 'strategy' ? 3 : 4;
    const labelled = nodes.filter((n) => n.kind === 'theorem' || n.kind === 'strategy' || n === focus ||
      (n.kind === 'claim' && (hit.has(n) || (q && matches(n)) || v.k > fitKRef.current * 1.8)));
    labelled.sort((a, b) => rank(a) - rank(b));
    const reqs: LabelRequest[] = labelled.map((n) => {
      const { x, y } = scr(n);
      let texts: string[];
      if (n.kind === 'theorem') texts = [L.theorem];
      else if (n.kind === 'strategy') {
        const id = n.cluster || String(n.id).replace(/^S:/, '');
        texts = [`${id} · ${truncate(String(n.label || ''), 30)}`, id];
      } else texts = [truncate(String(n.label || n.id), 36)];
      return {
        node: n,
        ax: x,
        ay: y,
        r: nodeRadius(n, v.k) + 3,
        texts: texts.map((t) => ({ text: t, w: measure(n, t) })),
        h: size + (L.plates ? 9 : 6),
        pinned: pinned(n),
      };
    });
    const bounds = { x: 4, y: 4, w: W - 8 - (selObj ? INSPECTOR_W : 0), h: H - 8 };
    const placed = placeLabels(reqs, bounds, [toolbarRect()], hubs);

    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    for (const p of placed) {
      const n = p.req.node;
      const dim = (q && !matches(n)) || (focus && !hit.has(n));
      ctx.globalAlpha = dim ? 0.35 : 1;
      ctx.font = fontFor(n);
      if (L.plates) {
        ctx.fillStyle = surfaceCol;
        ctx.fillRect(p.x - p.w / 2, p.y - p.h / 2, p.w, p.h);
        ctx.strokeStyle = n.kind === 'theorem' ? brightCol : ringColor(n) || clusters[n.cluster]?.color || accentCol;
        ctx.lineWidth = n.kind === 'theorem' ? 1.5 : 1;
        ctx.strokeRect(p.x - p.w / 2, p.y - p.h / 2, p.w, p.h);
        ctx.fillStyle = n.kind === 'theorem' ? brightCol : textCol;
        ctx.fillText(p.text, p.x, p.y + 0.5);
      } else {
        ctx.lineWidth = 3.5;
        ctx.strokeStyle = bgCol;
        ctx.strokeText(p.text, p.x, p.y);
        ctx.fillStyle = textCol;
        ctx.fillText(p.text, p.x, p.y);
      }
    }
    ctx.globalAlpha = 1;
    setZoomPct(Math.round((v.k / fitKRef.current) * 100));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [matches, look]);

  const fit = useCallback(() => {
    const v = fitView(layoutRef.current.nodes, sizeRef.current, insets());
    viewRef.current = v;
    fitKRef.current = v.k;
    autoFitRef.current = true;
    draw();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [draw]);

  /** Lay the graph out for the canvas's current visible shape. */
  const relayout = () => {
    const ins = insets();
    const aspect = (sizeRef.current.w - ins.left - ins.right) / Math.max(1, sizeRef.current.h - ins.top - ins.bottom);
    aspectRef.current = aspect;
    layoutRef.current = layoutGraph(graphRef.current, aspect);
  };

  const zoomBy = (factor: number, ox?: number, oy?: number) => {
    const s = sizeRef.current;
    viewRef.current = zoomAt(viewRef.current, s, factor, ox ?? s.w / 2, oy ?? s.h / 2, zoomLimits(fitKRef.current));
    autoFitRef.current = false;
    draw();
  };

  // Layout whenever the graph changes. A new project, or a graph the user has
  // not moved yet, is fitted again.
  useEffect(() => {
    relayout();
    if (projectRef.current !== projectId) {
      projectRef.current = projectId;
      autoFitRef.current = true;
    }
    if (autoFitRef.current) fit();
    else {
      fitKRef.current = fitView(layoutRef.current.nodes, sizeRef.current, insets()).k;
      draw();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [graph, projectId, fit, draw]);

  useEffect(() => {
    draw();
  }, [search, selectedId, hoverNode, draw]);

  // Crisp HiDPI canvas that follows its container; refit while untouched.
  useEffect(() => {
    const wrap = wrapRef.current;
    const canvas = canvasRef.current;
    if (!wrap || !canvas) return;
    const resize = () => {
      const dpr = window.devicePixelRatio || 1;
      const w = wrap.clientWidth;
      const h = wrap.clientHeight;
      if (!w || !h) return;
      sizeRef.current = { w, h };
      canvas.width = w * dpr;
      canvas.height = h * dpr;
      if (autoFitRef.current) {
        const ins = insets();
        const aspect = (w - ins.left - ins.right) / Math.max(1, h - ins.top - ins.bottom);
        // Reshape the ring when the canvas changes shape noticeably.
        if (Math.abs(Math.log(aspect / (aspectRef.current || aspect))) > 0.2) relayout();
        fit();
      }
      else draw();
    };
    const ro = new ResizeObserver(resize);
    ro.observe(wrap);
    resize();
    return () => ro.disconnect();
  }, [draw, fit]);

  // React attaches wheel handlers as passive, so preventDefault there cannot
  // stop the page from scrolling under the graph. Listen natively instead.
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const rect = canvas.getBoundingClientRect();
      zoomBy(wheelFactor(e), e.clientX - rect.left, e.clientY - rect.top);
    };
    canvas.addEventListener('wheel', onWheel, { passive: false });
    return () => canvas.removeEventListener('wheel', onWheel);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [draw]);

  const hitTest = (px: number, py: number) => {
    let best: any = null;
    let bd = 14;
    for (const n of layoutRef.current.nodes) {
      const p = scr(n);
      const d = Math.hypot(p.x - px, p.y - py) - nodeRadius(n, viewRef.current.k);
      if (d < bd) {
        bd = d;
        best = n;
      }
    }
    if (best) return best;
    // A line is a larger target than the endpoint diamonds. Select the
    // subject so the inspector reads the relationship in its original order.
    let nearest = 6;
    for (const [a, b, edge] of layoutRef.current.links) {
      if (!edge) continue;
      const p = scr(a), q = scr(b);
      const dx = q.x - p.x, dy = q.y - p.y;
      const t = ((px - p.x) * dx + (py - p.y) * dy) / (dx * dx + dy * dy);
      if (!(t >= 0 && t <= 1)) continue;
      const d = Math.hypot(px - p.x - t * dx, py - p.y - t * dy);
      if (d < nearest) { best = a; nearest = d; }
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
      if (Math.hypot(e.clientX - d.x, e.clientY - d.y) > 4) {
        d.moved = true;
        autoFitRef.current = false;
      }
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

  const onSearchKey = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Escape') {
      onSearchChange('');
      e.currentTarget.blur();
      return;
    }
    if (e.key !== 'Enter') return;
    const n = layoutRef.current.nodes.find(matches);
    if (n) {
      const k = Math.max(viewRef.current.k, fitKRef.current * 2);
      viewRef.current = { k, x: -n.x, y: -n.y };
      autoFitRef.current = false;
      onSelect(n.id);
    }
  };

  // Keyboard zoom while the graph has focus: + / - / 0 (fit).
  const onKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if ((e.target as HTMLElement).tagName === 'INPUT') return;
    if (e.key === '+' || e.key === '=') zoomBy(BUTTON_STEP);
    else if (e.key === '-' || e.key === '_') zoomBy(1 / BUTTON_STEP);
    else if (e.key === '0') fit();
    else return;
    e.preventDefault();
  };

  return (
    <div ref={wrapRef} style={{ position: 'absolute', inset: 0 }} tabIndex={-1} onKeyDown={onKeyDown}>
      <canvas
        ref={canvasRef}
        tabIndex={0}
        aria-label="Proof map. Drag to pan, scroll or use + and - to zoom, 0 to fit."
        className={`${dragging ? 'grabbing' : ''}${hoverNode ? ' pointer' : ''}`}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerLeave={() => setHoverNode(null)}
      />

      <div className="map-bar" ref={barRef}>
        <input
          className="ov-search-pill"
          value={search}
          onChange={(e) => onSearchChange(e.currentTarget.value)}
          placeholder="Find node or strategy…"
          onKeyDown={onSearchKey}
        />
        <div className="map-zoom" role="group" aria-label="Zoom">
          <button type="button" className="btn-pill" onClick={() => zoomBy(1 / BUTTON_STEP)} title="Zoom out (-)" aria-label="Zoom out">
            −
          </button>
          <span className="map-zoom-pct mono" title="Zoom relative to the fitted view">
            {zoomPct}%
          </span>
          <button type="button" className="btn-pill" onClick={() => zoomBy(BUTTON_STEP)} title="Zoom in (+)" aria-label="Zoom in">
            +
          </button>
        </div>
        <button type="button" className="btn-pill" onClick={fit} title="Fit the whole map (0)">
          Fit
        </button>
        <Cartographer maps={maps} reset={() => { onSelect(null); setHoverNode(null); autoFitRef.current = true; }} />
      </div>

      {hoverNode && hoverNode.id !== selectedId ? (
        <div className="tip" style={{ left: `${tipPos.x}px`, top: `${tipPos.y}px` }}>
          <div className="tip-k">
            {hoverNode.kind}
            {hoverNode.cluster && hoverNode.kind !== 'theorem' ? ` · ${hoverNode.cluster}` : ''}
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

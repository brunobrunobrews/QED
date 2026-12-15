import type { Edge } from './cartography';
// Layout, camera and label placement for the proof constellation graph.
//
// Pure functions, no React: the constellation component (both themes) owns a
// canvas and calls these. World coordinates come from `layoutGraph`; the view
// maps them to screen pixels as `screen = (world + view.x|y) * view.k + size / 2`.

export interface View {
  x: number;
  y: number;
  k: number;
}

export interface Size {
  w: number;
  h: number;
}

/** Screen-space margins the graph must stay clear of (toolbar, inspector). */
export interface Insets {
  top: number;
  right: number;
  bottom: number;
  left: number;
}

export interface Rect {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface Layout {
  nodes: any[];
  links: [any, any, Edge?][];
  clusters: Record<string, any>;
  /** Radius of the ring the strategy clusters sit on. */
  ringR: number;
}

/** Deterministic force layout: strategy clusters on a ring around the theorem.
 *  The ring grows with the number of strategies so clusters do not overlap, and
 *  is stretched into an ellipse matching the canvas (width / height), so a wide,
 *  short canvas is filled instead of holding a small circle. */
export function layoutGraph(graph: { nodes?: any[]; links?: [string, string][]; advisory?: [string, string, Edge][]; clusters?: any[] }, aspect = 1): Layout {
  let seed = 7;
  const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
  const nodes = (graph?.nodes || []).filter(n => n.kind !== 'claim').map((n: any) => ({ ...n, vx: 0, vy: 0 }));
  const byId: Record<string, any> = {};
  nodes.forEach((n: any) => (byId[n.id] = n));
  const links: [any, any][] = (graph?.links || [])
    .map(([a, b]): [any, any] => [byId[a], byId[b]])
    .filter(([a, b]) => a && b);
  const clusters: Record<string, any> = {};
  const clist = graph?.clusters || [];
  const K = Math.max(1, clist.length);
  // ~240 world units of arc per cluster keeps neighbouring clusters and their labels apart.
  const ringR = K > 1 ? Math.max(250, (240 * K) / (2 * Math.PI)) : 0;
  const stretch = Math.sqrt(Math.max(0.5, Math.min(2.6, aspect)));
  clist.forEach((c: any, i: number) => {
    const a = -Math.PI / 2 + (2 * Math.PI * i) / K;
    clusters[c.id] = { ...c, i, ax: ringR * stretch * Math.cos(a), ay: (ringR / stretch) * Math.sin(a) };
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
  // A theorem-to-strategy link pulls the strategy to its own anchor's distance.
  const spoke = (n: any) => {
    const c = clusters[n.cluster];
    return c ? Math.max(160, Math.hypot(c.ax, c.ay) * 0.9) : 220;
  };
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
      const L = a.kind === 'theorem' ? spoke(b) : b.kind === 'theorem' ? spoke(a) : 28;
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
  // Free-text claims use the sides of the canvas. Keep a readable length
  // for patterned arrows without moving or obscuring the proof itself.
  const count = graph.advisory?.length || 0;
  const columns = count > 5 ? 2 : 1;
  const halfWidth = Math.max(90, ...nodes.map(n => Math.abs(n.x)));
  const height = Math.max(180, ...nodes.map(n => 2 * Math.abs(n.y)));
  const span = Math.max(140, height * 0.44);
  for (const claim of graph.nodes || []) {
    if (claim.kind !== 'claim') continue;
    const col = claim.row % columns;
    const rows = Math.ceil((count - col) / columns);
    const row = Math.floor(claim.row / columns);
    const left = col ? -halfWidth - span - 110 : halfWidth + 110;
    const node = { ...claim, r: 3.6, x: left + (claim.target ? span : 0),
      y: (row - (rows - 1) / 2) * Math.max(42, height / rows) };
    byId[node.id] = node;
    nodes.push(node);
  }
  const all: Layout['links'] = [...links];
  for (const [from, to, edge] of graph.advisory || []) {
    if (byId[from] && byId[to]) all.push([byId[from], byId[to], edge]);
  }
  return { nodes, links: all, clusters, ringR };
}

export const toScreen = (v: View, s: Size, x: number, y: number) => ({
  x: (x + v.x) * v.k + s.w / 2,
  y: (y + v.y) * v.k + s.h / 2,
});

/** Room kept around the outermost nodes for their nametags, in screen pixels. */
const LABEL_ROOM_X = 70;
const LABEL_ROOM_Y = 30;
const MAX_FIT_K = 1.6;

/** The view that shows every node inside the free part of the canvas. */
export function fitView(nodes: any[], size: Size, insets: Insets): View {
  if (!nodes.length) return { x: 0, y: 0, k: 1 };
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
  for (const n of nodes) {
    x0 = Math.min(x0, n.x);
    x1 = Math.max(x1, n.x);
    y0 = Math.min(y0, n.y);
    y1 = Math.max(y1, n.y);
  }
  const left = insets.left + LABEL_ROOM_X;
  const right = insets.right + LABEL_ROOM_X;
  const top = insets.top + LABEL_ROOM_Y;
  const bottom = insets.bottom + LABEL_ROOM_Y;
  const availW = Math.max(80, size.w - left - right);
  const availH = Math.max(80, size.h - top - bottom);
  const k = Math.min(MAX_FIT_K, availW / Math.max(1, x1 - x0), availH / Math.max(1, y1 - y0));
  const cx = left + availW / 2;
  const cy = top + availH / 2;
  return {
    k,
    x: (cx - size.w / 2) / k - (x0 + x1) / 2,
    y: (cy - size.h / 2) / k - (y0 + y1) / 2,
  };
}

/** How far the camera may zoom, relative to the fitted scale. Zooming out past
 *  "everything fits" only shrinks the graph into an unreadable speck. */
export function zoomLimits(fitK: number) {
  return { min: fitK * 0.7, max: Math.max(4, fitK * 6) };
}

/** Zoom by `factor`, keeping the world point under screen point (ox, oy) fixed. */
export function zoomAt(v: View, s: Size, factor: number, ox: number, oy: number, lim: { min: number; max: number }): View {
  const k = Math.max(lim.min, Math.min(lim.max, v.k * factor));
  const wx = (ox - s.w / 2) / v.k - v.x;
  const wy = (oy - s.h / 2) / v.k - v.y;
  return { k, x: (ox - s.w / 2) / k - wx, y: (oy - s.h / 2) / k - wy };
}

/** Wheel delta in pixels, whatever unit the device reports. Trackpad pinch
 *  arrives as a ctrl+wheel with small deltas, so it is amplified. */
export function wheelFactor(e: WheelEvent): number {
  const unit = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? 400 : 1;
  const dy = e.deltaY * unit * (e.ctrlKey ? 6 : 1);
  return Math.exp(-Math.max(-300, Math.min(300, dy)) * 0.0015);
}

/** On-screen radius of a node: grows with zoom, but never below a visible size. */
export function nodeRadius(n: any, k: number): number {
  return (n.r + 1) * Math.max(0.9, Math.min(1.8, k));
}

export interface LabelRequest {
  node: any;
  /** Node position on screen. */
  ax: number;
  ay: number;
  /** Node radius on screen. */
  r: number;
  /** Text candidates, longest first; the first that finds room is used. */
  texts: { text: string; w: number }[];
  h: number;
  /** Pinned labels (theorem, selection, hover) are always drawn. */
  pinned: boolean;
}

export interface PlacedLabel {
  req: LabelRequest;
  text: string;
  x: number; // centre
  y: number;
  w: number;
  h: number;
}

const overlaps = (a: Rect, b: Rect, pad: number) =>
  a.x < b.x + b.w + pad && b.x < a.x + a.w + pad && a.y < b.y + b.h + pad && b.y < a.y + a.h + pad;

/** Greedy nametag placement. Labels go next to their node (above, below, right,
 *  left), never on top of another label, a hub node or the reserved areas.
 *  A label that finds no room tries its shorter text and is otherwise dropped,
 *  so zooming out shows fewer names instead of a pile of overlapping ones.
 *  Requests are placed in the order given: put the important ones first. */
export function placeLabels(reqs: LabelRequest[], bounds: Rect, reserved: Rect[], hubs: { x: number; y: number; r: number; node: any }[]): PlacedLabel[] {
  const placed: PlacedLabel[] = [];
  const taken: Rect[] = [...reserved];
  const inBounds = (r: Rect) => r.x >= bounds.x && r.y >= bounds.y && r.x + r.w <= bounds.x + bounds.w && r.y + r.h <= bounds.y + bounds.h;
  for (const req of reqs) {
    let done: PlacedLabel | null = null;
    for (const t of req.texts) {
      const gap = req.r + 5;
      const cands = [
        [0, -(gap + req.h / 2)],
        [0, gap + req.h / 2],
        [gap + t.w / 2, 0],
        [-(gap + t.w / 2), 0],
      ];
      for (const [dx, dy] of cands) {
        const x = req.ax + dx;
        const y = req.ay + dy;
        const rect = { x: x - t.w / 2, y: y - req.h / 2, w: t.w, h: req.h };
        if (!inBounds(rect)) continue;
        if (taken.some((o) => overlaps(rect, o, 3))) continue;
        if (hubs.some((hb) => hb.node !== req.node && overlaps(rect, { x: hb.x - hb.r, y: hb.y - hb.r, w: 2 * hb.r, h: 2 * hb.r }, 2))) continue;
        done = { req, text: t.text, x, y, w: t.w, h: req.h };
        break;
      }
      if (done) break;
    }
    if (!done && req.pinned) {
      const t = req.texts[req.texts.length - 1];
      const x = Math.max(bounds.x + t.w / 2, Math.min(bounds.x + bounds.w - t.w / 2, req.ax));
      const y = Math.max(bounds.y + req.h / 2, req.ay - (req.r + 5 + req.h / 2));
      done = { req, text: t.text, x, y, w: t.w, h: req.h };
    }
    if (done) {
      placed.push(done);
      taken.push({ x: done.x - done.w / 2, y: done.y - done.h / 2, w: done.w, h: done.h });
    }
  }
  return placed;
}

export function truncate(s: string, n: number): string {
  return s.length > n ? s.slice(0, n - 1) + '…' : s;
}

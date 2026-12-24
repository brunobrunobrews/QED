import { useEffect, useMemo, useRef, useState } from 'react';
import * as k from '../anatomy/iso-kit.mjs';
import * as G from '../anatomy/lathe.mjs';
import { tubePieces, tubeSvg } from '../anatomy/tube.mjs';
import './organismCanvas.css';

export type OrganKey = 'all' | 'explorers' | 'synthesizer' | 'allocator' | 'referee' | 'immune' | 'backbone';
type PlayMode = 'live' | 'play';

export interface OrganismTrack {
  id: string;
  title: string;
  target: string;
  leverage?: string;
  bridge: string;
  bridge_status: string;
  bridge_note?: string;
  freeze_reason?: string;
  kill_condition: string;
  kill_reason?: string;
  phase: string;
  stall_count: number;
  open_questions: number;
}

export interface OrganismField {
  urgent: boolean;
  needs_curation: boolean;
  divergence: number;
  reads_since_synthesis: number;
  consumption_factor: number;
  pressure: number;
  threshold: number;
  stale_flags: number;
}

export interface OrganismCanvasProps {
  tracks: OrganismTrack[];
  immune: any;
  field: OrganismField | null;
  counts: { total: number; verified: number; proposed: number; refuted: number };
  runningWork: { id?: string; target?: string; data?: any }[];
  running: boolean;
  canProbe?: boolean;
  busy?: boolean;
  onProbe?: (targetId: string) => void;
}

interface SceneMeta {
  P: k.Projection;
  anchors: Record<string, [number, number]>;
  explorers: { id: string; rest: [number, number, number]; throng: [number, number, number] }[];
  refPts: [number, number][];
  wakeTargets: { id: string; danger: number; threshold: number; matchedIds: string[] }[];
  throngTrackId: string;
  antibodyPositions: Record<string, [number, number]>;
}

const S = (paths: any, style?: Record<string, any>) => k.solidSvg(paths, style);
const L = (d: string, style?: Record<string, any>) => k.lineSvg(d, style);

function yGlyph(cx: number, cy: number, r = 5.4, color = 'var(--bad)', angle = 0): string {
  const rad = (angle * Math.PI) / 180;
  const rot = (x: number, y: number): [number, number] => [
    +(cx + x * Math.cos(rad) - y * Math.sin(rad)).toFixed(1),
    +(cy + x * Math.sin(rad) + y * Math.cos(rad)).toFixed(1),
  ];
  const [x0, y0] = rot(0, r * 0.95);
  const [xm, ym] = rot(0, 0);
  const [xl, yl] = rot(-r * 0.78, -r * 0.85);
  const [xr, yr] = rot(r * 0.78, -r * 0.85);
  return `<g stroke="${color}" stroke-width="1.45" stroke-linecap="round" fill="none">
    <path d="M${x0},${y0} L${xm},${ym} L${xl},${yl} M${xm},${ym} L${xr},${yr}"/>
    <circle cx="${xl}" cy="${yl}" r="1.4" fill="${color}" stroke="none"/>
    <circle cx="${xr}" cy="${yr}" r="1.4" fill="${color}" stroke="none"/>
  </g>`;
}

const TRACK_SLOTS: [number, number][] = [
  [-84, -36],
  [36, 72],
  [84, -18],
  [-4, -84],
  [-74, 46],
  [76, 46],
  [-58, -74],
  [54, -72],
];

const ANTIBODY_SLOTS: [number, number, number][] = [
  [110, 88, 8],
  [-124, 96, 8],
  [-152, -70, 8],
  [144, 18, 8],
  [-16, 134, 8],
  [-142, 18, 8],
];

const ANTIBODY_COLORS = ['var(--bad)', 'var(--warn)', 'var(--anatomy-violet)', 'var(--anatomy-teal)'];

function buildOrganismSvg(
  tracks: OrganismTrack[],
  immune: any,
  verifiedCount: number,
): { svg: string; meta: SceneMeta } {
  const width = 640;
  const height = 445;
  const P = k.fitProjection(
    [
      [-172, -155, -8],
      [172, 155, 18],
      [-172, 155, 0],
      [172, -155, 0],
      [0, 0, 102],
    ],
    width,
    height,
    { pad: 22, azimuth: 44, elevation: 41 },
  );
  const at = (pt: [number, number, number]) => k.iso(pt, P);
  const items: { depth: number; html: string }[] = [];
  const add = (depth: number, html: string) => items.push({ depth, html });

  const anchors: Record<string, [number, number]> = {};
  const antibodyPositions: Record<string, [number, number]> = {};
  const assessments: any[] = Array.isArray(immune?.assessments) ? immune.assessments : [];
  const assessByTarget = new Map<string, any>(assessments.map((a) => [String(a.target), a]));
  const antibodies: any[] = Array.isArray(immune?.antibodies) ? immune.antibodies : [];

  // 1. OUTER CELL MEMBRANE RING
  add(
    -9500,
    `<g class="org-hit" data-organ="referee" data-select="membrane">${L(k.ring(0, 0, 134, 0.4, P, 84), { tone: 'mid', dashed: true })}</g>`,
  );

  // 2. VERIFIED BACKBONE (Subterranean radial network — Self-Tolerant Core)
  {
    const strands = Math.max(8, Math.min(20, 8 + Math.floor(verifiedCount / 18)));
    const web: string[] = [];
    for (let i = 0; i < strands; i++) {
      const a = (i * Math.PI * 2) / strands;
      const r1 = 22;
      const r2 = 66 + (i % 3) * 16;
      const r3 = 108 + (i % 2) * 14;
      const midA = a + (i % 2 === 0 ? 0.16 : -0.14);
      const p0 = at([Math.cos(a) * r1, Math.sin(a) * r1, 0.2]);
      const p1 = at([Math.cos(midA) * r2, Math.sin(midA) * r2, 0.2]);
      const p2 = at([Math.cos(a + 0.05) * r3, Math.sin(a + 0.05) * r3, 0.2]);
      web.push(
        `<path class="iso-line" data-tone="${i % 2 === 0 ? 'green' : 'faint'}" opacity="${i % 2 === 0 ? '0.44' : '0.34'}" d="M${p0[0]},${p0[1]} Q${p1[0]},${p1[1]} ${p2[0]},${p2[1]}"/>`,
      );
    }
    add(-9000, `<g class="org-hit" data-organ="backbone" data-select="backbone">${web.join('')}</g>`);

    const Fbase = G.frameOf([0, 0, 0], [0, 0, 1], [1, 0, 0], [0, 1, 0]);
    const knot = G.solidOf(
      [
        [0, 22],
        [4, 24, 1],
        [10, 18, 1],
        [14, 10],
      ],
      Fbase,
      P,
      { steps: 36 },
    );
    const ribs = G.ribsOf(Fbase, 2, 13, 23, 14, P, { r1: 11, fade: [0.1, 0.5] });
    anchors.backbone = at([0, 0, 8]);
    add(
      k.depthOf([0, 0, 6], P),
      `<g class="org-hit" data-organ="backbone" data-select="backbone">${S(knot, { tone: 'mid' })}${k.fadedSvg(ribs, { tone: 'green' })}</g>`,
    );
  }

  // 3. ORGAN 2 — UNIFIED FIELD SYNTHESIZER (Glowing vascular STATE.md D×C homeostasis ring)
  {
    const outerR = L(k.ring(0, 0, 46, 1.0, P, 64), { tone: 'blue', flow: true });
    const innerR = L(k.ring(0, 0, 35, 1.0, P, 52), { tone: 'hi' });
    const pulseR = `<path data-part="org-synth-pulse" class="iso-line" data-tone="blue" d="${k.ring(0, 0, 46, 1.2, P, 64)}" style="stroke-width:1.4;opacity:0.35"/>`;
    anchors.synthesizer = at([38, 22, 2]);
    add(-8200, `<g class="org-hit" data-organ="synthesizer" data-select="synthesizer">${outerR}${innerR}${pulseR}</g>`);
  }

  // 4. ORGAN 3 — ATTENTION ALLOCATOR (Central crown spire + APC ring)
  {
    const Fsp = G.frameOf([0, 0, 13], [0, 0, 1], [1, 0, 0], [0, 1, 0]);
    const stipe = G.solidOf(
      [
        [0, 5.5],
        [10, 3.6, 1],
        [46, 2.8, 1],
        [52, 3.2],
      ],
      Fsp,
      P,
      { steps: 24 },
    );
    const bell = G.solidOf(
      [
        [48, 3.2],
        [52, 12.5, 1],
        [62, 14.5, 1],
        [73, 8.5, 1],
        [79, 0.5],
      ],
      Fsp,
      P,
      { steps: 36 },
    );
    const bRibs = G.ribsOf(Fsp, 52, 76, 14, 12, P, { r1: 4, fade: [0.08, 0.5] });
    const allocPulse = `<path data-part="org-alloc-pulse" class="iso-line" data-tone="blue" stroke-dasharray="3 3" d="${k.ring(0, 0, 22, 74, P, 36)}" style="stroke-width:1.2;opacity:0"/>`;
    anchors.allocator = at([0, 0, 86]);
    add(
      k.depthOf([0, 0, 50], P) + 2,
      `<g class="org-hit" data-organ="allocator" data-select="allocator">${S(stipe, { tone: 'mid' })}${S(bell, { tone: 'hi', lit: true })}${k.fadedSvg(bRibs, { tone: 'mid' })}${allocPulse}</g>`,
    );
  }

  // 5. ORGAN 1 — LIVING TRACKS (Distinct 3D silhouettes per lifecycle phase)
  const shownTracks = tracks.slice(0, TRACK_SLOTS.length);
  const wakeTargets: SceneMeta['wakeTargets'] = [];
  let throngCenter3d: [number, number, number] = [84, -18, 56];
  let throngTrackId = '';

  shownTracks.forEach((t, idx) => {
    const [x, y] = TRACK_SLOTS[idx];
    const assess = assessByTarget.get(t.id);
    const isWake = Boolean(assess?.wake_ready || (assess && assess.danger >= assess.threshold && !assess.anergic));
    const matchedIds: string[] = [
      ...((assess?.matched_antibodies ?? []).map((m: any) => String(m.id))),
      ...((assess?.presentations ?? []).map((p: any) => String(p.antibody_id))),
    ];
    if (isWake) {
      wakeTargets.push({
        id: t.id,
        danger: Number(assess?.danger ?? 0),
        threshold: Number(assess?.threshold ?? 4),
        matchedIds: Array.from(new Set(matchedIds)),
      });
    }

    const F = G.frameOf([x, y, 0], [0, 0, 1], [1, 0, 0], [0, 1, 0]);
    if (t.phase === 'deepen') {
      const stipe = G.solidOf(
        [
          [0, 7.5],
          [10, 5.2, 1],
          [34, 4.4, 1],
          [40, 5.2],
        ],
        F,
        P,
        { steps: 24 },
      );
      const cap = G.solidOf(
        [
          [37, 5.2],
          [39, 17, 1],
          [43, 27, 1],
          [51, 24, 1],
          [58, 12, 1],
          [61, 1.5],
        ],
        F,
        P,
        { steps: 44 },
      );
      const gills = G.ribsOf(F, 41, 59, 26, 16, P, { r1: 4, fade: [0.06, 0.55] });
      const rootTube = tubePieces(
        [
          [x * 0.25, y * 0.25, 3],
          [x * 0.62, y * 0.62, 10],
          [x, y, 4],
        ],
        2.3,
        P,
        { steps: 14 },
      );
      const scr = at([x, y, 52]);
      anchors[t.id] = scr;
      if (!throngTrackId) {
        throngTrackId = t.id;
        throngCenter3d = [x, y, 60];
      }
      const dRing = isWake
        ? `<path data-part="org-danger-ring" data-organ="immune" class="iso-line" data-tone="amber" stroke-dasharray="4 3" d="${k.ring(x, y, 31, 47, P, 48)}" style="stroke-width:1.4;opacity:0.75"/>`
        : '';
      add(
        k.depthOf([x, y, 28], P) + 6,
        `<g class="org-hit" data-organ="explorers" data-select="${t.id}">
          ${rootTube.map((p) => tubeSvg(p, { tone: 'lo' })).join('')}
          ${S(stipe, { tone: 'mid' })}${S(cap, { tone: 'hi', lit: true })}
          ${k.fadedSvg(gills, { tone: 'green' })}
          <text class="org-badge-tag" x="${scr[0]}" y="${scr[1] + 2}" text-anchor="middle" fill="var(--ok)">${t.id}</text>
        </g>${dRing}`,
      );
    } else if (t.phase === 'frozen') {
      const block = k.extrude(k.roundedPlan({ x: x - 14, y: y - 10, w: 28, d: 20, r: 6 }), 0, 12, P);
      const scr = at([x, y, 16]);
      anchors[t.id] = scr;
      add(
        k.depthOf([x, y, 6], P) + 4,
        `<g class="org-hit" data-organ="explorers" data-select="${t.id}">
          ${S(block, { tone: 'lo' })}
          <text class="org-badge-tag" x="${scr[0]}" y="${scr[1] + 2}" text-anchor="middle" fill="var(--bad)">${t.id}</text>
        </g>
        <g data-organ="immune">${yGlyph(scr[0] + 15, scr[1] - 11, 5.4, 'var(--bad)', -22)}</g>`,
      );
    } else if (t.phase === 'retired') {
      const pebble = G.sphereOf([x, y, 7], 9.5, P, { steps: 24 });
      const scr = at([x, y, 10]);
      anchors[t.id] = scr;
      add(
        k.depthOf([x, y, 6], P) + 4,
        `<g class="org-hit" data-organ="explorers" data-select="${t.id}">
          ${S(pebble, { tone: 'lo' })}
          <text class="org-badge-tag" x="${scr[0]}" y="${scr[1] + 3}" text-anchor="middle" fill="var(--text-muted)">${t.id}</text>
        </g>
        <g data-organ="immune">${yGlyph(scr[0] + 13, scr[1] - 8, 4.8, 'var(--warn)', 25)}</g>`,
      );
    } else {
      const useDome = idx % 2 === 0;
      const rootTube = tubePieces(
        [
          [x * 0.28, y * 0.28, 2.5],
          [x * 0.64, y * 0.64, 9],
          [x, y, 3.5],
        ],
        2.0,
        P,
        { steps: 14 },
      );
      if (useDome) {
        const stipe = G.solidOf(
          [
            [0, 5.2],
            [26, 3.6, 1],
            [32, 4.2],
          ],
          F,
          P,
          { steps: 22 },
        );
        const dome = G.solidOf(
          [
            [29, 4.2],
            [33, 15, 1],
            [42, 16, 1],
            [52, 9.5, 1],
            [57, 0.8],
          ],
          F,
          P,
          { steps: 32 },
        );
        const ribs = G.ribsOf(F, 33, 55, 15.5, 12, P, { r1: 3, fade: [0.08, 0.5] });
        const scr = at([x, y, 47]);
        anchors[t.id] = scr;
        throngTrackId = t.id;
        throngCenter3d = [x, y, 54];
        const halo = L(k.ring(x, y, 25, 39, P, 40), { tone: 'blue', dashed: true });
        const dRing = isWake
          ? `<path data-part="org-danger-ring" data-organ="immune" class="iso-line" data-tone="amber" stroke-dasharray="4 3" d="${k.ring(x, y, 29, 42, P, 40)}" style="stroke-width:1.25;opacity:0.65"/>`
          : '';
        add(
          k.depthOf([x, y, 26], P) + 6,
          `<g class="org-hit" data-organ="explorers" data-select="${t.id}">
            ${rootTube.map((p) => tubeSvg(p, { tone: 'lo' })).join('')}
            ${S(stipe, { tone: 'mid' })}${S(dome, { tone: 'hi', lit: true })}
            ${k.fadedSvg(ribs, { tone: 'blue' })}
            ${halo}
            <text class="org-badge-tag" x="${scr[0]}" y="${scr[1] + 2}" text-anchor="middle" fill="var(--accent-text)">${t.id}</text>
          </g>${dRing}`,
        );
      } else {
        const cup = G.solidOf(
          [
            [0, 5.2],
            [11, 3.8, 1],
            [22, 12, 1],
            [33, 18.5, 1],
            [36, 18.2],
          ],
          F,
          P,
          { steps: 34 },
        );
        const rim = L(k.ring(x, y, 16, 35.5, P, 36), { tone: 'blue' });
        const scr = at([x, y, 36]);
        anchors[t.id] = scr;
        if (!throngTrackId) {
          throngTrackId = t.id;
          throngCenter3d = [x, y, 46];
        }
        const dRing = isWake
          ? `<path data-part="org-danger-ring" data-organ="immune" class="iso-line" data-tone="amber" stroke-dasharray="4 3" d="${k.ring(x, y, 24, 36, P, 40)}" style="stroke-width:1.25;opacity:0.65"/>`
          : '';
        add(
          k.depthOf([x, y, 18], P) + 5,
          `<g class="org-hit" data-organ="explorers" data-select="${t.id}">
            ${rootTube.map((p) => tubeSvg(p, { tone: 'lo' })).join('')}
            ${S(cup, { tone: 'hi', lit: true })}${rim}
            <text class="org-badge-tag" x="${scr[0]}" y="${scr[1] + 4}" text-anchor="middle" fill="var(--accent-text)">${t.id}</text>
          </g>${dRing}`,
        );
      }
    }
  });

  // 6. ORGAN 5 — ADAPTIVE IMMUNE SYSTEM (Outer diamond Memory Antibody pods)
  antibodies.slice(0, ANTIBODY_SLOTS.length).forEach((ab, idx) => {
    const pos = ANTIBODY_SLOTS[idx];
    const col = ANTIBODY_COLORS[idx % ANTIBODY_COLORS.length];
    const scr = at(pos);
    anchors[ab.id] = scr;
    antibodyPositions[ab.id] = scr;
    const pod = S(k.cylinder(pos[0], pos[1], 8.2, 0, 12, P, 4, 0.6), { tone: 'hi' });
    add(
      k.depthOf(pos, P) + 4,
      `<g class="org-hit" data-organ="immune" data-select="${ab.id}">
        ${pod}${yGlyph(scr[0], scr[1] - 14, 5.2, col)}
        <text class="org-badge-tag" x="${scr[0]}" y="${scr[1] + 15}" text-anchor="middle" fill="${col}">${ab.id}</text>
      </g>`,
    );
  });

  // 7. ORGAN 4 — BLIND REFEREE MEMBRANE (Outer hovering hexagonal prisms)
  const refPts: [number, number, number][] = [
    [132, -108, 66],
    [-136, -12, 66],
  ];
  anchors.referee = at(refPts[0]);
  refPts.forEach((pt, i) => {
    const scr = at(pt);
    const prism = S(k.cylinder(pt[0], pt[1], 9.5, pt[2] - 8, 16, P, 6, 0.7), { tone: 'hi', lit: true });
    add(
      k.depthOf(pt, P) + 20,
      `<g class="org-hit" data-organ="referee" data-select="referee">
        ${prism}
        <text class="org-badge-tag" x="${scr[0]}" y="${scr[1] - 14}" text-anchor="middle" fill="var(--text-secondary)">REF ${i + 1}</text>
      </g>`,
    );
  });

  // 8. MOBILE EXPLORER CELLS
  const [tx, ty, tz] = throngCenter3d;
  const explorers = [
    { id: 'e1', rest: [46, -64, 34] as [number, number, number], throng: [tx - 12, ty - 14, tz + 8] as [number, number, number] },
    { id: 'e2', rest: [-46, 36, 28] as [number, number, number], throng: [tx + 18, ty + 14, tz + 4] as [number, number, number] },
    { id: 'e3', rest: [18, -32, 40] as [number, number, number], throng: [tx, ty + 22, tz - 2] as [number, number, number] },
  ];
  add(
    4500,
    explorers
      .map(
        (e) =>
          `<g data-organ="explorers" data-part="org-exp-${e.id}" transform="${k.translateAlong(P, e.rest)}">${S(G.sphereOf([0, 0, 0], 4.0, P, { steps: 18 }), { tone: 'hi', lit: true })}</g>`,
      )
      .join(''),
  );

  items.sort((a, b) => a.depth - b.depth);
  const svg = k.figureSvg({
    width,
    height,
    label: '3D Isometric Fungal Fairy-Ring visualization of QED 5-Organ Hybrid Architecture',
    body: [
      items.map((x) => x.html).join(''),
      '<g data-part="org-synapses" data-organ="explorers"></g>',
      '<g data-part="org-arcs" data-organ="immune"></g>',
      '<g data-part="org-apc-beam" data-organ="allocator"></g>',
      '<g data-part="org-verify-drop" data-organ="referee"></g>',
    ],
  });

  return {
    svg,
    meta: {
      P,
      anchors,
      explorers,
      refPts: refPts.map((pt) => at(pt)),
      wakeTargets,
      throngTrackId: throngTrackId || shownTracks[0]?.id || 'T1',
      antibodyPositions,
    },
  };
}

export function OrganismCanvas({
  tracks,
  immune,
  field,
  counts,
  runningWork,
  running,
  canProbe = false,
  busy = false,
  onProbe,
}: OrganismCanvasProps) {
  const [focus, setFocus] = useState<OrganKey>('all');
  const [playMode, setPlayMode] = useState<PlayMode>('live');
  const [selectedId, setSelectedId] = useState<string>('');
  const plateRef = useRef<HTMLDivElement | null>(null);

  const antibodies: any[] = Array.isArray(immune?.antibodies) ? immune.antibodies : [];
  const assessments: any[] = Array.isArray(immune?.assessments) ? immune.assessments : [];
  const assessByTarget = useMemo(() => new Map<string, any>(assessments.map((a) => [String(a.target), a])), [assessments]);
  const trackById = useMemo(() => new Map<string, OrganismTrack>(tracks.map((t) => [t.id, t])), [tracks]);
  const abById = useMemo(() => new Map<string, any>(antibodies.map((a) => [String(a.id), a])), [antibodies]);
  const activeTrackCount = useMemo(() => tracks.filter((t) => t.phase !== 'retired').length, [tracks]);

  const scene = useMemo(() => buildOrganismSvg(tracks, immune, counts.verified), [tracks, immune, counts.verified]);

  const activeExplorersCount = useMemo(
    () =>
      runningWork.filter(
        (w) => !['strategist', 'synthesizer', 'teacher', 'immune', 'methodologist'].includes(String(w.target ?? '')),
      ).length,
    [runningWork],
  );

  const liveHasWake = scene.meta.wakeTargets.length > 0;
  const topWake = scene.meta.wakeTargets[0];

  // Motion & visual overlay flags driven cleanly by Live vs Play organ toggle
  const showThrong =
    playMode === 'play'
      ? focus === 'explorers' || focus === 'all'
      : activeExplorersCount >= 2;
  const pulseSynth =
    playMode === 'play'
      ? focus === 'synthesizer'
      : Boolean(field?.urgent || field?.needs_curation);
  const showApc = playMode === 'play' && focus === 'allocator';
  const showVerify = playMode === 'play' && focus === 'referee';
  const showImmune =
    playMode === 'play'
      ? focus === 'immune' || focus === 'all'
      : liveHasWake || focus === 'immune';

  // Render dynamic SVG overlay layers
  useEffect(() => {
    const svg = plateRef.current?.querySelector('svg');
    if (!svg) return;
    const synG = svg.querySelector('[data-part="org-synapses"]');
    const arcG = svg.querySelector('[data-part="org-arcs"]');
    const apcG = svg.querySelector('[data-part="org-apc-beam"]');
    const verG = svg.querySelector('[data-part="org-verify-drop"]');

    if (synG) {
      if (showThrong) {
        const pts = scene.meta.explorers.map((e) => k.iso(e.throng, scene.meta.P));
        synG.innerHTML = [
          [pts[0], pts[1]],
          [pts[1], pts[2]],
          [pts[2], pts[0]],
        ]
          .map(
            ([a, b]) =>
              `<line x1="${a[0]}" y1="${a[1]}" x2="${b[0]}" y2="${b[1]}" stroke="var(--accent-text)" stroke-width="1.35" class="org-arc-flow" opacity="0.88"/>`,
          )
          .join('');
      } else {
        synG.innerHTML = '';
      }
    }

    if (arcG) {
      if (showImmune) {
        const paths: string[] = [];
        for (const wt of scene.meta.wakeTargets) {
          const dst = scene.meta.anchors[wt.id];
          if (!dst) continue;
          const mids = wt.matchedIds.length > 0 ? wt.matchedIds : antibodies.slice(0, 1).map((a) => String(a.id));
          mids.forEach((aid, idx) => {
            const src = scene.meta.antibodyPositions[aid];
            if (!src) return;
            const mx = (src[0] + dst[0]) / 2;
            const my = Math.min(src[1], dst[1]) - (26 + idx * 14);
            const col = idx === 0 ? 'var(--warn)' : 'var(--anatomy-violet)';
            paths.push(
              `<path d="M${src[0]},${src[1] - 12} Q${mx},${my} ${dst[0]},${dst[1] - 8}" fill="none" stroke="${col}" stroke-width="1.55" class="org-arc-flow" opacity="0.9"/>`,
            );
          });
        }
        antibodies.forEach((ab, idx) => {
          const src = scene.meta.antibodyPositions[String(ab.id)];
          const dst = scene.meta.anchors[String(ab.source_ref || '').toUpperCase()];
          if (!src || !dst) return;
          const mx = (src[0] + dst[0]) / 2;
          const my = Math.min(src[1], dst[1]) - 20;
          const col = ANTIBODY_COLORS[idx % ANTIBODY_COLORS.length];
          paths.push(
            `<path d="M${src[0]},${src[1] - 12} Q${mx},${my} ${dst[0]},${dst[1] - 4}" fill="none" stroke="${col}" stroke-width="1.2" class="org-arc-flow" opacity="0.58"/>`,
          );
        });
        arcG.innerHTML = paths.join('');
      } else {
        arcG.innerHTML = '';
      }
    }

    if (apcG) {
      if (showApc && scene.meta.anchors.allocator) {
        const src = scene.meta.anchors.allocator;
        const targets = [
          ...antibodies.slice(0, 2).map((a) => ({ pt: scene.meta.antibodyPositions[String(a.id)], col: 'var(--warn)' })),
          ...(topWake ? [{ pt: scene.meta.anchors[topWake.id], col: 'var(--accent-text)' }] : []),
        ].filter((x) => x.pt);
        apcG.innerHTML = targets
          .map(
            ({ pt, col }) =>
              `<path d="M${src[0]},${src[1] - 4} Q${(src[0] + pt[0]) / 2},${Math.min(src[1], pt[1]) - 24} ${pt[0]},${pt[1] - 8}" fill="none" stroke="${col}" stroke-width="1.45" class="org-arc-flow" opacity="0.88"/>`,
          )
          .join('');
      } else {
        apcG.innerHTML = '';
      }
    }

    if (verG) {
      if (showVerify && scene.meta.refPts[0] && scene.meta.anchors.backbone) {
        const r = scene.meta.refPts[0];
        const b = scene.meta.anchors.backbone;
        verG.innerHTML = `<path d="M${r[0]},${r[1] + 8} Q${(r[0] + b[0]) / 2},${(r[1] + b[1]) / 2 - 28} ${b[0]},${b[1] - 4}" fill="none" stroke="var(--ok)" stroke-width="1.9" class="org-arc-flow" opacity="0.92"/>`;
      } else {
        verG.innerHTML = '';
      }
    }
  }, [scene, showThrong, showImmune, showApc, showVerify, antibodies, topWake]);

  // Smooth calm animation loop (honors prefers-reduced-motion)
  useEffect(() => {
    const svg = plateRef.current?.querySelector('svg');
    if (!svg) return;
    const still = window.matchMedia('(prefers-reduced-motion: reduce)');
    const synthPulse = svg.querySelector('[data-part="org-synth-pulse"]') as SVGElement | null;
    const allocPulse = svg.querySelector('[data-part="org-alloc-pulse"]') as SVGElement | null;
    const dangerRings = Array.from(svg.querySelectorAll('[data-part="org-danger-ring"]')) as SVGElement[];
    const expEls = scene.meta.explorers
      .map((e) => ({ ...e, el: svg.querySelector(`[data-part="org-exp-${e.id}"]`) as SVGGElement | null }))
      .filter((e) => e.el);

    let raf = 0;
    let last = 0;
    let clock = 0;
    let expT = showThrong ? 1 : 0;

    const tick = (now: number) => {
      const dt = last ? Math.min((now - last) / 1000, 0.05) : 0.016;
      last = now;
      const calm = still.matches;
      clock += dt * (pulseSynth ? 2.5 : running ? 1.5 : 1.0);
      const wantExp = showThrong ? 1 : 0;
      expT = calm ? wantExp : expT + (wantExp - expT) * (1 - Math.exp(-dt / 0.3));

      expEls.forEach((e, idx) => {
        const ang = clock * 1.35 + idx * 2.1;
        const amp = calm ? 0 : showThrong ? 3.2 : 2.1;
        const pt: [number, number, number] = [
          e.rest[0] + (e.throng[0] - e.rest[0]) * expT + Math.cos(ang) * amp,
          e.rest[1] + (e.throng[1] - e.rest[1]) * expT + Math.sin(ang) * amp,
          e.rest[2] + (e.throng[2] - e.rest[2]) * expT,
        ];
        e.el!.setAttribute('transform', k.translateAlong(scene.meta.P, pt));
      });

      if (synthPulse) {
        const op = pulseSynth ? (calm ? 0.92 : 0.45 + 0.5 * Math.abs(Math.sin(clock * 2.4))) : 0.28;
        synthPulse.style.opacity = op.toFixed(2);
        synthPulse.style.strokeWidth = pulseSynth ? '2.5px' : '1.15px';
      }

      if (allocPulse) {
        const op = showApc ? (calm ? 0.9 : 0.35 + 0.55 * Math.abs(Math.sin(clock * 2.2))) : 0;
        allocPulse.style.opacity = op.toFixed(2);
      }

      dangerRings.forEach((ring) => {
        const op = showImmune ? (calm ? 0.95 : 0.42 + 0.52 * Math.abs(Math.sin(clock * 2.8))) : 0.45;
        ring.style.opacity = op.toFixed(2);
        ring.setAttribute('stroke-width', showImmune ? '1.9' : '1.15');
      });

      raf = requestAnimationFrame(tick);
    };

    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [scene, showThrong, showImmune, pulseSynth, showApc, running]);

  const handleSvgClick = (e: React.MouseEvent<HTMLDivElement>) => {
    const hit = (e.target as HTMLElement | null)?.closest?.('[data-select]') as HTMLElement | null;
    if (!hit) return;
    const key = hit.dataset.select || '';
    if (!key) return;
    if (trackById.has(key)) {
      const tr = trackById.get(key)!;
      setSelectedId(key);
      setFocus(tr.phase === 'frozen' ? 'immune' : 'explorers');
      return;
    }
    if (abById.has(key)) {
      setSelectedId(key);
      setFocus('immune');
      return;
    }
    if (key === 'membrane') {
      setSelectedId('membrane');
      setFocus('referee');
      return;
    }
    if (key === 'backbone') {
      setSelectedId('backbone');
      setFocus('backbone');
      return;
    }
    setSelectedId('');
    if (['explorers', 'synthesizer', 'allocator', 'referee', 'immune'].includes(key)) {
      setFocus(key as OrganKey);
    }
  };

  const organs: {
    key: Exclude<OrganKey, 'all' | 'backbone'>;
    label: string;
    status: string;
    now: string;
    nowCls?: string;
    what: string;
    rules: string[];
  }[] = useMemo(
    () => [
      {
        key: 'explorers',
        label: '1. Explorers & Throngs',
        status: activeExplorersCount > 0 ? `${activeExplorersCount} active · ${activeTrackCount} tracks` : `${activeTrackCount} active tracks`,
        now:
          playMode === 'play'
            ? `Demo — Quorum-Sensing Throng: 3 Explorers swarm hot locus ${scene.meta.throngTrackId} (k=3 → crowding divisor 1+k²=10) with direct ask/reply synapses.`
            : activeExplorersCount > 0
              ? `${activeExplorersCount} Explorer${activeExplorersCount === 1 ? '' : 's'} actively investigating across ${activeTrackCount} live track${activeTrackCount === 1 ? '' : 's'}.`
              : `${activeTrackCount} active track${activeTrackCount === 1 ? '' : 's'} mapped (${counts.proposed} open proposals). Track shapes show lifecycle: deepen umbrella, probe dome/cup, frozen block, retired pebble.`,
        what: 'Reasoning cells working in isolated scratch workspaces with Python/Monty checks, direct arXiv reading, and point-to-point discussion Threads.',
        rules: [
          'Every Track states Target + Leverage (why strictly easier than the theorem) + Bridge + Kill condition.',
          'Cold leads stay solo; hot loci (Thread replies, opsonizations, referrals) pull 2–3 cells weighted by pheromone/(1+k²).',
        ],
      },
      {
        key: 'synthesizer',
        label: '2. Field Synthesizer (D×C)',
        status: field
          ? `P=${field.pressure}/${field.threshold} · ${field.urgent ? 'urgent' : field.needs_curation ? 'refresh queued' : 'homeostasis'}`
          : 'STATE.md homeostasis',
        now:
          playMode === 'play'
            ? `Demo — D×C Homeostasis Wake: central vascular ring pulses as Field Divergence × STATE.md reads reaches threshold ${field?.threshold ?? 6}, compressing STATE.md and curating duplicate leads silently.`
            : field
              ? `Shared field pressure P=${field.pressure}/${field.threshold} (D=${field.divergence} × C=${field.consumption_factor}, ${field.reads_since_synthesis} reads since last synthesis).`
              : 'Central vascular ring keeps STATE.md, dependency edges, and the Question Queue synchronized with zero timer polling.',
        nowCls: field?.urgent || field?.needs_curation ? 'warn' : 'ok',
        what: 'A single tool-free metabolic organ that maintains the shared STATE.md field, curates duplicate or settled questions, maps claim dependencies, and connects adjacent work.',
        rules: [
          'Wakes only when Divergence (D) × Active Consumption (C) crosses threshold, or immediately on refutation.',
          'Audits track leverage to catch disguised-theorem routes and seeds chemokine Threads when cells hit adjacent obstructions.',
        ],
      },
      {
        key: 'allocator',
        label: '3. Attention Allocator',
        status: running ? 'Event-driven · APC ready' : 'Sleeping · 0 tok/min',
        now:
          playMode === 'play'
            ? `Demo — Antigen Presentation (APC): central crown spire projects recorded Memory Antibodies (${antibodies.map((a) => a.id).join(', ') || 'A1–A3'}) onto structurally matching tracks.`
            : `Central crown spire sleeps at 0 tokens between events, waking on checkpoints, refutations, human messages, or one-shot quiescence when all work finishes.`,
        what: 'Portfolio steward at the center of the colony. Promotes, refines, pivots, or retires Proof Tracks and matches Memory Antibodies across different terminology.',
        rules: [
          'Event-driven sleep with zero idle spin; wakes once if all work completes and the Question Queue empties.',
          'Steers through sensory tensions and leverage audits rather than rigid locks.',
        ],
      },
      {
        key: 'referee',
        label: '4. Blind Referees',
        status: `${counts.verified} verified · ${counts.proposed} open`,
        now:
          playMode === 'play'
            ? `Demo — Blind Verification: outer prism REF 1 grades a proof + Monty witness outside the dashed membrane (zero Board context) and crystallizes VERIFIED into the ${counts.verified}-lemma backbone.`
            : `${counts.verified} lemmas verified into the Self-Tolerant Backbone (${counts.refuted} refuted). Hovering outer prisms stay completely severed from the root network.`,
        nowCls: 'ok',
        what: 'Stateless independent verifiers hovering outside the dashed Cell Membrane — the ONLY organ allowed to mint verified lemmas into the Bank.',
        rules: [
          'Receives only the self-contained proof, verified dependencies, and Monty sandbox check witnesses.',
          'The dashed Cell Membrane also enforces per-worker scratch workspaces, circuit breakers, and quota brakes.',
        ],
      },
      {
        key: 'immune',
        label: `5. Immune (${antibodies.length ? `A1–A${antibodies.length}` : '0'})`,
        status: topWake
          ? `${topWake.id} danger ${topWake.danger}/${topWake.threshold}`
          : `${antibodies.length} memory antibod${antibodies.length === 1 ? 'y' : 'ies'}`,
        now:
          topWake
            ? `${playMode === 'play' ? 'Demo — Immune Probe' : 'Wake-ready now'}: ${scene.meta.wakeTargets.map((w) => `${w.id} (${w.danger}/${w.threshold})`).join(', ')} with Memory Antibodies ${topWake.matchedIds.join(', ') || 'armed'}. Probes whichever unproven link (bridge or target leverage) carries risk.`
            : `${antibodies.length} Memory Antibod${antibodies.length === 1 ? 'y' : 'ies'} recorded. Fresh probe tracks keep Immune Privilege until load or stalls accumulate.`,
        nowCls: topWake ? 'warn' : undefined,
        what: 'Stateful, Python/Monty-armed falsification organ inside the colony (no web search). Outer diamond pods store reusable counterexample families (Memory Antibodies).',
        rules: [
          'Dual-link rule: never wastes turns checking classical/verified bridges; attacks whichever link (bridge OR target leverage) is unproven.',
          'Bounded Stage 1 (routine) → max one Stage 2 (deep Affinity Maturation), with automatic apoptosis/anergy on exit.',
        ],
      },
    ],
    [activeExplorersCount, activeTrackCount, antibodies, counts, field, playMode, running, scene.meta, topWake],
  );

  const selectedTrack = selectedId ? trackById.get(selectedId) : undefined;
  const selectedAb = selectedId ? abById.get(selectedId) : undefined;
  const selectedAssess = selectedTrack ? assessByTarget.get(selectedTrack.id) : undefined;

  const blLabel = useMemo(() => {
    if (focus === 'all') return 'All 5 organs';
    if (focus === 'backbone') return `Spotlight · Backbone (${counts.verified})`;
    const found = organs.find((o) => o.key === focus);
    return `Spotlight · ${found ? found.label : focus}`;
  }, [focus, organs, counts.verified]);

  const brReadout = useMemo(() => {
    if (playMode === 'play') {
      if (focus === 'explorers') return `THRONG · ${scene.meta.throngTrackId} k=3 · weight/10`;
      if (focus === 'synthesizer') return `HOMEOSTASIS · P≥${field?.threshold ?? 6} → STATE.md`;
      if (focus === 'allocator') return 'ALLOCATOR · APC beam active';
      if (focus === 'referee') return `REFEREE · VERIFIED → ${counts.verified + 1}`;
      if (focus === 'immune' && topWake) return `IMMUNE · ${topWake.id} ${topWake.danger}/${topWake.threshold}`;
    }
    if (topWake) return `LIVE · ${topWake.id} danger ${topWake.danger}/${topWake.threshold}`;
    if (field?.urgent || field?.needs_curation) return `LIVE · STATE.md P=${field.pressure}/${field.threshold}`;
    return `LIVE · ${counts.verified} verified · ${activeTrackCount} tracks`;
  }, [playMode, focus, scene.meta.throngTrackId, field, counts.verified, topWake, activeTrackCount]);

  return (
    <div className="org-shell">
      <div className="org-header">
        <div>
          <div className="rm-kicker">5-Organ Living Colony</div>
          <h3>Organism Anatomy &amp; Live State</h3>
        </div>
        <span className="rm-pill accent">Click any organ row or 3D structure to spotlight</span>
      </div>

      <div className="org-grid">
        {/* Left: 3D Isometric FairyRing Plate with single Live / Play organ switch */}
        <div
          ref={plateRef}
          className="org-plate iso"
          data-focus={focus === 'all' ? undefined : focus}
          onClick={handleSvgClick}
        >
          <span className="org-corner tl">5-Organ FairyRing</span>
          <div className="org-mode-seg" role="group" aria-label="Organism playback mode">
            <button
              type="button"
              data-live="true"
              data-on={playMode === 'live' ? 'true' : 'false'}
              onClick={() => setPlayMode('live')}
            >
              <span className="org-live-dot" />
              Live
            </button>
            <button
              type="button"
              data-on={playMode === 'play' ? 'true' : 'false'}
              title="Preview how the selected organ animates in motion"
              onClick={() => {
                setPlayMode('play');
                if (focus === 'all') setFocus(topWake ? 'immune' : 'explorers');
              }}
            >
              ▶ Demo
            </button>
          </div>
          <span className="org-corner bl">{blLabel}</span>
          <span className="org-corner br">{brReadout}</span>
          <div dangerouslySetInnerHTML={{ __html: scene.svg }} />
        </div>

        {/* Right: Single 5-Organ Accordion Stack (zero duplicate buttons) */}
        <aside className="org-inspector">
          <div className="org-acc-head-bar">
            <div className="rm-kicker">5 Organs · Click to Spotlight</div>
            <button
              type="button"
              className={`rm-chip${focus === 'all' ? ' on' : ''}`}
              style={{ height: '1.55rem', fontSize: '0.7rem', padding: '0 0.58rem' }}
              onClick={() => {
                setFocus('all');
                setSelectedId('');
              }}
            >
              Show all
            </button>
          </div>

          <div className="org-acc-list">
            {organs.map((o) => {
              const open = focus === o.key;
              return (
                <div key={o.key} className="org-acc-item" data-organ={o.key} data-on={open ? 'true' : 'false'}>
                  <button
                    type="button"
                    className="org-acc-btn"
                    aria-expanded={open}
                    onClick={() => {
                      setSelectedId('');
                      setFocus(open ? 'all' : o.key);
                    }}
                  >
                    <span className="org-acc-title">{o.label}</span>
                    <span className="org-acc-status">{o.status}</span>
                  </button>
                  {open && (
                    <div className="org-acc-body">
                      <div className={`org-now-box${o.nowCls ? ` ${o.nowCls}` : ''}`}>{o.now}</div>
                      <p className="org-acc-desc">{o.what}</p>
                      <ul className="org-acc-rules">
                        {o.rules.map((r, i) => (
                          <li key={i}>{r}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              );
            })}
          </div>

          {/* Direct 3D structure inspection card (Track, Antibody, Membrane, or Backbone) */}
          {selectedTrack && (
            <div className="org-entity-card">
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '0.4rem', flexWrap: 'wrap' }}>
                <div>
                  <strong className="mono">{selectedTrack.id}</strong> · <strong>{selectedTrack.title}</strong>
                </div>
                <span className={`rm-pill ${selectedTrack.phase === 'frozen' ? 'bad' : selectedTrack.phase === 'deepen' ? 'ok' : 'accent'}`}>
                  {selectedTrack.phase === 'frozen'
                    ? selectedTrack.freeze_reason === 'target_refuted'
                      ? 'target refuted'
                      : 'bridge refuted'
                    : selectedTrack.phase}
                </span>
              </div>
              <div>
                <strong>Target:</strong> {selectedTrack.target}
              </div>
              <div>
                <strong>Leverage (why easier than theorem):</strong>{' '}
                {selectedTrack.leverage || <em style={{ color: 'var(--warn)' }}>Unspecified — verify target isn&apos;t the theorem in disguise</em>}
              </div>
              <div>
                <strong>Bridge ({selectedTrack.bridge?.trim() ? selectedTrack.bridge_status : 'none yet'}):</strong> {selectedTrack.bridge}
              </div>
              {selectedAssess && (
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '0.4rem', flexWrap: 'wrap', marginTop: '0.12rem' }}>
                  <span className={`rm-pill ${selectedAssess.danger >= selectedAssess.threshold ? 'warn' : ''}`}>
                    Danger {selectedAssess.danger}/{selectedAssess.threshold}
                    {selectedAssess.attack_surface === 'target_mechanism' ? ' · target attack' : ' · bridge+target'}
                  </span>
                  {canProbe && onProbe && (
                    <button
                      type="button"
                      className="rm-chip"
                      style={{ height: '1.52rem', fontSize: '0.7rem' }}
                      disabled={busy}
                      onClick={() => onProbe(selectedTrack.id)}
                    >
                      Probe now
                    </button>
                  )}
                </div>
              )}
            </div>
          )}

          {selectedAb && (
            <div className="org-entity-card">
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '0.4rem' }}>
                <strong className="mono">{selectedAb.id} · Memory Antibody</strong>
                {selectedAb.source_ref && <span className="rm-pill bad">from {selectedAb.source_ref}</span>}
              </div>
              <div>
                <strong>Epitope:</strong> {selectedAb.epitope}
              </div>
              {selectedAb.witness && (
                <div>
                  <strong>Witness:</strong> {selectedAb.witness}
                </div>
              )}
            </div>
          )}

          {selectedId === 'membrane' && (
            <div className="org-entity-card">
              <strong>Cell Membrane (Deterministic Physics Boundary)</strong>
              <div>
                Separates autonomous biological reasoning inside from stateless Blind Referees, per-worker scratch workspaces, failure circuit breakers, and weekly quota brakes outside.
              </div>
            </div>
          )}

          {selectedId === 'backbone' && (
            <div className="org-entity-card">
              <strong>Verified Lemma Backbone ({counts.verified} Lemmas)</strong>
              <div>
                Subterranean radial foundation built exclusively from Blind Referee VERIFIED verdicts. Protected by Immune Self-Tolerance unless an upstream dependency mutates.
              </div>
            </div>
          )}

          <div className="org-live-foot">
            Backbone: {counts.verified} verified · {counts.proposed} open · {activeTrackCount} active tracks · {antibodies.length} memory antibodies
          </div>
        </aside>
      </div>
    </div>
  );
}

// GUI-only Evangelion MAGI naming layer.
// Internal backend identifiers (strategist, strategist_1..5, strategy_judge)
// remain untouched; only visible UI strings are translated here.

export interface MagiUnitMeta {
  index: number;
  code: string;
  short: string;
  jp: string;
  aspect: string;
  lens: string;
  handle: string;
  color: string;
}

export const MAGI_UNITS: MagiUnitMeta[] = [
  {
    index: 1,
    code: 'MELCHIOR-1',
    short: 'MELCHIOR',
    jp: 'メルキオール・1',
    aspect: 'SCIENTIST',
    lens: 'Structural & Algebraic',
    handle: 'strategist_1',
    color: '#ff9d1c',
  },
  {
    index: 2,
    code: 'BALTHASAR-2',
    short: 'BALTHASAR',
    jp: 'バルタザール・2',
    aspect: 'MOTHER',
    lens: 'Analytic, Extremal & Combinatorial',
    handle: 'strategist_2',
    color: '#ffd152',
  },
  {
    index: 3,
    code: 'CASPER-3',
    short: 'CASPER',
    jp: 'カスパー・3',
    aspect: 'WOMAN',
    lens: 'Obstruction, Reduction & Duality',
    handle: 'strategist_3',
    color: '#ff6b2b',
  },
  {
    index: 4,
    code: 'MAGI-04',
    short: 'MAGI-04',
    jp: 'マギ・04',
    aspect: 'MATSUSHIRO',
    lens: 'Geometric & Topological',
    handle: 'strategist_4',
    color: '#5cf2b4',
  },
  {
    index: 5,
    code: 'MAGI-05',
    short: 'MAGI-05',
    jp: 'マギ・05',
    aspect: 'HAMBURG',
    lens: 'Computational & Constructive',
    handle: 'strategist_5',
    color: '#f59e0b',
  },
];

const FUSED_LENSES: Record<number, string[]> = {
  1: ['Unified (All Mathematical Lenses)'],
  2: [
    'Structural, Algebraic & Geometric',
    'Analytic, Constructive & Obstruction',
  ],
  3: [
    'Structural, Algebraic & Geometric',
    'Analytic, Extremal & Constructive',
    'Obstruction, Reduction & Duality',
  ],
  4: [
    'Structural & Algebraic',
    'Analytic, Extremal & Constructive',
    'Obstruction, Reduction & Duality',
    'Geometric & Topological',
  ],
  5: [
    'Structural & Algebraic',
    'Analytic, Extremal & Combinatorial',
    'Obstruction, Reduction & Duality',
    'Geometric & Topological',
    'Computational & Constructive',
  ],
};

export function getMagiUnits(count: number): MagiUnitMeta[] {
  const n = Math.max(1, Math.min(5, Math.round(count || 3)));
  const lenses = FUSED_LENSES[n] || FUSED_LENSES[3];
  if (n === 1) {
    return [
      {
        index: 1,
        code: 'MELCHIOR-1',
        short: 'MAGI-01',
        jp: 'メルキオール・1',
        aspect: 'CORE',
        lens: lenses[0],
        handle: 'strategist',
        color: '#ff9d1c',
      },
    ];
  }
  return MAGI_UNITS.slice(0, n).map((u, i) => ({
    ...u,
    lens: lenses[i] || u.lens,
  }));
}

export function magiUnitByIndex(idx: number): MagiUnitMeta {
  const i = Math.max(1, Math.min(5, Math.round(idx || 1))) - 1;
  return MAGI_UNITS[i];
}

/** Map internal role id / label to its Evangelion MAGI display name in the GUI. */
export function magiRoleLabel(roleId: string, fallback?: string, count?: number): string {
  const id = (roleId || '').toLowerCase().trim();
  if (id === 'strategist') {
    return count && count > 1 ? 'MAGI-01 (Core)' : 'MAGI-01';
  }
  const m = id.match(/^strategist_(\d)$/);
  if (m) {
    return magiUnitByIndex(Number(m[1])).code;
  }
  if (id === 'strategy_judge') return 'MAGI Arbiter';
  return magiDisplayText(fallback || roleId);
}

/** Replace "Strategist 1", "Strategist (Chair)", "@strategist_2", etc. in GUI display strings only. */
export function magiDisplayText(text: string): string {
  if (!text) return text;
  let out = text;
  out = out.replace(/Strategist\s*\(Chair\)/gi, 'MAGI-01 (Core)');
  out = out.replace(/\bChair\b/g, 'MAGI Core');
  out = out.replace(/\bStrategist\s*#?([1-5])\b/gi, (_, d) => magiUnitByIndex(Number(d)).code);
  out = out.replace(/@strategist_([1-5])\b/gi, (_, d) => `@${magiUnitByIndex(Number(d)).short.toLowerCase()}`);
  out = out.replace(/\bstrategist_([1-5])\b/gi, (_, d) => magiUnitByIndex(Number(d)).code);
  out = out.replace(/\bStrategy\s+judge\b/gi, 'MAGI Arbiter');
  out = out.replace(/\bStrategists\b/g, 'MAGI Units');
  out = out.replace(/\bstrategists\b/g, 'MAGI units');
  out = out.replace(/\bStrategist\b/g, 'MAGI');
  out = out.replace(/\bstrategist\b/g, 'MAGI');
  return out;
}

/** Check if a heartbeat call name belongs to a strategist or a specific strategist index (1..5). */
export function strategistIndexFromCall(callName: string): number | 'chair' | null {
  const c = (callName || '').toLowerCase();
  if (!c.includes('strategist') || c.includes('strategy_judge')) return null;
  const m = c.match(/strategist_(\d)/);
  if (m) return Number(m[1]);
  if (c.includes('chair') || c.startsWith('strategist_')) return 'chair';
  return 'chair';
}

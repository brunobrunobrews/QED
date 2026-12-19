export const weights = { low: 1.2, medium: 2.4, high: 4 };
export const patterns = {
  requires: [],
  sufficient: [10, 5],
  equivalent: [9, 4, 2, 4],
  generalizes: [15, 4, 4, 4],
  weakens: [4, 5],
  contradicts: [8, 4, 1, 4, 1, 4],
  alternative: [13, 7],
  suggests: [1, 5],
};
export type Edge = {
  from: string; to: string; why: string;
  confidence: keyof typeof weights;
  relation: keyof typeof patterns;
};
const assessments = ['strengthens', 'weakens', 'resolves', 'reformulates', 'incomparable', 'unclear'] as const;
type Change = {
  before: string; after: string; assessment: typeof assessments[number]; confidence: keyof typeof weights;
  obligation: string; remaining: string; reusable: string; implication: string; why: string;
};
type Repair = {
  route: string; attempt: number; revision: number; previous_attempt: number; previous_revision: number;
  changes: Change[];
};
export type RepairNote = { repair: Repair; change: Change; near: string[] };
export type Chart = { id: string; edges: Edge[]; test: string; repairs?: Repair[]; localChild?: boolean };

function comparisons(id: string, statement: any): Repair[] {
  if (!Array.isArray(statement?.repairs)) return [];
  return statement.repairs.flatMap((r: Repair) => {
    if (!r || 'plan-' + r.attempt !== id || !Array.isArray(r.changes) ||
        typeof r.route !== 'string' || !r.route || r.route !== statement.route ||
        ![r.attempt, r.revision, r.previous_attempt, r.previous_revision].every(n => Number.isInteger(n) && n > 0) ||
        r.previous_attempt > r.attempt || (r.previous_attempt === r.attempt && r.previous_revision >= r.revision)) return [];
    const changes = r.changes.filter(c => c && assessments.includes(c.assessment) && Object.hasOwn(weights, c.confidence) &&
      [c.before, c.after, c.obligation, c.remaining, c.reusable, c.implication, c.why]
        .every(s => typeof s === 'string' && s.trim()));
    return changes.length ? [{ ...r, changes }] : [];
  }).reverse();
}

export const symmetric = (relation: Edge['relation']) =>
  ['equivalent', 'alternative', 'contradicts'].includes(relation);

const verbs = {
  requires: 'requires', sufficient: 'is sufficient for', equivalent: 'is equivalent to',
  generalizes: 'generalizes', weakens: 'weakens', contradicts: 'contradicts',
  alternative: 'is an alternative to', suggests: 'suggests',
};
export const reading = (edge: Edge) => edge.from + ' ' + verbs[edge.relation] + ' ' + edge.to;

export function localCharts(bank: { local: string; entries: any[] }): Chart[] {
  const charts: Chart[] = [];
  for (const row of bank.entries) {
    if (row.kind !== 'dependencies' || !row.id.startsWith(bank.local + '/graph-')) continue;
    const id = row.id.slice(bank.local.length + '/graph-'.length);
    const repairs = comparisons(id, row.statement);
    const edges = Array.isArray(row.statement?.edges) ? row.statement.edges.filter((e: Edge) =>
      e && Object.hasOwn(weights, e.confidence) && Object.hasOwn(patterns, e.relation) &&
      [e.from, e.to, e.why].every(s => typeof s === 'string' && s.trim())) : [];
    if (edges.length || repairs.length) charts.push({ id, edges, repairs, test: row.statement.test,
      localChild: bank.local.startsWith('subproject-') });
  }
  return charts.sort((a, b) => Number(b.id.startsWith('plan-')) - Number(a.id.startsWith('plan-')) ||
    b.id.localeCompare(a.id, 'en', { numeric: true }));
}

/** One Cartographer link, resolved against the proof graph. `from` and `to`
 * name a proof node when the claim is exactly that node; `near` lists the
 * steps a longer claim is about. */
export type Note = { edge: Edge; from?: string; to?: string; near: string[] };

/** Only exact, local identifiers are proof nodes. A claim about a step, a range,
 * or a sibling's similarly numbered step stays a claim: it is listed as a note
 * and marks the step it is about, but is never drawn as that step. Only links
 * between two proof nodes are drawn on the map. */
export function overlay(graph: any, chart: Chart) {
  const nodes = graph.nodes.map((n: any) => ({ ...n, meta: [...(n.meta || [])] }));
  const byId = new Map<string, any>(nodes.map((n: any) => [n.id, n]));
  const attempt = /^plan-(\d+)$/.exec(chart.id)?.[1];
  const local = (step: string) => (attempt ? byId.get('a' + attempt + ':' + step) : undefined);
  // The exact node a claim names, if any.
  const exact = (text: string) => {
    const key = text.trim();
    if (/^ST\d+$/.test(key)) return byId.get('S:' + key);
    if (/^(STEP\d+[A-Z]*|GOAL)$/.test(key)) return local(key);
    return byId.get(key);
  };
  // The step a longer claim is about: a leading step of this attempt, or an
  // explicit "STn attempt n STEPm" whose route agrees with the saved proof.
  const about = (text: string) => {
    const key = text.trim();
    const lead = /^(STEP\d+[A-Z]*|GOAL)(?![\w-])/.exec(key);
    if (lead) return local(lead[1]);
    const m = /^(?:(Parent|Child) )?(ST\d+),? attempt (\d+)(?: revision (\d+))?,?\s*(STEP\d+[A-Z]*|GOAL)?\b/i.exec(key);
    if (!m || (m[1] && (m[1].toLowerCase() === 'child') !== chart.localChild)) return;
    const route = m[2].toUpperCase();
    const prefix = 'a' + m[3] + ':';
    const node = m[5] ? byId.get(prefix + m[5].toUpperCase()) : nodes.find((n: any) => n.id.startsWith(prefix));
    if (node?.cluster !== route || (m[4] && node.revision !== Number(m[4]))) return;
    return m[5] ? node : byId.get('S:' + route);
  };
  const advisory: [string, string, Edge][] = [];
  const notes: Note[] = chart.edges.map((edge) => {
    const a = exact(edge.from), b = exact(edge.to);
    const near = [...new Set([a || about(edge.from), b || about(edge.to)].filter(Boolean))];
    const label = (symmetric(edge.relation) ? '↔ ' : '→ ') + edge.relation + ' · ' + edge.confidence + ' confidence';
    for (const n of near) {
      n.meta.push(['Cartographer ' + label, reading(edge) + '\n\n' + edge.why]);
      n.notes = (n.notes || 0) + 1;
    }
    if (a && b) advisory.push([a.id, b.id, edge]);
    return { edge, from: a?.id, to: b?.id, near: near.map((n: any) => n.id) };
  });
  // Step IDs can be recycled. Only mark endpoints still visible at the compared revision.
  const repairNotes: RepairNote[] = (chart.repairs || []).flatMap(repair => {
    const visible = (a: number, r: number, step: string) => {
      const node = byId.get('a' + a + ':' + step);
      return node?.cluster === repair.route && node.revision === r ? node : undefined;
    };
    return repair.changes.map(change => {
      const near = [visible(repair.previous_attempt, repair.previous_revision, change.before),
        visible(repair.attempt, repair.revision, change.after)].filter(Boolean);
      for (const node of near) {
        node.meta.push(['Cartographer · repair assessment · ' + change.confidence + ' confidence',
          change.assessment + ' · ' + change.why + '\n\nStill required — ' + change.remaining]);
        node.notes = (node.notes || 0) + 1;
      }
      return { repair, change, near: near.map(n => n.id) };
    });
  });
  return { ...graph, nodes, advisory, notes, repairNotes };
}

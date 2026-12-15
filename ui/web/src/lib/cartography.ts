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
export type Chart = { id: string; edges: Edge[]; test: string; localChild?: boolean };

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
    const edges = Array.isArray(row.statement?.edges) && row.statement.edges.filter((e: Edge) =>
      e && Object.hasOwn(weights, e.confidence) && Object.hasOwn(patterns, e.relation) &&
      [e.from, e.to, e.why].every(s => typeof s === 'string' && s.trim()));
    if (edges?.length) charts.push({ id: row.id.split('/graph-')[1], edges, test: row.statement.test,
      localChild: bank.local.startsWith('subproject-') });
  }
  return charts.sort((a, b) => Number(b.id.startsWith('plan-')) - Number(a.id.startsWith('plan-')) ||
    b.id.localeCompare(a.id, 'en', { numeric: true }));
}

/** Only exact, local identifiers refer to proof nodes. A claim about a step,
 * a range, or a sibling's similarly numbered step remains a separate claim. */
export function overlay(graph: any, chart: Chart) {
  const nodes = graph.nodes.map((n: any) => ({ ...n, meta: [...(n.meta || [])] }));
  const byId = new Map<string, any>(nodes.map((n: any) => [n.id, n]));
  const attempt = /^plan-(\d+)$/.exec(chart.id)?.[1];
  // A reference inside a longer claim supplies provenance, never identity.
  // Require the named route and attempt to agree with the saved proof.
  const source = (key: string) => {
    const m = /^(?:(Parent|Child) )?(ST\d+),? attempt (\d+)(?: revision \d+)?,?\s*(STEP\d+)?\b/i.exec(key);
    if (!m || (m[1] && (m[1].toLowerCase() === 'child') !== chart.localChild)) return;
    const route = m[2].toUpperCase();
    const step = m[4]?.toUpperCase();
    const prefix = 'a' + m[3] + ':';
    const node = step ? byId.get(prefix + step) : nodes.find((n: any) => n.id.startsWith(prefix));
    if (node?.cluster !== route) return;
    return step ? node : byId.get('S:' + route);
  };
  const endpoint = (text: string, index: number, target: boolean) => {
    const key = text.trim();
    const step = /^STEP\d+$/.test(key) && attempt ? 'a' + attempt + ':' + key : key;
    const id = /^ST\d+$/.test(key) ? 'S:' + key : step;
    if (byId.has(id)) return byId.get(id);
    const claimId = JSON.stringify([chart.id, key]);
    if (!byId.has(claimId)) {
      const ref = source(key);
      const node = { id: claimId, label: key, kind: 'claim', cluster: '', status: 'advisory',
        reference: ref?.id,
        text: 'Cartographer · ' + chart.id, full: 'Cartographer · ' + chart.id, meta: [],
        row: index, target,
        steer: '@strategist Please review the Cartographer claim “' + key + '”. ' };
      byId.set(claimId, node);
      nodes.push(node);
    }
    return byId.get(claimId);
  };
  const advisory = chart.edges.map((edge, i) => {
    const a = endpoint(edge.from, i, false);
    const b = endpoint(edge.to, i, true);
    const label = edge.relation + ' · ' + edge.confidence + ' confidence';
    const evidence = reading(edge) + '\n\n' + edge.why;
    a.meta.push([(symmetric(edge.relation) ? '↔ ' : '→ ') + label, evidence]);
    if (a !== b) b.meta.push([(symmetric(edge.relation) ? '↔ ' : '← ') + label, evidence]);
    for (const ref of new Set([a.reference, b.reference])) {
      if (ref) byId.get(ref).meta.push(['Cartographer · ' + label, evidence]);
    }
    return [a.id, b.id, edge];
  });
  return { ...graph, nodes, advisory };
}

// node --test tests/cartography.test.mjs (Node 24)
import test from 'node:test';
import assert from 'node:assert/strict';
import { localCharts, overlay, patterns, weights, reading, symmetric } from '../src/lib/cartography.ts';
import { layoutGraph } from '../src/lib/graphCamera.ts';

const edge = { from: 'STEP8', to: 'ST1', relation: 'requires', confidence: 'high', why: 'Reduction' };
const graph = {
  nodes: [{ id: 'T', kind: 'theorem' }, { id: 'S:ST1', kind: 'strategy', cluster: 'ST1' },
    { id: 'a1:STEP8', kind: 'step', cluster: 'ST1' }, { id: 'a2:STEP8', kind: 'step', cluster: 'ST1' }],
  links: [['S:ST1', 'T']], clusters: [{ id: 'ST1' }],
};

test('local, valid maps only, sorted by attempt numerically', () => {
  const row = (key, e = edge) => ({ id: key, kind: 'dependencies', statement: { edges: [e] } });
  const charts = localCharts({ local: 'a', entries: [row('b/graph-plan-9'), row('a/graph-plan-2'),
    row('a/graph-plan-10'), row('a/graph-plan-3', { ...edge, relation: 'constructor' })] });
  assert.deepEqual(charts.map(c => c.id), ['plan-10', 'plan-2']);
});

test('match only scoped nodes and keep proof geometry and metadata intact', () => {
  const shown = overlay(graph, { id: 'plan-1', edges: [edge, { ...edge, from: 'Child STEP8' }] });
  assert.deepEqual(shown.advisory[0], ['a1:STEP8', 'S:ST1', edge]);
  assert.equal(shown.nodes.length, graph.nodes.length);
  assert.deepEqual(shown.notes[1].near, ['S:ST1']);
  assert.equal(shown.nodes[3].meta.length, 0);
  assert.equal(graph.nodes[2].meta, undefined);
  const layout = layoutGraph(shown);
  assert.equal(layout.links.length, 2);
  assert.equal(layout.links[1][2].why, 'Reduction');
  assert.ok(layout.nodes.every(n => Number.isFinite(n.x) && Number.isFinite(n.y)));
  const xy = n => [n.x, n.y];
  assert.deepEqual(layout.nodes.slice(0, 4).map(xy), layoutGraph(graph).nodes.map(xy));
});

test('the visual key has eight different patterns and increasing confidence weights', () => {
  assert.equal(new Set(Object.values(patterns).map(String)).size, 8);
  assert.ok(weights.low < weights.medium && weights.medium < weights.high);
});

test('preserve subject and object when reading a link from either endpoint', () => {
  for (const relation of ['weakens', 'generalizes', 'suggests', 'requires', 'sufficient']) {
    const link = { ...edge, relation };
    assert.equal(symmetric(relation), false);
    const shown = overlay(graph, { id: 'plan-1', edges: [link] });
    assert.ok(shown.nodes[1].meta[0][1].startsWith(reading(link)));
    assert.ok(shown.nodes[2].meta[0][1].startsWith(reading(link)));
    assert.match(reading(link), /^STEP8 .* ST1$/);
  }
  assert.deepEqual(Object.keys(patterns).filter(symmetric), ['equivalent', 'contradicts', 'alternative']);
});

test('connect a historical claim only to the referenced local route and attempt', () => {
  const from = 'Parent ST1 attempt 1, STEP8 witness';
  const to = 'Child ST1 attempt 2 STEP8';
  const chart = { id: 'plan-1', edges: [{ ...edge, from, to }], localChild: false };
  const parent = overlay(graph, chart);
  assert.deepEqual(parent.notes[0].near, ['a1:STEP8']);
  assert.deepEqual(parent.advisory, []);
  const child = overlay(graph, { ...chart, localChild: true });
  assert.deepEqual(child.notes[0].near, ['a2:STEP8']);
  assert.deepEqual(child.advisory, []);
});

test('repair-only maps preserve revision history without attaching earlier claims to reused step IDs', () => {
  const change = { before: 'STEP8', after: 'STEP9', assessment: 'reformulates', confidence: 'high',
    obligation: 'All choices', remaining: 'A selector', reusable: 'One choice', implication: 'Unknown', why: 'Same gap' };
  const current = { route: 'ST1', attempt: 1, revision: 3, previous_attempt: 1, previous_revision: 2,
    changes: [change, { ...change, assessment: 'proven' }] };
  const past = { ...current, revision: 2, previous_revision: 1 };
  const row = { id: 'a/graph-plan-1', kind: 'dependencies', statement: { route: 'ST1', repairs: [
    past, current, { ...current, attempt: 5 }, { ...current, route: 'ST2' }, null] } };
  const [chart] = localCharts({ local: 'a', entries: [row] });
  assert.equal(localCharts({ local: 'b', entries: [row] }).length, 0);
  const live = { ...graph, nodes: [...graph.nodes.map(n => ({ ...n, revision: 3 })),
    { id: 'a1:STEP9', revision: 3, cluster: 'ST1', kind: 'step', status: 'pending' }] };
  const evidence = overlay(live, { ...chart, edges: [{ ...edge, from: 'ST1 attempt 1 revision 2 STEP8' }] });
  assert.deepEqual(evidence.notes[0].near, ['S:ST1']);
  const shown = overlay(live, chart);
  assert.deepEqual(shown.repairNotes.map(n => n.near), [['a1:STEP9'], []]);
  assert.equal(shown.nodes.at(-1).status, 'pending');
  assert.equal(shown.nodes.at(-1).notes, 1);
  assert.equal(shown.nodes[2].meta.length, 0);
  assert.deepEqual(shown.advisory, []);
  assert.deepEqual(shown.links, graph.links);
});

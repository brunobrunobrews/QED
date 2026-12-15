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
  assert.equal(shown.nodes.at(-1).kind, 'claim');
  assert.equal(shown.nodes[3].meta.length, 0);
  assert.equal(graph.nodes[2].meta, undefined);
  const layout = layoutGraph(shown);
  assert.equal(layout.links.length, 3);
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
  const to = 'Child ST1 attempt 1 STEP8';
  const chart = { id: 'plan-1', edges: [{ ...edge, from, to }], localChild: false };
  const parent = overlay(graph, chart);
  assert.equal(parent.nodes.at(-2).reference, 'a1:STEP8');
  assert.equal(parent.nodes.at(-1).reference, undefined);
  const child = overlay(graph, { ...chart, localChild: true });
  assert.equal(child.nodes.at(-2).reference, undefined);
  assert.equal(child.nodes.at(-1).reference, 'a1:STEP8');
});

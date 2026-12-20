const assert = require('node:assert/strict');
const { graphElements, filteredGraph } = require('../web/app.js');
for (const count of [0, 1, 9, 96, 250, 500]) {
  const nodes = Array.from({ length: count }, (_, i) => ({
    id: String(i),
    title: 'Documento ' + i,
    space: i % 2 ? 'A' : 'B',
  }));
  const edges = [];
  for (let i = 4; i < count; i++)
    edges.push({ source: String(i % 4), target: String(i), type: 'hierarchy' });
  for (let i = 0; i < count; i++)
    if (count > 1) edges.push({ source: String(i), target: String((i + 1) % count), type: 'link' });
  if (count === 96)
    for (let i = 0; i < 46; i++)
      edges.push({ source: String(i), target: String((i + 7) % count), type: 'suggested' });
  const model = graphElements({ nodes, edges });
  assert.equal(model.nodes.length, count);
  assert.equal(model.links.length, edges.length);
  assert(model.nodes.every((n) => Number.isFinite(n.radius) && n.radius > 0));
  const types = new Set(['hierarchy', 'link']);
  const view = filteredGraph(model, { types, space: 'A' });
  assert(view.nodes.every((n) => n.space === 'A'));
  const ids = new Set(view.nodes.map((n) => n.id));
  assert(view.links.every((e) => types.has(e.type) && ids.has(e.source) && ids.has(e.target)));
  if (count) {
    const local = filteredGraph(model, { types, local: '0' });
    assert(local.nodes.some((n) => n.id === '0'));
    assert(local.links.every((e) => types.has(e.type)));
    const search = filteredGraph(model, { types, query: 'Documento 0' });
    assert.equal(search.nodes.length, 1);
  }
  // Force Graph mutates link objects; the canonical model must remain unaffected.
  if (view.links.length) {
    view.links[0].source = { id: view.links[0].source };
    assert(model.links.every((e) => typeof e.source === 'string'));
  }
  console.log(count + ' nodes / ' + edges.length + ' edges: model/filter PASS');
}
const { hierarchyIndex, branchIds, localIds, mergeScope } = require('../web/app.js');
const nodes = Array.from({ length: 12 }, (_, i) => ({
  id: String(i),
  title: 'Doc ' + String(i).padStart(2, '0'),
  space: 'A',
}));
const edges = [
  ...Array.from({ length: 7 }, (_, i) => ({
    source: '0',
    target: String(i + 1),
    type: 'hierarchy',
  })),
  ...Array.from({ length: 4 }, (_, i) => ({
    source: '1',
    target: String(i + 8),
    type: 'hierarchy',
  })),
  { source: '0', target: '7', type: 'link' },
];
const model = graphElements({ nodes, edges }),
  tree = hierarchyIndex(model),
  limits = new Map([['0', 3]]);
assert.deepEqual([...branchIds(tree, limits)].sort(), ['0', '1', '2', '3']);
assert.deepEqual(
  [...localIds(model, tree, limits, '0', 1, new Set(['hierarchy', 'link']))].sort(),
  ['0', '1', '2', '3'],
);
limits.set('0', 6);
assert.equal(branchIds(tree, limits).size, 7);
limits.set('1', 3);
assert.equal(branchIds(tree, limits).size, 10);
limits.set('0', 0);
assert.equal(branchIds(tree, limits).size, 1);
const cyclic = hierarchyIndex(
  graphElements({
    nodes: nodes.slice(0, 2),
    edges: [
      { source: '0', target: '1', type: 'hierarchy' },
      { source: '1', target: '0', type: 'hierarchy' },
    ],
  }),
);
assert.equal(cyclic.roots.length, 1);
console.log('Three-child batching, hierarchy expansion, collapse and cycle guard PASS');
{
  const {
    parseDepth,
    fullLimits,
    hierarchyIndex,
    graphElements,
    localIds,
  } = require('../web/app.js');
  for (const d of ['1', '2', '4', '100', 'all']) assert.equal(parseDepth(d), d);
  for (const d of [null, '0', '101', 'banana', '-1']) assert.equal(parseDepth(d), '1');
  const fixture = {
    nodes: Array.from({ length: 8 }, (_, i) => ({
      id: String(i),
      title: 'Node ' + i,
      space: 'Test',
    })),
    edges: Array.from({ length: 7 }, (_, i) => ({
      source: '0',
      target: String(i + 1),
      type: 'hierarchy',
    })),
  };
  const model = graphElements(fixture),
    tree = hierarchyIndex(model),
    types = new Set(['hierarchy']);
  assert.equal(localIds(model, tree, new Map([['0', 3]]), '0', 100, types).size, 4);
  assert.equal(localIds(model, tree, fullLimits(tree), '0', 100, types).size, 8);
  console.log('Depth parsing and full vs progressive expansion PASS');
}

// Expanding a branch adds direct children and deduplicates existing edges.
{
  const base = {
    center: '0',
    nodes: [{ id: '0' }, { id: '1' }],
    edges: [{ source: '0', target: '1', type: 'hierarchy' }],
  };
  const branch = {
    center: '1',
    nodes: [{ id: '0' }, { id: '1' }, { id: '2' }, { id: '3' }],
    edges: [
      { source: '0', target: '1', type: 'hierarchy' },
      { source: '1', target: '2', type: 'hierarchy' },
      { source: '2', target: '3', type: 'hierarchy' },
    ],
  };
  const merged = mergeScope(base, new Map([['1', branch]]));
  assert.deepEqual(
    merged.nodes.map((node) => node.id),
    ['0', '1', '2'],
  );
  assert.equal(merged.edges.length, 2);
  assert.equal(base.nodes.length, 2);
  console.log('Branch merge, edge deduplication and original scope PASS');
}

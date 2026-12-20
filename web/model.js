'use strict';
(() => {
  const palette = [
    '#8faddc',
    '#72bfae',
    '#c69ed7',
    '#dcb07d',
    '#88c4db',
    '#d398ae',
    '#a1c58e',
    '#afaede',
  ];
  const cmp = (a, b) => String(a).localeCompare(String(b), 'pt-BR');
  function graphElements(data) {
    const nodes = new Map(data.nodes.map((n) => [String(n.id), n])),
      parent = new Map(),
      degrees = new Map([...nodes.keys()].map((k) => [k, 0]));
    const edges = data.edges.filter(
      (e) =>
        nodes.has(String(e.source)) &&
        nodes.has(String(e.target)) &&
        String(e.source) !== String(e.target),
    );
    for (const e of edges) {
      const a = String(e.source),
        b = String(e.target);
      if (e.type === 'hierarchy' && !parent.has(b)) parent.set(b, a);
      if (e.type !== 'suggested') {
        degrees.set(a, degrees.get(a) + 1);
        degrees.set(b, degrees.get(b) + 1);
      }
    }
    const root = new Map(),
      groups = new Map();
    for (const id of nodes.keys()) {
      let r = id;
      const seen = new Set();
      while (parent.has(r) && !seen.has(r)) {
        seen.add(r);
        r = parent.get(r);
      }
      if (seen.has(r)) r = [...seen].sort(cmp)[0];
      root.set(id, r);
      groups.set(r, (groups.get(r) || 0) + 1);
    }
    const ordered = [...groups].sort((a, b) => b[1] - a[1] || cmp(a[0], b[0])),
      colors = new Map(ordered.map(([id], i) => [id, palette[i % palette.length]]));
    const maxDegree = Math.max(1, ...degrees.values());
    return {
      nodes: [...nodes].map(([id, n]) => ({
        id,
        title: n.title ?? '(Sem título)',
        space: n.space ?? '',
        color: colors.get(root.get(id)),
        hub: root.get(id) === id && groups.get(id) > 1,
        degree: degrees.get(id),
        childCount: Number.isSafeInteger(n.childCount) ? n.childCount : 0,
        radius: 3.2 + Math.sqrt(degrees.get(id) / maxDegree) * 6.0 + (groups.get(id) > 1 ? 1.5 : 0),
      })),
      links: edges.map((e) => ({
        id: JSON.stringify([String(e.source), String(e.target), e.type]),
        source: String(e.source),
        target: String(e.target),
        type: e.type,
      })),
    };
  }
  function filteredGraph(
    model,
    { query = '', space = '', types: enabled, local = null, depth = 1, visible = null },
  ) {
    const q = query.trim().toLocaleLowerCase('pt-BR'),
      near = new Set([local]);
    if (local !== null)
      for (let d = 0; d < depth; d++) {
        const next = new Set(near);
        for (const e of model.links) {
          if (!enabled.has(e.type)) continue;
          if (near.has(e.source) || near.has(e.target)) {
            next.add(e.source);
            next.add(e.target);
          }
        }
        if (next.size === near.size) break;
        for (const id of next) near.add(id);
      }
    const nodes = model.nodes.filter(
      (n) =>
        (!space || n.space === space) &&
        (!q || n.title.toLocaleLowerCase('pt-BR').includes(q)) &&
        (local === null || near.has(n.id)) &&
        (!visible || visible.has(n.id)),
    );
    const ids = new Set(nodes.map((n) => n.id));
    return {
      nodes,
      links: model.links
        .filter((e) => enabled.has(e.type) && ids.has(e.source) && ids.has(e.target))
        .map((e) => ({ ...e })),
    };
  }
  const BATCH = 3;
  function hierarchyIndex(model) {
    const nodes = new Map(model.nodes.map((n) => [n.id, n])),
      parent = new Map(),
      children = new Map(model.nodes.map((n) => [n.id, []]));
    for (const e of model.links) {
      if (
        e.type !== 'hierarchy' ||
        !nodes.has(e.source) ||
        !nodes.has(e.target) ||
        e.source === e.target ||
        parent.has(e.target)
      )
        continue;
      // Avoid malformed cycles in the display tree.
      let p = e.source;
      while (parent.has(p) && p !== e.target) p = parent.get(p);
      if (p === e.target) continue;
      parent.set(e.target, e.source);
      children.get(e.source).push(e.target);
    }
    const order = (a, b) => cmp(nodes.get(a).title, nodes.get(b).title) || cmp(a, b);
    for (const ids of children.values()) ids.sort(order);
    return {
      nodes,
      parent,
      children,
      roots: [...nodes.keys()].filter((id) => !parent.has(id)).sort(order),
    };
  }
  function branchIds(tree, limits, roots = tree.roots) {
    const visible = new Set(),
      stack = [...roots];
    while (stack.length) {
      const id = stack.pop();
      if (visible.has(id)) continue;
      visible.add(id);
      stack.push(...(tree.children.get(id) || []).slice(0, limits.get(id) || 0));
    }
    return visible;
  }
  function localIds(model, tree, limits, center, depth, types) {
    const seen = new Set([center]);
    const admitted = (a, b) =>
      tree.parent.get(b) !== a ||
      (tree.children.get(a) || []).slice(0, limits.get(a) || 0).includes(b);
    for (let i = 0; i < depth; i++) {
      const next = new Set(seen);
      for (const e of model.links)
        if (types.has(e.type)) {
          if (seen.has(e.source) && admitted(e.source, e.target)) next.add(e.target);
          if (seen.has(e.target) && admitted(e.target, e.source)) next.add(e.source);
        }
      if (next.size === seen.size) break;
      for (const id of next) seen.add(id);
    }
    // Explicitly opened hierarchy branches can grow past the original local radius.
    return types.has('hierarchy') ? branchIds(tree, limits, seen) : seen;
  }
  function mergeScope(base, branches) {
    const nodes = new Map(base.nodes.map((n) => [String(n.id), n])),
      edges = new Map(base.edges.map((e) => [JSON.stringify([e.source, e.target, e.type]), e]));
    for (const g of branches.values()) {
      const ids = new Set([
        String(g.center),
        ...g.edges
          .filter((e) => e.type === 'hierarchy' && String(e.source) === String(g.center))
          .map((e) => String(e.target)),
      ]);
      for (const n of g.nodes) if (ids.has(String(n.id))) nodes.set(String(n.id), n);
    }
    for (const g of branches.values())
      for (const e of g.edges)
        if (nodes.has(String(e.source)) && nodes.has(String(e.target)))
          edges.set(JSON.stringify([e.source, e.target, e.type]), e);
    return { ...base, nodes: [...nodes.values()], edges: [...edges.values()] };
  }
  function parseDepth(value) {
    if (value === 'all') return 'all';
    return typeof value === 'string' &&
      /^\d+$/.test(value) &&
      Number(value) >= 1 &&
      Number(value) <= 100
      ? String(Number(value))
      : '1';
  }
  function fullLimits(tree) {
    return new Map([...tree.children].map(([id, children]) => [id, children.length]));
  }
  const api = {
    graphElements,
    filteredGraph,
    hierarchyIndex,
    branchIds,
    localIds,
    mergeScope,
    parseDepth,
    fullLimits,
    BATCH,
    cmp,
  };
  if (typeof module !== 'undefined') module.exports = api;
  else globalThis.DocmostGraphModel = api;
})();

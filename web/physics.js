'use strict';
(() => {
  function linkDistance(scale) {
    return (edge) =>
      scale * (edge.type === 'hierarchy' ? 52 : edge.type === 'suggested' ? 135 : 92);
  }
  function configure(fg, d3, repulsion, distanceScale) {
    fg.d3Force('charge').strength(-repulsion).distanceMax(650);
    fg.d3Force('link')
      .distance(linkDistance(distanceScale))
      .strength((e) => (e.type === 'hierarchy' ? 0.32 : e.type === 'suggested' ? 0.035 : 0.105));
    fg.d3Force('center', null);
    fg.d3Force('x', d3.forceX(0).strength(0.024));
    fg.d3Force('y', d3.forceY(0).strength(0.024));
    fg.d3Force('collision', d3.forceCollide((n) => n.radius + 5).iterations(2));
  }
  function update(fg, repulsion, distanceScale) {
    fg.d3Force('charge').strength(-repulsion);
    fg.d3Force('link').distance(linkDistance(distanceScale));
    fg.d3ReheatSimulation();
  }
  const api = { configure, update, linkDistance };
  if (typeof module !== 'undefined') module.exports = api;
  else globalThis.DocmostGraphPhysics = api;
})();

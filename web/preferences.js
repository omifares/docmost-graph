'use strict';
(() => {
  const { parseDepth } =
    typeof module !== 'undefined' ? require('./model.js') : globalThis.DocmostGraphModel;
  const PREF_DEFAULTS = Object.freeze({
    depth: '1',
    expandAll: false,
    labels: true,
    hierarchy: true,
    link: true,
    suggested: false,
    live: true,
    repulsion: 140,
    distance: 100,
    settingsOpen: false,
  });
  function cleanPreferences(value) {
    const result = { ...PREF_DEFAULTS };
    if (!value || typeof value !== 'object' || Array.isArray(value)) return result;
    result.depth = parseDepth(value.depth);
    for (const key of [
      'expandAll',
      'labels',
      'hierarchy',
      'link',
      'suggested',
      'live',
      'settingsOpen',
    ])
      if (typeof value[key] === 'boolean') result[key] = value[key];
    if (
      Number.isInteger(value.repulsion) &&
      value.repulsion >= 40 &&
      value.repulsion <= 400 &&
      value.repulsion % 10 === 0
    )
      result.repulsion = value.repulsion;
    if (
      Number.isInteger(value.distance) &&
      value.distance >= 50 &&
      value.distance <= 200 &&
      value.distance % 10 === 0
    )
      result.distance = value.distance;
    return result;
  }
  function readPreferences(storage, key) {
    try {
      return cleanPreferences(JSON.parse(storage.getItem(key)));
    } catch {
      return { ...PREF_DEFAULTS };
    }
  }
  function writePreferences(storage, key, changes) {
    try {
      storage.setItem(
        key,
        JSON.stringify(cleanPreferences({ ...readPreferences(storage, key), ...changes })),
      );
      return true;
    } catch {
      return false;
    }
  }
  function effectivePreferences(saved, params) {
    const result = cleanPreferences(saved);
    if (params.has('depth')) result.depth = parseDepth(params.get('depth'));
    if (params.has('expand')) result.expandAll = params.get('expand') === 'all';
    for (const key of ['labels', 'live'])
      if (params.has(key)) result[key] = params.get(key) !== '0';
    if (params.has('suggested')) result.suggested = params.get('suggested') === '1';
    return result;
  }
  const api = {
    PREF_DEFAULTS,
    cleanPreferences,
    readPreferences,
    writePreferences,
    effectivePreferences,
  };
  if (typeof module !== 'undefined') module.exports = api;
  else globalThis.DocmostGraphPreferences = api;
})();

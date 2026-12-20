'use strict';
(() => {
  function getPreferences(profile) {
    return fetch('./api/preferences?' + new URLSearchParams({ profile }), {
      cache: 'no-store',
      signal: AbortSignal.timeout(8000),
    });
  }
  async function updatePreferences(profile, action, changes = {}) {
    const result = await fetch('./api/preferences', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Graph-Action': 'preferences' },
      body: JSON.stringify({ profile, action, changes }),
      cache: 'no-store',
      signal: AbortSignal.timeout(8000),
    });
    if (!result.ok) throw Error('Preferências indisponíveis');
    return result.json();
  }
  function getGraph(params) {
    return fetch('./api/graph' + (params ? '?' + new URLSearchParams(params) : ''), {
      cache: 'no-store',
    });
  }
  function getStatus() {
    return fetch('./api/status', { cache: 'no-store' });
  }
  function sync(full) {
    return fetch('./api/sync' + (full ? '?full=1' : ''), {
      method: 'POST',
      headers: { 'X-Graph-Action': 'sync' },
    });
  }
  const api = { getPreferences, updatePreferences, getGraph, getStatus, sync };
  if (typeof module !== 'undefined') module.exports = api;
  else globalThis.DocmostGraphAPI = api;
})();

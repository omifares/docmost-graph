const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const model = require('../web/model.js');
const preferences = require('../web/preferences.js');
const api = require('../web/api.js');
const physics = require('../web/physics.js');
const legacy = require('../web/app.js');

async function main() {
  assert.equal(legacy.graphElements, model.graphElements);
  assert.equal(legacy.cleanPreferences, preferences.cleanPreferences);
  assert.equal(legacy.parseDepth, model.parseDepth);

  // Check classic browser scripts expose their APIs before the UI starts.
  const sandbox = vm.createContext({});
  for (const file of ['model.js', 'preferences.js', 'api.js', 'physics.js']) {
    const source = fs.readFileSync(path.join(__dirname, '../web', file), 'utf8');
    vm.runInContext(source, sandbox, { filename: file });
  }
  assert.equal(typeof sandbox.DocmostGraphModel.graphElements, 'function');
  assert.equal(typeof sandbox.DocmostGraphPreferences.cleanPreferences, 'function');
  assert.equal(typeof sandbox.DocmostGraphAPI.getGraph, 'function');
  assert.equal(typeof sandbox.DocmostGraphPhysics.configure, 'function');

  const calls = [];
  const oldFetch = globalThis.fetch;
  globalThis.fetch = async (url, options) => {
    calls.push([url, options]);
    return { ok: true, json: async () => ({ configured: true }) };
  };
  try {
    await api.getGraph({ page: 'page id', depth: 'all' });
    await api.getGraph(null);
    await api.getStatus();
    await api.getPreferences('embed');
    await api.updatePreferences('full', 'update', { depth: '4' });
    await api.sync(true);
    assert.deepEqual(
      calls.map(([url]) => url),
      [
        './api/graph?page=page+id&depth=all',
        './api/graph',
        './api/status',
        './api/preferences?profile=embed',
        './api/preferences',
        './api/sync?full=1',
      ],
    );
    assert.equal(calls[4][1].headers['X-Graph-Action'], 'preferences');
    assert.deepEqual(JSON.parse(calls[4][1].body), {
      profile: 'full',
      action: 'update',
      changes: { depth: '4' },
    });
    assert.equal(calls[5][1].headers['X-Graph-Action'], 'sync');
  } finally {
    globalThis.fetch = oldFetch;
  }

  const distance = physics.linkDistance(1.5);
  assert.equal(distance({ type: 'hierarchy' }), 78);
  assert.equal(distance({ type: 'link' }), 138);
  assert.equal(distance({ type: 'suggested' }), 202.5);
  console.log('Frontend modules, browser globals, relative API routes and physics PASS');
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});

const assert = require('node:assert/strict');
const {
  PREF_DEFAULTS,
  cleanPreferences,
  readPreferences,
  writePreferences,
  effectivePreferences,
} = require('../web/app.js');
const backing = new Map();
const storage = {
  getItem: (key) => backing.get(key) ?? null,
  setItem: (key, value) => backing.set(key, value),
  removeItem: (key) => backing.delete(key),
};
const full = 'docmost-graph:preferences:v1:/graph/:full',
  embed = 'docmost-graph:preferences:v1:/graph/:embed';
assert.deepEqual(readPreferences(storage, full), PREF_DEFAULTS);
assert.equal(
  writePreferences(storage, full, {
    repulsion: 220,
    distance: 150,
    depth: '100',
    expandAll: true,
    labels: false,
    settingsOpen: true,
  }),
  true,
);
assert.equal(readPreferences(storage, full).repulsion, 220);
assert.equal(readPreferences(storage, full).distance, 150);
assert.equal(readPreferences(storage, full).depth, '100');
assert.equal(readPreferences(storage, full).expandAll, true);
assert.equal(readPreferences(storage, full).settingsOpen, true);
assert.equal(readPreferences(storage, full).labels, false);
assert.deepEqual(readPreferences(storage, embed), PREF_DEFAULTS);
assert.equal(writePreferences(storage, embed, { expandAll: true }), true);
assert.equal(readPreferences(storage, embed).expandAll, true);
assert.equal(readPreferences(storage, embed).repulsion, 140);
const before = storage.getItem(full);
const effective = effectivePreferences(
  readPreferences(storage, full),
  new URLSearchParams('depth=4&expand=progressive&labels=1&suggested=1&live=0'),
);
assert.equal(effective.depth, '4');
assert.equal(effective.expandAll, false);
assert.equal(effective.labels, true);
assert.equal(effective.suggested, true);
assert.equal(effective.live, false);
assert.equal(effective.repulsion, 220);
assert.equal(before, storage.getItem(full), 'URL options must not mutate storage');
assert.equal(writePreferences(storage, full, { repulsion: 260 }), true);
assert.equal(
  readPreferences(storage, full).distance,
  150,
  'Changing one setting preserves the rest',
);
assert.equal(
  readPreferences(storage, full).depth,
  '100',
  'Changing one setting must not save URL override',
);
assert.equal(
  cleanPreferences({
    depth: 'all',
    distance: 1000,
    repulsion: -1,
    labels: 'false',
    token: 'sensitive',
  }).depth,
  'all',
);
assert.equal(cleanPreferences({ distance: 1000, repulsion: -1, labels: 'false' }).distance, 100);
assert.equal(cleanPreferences({ distance: 1000, repulsion: -1, labels: 'false' }).repulsion, 140);
assert.equal(cleanPreferences({ labels: 'false' }).labels, true);
assert.equal(Object.hasOwn(cleanPreferences({ token: 'sensitive' }), 'token'), false);
storage.setItem(full, 'invalid json');
assert.deepEqual(readPreferences(storage, full), PREF_DEFAULTS);
storage.setItem(full, 'null');
assert.deepEqual(readPreferences(storage, full), PREF_DEFAULTS);
assert.equal(writePreferences(storage, full, { depth: 'all' }), true);
storage.removeItem(full);
assert.deepEqual(readPreferences(storage, full), PREF_DEFAULTS);
assert.equal(readPreferences(storage, embed).expandAll, true, 'Reset full must not reset embed');
const denied = {
  getItem() {
    throw Error('denied');
  },
  setItem() {
    throw Error('denied');
  },
};
assert.deepEqual(readPreferences(denied, full), PREF_DEFAULTS);
assert.equal(writePreferences(denied, full, { repulsion: 200 }), false);
assert.equal(writePreferences(null, full, { repulsion: 200 }), false);
console.log(
  'Preferences: defaults, roundtrip, separate profiles, URL precedence, partial updates, validation, reset and blocked storage PASS',
);

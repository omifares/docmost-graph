const browserGlobals = Object.fromEntries(
  [
    'window',
    'document',
    'location',
    'navigator',
    'localStorage',
    'matchMedia',
    'fetch',
    'AbortSignal',
    'CSSStyleSheet',
    'URL',
    'URLSearchParams',
    'ResizeObserver',
    'Option',
    'requestAnimationFrame',
    'setTimeout',
    'clearTimeout',
    'setInterval',
    'clearInterval',
    'console',
    'ForceGraph',
    'd3',
  ].map((name) => [name, 'readonly']),
);

const commonJsGlobals = Object.fromEntries(
  [
    'module',
    'require',
    'exports',
    '__dirname',
    '__filename',
    'process',
    'console',
    'Buffer',
    'URL',
    'URLSearchParams',
    'fetch',
    'AbortSignal',
  ].map((name) => [name, 'readonly']),
);

const correctness = {
  'no-undef': 'error',
  'no-redeclare': 'error',
  'no-dupe-keys': 'error',
  'no-duplicate-case': 'error',
  'no-unreachable': 'error',
  'no-empty': 'error',
  'no-useless-assignment': 'error',
  'no-unused-vars': ['error', { args: 'none', caughtErrors: 'none' }],
};

export default [
  { ignores: ['web/engine.js', 'node_modules/**', 'data/**'] },
  {
    files: ['web/*.js', 'docmost-graph-auto.user.js'],
    languageOptions: {
      ecmaVersion: 'latest',
      sourceType: 'script',
      globals: { ...browserGlobals, ...commonJsGlobals },
    },
    rules: correctness,
  },
  {
    files: ['**/*.cjs'],
    languageOptions: { ecmaVersion: 'latest', sourceType: 'commonjs', globals: commonJsGlobals },
    rules: correctness,
  },
];

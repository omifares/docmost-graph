const fs = require('node:fs'),
  path = require('node:path'),
  crypto = require('node:crypto');
const packages = [
  ['d3-dispatch', 'dist/d3-dispatch.min.js'],
  ['d3-quadtree', 'dist/d3-quadtree.min.js'],
  ['d3-timer', 'dist/d3-timer.min.js'],
  ['d3-force', 'dist/d3-force.min.js'],
  ['force-graph', 'dist/force-graph.min.js'],
];
const lock = require('./package-lock.json');
const notices = Object.entries(lock.packages)
  .filter(([p]) => p)
  .map(([p, v]) => {
    const dir = path.join(__dirname, p);
    const files = fs
      .readdirSync(dir)
      .filter((f) => /^(license|licence|copying|notice)([.-]|$)/i.test(f));
    const fallback =
      !files.length && p.endsWith('/bezier-js')
        ? fs.readFileSync(path.join(dir, 'src/bezier.js'), 'utf8').split('import ')[0]
        : '';
    return (
      p +
      '@' +
      v.version +
      ' (' +
      (v.license || 'see package') +
      ')\n' +
      (files.map((f) => fs.readFileSync(path.join(dir, f), 'utf8')).join('\n') || fallback)
    );
  })
  .join('\n\n');
const parts = packages.map(([pkg, file]) =>
  fs.readFileSync(path.join(__dirname, 'node_modules', pkg, file), 'utf8'),
);
fs.writeFileSync(
  path.join(__dirname, 'web', 'engine.js'),
  '/*! Third-party notices\n' +
    notices.replace(/\*\//g, '* /') +
    '\n*/\n' +
    parts.join('\n;\n') +
    '\n',
);
const src = fs.readFileSync(
  path.join(__dirname, 'node_modules', 'force-graph', 'dist', 'force-graph.js'),
  'utf8',
);
const hashes = [...src.matchAll(/var css_248z(?:\$\d+)? = ("(?:[^"\\]|\\.)*");/g)].map(
  (m) => "'sha256-" + crypto.createHash('sha256').update(JSON.parse(m[1])).digest('base64') + "'",
);
hashes.push("'sha256-" + crypto.createHash('sha256').update('').digest('base64') + "'");
console.log('CSP style hashes:', hashes.join(' '));

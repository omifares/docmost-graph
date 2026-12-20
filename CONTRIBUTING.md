# Development

Use Python 3.10+ and Node.js 24. The application needs no additional Python runtime dependencies.

## Quality checks

Install the development tools in a virtual environment:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m ruff check .
npm run lint
```

ESLint is version-pinned in the npm script and downloaded by npx on first use.
Ruff and ESLint run on every push and pull request, along with the test suite
and Docker build. The committed third-party engine bundle is excluded from lint
and formatting.

To apply formatting locally:

```sh
python -m ruff format .
npm run format
```

Review formatting diffs before committing.
check; lint rules initially focus on correctness.

## Tests

```sh
python -m unittest -v test_graph.py
python -m unittest discover -s tests -p 'test_*.py' -v
npm test
```

Optional browser tests require Playwright and Chromium. Set
`GRAPH_TEST_CHROMIUM` to the browser executable and run
`python tests/test_subpath.py`.

## Source layout

- `app.py`: HTTP routes and authentication.
- `cache.py`: SQLite index, preferences and synchronization.
- `graph.py`: upstream MCP integration and correlation.
- `graph_mcp.py`: read-only graph MCP endpoint.
- `web/model.js`: graph model, filters, hierarchy and depth.
- `web/preferences.js`: preference validation and URL precedence.
- `web/api.js`: relative HTTP requests.
- `web/physics.js`: Force Graph / D3 force configuration.
- `web/app.js`: UI controller and rendering.

Keep runtime API and SQLite compatibility in patch releases. Do not commit
credentials, database files, or generated dependency changes. Rebuild
`web/engine.js` only when updating its dependencies.

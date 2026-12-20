# Docmost Graph

An independent, read-only knowledge graph companion for Docmost. Explore documentation with a force-directed graph, hierarchical navigation, backlinks and optional local text similarity. Connect an AI agent through MCP without replacing Docmost.

**v0.9.0** · MIT · Python 3.10+ · Docker Compose · Force Graph / D3

## Features

- Interactive graph physics, full view and per-page embedded view.
- Progressive expansion in batches of three children; expandable document tree.
- Local neighborhoods, depth 1–100 or all, and selectable relationship types.
- SQLite-backed index and shared display preferences, incremental background synchronization.
- Same-domain reverse-proxy support (e.g. /graph/), optional automatic browser sidepanel.
- Read-only MCP graph tools; Docmost integration via the existing [docmost-community-mcp](https://github.com/dilruwanm/docmost-community-mcp) (pinned in Dockerfile).
- No direct access to the Docmost database and no CDN or external AI inference.

## Quick start

Create a dedicated Docmost user with Viewer access to the spaces you intend to index. Do not use an administrator account. Assign the user to at least one space.

```sh
cp .env.example .env
chmod 600 .env
# Edit DOCMOST_URL, DOCMOST_PUBLIC_URL, DOCMOST_EMAIL,
# DOCMOST_PASSWORD, GRAPH_PASSWORD and GRAPH_EMBED_ORIGIN.
docker compose config -q
docker compose up -d --build
docker compose logs -f graph
```

Open http://127.0.0.1:8765 (loopback only). Default HTTP Basic user is `graph`; choose a strong password in .env. For remote browsers use a trusted VPN/private TLS reverse proxy. Do not publish the service publicly with mode none.

To try the fictitious demo without Docker or Docmost: `GRAPH_DEMO=1 python3 app.py`, then visit http://127.0.0.1:8080. To use Docker with demo, set GRAPH_DEMO=1 in .env. For a fresh standalone deployment the named volume `graph_data` stores the graph and preferences.

## Existing Docmost stack

Keep your existing Compose, volumes, project name and .env. Clone this repository into the Docmost project as the `docmost-graph/` subdirectory. Copy `examples/compose.graph.yml` next to the existing `docker-compose.yml`. Append ONLY the Graph variables from `examples/.env.example`; keep APP_URL and original Docmost credentials intact.

```sh
docker compose -f docker-compose.yml -f compose.graph.yml config -q
docker compose -f docker-compose.yml -f compose.graph.yml up -d --build
```

The overlay adds an internal Docker network between Docmost and Graph; Graph does not publish a host port. It uses http://docmost:3000 internally and APP_URL for browser-facing links. Adjust the overlay if your existing services or networks differ. Docmost may be recreated to join the extra network. For future commands use both -f flags or set COMPOSE_FILE=docker-compose.yml:compose.graph.yml in the existing .env. A fresh generic Docmost base example is also included as `examples/compose.docmost.yml`; do not replace an existing production stack with that example. Validate image versions and retention/backups as appropriate.

For a private same-domain Nginx route, see `examples/nginx-graph.conf.example`. The trailing slash on proxy_pass strips /graph/ from internal paths. A Dockerized proxy must join the private network; host Nginx may use a verified internal container IP if accessible (pin or update it on recreation), or the standalone loopback mapping. Keep trusted-client ACLs in place. Basic auth uses the Authorization header, whereas mode none can strip it. APP_URL remains the Docmost origin, without /graph.

## Embed and graph controls

```
https://doc.example.invalid/graph/embed?page=PAGE_ID&depth=4
https://doc.example.invalid/graph/embed?page=PAGE_ID&depth=all&expand=all&controls=0
```

The page ID may be a supported slugId or UUID. Minimal iframe is default; `minimal=0` restores legacy embed layout. Other URL options: `depth=1..100|all`, `expand=all|progressive`, `labels=0|1`, `controls=0|1`, `theme=auto|dark|light`, `suggested=0|1`, `live=0|1`. Controls do not expand beyond the cached connected scope and disabled relationship types stay filtered. Configure exact GRAPH_EMBED_ORIGIN for iframe CSP. Install `docmost-graph-auto.user.js` in a userscript manager after replacing its example domain and graph base URL; it follows the page in the browser without changing Docmost documents.

The full view sidebar includes local depth, full expansion, repulsion and distance settings. As of 0.9.0 they are saved to SQLite, separate for full and embed. Devices read the shared profile when opening/reloading the graph. URL parameters override saved defaults without implicitly changing them. A legacy 0.8.0 browser can seed an unconfigured server profile once. Changes to different fields merge transactionally; last write wins on the same field. Reset writes server defaults. Existing open tabs do not automatically reload another device's settings. The database survives container replacement with the same volume.

## Configuration

See .env.example for all standalone settings and examples/.env.example for an integrated stack. GRAPH_CORRELATE_CONTENT=1 enables local TF-IDF/cosine-based suggestions over extracted page text; default uses titles. Suggestions are heuristic, not verified facts. GRAPH_SYNC_INTERVAL sets the incremental interval (0 means manual after initial sync); GRAPH_FULL_SYNC_INTERVAL controls full reindexing. GRAPH_MAX_PAGES defaults to 500 and is a hard safety cap.

## MCP

Graph tools are stdio-only and read the cached index. Start the running Compose service and configure your local MCP client using the correct absolute directory:

```json
{
  "mcpServers": {
    "docmost-graph": {
      "command": "docker",
      "args": ["compose", "--project-directory", "/absolute/path/docmost-graph", "exec", "-T", "graph", "python3", "graph_mcp.py"]
    },
    "docmost": {
      "command": "docker",
      "args": ["compose", "--project-directory", "/absolute/path/docmost-graph", "exec", "-T", "-e", "DOCMOST_TOOLSETS=pages,spaces,search", "-e", "DOCMOST_READ_ONLY=true", "graph", "docmost-community-mcp"]
    }
  }
}
```

For integrated Compose, also supply the absolute -f paths of the base and overlay. Graph tools: `get_document_graph`, `get_related_documents(page_id)`. For document editing, use a separately configured upstream MCP with its own limited editor account; this project intentionally does not write Docmost documents. HTTP/OAuth MCP transport and per-viewer authorization are not implemented.

## Development

```sh
python3 -m unittest -v test_graph.py
python3 -m unittest discover -s tests -p 'test_*.py' -v
node tests/test-layout.cjs
node tests/test-preferences.cjs
node --check web/app.js
```

No Python runtime packages beyond the standard library are needed for the backend. The engine bundle is checked in; rebuild with `npm ci && node build-engine.cjs`. Review emitted CSP style hashes if rebuilding third-party code. Optional visual test: install Playwright and set GRAPH_TEST_CHROMIUM to a working Chromium executable, then run `python3 tests/test_subpath.py`. CI runs tests and a Docker build. The mock MCP fixture verifies transport and index traversal without a real workspace.

## Security and license

Read [SECURITY.md](SECURITY.md). Graph visitors share the service account's document visibility and display settings, not Docmost viewer ACLs. Never expose unauthenticated Graph publicly. Keep .env and the SQLite data volume private. The original companion code uses [MIT](LICENSE); dependencies retain their respective licenses listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and their distributions. This is an independent project, not an official Docmost product.

See [CHANGELOG.md](CHANGELOG.md) for version history.

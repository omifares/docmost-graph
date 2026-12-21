# Docmost Graph

A self-hosted, interactive knowledge graph for [Docmost](https://github.com/docmost/docmost).

Docmost Graph lets you explore how your documentation is connected, discover related pages and give AI agents a way to navigate those relationships through MCP. It runs alongside your existing Docmost instance without modifying its database or documents.

Current version: **0.10.0**. See [CHANGELOG.md](CHANGELOG.md) and [CONTRIBUTING.md](CONTRIBUTING.md).

## Features

- **[Section search and context API](CONTEXT.md)** — optional SQLite FTS5 index scoped to a page subtree, with a separate API key.

- **Interactive graph** — explore document links and hierarchy with a force-directed layout.
- **Local graph** — focus on a single page and its neighborhood.
- **Embedded view** — display a page-specific graph inside Docmost.
- **Progressive expansion** — expand document trees and reveal more nodes on demand.
- **Persistent index** — incremental synchronization and SQLite-backed preferences shared across devices.
- **Document discovery** — optional suggestions based on text similarity.
- **MCP integration** — read the graph and explore related documents from compatible AI agents.

## Getting started

### Try the demo

With Python 3.10+ installed, start the application from the repository directory:

```bash
GRAPH_DEMO=1 python3 app.py
```

Open [http://127.0.0.1:8080](http://127.0.0.1:8080). The demo uses sample documents and does not require a Docmost instance.

### Docker Compose

Create a dedicated Docmost account with Viewer access to the spaces you want to index.

```bash
cp .env.example .env
chmod 600 .env
```

Set the Docmost URL, account credentials and Graph password in `.env`, then start the service:

```bash
docker compose up -d --build
```

Open [http://127.0.0.1:8765](http://127.0.0.1:8765). The graph is available on loopback by default.

### Existing Docmost installation

Docmost Graph can also run inside your existing Docker Compose stack. Clone this repository as a `docmost-graph/` subdirectory of your Docmost project.

Copy [the Graph Compose overlay](examples/compose.graph.yml) alongside your existing Compose file and add only the Graph settings from [the integration environment example](examples/.env.example) to your existing `.env`.

From the Docmost project directory:

```bash
docker compose -f docker-compose.yml -f compose.graph.yml up -d --build
```

The overlay connects Docmost and Graph through a private Docker network without publishing an additional Graph port. To serve Graph under the same domain as Docmost, see the [Nginx example](examples/nginx-graph.conf.example).

## Embed a graph in Docmost

Use an iframe block with the URL of the page you want to visualize:

```text
https://doc.example.invalid/graph/embed?page=PAGE_ID&depth=4
```

| Parameter | Description |
| --- | --- |
| `page` | Page UUID or supported slug ID |
| `depth` | Neighborhood depth: 1–100 or `all` |
| `expand` | `all` or `progressive` |
| `theme` | `auto`, `light` or `dark` |
| `controls` | Show (`1`) or hide (`0`) controls |
| `labels` | Show (`1`) or hide (`0`) labels |

Set `GRAPH_EMBED_ORIGIN` to your Docmost origin to allow embedding. The optional [browser userscript](docmost-graph-auto.user.js) also provides a side panel that follows the current page.

## MCP

Docmost Graph builds on [docmost-community-mcp](https://github.com/dilruwanm/docmost-community-mcp) and exposes two additional read-only tools:

- `get_document_graph`
- `get_related_documents(page_id)`

For a standalone Compose installation, configure your MCP client to run the graph server over stdio:

```json
{
  "mcpServers": {
    "docmost-graph": {
      "command": "docker",
      "args": [
        "compose", "--project-directory", "/path/to/docmost-graph",
        "exec", "-T", "graph", "python3", "graph_mcp.py"
      ]
    }
  }
}
```

For an integrated stack, set the project directory to your Docmost directory and include both Compose file paths with `-f`. For document editing, configure the upstream MCP separately with a limited editor account.

## Security

Docmost Graph indexes documents visible to its configured service account. All visitors to a Graph instance share that visibility and the server-side display preferences; individual Docmost user permissions are not inherited.

Keep the service behind a trusted network or VPN. Do not expose it publicly without authentication. See [SECURITY.md](SECURITY.md) for deployment considerations.

## Development

The backend uses the Python standard library; the frontend uses Force Graph and D3.

```bash
python3 -m unittest -v test_graph.py
python3 -m unittest discover -s tests -p 'test_*.py' -v
npm test
```

See [CHANGELOG.md](CHANGELOG.md) for release history.

## License

[MIT](LICENSE). Third-party components retain their respective licenses; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

Docmost Graph is an independent project and is not affiliated with Docmost.

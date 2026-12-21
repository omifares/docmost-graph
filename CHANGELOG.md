# Changelog

## 0.10.0

- Add opt-in section indexing for a configured page subtree with SQLite FTS5.
- Add key-protected context, search, section outline and section content routes.
- Commit Markdown index changes with the graph snapshot. Keep display preferences.
- Add regression tests for scopes, duplicate headings, long sections and HTTP access.
- Exclude whitespace-only sections from searches, retain them in outlines.
- Add optional literal search and configurable page diversification without schema changes.

## 0.9.1

- Refactor graph model, preferences, HTTP client and physics into focused frontend modules.
- Improve source readability and add Ruff and ESLint checks to CI.
- Preserve existing endpoints, graph behavior, database schema and Docker volume.

## 0.9.0
- Shared server-side display preferences in the existing SQLite volume.
- Separate full/embed profiles, atomic partial updates, validation and reset.
- First legacy browser can migrate local preferences if the server profile is empty.
- URL overrides are session-specific; opened views read shared settings on load.
- Public repository layout, persistent Compose, example Docmost overlay, MIT and tests.

## 0.8.0
- Browser-local preferences, separate embed/full profiles and reset.

## 0.7.0
- Minimal iframe, transparent theme, controls and 1–100/all neighborhood depths.
- Full-view controls for local depth, expansion, repulsion and link distance.

## 0.6.1
- Relative routes for same-domain reverse proxy subpaths, automatic sidepanel script.

## 0.6.0
- Optional Graph HTTP authentication, allowed hosts, distinct internal/public Docmost URLs.

## 0.5.0
- Batches of three children and expandable document tree.

## 0.4.0
- Persisted graph index, live updates, page-specific iframe and read-only graph MCP.

## 0.3.0
- Force Graph engine and interactive physics.

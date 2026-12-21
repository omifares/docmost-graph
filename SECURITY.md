# Security

Docmost Graph is a read-only companion, not a substitute for Docmost authorization.
All graph viewers share the service account's visibility; shared display preferences
are writable by every Graph visitor. It does not forward viewer session cookies to
Docmost or implement per-user SSO. Use a dedicated Viewer account and a narrowly
scoped private reverse-proxy ACL, VPN or equivalent trusted network boundary.
Default deployment uses Basic Auth and a loopback mapping. Never expose mode
`none` to the public internet; a Host header allowlist is not authentication.
If serving on the Docmost origin, both services share a browser origin. Keep that
origin trusted. Use TLS outside localhost.

Do not commit .env, cache databases, logs, certificates or credentials. The SQLite
volume contains document metadata and optionally extracted text. Protect it and its
backups. MCP is stdio only; do not expose the Docker socket or share unrestricted
container exec access. Report vulnerabilities privately to the repository owner
rather than posting secrets or exploit details in public issues.

## Context index

Enabling GRAPH_CONTEXT_ROOT stores Markdown under that root, including code
and sensitive material, in SQLite. A holder of GRAPH_CONTEXT_KEY with HTTP
access can read all indexed sections. It is a shared service credential.
Keep the key out of browser clients and proxy logs. Restrict network access
and strip X-Graph-Key on public proxies. Prefer POST to avoid logging queries.
The last successful snapshot remains readable during a failed sync. Disable
access immediately when revoking permissions. Deletion is logical and does
not securely erase SQLite free pages or backups.

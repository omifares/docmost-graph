# Section context API

The index uses the existing SQLite volume. No model, embedding provider,
external database or new process is required. The Python SQLite build must
include FTS5. The index is off by default.

## Setup

Back up your SQLite volume before upgrading. With the graph service stopped,
copy /app/data/graph.sqlite3 and any journal files together, or use the
SQLite backup API. Keep the same Compose project and data volume.

Set GRAPH_CONTEXT_ROOT to the exact page UUID at the top of your desired
tree and GRAPH_CONTEXT_KEY to a new random secret (e.g. openssl rand -hex 32).
Pass both variables into the graph container. Existing integrated deployments
must add the two environment entries from examples/compose.graph.yml to
their own overlay. Do not replace the network or volume configuration.
Keep GRAPH_CORRELATE_CONTENT=0 for the lowest sync cost. Enabling it also
requests JSON for the independent graph similarity feature.

Rebuild the graph service and check /api/status for context_enabled, ready,
syncing, error, synced and counts.sections. A missing root yields no sections.
First activation or changing the root/account invalidates the old snapshot
and rebuilds the index. Preferences remain. Clear the root and recreate to
disable and drop the section tables. Stop the new service before rolling
back to an older image. Restore the backup for a clean rollback.

## HTTP

All four endpoints require X-Graph-Key in addition to the normal Graph
access controls. Keep the key in n8n Header Auth credentials. The examples
assume an internal Docker client with normal Graph access and the key in
GRAPH_CONTEXT_KEY. Use Basic auth too if enabled.

    curl -fsS http://graph:8080/api/context \
      -H "X-Graph-Key: $GRAPH_CONTEXT_KEY" \
      -H 'Content-Type: application/json' \
      -d '{"query":"firewall gateway segmentation authorized flows","max_sections":5,"max_chars":6000}'

- POST /api/context accepts a JSON object up to 8192 bytes.
- GET /api/search?q=firewall uses the same retrieval logic.
- GET /api/pages/{page_uuid}/sections lists all section metadata in document order.
- GET /api/sections/{section_id} reads a section. Pass offset=next_offset
  until next_offset is null. Check hash across requests. Default 64000 chars.

Optional root narrows any request to a descendant UUID. Only hierarchy
edges define membership. Unknown and out-of-tree IDs return 404. Missing
or wrong key returns 403, disabled routes 404, malformed queries 400,
missing initial snapshot 503. A valid search without matches returns 200.

Search accepts query (1–1000 characters), max_sections (default 8, max 50),
max_chars (default 12000, max 64000) and max_tokens (optional, max 16000).
Optional mode selects lexical (default) or exact. Exact mode uses an FTS
phrase for candidate selection, then requires a case-insensitive literal
occurrence with word/identifier boundaries in the page title, heading trail
or body. Punctuation is preserved: Allow-Minkata-Ollama does not match
Allow Minkata Ollama or Allow-Minkata-Ollama-backup. Accent differences
do not match in exact mode. If there is no literal match, sections is empty
and total is zero. Example:

    curl -fsS 'http://graph:8080/api/search?q=Allow-Minkata-Ollama&mode=exact' \
      -H "X-Graph-Key: $GRAPH_CONTEXT_KEY"

Or send {"query":"Allow-Minkata-Ollama","mode":"exact"} to POST /api/context.
Search accepts max_per_page (1–50, default 3), a soft preference: take up to
that many matches per page in the first pass, then fill any remaining slots
with deferred matches in relevance order, within the content budget.
Use max_per_page=50 to restore pure ranked ordering. Search responses report
mode and max_per_page. Whitespace-only bodies are excluded from searches,
but remain in the page outline and are accessible by section ID.

max_tokens estimates three characters per token. Both content limits apply only
to the combined content strings. Reserve model space for metadata and prompts.

Results include revision (graph snapshot), synced (Unix seconds), root,
total matches and sections. Each item includes page_id, section_id, title,
path, heading, headings, position, updatedAt, hash and url. Content results
include content, offset, truncated, next_offset and bm25 (negated SQLite
BM25, higher is better, zero for a direct lookup). A search excerpt can
start inside a table or code block. Read the whole section from offset 0
before relying on its structure. Read the current Docmost version before
editing. Duplicate headings need an unambiguous edit anchor.

## Retrieval and indexing

Search uses up to 32 distinct literal terms joined by OR, accent folding,
Portuguese stop words, IPv4 phrases and BM25 weights 3/6/1 for page title,
heading path and body. Explicit links to the top three matches boost other
matching pages by 10%. BM25 reports the raw relevance score, so the link
boost and page diversification can change result order. Use descriptive search terms for new changes.
This is lexical retrieval. An empty result cannot prove a change is absent.

ATX headings (# through ######) start sections outside fenced code.
Introductory content is separate. Each body ends at the next heading of any
level. IDs derive from page UUID, heading trail and occurrence number.
Renaming or reordering duplicate headings may change their identities.

Incremental sync reuses unchanged page revisions. Modified pages use one
Markdown request each. Unchanged section fingerprints avoid FTS rewrites.
Full sync rereads all scoped pages. Incomplete responses, including pages
truncated at the two-million-character request limit, abort that sync.
After initial setup a failed sync retains the previous successful snapshot.
See SECURITY.md for stale permissions and data retention.
Search refinements in the final 0.10.0 release operate on the existing index;
no database migration or forced reindex is needed.

"""Read-only graph built from the upstream MCP server; no Docmost HTTP calls."""

import retrieval
import json
import math
import os
import re
import subprocess
import threading
import queue
import tempfile
from collections import Counter, deque
from urllib.parse import quote


class MCPError(Exception):
    pass


class MCP:
    def __init__(self, command=None):
        self.command = command or ["docmost-community-mcp"]
        self.seq = 0

    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="docmost-graph-")
        env = {
            **os.environ,
            "DOCMOST_READ_ONLY": "true",
            "DOCMOST_TOOLSETS": "pages,spaces",
            "DOCMOST_SESSION_PATH": self.tmp.name + "/session.json",
        }
        self.p = subprocess.Popen(
            self.command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=None,
            text=True,
            bufsize=1,
            env=env,
        )
        self.q = queue.Queue()

        def read():
            try:
                for line in self.p.stdout:
                    self.q.put(line)
            finally:
                self.q.put(None)

        threading.Thread(target=read, daemon=True).start()
        try:
            self.rpc(
                "initialize",
                {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "docmost-graph", "version": "0.10.0"},
                },
            )
            self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
            return self
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def __exit__(self, *_):
        self.p.terminate()
        try:
            self.p.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self.p.kill()
            self.p.wait()
        self.p.stdin.close()
        self.p.stdout.close()
        self.tmp.cleanup()

    def send(self, payload):
        self.p.stdin.write(json.dumps(payload) + "\n")
        self.p.stdin.flush()

    def rpc(self, method, params):
        self.seq += 1
        n = self.seq
        self.send({"jsonrpc": "2.0", "id": n, "method": method, "params": params})
        while True:
            try:
                line = self.q.get(timeout=45)
            except queue.Empty:
                raise MCPError("Timeout do MCP") from None
            if line is None:
                raise MCPError("MCP encerrou a conexão")
            r = json.loads(line)
            if r.get("id") != n:
                continue
            if "error" in r:
                raise MCPError("Falha no MCP: " + method)
            return r["result"]

    def call(self, name, args):
        r = self.rpc("tools/call", {"name": name, "arguments": args})
        if r.get("isError"):
            raise MCPError("Ferramenta recusada: " + name)
        if "structuredContent" in r:
            return r["structuredContent"]
        try:
            return json.loads(next((x["text"] for x in r["content"] if x["type"] == "text")))
        except (ValueError, KeyError, StopIteration):
            raise MCPError("Resposta inesperada: " + name) from None


def items(client: MCP, tool: str, args: dict):
    cursor = None
    seen = set()
    for _ in range(1000):
        r = client.call(tool, {**args, "limit": 100, **({"cursor": cursor} if cursor else {})})
        if not isinstance(r.get("items"), list):
            raise MCPError("Lista inválida: " + tool)
        yield from r["items"]
        meta = r.get("meta") or {}
        cursor = meta.get("nextCursor")
        if not cursor:
            if meta.get("hasNextPage"):
                raise MCPError("Paginação incompatível: " + tool)
            return
        if cursor in seen:
            raise MCPError("Cursor repetido: " + tool)
        seen.add(cursor)
    raise MCPError("Limite de paginação atingido")


STOP = set(
    "para com por uma dos das que como pelo pela seus suas este esta esse essa mais sobre entre nos nas aos aos the and for with are this that from your will not have has into page about documento docs também podem deve pode quando onde isso isto".split()
)


def words(s: str) -> list[str]:
    return [
        w
        for w in re.findall("[^\\W_]{3,}", s.lower(), re.UNICODE)
        if w not in STOP and (not w.isdigit())
    ]


def doc_text(value) -> str:
    if isinstance(value, str):
        try:
            return doc_text(json.loads(value))
        except ValueError:
            return value
    if isinstance(value, list):
        return " ".join((doc_text(v) for v in value))
    if isinstance(value, dict):
        return " ".join([str(value.get("text", "")), doc_text(value.get("content", []))])
    return ""


def correlations(nodes, bodies, edges, threshold=0.23, top=3):
    counts = {
        n["id"]: Counter(
            words(n["title"] + " " + n["title"] + " " + bodies.get(n["id"], "")[:100000])
        )
        for n in nodes
    }
    df = Counter((w for c in counts.values() for w in c))
    total = len(nodes)
    vectors = {
        i: {w: (1 + math.log(v)) * math.log(1 + total / (1 + df[w])) for w, v in c.items()}
        for i, c in counts.items()
    }
    norms = {i: math.sqrt(sum((v * v for v in c.values()))) for i, c in vectors.items()}
    existing = {frozenset((e["source"], e["target"])) for e in edges}
    proposals = {}
    ids = list(counts)
    for a in ids:
        ranked = []
        for b in ids:
            if a == b or frozenset((a, b)) in existing or (not norms[a] * norms[b]):
                continue
            shared = vectors[a].keys() & vectors[b].keys()
            terms = sorted(shared, key=lambda w: (-vectors[a][w] * vectors[b][w], w))
            if len(terms) < 2:
                continue
            score = sum((vectors[a][w] * vectors[b][w] for w in terms)) / (norms[a] * norms[b])
            if score >= threshold:
                ranked.append((score, b, terms[:5]))
        for score, b, terms in sorted(ranked, reverse=True)[:top]:
            x, y = sorted((a, b))
            proposals[x, y] = {
                "source": x,
                "target": y,
                "type": "suggested",
                "score": round(score, 3),
                "terms": terms,
            }
    return list(proposals.values())


def build_indexed(client, base_url, with_text=False, max_pages=500, previous=None, root=""):
    previous = previous or {}
    index = {}
    fetched = 0
    reused = 0
    nodes = {}
    edges = []
    bodies = {}
    pending = deque()
    warnings = []
    for space in items(client, "list_spaces", {}):
        sid = space["id"]
        pending.append((space, None))
    while pending:
        space, parent = pending.popleft()
        sid = space["id"]
        iterator = items(
            client,
            "list_child_pages",
            {"page_id": parent, "verbose": True} if parent else {"space_id": sid, "verbose": True},
        )
        for p in iterator:
            i = p["id"]
            if i in nodes:
                continue
            if len(nodes) >= max_pages:
                raise MCPError("Limite de páginas excedido; aumente GRAPH_MAX_PAGES")
            slug = p.get("slugId")
            space_slug = space.get("slug")
            url = (
                base_url.rstrip("/")
                + "/s/"
                + quote(str(space_slug), safe="")
                + "/p/"
                + quote(str(slug), safe="")
                if space_slug and slug
                else ""
            )
            nodes[i] = {
                "id": i,
                "title": p.get("title") or "(Sem título)",
                "space": space.get("name") or sid,
                "url": url,
                "updatedAt": p.get("updatedAt"),
                "slug": slug,
            }
            if parent:
                edges.append({"source": parent, "target": i, "type": "hierarchy"})
            if p.get("hasChildren") is not False:
                pending.append((space, i))
    scoped = (
        retrieval.paths({"nodes": list(nodes.values()), "edges": edges}, root)
        if root in nodes
        else {}
    )
    for i, n in nodes.items():
        old = previous.get(i)
        stamp = n["updatedAt"]
        if (
            stamp
            and old
            and (old.get("updatedAt") == stamp)
            and isinstance(old.get("targets"), list)
            and (not with_text or "body" in old)
        ):
            record = old
            reused += 1
        else:
            targets = [
                p.get("id")
                for p in items(client, "get_backlinks", {"page_id": i, "direction": "outgoing"})
                if p.get("id")
            ]
            record = {"updatedAt": stamp, "targets": targets}
            if with_text:
                page = client.call("get_page", {"page_id": i, "format": "json"})
                record["body"] = doc_text(page.get("content"))[:100000]
            fetched += 1
        if i in scoped:
            if record.get("indexed_title") != n["title"]:
                page = client.call(
                    "get_page", {"page_id": i, "format": "markdown", "max_chars": 2000000}
                )
                if (
                    page.get("id") != i
                    or "content" not in page
                    or page.get("truncated")
                    or page.get("next_offset") is not None
                    or (stamp and page.get("updatedAt") != stamp)
                ):
                    raise MCPError("Incomplete or stale Markdown")
                content = page.get("content")
                if content is not None and not isinstance(content, str):
                    raise MCPError("Invalid Markdown")
                record = {**record, "_markdown": content or "", "indexed_title": n["title"]}
        elif "indexed_title" in record:
            record = {k: v for k, v in record.items() if k != "indexed_title"}
        index[i] = record
        for target in record["targets"]:
            if target in nodes and target != i:
                edges.append({"source": i, "target": target, "type": "link"})
        if with_text:
            bodies[i] = record["body"]
    edges = list({(e["source"], e["target"], e["type"]): e for e in edges}.values())
    graph = {
        "nodes": list(nodes.values()),
        "edges": edges + correlations(list(nodes.values()), bodies, edges),
        "mode": "live",
        "correlation": "text" if with_text else "title",
        "warnings": warnings,
    }
    return (graph, index, {"fetched": fetched, "reused": reused})


def build(client: MCP, base_url: str, with_text: bool = False, max_pages: int = 500) -> dict:
    return build_indexed(client, base_url, with_text, max_pages)[0]


def demo() -> dict:
    names = [
        "Infrastructure",
        "Gateway / OpenWrt",
        "Application server",
        "WireGuard VPN",
        "IPv6 / firewall",
        "Incidente PPPoE",
        "Monitoramento VPN WireGuard",
        "Validação firewall IPv6",
        "DNS AdGuard",
    ]
    ns = [
        {"id": str(i), "title": n, "space": "Infrastructure (demo)", "url": ""}
        for i, n in enumerate(names)
    ]
    es = [
        {"source": str(a), "target": str(b), "type": t}
        for a, b, t in [
            (0, 1, "hierarchy"),
            (0, 2, "hierarchy"),
            (0, 8, "hierarchy"),
            (1, 3, "link"),
            (1, 4, "link"),
            (1, 5, "link"),
            (2, 6, "link"),
            (4, 7, "link"),
            (1, 8, "link"),
        ]
    ]
    return {
        "nodes": ns,
        "edges": es + correlations(ns, {}, es),
        "mode": "demo",
        "correlation": "title",
        "warnings": [],
    }

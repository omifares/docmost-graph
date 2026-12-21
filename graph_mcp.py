"""Minimal stdio MCP endpoint for graph tools, separate from the upstream document tools."""

import json
import sys
from cache import Store, read_settings, neighborhood

TOOLS = [
    {
        "name": "get_document_graph",
        "description": "Read the document graph. Suggested edges are lexical similarity, not verified facts.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"readOnlyHint": True},
    },
    {
        "name": "get_related_documents",
        "description": "Read explicit links, hierarchy and lexical suggestions incident to a page UUID.",
        "inputSchema": {
            "type": "object",
            "properties": {"page_id": {"type": "string", "minLength": 1}},
            "required": ["page_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True},
    },
]


def get_graph() -> dict:
    snap = Store(read_settings(), readonly=True).read()
    if not snap:
        raise RuntimeError("Graph cache not initialized; start the HTTP service")
    return {**snap["graph"], "revision": snap["revision"], "synced": snap["synced"]}


def dispatch(method: str, params: dict) -> dict:
    if method == "initialize":
        return {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "docmost-graph", "version": "0.10.0"},
        }
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": TOOLS}
    if method != "tools/call":
        raise LookupError(method)
    name = params.get("name")
    args = params.get("arguments", {})
    if name not in ("get_document_graph", "get_related_documents"):
        raise ValueError("Unknown tool")
    if (
        not isinstance(args, dict)
        or (name == "get_document_graph" and args)
        or (
            name == "get_related_documents"
            and (
                set(args) != {"page_id"}
                or not isinstance(args["page_id"], str)
                or (not args["page_id"])
            )
        )
    ):
        raise ValueError("Invalid arguments")
    try:
        g = get_graph()
        if name == "get_related_documents":
            g = neighborhood(g, args["page_id"])
            center = g["center"]
            g["edges"] = [e for e in g["edges"] if center in (str(e["source"]), str(e["target"]))]
        return {"content": [{"type": "text", "text": json.dumps(g, ensure_ascii=False)}]}
    except Exception:
        return {
            "isError": True,
            "content": [
                {
                    "type": "text",
                    "text": "Graph unavailable or page not accessible. Inspect service logs.",
                }
            ],
        }


def main() -> None:
    for line in sys.stdin:
        try:
            r = json.loads(line)
        except ValueError:
            print(
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": None,
                        "error": {"code": -32700, "message": "Parse error"},
                    }
                ),
                flush=True,
            )
            continue
        if not isinstance(r, dict):
            continue
        if "id" not in r:
            continue
        reply = {"jsonrpc": "2.0", "id": r["id"]}
        try:
            reply["result"] = dispatch(r.get("method"), r.get("params") or {})
        except LookupError:
            reply["error"] = {"code": -32601, "message": "Method not found"}
        except (ValueError, TypeError, AttributeError):
            reply["error"] = {"code": -32602, "message": "Invalid params"}
        print(json.dumps(reply, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()

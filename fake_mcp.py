"""Fixture implementing the MCP tool contract, not a substitute for real integration."""

import json
import os
import sys

assert os.environ.get("DOCMOST_READ_ONLY") == "true"
for line in sys.stdin:
    req = json.loads(line)
    if "id" not in req:
        continue
    if req["method"] == "initialize":
        result = {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "fixture", "version": "1"},
        }
    else:
        t = req["params"]["name"]
        a = req["params"]["arguments"]
        if t == "list_spaces":
            result = (
                {"items": [{"id": "s", "slug": "general", "name": "General"}]}
                if not a.get("cursor")
                else {"items": []}
            )
            if not a.get("cursor"):
                result["meta"] = {"nextCursor": "second"}
        elif t == "list_child_pages":
            if a.get("space_id"):
                result = {
                    "items": [
                        {
                            "id": "a",
                            "title": "Gateway VPN WireGuard",
                            "slugId": "gateway",
                            "hasChildren": True,
                        },
                        {
                            "id": "c",
                            "title": "Monitoramento VPN WireGuard",
                            "slugId": "monitor",
                            "hasChildren": False,
                        },
                    ]
                }
            else:
                result = {
                    "items": [
                        {"id": "b", "title": "Firewall", "slugId": "firewall", "hasChildren": False}
                    ]
                }
        elif t == "get_backlinks":
            result = {"items": [{"id": "b"}, {"id": "hidden"}] if a["page_id"] == "a" else []}
        elif t == "get_page":
            result = {
                "content": {
                    "type": "doc",
                    "content": [
                        {
                            "type": "paragraph",
                            "content": [{"type": "text", "text": "wireguard vpn"}],
                        }
                    ],
                }
            }
        else:
            raise ValueError(t)
        result = {"content": [{"type": "text", "text": json.dumps(result)}]}
    print(json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": result}), flush=True)

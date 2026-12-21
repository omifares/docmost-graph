import json
import tempfile
import unittest
from pathlib import Path
from contextlib import closing
from test_auth import server
from cache import Store, read_settings
from graph import build_indexed, MCPError
from retrieval import retrieve, split_sections


class Client:
    def __init__(self):
        self.stamp = "v1"
        self.calls = []
        self.visible = True
        self.body = (
            "## Segmentação\nFirewall do Rigel\n## Matriz de fluxos autorizados\nWireGuard\n"
        )
        self.truncated = False

    def call(self, name, args):
        if name == "list_spaces":
            return {"items": [{"id": "private"}]}
        if name == "list_child_pages":
            if "page_id" not in args:
                return {
                    "items": [
                        {"id": "root", "title": "Orion", "updatedAt": "v1"},
                        {
                            "id": "other",
                            "title": "Segurança",
                            "updatedAt": "v1",
                            "hasChildren": False,
                        },
                    ]
                }
            return {
                "items": [
                    {
                        "id": "sec",
                        "title": "Segurança",
                        "updatedAt": self.stamp,
                        "hasChildren": False,
                    }
                ]
                if self.visible
                else []
            }
        if name == "get_backlinks":
            return {"items": [{"id": "other"}]}
        assert name == "get_page"
        i = args["page_id"]
        self.calls.append(i)
        return {
            "id": i,
            "updatedAt": self.stamp if i == "sec" else "v1",
            "content": self.body if i == "sec" else "Orion",
            "truncated": self.truncated,
        }


class Retrieval(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.settings = dict(read_settings(), data_dir=Path(t.name), root="root")
        self.store = Store(self.settings)
        self.client = Client()
        self.sync()

    def sync(self):
        old = self.store.read(index=True)
        g, i, c = build_indexed(
            self.client, "http://example", previous=old["index"] if old else {}, root="root"
        )
        self.store.write(g, i, c, not old, old)

    def search(self, q, **kw):
        return retrieve(self.store, dict(query=q, **kw))["sections"]

    def test_scope(self):
        self.assertEqual(self.client.calls, ["root", "sec"])
        self.assertEqual(
            self.search("Nova regra de firewall no Rigel para Ollama")[0]["heading"],
            "## Segmentação",
        )
        self.assertEqual(self.search("segmentacao")[0]["path"], ["Orion", "Segurança"])
        with self.assertRaises(KeyError):
            self.search("segurança", root="other")
        self.assertFalse(self.search("wireguard", root="sec")[0]["truncated"])
        self.assertEqual(self.search("inexistente"), [])
        self.assertEqual(self.search('") OR "wireguard')[0]["page_id"], "sec")

    def test_incremental(self):
        self.sync()
        self.assertEqual(len(self.client.calls), 2)
        self.assertNotIn("_markdown", self.store.read(index=True)["index"]["sec"])
        old = self.search("wireguard")[0]
        self.client.body = self.client.body.replace("Firewall", "VPN")
        self.client.stamp = "v2"
        self.sync()
        self.assertEqual(self.client.calls, ["root", "sec", "sec"])
        self.assertEqual(self.search("firewall"), [])
        self.assertEqual(self.search("wireguard")[0]["hash"], old["hash"])
        self.assertEqual(self.search("vpn")[0]["updatedAt"], "v2")
        self.client.visible = False
        self.sync()
        self.assertEqual(self.search("wireguard"), [])

    def test_failure(self):
        self.client.truncated = True
        self.client.stamp = "v2"
        with self.assertRaises(MCPError):
            self.sync()
        self.assertTrue(self.search("firewall"))

    def test_sections(self):
        self.client.body = "Intro\n## A\n~~~mermaid\n# ignore\n~~~\n### B\n123456\n### B\nsecond"
        self.client.stamp = "v2"
        self.sync()
        rows = retrieve(self.store, {}, page="sec")["sections"]
        self.assertEqual(len(rows), 4)
        self.assertNotEqual(rows[2]["section_id"], rows[3]["section_id"])
        self.assertEqual(rows[2]["headings"], ["## A", "### B"])
        self.assertEqual(
            retrieve(self.store, {"offset": 2, "max_chars": 3}, section=rows[2]["section_id"])[
                "sections"
            ][0]["content"],
            "345",
        )
        self.assertEqual(len(list(split_sections("## A\n```\n# fake\n```"))), 1)

    def test_ip_and_offset(self):
        self.client.stamp = "v2"
        self.client.body = "## IP\n192.168.1.145\n## IP\n192.168.1.146"
        self.sync()
        rows = self.search("192.168.1.145")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["content"].strip(), "192.168.1.145")
        sid = rows[0]["section_id"]
        first = retrieve(self.store, {"max_chars": 5}, section=sid)["sections"][0]
        rest = retrieve(self.store, {"offset": first["next_offset"]}, section=sid)["sections"][0]
        self.assertEqual(first["content"] + rest["content"], rows[0]["content"])
        self.assertIsNone(rest["next_offset"])

    def test_limits(self):
        with self.assertRaises(ValueError):
            self.search("firewall", max_sections=True)
        self.assertLessEqual(
            sum(len(x["content"]) for x in self.search("seguranca", max_tokens=2)), 6
        )

    def test_migration(self):
        self.store.update_preferences("full", "update", {"labels": False})
        off = Store(dict(self.settings, root=""))
        with closing(off.connect()) as db:
            self.assertFalse(
                db.execute("SELECT name FROM sqlite_master WHERE name='section_fts'").fetchone()
            )
        self.assertFalse(off.preferences("full")["preferences"]["labels"])
        self.assertIsNone(Store(self.settings).read())

    def test_http(self):
        key = "x" * 40
        with server(GRAPH_CONTEXT_ROOT="0", GRAPH_CONTEXT_KEY=key) as request:
            headers = {"X-Graph-Key": key, "Content-Type": "application/json"}
            self.assertEqual(request("/api/search?q=VPN")[0], 403)
            self.assertEqual(
                request("/api/context", method="POST", headers=headers, body="{}")[0], 400
            )
            status, _, body = request(
                "/api/context", method="POST", headers=headers, body='{"query":"Gateway"}'
            )
            self.assertEqual(status, 200, body)
            sid = json.loads(body)["sections"][0]["section_id"]
            for path in ("/api/search?q=Gateway", "/api/pages/0/sections", "/api/sections/" + sid):
                self.assertEqual(request(path, headers=headers)[0], 200)

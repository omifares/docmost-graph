import json
import tempfile
import unittest
from pathlib import Path
from contextlib import closing
from test_auth import server
from cache import Store, read_settings
from graph import build_indexed, MCPError
from retrieval import diversify, retrieve, split_sections


class Client:
    def __init__(self):
        self.stamp = "v1"
        self.calls = []
        self.visible = True
        self.body = (
            "## Segmentação\nFirewall do Rigel\n## Matriz de fluxos autorizados\nWireGuard\n"
        )
        self.truncated = False
        self.root_body = "Orion"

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
            "content": self.body if i == "sec" else self.root_body,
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

    def test_empty_parent_headings_are_not_search_hits(self):
        self.client.body = "## TLS\n\n### Configuração TLS\nNginx\n### Vazio\n \t\n"
        self.client.stamp = "v2"
        self.sync()
        rows = self.search("TLS")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["heading"], "### Configuração TLS")
        self.assertEqual(self.search("TLS", mode="exact")[0]["section_id"], rows[0]["section_id"])
        # Outlines retain both empty headings for navigation and direct lookup.
        outline = retrieve(self.store, {}, page="sec")["sections"]
        self.assertEqual(len(outline), 3)
        self.assertFalse(
            retrieve(self.store, {}, section=outline[0]["section_id"])["sections"][0][
                "content"
            ].strip()
        )

    def test_exact_identifiers(self):
        self.client.body = (
            "## A\nAllow Minkata Ollama\n"
            "## B\nAllow-Minkata-Ollama-backup\n"
            "## C\nAllow-Minkata-Ollama\n"
            "## D\nALLOW_MINKATA_OLLAMA\n"
            "## E\nMinkata Ollama\n"
            "## F\n192.168.1.145\n"
            "## G\n192.168.1.1450\n"
        )
        self.client.stamp = "v2"
        self.sync()
        self.assertGreater(len(self.search("Allow-Minkata-Ollama")), 1)
        rows = self.search("allow-minkata-ollama", mode="exact")
        self.assertEqual([r["heading"] for r in rows], ["## C"])
        self.assertEqual(self.search("Allow-Rigel-Ollama", mode="exact"), [])
        self.assertEqual(len(self.search("192.168.1.145", mode="exact")), 1)
        self.assertEqual(self.search("Minkata Ollama", mode="exact")[0]["heading"], "## E")
        self.assertEqual(self.search('Allow-"Minkata"-Ollama', mode="exact"), [])

    def test_exact_excerpt_contains_match(self):
        self.client.body = (
            "## Teste\n" + "prefixo " * 1200 + " Allow-Minkata-Ollama " + "sufixo " * 1000
        )
        self.client.stamp = "v2"
        self.sync()
        rows = self.search("Allow-Minkata-Ollama", mode="exact", max_chars=30)
        self.assertIn("Allow-Minkata-Ollama", rows[0]["content"])
        self.assertTrue(rows[0]["truncated"])
        self.assertLessEqual(len(rows[0]["content"]), 30)

    def test_diversification(self):
        rows = [("a", 1), ("a", 2), ("a", 3), ("a", 4), ("b", 5), ("b", 6), ("c", 7)]
        self.assertEqual(
            diversify(rows, 2),
            [("a", 1), ("a", 2), ("b", 5), ("b", 6), ("c", 7), ("a", 3), ("a", 4)],
        )
        self.assertEqual(diversify(rows, 50), rows)
        self.assertEqual(diversify(rows[:4], 1), rows[:4])
        self.client.body = "".join(f"## Firewall {i}\nFirewall Rigel\n" for i in range(8))
        self.client.root_body = "Uma nota sobre firewall."
        self.client.stamp = "v2"
        # Full sync to update the root fixture too.
        g, i, c = build_indexed(self.client, "http://example", root="root")
        self.store.write(g, i, c, True, self.store.read(index=True))
        hits = self.search("firewall", max_sections=3, max_per_page=2)
        self.assertEqual(len({h["page_id"] for h in hits}), 2)
        hits = self.search("firewall", root="sec", max_sections=5, max_per_page=1)
        self.assertEqual(len(hits), 5)

    def test_limits(self):
        for kwargs in (
            {"mode": "unknown"},
            {"max_per_page": 0},
            {"max_per_page": 51},
            {"max_per_page": True},
        ):
            with self.assertRaises(ValueError):
                self.search("firewall", **kwargs)
        with self.assertRaises(ValueError):
            self.search("!!!", mode="exact")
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
            status, _, body = request(
                "/api/search?q=Gateway&mode=exact&max_per_page=1", headers=headers
            )
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body)["mode"], "exact")
            self.assertEqual(json.loads(body)["max_per_page"], 1)
            self.assertEqual(request("/api/search?q=Gateway&mode=invalid", headers=headers)[0], 400)
            self.assertEqual(
                request("/api/search?q=Gateway&max_per_page=0", headers=headers)[0], 400
            )
            status, _, body = request(
                "/api/context",
                method="POST",
                headers=headers,
                body=json.dumps({"query": "Gateway", "mode": "exact", "max_per_page": 1}),
            )
            self.assertEqual(status, 200)
            self.assertTrue(json.loads(body)["sections"])
            for path in ("/api/search?q=Gateway", "/api/pages/0/sections", "/api/sections/" + sid):
                self.assertEqual(request(path, headers=headers)[0], 200)

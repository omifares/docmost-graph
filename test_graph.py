import unittest
import sys
from graph import MCP, build, items, demo, MCPError


class GraphTest(unittest.TestCase):
    def test_real_transport_fixture(self):
        with MCP([sys.executable, "fake_mcp.py"]) as c:
            g = build(c, "https://doc.example.invalid", True, 10)
        self.assertEqual({n["id"] for n in g["nodes"]}, {"a", "b", "c"})
        self.assertIn({"source": "a", "target": "b", "type": "hierarchy"}, g["edges"])
        self.assertIn({"source": "a", "target": "b", "type": "link"}, g["edges"])
        self.assertTrue(any((e["type"] == "suggested" for e in g["edges"])))
        self.assertFalse(any(("hidden" in (e["source"], e["target"]) for e in g["edges"])))
        self.assertTrue(g["nodes"][0]["url"].startswith("https://doc.example.invalid/s/general/p/"))

    def test_limit(self):
        with MCP([sys.executable, "fake_mcp.py"]) as c:
            with self.assertRaises(MCPError):
                build(c, "https://doc.example.invalid", False, 1)

    def test_cursor_cycle(self):
        class Bad:
            def call(self, *_):
                return {"items": [{}], "meta": {"nextCursor": "same"}}

        with self.assertRaises(MCPError):
            list(items(Bad(), "list_spaces", {}))

    def test_demo(self):
        g = demo()
        self.assertEqual(g["mode"], "demo")
        self.assertTrue(any((e["type"] == "suggested" for e in g["edges"])))


if __name__ == "__main__":
    unittest.main()

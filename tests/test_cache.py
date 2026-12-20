import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cache import Store, SyncManager, read_settings, neighborhood
from graph import build_indexed, demo


class Client:
    def __init__(self, stamp="v1", deleted=False):
        self.stamp = stamp
        self.deleted = deleted
        self.calls = []

    def call(self, tool, args):
        self.calls.append((tool, args))
        if tool == "list_spaces":
            return {"items": [{"id": "s", "slug": "space", "name": "Space"}]}
        if tool == "list_child_pages":
            return {
                "items": [
                    {
                        "id": "a",
                        "title": "A",
                        "slugId": "alpha",
                        "updatedAt": self.stamp,
                        "hasChildren": False,
                    }
                ]
                + (
                    []
                    if self.deleted
                    else [
                        {
                            "id": "b",
                            "title": "B",
                            "slugId": "beta",
                            "updatedAt": "v1",
                            "hasChildren": False,
                        }
                    ]
                )
            }
        if tool == "get_backlinks":
            return {"items": [{"id": "b"}] if args["page_id"] == "a" else []}
        if tool == "get_page":
            return {"content": "vpn wireguard"}
        raise AssertionError(tool)


class CacheTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.settings = {
            **read_settings(),
            "data_dir": Path(self.dir.name),
            "url": "https://example.invalid",
            "with_text": True,
            "interval": 0,
            "full_interval": 3600,
        }
        self.store = Store(self.settings)

    def tearDown(self):
        self.dir.cleanup()

    def test_incremental(self):
        g, index, c = build_indexed(Client(), "https://example.invalid", True)
        self.assertEqual(c, {"fetched": 2, "reused": 0})
        c2 = Client("v2")
        g2, idx2, counts = build_indexed(c2, "https://example.invalid", True, previous=index)
        self.assertEqual(counts, {"fetched": 1, "reused": 1})
        self.assertEqual([a["page_id"] for t, a in c2.calls if t == "get_backlinks"], ["a"])
        g3, idx3, counts = build_indexed(
            Client("v2", deleted=True), "https://example.invalid", True, previous=idx2
        )
        self.assertEqual(set(idx3), {"a"})
        self.assertFalse(g3["edges"])

    def test_persist_revision_and_readonly(self):
        g = demo()
        rev = self.store.write(g, {}, {"fetched": 9, "reused": 0}, True, None)
        opened = Store(self.settings, readonly=True)
        snap = opened.read()
        self.assertEqual(snap["revision"], rev)
        self.assertEqual(self.store.write(g, {}, {"fetched": 0, "reused": 9}, False, snap), rev)
        self.assertEqual(neighborhood(snap["graph"], "3")["center"], "3")
        self.assertLess(len(neighborhood(snap["graph"], "3")["nodes"]), len(g["nodes"]))
        self.assertGreaterEqual(
            len(neighborhood(snap["graph"], "3", 2)["nodes"]),
            len(neighborhood(snap["graph"], "3")["nodes"]),
        )
        self.assertIsNone(
            Store({**self.settings, "url": "https://other.invalid"}, readonly=True).read()
        )
        self.assertEqual(opened.read()["revision"], rev)

    # read-only mismatch cannot delete cache
    def test_failure_retains_snapshot(self):
        old = self.store.write(demo(), {}, {}, True, None)

        def fail(_):
            raise RuntimeError("secret must not be shown")

        manager = SyncManager(self.settings, self.store, fail)
        manager.trigger()
        for _ in range(100):
            if not manager.status()["syncing"]:
                break
            time.sleep(0.01)
        st = manager.status()
        self.assertTrue(st["error"])
        self.assertNotIn("secret", st["error"])
        self.assertEqual(st["revision"], old)

    def test_slug(self):
        g, _, _ = build_indexed(Client(), "https://example.invalid")
        self.assertEqual(neighborhood(g, "alpha")["center"], "a")
        with self.assertRaises(KeyError):
            neighborhood(g, "missing")


if __name__ == "__main__":
    unittest.main()

import sys
import unittest
import json
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cache import neighborhood
from test_auth import server


class DepthTest(unittest.TestCase):
    def test_breadth_first_and_disconnected(self):
        g = {
            "nodes": [{"id": str(i)} for i in range(125)] + [{"id": "isolated"}],
            "edges": [
                {"source": str(i), "target": str(i + 1), "type": "hierarchy"} for i in range(124)
            ],
        }
        for depth, n in [(1, 2), (2, 3), (4, 5), (100, 101), ("all", 125)]:
            result = neighborhood(g, "0", depth)
            self.assertEqual(len(result["nodes"]), n)
            self.assertEqual(result["depth"], depth)
            self.assertNotIn("isolated", [x["id"] for x in result["nodes"]])

    def test_http_depth(self):
        with server() as req:
            for _ in range(100):
                status, _, raw = req()
                if status == 200 and json.loads(raw)["ready"]:
                    break
                time.sleep(0.02)
            else:
                self.fail("Demo snapshot not ready")
            for depth in ["1", "2", "4", "100", "all"]:
                code, _, raw = req("/api/graph?page=0&depth=" + depth)
                self.assertEqual(code, 200)
                self.assertEqual(str(json.loads(raw)["depth"]), depth)
            for depth in ["0", "101", "NaN", "-1"]:
                self.assertEqual(req("/api/graph?page=0&depth=" + depth)[0], 400)


if __name__ == "__main__":
    unittest.main()

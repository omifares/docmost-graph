import json
import sys
import tempfile
import unittest
import concurrent.futures
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cache import Store, read_settings, PREFERENCE_DEFAULTS
from test_auth import server


class ServerPreferencesTests(unittest.TestCase):
    def test_database(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = {**read_settings(), "demo": True, "data_dir": Path(tmp)}
            store = Store(settings)
            self.assertFalse(store.preferences("full")["configured"])
            self.assertEqual(store.preferences("full")["preferences"], PREFERENCE_DEFAULTS)
            store.update_preferences("full", "import", {"depth": "100", "repulsion": 220})
            self.assertFalse(store.update_preferences("full", "import", {"depth": "2"})["imported"])
            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                futures = [
                    pool.submit(store.update_preferences, "full", "update", ch)
                    for ch in [
                        {"distance": 150},
                        {"labels": False},
                        {"expandAll": True},
                        {"live": False},
                    ]
                ]
                for f in futures:
                    f.result()
            reopened = Store(settings)
            pref = reopened.preferences("full")["preferences"]
            self.assertEqual(pref["depth"], "100")
            self.assertEqual(pref["repulsion"], 220)
            self.assertEqual(pref["distance"], 150)
            self.assertFalse(pref["labels"])
            self.assertTrue(pref["expandAll"])
            self.assertFalse(pref["live"])
            self.assertFalse(reopened.preferences("embed")["configured"])
            reopened.update_preferences("full", "reset", {})
            self.assertTrue(reopened.preferences("full")["configured"])
            self.assertEqual(reopened.preferences("full")["preferences"], PREFERENCE_DEFAULTS)
            self.assertFalse(
                reopened.update_preferences("full", "import", {"depth": "4"})["imported"]
            )

    def test_http(self):
        with server(GRAPH_AUTH_MODE="none", GRAPH_ALLOWED_HOSTS="graph") as req:
            path = "/api/preferences"
            headers = {"Content-Type": "application/json", "X-Graph-Action": "preferences"}

            def post(changes, action="update", profile="full", h=headers):
                return req(
                    path,
                    method="POST",
                    headers=h,
                    body=json.dumps({"profile": profile, "action": action, "changes": changes}),
                )

            self.assertEqual(req(path)[0], 200)
            self.assertEqual(post({"repulsion": 220})[0], 200)
            self.assertEqual(json.loads(req(path)[2])["preferences"]["repulsion"], 220)
            self.assertEqual(post({"depth": "100"}, h={"Content-Type": "application/json"})[0], 403)
            for bad in [
                {"repulsion": True},
                {"repulsion": 999},
                {"distance": 51},
                {"depth": "101"},
                {"labels": "false"},
                {"secret": "x"},
            ]:
                self.assertEqual(post(bad)[0], 400)
            self.assertEqual(post({}, profile="bad")[0], 400)
            self.assertEqual(req(path + "?profile=bad")[0], 400)
            self.assertEqual(post({"depth": "2"}, action="import")[0], 200)
            self.assertEqual(json.loads(req(path)[2])["preferences"]["depth"], "1")
            self.assertEqual(post({}, action="reset")[0], 200)
            self.assertEqual(json.loads(req(path)[2])["preferences"], PREFERENCE_DEFAULTS)
            self.assertEqual(req(path, host="bad.invalid")[0], 403)

    def test_auth(self):
        with server(GRAPH_PASSWORD="test") as req:
            self.assertEqual(req("/api/preferences")[0], 401)


if __name__ == "__main__":
    unittest.main()

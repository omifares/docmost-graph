import base64
import contextlib
import http.client
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cache import read_settings, Store, SyncManager, scope_key

ROOT = Path(__file__).resolve().parent.parent


@contextlib.contextmanager
def server(**overrides):
    with tempfile.TemporaryDirectory() as tmp:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        env = {
            **os.environ,
            "GRAPH_DEMO": "1",
            "GRAPH_PASSWORD": "",
            "GRAPH_AUTH_MODE": "basic",
            "GRAPH_ALLOWED_HOSTS": "",
            "GRAPH_HOST": "127.0.0.1",
            "GRAPH_PORT": str(port),
            "GRAPH_DATA_DIR": tmp,
            "GRAPH_SYNC_INTERVAL": "0",
            "GRAPH_EMBED_ORIGIN": "https://doc.example.invalid",
            "DOCMOST_URL": "",
            "DOCMOST_PUBLIC_URL": "",
            **overrides,
        }
        proc = subprocess.Popen(
            [sys.executable, "app.py"],
            cwd=ROOT,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        def request(path="/api/status", host="graph", method="GET", headers=None, body=None):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
            try:
                conn.request(method, path, body=body, headers={"Host": host, **(headers or {})})
                res = conn.getresponse()
                return (res.status, dict(res.getheaders()), res.read())
            finally:
                conn.close()

        try:
            for _ in range(60):
                try:
                    request()
                    break
                except OSError:
                    time.sleep(0.05)
            else:
                raise AssertionError("server startup failed")
            yield request
        finally:
            proc.terminate()
            proc.wait(timeout=5)


class AuthTests(unittest.TestCase):
    def test_basic_default(self):
        with server(GRAPH_PASSWORD="test") as req:
            self.assertEqual(req()[0], 401)
            token = "Basic " + base64.b64encode(b"graph:test").decode()
            self.assertEqual(req(headers={"Authorization": token})[0], 200)

    def test_none_allowlist(self):
        with server(GRAPH_AUTH_MODE="none", GRAPH_ALLOWED_HOSTS="graph,localhost,127.0.0.1") as req:
            self.assertEqual(req()[0], 200)
            self.assertEqual(req(host="graph:8080")[0], 200)
            self.assertEqual(req(host="evil.invalid")[0], 403)
            self.assertEqual(req(host="graph@evil.invalid")[0], 403)
            self.assertEqual(req("/api/sync", method="POST")[0], 403)
            self.assertEqual(
                req("/api/sync", method="POST", headers={"X-Graph-Action": "sync"})[0], 202
            )
            self.assertIn(
                "frame-ancestors https://doc.example.invalid",
                req("/embed?page=3")[1]["Content-Security-Policy"],
            )
            self.assertIn("frame-ancestors 'none'", req("/")[1]["Content-Security-Policy"])

    def test_none_requires_allowlist(self):
        env = {
            **os.environ,
            "GRAPH_DEMO": "1",
            "GRAPH_AUTH_MODE": "none",
            "GRAPH_ALLOWED_HOSTS": "",
        }
        run = subprocess.run(
            [sys.executable, "-c", "import app"], cwd=ROOT, env=env, capture_output=True, timeout=5
        )
        self.assertNotEqual(run.returncode, 0)
        self.assertIn(b"GRAPH_ALLOWED_HOSTS", run.stderr)

    def test_public_url(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = {
                **read_settings(),
                "demo": False,
                "url": "http://docmost:3000",
                "public_url": "https://doc.example.invalid",
                "data_dir": Path(tmp),
            }
            self.assertNotEqual(scope_key(s), scope_key({**s, "public_url": ""}))
            mgr = SyncManager(s, Store(s))
            with patch("cache.MCP"), patch("cache.build_indexed") as build:
                mgr.collect({})
                self.assertEqual(build.call_args.args[1], "https://doc.example.invalid")


if __name__ == "__main__":
    unittest.main()

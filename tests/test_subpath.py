"""Browser smoke test with a local reverse proxy stripping /graph/."""

import http.client
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urljoin
from urllib.request import urlopen
from html.parser import HTMLParser

ROOT = Path(__file__).resolve().parent.parent


class Proxy(BaseHTTPRequestHandler):
    def do_GET(self):
        self.forward("GET")

    def do_POST(self):
        self.forward("POST")

    def forward(self, method):
        if not self.path.startswith("/graph/"):
            self.send_error(404)
            return
        conn = http.client.HTTPConnection("127.0.0.1", self.server.graph_port, timeout=5)
        try:
            headers = {"Host": "graph"}
            for k in ("Content-Type", "X-Graph-Action"):
                if k in self.headers:
                    headers[k] = self.headers[k]
            body = (
                self.rfile.read(int(self.headers.get("Content-Length", "0")))
                if method == "POST"
                else None
            )
            conn.request(method, self.path[len("/graph") :], body=body, headers=headers)
            r = conn.getresponse()
            body = r.read()
            self.send_response(r.status)
            for k, v in r.getheaders():
                if k.lower() not in ("server", "date", "connection", "transfer-encoding"):
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)
        finally:
            conn.close()

    def log_message(self, *args):
        pass


class SubpathTest(unittest.TestCase):
    def test_proxy(self):
        import socket

        with tempfile.TemporaryDirectory() as tmp:
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                port = s.getsockname()[1]
            proxy = ThreadingHTTPServer(("127.0.0.1", 0), Proxy)
            proxy.graph_port = port
            threading.Thread(target=proxy.serve_forever, daemon=True).start()
            origin = f"http://127.0.0.1:{proxy.server_port}"
            env = {
                **os.environ,
                "GRAPH_DEMO": "1",
                "GRAPH_AUTH_MODE": "none",
                "GRAPH_ALLOWED_HOSTS": "graph",
                "GRAPH_PASSWORD": "",
                "GRAPH_HOST": "127.0.0.1",
                "GRAPH_PORT": str(port),
                "GRAPH_DATA_DIR": tmp,
                "GRAPH_SYNC_INTERVAL": "0",
                "GRAPH_EMBED_ORIGIN": origin,
            }
            proc = subprocess.Popen(
                [sys.executable, "app.py"], cwd=ROOT, env=env, stdout=subprocess.DEVNULL
            )
            try:
                for _ in range(70):
                    try:
                        c = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
                        c.request("GET", "/api/status", headers={"Host": "graph"})
                        r = c.getresponse()
                        b = r.read()
                        c.close()
                        if r.status == 200 and b'"ready": true' in b:
                            break
                    except OSError:
                        pass
                    time.sleep(0.05)
                else:
                    raise AssertionError("Demo did not start")

                class Resources(HTMLParser):
                    def __init__(self):
                        super().__init__()
                        self.urls = []

                    def handle_starttag(self, tag, attrs):
                        a = dict(attrs)
                        if tag == "script" and "src" in a:
                            self.urls.append(a["src"])
                        if tag == "link" and a.get("rel") == "stylesheet":
                            self.urls.append(a["href"])

                for path in ["/graph/", "/graph/embed?page=3&depth=1"]:
                    url = origin + path
                    with urlopen(url) as response:
                        self.assertEqual(response.status, 200)
                        parser = Resources()
                        parser.feed(response.read().decode())
                    self.assertEqual(len(parser.urls), 7)
                    for res in parser.urls:
                        target = urljoin(url, res)
                        self.assertTrue(target.startswith(origin + "/graph/"))
                        with urlopen(target) as response:
                            self.assertEqual(response.status, 200)
                with urlopen(origin + "/graph/api/graph?page=3&depth=1") as response:
                    import json

                    self.assertEqual(json.load(response)["center"], "3")
                # The browser test is optional on hosts with Chromium installed.
                if os.getenv("GRAPH_TEST_CHROMIUM"):
                    from playwright.sync_api import sync_playwright

                    with sync_playwright() as p:
                        browser = p.chromium.launch(
                            executable_path=os.getenv("GRAPH_TEST_CHROMIUM", "/usr/bin/chromium"),
                            args=["--no-sandbox", "--disable-dev-shm-usage"],
                        )
                        page = browser.new_page()
                        errors = []
                        requests = []
                        page.on("pageerror", lambda e: errors.append(str(e)))
                        page.on("request", lambda r: requests.append(r.url))
                        page.goto(origin + "/graph/")
                        page.locator("#stats").filter(has_text="9 documentos").wait_for(
                            timeout=15000
                        )
                        page.locator(".view-settings summary").click()
                        self.assertTrue(page.locator("#view-depth").is_visible())
                        page.locator("#view-expand-all").check()
                        self.assertTrue(page.locator("#view-expand-all").is_checked())
                        page.locator("#view-repulsion").fill("220")
                        self.assertEqual(page.locator("#repulsion-value").inner_text(), "220")
                        page.locator("#view-distance").fill("150")
                        page.locator("#view-depth").fill("4")
                        page.locator("#view-depth").press("Tab")
                        page.locator("#preferences-status").filter(
                            has_text="Salvo no servidor."
                        ).wait_for(timeout=15000)
                        page.reload()
                        page.locator("#stats").filter(has_text="documentos").wait_for(timeout=15000)
                        self.assertTrue(page.locator("#view-expand-all").is_checked())
                        self.assertEqual(page.locator("#view-depth").input_value(), "4")
                        self.assertEqual(page.locator("#repulsion-value").inner_text(), "220")
                        self.assertEqual(page.locator("#distance-value").inner_text(), "150%")
                        page.goto(origin + "/graph/?depth=2&expand=progressive")
                        page.locator("#stats").filter(has_text="documentos").wait_for(timeout=15000)
                        self.assertEqual(page.locator("#view-depth").input_value(), "2")
                        self.assertFalse(page.locator("#view-expand-all").is_checked())
                        page.goto(origin + "/graph/")
                        page.locator("#stats").filter(has_text="documentos").wait_for(timeout=15000)
                        self.assertEqual(page.locator("#view-depth").input_value(), "4")
                        self.assertTrue(page.locator("#view-expand-all").is_checked())
                        page.locator("#reset-physics").click()
                        self.assertEqual(page.locator("#repulsion-value").inner_text(), "140")
                        page.locator("#reset-preferences").click()
                        page.wait_for_load_state("domcontentloaded")
                        page.locator("#stats").filter(has_text="documentos").wait_for(timeout=15000)
                        page.locator(".view-settings summary").click()
                        self.assertFalse(page.locator("#view-expand-all").is_checked())
                        self.assertEqual(page.locator("#view-depth").input_value(), "1")
                        page.goto(origin + "/graph/embed?page=3&depth=1")
                        page.locator("#stats").filter(has_text="2 documentos").wait_for(
                            timeout=15000
                        )
                        self.assertTrue(page.locator("header").is_hidden())
                        self.assertTrue(page.locator("#center-page").is_visible())
                        self.assertTrue(page.locator(".sidebar").is_hidden())
                        self.assertTrue(
                            page.locator("#embed-full")
                            .get_attribute("href")
                            .startswith(origin + "/graph/?")
                        )
                        page.goto(origin + "/graph/embed?page=0&depth=100&expand=all&theme=light")
                        page.locator("#stats").filter(has_text="9 documentos").wait_for(
                            timeout=15000
                        )
                        self.assertTrue(
                            page.locator("html").evaluate(
                                "e => e.classList.contains('embed-light')"
                            )
                        )
                        page.locator("#expand-all").click()
                        self.assertEqual(
                            page.locator("#expand-all").get_attribute("aria-pressed"), "false"
                        )
                        page.goto(origin + "/graph/embed?page=3&labels=0&controls=0")
                        page.locator("#stats").filter(has_text="2 documentos").wait_for(
                            timeout=15000
                        )
                        self.assertTrue(page.locator(".toolbar").is_hidden())
                        self.assertFalse(page.locator("#labels").is_checked())
                        self.assertTrue(any(("/graph/api/graph?" in r for r in requests)))
                        self.assertFalse(any((r.startswith(origin + "/api/") for r in requests)))
                        self.assertFalse(errors, errors)
                        browser.close()
            finally:
                proc.terminate()
                proc.wait(timeout=5)
                proxy.shutdown()
                proxy.server_close()


if __name__ == "__main__":
    unittest.main()

"""Run against a local demo; verifies embedding, live revisions and no sync on GET."""

import os
import sys
import time
import tempfile
import threading
import subprocess
import json
import urllib.request
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cache import Store, read_settings
from graph import demo

ROOT = Path(__file__).resolve().parent.parent


class Parent(BaseHTTPRequestHandler):
    def do_GET(self):
        content = f'<html><body><iframe src="http://127.0.0.1:{self.server.graph_port}/embed?page=3&minimal=0" width="650" height="470"></iframe></body></html>'.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, *args):
        pass


def main():
    with tempfile.TemporaryDirectory() as tmp:
        parent = ThreadingHTTPServer(("127.0.0.1", 0), Parent)
        import socket

        with socket.socket() as sk:
            sk.bind(("127.0.0.1", 0))
            port = sk.getsockname()[1]
        parent.graph_port = port
        threading.Thread(target=parent.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{port}"
        origin = f"http://127.0.0.1:{parent.server_port}"
        env = {
            **os.environ,
            "GRAPH_DEMO": "1",
            "GRAPH_PASSWORD": "",
            "GRAPH_HOST": "127.0.0.1",
            "GRAPH_PORT": str(port),
            "GRAPH_DATA_DIR": tmp,
            "GRAPH_SYNC_INTERVAL": "0",
            "GRAPH_EMBED_ORIGIN": origin,
        }
        proc = subprocess.Popen([sys.executable, "app.py"], cwd=ROOT, env=env)

        def api(path):
            return json.load(urllib.request.urlopen(base + path, timeout=2))

        try:
            for _ in range(80):
                try:
                    st = api("/api/status")
                    if st["ready"]:
                        break
                except OSError:
                    pass
                time.sleep(0.1)
            else:
                raise AssertionError("Demo failed to initialize")
            first = st["synced"]
            assert len(api("/api/graph")["nodes"]) == 9
            assert api("/api/graph?page=3")["center"] == "3"
            assert api("/api/status")["synced"] == first
            # Only /embed has the explicit ancestor origin.
            for path, expected in [
                ("/", "frame-ancestors 'none'"),
                ("/embed?page=3", "frame-ancestors " + origin),
            ]:
                assert (
                    expected
                    in urllib.request.urlopen(base + path).headers["Content-Security-Policy"]
                )
            with sync_playwright() as p:
                b = p.chromium.launch(
                    executable_path=os.getenv("GRAPH_TEST_CHROMIUM"),
                    args=["--no-sandbox", "--disable-dev-shm-usage"],
                )
                page = b.new_page(viewport={"width": 1200, "height": 900})
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
                page.route(
                    "**/app.js",
                    lambda route: route.fulfill(
                        content_type="text/javascript",
                        body=(ROOT / "web/app.js")
                        .read_text()
                        .replace(
                            "fg=new ForceGraph(graph)",
                            "fg=window.__testGraph=new ForceGraph(graph)",
                        ),
                    ),
                )
                page.goto(origin)
                frame = page.frame_locator("iframe")
                frame.locator("#graph-title").filter(has_text="WireGuard VPN").wait_for(
                    timeout=12000
                )
                assert frame.locator(".sidebar").is_hidden()
                assert frame.locator("#stats").inner_text().startswith("2 documentos"), (
                    frame.locator("#stats").inner_text()
                )
                # Emulate a successful new sync with an updated page and explicit connection.
                settings = {**read_settings(), "demo": True, "data_dir": Path(tmp), "interval": 0}
                store = Store(settings)
                previous = store.read()
                g = demo()
                for n in g["nodes"]:
                    if n["id"] == "3":
                        n["title"] = "WireGuard VPN revisado"
                g["nodes"].append(
                    {"id": "10", "title": "Novo documento", "space": "Teste", "url": ""}
                )
                g["edges"].append({"source": "3", "target": "10", "type": "link"})
                store.write(g, {}, {"fetched": 1, "reused": 9}, False, previous)
                frame.locator("#graph-title").filter(has_text="WireGuard VPN revisado").wait_for(
                    timeout=15000
                )
                frame.locator("#stats").filter(has_text="3 documentos").wait_for(timeout=10000)
                frame.locator("#live").uncheck()
                g["nodes"][-1]["title"] = "Alteração com live desligado"
                store.write(g, {}, {"fetched": 1, "reused": 9}, False, store.read())
                page.wait_for_timeout(5500)
                assert frame.locator("#list").inner_text().find("Alteração com live desligado") < 0
                frame.locator("#live").check()
                frame.locator("#list button").filter(
                    has_text="Alteração com live desligado"
                ).wait_for(state="attached", timeout=10000)
                # Seven direct children, one grandchild outside the original depth=1 payload.
                for i in range(7):
                    g["nodes"].append(
                        {
                            "id": str(100 + i),
                            "title": "Filho " + str(i),
                            "space": "Teste",
                            "url": "",
                        }
                    )
                    g["edges"].append({"source": "3", "target": str(100 + i), "type": "hierarchy"})
                g["nodes"].append({"id": "200", "title": "Neto", "space": "Teste", "url": ""})
                g["edges"].append({"source": "100", "target": "200", "type": "hierarchy"})
                store.write(g, {}, {"fetched": 8, "reused": 10}, False, store.read())
                frame.locator("#stats").filter(has_text="6 documentos").wait_for(timeout=12000)
                f = next((f for f in page.frames if "/embed?" in f.url))
                assert (
                    f.evaluate(
                        "() => window.__testGraph.graphData().nodes.filter(n=>Number(n.id)>=100).length"
                    )
                    == 3
                )

                def click_node(identifier):
                    for _ in range(30):
                        coords = f.evaluate(
                            "id=>{const g=window.__testGraph,n=g.graphData().nodes.find(n=>n.id===id);if(!n)return null;return g.graph2ScreenCoords(n.x,n.y)}",
                            identifier,
                        )
                        if not coords:
                            page.wait_for_timeout(150)
                            continue
                        box = frame.locator("#graph").bounding_box()
                        page.mouse.move(box["x"] + coords["x"], box["y"] + coords["y"])
                        page.wait_for_timeout(100)
                        if frame.locator("#tooltip").is_visible():
                            title = f.evaluate(
                                "id=>window.__testGraph.graphData().nodes.find(n=>n.id===id).title",
                                identifier,
                            )
                            if frame.locator("#tooltip").inner_text().split(" · ")[0] == title:
                                page.mouse.click(box["x"] + coords["x"], box["y"] + coords["y"])
                                return
                    raise AssertionError("Could not click " + identifier)

                frame.locator("#fit").click()
                page.wait_for_timeout(300)
                click_node("3")
                frame.locator("#stats").filter(has_text="9 documentos").wait_for(timeout=5000)
                frame.locator("#fit").click()
                page.wait_for_timeout(300)
                click_node("100")
                frame.locator("#stats").filter(has_text="10 documentos").wait_for(timeout=6000)
                assert f.evaluate(
                    "() => window.__testGraph.graphData().nodes.some(n=>n.id==='200')"
                )
                print(
                    "Iframe: 3 children initially, 3 more on click, deeper branch retrieved from cache PASS"
                )
                assert not errors, errors
                print("Iframe, live revision, live toggle and persisted GET: PASS")
                b.close()
        finally:
            proc.terminate()
            proc.wait(timeout=5)
            parent.shutdown()


if __name__ == "__main__":
    main()

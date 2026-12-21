import retrieval
import os
import json
import base64
import hmac
import re
import ipaddress
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from cache import Store, SyncManager, read_settings, neighborhood

BASE = Path(__file__).parent / "web"
SETTINGS = read_settings()
CONTEXT_KEY = os.getenv("GRAPH_CONTEXT_KEY", "")
if SETTINGS["root"] and (
    len(CONTEXT_KEY) < 32 or not CONTEXT_KEY.isascii() or not CONTEXT_KEY.isprintable()
):
    raise SystemExit(
        "GRAPH_CONTEXT_ROOT requires GRAPH_CONTEXT_KEY (32+ printable ASCII characters)"
    )
DEMO = SETTINGS["demo"]
SECRET = os.getenv("GRAPH_PASSWORD", "")
USER = os.getenv("GRAPH_USER", "graph")
HOST = os.getenv("GRAPH_HOST", "127.0.0.1")
PORT = int(os.getenv("GRAPH_PORT", "8080"))
URL = SETTINGS["url"]
AUTH_MODE = os.getenv("GRAPH_AUTH_MODE", "basic").strip().lower()


def valid_url(value: str) -> bool:
    try:
        u = urlsplit(value)
        u.port
        return (
            u.scheme in ("http", "https")
            and bool(u.hostname)
            and (not (u.username or u.password or u.query or u.fragment))
            and (not any((c.isspace() for c in value)))
        )
    except ValueError:
        return False


def valid_host(host: str) -> bool:
    if re.fullmatch("[a-z0-9][a-z0-9.-]*", host):
        return True
    try:
        return ipaddress.ip_address(host).version == 6
    except ValueError:
        return False


ALLOWED_HOSTS = {
    h.strip().lower() for h in os.getenv("GRAPH_ALLOWED_HOSTS", "").split(",") if h.strip()
}
if AUTH_MODE not in ("basic", "none"):
    raise SystemExit("GRAPH_AUTH_MODE deve ser basic ou none")
if not DEMO and (not valid_url(URL)):
    raise SystemExit("Defina DOCMOST_URL HTTP(S); ou GRAPH_DEMO=1")
if SETTINGS["public_url"] and (not valid_url(SETTINGS["public_url"])):
    raise SystemExit("DOCMOST_PUBLIC_URL deve ser HTTP(S)")
if AUTH_MODE == "basic" and (not DEMO) and (not SECRET):
    raise SystemExit("Defina GRAPH_PASSWORD para GRAPH_AUTH_MODE=basic")
if any((not valid_host(h) for h in ALLOWED_HOSTS)) or (AUTH_MODE == "none" and (not ALLOWED_HOSTS)):
    raise SystemExit(
        "Defina GRAPH_ALLOWED_HOSTS com nomes exatos, sem portas ou wildcards, para modo none"
    )


def request_host(headers) -> str | None:
    hosts = headers.get_all("Host", [])
    if len(hosts) != 1:
        return None
    value = hosts[0]
    if not value or any((c.isspace() or c in "/?#@,\\" for c in value)):
        return None
    try:
        u = urlsplit("//" + value)
        u.port
        return u.hostname.lower() if u.hostname and valid_host(u.hostname.lower()) else None
    except ValueError:
        return None


EMBED = os.getenv("GRAPH_EMBED_ORIGIN", "").rstrip("/")
if EMBED:
    u = urlsplit(EMBED)
    if (
        u.scheme not in ("http", "https")
        or not u.hostname
        or u.username
        or u.password
        or u.path
        or u.query
        or u.fragment
        or any((c.isspace() or c in ";'*\"" for c in EMBED))
    ):
        raise SystemExit(
            "GRAPH_EMBED_ORIGIN deve ser uma origem HTTP(S) exata, sem caminho ou wildcard"
        )
CSP = "default-src 'self'; script-src 'self'; style-src 'self' 'sha256-jtRRMYY2VbEXuBKbHvqM1/fPT8vazFrEooXdvwUK4y8=' 'sha256-9xjtvxMT1ApHlgn9ohbh2FNfvK5Tqtzy94BjfXBeMSY=' 'sha256-47DEQpj8HBSa+/TImW+5JCeuQeRkm5NMpJWZG3hSuFU='; object-src 'none'; base-uri 'none'; frame-ancestors "
STORE = None
SYNC = None


class Handler(BaseHTTPRequestHandler):
    def send_data(self, status: int, data: bytes, mime: str, embed: bool = False) -> None:
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", CSP + (EMBED if embed and EMBED else "'none'"))
        self.end_headers()
        self.wfile.write(data)

    def json(self, status, value):
        self.send_data(
            status,
            json.dumps(value, ensure_ascii=False).encode(),
            "application/json; charset=utf-8",
        )

    def authorized(self) -> bool:
        if ALLOWED_HOSTS and request_host(self.headers) not in ALLOWED_HOSTS:
            self.json(403, {"error": "Host não autorizado"})
            return False
        if AUTH_MODE == "none":
            return True
        if not SECRET:
            return DEMO
        expected = "Basic " + base64.b64encode((USER + ":" + SECRET).encode()).decode()
        if hmac.compare_digest(self.headers.get("Authorization", "").encode(), expected.encode()):
            return True
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="Docmost Graph"')
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        return False

    def context(self, u, post=False):
        if not STORE.root:
            return self.json(404, {"error": "Context disabled"})
        keys = self.headers.get_all("X-Graph-Key", [])
        if len(keys) != 1 or not hmac.compare_digest(keys[0].encode(), CONTEXT_KEY.encode()):
            return self.json(403, {"error": "Invalid Graph key"})
        try:
            page = section = None
            if post:
                if self.headers.get_content_type() != "application/json":
                    return self.json(415, {"error": "Use JSON"})
                lengths = self.headers.get_all("Content-Length", [])
                if (
                    len(lengths) != 1
                    or "Transfer-Encoding" in self.headers
                    or not 0 < int(lengths[0]) <= 8192
                ):
                    raise ValueError()
                args = json.loads(self.rfile.read(int(lengths[0])))
            else:
                args = dict(parse_qs(u.query, keep_blank_values=True, max_num_fields=10))
                if any(len(v) != 1 for v in args.values()):
                    raise ValueError()
                args = {k: v[0] for k, v in args.items()}
                for k in ("max_sections", "max_chars", "max_tokens", "offset", "max_per_page"):
                    if k in args:
                        args[k] = int(args[k])
                if u.path == "/api/search":
                    if "q" in args:
                        args["query"] = args.pop("q")
                elif match := re.fullmatch(r"/api/pages/([^/]+)/sections", u.path):
                    page = match[1]
                elif match := re.fullmatch(r"/api/sections/([^/]+)", u.path):
                    section = match[1]
                    args.setdefault("max_chars", 64000)

                else:
                    raise KeyError()
            return self.json(200, retrieval.retrieve(STORE, args, page, section))
        except KeyError:
            return self.json(404, {"error": "Outside index or unknown identifier"})
        except (TypeError, ValueError, RecursionError):
            return self.json(400, {"error": "Invalid query or limits"})
        except (RuntimeError, sqlite3.Error):
            return self.json(503, {"error": "Index unavailable"})

    def do_GET(self):
        if not self.authorized():
            return
        u = urlsplit(self.path)
        path = u.path
        if path == "/api/search" or path.startswith(("/api/pages/", "/api/sections/")):
            return self.context(u)
        if path == "/api/status":
            return self.json(200, SYNC.status())
        if path == "/api/preferences":
            try:
                return self.json(
                    200, STORE.preferences(parse_qs(u.query).get("profile", ["full"])[0])
                )
            except ValueError:
                return self.json(400, {"error": "Perfil inválido"})
            except sqlite3.Error:
                return self.json(503, {"error": "Preferências indisponíveis"})
        if path == "/api/graph":
            snap = STORE.read()
            if not snap:
                return self.json(
                    503, {"error": "Aguardando primeira sincronização", **SYNC.status()}
                )
            g = snap["graph"]
            q = parse_qs(u.query, keep_blank_values=True)
            if "page" in q:
                try:
                    raw_depth = q.get("depth", ["1"])[0]
                    depth = "all" if raw_depth == "all" else int(raw_depth)
                    if depth != "all" and (not 1 <= depth <= 100):
                        raise ValueError()
                    g = neighborhood(g, q["page"][0], depth)
                except KeyError:
                    return self.json(
                        404,
                        {"error": "Página não encontrada no índice", "revision": snap["revision"]},
                    )
                except ValueError:
                    return self.json(400, {"error": "Profundidade deve ser de 1 a 100 ou all"})
            return self.json(200, {**g, "revision": snap["revision"], "synced": snap["synced"]})
        files = {
            "/": ("index.html", "text/html"),
            "/embed": ("index.html", "text/html"),
            "/app.js": ("app.js", "text/javascript"),
            "/model.js": ("model.js", "text/javascript"),
            "/preferences.js": ("preferences.js", "text/javascript"),
            "/api.js": ("api.js", "text/javascript"),
            "/physics.js": ("physics.js", "text/javascript"),
            "/engine.js": ("engine.js", "text/javascript"),
            "/style.css": ("style.css", "text/css"),
        }
        if path not in files:
            return self.send_data(404, b"Not found", "text/plain")
        name, mime = files[path]
        self.send_data(
            200, (BASE / name).read_bytes(), mime + "; charset=utf-8", embed=path == "/embed"
        )

    def do_POST(self):
        if not self.authorized():
            return
        u = urlsplit(self.path)
        if u.path == "/api/context":
            return self.context(u, True)
        if u.path == "/api/preferences":
            return self.post_preferences()
        if u.path != "/api/sync":
            return self.json(404, {"error": "Not found"})
        # A custom non-simple header prevents cross-origin form/CSRF requests.
        if self.headers.get("X-Graph-Action") != "sync":
            return self.json(403, {"error": "Operação de sincronização não autorizada"})
        if self.headers.get("Content-Length", "0") != "0":
            return self.json(400, {"error": "Não envie corpo"})
        full = parse_qs(u.query).get("full", ["0"])[0] == "1"
        accepted = SYNC.trigger(full)
        return self.json(202, {"accepted": accepted, **SYNC.status()})

    def post_preferences(self):
        # Non-simple header and JSON content type; no cross-origin CORS enabled.
        if self.headers.get("X-Graph-Action") != "preferences":
            return self.json(403, {"error": "Operação não autorizada"})
        if self.headers.get_content_type() != "application/json":
            return self.json(415, {"error": "Use JSON"})
        if self.headers.get("Transfer-Encoding"):
            return self.json(400, {"error": "Transfer-Encoding não suportado"})
        try:
            lengths = self.headers.get_all("Content-Length", [])
            if len(lengths) != 1:
                raise ValueError()
            length = int(lengths[0])
            if length < 1:
                raise ValueError()
            if length > 4096:
                return self.json(413, {"error": "Requisição muito grande"})
            body = json.loads(self.rfile.read(length))
            if type(body) is not dict or set(body) != {"profile", "action", "changes"}:
                raise ValueError()
            return self.json(
                200, STORE.update_preferences(body["profile"], body["action"], body["changes"])
            )
        except (ValueError, TypeError, UnicodeError, RecursionError):
            return self.json(400, {"error": "Preferências inválidas"})
        except sqlite3.Error:
            return self.json(503, {"error": "Não foi possível salvar as preferências"})

    def log_message(self, fmt, *args):
        pass


if __name__ == "__main__":
    os.umask(63)
    STORE = Store(SETTINGS)
    SYNC = SyncManager(SETTINGS, STORE)
    SYNC.start()
    if AUTH_MODE == "none":
        print("WARNING: Graph HTTP sem autenticação; mantenha ingress privado.", flush=True)
    print(f"Graph serving on {HOST}:{PORT} ({('demo' if DEMO else 'live')})", flush=True)
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()

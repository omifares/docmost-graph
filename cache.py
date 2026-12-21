"""Atomic, single-workspace graph snapshot with a private incremental index."""

import retrieval
import hashlib
import json
import os
import sqlite3
import threading
import time
import re
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit, unquote
from collections import Counter, defaultdict
from graph import MCP, build_indexed, demo


def canonical(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def read_settings():
    return dict(
        root=os.getenv("GRAPH_CONTEXT_ROOT", "").strip(),
        demo=os.getenv("GRAPH_DEMO") == "1",
        url=os.getenv("DOCMOST_URL", "").rstrip("/"),
        public_url=os.getenv("DOCMOST_PUBLIC_URL", "").rstrip("/"),
        with_text=os.getenv("GRAPH_CORRELATE_CONTENT") == "1",
        max_pages=int(os.getenv("GRAPH_MAX_PAGES", "500")),
        interval=max(0, int(os.getenv("GRAPH_SYNC_INTERVAL", "60"))),
        full_interval=max(60, int(os.getenv("GRAPH_FULL_SYNC_INTERVAL", "3600"))),
        data_dir=Path(os.getenv("GRAPH_DATA_DIR", str(Path(__file__).parent / "data"))),
    )


def scope_key(settings: dict) -> str:
    # Do not serve a snapshot belonging to a different account/workspace/config.
    scope = [
        2,
        settings["demo"],
        settings["url"],
        os.getenv("DOCMOST_EMAIL", ""),
        settings["with_text"],
        settings["max_pages"],
    ]
    if settings.get("root"):
        scope.extend(["sections-v1", settings["root"]])
    public = settings.get("public_url") or settings["url"]
    if public != settings["url"]:
        scope.append(public)
    return hashlib.sha256(canonical(scope).encode()).hexdigest()


def neighborhood(graph: dict, identifier: str, depth: int | str = 1) -> dict:
    if not identifier:
        raise KeyError("Page required")
    nodes = {str(n["id"]): n for n in graph["nodes"]}
    if identifier not in nodes:
        matched = [
            i
            for i, n in nodes.items()
            if n.get("slug") == identifier
            or (
                n.get("url")
                and unquote(urlsplit(n["url"]).path.rstrip("/").split("/")[-1]) == identifier
            )
        ]
        if len(matched) != 1:
            raise KeyError("Page unavailable")
        identifier = matched[0]
    adjacency = defaultdict(set)
    for e in graph["edges"]:
        a, b = (str(e["source"]), str(e["target"]))
        if a in nodes and b in nodes:
            adjacency[a].add(b)
            adjacency[b].add(a)
    nearby = {identifier}
    frontier = {identifier}
    level = 0
    while frontier and (depth == "all" or level < depth):
        following = {b for a in frontier for b in adjacency[a]} - nearby
        nearby.update(following)
        frontier = following
        level += 1
    children = Counter(
        (
            str(e["source"])
            for e in graph["edges"]
            if e["type"] == "hierarchy" and str(e["target"]) in nodes
        )
    )
    return {
        **graph,
        "nodes": [{**n, "childCount": children[i]} for i, n in nodes.items() if i in nearby],
        "edges": [
            e for e in graph["edges"] if str(e["source"]) in nearby and str(e["target"]) in nearby
        ],
        "center": identifier,
        "depth": depth,
    }


PREFERENCE_DEFAULTS = {
    "depth": "1",
    "expandAll": False,
    "labels": True,
    "hierarchy": True,
    "link": True,
    "suggested": False,
    "live": True,
    "repulsion": 140,
    "distance": 100,
    "settingsOpen": False,
}
PREFERENCE_PROFILES = ("full", "embed")


def validate_preferences(changes):
    """Only bounded display options; no arbitrary payloads or credentials."""
    if type(changes) is not dict or not set(changes) <= set(PREFERENCE_DEFAULTS):
        raise ValueError("Preferências inválidas")
    for key, value in changes.items():
        if key == "depth":
            if type(value) is not str or not (
                value == "all" or re.fullmatch("([1-9]|[1-9][0-9]|100)", value)
            ):
                raise ValueError("Profundidade inválida")
        elif key in ("repulsion", "distance"):
            low, high = (40, 400) if key == "repulsion" else (50, 200)
            if type(value) is not int or not low <= value <= high or value % 10:
                raise ValueError("Parâmetro físico inválido")
        elif type(value) is not bool:
            raise ValueError("Preferência booleana inválida")
    return changes


class Store:
    def __init__(self, settings, readonly=False):
        self.readonly = readonly
        self.root = settings.get("root", "")
        self.scope = scope_key(settings)
        directory = settings["data_dir"]
        self.path = directory / "graph.sqlite3"
        if readonly:
            if not self.path.is_file():
                raise FileNotFoundError("Graph cache not initialized")
            return
        directory.mkdir(parents=True, exist_ok=True, mode=448)
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 384)
        os.close(fd)
        with closing(self.connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS snapshot(\n                slot INTEGER PRIMARY KEY CHECK(slot=1), scope TEXT NOT NULL, graph TEXT NOT NULL,\n                page_index TEXT NOT NULL, revision TEXT NOT NULL, synced REAL NOT NULL,\n                full_synced REAL NOT NULL, counts TEXT NOT NULL)"
            )
            # Only keep one authorized index. Changing scope invalidates it.
            db.execute("DELETE FROM snapshot WHERE scope<>?", (self.scope,))
            retrieval.initialize(db, bool(self.root))
            db.execute(
                "CREATE TABLE IF NOT EXISTS graph_preferences(\n                profile TEXT PRIMARY KEY CHECK(profile IN ('full','embed')),\n                preferences TEXT NOT NULL)"
            )

    def connect(self) -> sqlite3.Connection:
        return (
            sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True, timeout=10)
            if self.readonly
            else sqlite3.connect(self.path, timeout=10)
        )

    def read(self, index=False):
        columns = "graph,revision,synced,full_synced,counts" + (",page_index" if index else "")
        with closing(self.connect()) as db, db:
            row = db.execute(
                f"SELECT {columns} FROM snapshot WHERE scope=?", (self.scope,)
            ).fetchone()
        if row is None:
            return None
        result = {
            "graph": json.loads(row[0]),
            "revision": row[1],
            "synced": row[2],
            "full_synced": row[3],
            "counts": json.loads(row[4]),
        }
        if index:
            result["index"] = json.loads(row[5])
        return result

    def preferences(self, profile: str) -> dict:
        if profile not in PREFERENCE_PROFILES:
            raise ValueError("Perfil inválido")
        with closing(self.connect()) as db:
            row = db.execute(
                "SELECT preferences FROM graph_preferences WHERE profile=?", (profile,)
            ).fetchone()
        return {
            "configured": row is not None,
            "preferences": {**PREFERENCE_DEFAULTS, **(json.loads(row[0]) if row else {})},
        }

    def update_preferences(self, profile: str, action: str, changes: dict) -> dict:
        if profile not in PREFERENCE_PROFILES or action not in ("update", "reset", "import"):
            raise ValueError("Operação inválida")
        if self.readonly:
            raise PermissionError("Store somente leitura")
        changes = validate_preferences(changes)
        if action == "reset" and changes:
            raise ValueError("Reset sem parâmetros")
        # Serialize read/merge/write across concurrent HTTP requests.
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT preferences FROM graph_preferences WHERE profile=?", (profile,)
            ).fetchone()
            current = {**PREFERENCE_DEFAULTS, **(json.loads(row[0]) if row else {})}
            if action == "import" and row:
                return {"configured": True, "preferences": current, "imported": False}
            value = {**PREFERENCE_DEFAULTS} if action == "reset" else {**current, **changes}
            db.execute(
                "INSERT OR REPLACE INTO graph_preferences(profile,preferences) VALUES(?,?)",
                (profile, canonical(value)),
            )
            return {"configured": True, "preferences": value, "imported": action == "import"}

    def metadata(self):
        with closing(self.connect()) as db:
            row = db.execute(
                "SELECT revision,synced,full_synced,counts FROM snapshot WHERE scope=?",
                (self.scope,),
            ).fetchone()
        return (
            {
                "revision": row[0],
                "synced": row[1],
                "full_synced": row[2],
                "counts": json.loads(row[3]),
            }
            if row
            else None
        )

    def write(self, graph, index, counts, full, previous):
        # Canonical order prevents redundant client refreshes due solely to ordering.
        graph = {
            **graph,
            "nodes": sorted(graph["nodes"], key=lambda n: str(n["id"])),
            "edges": sorted(
                graph["edges"], key=lambda e: (str(e["source"]), str(e["target"]), e["type"])
            ),
        }
        body = canonical(graph)
        revision = hashlib.sha256(body.encode()).hexdigest()
        now = time.time()
        last_full = now if full or not previous else previous["full_synced"]
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if self.root:
                counts = {**counts, "sections": retrieval.update(db, graph, index, self.root)}
                index = {
                    i: {k: v for k, v in rec.items() if k != "_markdown"}
                    for i, rec in index.items()
                }
            db.execute(
                "INSERT OR REPLACE INTO snapshot VALUES(1,?,?,?,?,?,?,?)",
                (self.scope, body, canonical(index), revision, now, last_full, canonical(counts)),
            )
        return revision


class SyncManager:
    def __init__(self, settings, store, collector=None):
        self.settings = settings
        self.store = store
        self.collector = collector or self.collect
        self.lock = threading.Lock()
        self.running = False
        self.error = None
        self.started = None
        self.finished = None

    def collect(self, previous):
        if self.settings["demo"]:
            graph = demo()
            index = (
                {
                    n["id"]: {
                        "_markdown": "## " + n["title"] + "\nDemo",
                        "indexed_title": n["title"],
                    }
                    for n in graph["nodes"]
                }
                if self.store.root
                else {}
            )
            return (graph, index, {"fetched": len(graph["nodes"]), "reused": 0})
        with MCP() as client:
            return build_indexed(
                client,
                self.settings.get("public_url") or self.settings["url"],
                self.settings["with_text"],
                self.settings["max_pages"],
                previous,
                self.store.root,
            )

    def trigger(self, full: bool = False) -> bool:
        with self.lock:
            if self.running:
                return False
            self.running = True
            self.started = time.time()
            self.error = None
        threading.Thread(target=self._run, args=(full,), daemon=True, name="graph-sync").start()
        return True

    def _run(self, full):
        try:
            old = self.store.read(index=True)
            full = (
                full
                or old is None
                or time.time() - old["full_synced"] >= self.settings["full_interval"]
            )
            graph, index, counts = self.collector({} if full else old["index"])
            revision = self.store.write(graph, index, counts, full, old)
            print("Graph sync completed:", counts, "revision", revision[:10], flush=True)
        except Exception as e:
            with self.lock:
                self.error = "Falha na sincronização; mantendo último índice válido."
            print("Graph sync failed:", type(e).__name__, flush=True)
        finally:
            with self.lock:
                self.running = False
                self.finished = time.time()

    def status(self):
        with self.lock:
            running, error, started = (self.running, self.error, self.started)
        old = self.store.metadata()
        return {
            "context_enabled": bool(self.store.root),
            "ready": old is not None,
            "syncing": running,
            "error": error,
            "started": started,
            "revision": old["revision"] if old else None,
            "synced": old["synced"] if old else None,
            "full_synced": old["full_synced"] if old else None,
            "counts": old["counts"] if old else None,
            "interval": self.settings["interval"],
        }

    def start(self):
        self.trigger()
        if self.settings["interval"]:

            def loop():
                while True:
                    time.sleep(self.settings["interval"])
                    self.trigger()

            threading.Thread(target=loop, daemon=True, name="graph-scheduler").start()

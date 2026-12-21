"""Local section retrieval. No network or model calls on the query path."""

import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from contextlib import closing


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def paths(graph, root):
    nodes = {n["id"]: n for n in graph["nodes"]}
    if root not in nodes:
        raise KeyError(root)
    children = defaultdict(list)
    parents = {}
    for edge in graph["edges"]:
        if edge["type"] == "hierarchy":
            a, b = edge["source"], edge["target"]
            if b in parents and parents[b] != a:
                raise ValueError("Ambiguous hierarchy")
            parents[b] = a
            children[a].append(b)
    result = {}
    todo = [(root, [])]
    while todo:
        key, ancestors = todo.pop()
        if key in result or nodes[key]["space"] != nodes[root]["space"]:
            raise ValueError("Invalid hierarchy")
        result[key] = ancestors + [nodes[key]["title"]]
        todo.extend((child, result[key]) for child in children[key])
    return result


def split_sections(text):
    """ATX headings outside fenced blocks. Keep the literal heading for MCP."""
    stack = []
    body = []
    fence = None
    for line in text.splitlines(keepends=True):
        if fence:
            if re.fullmatch(
                r" {0,3}" + re.escape(fence[0]) + "{" + str(len(fence)) + ",}" + r"\s*", line
            ):
                fence = None
        elif match := re.match(r"^ {0,3}(`{3,}|~{3,})", line):
            fence = match[1]
        elif match := re.match(r"^ {0,3}(#{1,6})[ \t]+\S", line):
            if stack or "".join(body).strip():
                yield [h for _, h in stack], "".join(body)
            level = len(match[1])
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, line.strip()))
            body = []
            continue
        body.append(line)
    if body or stack:
        yield [h for _, h in stack], "".join(body)


def initialize(db, enabled):
    if not enabled:
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='section_meta'").fetchone():
            db.execute("DROP TABLE IF EXISTS section_fts")
            db.execute("DROP TABLE section_meta")
        return
    db.execute("""CREATE TABLE IF NOT EXISTS section_meta(
        id INTEGER PRIMARY KEY, sid TEXT UNIQUE, page TEXT, position INTEGER,
        headings TEXT, hash TEXT, fingerprint TEXT)""")
    db.execute("CREATE INDEX IF NOT EXISTS section_page ON section_meta(page,position)")
    db.execute("""CREATE VIRTUAL TABLE IF NOT EXISTS section_fts USING fts5(
        title,heading,body,tokenize='unicode61 remove_diacritics 2')""")
    if not db.execute("SELECT 1 FROM snapshot").fetchone():
        db.execute("DELETE FROM section_meta")
        db.execute("DELETE FROM section_fts")


def update(db, graph, index, root):
    scope = paths(graph, root) if any(n["id"] == root for n in graph["nodes"]) else {}

    def remove(rowid):
        db.execute("DELETE FROM section_fts WHERE rowid=?", (rowid,))
        db.execute("DELETE FROM section_meta WHERE id=?", (rowid,))

    for (page,) in db.execute("SELECT DISTINCT page FROM section_meta").fetchall():
        if page not in scope:
            for (key,) in db.execute(
                "SELECT id FROM section_meta WHERE page=?", (page,)
            ).fetchall():
                remove(key)
    for page, path in scope.items():
        record = index[page]
        if "_markdown" not in record:
            if record.get("indexed_title") != path[-1]:
                raise ValueError("Missing section input")
            continue
        old = {
            sid: (key, fp, pos)
            for sid, key, fp, pos in db.execute(
                "SELECT sid,id,fingerprint,position FROM section_meta WHERE page=?", (page,)
            )
        }
        occurrences = defaultdict(int)
        for pos, (headings, body) in enumerate(split_sections(record["_markdown"])):
            trail = json.dumps(headings, ensure_ascii=False)
            occurrences[trail] += 1
            sid = digest(json.dumps([page, trail, occurrences[trail]]))
            fp = digest(json.dumps([path[-1], body]))
            prior = old.pop(sid, None)
            if prior and prior[1] == fp:
                if prior[2] != pos:
                    db.execute("UPDATE section_meta SET position=? WHERE id=?", (pos, prior[0]))
                continue
            if prior:
                remove(prior[0])
            key = db.execute(
                """INSERT INTO section_meta(sid,page,position,headings,hash,fingerprint)
                VALUES (?,?,?,?,?,?)""",
                (sid, page, pos, trail, digest(trail + body), fp),
            ).lastrowid
            db.execute(
                "INSERT INTO section_fts(rowid,title,heading,body) VALUES(?,?,?,?)",
                (key, path[-1], " / ".join(headings), body),
            )
        for key, _, _ in old.values():
            remove(key)
    return db.execute("SELECT count(*) FROM section_meta").fetchone()[0]


STOP = set(
    "a ao aos para por foi com da das do dos em no na nos nas um uma de o os as que e ou se pelo pela permitir atualizar atualize documentacao".split()
)


def terms(query):
    normalized = unicodedata.normalize("NFD", query.lower())
    plain = "".join(c for c in normalized if not unicodedata.combining(c))
    words = re.findall(r"\b(?:\d{1,3}\.){3}\d{1,3}\b|[^\W_]+", plain)
    return list(dict.fromkeys(w for w in words if w not in STOP and (len(w) > 1 or w.isdigit())))[
        :32
    ]


def diversify(matches, max_per_page):
    """Prefer distinct pages while preserving relevance order within both passes."""
    counts = Counter()
    preferred, deferred = [], []
    for match in matches:
        pid = match[0]
        target = preferred if counts[pid] < max_per_page else deferred
        target.append(match)
        counts[pid] += 1
    return preferred + deferred


def exact_pattern(query):
    """Literal phrase with case-insensitive word/identifier boundaries."""
    left = r"(?<![\w-])" if query[0].isalnum() or query[0] == "_" else ""
    right = r"(?![\w-])" if query[-1].isalnum() or query[-1] == "_" else ""
    return re.compile(left + re.escape(query) + right, re.IGNORECASE)


def retrieve(store, args, page=None, section=None):
    if not isinstance(args, dict) or args.keys() - ({"offset"} if section else set()) - {
        "query",
        "root",
        "max_sections",
        "max_chars",
        "max_tokens",
        "mode",
        "max_per_page",
    }:
        raise ValueError("Invalid fields")
    if (page or section) and {"mode", "max_per_page"} & args.keys():
        raise ValueError("Search options require a search")
    mode = args.get("mode", "lexical")
    per_page = args.get("max_per_page", 3)
    if mode not in ("lexical", "exact") or type(per_page) is not int or not 1 <= per_page <= 50:
        raise ValueError("Invalid search options")
    root = args.get("root", store.root)
    limit = args.get("max_sections", 8)
    budget = args.get("max_chars", 12000)
    tokens = args.get("max_tokens", 16000)
    start = args.get("offset", 0)
    if type(start) != int or not 0 <= start <= 2000000:
        raise ValueError("Invalid offset")
    if (
        not isinstance(root, str)
        or not root
        or any(
            type(x) != int or not 1 <= x <= maximum
            for x, maximum in [(limit, 50), (budget, 64000), (tokens, 16000)]
        )
    ):
        raise ValueError("Invalid limits or root")
    if "max_tokens" in args:
        budget = min(budget, tokens * 3)
    with closing(store.connect()) as db:
        db.execute("BEGIN")
        row = db.execute(
            "SELECT graph,revision,synced FROM snapshot WHERE scope=?", (store.scope,)
        ).fetchone()
        if not row:
            raise RuntimeError("Index not ready")
        graph = json.loads(row[0])
        if root not in paths(graph, store.root):
            raise KeyError(root)
        scope = paths(graph, root)
        nodes = {n["id"]: n for n in graph["nodes"]}
        columns = "m.page,m.sid,m.headings,m.hash,m.position,m.id"
        if page or section:
            rows = db.execute(
                f"SELECT {columns} FROM section_meta m "
                + ("WHERE page=? ORDER BY position" if page else "WHERE sid=?"),
                (page or section,),
            )
            matches = [(*r, 0) for r in rows if r[0] in scope]
            if (page and page not in scope) or (section and not matches):
                raise KeyError()
        else:
            query = args.get("query")
            if not isinstance(query, str) or len(query) > 1000 or not query.strip():
                raise ValueError("Missing search terms")
            query = query.strip()
            if mode == "exact":
                if not any(c.isalnum() for c in query):
                    raise ValueError("Missing search terms")
                expression = '"' + query.replace('"', '""') + '"'
                pattern = exact_pattern(query)
            else:
                words = terms(query)
                if not words:
                    raise ValueError("Missing search terms")
                expression = " OR ".join('"' + w + '"' for w in words)
                pattern = re.compile("|".join(map(re.escape, words)), re.I)
            adjacent = defaultdict(set)
            for edge in graph["edges"]:
                a, b = edge["source"], edge["target"]
                if edge["type"] == "link" and a in scope and b in scope:
                    adjacent[a].add(b)
                    adjacent[b].add(a)
            rows = db.execute(
                f"SELECT {columns},-bm25(section_fts,3,6,1) FROM section_meta m "
                + "JOIN section_fts ON section_fts.rowid=m.id WHERE section_fts MATCH ? "
                + "AND length(trim(section_fts.body,?))>0 ORDER BY 7 DESC,m.sid",
                (
                    expression,
                    " \t\n\r\v\f\x1c\x1d\x1e\x1f\x85\xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000",
                ),
            )
            matches = [r for r in rows if r[0] in scope]
            if mode == "exact":
                # FTS phrases tokenize punctuation; verify the original characters.
                def literal_match(row):
                    pid, _, trail, _, _, key, _ = row
                    if any(
                        pattern.search(value) for value in [nodes[pid]["title"], *json.loads(trail)]
                    ):
                        return True
                    body = db.execute(
                        "SELECT body FROM section_fts WHERE rowid=?", (key,)
                    ).fetchone()[0]
                    return pattern.search(body) is not None

                matches = [r for r in matches if literal_match(r)]
            seeds = {r[0] for r in matches[:3]}
            matches.sort(key=lambda r: -r[-1] * (1.1 if adjacent[r[0]] & seeds else 1))
            matches = diversify(matches, per_page)
        results = []
        for pid, sid, trail, sha, pos, key, score in matches:
            if not page and (len(results) >= limit or budget <= 0):
                break
            headings = json.loads(trail)
            node = nodes[pid]
            item = dict(
                page_id=pid,
                section_id=sid,
                title=node["title"],
                path=scope[pid],
                heading=headings[-1] if headings else "",
                headings=headings,
                position=pos,
                updatedAt=node.get("updatedAt"),
                hash=sha,
                url=node.get("url"),
            )
            if not page:
                body = db.execute("SELECT body FROM section_fts WHERE rowid=?", (key,)).fetchone()[
                    0
                ]
                size = min(
                    budget,
                    64000
                    if section
                    else max(1800, budget // max(1, min(limit, len(matches)) - len(results))),
                )
                offset = start
                if not section and len(body) > size:
                    hit = pattern.search(body)
                    if hit:
                        before = min(size // 3, max(0, size - len(hit.group())))
                        offset = min(len(body) - size, max(0, hit.start() - before))
                item.update(
                    content=body[offset : offset + size],
                    offset=offset,
                    truncated=offset > 0 or len(body) > size,
                    next_offset=offset + size if offset + size < len(body) else None,
                    bm25=score,
                )
                budget -= len(item["content"])
            results.append(item)
        response = dict(
            revision=row[1], synced=row[2], root=root, sections=results, total=len(matches)
        )
        if not page and not section:
            response.update(mode=mode, max_per_page=per_page)
        return response

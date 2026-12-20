from playwright.sync_api import sync_playwright
import random
import os
from pathlib import Path

random.seed(19)
nodes = [
    {"id": str(i), "title": "Documento " + str(i), "space": "Teste", "url": ""} for i in range(96)
]
edges = []
for i in range(4, 96):
    root = (i - 4) % 4
    parent = (
        root if i < 20 else random.choice([root] + [x for x in range(4, i) if (x - 4) % 4 == root])
    )
    edges.append({"source": str(parent), "target": str(i), "type": "hierarchy"})
for i in range(100):
    a, b = random.sample(range(96), 2)
    edges.append({"source": str(a), "target": str(b), "type": "link"})
for i in range(42):
    a, b = random.sample(range(96), 2)
    edges.append(
        {
            "source": str(a),
            "target": str(b),
            "type": "suggested",
            "score": 0.7,
            "terms": ["rede", "serviço"],
        }
    )
payload = {
    "nodes": nodes,
    "edges": edges,
    "mode": "demo",
    "correlation": "title",
    "revision": "fixture",
    "synced": 1,
}
with sync_playwright() as p:
    b = p.chromium.launch(
        executable_path=os.getenv("GRAPH_TEST_CHROMIUM"),
        args=["--no-sandbox", "--disable-dev-shm-usage"],
    )
    page = b.new_page(viewport={"width": 1700, "height": 950})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
    page.route("**/api/graph", lambda route: route.fulfill(json=payload))
    page.route(
        "**/api/status",
        lambda route: route.fulfill(
            json={"ready": True, "syncing": False, "revision": "fixture", "synced": 1}
        ),
    )
    page.route(
        "**/app.js",
        lambda route: route.fulfill(
            content_type="text/javascript",
            body=(Path(__file__).resolve().parent.parent / "web/app.js")
            .read_text()
            .replace("fg=new ForceGraph(graph)", "fg=window.__testGraph=new ForceGraph(graph)"),
        ),
    )
    page.goto(os.getenv("GRAPH_TEST_URL", "http://127.0.0.1:18767"))
    page.locator("#stats").filter(has_text="16 documentos").wait_for(timeout=15000)
    page.evaluate(
        "() => {const g=window.__testGraph;const old=g.onEngineStop();g.onEngineStop(()=>{old();window.__settled=true})}"
    )
    for _ in range(80):
        if page.evaluate("() => window.__settled===true"):
            break
        page.wait_for_timeout(200)
    else:
        raise AssertionError("engine did not settle")
    # Choose a visible node near the middle, with at least one neighbour.
    candidates = page.evaluate(
        "() => {const g=window.__testGraph, r=document.querySelector('#graph').getBoundingClientRect(), d=g.graphData();return d.nodes.filter(n=>d.links.some(e=>e.source.id===n.id||e.target.id===n.id)).map(n=>({id:n.id,title:n.title,...g.graph2ScreenCoords(n.x,n.y),left:r.left,top:r.top})).filter(n=>n.x>160&&n.x<r.width-250&&n.y>140&&n.y<r.height-200).sort((a,b)=>Math.abs(a.x-r.width/2)-Math.abs(b.x-r.width/2))}"
    )
    grab = None
    for candidate in candidates[:15]:
        page.mouse.move(candidate["left"] + candidate["x"], candidate["top"] + candidate["y"])
        page.wait_for_timeout(200)
        if (
            page.locator("#tooltip").is_visible()
            and page.locator("#tooltip").inner_text().split(" · ")[0] == candidate["title"]
        ):
            grab = candidate
            break
    assert grab is not None, ("no visible draggable node", candidates[:3])
    before = page.evaluate(
        "() => window.__testGraph.graphData().nodes.map(n=>({id:n.id,x:n.x,y:n.y}))"
    )
    page.mouse.down()
    page.mouse.move(grab["left"] + grab["x"] + 180, grab["top"] + grab["y"] - 80, steps=16)
    page.wait_for_timeout(450)
    during = page.evaluate(
        "() => window.__testGraph.graphData().nodes.map(n=>({id:n.id,x:n.x,y:n.y,fx:n.fx,fy:n.fy}))"
    )
    cur = next((n for n in during if n["id"] == grab["id"]))
    assert cur.get("fx") is not None, ("node was not dragged", cur)
    moved = sum(
        (
            1
            for a, b in zip(before, during)
            if a["id"] != grab["id"]
            and ((a["x"] - b["x"]) ** 2 + (a["y"] - b["y"]) ** 2) ** 0.5 > 3
        )
    )
    neighbours = page.evaluate(
        "(id)=>window.__testGraph.graphData().links.filter(e=>e.source.id===id||e.target.id===id).map(e=>e.source.id===id?e.target.id:e.source.id)",
        grab["id"],
    )
    moved_neighbours = sum(
        (
            1
            for a, b in zip(before, during)
            if a["id"] in neighbours
            and ((a["x"] - b["x"]) ** 2 + (a["y"] - b["y"]) ** 2) ** 0.5 > 3
        )
    )
    assert moved_neighbours >= 1, ("no attached neighbour moved", moved_neighbours)
    print("Attached neighbours displaced:", moved_neighbours)
    assert moved >= 3, ("drag did not move other nodes", moved)
    print("Native drag: neighbours/other nodes displaced:", moved)
    page.mouse.up()
    page.wait_for_timeout(300)
    assert page.evaluate(
        "(id)=>window.__testGraph.graphData().nodes.find(n=>n.id===id).fx==null", grab["id"]
    )
    page.mouse.move(20, 20)
    page.locator("#fit").click()
    page.wait_for_timeout(350)
    assert page.locator("#list .tree-doc").count() == 16
    assert page.locator("#list .tree-more-button").count() >= 1
    before = page.evaluate("() => window.__testGraph.graphData().nodes.length")
    more = page.locator("#list .tree-more-button").first
    more.click()
    page.wait_for_timeout(300)
    after = page.evaluate("() => window.__testGraph.graphData().nodes.length")
    assert before < after <= before + 3, (before, after)
    # Tree toggles collapse and reopen one branch.
    first = page.locator("#list .tree-toggle").first
    first.click()
    page.wait_for_timeout(250)
    assert page.evaluate("() => window.__testGraph.graphData().nodes.length") < after
    first = page.locator("#list .tree-toggle").first
    first.click()
    page.wait_for_timeout(250)
    assert page.evaluate("() => window.__testGraph.graphData().nodes.length") > before - 3
    page.locator("#search").fill("Documento 42")
    page.wait_for_timeout(220)
    page.locator("#list .tree-doc.match").filter(has_text="Documento 42").click()
    page.wait_for_timeout(500)
    page.locator("#local").check()
    page.wait_for_timeout(900)
    assert 1 < page.evaluate("() => window.__testGraph.graphData().nodes.length") < 96
    page.locator("#local").uncheck()
    page.wait_for_timeout(800)
    page.locator("#search").fill("Documento 57")
    page.wait_for_timeout(400)
    assert page.locator("#list .tree-doc.match").count() == 1
    assert page.evaluate("() => window.__testGraph.graphData().nodes.length") == 1
    page.locator("#search").fill("")
    page.wait_for_timeout(400)
    page.locator("#suggested").check()
    page.wait_for_timeout(900)
    assert page.evaluate("() => window.__testGraph.graphData().nodes.length") < 96
    assert page.evaluate("() => window.__testGraph.graphData().links.length") < 234
    page.locator("#zoom-in").click()
    page.locator("#fit").click()
    page.locator("#relayout").click()
    page.wait_for_timeout(1000)
    assert page.evaluate(
        "() => window.__testGraph.graphData().nodes.every(n=>Number.isFinite(n.x)&&Number.isFinite(n.y))"
    )
    assert not errors, errors
    print(
        "Browser: progressive 96-document fixture, tree expansion/collapse, drag, search, local, zoom PASS"
    )
    b.close()

'use strict';
const graphModel =
  typeof module !== 'undefined' ? require('./model.js') : globalThis.DocmostGraphModel;
const graphPreferences =
  typeof module !== 'undefined' ? require('./preferences.js') : globalThis.DocmostGraphPreferences;
const {
  graphElements,
  filteredGraph,
  hierarchyIndex,
  branchIds,
  localIds,
  mergeScope,
  parseDepth,
  fullLimits,
  BATCH,
  cmp,
} = graphModel;
const { PREF_DEFAULTS, cleanPreferences, readPreferences, writePreferences, effectivePreferences } =
  graphPreferences;
const $ = (id) => document.getElementById(id);
const types = { hierarchy: 'Hierarquia', link: 'Referências', suggested: 'Sugestões textuais' };
function el(tag, txt, cls) {
  const n = document.createElement(tag);
  if (txt != null) n.textContent = txt;
  if (cls) n.className = cls;
  return n;
}
if (typeof module !== 'undefined')
  module.exports = {
    graphElements,
    filteredGraph,
    hierarchyIndex,
    branchIds,
    localIds,
    mergeScope,
    parseDepth,
    fullLimits,
    PREF_DEFAULTS,
    cleanPreferences,
    readPreferences,
    writePreferences,
    effectivePreferences,
  };
if (typeof document !== 'undefined') {
  const graphAPI = globalThis.DocmostGraphAPI;
  const graphPhysics = globalThis.DocmostGraphPhysics;
  async function boot() {
    const graph = $('graph'),
      main = document.querySelector('main'),
      tooltip = $('tooltip');
    const baseURL = new URL('./', location.href);
    const params = new URLSearchParams(location.search),
      embedded = location.pathname.endsWith('/embed'),
      pageParam = params.get('page');
    const profile = embedded ? 'embed' : 'full';
    const prefKey = 'docmost-graph:preferences:v1:' + baseURL.pathname + ':' + profile;
    let legacy = null;
    try {
      const raw = window.localStorage.getItem(prefKey);
      if (raw) {
        const v = JSON.parse(raw);
        if (v && typeof v === 'object' && !Array.isArray(v)) legacy = cleanPreferences(v);
      }
    } catch {
      // Storage may be blocked or contain invalid JSON; keep the legacy fallback.
    }
    let initialPrefs;
    let preferenceError = false;
    try {
      const response = await graphAPI.getPreferences(profile);
      if (!response.ok) throw Error('Preferências indisponíveis');
      let saved = await response.json();
      // Atomic import-if-unconfigured: only the first legacy browser can seed a profile.
      if (!saved.configured && legacy)
        saved = await graphAPI.updatePreferences(profile, 'import', legacy);
      initialPrefs = cleanPreferences(saved.preferences);
    } catch {
      preferenceError = true;
      initialPrefs = legacy || { ...PREF_DEFAULTS };
    }
    const prefs = effectivePreferences(initialPrefs, params);
    const depth = prefs.depth,
      depthNumber = depth === 'all' ? Infinity : Number(depth);
    const statusElement = $('preferences-status');
    statusElement.textContent = preferenceError
      ? 'Servidor indisponível; usando preferências locais ou padrão.'
      : 'Preferências compartilhadas no servidor.';
    let saveTail = Promise.resolve(true);
    function persistPreferences(changes, action = 'update') {
      statusElement.textContent = 'Salvando no servidor…';
      const job = saveTail.then(async () => {
        try {
          await graphAPI.updatePreferences(profile, action, changes);
          statusElement.textContent = 'Salvo no servidor.';
          return true;
        } catch {
          statusElement.textContent = 'Não foi possível salvar; alterações apenas nesta sessão.';
          if (embedded) {
            const notice = $('embed-status');
            notice.textContent = 'Não foi possível salvar preferências';
            notice.hidden = false;
          }
          return false;
        }
      });
      saveTail = job;
      return job;
    }
    const minimal = embedded && params.get('minimal') !== '0',
      controls = !(embedded && params.get('controls') === '0');
    let expandedAll = prefs.expandAll,
      localDepth = depth,
      repulsion = prefs.repulsion,
      distanceScale = prefs.distance / 100;
    const requestedTheme = params.get('theme') || 'auto',
      darkMedia = matchMedia('(prefers-color-scheme: dark)');
    let lightTheme = false;
    let pageCenter = null,
      revision = null,
      loading = false,
      manualPending = false,
      initialized = false,
      refreshError = null,
      scopeBase = null;
    const limits = new Map(),
      closedSpaces = new Set(),
      scopeBranches = new Map(),
      branchLoading = new Set();
    let tree = hierarchyIndex({ nodes: [], links: [] });
    const scoped = !!pageParam;
    if (embedded) {
      document.body.classList.add('embedded');
      $('expand').hidden = false;
      $('expand').href = baseURL.href + '?' + new URLSearchParams({ page: pageParam || '', depth });
      $('refresh').hidden = true;
      $('full-sync').hidden = true;
      $('embed-suggested-wrap').hidden = false;
    }
    if (scoped) document.body.classList.add('page-scoped');
    for (const key of ['labels', 'hierarchy', 'link', 'suggested', 'live'])
      $(key).checked = prefs[key];
    $('embed-suggested').checked = prefs.suggested;
    $('view-repulsion').value = String(prefs.repulsion);
    $('repulsion-value').value = String(prefs.repulsion);
    $('view-distance').value = String(prefs.distance);
    $('distance-value').value = prefs.distance + '%';
    document.querySelector('.view-settings').open = prefs.settingsOpen;
    if (embedded) {
      $('expand-all').hidden = false;
      $('center-page').hidden = !scoped;
      $('embed-full').hidden = false;
      $('embed-full').href =
        baseURL.href + '?' + new URLSearchParams({ page: pageParam || '', depth });
      $('embed-status').hidden = false;
      if (!controls) document.body.classList.add('hide-embed-controls');
    }
    if (minimal) {
      document.documentElement.classList.add('minimal-embed');
      document.body.classList.add('minimal');
      function themeChanged() {
        lightTheme =
          requestedTheme === 'light' || (requestedTheme !== 'dark' && !darkMedia.matches);
        document.documentElement.classList.toggle('embed-light', lightTheme);
        redraw();
      }
      // Initialize before drawing, and update if the browser's preference changes.
      lightTheme = requestedTheme === 'light' || (requestedTheme !== 'dark' && !darkMedia.matches);
      document.documentElement.classList.toggle('embed-light', lightTheme);
      darkMedia.addEventListener('change', themeChanged);
    }
    let data = { nodes: [], edges: [] },
      byId = new Map(),
      model = { nodes: [], links: [] },
      active = { nodes: [], links: [] },
      fg = null,
      selected = null,
      hovered = null,
      dragging = null,
      fitZoom = 1,
      searchTimer,
      signature = '',
      pendingFit = false,
      ranked = [],
      labelIds = new Set(),
      focusNodes = new Set(),
      focusLinks = new Set(),
      labelRects = [];
    const edgeColors = {
      hierarchy: [116, 133, 156],
      link: [121, 174, 184],
      suggested: [181, 156, 224],
    };
    const endpoint = (v) => (typeof v === 'object' ? v.id : String(v));
    const focusId = () =>
      dragging || hovered || (minimal && selected === pageCenter ? null : selected);
    const enabled = (t) => $(t)?.checked ?? false;
    const childIds = (id) => tree.children.get(id) || [];
    const childTotal = (id) => Math.max(childIds(id).length, tree.nodes.get(id)?.childCount || 0);
    const shown = (id) =>
      expandedAll ? childIds(id).length : Math.min(childIds(id).length, limits.get(id) || 0);
    const remaining = (id) => (expandedAll ? 0 : Math.max(0, childTotal(id) - shown(id)));
    function updateFocus() {
      const focus = focusId();
      focusNodes = new Set(focus ? [focus] : []);
      focusLinks = new Set();
      if (focus)
        for (const e of active.links) {
          const a = endpoint(e.source),
            b = endpoint(e.target);
          if (a === focus || b === focus) {
            focusNodes.add(a);
            focusNodes.add(b);
            focusLinks.add(e.id);
          }
        }
      redraw();
    }
    function redraw() {
      if (fg) fg.nodeCanvasObject(drawNode).linkColor(linkColor);
    }
    function linkColor(e) {
      const c = edgeColors[e.type] || edgeColors.link;
      const alpha = focusId()
        ? focusLinks.has(e.id)
          ? 0.9
          : dragging
            ? 0.12
            : 0.07
        : e.type === 'hierarchy'
          ? 0.3
          : e.type === 'suggested'
            ? 0.43
            : 0.48;
      return 'rgba(' + c.join(',') + ',' + alpha + ')';
    }
    function updateLabels() {
      const ratio = (fg?.zoom() || 1) / Math.max(0.001, fitZoom),
        count = active.nodes.length;
      const budget =
        ratio >= 2.5
          ? count
          : ratio >= 1.5
            ? Math.max(14, Math.floor(count * 0.26))
            : Math.min(minimal ? 5 : 8, count);
      labelIds = new Set(ranked.slice(0, budget).map((n) => n.id));
    }
    function drawNode(n, ctx, scale) {
      const focus = focusId(),
        emphasis = n.id === focus || n.id === selected,
        dim = focus && !focusNodes.has(n.id),
        r = n.radius;
      ctx.save();
      ctx.globalAlpha = dim ? (dragging ? 0.43 : 0.23) : 1;
      if (minimal && n.id === pageCenter) {
        ctx.beginPath();
        ctx.arc(n.x, n.y, r + 5 / scale, 0, Math.PI * 2);
        ctx.fillStyle = lightTheme ? '#3277b32a' : '#8faddc33';
        ctx.fill();
      }
      ctx.beginPath();
      ctx.arc(n.x, n.y, r, 0, Math.PI * 2);
      ctx.fillStyle =
        minimal && n.id === pageCenter ? (lightTheme ? '#326fa7' : '#b0c9f0') : n.color;
      ctx.fill();
      if (emphasis || n.hub) {
        ctx.strokeStyle = lightTheme
          ? emphasis
            ? '#24456b'
            : '#62768b99'
          : emphasis
            ? '#eef6ff'
            : '#c4d4e99c';
        ctx.lineWidth = (emphasis ? 2 : 1) / scale;
        ctx.stroke();
      }
      const more = remaining(n.id);
      if (more && enabled('hierarchy')) {
        const label = '+' + more,
          fs = 9 / scale,
          bx = n.x + r + 3 / scale,
          by = n.y - r - 2 / scale;
        ctx.font = '600 ' + fs + 'px system-ui,sans-serif';
        const w = ctx.measureText(label).width + 6 / scale;
        ctx.fillStyle = '#25364b';
        ctx.beginPath();
        ctx.roundRect(bx, by - fs / 2, w, fs + 5 / scale, 3 / scale);
        ctx.fill();
        ctx.fillStyle = '#b9d6ef';
        ctx.textAlign = 'left';
        ctx.textBaseline = 'middle';
        ctx.fillText(label, bx + 3 / scale, by + 2 / scale);
      }
      if ($('labels').checked && (emphasis || n.id === pageCenter || labelIds.has(n.id))) {
        const font = (minimal ? 10 : 11) / scale,
          max = 156 / scale,
          y = n.y + r + 5 / scale;
        ctx.font = font + 'px system-ui,sans-serif';
        let label = n.title;
        while (label.length > 1 && ctx.measureText(label).width > max)
          label = label.slice(0, -2) + '…';
        const w = ctx.measureText(label).width,
          box = {
            left: n.x - w / 2 - 2 / scale,
            right: n.x + w / 2 + 2 / scale,
            top: y - 2 / scale,
            bottom: y + font + 2 / scale,
          };
        if (
          emphasis ||
          !labelRects.some(
            (b) =>
              box.left < b.right && box.right > b.left && box.top < b.bottom && box.bottom > b.top,
          )
        ) {
          labelRects.push(box);
          ctx.textAlign = 'center';
          ctx.textBaseline = 'top';
          ctx.strokeStyle = lightTheme ? '#ffffffd9' : '#13171dd9';
          ctx.lineWidth = 2.8 / scale;
          ctx.lineJoin = 'round';
          ctx.strokeText(label, n.x, y);
          ctx.fillStyle = lightTheme ? '#344458' : '#d5deeb';
          ctx.fillText(label, n.x, y);
        }
      }
      ctx.restore();
    }
    function resize() {
      if (fg) {
        fg.width(Math.max(1, graph.clientWidth)).height(Math.max(1, graph.clientHeight));
        positionTooltip();
      }
    }
    function updateZoom() {
      if (!fg) return;
      $('zoom').textContent = Math.round((fg.zoom() / Math.max(0.001, fitZoom)) * 100) + '%';
      updateLabels();
    }
    function fit() {
      if (!fg || !active.nodes.length) return;
      const b = fg.getGraphBbox();
      if (!b || ![...b.x, ...b.y].every(Number.isFinite)) return;
      const pad = Math.min(100, Math.max(20, Math.min(fg.width(), fg.height()) * 0.14)),
        zoom = Math.max(
          0.025,
          Math.min(
            scoped || $('local').checked ? 2.0 : 1.5,
            (fg.width() - pad * 2) / Math.max(1, b.x[1] - b.x[0]),
            (fg.height() - pad * 2) / Math.max(1, b.y[1] - b.y[0]),
          ),
        );
      fg.centerAt((b.x[0] + b.x[1]) / 2, (b.y[0] + b.y[1]) / 2);
      fg.zoom(zoom);
      fitZoom = fg.zoom();
      updateZoom();
      redraw();
    }
    function centerNode(id) {
      const n = active.nodes.find((n) => n.id === id);
      if (n) {
        pendingFit = false;
        fg.centerAt(n.x, n.y, 300);
      }
    }
    function positionTooltip() {
      if (!fg || !hovered || dragging || tooltip.hidden) return;
      const n = active.nodes.find((n) => n.id === hovered);
      if (!n) return;
      const p = fg.graph2ScreenCoords(n.x, n.y),
        r = graph.getBoundingClientRect();
      tooltip.style.left =
        Math.max(4, Math.min(r.width - tooltip.offsetWidth - 5, p.x + 14)) + 'px';
      tooltip.style.top =
        Math.max(4, Math.min(r.height - tooltip.offsetHeight - 5, p.y + 12)) + 'px';
    }
    function initGraph() {
      if (fg) return;
      fg = new ForceGraph(graph)
        .width(graph.clientWidth)
        .height(graph.clientHeight)
        .backgroundColor('rgba(0,0,0,0)')
        .nodeId('id')
        .nodeVal((n) => n.radius * n.radius)
        .nodeRelSize(1)
        .nodeLabel(() => null)
        .linkLabel(() => null)
        .nodeCanvasObject(drawNode)
        .nodePointerAreaPaint((n, color, ctx, scale) => {
          ctx.fillStyle = color;
          ctx.beginPath();
          ctx.arc(n.x, n.y, Math.max(n.radius, 5 / scale), 0, Math.PI * 2);
          ctx.fill();
          const more = remaining(n.id);
          if (more && enabled('hierarchy')) {
            const fs = 9 / scale;
            ctx.font = '600 ' + fs + 'px system-ui,sans-serif';
            ctx.fillRect(
              n.x + n.radius + 3 / scale,
              n.y - n.radius - 2 / scale - fs / 2,
              ctx.measureText('+' + more).width + 6 / scale,
              fs + 5 / scale,
            );
          }
        })
        .linkColor(linkColor)
        .linkWidth((e) => (focusLinks.has(e.id) ? 1.8 : 0.85))
        .linkLineDash((e) =>
          e.type === 'hierarchy' ? [5, 4] : e.type === 'suggested' ? [2, 5] : null,
        )
        .minZoom(0.025)
        .maxZoom(5)
        .enableNodeDrag(true)
        .enableZoomInteraction(true)
        .enablePanInteraction(true)
        .d3AlphaDecay(0.032)
        .d3AlphaMin(0)
        .d3VelocityDecay(0.38)
        .cooldownTime(12000)
        .cooldownTicks(220)
        .onRenderFramePre(() => {
          labelRects = [];
        })
        .onRenderFramePost(positionTooltip)
        .onZoom(updateZoom)
        .onZoomEnd(updateZoom)
        .onEngineStop(() => {
          if (pendingFit) {
            pendingFit = false;
            fit();
          }
        })
        .onNodeClick((n) => choose(n.id, false, true))
        .onBackgroundClick(() => {
          const wasLocal = $('local').checked;
          selected = pageCenter;
          hovered = null;
          dragging = null;
          tooltip.hidden = true;
          $('local').checked = false;
          renderDetails();
          applyFilters(wasLocal);
        })
        .onNodeHover((n) => {
          hovered = n?.id || null;
          tooltip.hidden = !n || !!dragging;
          if (n) {
            tooltip.textContent =
              n.title +
              (remaining(n.id) && enabled('hierarchy')
                ? ' · ' + remaining(n.id) + ' filhos ocultos; clique para expandir'
                : '');
            positionTooltip();
          }
          updateFocus();
        })
        .onNodeDrag((n) => {
          pendingFit = false;
          tooltip.hidden = true;
          if (dragging !== n.id) {
            dragging = n.id;
            updateFocus();
          }
        })
        .onNodeDragEnd(() => {
          dragging = null;
          updateFocus();
        });
      graphPhysics.configure(fg, d3, repulsion, distanceScale);
      graph.addEventListener('pointerdown', () => {
        pendingFit = false;
      });
      graph.addEventListener(
        'wheel',
        () => {
          pendingFit = false;
        },
        { passive: true },
      );
      new ResizeObserver(resize).observe(graph);
    }
    function status() {
      updateExpandControl();
      $('stats').textContent =
        active.nodes.length + ' documentos · ' + active.links.length + ' conexões';
      $('count').textContent = active.nodes.length + '/' + data.nodes.length;
      $('count').title = 'Nós visíveis / documentos no índice carregado';
      $('empty').hidden = active.nodes.length > 0;
      $('graph-title').textContent = scoped
        ? byId.get(pageCenter)?.title || 'Grafo da página'
        : $('local').checked && selected
          ? 'Grafo local'
          : 'Grafo global';
    }
    function setGraph(next, { reset = false, refit = false } = {}) {
      const priorIds = new Set(active.nodes.map((n) => n.id));
      if (!reset)
        for (const n of next.nodes)
          if (!priorIds.has(n.id) && !Number.isFinite(n.x)) {
            const p = tree.nodes.get(tree.parent.get(n.id));
            if (p && Number.isFinite(p.x) && Number.isFinite(p.y)) {
              const angle =
                (([...n.id].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 0) % 360) *
                  Math.PI) /
                180;
              n.x = p.x + 25 * Math.cos(angle);
              n.y = p.y + 25 * Math.sin(angle);
            }
          }
      const sig = JSON.stringify([next.nodes.map((n) => n.id), next.links.map((e) => e.id)]);
      if (reset || sig !== signature) {
        signature = sig;
        active = next;
        ranked = [...active.nodes].sort(
          (a, b) => Number(b.hub) - Number(a.hub) || b.degree - a.degree || cmp(a.title, b.title),
        );
        updateLabels();
        updateFocus();
        fg.warmupTicks(reset ? 55 : 0).graphData(active);
        pendingFit = refit || reset;
        if (pendingFit)
          requestAnimationFrame(() => {
            if (pendingFit) fit();
          });
      } else {
        updateFocus();
        if (refit) fit();
      }
      status();
      renderList();
    }
    function applyFilters(refit = false, reset = false) {
      if (!fg) return;
      const query = $('search').value,
        typesEnabled = new Set(Object.keys(types).filter(enabled)),
        center = scoped ? pageCenter : $('local').checked && selected ? selected : null;
      const currentLimits = expandedAll ? fullLimits(tree) : limits;
      const localRadius = scoped
        ? depthNumber
        : localDepth === 'all'
          ? Infinity
          : Number(localDepth);
      const visible = query.trim()
        ? null
        : center
          ? localIds(model, tree, currentLimits, center, localRadius, typesEnabled)
          : branchIds(tree, currentLimits);
      const next = filteredGraph(model, {
        query,
        space: $('space').value,
        types: typesEnabled,
        local: query.trim() ? center : null,
        depth: localRadius,
        visible,
      });
      hovered = null;
      dragging = null;
      tooltip.hidden = true;
      setGraph(next, { reset, refit });
    }
    function revealPath(id) {
      let child = id;
      const seen = new Set();
      while (tree.parent.has(child) && !seen.has(child)) {
        seen.add(child);
        const parent = tree.parent.get(child),
          index = childIds(parent).indexOf(child);
        if (index >= 0) limits.set(parent, Math.max(limits.get(parent) || 0, index + 1));
        child = parent;
      }
      closedSpaces.delete(tree.nodes.get(id)?.space);
    }
    async function expandNode(id) {
      if (expandedAll || branchLoading.has(id) || !remaining(id)) return;
      const next = Math.min(childTotal(id), (limits.get(id) || 0) + BATCH);
      if (scoped && next > childIds(id).length) {
        branchLoading.add(id);
        renderList();
        try {
          const r = await graphAPI.getGraph({ page: id, depth: '1' }),
            v = await r.json();
          if (!r.ok) throw Error(v.error || 'Não foi possível expandir');
          if (v.revision !== revision) {
            setTimeout(() => poll(true), 0);
            return;
          }
          scopeBranches.set(id, v);
          limits.set(id, next);
          installData(mergeScope(scopeBase, scopeBranches), false);
        } catch (e) {
          $('status').textContent = e.message;
        } finally {
          branchLoading.delete(id);
          renderList();
        }
      } else {
        limits.set(id, next);
        applyFilters(false);
      }
    }
    function collapseNode(id) {
      limits.set(id, 0);
      const descendants = branchIds(
        tree,
        new Map([...tree.nodes.keys()].map((x) => [x, childIds(x).length])),
        [id],
      );
      if (selected !== id && descendants.has(selected)) {
        selected = id;
        renderDetails();
      }
      applyFilters(false);
    }
    function choose(id, center = false, expand = false) {
      selected = id;
      hovered = null;
      tooltip.hidden = true;
      if (center) {
        $('search').value = '';
        if ($('space').value && $('space').value !== tree.nodes.get(id)?.space)
          $('space').value = '';
      }
      if (!expandedAll) revealPath(id);
      if ($('local').checked && !limits.has(id)) limits.set(id, BATCH);
      renderDetails();
      applyFilters($('local').checked);
      if (expand && enabled('hierarchy')) expandNode(id);
      if (center && !$('local').checked) requestAnimationFrame(() => centerNode(id));
    }
    function renderList() {
      if (embedded) return;
      const list = $('list'),
        scroll = list.scrollTop;
      list.replaceChildren();
      const q = $('search').value.trim().toLocaleLowerCase('pt-BR'),
        space = $('space').value,
        graphIds = new Set(active.nodes.map((n) => n.id));
      const matches = new Set(),
        context = new Set();
      if (q)
        for (const n of tree.nodes.values())
          if ((!space || n.space === space) && n.title.toLocaleLowerCase('pt-BR').includes(q)) {
            matches.add(n.id);
            let id = n.id;
            while (id && !context.has(id)) {
              context.add(id);
              id = tree.parent.get(id);
            }
          }
      function row(id, container) {
        const n = tree.nodes.get(id);
        if (!n || (q && !context.has(id))) return;
        const li = el('li', null, 'tree-item'),
          line = el(
            'div',
            null,
            'tree-row' +
              (graphIds.has(id) ? ' in-graph' : '') +
              (id === selected ? ' selected' : ''),
          );
        const count = childTotal(id),
          expanded = q ? childIds(id).some((c) => context.has(c)) : shown(id) > 0;
        if (count) {
          const toggle = el('button', expanded ? '⌄' : '›', 'tree-toggle');
          toggle.setAttribute('aria-label', (expanded ? 'Recolher ' : 'Expandir ') + n.title);
          toggle.setAttribute('aria-expanded', String(expanded));
          toggle.disabled = !!q || expandedAll || branchLoading.has(id);
          toggle.onclick = () => (expanded ? collapseNode(id) : expandNode(id));
          line.append(toggle);
        } else line.append(el('span', '·', 'tree-leaf'));
        const button = el(
          'button',
          n.title,
          'doc-button tree-doc' +
            (id === selected ? ' active' : '') +
            (q && matches.has(id) ? ' match' : ''),
        );
        button.title = n.title;
        button.style.setProperty('--node-color', n.color);
        button.onclick = () => choose(id, true);
        line.append(button);
        if (count) line.append(el('span', String(count), 'tree-count'));
        li.append(line);
        if (expanded) {
          const ul = el('ul', null, 'tree-children');
          const ids = q
            ? childIds(id).filter((c) => context.has(c))
            : childIds(id).slice(0, shown(id));
          for (const c of ids) row(c, ul);
          if (!q && remaining(id)) {
            const item = el('li', null, 'tree-item tree-more'),
              more = el(
                'button',
                branchLoading.has(id)
                  ? 'Carregando…'
                  : '+ Mostrar ' + Math.min(BATCH, remaining(id)) + ' de ' + remaining(id),
                'tree-more-button',
              );
            more.disabled = branchLoading.has(id);
            more.onclick = () => expandNode(id);
            item.append(more);
            ul.append(item);
          }
          li.append(ul);
        }
        container.append(li);
      }
      const groups = new Map();
      for (const id of tree.roots) {
        const n = tree.nodes.get(id);
        if ((space && n.space !== space) || (q && !context.has(id))) continue;
        const list = groups.get(n.space) || [];
        list.push(id);
        groups.set(n.space, list);
      }
      for (const [name, roots] of [...groups].sort((a, b) => cmp(a[0], b[0]))) {
        const group = el('section', null, 'tree-space'),
          open = q || !closedSpaces.has(name),
          heading = el(
            'button',
            (open ? '⌄ ' : '› ') + (name || 'Sem espaço'),
            'tree-space-toggle',
          );
        heading.setAttribute('aria-expanded', String(!!open));
        heading.onclick = () => {
          if (closedSpaces.has(name)) closedSpaces.delete(name);
          else closedSpaces.add(name);
          renderList();
        };
        group.append(heading);
        if (open) {
          const ul = el('ul', null, 'tree-roots');
          for (const id of roots) row(id, ul);
          group.append(ul);
        }
        list.append(group);
      }
      if (!groups.size) list.append(el('p', 'Nenhum documento encontrado.', 'tree-empty'));
      list.scrollTop = scroll;
    }
    function renderDetails() {
      const details = $('details'),
        n = byId.get(selected);
      main.classList.toggle('no-details', !n || embedded);
      details.replaceChildren();
      requestAnimationFrame(resize);
      if (embedded) {
        const a = $('embed-open');
        a.hidden = true;
        if (n?.url && (!minimal || selected !== pageCenter) && controls) {
          try {
            const u = new URL(n.url);
            if (['https:', 'http:'].includes(u.protocol)) {
              a.href = u.href;
              a.textContent = 'Abrir ' + n.title + ' ↗';
              a.hidden = false;
            }
          } catch {
            // Invalid document URL: keep the embed link hidden.
          }
        }
        return;
      }
      if (!n) return;
      const close = el('button', '×', 'close-details');
      close.title = 'Fechar detalhes';
      close.setAttribute('aria-label', 'Fechar detalhes');
      close.onclick = () => {
        selected = pageCenter;
        $('local').checked = false;
        renderDetails();
        applyFilters(true);
      };
      details.append(close, el('div', n.space, 'eyebrow'), el('h2', n.title, 'doc-title'));
      if (n.url) {
        try {
          const u = new URL(n.url);
          if (['http:', 'https:'].includes(u.protocol)) {
            const a = el('a', 'Abrir no Docmost ↗', 'open');
            a.href = u.href;
            a.target = '_blank';
            a.rel = 'noopener noreferrer';
            details.append(a);
          }
        } catch {
          // Invalid document URL: omit the external link.
        }
      }
      const actions = el('div', null, 'detail-actions'),
        center = el('button', 'Centralizar'),
        local = el('button', $('local').checked ? 'Ver global' : 'Ver vizinhança');
      center.onclick = () => centerNode(selected);
      local.onclick = () => {
        $('local').checked = !$('local').checked;
        $('search').value = '';
        $('space').value = '';
        renderDetails();
        applyFilters(true);
      };
      actions.append(center);
      if (!scoped) actions.append(local);
      else {
        const global = el('a', 'Ver global');
        global.href = baseURL.href;
        global.className = 'mini-link';
        actions.append(global);
      }
      const copy = el('button', 'Copiar URL do iframe');
      copy.onclick = async () => {
        const url = new URL('embed', baseURL);
        url.searchParams.set('page', String(n.id));
        url.searchParams.set('depth', localDepth);
        url.searchParams.set('expand', expandedAll ? 'all' : 'progressive');
        url.searchParams.set('labels', $('labels').checked ? '1' : '0');
        url.searchParams.set('suggested', $('suggested').checked ? '1' : '0');
        try {
          await navigator.clipboard.writeText(url.href);
          copy.textContent = 'URL copiada';
        } catch {
          window.prompt('Copie a URL para o bloco iframe do Docmost:', url.href);
        }
      };
      actions.append(copy);
      details.append(actions);
      for (const t of Object.keys(types)) {
        const rel = data.edges.filter(
          (e) => e.type === t && [String(e.source), String(e.target)].includes(selected),
        );
        if (!rel.length) continue;
        const group = el('section', null, 'relation'),
          heading = el('h2', types[t]);
        heading.append(el('span', String(rel.length)));
        group.append(heading);
        for (const e of rel) {
          const other = byId.get(
            String(e.source) === selected ? String(e.target) : String(e.source),
          );
          if (!other) continue;
          const b = el('button', other.title);
          b.onclick = () => choose(String(other.id), true);
          b.append(
            el(
              'small',
              t === 'suggested'
                ? Math.round((e.score || 0) * 100) +
                    '% similaridade · ' +
                    (e.terms || []).join(', ')
                : String(e.source) === selected
                  ? 'Saída'
                  : 'Entrada',
            ),
          );
          group.append(b);
        }
        details.append(group);
      }
    }
    function setStatus(st) {
      if (embedded) {
        const notice = $('embed-status');
        notice.textContent = st.error || (!st.ready ? 'Aguardando sincronização…' : '');
        notice.hidden = !notice.textContent;
      }
      const text = st?.synced
        ? 'Sincronizado ' +
          new Date(st.synced * 1000).toLocaleTimeString('pt-BR', {
            hour: '2-digit',
            minute: '2-digit',
            second: '2-digit',
          })
        : 'Aguardando primeira sincronização';
      $('status').textContent =
        (st?.syncing ? 'Sincronizando… · ' : '') +
        text +
        (st?.error ? ' · Falha na última sincronização' : '') +
        (refreshError ? ' · ' + refreshError : '');
      $('refresh').disabled = !!st?.syncing;
      $('full-sync').disabled = !!st?.syncing;
      $('refresh').title = st?.counts
        ? `${st.counts.fetched} páginas consultadas · ${st.counts.reused} reaproveitadas`
        : 'Sincronizar agora';
    }
    function clearGraph(message) {
      if (fg) setGraph({ nodes: [], links: [] }, { reset: true });
      data = { nodes: [], edges: [] };
      model = { nodes: [], links: [] };
      byId = new Map();
      tree = hierarchyIndex(model);
      scopeBase = null;
      scopeBranches.clear();
      selected = null;
      pageCenter = null;
      $('list').replaceChildren();
      $('stats').textContent = '';
      $('empty').textContent = message;
      $('empty').hidden = false;
      renderDetails();
    }
    function installData(v, first) {
      const previousNodes = new Map(model.nodes.map((n) => [n.id, n]));
      data = v;
      byId = new Map(data.nodes.map((n) => [String(n.id), n]));
      model = graphElements(data);
      tree = hierarchyIndex(model);
      for (const n of model.nodes) {
        const old = previousNodes.get(n.id);
        if (old) for (const p of ['x', 'y', 'vx', 'vy']) if (Number.isFinite(old[p])) n[p] = old[p];
      }
      pageCenter = scoped ? String(v.center) : null;
      for (const id of tree.roots) if (!limits.has(id) && !scoped) limits.set(id, BATCH);
      if (pageCenter && !limits.has(pageCenter)) limits.set(pageCenter, BATCH);
      // A scoped tree includes the nearest ancestor path to the page.
      if (pageCenter && first) revealPath(pageCenter);
      const previous = $('space').value;
      $('space').replaceChildren(
        new Option('Todos os espaços', ''),
        ...[...new Set(data.nodes.map((n) => n.space))].sort().map((s) => new Option(s, s)),
      );
      $('space').value = [...$('space').options].some((o) => o.value === previous) ? previous : '';
      if (!byId.has(selected)) {
        selected = pageCenter;
        $('local').checked = false;
      }
      if (first && pageCenter) selected = pageCenter;
      if (scoped && pageCenter) {
        $('graph-title').textContent = byId.get(pageCenter)?.title || 'Grafo da página';
        document.title = (byId.get(pageCenter)?.title || 'Grafo') + ' · Docmost Graph';
      }
      $('empty').textContent = 'Nenhum documento encontrado.';
      initGraph();
      renderDetails();
      signature = '';
      resize();
      applyFilters(first, first);
      revision = v.revision;
      initialized = true;
    }
    async function loadSnapshot() {
      const q = scoped ? { page: pageParam, depth } : null;
      const r = await graphAPI.getGraph(q),
        v = await r.json();
      if (r.status === 503) {
        $('empty').textContent = 'Aguardando primeira sincronização…';
        $('empty').hidden = false;
        return;
      }
      if (r.status === 404) {
        clearGraph(v.error);
        revision = v.revision;
        return;
      }
      if (!r.ok) throw Error(v.error || 'Falha ao carregar índice');
      if (dragging || (initialized && revision === v.revision)) return;
      const first = !initialized || !model.nodes.length;
      if (scoped) {
        const updated = new Map();
        for (const id of scopeBranches.keys()) {
          const response = await graphAPI.getGraph({ page: id, depth: '1' });
          if (response.status === 404) continue;
          if (!response.ok) throw Error('Falha ao atualizar ramo');
          const branch = await response.json();
          if (branch.revision !== v.revision) return;
          updated.set(id, branch);
        }
        if (dragging || branchLoading.size) return;
        scopeBase = v;
        scopeBranches.clear();
        for (const [id, branch] of updated) scopeBranches.set(id, branch);
        installData(mergeScope(v, scopeBranches), first);
      } else installData(v, first);
    }
    async function poll(force = false) {
      if (
        loading ||
        dragging ||
        branchLoading.size ||
        (!force && !$('live').checked && !manualPending)
      )
        return;
      if (embedded && !scoped) {
        clearGraph('Informe uma página na URL do iframe.');
        return;
      }
      loading = true;
      try {
        const r = await graphAPI.getStatus();
        if (!r.ok) throw Error('Índice indisponível');
        const st = await r.json();
        if (!st.ready) {
          if (!initialized) {
            $('empty').textContent = 'Aguardando primeira sincronização…';
            $('empty').hidden = false;
          }
        } else if (revision !== st.revision || !initialized) await loadSnapshot();
        if (!st.syncing) manualPending = false;
        refreshError = null;
        setStatus(st);
      } catch (e) {
        refreshError = e.message;
        $('status').textContent = 'Índice indisponível · ' + e.message;
        if (embedded) {
          $('embed-status').textContent = 'Índice indisponível';
          $('embed-status').hidden = false;
        }
        if (!initialized) {
          $('empty').textContent = e.message;
          $('empty').hidden = false;
        }
      } finally {
        loading = false;
      }
    }
    async function syncNow(full = false) {
      $('refresh').disabled = true;
      $('full-sync').disabled = true;
      manualPending = true;
      try {
        const r = await graphAPI.sync(full);
        if (!r.ok) throw Error('Falha ao solicitar sincronização');
        setStatus(await r.json());
      } catch (e) {
        manualPending = false;
        refreshError = e.message;
        $('status').textContent = e.message;
        $('refresh').disabled = false;
        $('full-sync').disabled = false;
      }
      await poll(true);
    }
    function updateExpandControl() {
      $('view-expand-all').checked = expandedAll;
      const button = $('expand-all');
      button.setAttribute('aria-pressed', String(expandedAll));
      button.title = expandedAll
        ? 'Voltar à expansão progressiva'
        : 'Expandir todos os nós no alcance';
      button.setAttribute('aria-label', button.title);
      button.textContent = expandedAll ? '⇲' : '⇱';
    }
    $('expand-all').onclick = () => {
      expandedAll = !expandedAll;
      persistPreferences({ expandAll: expandedAll });
      updateExpandControl();
      applyFilters(true);
    };
    $('center-page').onclick = () => {
      if (pageCenter) {
        selected = pageCenter;
        renderDetails();
        applyFilters(false);
        centerNode(pageCenter);
      }
    };
    function updateDepthControl() {
      $('view-depth-all').checked = localDepth === 'all';
      $('view-depth').disabled = localDepth === 'all';
      if (localDepth !== 'all') $('view-depth').value = localDepth;
    }
    async function changeDepth() {
      const input = $('view-depth'),
        next = $('view-depth-all').checked ? 'all' : parseDepth(input.value);
      localDepth = next;
      const saving = persistPreferences({ depth: next });
      updateDepthControl();
      if (scoped && next !== depth) {
        const url = new URL(location.href);
        url.searchParams.set('depth', next);
        url.searchParams.set('expand', expandedAll ? 'all' : 'progressive');
        await saving;
        location.assign(url.href);
        return;
      }
      if ($('local').checked) applyFilters(true);
    }
    function updatePhysics(saveKeys = []) {
      repulsion = Number($('view-repulsion').value);
      distanceScale = Number($('view-distance').value) / 100;
      $('repulsion-value').value = String(repulsion);
      $('distance-value').value = Math.round(distanceScale * 100) + '%';
      if (fg) {
        graphPhysics.update(fg, repulsion, distanceScale);
      }
      const changes = {};
      if (saveKeys.includes('repulsion')) changes.repulsion = repulsion;
      if (saveKeys.includes('distance')) changes.distance = Math.round(distanceScale * 100);
      if (saveKeys.length) persistPreferences(changes);
    }
    $('view-depth').onchange = changeDepth;
    $('view-depth-all').onchange = changeDepth;
    $('view-expand-all').onchange = () => {
      expandedAll = $('view-expand-all').checked;
      persistPreferences({ expandAll: expandedAll });
      updateExpandControl();
      applyFilters(true);
    };
    $('view-repulsion').oninput = () => updatePhysics();
    $('view-distance').oninput = () => updatePhysics();
    $('view-repulsion').onchange = () => updatePhysics(['repulsion']);
    $('view-distance').onchange = () => updatePhysics(['distance']);
    $('reset-physics').onclick = () => {
      $('view-repulsion').value = '140';
      $('view-distance').value = '100';
      updatePhysics(['repulsion', 'distance']);
    };
    $('reset-preferences').onclick = async () => {
      if (await persistPreferences({}, 'reset')) location.reload();
    };
    const settingsPanel = document.querySelector('.view-settings');
    // Attach after the saved open state has been applied; ignore any pending initial toggle.
    let previousSettingsOpen = settingsPanel.open;
    settingsPanel.addEventListener('toggle', () => {
      if (settingsPanel.open !== previousSettingsOpen) {
        previousSettingsOpen = settingsPanel.open;
        persistPreferences({ settingsOpen: settingsPanel.open });
      }
    });
    updateDepthControl();
    updateExpandControl();
    $('search').addEventListener('input', () => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => applyFilters(true), 120);
    });
    for (const id of ['space', 'hierarchy', 'link', 'suggested', 'local'])
      $(id).addEventListener('input', () => {
        if (['hierarchy', 'link', 'suggested'].includes(id))
          persistPreferences({ [id]: $(id).checked });
        if (id === 'local' && $('local').checked && !selected) {
          $('local').checked = false;
          return;
        }
        if (id === 'local' && $('local').checked && !limits.has(selected))
          limits.set(selected, BATCH);
        renderDetails();
        applyFilters(true);
      });
    $('collapse-all').onclick = () => {
      expandedAll = false;
      persistPreferences({ expandAll: false });
      updateExpandControl();
      for (const id of tree.nodes.keys()) limits.set(id, 0);
      selected = pageCenter;
      renderDetails();
      applyFilters(true);
    };
    $('labels').addEventListener('input', () => {
      persistPreferences({ labels: $('labels').checked });
      redraw();
    });
    $('refresh').onclick = () => syncNow();
    $('full-sync').onclick = () => syncNow(true);
    $('live').onchange = () => {
      persistPreferences({ live: $('live').checked });
      poll(true);
    };
    $('embed-suggested').onchange = () => {
      $('suggested').checked = $('embed-suggested').checked;
      persistPreferences({ suggested: $('suggested').checked });
      applyFilters(true);
    };
    $('fit').onclick = () => {
      pendingFit = false;
      fit();
    };
    $('relayout').onclick = () => {
      if (!active.nodes.length) return;
      for (const n of active.nodes) {
        delete n.x;
        delete n.y;
        delete n.vx;
        delete n.vy;
        delete n.fx;
        delete n.fy;
      }
      applyFilters(true, true);
      fg.d3ReheatSimulation();
    };
    $('zoom-in').onclick = () => {
      if (fg) {
        pendingFit = false;
        fg.zoom(Math.min(5, fg.zoom() * 1.25), 180);
      }
    };
    $('zoom-out').onclick = () => {
      if (fg) {
        pendingFit = false;
        fg.zoom(Math.max(0.025, fg.zoom() / 1.25), 180);
      }
    };
    main.classList.add('no-details');
    poll(true);
    setInterval(() => poll(), 5000);
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden && $('live').checked) poll(true);
    });
  }
  boot().catch(() => {
    const notice = $('empty');
    notice.textContent = 'Não foi possível iniciar o grafo.';
    notice.hidden = false;
  });
}

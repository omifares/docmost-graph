// ==UserScript==
// @name         Docmost Graph — painel automático
// @namespace    docmost-graph
// @version      0.2.0
// @description  Mostra o grafo da página atual do Docmost, sem alterar documentos.
// @match        https://doc.example.invalid/*
// @run-at       document-idle
// @grant        none
// @noframes
// ==/UserScript==

(() => {
  'use strict';

  // Ajuste os endereços abaixo E o @match acima para suas origens reais.
  const DOCMOST_ORIGIN = 'https://doc.example.invalid';
  const GRAPH_BASE = 'https://doc.example.invalid/graph/';
  const DEPTH = 1;
  const PREF = 'docmost-graph-panel-open-v1';

  if (window.top !== window.self || location.origin !== DOCMOST_ORIGIN) return;
  const graphOrigin = new URL(GRAPH_BASE);
  if (
    !['http:', 'https:'].includes(graphOrigin.protocol) ||
    !graphOrigin.pathname.endsWith('/') ||
    graphOrigin.search ||
    graphOrigin.hash ||
    graphOrigin.username ||
    graphOrigin.password
  ) {
    console.error(
      'Docmost Graph: configure GRAPH_BASE como uma URL HTTP(S) terminada em /, sem query ou fragmento.',
    );
    return;
  }
  if (location.protocol === 'https:' && graphOrigin.protocol !== 'https:') {
    console.error('Docmost Graph: o grafo precisa de HTTPS quando o Docmost usa HTTPS.');
    return;
  }
  if (document.getElementById('docmost-graph-auto-panel')) return;

  // Rotas Docmost: /s/espaco/p/slugId ou /s/espaco/p/titulo-slugId.
  // UUIDs completos também são reconhecidos. Ignora query/hash e outras rotas.
  function pageId(pathname) {
    const m = pathname.match(/^\/s\/[^/]+\/p\/([^/]+)\/?$/);
    if (!m) return null;
    let slug;
    try {
      slug = decodeURIComponent(m[1]);
    } catch {
      return null;
    }
    const uuid = slug.match(
      /(?:^|-)([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$/i,
    );
    if (uuid) return uuid[1];
    const id = slug.split('-').pop();
    return /^[A-Za-z0-9_]{1,128}$/.test(id) ? id : null;
  }

  function embedUrl(id) {
    const url = new URL('embed', graphOrigin);
    url.searchParams.set('page', id);
    url.searchParams.set('depth', String(DEPTH));
    return url.href;
  }
  function prefRead() {
    try {
      return localStorage.getItem(PREF) !== '0';
    } catch {
      return true;
    }
  }
  function prefWrite(value) {
    try {
      localStorage.setItem(PREF, value ? '1' : '0');
    } catch {
      /* Storage may be blocked; preference is session-only. */
    }
  }

  const host = document.createElement('div');
  host.id = 'docmost-graph-auto-panel';
  const shadow = host.attachShadow({ mode: 'open' });
  // Constructed sheet isolates the panel from Docmost's own CSS.
  const sheet = new CSSStyleSheet();
  sheet.replaceSync(`
    :host{position:fixed;right:12px;top:12px;bottom:12px;z-index:2147483000;display:block;width:min(520px,calc(100vw - 24px));font:13px/1.4 system-ui,sans-serif;color:#e5edf6;pointer-events:none;box-sizing:border-box}
    :host([hidden]){display:none}
    *{box-sizing:border-box}
    button,a{font:inherit;color:inherit}
    .panel{height:100%;display:flex;flex-direction:column;background:#171d26;border:1px solid #43536b;border-radius:9px;box-shadow:0 12px 36px #0007;overflow:hidden;pointer-events:auto}
    .bar{flex:0 0 auto;display:flex;align-items:center;gap:7px;padding:9px 10px;border-bottom:1px solid #394453;background:#202936}
    .title{font-weight:650;flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    .action{display:inline-flex;align-items:center;justify-content:center;text-decoration:none;border:1px solid #42516a;border-radius:5px;padding:4px 7px;background:#283446;cursor:pointer;font-size:11px;white-space:nowrap}
    .action:hover,.action:focus-visible{background:#3a4b63}
    iframe{display:block;flex:1;width:100%;min-height:0;border:0;background:#141920}
    .launcher{position:absolute;right:0;bottom:0;pointer-events:auto;border:1px solid #43536b;background:#202936;border-radius:6px;padding:9px 14px;box-shadow:0 5px 18px #0005;cursor:pointer;font-weight:650}
    [hidden]{display:none!important}
  `);
  shadow.adoptedStyleSheets = [sheet];

  const panel = document.createElement('section');
  panel.className = 'panel';
  panel.setAttribute('aria-label', 'Grafo da página atual');
  const bar = document.createElement('header');
  bar.className = 'bar';
  const title = document.createElement('span');
  title.className = 'title';
  title.textContent = 'Grafo da página';
  const open = document.createElement('a');
  open.className = 'action';
  open.textContent = 'Abrir ↗';
  open.target = '_blank';
  open.rel = 'noopener noreferrer';
  open.title = 'Abrir grafo em outra aba (ou autenticar)';
  const close = document.createElement('button');
  close.type = 'button';
  close.className = 'action';
  close.textContent = 'Fechar';
  bar.append(title, open, close);
  panel.append(bar);
  const launcher = document.createElement('button');
  launcher.type = 'button';
  launcher.className = 'launcher';
  launcher.textContent = 'Grafo da página';
  launcher.setAttribute('aria-label', 'Abrir painel de grafo');
  shadow.append(panel, launcher);
  document.body.append(host);

  let opened = prefRead(),
    current = null,
    frame = null;
  function dropFrame() {
    if (frame) {
      frame.remove();
      frame = null;
    }
  }
  function render() {
    host.hidden = !current;
    panel.hidden = !opened || !current;
    launcher.hidden = opened || !current;
    if (!current || !opened) {
      dropFrame();
      return;
    }
    const url = embedUrl(current);
    open.href = url;
    if (frame && frame.src === url) return;
    dropFrame();
    frame = document.createElement('iframe');
    frame.title = 'Grafo interativo da página Docmost';
    frame.referrerPolicy = 'no-referrer';
    frame.src = url;
    panel.append(frame);
  }
  function sync() {
    const next = pageId(location.pathname);
    if (next === current) return;
    current = next;
    render();
  }
  close.addEventListener('click', () => {
    opened = false;
    prefWrite(false);
    render();
  });
  launcher.addEventListener('click', () => {
    opened = true;
    prefWrite(true);
    render();
  });
  // SPA navigation uses pushState/replaceState, which don't emit popstate.
  // Cheap URL-only polling avoids monkey-patching Docmost's router;
  // no requests are made unless the page identifier changes.
  window.addEventListener('popstate', sync);
  window.addEventListener('hashchange', sync);
  setInterval(sync, 350);
  render();
  sync();
})();

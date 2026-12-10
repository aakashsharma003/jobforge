// JobForge live view: drawn in the tab JobForge works in. A pure renderer: Python owns the state and calls
// window.__jfLive.render(state); the buttons send signals back through the __jfSignal binding.
//
// Built for hostile pages: a closed shadow root (page CSS and the form reader cannot see inside), no innerHTML
// (Trusted Types), constructable stylesheets (CSP style-src), top frame only, re-attached if the page drops it.
(() => {
  if (window.top !== window || window.__jfLive) return;

  const CSS = `
    :host { --c: #e2531d; --c2: #ff9a3c; --ink: #f3f4f7; --dim: #a3a9b5; }
    .bar, .toast, .tag { font: 13px/1.35 system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial,
                         sans-serif; -webkit-font-smoothing: antialiased; }
    :host([data-mode="paused"]) { --c: #3b74d8; --c2: #7aa7f0; }
    :host([data-mode="turn"]) { --c: #13805b; --c2: #3ccf8e; }
    :host(.acting) * { pointer-events: none !important; }
    .frame { position: fixed; inset: 0; pointer-events: none; border: 3px solid var(--c);
             box-shadow: inset 0 0 18px color-mix(in srgb, var(--c) 55%, transparent);
             animation: glow 2.4s ease-in-out infinite; }
    @keyframes glow { 50% { box-shadow: inset 0 0 36px color-mix(in srgb, var(--c2) 60%, transparent); } }
    .shield { position: fixed; inset: 0; pointer-events: auto; cursor: progress; display: none; }
    .box { position: fixed; pointer-events: none; display: none; border: 2px solid var(--c2); border-radius: 6px;
           box-shadow: 0 0 0 4px color-mix(in srgb, var(--c2) 22%, transparent), 0 0 16px var(--c2);
           transition: left .16s ease, top .16s ease, width .16s ease, height .16s ease; }
    .tag { position: absolute; right: -2px; bottom: calc(100% + 4px); background: var(--c2); color: #1a0d05;
           font-weight: 700; font-size: 11px !important; padding: 2px 7px; border-radius: 5px; white-space: nowrap; }
    .bar { position: fixed; left: 50%; bottom: 18px; transform: translateX(-50%); display: flex; align-items: center;
           gap: 12px; width: max-content; min-width: 340px; max-width: min(760px, 92vw); padding: 9px 9px 9px 14px;
           border-radius: 14px; background: rgba(19, 22, 29, .92); backdrop-filter: blur(10px); color: var(--ink);
           box-shadow: 0 12px 32px rgba(0, 0, 0, .35), inset 0 0 0 1px rgba(255, 255, 255, .09);
           pointer-events: auto; }
    .dot { flex: none; width: 10px; height: 10px; border-radius: 50%; background: var(--c);
           animation: pulse 1.4s infinite; }
    @keyframes pulse { 0% { box-shadow: 0 0 0 0 var(--c); } 70%, 100% { box-shadow: 0 0 0 8px transparent; } }
    .txt { flex: 1; min-width: 0; }
    .phase { font-size: 10.5px; font-weight: 600; letter-spacing: .03em; text-transform: uppercase; color: var(--dim);
             white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .action { font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .btn { all: unset; flex: none; cursor: pointer; padding: 7px 13px; border-radius: 9px; font-weight: 600;
           color: #fff; background: rgba(255, 255, 255, .12); }
    .btn:hover { background: rgba(255, 255, 255, .2); }
    .btn:focus-visible { outline: 2px solid var(--c2); outline-offset: 2px; }
    .btn[hidden] { display: none; }
    .toast { position: fixed; left: 50%; bottom: 78px; transform: translate(-50%, 8px); opacity: 0;
             pointer-events: none; padding: 8px 14px; border-radius: 10px; background: rgba(19, 22, 29, .94);
             color: var(--ink); transition: opacity .2s ease, transform .2s ease; white-space: nowrap; }
    .toast.show { opacity: 1; transform: translate(-50%, 0); }
    @media (prefers-reduced-motion: reduce) { * { animation: none !important; transition: none !important; } }
  `;

  let host = null, state = { on: false };
  const els = {};
  const el = (tag, cls, parent, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text) e.textContent = text;
    if (parent) parent.appendChild(e);
    return e;
  };

  let toastTimer = 0;
  const nudge = () => {
    if (!els.toast) return;
    els.toast.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => els.toast.classList.remove('show'), 1600);
  };

  const build = () => {
    host = document.createElement('jobforge-live');
    host.style.cssText = 'all: initial; position: fixed; inset: 0; z-index: 2147483647; pointer-events: none;';
    const root = host.attachShadow({ mode: 'closed' });
    try {
      const sheet = new CSSStyleSheet();
      sheet.replaceSync(CSS);
      root.adoptedStyleSheets = [sheet];
    } catch (e) {
      el('style', '', root, CSS);
    }
    els.frame = el('div', 'frame', root);
    els.shield = el('div', 'shield', root);
    els.box = el('div', 'box', root);
    els.tag = el('span', 'tag', els.box);
    els.toast = el('div', 'toast', root, 'JobForge is working in this tab. Press Pause to take over.');
    els.bar = el('div', 'bar', root);
    el('span', 'dot', els.bar);
    const txt = el('div', 'txt', els.bar);
    els.phase = el('div', 'phase', txt);
    els.action = el('div', 'action', txt);
    els.btn = el('button', 'btn', els.bar);
    els.btn.type = 'button';
    els.btn.addEventListener('click', (ev) => {
      ev.stopPropagation();
      const kind = els.btn.dataset.kind;
      if (kind && typeof window.__jfSignal === 'function') window.__jfSignal(kind).catch(() => {});
    });
    for (const t of ['mousedown', 'pointerdown', 'click']) els.shield.addEventListener(t, nudge);
  };

  const mount = () => {
    if (!host) build();
    if (!host.isConnected) (document.documentElement || document.body || document).appendChild(host);
  };

  // Your keyboard, wheel and clipboard while JobForge works (the shield takes the mouse). Our own controls and
  // JobForge's actions (state.acting) pass.
  const blocking = () => state.on && state.locked && !state.acting && !state.paused && !state.turn && !state.hidden;
  const guard = (ev) => {
    if (!blocking()) return;
    if (host && ev.composedPath && ev.composedPath().includes(host)) return;
    ev.preventDefault();
    ev.stopImmediatePropagation();
    if (ev.type === 'keydown' || ev.type === 'wheel') nudge();
  };
  const BLOCKED = ['keydown', 'keypress', 'keyup', 'beforeinput', 'paste', 'cut', 'drop', 'wheel', 'touchstart',
                   'touchmove', 'contextmenu', 'auxclick'];
  // Armed again on every render: document.open() (pages written by script) drops window listeners, and adding
  // the same listener twice is a no-op.
  const arm = () => { for (const t of BLOCKED) window.addEventListener(t, guard, { capture: true, passive: false }); };
  arm();

  const render = (s) => {
    state = s || { on: false };
    mount();
    arm();
    const shown = state.on && !state.hidden;
    host.style.display = shown ? 'block' : 'none';
    if (!shown) return true;
    const mode = state.turn ? 'turn' : state.paused ? 'paused' : 'work';
    host.setAttribute('data-mode', mode);
    host.classList.toggle('acting', !!state.acting);
    els.shield.style.display = blocking() ? 'block' : 'none';
    els.phase.textContent = 'JobForge · ' + (mode === 'turn' ? 'your turn' : mode === 'paused'
      ? 'paused, you are in control' : (state.phase || 'working'));
    els.action.textContent = mode === 'turn' ? state.turn
      : mode === 'paused' ? 'Nothing happens until you press Resume.' : (state.action || 'Working…');
    const btn = mode === 'turn' ? (state.turnButton ? ['continue', state.turnButton] : null)
      : mode === 'paused' ? ['resume', 'Resume'] : ['pause', 'Pause'];
    els.btn.hidden = !btn;
    if (btn) { els.btn.dataset.kind = btn[0]; els.btn.textContent = btn[1]; }
    const b = state.box;
    if (b && mode === 'work' && b.width > 0 && b.height > 0) {
      Object.assign(els.box.style, { display: 'block', left: (b.x - 3) + 'px', top: (b.y - 3) + 'px',
                                     width: (b.width + 6) + 'px', height: (b.height + 6) + 'px' });
      els.tag.textContent = state.verb || '';
      els.tag.style.display = state.verb ? 'block' : 'none';
    } else {
      els.box.style.display = 'none';
    }
    return true;
  };

  Object.defineProperty(window, '__jfLive', { value: Object.freeze({ render }), configurable: false });
})();

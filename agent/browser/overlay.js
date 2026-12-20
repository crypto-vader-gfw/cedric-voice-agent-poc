// Cedric's on-page cursor and highlight. Injected into every page with
// context.add_init_script, exposed as window.__cedric. Never blocks clicks.
(() => {
  if (window.__cedric) return;
  const Z = 2147483647;
  let cursor, box, caption;

  function ensure() {
    if (cursor && document.body.contains(cursor)) return;
    const style = document.createElement('style');
    style.textContent = `
      .__cedric { position: fixed; pointer-events: none; z-index: ${Z}; }
      .__cedric-cursor { width: 22px; height: 22px; left: -40px; top: -40px;
        transition: left 400ms ease, top 400ms ease; }
      .__cedric-cursor svg { filter: drop-shadow(0 1px 2px rgba(0,0,0,.35)); }
      .__cedric-tag { position: absolute; left: 18px; top: 16px; background: #f97316; color: #fff;
        font: 600 11px/1 system-ui, sans-serif; padding: 3px 6px; border-radius: 4px; white-space: nowrap; }
      .__cedric-box { border: 2px solid #f97316; border-radius: 6px; background: rgba(249,115,22,.08);
        box-shadow: 0 0 0 4px rgba(249,115,22,.18); transition: all 300ms ease; opacity: 0; }
      .__cedric-caption { background: #111827; color: #fff; font: 500 13px/1.3 system-ui, sans-serif;
        padding: 6px 10px; border-radius: 6px; max-width: 320px; opacity: 0; transition: opacity 200ms ease; }
    `;
    document.documentElement.appendChild(style);
    cursor = document.createElement('div');
    cursor.className = '__cedric __cedric-cursor';
    cursor.innerHTML = '<svg width="22" height="22" viewBox="0 0 22 22"><path d="M2 2 L2 18 L7 13 L11 21 L14 19.5 L10 12 L17 12 Z" fill="#f97316" stroke="#fff" stroke-width="1.5"/></svg><span class="__cedric-tag">Cedric</span>';
    box = document.createElement('div');
    box.className = '__cedric __cedric-box';
    caption = document.createElement('div');
    caption.className = '__cedric __cedric-caption';
    document.body.append(box, caption, cursor);
  }

  window.__cedric = {
    pointAt(selector, text) {
      ensure();
      const el = document.querySelector(selector);
      if (!el) return false;
      el.scrollIntoView({ block: 'center', inline: 'nearest' });
      const r = el.getBoundingClientRect();
      Object.assign(box.style, { left: `${r.left - 4}px`, top: `${r.top - 4}px`,
        width: `${r.width + 8}px`, height: `${r.height + 8}px`, opacity: '1' });
      Object.assign(cursor.style, { left: `${r.left + Math.min(24, r.width / 2)}px`, top: `${r.top + r.height / 2}px` });
      if (text) {
        caption.textContent = text;
        const below = r.bottom + 44 < window.innerHeight;
        Object.assign(caption.style, { left: `${Math.max(8, r.left)}px`,
          top: below ? `${r.bottom + 30}px` : `${Math.max(8, r.top - 40)}px`, opacity: '1' });
      } else {
        caption.style.opacity = '0';
      }
      return true;
    },
    clear() {
      if (!box) return;
      box.style.opacity = '0';
      caption.style.opacity = '0';
    },
  };
})();

// Share the reading preference across pages. Keep the original nodes, including
// links and illustrations, so switching back never rebuilds a live demo.
(() => {
  const key = 'freeink.eli5';
  const originals = new Map();
  let enabled = false;

  function render(simple) {
    document.documentElement.classList.toggle('eli5', simple);
    if (simple) {
      for (const element of document.querySelectorAll('[data-easy]')) {
        if (originals.has(element)) continue;
        originals.set(element, [...element.childNodes]);
        element.textContent = element.dataset.easy;
      }
    } else {
      for (const [element, children] of originals) element.replaceChildren(...children);
      originals.clear();
    }
    for (const button of document.querySelectorAll('[data-eli5]')) {
      button.hidden = false;
      button.setAttribute('aria-pressed', String(simple));
      button.textContent = simple ? 'Full details' : 'Just ELI5';
      button.title = simple ? 'Show the full explanations' : 'Explain the whole site in simple words';
    }
  }

  function restore() {
    try { enabled = localStorage.getItem(key) === '1'; } catch {}
    render(enabled);
  }
  document.addEventListener('click', event => {
    const button = event.target.closest('[data-eli5]');
    if (!button) return;
    const top = button.getBoundingClientRect().top;
    enabled = !enabled;
    render(enabled);
    try { localStorage.setItem(key, enabled ? '1' : '0'); } catch {}
    window.scrollBy({top: button.getBoundingClientRect().top - top, behavior: 'instant'});
  });
  window.addEventListener('pageshow', event => { if (event.persisted) restore(); });
  window.addEventListener('storage', event => { if (event.key === key || !event.key) restore(); });
  window.addEventListener('beforeprint', () => render(false));
  window.addEventListener('afterprint', () => render(enabled));
  restore();
})();

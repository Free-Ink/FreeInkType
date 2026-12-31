'use strict';
if (window.FontFace && typeof readingFaces !== 'undefined') {
  for (const [family, weight, source, style] of readingFaces) {
    document.fonts.add(new FontFace(family, Uint8Array.from(atob(source), c => c.charCodeAt(0)), {weight, style}));
  }
}
const get = id => document.getElementById(id);
const sample = get('sample'), region = get('region'), size = get('size');
const original = sample.textContent;
get('reset').onclick = () => { sample.textContent = original; };
size.oninput = () => {
  sample.style.fontSize = size.value + 'px';
  document.querySelector('output').value = size.value + ' px';
};
if (innerWidth < 600) size.value = 26;
size.oninput();

let current;
async function render() {
  region.disabled = true;
  get('status').textContent = 'Building the font…';
  try {
    const next = await FreeInkHan.load(region.value);
    sample.lang = region.value;
    sample.style.fontFamily = next.family + ', serif';
    current?.unload();
    current = next;
    get('bank').textContent = (next.bankBytes / 1000).toFixed(0) + ' KB';
    get('font').textContent = (next.fontBytes / 1e6).toFixed(2) + ' MB';
    get('time').textContent = next.buildMs.toFixed(1) + ' ms';
    get('status').textContent = region.selectedOptions[0].text + ' · FreeInk Han loaded';
  } catch {
    current?.unload();
    current = null;
    sample.style.fontFamily = 'serif';
    for (const id of ['bank','font','time']) get(id).textContent = '—';
    get('status').textContent = 'FreeInk Han could not load. Showing system fonts. Change regions to retry.';
  } finally {
    region.disabled = false;
  }
}
region.onchange = render;
render();

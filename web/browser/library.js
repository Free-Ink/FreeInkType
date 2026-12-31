// FreeInk Han for Web • experimental • see licenses.txt
(() => {
'use strict';
const bankURL = new URL('FreeInkHan.inkfont', document.currentScript.src);
const unpack = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
{{writer}}
let ready;
async function open() {
  const response = await fetch(bankURL);
  if (!response.ok) throw Error('Cannot load FreeInkHan.inkfont');
  const data = new Uint8Array(await response.arrayBuffer());
  if (data.length !== {{bytes}}) throw Error('Unexpected FreeInk Han edition');
  const {instance: {exports: sdk}} = await WebAssembly.instantiate(unpack('{{decoder}}'));
  sdk._initialize();
  new Uint8Array(sdk.memory.buffer, sdk.buffer(), data.length).set(data);
  if (!sdk.openBank(data.length)) throw Error('Invalid FreeInk Han file');
  return {sdk, bankBytes: data.length};
}

async function load(lang = 'zh-Hans') {
  const region = ['zh-Hans','zh-Hant','ja'].indexOf(lang);
  if (region < 0) throw RangeError('Use zh-Hans, zh-Hant or ja');
  ready ??= open().catch(error => { ready = undefined; throw error; });
  const {sdk, bankBytes} = await ready;
  const start = performance.now();
  const bytes = reconstruct(sdk.memory, {{tables}}, unpack, cp => sdk.glyph(cp, region),
                            {expected:{{count}}, capacity:5*1024*1024});
  const family = 'FreeInkHan-' + lang;
  const face = await new FontFace(family, bytes).load();
  document.fonts.add(face);
  return {family, bankBytes, fontBytes: bytes.length, buildMs: performance.now() - start,
          unload: () => document.fonts.delete(face)};
}
window.FreeInkHan = {load};
})();

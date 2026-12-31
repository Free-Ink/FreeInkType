// Draw both editions from two-bit masks, without substituting system fonts.
// Run lengths keep the edges on the renderer's pixel grid, including gray samples.
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {basename} from 'node:path';

const [wasm, ch, directory, ...files] = process.argv.slice(2);
const manifest = JSON.parse(readFileSync(directory, 'utf8'));
const comparison = JSON.parse(readFileSync(new URL('han-proof.json', import.meta.url), 'utf8'));
const {instance} = await WebAssembly.instantiate(readFileSync(wasm));
const sdk = instance.exports;
sdk._initialize();
// An assigned slot can still be empty. Resolve the visible repertoire once at
// build time so that phones need only rasterize the current sheet of characters.
function inspect(file, id) {
  const data = readFileSync(file);
  if (data.length > sdk.capacity(id)) throw Error('Font exceeds the renderer buffer');
  new Uint8Array(sdk.memory.buffer, sdk.buffer(id), data.length).set(data);
  if (!sdk.load(id, data.length)) throw Error('Invalid font ' + file);
  const ranges = [];
  const listed = manifest[basename(file)];
  if (!listed.length) throw Error('Empty repertoire ' + file);
  for (const cp of listed) {
    const g = sdk.glyph(id, 0, cp);
    if (g < 0 || cp <= ranges.at(-1)?.[1] || /[\p{Cc}\p{Co}\p{Cs}\p{Z}]/u.test(String.fromCodePoint(cp))) {
      throw Error('Invalid character in coverage for ' + file + ' at U+' + cp.toString(16));
    }
    const ptr = sdk.draw(id, 0, g, 96);
    if (!ptr) throw Error('Cannot draw U+' + cp.toString(16) + ' in ' + file);
    const [, , w, h] = new Int32Array(sdk.memory.buffer, sdk.metrics(), 5);
    if (!new Uint8Array(sdk.memory.buffer, ptr, Math.ceil(w * h / 4)).some(Boolean)) {
      throw Error('Blank drawing for U+' + cp.toString(16) + ' in ' + file);
    }
    if (ranges.length && ranges.at(-1)[1] + 1 === cp) ranges.at(-1)[1] = cp;
    else ranges.push([cp, cp]);
  }
  return {visible: listed.length, ranges};
}
// The optional full check also catches changes to forms outside the two lines.
if (ch === '--all-masks') {
  inspect(files[0], 2);
  const ids = manifest[basename(files[0])].map(cp => sdk.glyph(2, 0, cp)).sort((a, b) => a - b);
  const box = new Int32Array(sdk.memory.buffer, sdk.metrics(), 5);
  let verified = 0;
  for (const group of [comparison, comparison.other]) {
    const hash = createHash('sha256');
    for (const id of ids) for (const region of [0, 1, 2]) for (const size of group.sizes) {
      const ptr = sdk.drawRegion(2, 0, id, size, region);
      if (!ptr) throw Error('Missing Han drawing at ' + size + ' px');
      const w = box[2], h = box[3];
      hash.update(Buffer.from([w, h]));
      hash.update(Buffer.from(sdk.memory.buffer, ptr, Math.ceil(w * h / 4)));
      verified++;
    }
    if (hash.digest('hex') !== group.sha256) throw Error('Han masks differ from the selected capture at ' + group.sizes);
  }
  console.log(verified.toLocaleString('en-US'), 'Han masks and dimensions match the selected capture');
  process.exit(0);
}
const coverage = files.map(inspect);
// File 2 is the measured firmware repertoire, independent of the exhibition faces.
let different = 0;
for (const cp of manifest[basename(files[2])]) {
  const id = sdk.glyph(2, 0, cp);
  const forms = new Set();
  for (const region of [0, 1, 2]) {
    const ptr = sdk.drawRegion(2, 0, id, 160, region);
    if (!ptr) throw Error('Missing regional drawing for U+' + cp.toString(16));
    const [, , w, h] = new Int32Array(sdk.memory.buffer, sdk.metrics(), 5);
    const mask = Buffer.from(sdk.memory.buffer, ptr, Math.ceil(w * h / 4));
    if (!mask.some(Boolean)) throw Error('Empty regional mask');
    forms.add(mask.toString('base64'));
  }
  if (forms.size === 3) different++;
}
const g = sdk.glyph(2, 0, ch.codePointAt(0));

function proof(region) {
  const ptr = sdk.drawRegion(2, 0, g, 360, region);
  if (g < 0 || !ptr) throw Error('Missing regional proof');
  const [, , width, height] = new Int32Array(sdk.memory.buffer, sdk.metrics(), 5);
  const mask = new Uint8Array(sdk.memory.buffer, ptr, Math.ceil(width * height / 4));
  if (!mask.some(Boolean)) throw Error('Blank proof');
  return svg(width, height, (x, y) => ink(mask, y * width + x));
}

function ink(mask, i) {
  return (mask[i >> 2] >> (6 - 2 * (i % 4))) & 3;
}

function svg(width, height, pixel, crisp = false, highlight = 0) {
  const layers = Array(highlight ? 7 : 4).fill('');
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width;) {
      const start = x, value = pixel(x++, y);
      while (x < width && pixel(x, y) === value) x++;
      if (value) layers[value + (start < highlight ? 3 : 0)] += `M${start} ${y}h${x - start}v1H${start}Z`;
    }
  }
  const colors = crisp ? ['#aaa', '#555', '#000'] : ['#b2b2b3', '#646568', '#17181c'];
  if (highlight) colors.push('#b6c1f4', '#6e84e9', '#2546de');
  const paths = colors.map((color, i) =>
    `<path fill="${color}" d="${layers[i + 1]}"/>`).join('');
  const rendering = crisp ? ' shape-rendering="crispEdges"' : '';
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${width} ${height}"${rendering}>${paths}</svg>`;
}

function characterMask(character, pixels, face = 0, region = 0) {
  const id = sdk.glyph(face, 0, character.codePointAt(0));
  const ptr = sdk.drawRegion(face, 0, id, pixels, region);
  const [, top, w, h, advance] = new Int32Array(sdk.memory.buffer, sdk.metrics(), 5);
  if (!ptr || !w || !h) throw Error('Missing specimen glyph ' + character);
  const mask = new Uint8Array(sdk.memory.buffer, ptr, Math.ceil(w * h / 4)).slice();
  if (!mask.some(Boolean)) throw Error('Blank specimen glyph ' + character);
  return {w, h, mask, top, advance: advance / 16};
}

// Print the same 36 sets as the live Serif atlas. Preserve each isolated
// character's proportions, including wide and supplementary-plane glyphs.
function atlasRow(text, pixels = 36) {
  const cells = [...text].map(ch => characterMask(ch, pixels));
  const pitch = Math.max(pixels + 4, ...cells.map(c => c.w + 2));
  const height = Math.max(pixels + 4, ...cells.map(c => c.h));
  return svg(pitch * cells.length, height, (x, y) => {
    const {w, h, mask} = cells[Math.floor(x / pitch)];
    const col = x % pitch - Math.floor((pitch - w) / 2);
    const row = y - Math.floor((height - h) / 2);
    return col < 0 || col >= w || row < 0 || row >= h ? 0 : ink(mask, row * w + col);
  });
}

// Use the same common baseline, advances and 160 px drawings as drawLine.
function wordProof([name, , text, region]) {
  let width = 0;
  const cells = [];
  for (const ch of text) {
    if (ch === ' ') { width += 48; continue; }
    const m = characterMask(ch, 160, 0, region);
    const step = Math.max(m.advance, m.w);
    m.left = Math.round(width + (step - m.w) / 2);
    width += step;
    cells.push(m);
  }
  const top = Math.max(160, ...cells.map(m => m.top));
  const height = top + Math.max(56, ...cells.map(m => m.h - m.top));
  const line = svg(Math.ceil(width), height, (x, y) => {
    const m = cells.find(m => m.left <= x && x < m.left + m.w);
    if (!m) return 0;
    const row = y - top + m.top;
    return row < 0 || row >= m.h ? 0 : ink(m.mask, row * m.w + x - m.left);
  });
  return [name, text, line];
}

// Preserve the full reader box for comparison, then use the font's advance for text.
const {px, lines, glyphs} = comparison;
const stride = px + 1;
for (const [character, pair] of Object.entries(glyphs)) {
  const id = sdk.glyph(2, 0, character.codePointAt(0));
  const ptr = sdk.drawRegion(2, 0, id, px, 0);
  const [left, top, w, h, advance] = new Int32Array(sdk.memory.buffer, sdk.metrics(), 5);
  if (!ptr || left !== 0 || top !== 26 || w !== stride || h !== px || advance !== px * 16)
    throw Error('Unexpected reader box for ' + character);
  const rendered = Buffer.from(sdk.memory.buffer, ptr, Math.ceil(w * h / 4));
  for (const name of ['source', 'fitted']) {
    const mask = pair[name] = Buffer.from(pair[name], 'base64');
    if (mask.length !== rendered.length || !mask.some(Boolean)) throw Error('Bad mask for ' + character);
    for (let y = 0; y < h; y++) {
      if (ink(mask, y * w + px)) throw Error('Ink beyond advance for ' + character);
    }
  }
  if (!rendered.equals(pair.fitted)) throw Error('FreeInkHan.inkfont disagrees with the fitted mask for ' + character);
}
function sample(name) {
  const pitch = px + 12;
  const text = svg(lines[0].length * px, pitch * (lines.length - 1) + px, (x, y) => {
    const row = y % pitch;
    if (row >= px) return 0;
    const character = lines[Math.floor(y / pitch)][Math.floor(x / px)];
    return ink(glyphs[character][name], row * stride + x % px);
  }, true);
  const detail = svg(px, px, (x, y) => ink(glyphs['汽'][name], y * stride + x), true);
  return {text, detail};
}

const drawings = [0, 1, 2].map(proof);
if (new Set(drawings).size !== 3) throw Error('The regional proof must show three different forms');
const samples = ['source', 'fitted'].map(sample);
const input = JSON.parse(readFileSync(0, 'utf8'));
const paper = input.paper ? (await import('./paper-assets.mjs')).paperAssets(sdk, input, characterMask, ink, svg) : {};
const atlas = input.scripts.map(([name, , text]) => [name, text, atlasRow(text)]);
const front = atlasRow(input.front, 112);
const readings = input.readings.map(wordProof);
const scales = [0, 1].map(face => [14, 23, 36, 64].map(px => {
  const {w, h, mask} = characterMask('g', px, face);
  return [px, svg(w, h, (x, y) => ink(mask, y * w + x), true)];
}));
// Check the three repaired pairs at the exact sizes where sharing lost detail.
// Draw fresh, high-resolution letters for the text of the paper.
const repairs = [...'宣亨臼'].map((character, i) => {
  const px = [17, 17, 18][i];
  const sc = characterMask(character, px, 2, 0);
  const jp = characterMask(character, px, 2, 2);
  const changes = [];
  if (sc.w !== jp.w || sc.h !== jp.h) throw Error('Different regional boxes for ' + character);
  for (let k = 0; k < sc.w * sc.h; k++) {
    const a = ink(sc.mask, k), b = ink(jp.mask, k);
    if (a !== b) changes.push([k % sc.w, Math.floor(k / sc.w), a, b]);
  }
  if (changes.length !== [1, 2, 9][i] || (i === 0 && changes[0].join() !== '8,0,0,1'))
    throw Error('Regional detail changed for ' + character + ': ' + JSON.stringify(changes));
  const {w, h, mask} = characterMask(character, 128, 2, 0);
  return svg(w, h, (x, y) => ink(mask, y * w + x));
});
if (sdk.load(2, sdk.capacity(2) + 1) || sdk.glyph(2, 0, ch.codePointAt(0)) >= 0)
  throw Error('Oversized replacement left a usable font');
process.stdout.write(JSON.stringify({drawings, samples, coverage, different, atlas, front, readings, scales, repairs, paper}));

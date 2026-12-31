'use strict';
if (window.FontFace && typeof readingFaces !== 'undefined') {
  for (const [family, weight, source, style] of readingFaces) {
    const face = new FontFace(family, Uint8Array.from(atob(source), c => c.charCodeAt(0)), {weight, style});
    document.fonts.add(face);
  }
}

const $ = id => document.getElementById(id);
const drop = $('drop'), text = $('text'), coverage = $('coverage');
let source, worker, sdk, download, job = 0, timer;
const format = n => n.toLocaleString('en-US');

function message(value, error=false) {
  $('status').textContent = value;
  $('status').classList.toggle('error', error);
}

function stop() {
  ++job;
  clearTimeout(timer);
  worker?.terminate();
  worker = null;
  $('cancel').hidden = true;
  $('convert').disabled = !source;
}

function reset() {
  stop();
  if (download) URL.revokeObjectURL(download);
  download = null;
  sdk = null;
  $('download').removeAttribute('href');
  $('result').hidden = $('curves').hidden = $('preview').hidden = true;
  $('curves').replaceChildren();
  $('empty').hidden = false;
  $('face').textContent = 'FreeInkType';
  $('missing').textContent = '';
}

async function convert() {
  reset();
  if (!source) return;
  if (coverage.value === 'sample' && !text.value.trim()) {
    message('Enter preview text first.', true);
    return;
  }
  const active = job;
  $('convert').disabled = true;
  $('cancel').hidden = false;
  message('Loading the local compiler…');
  const fail = error => {
    if (active !== job) return;
    reset();
    message(error, true);
  };
  try {
    const input = await source.arrayBuffer();
    if (active !== job) return;
    if (![0x00010000,0x74727565].includes(new DataView(input).getUint32(0))) {
      return fail('This file does not contain a TrueType font.');
    }
    worker = new Worker('worker.js');
    worker.onerror = () => fail('Could not start the compiler. Reload and try again.');
    worker.onmessage = async ({data: {progress,error,file,info}}) => {
      if (active !== job) return;
      if (progress) return message(progress);
      if (error) return fail(error);
      try {
        const wasm = await fetch('preview.wasm');
        const {instance} = await WebAssembly.instantiate(await wasm.arrayBuffer());
        if (active !== job) return;
        sdk = instance.exports;
        sdk._initialize();
        const at = sdk.buffer();
        const extra = at + file.length - sdk.memory.buffer.byteLength;
        if (extra > 0) sdk.memory.grow(Math.ceil(extra / 65536));
        new Uint8Array(sdk.memory.buffer,at,file.length).set(file);
        if (!sdk.openFile(file.length)) throw Error('Invalid output');
        $('face').textContent = info.name;
        $('count').textContent = format(info.included)+' of '+format(info.total)+' source characters';
        $('bytes').textContent = format(Math.round(source.size/1000))+' KB → '+format(Math.round(file.length/1000))+' KB';
        const notes = [];
        if (info.omitted) notes.push(format(info.omitted)+' selected characters exceeded the encoder limits.');
        if (info.variable) notes.push('Uses the default variable font settings.');
        if (info.flags & 0x0302) notes.push('The font reports restrictions on embedding or subsetting. Check its license before use.');
        if (coverage.value !== 'sample' && ![...text.value].some(ch => ch.trim() && sdk.lookup(ch.codePointAt(0)) >= 0)) {
          text.value = info.examples;
        }
        $('details').textContent = notes.join(' ');
        download = URL.createObjectURL(new Blob([file],{type:'application/octet-stream'}));
        $('download').download = source.name.replace(/\.ttf$/i,'')+'.inkfont';
        $('download').href = download;
        $('result').hidden = false;
        $('empty').hidden = true;
        render();
        stop();
        message('Converted and reopened with FreeInkType.');
      } catch (e) {
        console.error(e);
        fail('FreeInkType could not open this output. Try a smaller character set.');
      }
    };
    timer = setTimeout(() => fail('Conversion took too long. Try a smaller character set.'), 180000);
    worker.postMessage({input, mode:coverage.value, sample:text.value},[input]);
  } catch {
    fail('Could not read the font. Choose the file again.');
  }
}

function choose(file) {
  if (!file) return;
  source = null;
  reset();
  $('choose').textContent = 'Choose a font';
  $('source').textContent = 'Drop a .ttf file here';
  if (!/\.ttf$/i.test(file.name) || file.size < 12 || file.size > 32*1024*1024) {
    return message('Choose a .ttf file up to 32 MB.', true);
  }
  source = file;
  $('source').textContent = file.name;
  $('choose').textContent = 'Change font';
  convert();
}

// Both views use advances and kerning from the converted file.
// Keep one canvas pixel per reader pixel and wrap the preview at the sheet edge.
function render() {
  const px = Number($('size').value);
  $('px').value = px+' px';
  if (!sdk) return;
  const canvas = $('preview'), width = $('paper').clientWidth;
  if (!width) return;
  const missing = new Set(), runs = [];
  let x = 0, y = 0, last = -1;
  const step = Math.ceil(px*1.55);
  function newline() { x = 0; y += step; last = -1; }
  for (const word of text.value.split(/(\s)/u)) {
    const glyphs = [];
    let length = 0, prev = -1;
    for (const ch of word) {
      if (ch === '\n') { newline(); continue; }
      const id = sdk.lookup(ch.codePointAt(0));
      if (id < 0 || !sdk.draw(id,px)) { missing.add(ch); continue; }
      const m = new Int32Array(sdk.memory.buffer,sdk.metrics(),5);
      const advance = m[4]/16;
      length += sdk.kern(prev,id,px)/16 + advance;
      glyphs.push({id,advance});
      prev = id;
    }
    if (x && x + length > width) {
      newline();
      if (!word.trim()) continue;
    }
    for (const {id,advance} of glyphs) {
      x += sdk.kern(last,id,px)/16;
      if (x && x + advance > width) newline();
      runs.push({id,x:Math.round(x),y:y+px});
      x += advance;
      last = id;
    }
  }
  const height = Math.min(4096,y+step);
  const curves = $('curves'), pixels = $('pixel-mode').checked;
  curves.toggleAttribute('hidden', pixels);
  canvas.hidden = !pixels;
  curves.replaceChildren();
  if (pixels) {
    canvas.width = width;
    canvas.height = height;
    drawPixels(canvas, runs, px);
  } else {
    curves.setAttribute('viewBox', '0 0 ' + width + ' ' + height);
    const shapes = new Map();
    for (const {id,x,y} of runs) {
      if (y > height) break;
      if (!shapes.has(id)) shapes.set(id, readPath(sdk.memory, sdk.pathFor(id)));
      placePath(curves, shapes.get(id), px, x, y);
    }
  }
  (pixels ? canvas : curves).setAttribute('aria-label',text.value);
  const notes = [];
  if (missing.size) notes.push('Unavailable at this size or missing from this file — '+[...missing].map(c => c === ' ' ? 'space' : c).join(' '));
  if (y+step > height) notes.push('Preview shortened. Reduce the size to see more.');
  $('missing').textContent = notes.join(' ');
}

function drawPixels(canvas, runs, px) {
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = '#17181c';
  for (const run of runs) {
    if (run.y > canvas.height) break;
    const ptr = sdk.draw(run.id,px);
    const [left,top,w,h] = new Int32Array(sdk.memory.buffer,sdk.metrics(),5);
    const mask = new Uint8Array(sdk.memory.buffer,ptr,Math.ceil(w*h/4));
    for (let i=0;i<w*h;i++) {
      const shade = (mask[i>>2] >> (6-2*(i%4))) & 3;
      if (!shade) continue;
      ctx.globalAlpha = shade/3;
      ctx.fillRect(run.x+left+i%w,run.y-top+Math.floor(i/w),1,1);
    }
  }
}

$('pixel-mode').onchange = render;
$('choose').onclick = () => $('file').click();
drop.onclick = e => { if (e.target !== $('file') && e.target !== $('choose')) $('file').click(); };
$('file').onchange = e => { choose(e.target.files[0]); e.target.value = ''; };
drop.ondragover = e => { e.preventDefault(); drop.classList.add('active'); };
drop.ondragleave = () => drop.classList.remove('active');
drop.ondrop = e => { e.preventDefault(); drop.classList.remove('active'); choose(e.dataTransfer.files[0]); };
$('convert').onclick = convert;
$('cancel').onclick = () => { reset(); message('Conversion cancelled.'); };
coverage.onchange = () => { if (source) convert(); };
text.oninput = () => {
  if (coverage.value === 'sample' && source) {
    reset();
    message('Convert again to include the updated text.');
  } else render();
};
$('size').oninput = render;
new ResizeObserver(render).observe($('paper'));

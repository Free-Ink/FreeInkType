'use strict';
const $ = id => document.getElementById(id);
const fmt = n => n.toLocaleString('en-US');
const code = ch => 'U+' + ch.codePointAt(0).toString(16).toUpperCase().padStart(4, '0');
const assets = JSON.parse($('assets').textContent);
const files = [...document.querySelectorAll('.file-list a')];
const forcedColors = matchMedia('(forced-colors: active)');
const size = $('size');
let family = 0, sdk, enabled = true;
let trial = $('letters').firstElementChild;
function bytes(s) {
  if (Uint8Array.fromBase64) return Uint8Array.fromBase64(s);
  const binary = atob(s);
  const out = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) out[i] = binary.charCodeAt(i);
  return out;
}

// The renderer reuses both its metrics and its packed buffer on the next call.
function glyph(face, style, ch, px, region = null) {
  const g = sdk.glyph(face, style, ch.codePointAt(0));
  if (g < 0) return null;
  const ptr = region === null ? sdk.draw(face, style, g, px) : sdk.drawRegion(face, style, g, px, region);
  if (!ptr) return null;
  const [left, top, w, h, advance] = new Int32Array(sdk.memory.buffer, sdk.metrics(), 5);
  const shape = readPath(sdk.memory, sdk.pathFor(face, style, g, region ?? -1));
  return {g, left, top, w, h, advance: advance / 16, shape, px};
}

function graphic(m, width = m.w, height = m.h, top = m.top) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 ' + width + ' ' + height);
  svg.setAttribute('aria-hidden','true');
  placePath(svg, m.shape, m.px, (width - m.w)/2 - m.left, top);
  return svg;
}

// Compose the wordmark at a fixed large em size, then fit its ink bounds to the page.
function wordmark(){
  const svg=$('title');
  if (svg.childElementCount) return;
  const letters=[];
  let x=0, top=0, bottom=0;
  const spacing=[0,-16,-6,-12,-14,-9,1,-20,-5,-4,-10];
  for (const [i,ch] of [...document.querySelector('h1 span').textContent].entries()){
    const m=glyph(0,i<7?0:2,ch,480);
    x+=spacing[i];
    letters.push([m,Math.round(x)+m.left]);
    x+=m.advance;
    top=Math.max(top,m.top);
    bottom=Math.max(bottom,m.h-m.top);
  }
  const left=letters[0][1], [last,right]=letters.at(-1);
  svg.setAttribute('viewBox', '0 0 '+(right+last.w-left+4)+' '+(top+bottom+4));
  for (const [m,pos] of letters) placePath(svg, m.shape, m.px, 2+pos-left-m.left, 2+top);
}
// Each spread draws from nine different sets in the atlas. The same controls
// open a full-size letter and its neighbors without loading another font.
const spreads = $('spread').dataset.pages.split(' ');
function setupSpreads(rows, inspect) {
  let current = 0;
  const note = $('note');
  const prompt = note.textContent;
  function show(step) {
    current = (current + step + spreads.length) % spreads.length;
    $('position').textContent = [current + 1, spreads.length].map(n => String(n).padStart(2, '0')).join(' / ');
    note.textContent = prompt;
    const items = [...spreads[current]].map(ch => {
      const index = rows.findIndex(row => row[2].includes(ch));
      const script = rows[index][0];
      const button = document.createElement('button');
      button.setAttribute('aria-label', script + ' · ' + ch + ' · ' + code(ch));
      const fallback = document.createElement('span');
      fallback.textContent = ch;
      button.append(atlasGlyph(ch, 300), fallback);
      button.onclick = () => inspect(index, ch);
      button.onpointerenter = button.onfocus = () => { note.textContent = script + ' · ' + code(ch); };
      button.onpointerleave = button.onblur = () => { note.textContent = prompt; };
      return button;
    });
    $('spread').replaceChildren(...items);
  }
  $('prev').onclick = () => show(-1);
  $('next').onclick = () => show(1);
  show(0);
}

// Measure with the same reader advances and bearings, then display the outlines.
function paintWord(svg, word, style, px) {
  let advance = 0, last = -1, top = 0, bottom = 0, left = 0, right = 0;
  const line = [];
  for (const ch of word) {
    const m = glyph(family, style, ch, px * 3);
    advance += sdk.kern(family, style, last, m.g, px * 3) / 16;
    const x = Math.round(advance) + m.left;
    line.push([m, x]);
    top = Math.max(top, m.top);
    bottom = Math.max(bottom, m.h - m.top);
    left = Math.min(left, x);
    right = Math.max(right, x + m.w);
    advance += m.advance;
    last = m.g;
  }
  svg.replaceChildren();
  svg.setAttribute('viewBox', '0 0 '+(right-left)+' '+(top+bottom));
  svg.style.width = (right-left) / 3 + 'px';
  for (const [m, x] of line) placePath(svg, m.shape, m.px, x-left-m.left, top);
}

function paintPixels(c, mask) {
  c.style.removeProperty('width');
  const ratio = window.devicePixelRatio || 1;
  c.width=Math.round(c.clientWidth*ratio);
  c.height=Math.round(c.clientHeight*ratio);
  const ctx=c.getContext('2d');
  const scale=Math.min(c.height*.86/mask.h,c.width*.79/mask.w);
  const x=(c.width-mask.w*scale)/2, y=(c.height-mask.h*scale)/2;
  const ptr = sdk.draw(family, $('weight').selectedIndex, mask.g, mask.px);
  const data = new Uint8Array(sdk.memory.buffer, ptr, Math.ceil(mask.w*mask.h/4));
  ctx.fillStyle=getComputedStyle(c).color;
  for(let i=0;i<mask.w*mask.h;i++){
    ctx.globalAlpha=((data[i>>2] >> (6-2*(i%4))) & 3)/3;
    const col=i%mask.w,row=Math.floor(i/mask.w);
    const x0=Math.round(x+col*scale),y0=Math.round(y+row*scale);
    ctx.fillRect(x0,y0,Math.round(x+(col+1)*scale)-x0,Math.round(y+(row+1)*scale)-y0);
  }
}

function showLetter() {
  const px = Number(size.value);
  const style = $('weight').selectedIndex;
  const styleName = $('weight').options[style].text;
  const {ch, word, lang} = trial.dataset;
  const inspect = $('pixels').getAttribute('aria-pressed') === 'true';
  const canvas = $('letter');
  canvas.hidden = !inspect;
  const wordView = $('word-view');
  wordView.toggleAttribute('hidden', inspect);
  wordView.setAttribute('aria-label', word);
  wordView.setAttribute('lang', lang);
  canvas.lang = lang;
  canvas.setAttribute('aria-label', inspect ? ch : word);
  $('plot').classList.toggle('inspect', inspect);
  $('filename').textContent = files[family].download;
  $('family').textContent = family ? 'Sans ⇄' : 'Serif ⇄';
  $('pixels').textContent = inspect ? 'Show word' : 'Inspect pixels';
  size.nextElementSibling.textContent = px + ' px';
  const description = styleName + ' · ' + px + ' px per em';
  if (inspect) {
    const mask = glyph(family, style, ch, px);
    paintPixels(canvas, mask);
    $('status').textContent = code(ch) + ' · ' + description + ' · ' + mask.w + ' × ' + mask.h +
      ' px mask · ' + (Math.ceil(mask.w * mask.h / 4) / 1000).toFixed(2) + ' KB';
  } else {
    paintWord(wordView, word, style, px);
    $('status').textContent = trial.textContent + ' · ' + description;
  }
  for (const b of $('letters').children) b.setAttribute('aria-pressed', String(b === trial));
}

const article = document.querySelector('article');
// Only the site's reading repertoire is needed for native text. Script samples
// and the interactive glyph inspector still exercise the full embedded engine.
function readingFonts() {
  const tables = JSON.parse($('font-tables').textContent);
  const characters = new Set(' ©®°±×÷–—‘’“”•… −→↑↓↗⇄');
  for (let cp = 32; cp <= 126; cp++) characters.add(String.fromCharCode(cp));
  const points = Array.from(characters, c => c.codePointAt(0)).sort((a,b) => a-b);
  return tables.map((metadata, index) => {
    const face = index === 1 || index === 2 ? 1 : 0, style = [0,0,1,2][index];
    const family = face ? 'FreeInk Sans' : 'FreeInk Serif';
    const weight = style === 1 ? '700' : '400';
    const data = reconstruct(sdk.memory, metadata, bytes, cp => sdk.textOutline(face, style, cp), {
      points, capacity: points.length * 960,
      kern(codes) {
        const ids = codes.map(cp => sdk.glyph(face, style, cp));
        const pairs = [];
        for (let a = 0; a < ids.length; a++) {
          for (let b = 0; b < ids.length; b++) {
            const adjustment = sdk.kern(face, style, ids[a], ids[b], 500);
            if (adjustment) pairs.push(a+1, b+1, Math.round(adjustment / 8));
          }
        }
        return pairs;
      }
    });
    return {family, weight, data, style: style === 2 ? 'italic' : 'normal'};
  });
}

async function loadReadingFonts() {
  if (!window.FontFace) return false;
  try {
    const faces = await Promise.all(readingFonts().map(({family,weight,data,style}) =>
      new FontFace(family, data, {weight,style}).load()));
    faces.forEach(face => document.fonts.add(face));
    return true;
  } catch (error) {
    console.warn('Using system text for this browser.', error);
    return false;
  }
}

function compose() {
  const useInk = enabled && !forcedColors.matches;
  document.documentElement.classList.toggle('ink', useInk);
  if (useInk) wordmark();
}

function calc() {
  const marks = Number($('density').value);
  const packed = Math.ceil(marks / 5);
  const withStrip = 4600 + packed;
  const fullPlane = 48000;
  const total = Math.min(fullPlane, withStrip);
  $('marks').textContent = fmt(marks);
  const kb = n => Number((n / 1000).toFixed(1));
  $('amount').textContent = kb(total);
  $('meter').style.width = (100 * total / fullPlane) + '%';
  $('packed-shades').textContent = kb(packed);
  $('packed-total').textContent = kb(withStrip);
  $('method').textContent = total === fullPlane ? 'Full plane' : 'Packed shades with transfer strip';
  $('workspace').classList.toggle('full-plane', total === fullPlane);
}

// The build checks the supplied regular-style repertoire with this renderer.
// Expand only the selected file’s nonblank ranges, never its full set of masks.
const repertoires = JSON.parse($('ranges').textContent);
function repertoire(face) {
  const chars = [];
  for (const [low, high] of repertoires[face]) {
    for (let cp = low; cp <= high; cp++) chars.push(String.fromCodePoint(cp));
  }
  return chars;
}

// Retain a common em square for regional proofs so that strokes line up.
const regions = [['SC', 'Simplified Chinese'], ['TC', 'Traditional Chinese'], ['JP', 'Japanese']];
function showDrawing(face, ch, available = true) {
  const target = $('drawings');
  target.replaceChildren();
  $('selected-code').textContent = ch ? code(ch) : '';
  $('forms').textContent = '';
  $('drawing-source').textContent = ch ? files[face].download : '';
  for (const b of $('examples').children) b.setAttribute('aria-pressed', String(b.dataset.ch === ch));
  if (!ch) return;
  if (!available) {
    target.textContent = 'No visible drawing for ' + code(ch) + ' in this file.';
    return;
  }
  const regional = sdk.hasRegions(face, sdk.glyph(face, 0, ch.codePointAt(0)));
  const masks = [];
  for (const [i, [short, name]] of regions.entries()) {
    const m = glyph(face, 0, ch, 360, regional ? i : null);
    if (!m || !m.w || !m.h) {
      target.textContent = 'No drawing in this file for ' + code(ch) + '.';
      return;
    }
    const fig = document.createElement('figure');
    fig.append(graphic(m));
    if (!regional) {
      $('forms').textContent = 'Regular';
      fig.setAttribute('aria-label', ch);
      target.append(fig);
      break;
    }
    const label = document.createElement('figcaption');
    const abbr = document.createElement('b');
    abbr.textContent = short;
    label.append(abbr, name);
    fig.append(label);
    fig.setAttribute('aria-label', ch + ', ' + name);
    target.append(fig);
    masks.push(m);
  }
  if (!regional) return;
  function same(a, b) {
    return masks[a].shape.d === masks[b].shape.d && masks[a].shape.em === masks[b].shape.em;
  }
  const scTc = same(0, 1), tcJp = same(1, 2);
  $('forms').textContent = scTc && tcJp ? 'One shared drawing' : scTc ? 'SC and TC match' :
    tcJp ? 'TC and JP match' : same(0, 2) ? 'SC and JP match' : 'Three distinct drawings';
}

function characterButton(ch, m) {
  const button = document.createElement('button');
  button.dataset.ch = ch;
  const label = code(ch) + (m ? ' · ' + ch : ' · unavailable');
  button.title = label;
  button.setAttribute('aria-label', label);
  if (m) {
    // Keep punctuation small and preserve the baseline in mixed-script input.
    const height = Math.max(104, m.h);
    const top = Math.min(height - m.h, Math.max(0, 80 - m.top));
    button.append(graphic(m, Math.max(96, m.w), height, top + m.top));
  } else {
    button.textContent = '×';
  }
  return button;
}

// Lay out an unshaped line from the selected file. Give combining marks
// their own space and show missing shapes explicitly, without font fallback.
function drawLine(line, face, chars, input, region) {
  line.replaceChildren();
  for (const ch of input) {
    const cell = document.createElement('span');
    if (/\s/u.test(ch)) {
      cell.style.width = '.3em';
    } else {
      const m = chars.includes(ch) && glyph(face, 0, ch, 160, region);
      if (m) {
        cell.style.width = Math.max(m.advance, m.w) / 160 + 'em';
        const svg = graphic(m);
        svg.style.width = m.w / 160 + 'em';
        svg.style.top = (1 - m.top / 160) + 'em';
        cell.append(svg);
      } else {
        cell.className = 'missing';
        cell.textContent = '×';
      }
    }
    line.append(cell);
  }
}

function preview(face, chars, input, region = null) {
  $('typed').hidden = !input.length;
  drawLine($('line'), face, chars, input, region);
}

// The menu contains shortcuts, never a substitute for enumerating the file.
const ranges = [
  ['Latin', 0x41, 0x024f], ['Greek', 0x0370, 0x03ff], ['Cyrillic', 0x0400, 0x052f],
  ['Armenian', 0x0530, 0x058f], ['Hebrew', 0x0590, 0x05ff], ['Arabic', 0x0600, 0x06ff],
  ['Devanagari', 0x0900, 0x097f], ['Bengali', 0x0980, 0x09ff],
  ['Gurmukhi', 0x0a00, 0x0a7f], ['Gujarati', 0x0a80, 0x0aff], ['Odia', 0x0b00, 0x0b7f],
  ['Tamil', 0x0b80, 0x0bff], ['Telugu', 0x0c00, 0x0c7f], ['Kannada', 0x0c80, 0x0cff],
  ['Malayalam', 0x0d00, 0x0d7f], ['Sinhala', 0x0d80, 0x0dff], ['Thai & Lao', 0x0e00, 0x0eff],
  ['Georgian', 0x10a0, 0x10ff], ['Ethiopic', 0x1200, 0x137f],
  ['Symbols', 0x2000, 0x2bff], ['Kana', 0x3040, 0x30ff], ['Bopomofo', 0x3105, 0x312f], ['Han', 0x4e00, 0x9fff],
  ['Yi', 0xa000, 0xa4cf], ['Hangul', 0xac00, 0xd7af], ['Beyond U+FFFF', 0x10000, 0x10ffff]
];

function setupSheet() {
  const query = $('query'), selector = $('face'), sheet = $('sheet'), jump = $('jump');
  const examples = $('examples');
  const hanExamples = [...examples.dataset.chars];
  const specimen = [...spreads.join('') + 'gÉßÑβЇმか読봄ஆ字'];
  const readings = [...$('readings').children].map(button => {
    const line = button.querySelector('b');
    return {button, line, text: line.textContent, region: Number(button.dataset.region)};
  });
  const count = 48;
  let face, chars, first, selected, position;
  function select(i, focus = false) {
    const active = sheet.children[i];
    if (!active) return;
    selected = active.dataset.ch;
    position = i;
    for (const b of sheet.children) {
      b.setAttribute('aria-pressed', String(b === active));
      b.tabIndex = b === active ? 0 : -1;
    }
    showDrawing(face, selected, !!active.querySelector('svg'));
    if (focus) active.focus();
  }
  function render(list, index, focus = false) {
    const buttons = list.map((ch, i) => {
      const available = first >= 0 || chars.includes(ch);
      const b = characterButton(ch, available ? glyph(face, 0, ch, 96) : null);
      b.onclick = () => select(i);
      return b;
    });
    sheet.replaceChildren(...buttons);
    select(index, focus);
  }
  function page(index, focus = false) {
    first = Math.floor(index / count) * count;
    const end = Math.min(first + count, chars.length);
    $('earlier').disabled = !first;
    $('later').disabled = end === chars.length;
    $('found').textContent = fmt(first + 1) + '–' + fmt(end) + ' of ' + fmt(chars.length);
    render(chars.slice(first, end), index - first, focus);
  }
  function move(index, focus = false) {
    query.value = '';
    $('clear').hidden = true;
    jump.value = '';
    preview(face, chars, []);
    page(index, focus);
  }
  function sampler() {
    first = -1;
    query.value = '';
    $('clear').hidden = true;
    jump.value = 'sample';
    preview(face, chars, []);
    $('earlier').disabled = true;
    $('later').disabled = false;
    $('found').textContent = 'Sample · ' + fmt(chars.length) + ' characters';
    render(specimen, 0);
  }
  function search() {
    const text = query.value.trim();
    $('clear').hidden = !query.value;
    jump.value = '';
    preview(face, chars, []);
    if (!text) {
      page(Math.max(0, chars.indexOf(selected)));
      return;
    }
    const unicode = /^(?:U\+|0x)([0-9a-f]{1,6})$/i.exec(text);
    const cp = unicode && parseInt(unicode[1], 16);
    let list = [];
    let message = '', truncated = false;
    if (/^(?:U\+|0x)/i.test(text)) {
      if (!unicode || cp > 0x10ffff || (cp >= 0xd800 && cp <= 0xdfff)) {
        message = 'Enter a Unicode value such as U+0041.';
      } else {
        list = [String.fromCodePoint(cp)];
      }
    } else {
      const input = [];
      for (const ch of text) {
        if (/[\p{Cc}\p{Cf}]/u.test(ch)) continue;
        if (list.length === count) { truncated = true; break; }
        if (!/\s/u.test(ch)) list.push(ch);
        input.push(ch);
      }
      if (list.length > 1) preview(face, chars, input, readings.find(r => r.text === text)?.region);
      if (!list.length) message = 'Enter visible characters to inspect.';
    }
    const indices = list.map(ch => chars.indexOf(ch));
    if (list.length === 1 && indices[0] >= 0) {
      page(indices[0]);
      return;
    }
    first = -1;
    $('earlier').disabled = $('later').disabled = true;
    const missing = indices.filter(i => i < 0).length;
    $('found').textContent = message || (truncated ? 'First 48 · ' : '') +
      (list.length - missing) + ' of ' + list.length + ' found' +
      (missing ? ' · × unavailable' : '');
    if (!list.length) {
      sheet.replaceChildren();
      showDrawing(face, null);
      $('drawings').textContent = message;
      return;
    }
    render(list, 0);
  }
  function loadFace(id, ch = selected) {
    face = id;
    selector.value = String(face);
    chars = repertoire(face);
    jump.replaceChildren(new Option('Choose a range', ''), new Option('First page', '0'));
    if (face === 0) jump.add(new Option('Mixed sample', 'sample'));
    for (const [name, low, high] of ranges) {
      const index = chars.findIndex(c => c.codePointAt(0) >= low);
      if (index >= 0 && chars[index].codePointAt(0) <= high) jump.add(new Option(name, String(index)));
    }
    jump.add(new Option('Last page', String(chars.length - 1)));
    $('coverage').textContent = files[face].download + ' · ' + fmt(chars.length) +
      ' visible code points in regular style. Spaces, private-use slots and empty drawings are excluded. Some formatting marks have visible isolated forms.';
    const presets = face === 2 ? hanExamples : [...(face ? 'gΩЖあ書語' : 'æЖகঅ한書')];
    examples.replaceChildren(...presets.map(letter => {
      const button = characterButton(letter, glyph(face, 0, letter, 96));
      button.onclick = () => move(chars.indexOf(letter));
      return button;
    }));
    if (query.value) search();
    else move(chars.includes(ch) ? chars.indexOf(ch) : 0);
  }

  $('regional-example').onclick = () => {
    query.value = '';
    loadFace(2, hanExamples[0]);
    $('comparison').scrollIntoView({block: 'center'});
    examples.firstElementChild.focus({preventScroll: true});
  };
  sheet.onkeydown = e => {
    const columns = getComputedStyle(sheet).gridTemplateColumns.split(' ').length;
    const last = sheet.children.length - 1;
    const deltas = {ArrowLeft: -1, ArrowRight: 1, ArrowUp: -columns, ArrowDown: columns,
      Home: -position, End: last - position, PageUp: -count, PageDown: count};
    if (!Object.hasOwn(deltas, e.key)) return;
    e.preventDefault();
    const next = position + deltas[e.key];
    if (next >= 0 && next <= last) select(next, true);
    else if (first >= 0) move(Math.max(0, Math.min(chars.length - 1, first + next)), true);
  };
  $('earlier').onclick = () => move(first - count);
  $('later').onclick = () => move(first < 0 ? 0 : first + count);
  selector.onchange = () => loadFace(Number(selector.value));
  jump.onchange = () => {
    if (jump.value === 'sample') sampler();
    else if (jump.value !== '') move(Number(jump.value));
  };
  query.oninput = e => { if (!e.isComposing) search(); };
  query.oncompositionend = search;
  $('clear').onclick = () => { query.value = ''; search(); query.focus(); };
  loadFace(0);
  sampler();
  for (const {button, line, text, region} of readings) {
    line.setAttribute('role', 'img');
    line.setAttribute('aria-label', text);
    drawLine(line, 0, chars, text, region);
    button.disabled = false;
    button.onclick = () => {
      query.value = text;
      loadFace(0);
      $('typed').scrollIntoView();
      sheet.children[0].focus({preventScroll: true});
    };
  }
  return ch => {
    query.value = '';
    loadFace(0, ch);
    $(innerWidth < 721 ? 'comparison' : 'type').scrollIntoView();
    sheet.children[position].focus({preventScroll: true});
  };
}

// All 504 atlas characters use the full regular Serif file.
function atlasGlyph(ch, px) {
  const m = glyph(0, 0, ch, px);
  if(!m || !m.w || !m.h)throw Error('Missing specimen character '+ch);
  return graphic(m);
}
// Preserve the relative heights and baseline of all characters in a set.
function atlasLine(script, text, open){
  const row=document.createElement('div');
  row.className='alphabet';
  row.setAttribute('role','group');
  row.setAttribute('aria-label',script);
  const rtl=script==='Arabic'||script==='Hebrew';
  row.dir=rtl?'rtl':'ltr';
  const chars=[...text];
  const masks=chars.map(ch=>glyph(0,0,ch,112));
  const top=Math.max(...masks.map(m=>m.top));
  const height=top+Math.max(...masks.map(m=>m.h-m.top));
  const width=Math.max(...masks.map(m=>m.w));
  masks.forEach((m,i)=>{
    const button=document.createElement('button');
    button.append(graphic(m, width, height, top));
    button.setAttribute('aria-label',chars[i]+' · '+code(chars[i]));
    button.title=code(chars[i]);
    button.setAttribute('aria-haspopup','dialog');
    button.tabIndex=i===0?0:-1;
    button.onclick=()=>open(chars[i]);
    button.onkeydown=e=>{
      if(e.key!=='ArrowLeft'&&e.key!=='ArrowRight')return;
      e.preventDefault();
      const step=(e.key==='ArrowRight')!==rtl?1:-1;
      const next=row.children[(i+step+chars.length)%chars.length];
      row.querySelector('[tabindex="0"]').tabIndex=-1;
      next.tabIndex=0;
      next.focus();
    };
    row.append(button);
  });
  return row;
}
function setupAtlas(locate){
  const rows=JSON.parse($('samples').textContent);
  const dialog=$('detail');
  let current=0;
  function inspect(ch){
    $('focus-glyph').replaceChildren(atlasGlyph(ch,360));
    $('code').textContent=code(ch);
    $('locate').onclick=()=>{dialog.close();locate(ch)};
    for(const b of $('choices').children)b.setAttribute('aria-pressed',String(b.dataset.ch===ch));
  }
  function select(i,selected){
    current=(i+rows.length)%rows.length;
    const [script,languages,text]=rows[current];
    $('script-name').textContent=script;
    $('languages').textContent=languages;
    $('choices').replaceChildren();
    for(const ch of text){
      const b=document.createElement('button');
      b.setAttribute('aria-label',ch);
      b.dataset.ch=ch;
      b.append(atlasGlyph(ch,108));
      b.onclick=()=>inspect(ch);
      $('choices').append(b);
    }
    $('choices').dir=script==='Arabic'||script==='Hebrew'?'rtl':'ltr';
    inspect(selected||[...text][0]);
    if(!dialog.open)dialog.showModal();
  }
  setupSpreads(rows, select);
  rows.forEach(([script,languages,text],i)=>{
    $('sampler').append(atlasGlyph([...text][0],112));
    const group=document.createElement('div');
    group.className='script-set';
    const label=document.createElement('div');
    label.append(script);
    if(languages!==script){
      const caption=document.createElement('small');
      caption.textContent=languages;
      label.append(caption);
    }
    group.append(atlasLine(script,text,ch=>select(i,ch)),label);
    $('sets').append(group);
  });
  $('back').onclick=()=>select(current-1);
  $('forward').onclick=()=>select(current+1);
  $('close').onclick=()=>dialog.close();
  dialog.onclick=e=>{
    const r=dialog.getBoundingClientRect();
    if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom){
      if(e.target===dialog)dialog.close();
    }
  };
}

function clearPreview() {
  if (!document.documentElement.classList.contains('preview')) return;
  document.documentElement.classList.remove('preview');
  window.previewFaces?.forEach(face => document.fonts.delete(face));
  delete window.previewFaces;
  $('sampler').replaceChildren();
  $('spread').replaceChildren();
}

async function start() {
  sdk = (await WebAssembly.instantiate(bytes(assets[0]))).instance.exports;
  sdk._initialize();
  for (const [id, link] of files.entries()) {
    const data = bytes(assets[id + 1]);
    if (data.length > sdk.capacity(id)) throw Error('File exceeds renderer capacity');
    new Uint8Array(sdk.memory.buffer, sdk.buffer(id), data.length).set(data);
    if (!sdk.load(id, data.length)) throw Error('Cannot open ' + link.download);
    link.href = URL.createObjectURL(new Blob([data], {type: 'application/octet-stream'}));
  }
  $('license').href = URL.createObjectURL(new Blob([$('notices').textContent], {type: 'text/plain;charset=utf-8'}));
  const native = await loadReadingFonts();
  document.documentElement.classList.toggle('native', native);
  clearPreview();
  const locate = setupSheet();
  setupAtlas(locate);
  for (const button of $('letters').children) {
    button.onclick = () => { trial = button; showLetter(); };
  }
  $('pixels').onclick = () => {
    const b = $('pixels');
    b.setAttribute('aria-pressed', String(b.getAttribute('aria-pressed') !== 'true'));
    showLetter();
  };
  size.oninput = showLetter;
  $('weight').onchange = showLetter;
  $('family').onclick = () => { family = 1 - family; showLetter(); };
  $('density').oninput = calc;
  function switchTypography() {
    enabled = !enabled;
    for (const id of ['footer-mode', 'skip-mode']) {
      $(id).textContent = enabled ? 'Use your system font' : 'Use FreeInkType';
    }
    compose();
  }
  $('footer-mode').onclick = $('skip-mode').onclick = switchTypography;
  forcedColors.addEventListener('change', compose);
  document.documentElement.classList.add('running');
  $('fallback').hidden = true;
  showLetter();
  compose();
  let width = innerWidth, dpr = devicePixelRatio, timer;
  addEventListener('resize', () => {
    if (width === innerWidth && dpr === devicePixelRatio) return;
    width = innerWidth;
    dpr = devicePixelRatio;
    clearTimeout(timer);
    timer = setTimeout(() => { showLetter(); compose(); }, 100);
  });
  const links = [...document.querySelectorAll('aside a')];
  const chapters = links.map(a => $(a.hash.slice(1)));
  function highlightSection() {
    const line = Math.min(innerHeight * .3, 180);
    const current = chapters.findIndex(s => s.getBoundingClientRect().bottom > line);
    links.forEach((a, i) => a.classList.toggle('active', i === current));
  }
  addEventListener('scroll', highlightSection, {passive: true});
  addEventListener('resize', highlightSection);
  for (const details of article.querySelectorAll('details')) {
    details.addEventListener('toggle', highlightSection);
  }
  highlightSection();
  if (location.hash) $(location.hash.slice(1))?.scrollIntoView();
}

$('read-credits').onclick = () => { $('credits').open = true; };
const printDetails = [...article.querySelectorAll('details')];
let beforePrint;
addEventListener('beforeprint', () => {
  beforePrint = printDetails.map(d => d.open);
  printDetails.forEach(d => { d.open = true; });
});
addEventListener('afterprint', () => {
  printDetails.forEach((d, i) => { d.open = beforePrint[i]; });
});
start().catch(error => {
  clearPreview();
  document.documentElement.classList.remove('running', 'ink');
  $('fallback').hidden = false;
  $('letter').hidden = true;
  $('status').textContent = 'Static reading mode · System typography';
  console.error(error);
});

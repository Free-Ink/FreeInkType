import {reconstruct} from './native-font.js';

// Reuse the web renderer's unhinted contours for selectable text in the PDF.
export function paperAssets(sdk, input, characterMask, ink, svg) {
  const repertoire = new Set(input.characters + ' ©®°±×÷–—‘’“”•… −→↑↓↗⇄†');
  for (let cp = 32; cp <= 126; cp++) repertoire.add(String.fromCharCode(cp));
  const points = [...repertoire].map(c => c.codePointAt(0)).filter(cp => cp >= 32 && cp < 0x3000).sort((a,b) => a-b);
  const fonts = input.paper.map(([id,style,tables]) => {
    const data = reconstruct(sdk.memory, tables, s => Uint8Array.from(Buffer.from(s, 'base64')),
      cp => sdk.textOutline(id, style, cp), {
        points, capacity: points.length * 2048,
        kern(codes) {
          const ids = codes.map(cp => sdk.glyph(id, style, cp));
          const pairs = [];
          for (let a = 0; a < ids.length; a++) {
            for (let b = 0; b < ids.length; b++) {
              const value = sdk.kern(id, style, ids[a], ids[b], 500);
              if (value) pairs.push(a + 1, b + 1, Math.round(value / 8));
            }
          }
          return pairs;
        }
      });
    return Buffer.from(data).toString('base64');
  });
  const cover = [...input.front].map(c => {
    const {w, h, mask} = characterMask(c, 216);
    const glyph = svg(w, h, (x,y) => ink(mask, y*w+x));
    return [c, glyph.replace('#17181c','#ffffff').replace('#b2b2b3','#6e84e9').replace('#646568','#b6c1f4')];
  });
  // At 250 px per em a four-unit placement step is exactly one pixel.
  const water = [...'江河'].map(c => {
    const {w, h, mask} = characterMask(c, 250, 2);
    const pixel = (x, y) => ink(mask, y * w + x);
    const columns = Array.from({length: w}, (_, x) =>
      Array.from({length: h}, (_, y) => pixel(x, y)).join(''));
    const left = columns.findIndex(col => /[123]/.test(col));
    const end = columns.findIndex((col, x) => x > left && /^0+$/.test(col));
    if (left < 0 || end <= left) throw Error('Cannot isolate the water component in ' + c);
    return {left, part: columns.slice(left, end).join(''), glyph: svg(w, h, pixel, false, end)};
  });
  if (water[0].part !== water[1].part || water[0].left - water[1].left !== 3)
    throw Error('The water components no longer match after a three-pixel shift');

  const rows = [0, 2].map(region => {
    const {advance, mask} = characterMask('宣', 17, 2, region);
    return Array.from({length: advance}, (_, x) => ink(mask, x));
  });
  return {fonts, cover, water: water.map(item => item.glyph), rows};
}

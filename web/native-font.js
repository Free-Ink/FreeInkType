// Assemble an in-memory TrueType face from the bundled SDK's glyph records.
// Glyph zero is empty. The SDK reuses its output buffer between calls.
function reconstruct(memory, metadata, unpack, glyph, {expected, capacity, points, kern}) {
  const tables = Object.fromEntries(Object.entries(metadata).map(([tag, data]) => [tag, unpack(data)]));
  const view = bytes => new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const head = view(tables.head), hhea = view(tables.hhea), maxp = view(tables.maxp);
  const os = view(tables['OS/2']);
  const record = new DataView(memory.buffer);
  const codes = [], offsets = [0], metrics = [1000, 0];
  const glyphs = new Uint8Array(capacity);
  let size = 0, maxPoints = 0, contours = 0, left = 0, bottom = 0, right = 0, top = 0, rsb = 0;
  for (let i = 0; i < (points ? points.length : 65535); i++) {
    const cp = points ? points[i] : i;
    const ptr = glyph(cp);
    if (!ptr) continue;
    const length = record.getUint16(ptr), advance = record.getUint16(ptr + 2);
    codes.push(cp);
    offsets.push(size);
    if (!length) {
      metrics.push(advance, 0);
      continue;
    }
    const xmin = record.getInt16(ptr + 8), xmax = record.getInt16(ptr + 12);
    maxPoints = Math.max(maxPoints, record.getUint16(ptr + 4));
    contours = Math.max(contours, record.getUint16(ptr + 6));
    left = Math.min(left, xmin);
    bottom = Math.min(bottom, record.getInt16(ptr + 10));
    right = Math.max(right, xmax);
    top = Math.max(top, record.getInt16(ptr + 14));
    rsb = Math.min(rsb, advance - xmax);
    metrics.push(advance, xmin);
    glyphs.set(new Uint8Array(record.buffer, ptr + 6, length), size);
    size = (size + length + 3) & ~3;
  }
  if (expected && codes.length !== expected) throw Error('Incomplete font');
  offsets.push(size);
  tables.glyf = glyphs.subarray(0, size);
  function numbers(values, width) {
    const bytes = new Uint8Array(width * values.length);
    const data = view(bytes);
    values.forEach((v,i) => width === 4 ? data.setUint32(i*4,v) : data.setUint16(i*2,v));
    return bytes;
  }
  tables.loca = numbers(offsets, 4);
  tables.hmtx = numbers(metrics, 2);
  if (kern) {
    const pairs = kern(codes);
    const count = pairs.length / 3;
    if (count) {
      const power = Math.floor(Math.log2(count)), range = 6 * 2**power;
      tables.kern = numbers([0,1,0,14+count*6,1,count,range,power,6*count-range,...pairs],2);
    }
  }
  // Format 12 groups map each contiguous Unicode range to consecutive IDs.
  const groups = [];
  codes.forEach((cp, i) => {
    if (cp === codes[i-1] + 1) groups[groups.length-2] = cp;
    else groups.push(cp, cp, i+1);
  });
  tables.cmap = numbers([1, 0x3000a, 12, 12 << 16, 16 + groups.length*4, 0, groups.length/3, ...groups], 4);
  head.setUint32(8, 0);
  [left,bottom,right,top].forEach((n,i) => head.setInt16(36+i*2,n));
  head.setInt16(50, 1);
  const maxAdvance = Math.max(...metrics.filter((_,i) => !(i%2)));
  [maxAdvance,left,rsb,right].forEach((n,i) => hhea.setInt16(10+i*2,n));
  hhea.setUint16(34,codes.length+1);
  maxp.setUint16(4,codes.length+1);
  maxp.setUint16(6,maxPoints);
  maxp.setUint16(8,contours);
  os.setUint16(64,codes[0]);
  os.setUint16(66,codes.at(-1));
  os.setUint16(74,Math.max(940,top));
  os.setUint16(76,Math.max(250,-bottom));

  // sfnt directory and checksums, including four-byte padding.
  const tags = Object.keys(tables).sort();
  const header = numbers([1,0,tags.length,128,3,tags.length*16-128],2);
  let cursor = 12 + tags.length*16, adjustment;
  const output = new Uint8Array(cursor + tags.reduce((n,t) => n + ((tables[t].length+3)&~3),0));
  output.set(header);
  const dst = view(output);
  function sum(start, length) {
    let total = 0;
    for (let i=start; i<start+length; i+=4) total = (total+dst.getUint32(i))>>>0;
    return total;
  }
  tags.forEach((tag,i) => {
    const pos = 12 + 16*i, table = tables[tag];
    output.set(table,cursor);
    output.set(new TextEncoder().encode(tag),pos);
    dst.setUint32(pos+4,sum(cursor,table.length));
    dst.setUint32(pos+8,cursor);
    dst.setUint32(pos+12,table.length);
    if (tag === 'head') adjustment = cursor+8;
    cursor += (table.length+3)&~3;
  });
  dst.setUint32(adjustment,0xb1b0afba - sum(0,output.length));
  return output;
}

// The paper builder runs the same writer in Node.
if (typeof exports !== 'undefined') exports.reconstruct = reconstruct;

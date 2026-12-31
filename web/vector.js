// Keep native quadratic curves until the browser paints at its actual zoom.
function readPath(memory, ptr) {
  if (!ptr) return null;
  const [em, count] = new Int16Array(memory.buffer, ptr, 2);
  const data = new Int16Array(memory.buffer, ptr + 4, 3 * count);
  const mid = (a, b) => [(a[0]+b[0])/2, (a[1]+b[1])/2];
  let d = '', ring = [];
  for (let i = 0; i < data.length; i += 3) {
    const flags = data[i+2];
    ring.push([data[i], -data[i+1], flags & 1]);
    if (!(flags & 2)) continue;
    // TrueType implies an on-curve midpoint between adjacent controls.
    const start = ring[0][2] ? ring.shift() : ring.at(-1)[2] ? ring.pop() : mid(ring[0], ring.at(-1));
    d += 'M' + start[0] + ' ' + start[1];
    let control;
    for (const point of ring) {
      if (control) {
        const end = point[2] ? point : mid(control, point);
        d += 'Q' + control[0] + ' ' + control[1] + ' ' + end[0] + ' ' + end[1];
      } else if (point[2]) {
        d += 'L' + point[0] + ' ' + point[1];
      }
      control = point[2] ? null : point;
    }
    if (control) d += 'Q' + control[0] + ' ' + control[1] + ' ' + start[0] + ' ' + start[1];
    d += 'Z';
    ring = [];
  }
  return {d, em};
}

function placePath(svg, shape, px, x, y) {
  if (!shape) return;
  const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  path.setAttribute('d', shape.d);
  path.setAttribute('transform', 'translate('+x+' '+y+') scale('+px/shape.em+')');
  svg.append(path);
}

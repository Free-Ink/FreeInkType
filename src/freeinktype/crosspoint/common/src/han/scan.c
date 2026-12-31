#include "scan.h"

typedef struct {
  int x, y;
} Point;
typedef struct {
  Paint* paint;
  int start, lines, width, stride, overflow;
  int analytic;
} Band;

static int minimum(int a, int b) { return a < b ? a : b; }
static int maximum(int a, int b) { return a > b ? a : b; }

static int pixel(int v, int px) {
  int scaled = v * px * 64;
  return (scaled + (v < 0 ? -500 : 500)) / 1000;
}

static Point project(const VectorPath* p, int k, int px, int x, int y) {
  int w = p->x[k];
  return (Point){x + pixel((w - (w & 1)) / 2, px), y - pixel(p->y[k], px)};
}

static int midpoint(int a, int b) { return (a + b + 1) >> 1; }

static Point half(Point a, Point b) { return (Point){midpoint(a.x, b.x), midpoint(a.y, b.y)}; }

int scan_bounds(const VectorPath* p, int px, int dx, int dy, Region* box) {
  if (!box || !p || p->points > PEN_POINTS || p->strokes > PEN_PATHS || px < 1 || px > 256 || dx < -65536 ||
      dx > 65536 || dy < -65536 || dy > 65536)
    return 0;
  *box = (Region){0};
  if (!p->points) return p->strokes == 0;
  int l = 1000000, r = -1000000, t = l, b = r;
  int k = 0;
  for (int j = 0; j < p->strokes; ++j) {
    int kind = p->kind[j], n = kind < 2 ? 2 : kind - 1;
    if ((kind >= 2 && kind < 4) || k + n > p->points || !(p->x[k] & 1)) return 0;
    k += n;
  }
  if (k != p->points) return 0;
  // Scaling with a positive size preserves the extrema. Round only four coordinates.
  for (int i = 0; i < k; ++i) {
    l = minimum(l, p->x[i]);
    r = maximum(r, p->x[i]);
    t = minimum(t, -p->y[i]);
    b = maximum(b, -p->y[i]);
  }
  l = dx + pixel((l - (l & 1)) / 2, px);
  r = dx + pixel((r - (r & 1)) / 2, px);
  t = dy - pixel(-t, px);
  b = dy - pixel(-b, px);
  box->x = l >> 6;
  box->y = t >> 6;
  box->w = ((r + 63) >> 6) - box->x;
  box->h = ((b + 63) >> 6) - box->y;
  return 1;
}

// Keep isolated small contours such as the two dots of sheva on a mono display.
static void scan_dots(const VectorPath* p, int px, int dx, int dy, const Region* box, uint8_t* mask) {
  int k = 0;
  for (int j = 0; j < p->strokes; ++j) {
    int kind = p->kind[j], n = kind < 2 ? 2 : kind - 1;
    int l = 1000000, r = -1000000, t = l, b = r;
    for (int i = 0; i < n; ++i) {
      Point q = project(p, k++, px, dx, dy);
      l = minimum(l, q.x);
      r = maximum(r, q.x);
      t = minimum(t, q.y);
      b = maximum(b, q.y);
    }
    if (r - l > 96 || b - t > 96 || r <= l || b <= t) continue;
    int x = ((l + r) >> 7) - box->x, y = ((t + b) >> 7) - box->y;
    unsigned offset = (unsigned)y * box->w + x;
    mask[offset >> 2] |= (uint8_t)(2u << (6 - 2 * (offset & 3)));
  }
}

static inline int interpolate(int delta, int at, int length) {
  if (!at || !delta) return 0;
  if (at == length) return delta;
  const int round = delta<0 ? -(length>>1) : length>>1;
  if (length < 32768 && ((unsigned)delta+32767u) < 65535) return (delta*at + round)/length;
  return (int)(((int64_t)delta * at + round) / length);
}

static inline void accumulate_area(Band* b, uint16_t* p, int change) {
  int v=(int16_t)(*p) + change;
  if ((unsigned)(v + 32768) > 65535) b->overflow=1;
  *p = (uint16_t)v;
}

// Integral of a straight edge in one row. Store changes in area rather than all
// pixels to the right of each crossing. A full pixel has twice-area 2 * 64 * 64.
#if defined(__riscv)
__attribute__((optimize("O3")))
#endif
static void slice(Band* b, uint16_t* row, int x0, int x1, int h) {
  if (x0>x1) {
    int t=x1;x1=x0;x0=t;
  }
  const int first=x0>>6;
  if (first>=b->width) return;
  if (x0<0 || x1>b->width*64) {
    b->overflow=1;
    return;
  }
  int last=(x1-1)>>6;
  if (last<=first) {
    int share = h * ((x0 & 63) + x1 - first * 64);
    accumulate_area(b, row + first, h * 128 - share);
    if (first + 1 < b->width) accumulate_area(b, row + first + 1, share);
    return;
  }
  if (last == first+1) {
    const int distance = 64 - (x0 & 63);
    int h0 = interpolate(h,distance,x1-x0);
    int h1 = h-h0;
    if (h0) {
      accumulate_area(b,row+first,h0*distance);
      accumulate_area(b,row+last,h0*(128-distance));
    }
    if (h1) {
      int distance1 = x1 - last*64;
      accumulate_area(b,row+last,h1*(128-distance1));
      if (last+1 < b->width) accumulate_area(b,row+last+1,h1*distance1);
    }
    return;
  }
  int y = 0;
  for (int k = first; k <= last; ++k) {
    int x = minimum(x1, (k + 1) * 64);
    int dy = interpolate(h, x - x0, x1 - x0) - y;
    if (dy) {
      int share = dy * (maximum(x0 - k * 64, 0) + x - k * 64);
      accumulate_area(b, row + k, dy * 128 - share);
      if (k + 1 < b->width) accumulate_area(b, row + k + 1, share);
    }
    y += dy;
  }
}

// Common vertical edges have one fixed subpixel x across all their rows.
static inline void vertical(Band* band, int first, int end, int top, Point a, Point b, int sign) {
  if (a.x < 0) {
    band->overflow = 1;
    return;
  }
  int x = a.x >> 6;
  if (x >= band->width) return;
  int part = 2 * (a.x & 63);
  int y0 = maximum(a.y, first * 64);
  for (int i = first; i < end; ++i) {
    int y1 = minimum(b.y, (i + 1) * 64);
    int h = sign ? y0 - y1 : y1 - y0;
    uint16_t* cell = band->paint->grid.cross + (i - top) * band->width + x;
    accumulate_area(band, cell, h * (128 - part));
    if (x + 1 < band->width) accumulate_area(band, cell + 1, h * part);
    y0 = y1;
  }
}

static inline unsigned tone(int* area, uint16_t entry) {
  *area += (int16_t)entry;
  unsigned value = (unsigned)(*area < 0 ? -*area : *area);
  if (value >= 6827) return 3;
  return (value * 3 + 4096) >> 13;
}

// Work on full bytes within a row. Four pixel contributions share one store.
// The two ends can belong to partial bytes shared with the neighboring rows.
static inline void packed_row(const uint16_t* row, int width, uint8_t* mask, unsigned offset) {
  int area = 0;
  while (width && (offset & 3)) {
    mask[offset >> 2] |= (uint8_t)(tone(&area, *row++) << (6 - 2 * (offset & 3)));
    offset++;
    width--;
  }
  while (width >= 4) {
    unsigned a = tone(&area, row[0]);
    unsigned b = tone(&area, row[1]);
    unsigned c = tone(&area, row[2]);
    unsigned d = tone(&area, row[3]);
    mask[offset >> 2] = (uint8_t)((a << 6) | (b << 4) | (c << 2) | d);
    row += 4;
    width -= 4;
    offset += 4;
  }
  while (width--) {
    mask[offset >> 2] |= (uint8_t)(tone(&area, *row++) << (6 - 2 * (offset & 3)));
    offset++;
  }
}

static void area_edge(Band* band, Point a, Point b, int sign) {
  int top = band->start >> 3, first = maximum(a.y >> 6, top);
  int end = minimum((b.y + 63) >> 6, top + (band->lines >> 3));
  if (a.y == b.y || first >= end) return;
  if (a.x == b.x) {
    vertical(band, first, end, top, a, b, sign);
    return;
  }
  int y0 = maximum(a.y, first * 64);
  int dx = b.x - a.x, dy = b.y - a.y;
  int left = y0==a.y ? a.x : a.x + interpolate(dx, y0 - a.y, dy);
  for (int i = first; i < end; ++i) {
    int y1 = minimum(b.y, (i + 1) * 64);
    int right = y1==b.y ? b.x : a.x + interpolate(dx, y1 - a.y, dy);
    slice(band, band->paint->grid.cross + (i - top) * band->width, left, right, sign ? y0 - y1 : y1 - y0);
    y0 = y1;
    left = right;
  }
}

// Each crossing changes the winding number. Samples sit at the centers of eighth-pixel rows.
#if defined(__riscv)
__attribute__((optimize("O3")))
#endif
static void line(Band* band, Point a, Point b) {
  if (a.y==b.y) return;
  unsigned sign = 0;
  if (a.y > b.y) {
    Point tmp = a;
    a = b;
    b = tmp;
    sign = 1;
  }
  if (band->analytic) {
    area_edge(band, a, b, (int)sign);
    return;
  }
  int first = maximum((a.y + 3) >> 3, band->start), end = minimum((b.y + 3) >> 3, band->start + band->lines);
  int dx = b.x - a.x, dy = b.y - a.y;
  for (int i = first; i < end; ++i) {
    int row = i - band->start, n = band->paint->grid.count[row];
    if (n == band->stride) {
      band->overflow = 1;
      return;
    }
    int x = a.x;
    if (dx) {
      int rel = i * 8 + 4 - a.y;
      if (dy < 32768 && dx > -32768 && dx < 32768)
        x += (dx * rel + dy / 2 + (dx < 0 ? -dy : 0)) / dy;
      else
        x += (int)(((int64_t)dx * rel + (dx < 0 ? -dy / 2 : dy / 2)) / dy);
    }
    x = maximum(0, minimum(band->width * 64, x));
    uint16_t* base = band->paint->grid.cross + row * band->stride;
    band->paint->grid.count[row]++;
    uint16_t hit = (uint16_t)((x << 1) | sign);
    while (n && base[n - 1] > hit) {
      base[n] = base[n - 1];
      --n;
    }
    base[n] = hit;
  }
}

static int outside(const Band* band, int low, int high) {
  return high <= band->start * 8 + (band->analytic ? 0 : 4) || low >= (band->start + band->lines) * 8;
}

static void quad(Band* band, Point a, Point m, Point b, int depth) {
  if (outside(band, minimum(a.y, minimum(m.y, b.y)), maximum(a.y, maximum(m.y, b.y)))) return;
  int ddx = a.x + b.x - 2 * m.x, ddy = a.y + b.y - 2 * m.y;
  if (!depth || (ddx >= -4 && ddx <= 4 && ddy >= -4 && ddy <= 4)) {
    line(band, a, b);
    return;
  }
  Point left = half(a, m), right = half(m, b), center = half(left, right);
  quad(band, a, left, center, depth - 1);
  if (!band->overflow) quad(band, center, right, b, depth - 1);
}

static void crossings(Band* band, const VectorPath* p, int px, int dx, int dy) {
  int pos = 0;
  for (int j = 0; j < p->strokes && !band->overflow; ++j) {
    int kind = p->kind[j];
    Point a = project(p, pos++, px, dx, dy), first = a;
    if (kind < 2) {
      Point b = project(p, pos++, px, dx, dy);
      if (kind) {
        int x = a.x;
        a.x = b.x;
        b.x = x;
      }
      line(band, a, (Point){a.x, b.y});
      line(band, b, (Point){b.x, a.y});
      continue;
    }
    int stop = pos + kind - 2, pending = 0;
    Point m = {0, 0};
    for (int i = pos; i <= stop && !band->overflow; ++i) {
      Point b = i == stop ? first : project(p, i, px, dx, dy);
      if (i == stop || (p->x[i] & 1)) {
        if (pending)
          quad(band, a, m, b, 10);
        else
          line(band, a, b);
        pending = 0;
        a = b;
      } else {
        if (pending) {
          Point q = half(m, b);
          quad(band, a, m, q, 10);
          a = q;
        }
        m = b;
        pending = 1;
      }
    }
    pos = stop;
  }
}

static int blend(Band* band, uint8_t* mask, int pitch, int tile) {
  for (int j = 0; j < band->lines; ++j) {
    uint16_t *p = band->paint->grid.cross + j * band->stride, *ink = band->paint->grid.ink;
    int w = 0, prev = 0, row = band->start + j;
    if (!(row & 7))
      for (int x = 0; x < band->width; ++x) ink[x] = 0;
    for (int i = 0; i < band->paint->grid.count[j]; ++i) {
      int x = p[i] >> 1;
      if (w) {
        while (prev < x) {
          int last = minimum(x, (prev | 63) + 1);
          ink[prev >> 6] += (uint16_t)(last - prev);
          prev = last;
        }
      }
      w += (p[i] & 1) ? -1 : 1;
      prev = x;
    }
    if (w) return 0;
    if ((row & 7) == 7) {
      for (int x = 0; x < band->width; ++x) {
        unsigned offset = (unsigned)((row >> 3) * pitch + tile + x);
        unsigned alpha = (ink[x] * 255 + 256) >> 9;
        mask[offset >> 2] |= (uint8_t)(((alpha + 42) / 85) << (6 - 2 * (offset & 3)));
      }
    }
  }
  return 1;
}

static int render(const VectorPath* p, int px, int dx, int dy, uint8_t* mask, unsigned capacity, Region* box,
                  Paint* work) {
  if (!box->w || !box->h) return 1;
  unsigned bytes = (unsigned)box->w * (unsigned)box->h;
  bytes = (bytes + 3) / 4;
  if (!mask || bytes > capacity) return 0;
  __builtin_memset(mask,0,bytes);
  for (int tile = 0; tile < box->w; tile += TILE_WIDTH) {
    int height = box->h * SCAN_SAMPLES;
    Band band = {work, 0, SCAN_ROWS, minimum(TILE_WIDTH, box->w - tile), 0, 0, 0};
    while (band.start < height) {
      band.lines = minimum(band.lines, height - band.start);
      band.stride = SCAN_SLOTS / band.lines;
      band.overflow = 0;
      for (int k = 0; k < band.lines; ++k) work->grid.count[k] = 0;
      crossings(&band, p, px, dx - 64 * (box->x + tile), dy - 64 * box->y);
      if (band.overflow) {
        if (band.lines == 1) return 0;
        band.lines /= 2;
        continue;
      }
      if (!blend(&band, mask, box->w, tile)) return 0;
      band.start += band.lines;
    }
  }
  return 1;
}

static int analytic_region(const VectorPath* p, int px, int dx, int dy, uint8_t* mask, unsigned capacity, Region* box,
                           Paint* work) {
  if (!box->w || !box->h) return 1;
  if (box->w > SCAN_SLOTS) return render(p, px, dx, dy, mask, capacity, box, work);
  unsigned bytes = (unsigned)box->w * (unsigned)box->h;
  bytes = (bytes + 3) / 4;
  if (!mask || bytes > capacity) return 0;
  __builtin_memset(mask,0,bytes);
  int height = SCAN_SLOTS / box->w;
  Band band = {work, 0, 0, box->w, 0, 0, 1};
  for (int i = 0; i < box->h; i += height) {
    int n = minimum(height, box->h - i);
    band.start = i * 8;
    band.lines = n * 8;
    int cells = n * box->w;
    __builtin_memset(work->grid.cross,0,cells*sizeof(uint16_t));
    crossings(&band, p, px, dx - 64 * box->x, dy - 64 * box->y);
    if (band.overflow) return render(p, px, dx, dy, mask, capacity, box, work);
    int k = 0;
    unsigned offset = (unsigned)(i * box->w);
    for (int y = 0; y < n; ++y) {
      packed_row(work->grid.cross + k, box->w, mask, offset);
      offset += box->w;
      k += box->w;
    }
  }
  return 1;
}

int scan_ready(const VectorPath* p, int px, int dx, int dy, uint8_t* mask, unsigned capacity, Region* box, Paint* work,
               int mono_point) {
  if (!work || !analytic_region(p, px, dx, dy, mask, capacity, box, work)) return 0;
  if (!mono_point) return 1;
  scan_dots(p, px, dx, dy, box, mask);
  // A point that lies on a pixel boundary may fall entirely below half coverage.
  unsigned size = ((unsigned)box->w * box->h + 3u) / 4u;
  for (unsigned i = 0; i < size; ++i)
    if (mask[i] & 0xaa) return 1;
  for (unsigned i = 0; i < size; ++i) mask[i] |= (uint8_t)(mask[i] << 1);
  return 1;
}

// Construct explicit quadratic outlines from a shared, learned pen.
// One model evaluation per stroke. Size enters the existing scan converter.
#include "ribbon.h"

#include "channels.h"
#include "profiles.h"

_Static_assert(sizeof(((SNDrawing*)0)->scratch.pen.features) == SN_FEATURES, "feature count");
_Static_assert(sizeof(((SNDrawing*)0)->scratch.pen.ink) == SN_PRESSURES * sizeof(int), "pen channels");
typedef struct {
  int x, y;
} XY;
typedef SNPair Pair;
typedef SNRibbon Ribbon;

static inline XY xy(int x, int y) { return (XY){x, y}; }
static inline XY add(XY a, XY b) { return xy(a.x + b.x, a.y + b.y); }
static inline XY sub(XY a, XY b) { return xy(a.x - b.x, a.y - b.y); }
static inline XY mid(XY a, XY b) { return xy((a.x + b.x) >> 1, (a.y + b.y) >> 1); }
static inline XY normal(XY t) { return xy(t.y, -t.x); }
static inline XY scale(XY t, int r) { return xy((t.x * r + 256) >> 9, (t.y * r + 256) >> 9); }
static inline int em(int v) { return (v * 5 + 32) >> 6; }

static unsigned root(unsigned d) {
  unsigned x = 1u << ((32 - __builtin_clz(d) + 1) / 2);
  x = (x + d / x) / 2;
  x = (x + d / x) / 2;
  x = (x + d / x) / 2;
  return x;
}

static XY tangent(XY from, XY to) {
  int dx = to.x - from.x, dy = to.y - from.y;
  if (!dx) return xy(0, dy < 0 ? -512 : 512);
  if (!dy) return xy(dx < 0 ? -512 : 512, 0);
  unsigned mag = (unsigned)dx * dx + (unsigned)dy * dy;
  int n = (int)root(mag);
  return xy(512 * dx / n, 512 * dy / n);
}

static void step(Ribbon* r, XY p, XY offset, int on) {
  unsigned j = r->n++;
  r->l[j] = (Pair){em(p.x + offset.x), em(p.y + offset.y)};
  r->r[j] = (Pair){em(p.x - offset.x), em(p.y - offset.y)};
  r->on |= on << j;
}

static void knot(Ribbon* r, XY p, XY t, int w) { step(r, p, scale(normal(t), w), 1); }

static void curve(Ribbon* r, XY q, XY b, XY ta, XY tb, int wa, int wm, int wb) {
  XY t = tangent(xy(0, 0), add(ta, tb));
  XY a = scale(normal(ta), wa), last = scale(normal(tb), wb);
  XY center = scale(normal(t), 2 * wm);
  step(r, q, sub(center, mid(a, last)), 0);
  step(r, b, last, 1);
}

static void tick(Ribbon* r, XY start, XY end, XY incoming, int radius, int tip) {
  XY out = tangent(start, end);
  curve(r, start, end, incoming, out, radius, (2 * radius + tip) / 3, tip);
}

static int minimum(int a, int b) { return a < b ? a : b; }

static __attribute__((noinline)) void cubic(Ribbon* r, XY a, XY b, XY c, XY v, XY ta, XY tb, int w0, int w1, int w2) {
  // Preserve the original cubic midpoint and its tangent when splitting.
  XY s = mid(b, c), left = mid(mid(a, b), s), right = mid(s, mid(c, v)), center = mid(left, right);
  XY tm = tangent(left, right);
  XY q0 = mid(mid(a, mid(a, b)), left), q1 = mid(right, mid(mid(c, v), v));
  XY lt = mid(q0, mid(a, b)), rt = mid(q1, mid(c, v));
  curve(r, lt, center, ta, tm, w0, (w0 + w1) / 2, w1);
  curve(r, rt, v, tm, tb, w1, (w1 + w2) / 2, w2);
}

static __attribute__((noinline)) void contour(Ribbon* r, int kind, int tail, const int16_t* p, const int* ink,
                                              unsigned serif, unsigned strokes) {
  XY a = xy(p[0], p[1]), b = xy(p[2], p[3]), c = xy(p[4], p[5]), d = xy(p[6], p[7]);
  XY end = kind == 1 ? b : kind <= 4 ? c : d;
  XY ta = tangent(a, b);
  XY tb = kind == 1 ? ta : kind <= 4 ? tangent(b, c) : tangent(c, d);
  int w0 = ink[0], w1 = ink[1], w2 = ink[2];
  int hook = (tail % 100 == 4 && (kind == 1 || kind == 2 || kind == 6))                                  ? 4
             : ((kind == 3 && tail % 1000 == 5) || ((kind == 2 || kind == 4 || kind == 6) && tail == 5)) ? 5
                                                                                                         : 0;
  int corner = 10 * SN_SCALE;
  int offset = hook ? -minimum(corner, sn_extent(end.x - a.x, end.y - a.y) / 2) : ink[4];
  XY v = add(end, scale(tb, offset));
  a = sub(a, scale(ta, ink[3]));
  r->n = r->on = 0;
  knot(r, a, ta, w0);
  if (kind == 1) {
    if (ink[5] >= 75 && ta.x > 400 && sn_abs(ta.y) < 250 && tail % 100 == 0) {
      int reach = minimum((v.x - a.x) / 2, ink[5] + 2 * w1);
      XY n = normal(ta);
      XY step1 = sub(v, scale(ta, reach));
      XY step2 = sub(v, scale(ta, reach / 2));
      // Fit the corner into the same winding contour as the stem.
      knot(r, step1, ta, w1);
      knot(r, step2, ta, w1);
      XY triangle = add(step2, scale(n, w1 + ink[5]));
      r->l[r->n - 1] = (Pair){em(triangle.x), em(triangle.y)};
    }
    knot(r, v, tb, w2);
  } else if (kind == 2) {
    XY x = mid(a, b), y = mid(b, v), anchor = mid(x, y), tm = tangent(x, y);
    curve(r, x, anchor, ta, tm, w0, (w0 + 3 * w1) / 4, w1);
    curve(r, y, v, tm, tb, w1, (w2 + 3 * w1) / 4, w2);
  } else if (kind == 3 || kind == 4) {
    int one = sn_extent(b.x - a.x, b.y - a.y), two = sn_extent(v.x - b.x, v.y - b.y);
    int round = minimum(minimum(one, two) / 2, kind == 4 ? minimum(6 * corner, two / 2) : corner);
    XY left = sub(b, scale(ta, round)), right = add(b, scale(tb, round));
    knot(r, left, ta, w0);
    curve(r, b, right, ta, tb, w0, w1, w2);
    knot(r, v, tb, w2);
  } else if (kind == 6) {
    cubic(r, a, b, c, v, ta, tb, w0, w1, w2);
  } else {
    knot(r, b, ta, w1);
    XY x = mid(b, c), y = mid(c, v), anchor = mid(x, y), tm = tangent(x, y);
    curve(r, x, anchor, ta, tm, w1, w1, w1);
    curve(r, y, v, tm, tb, w1, (w2 + w1) / 2, w2);
  }
  if (hook) {
    int reach = 2 * corner;
    int rise = corner / 2;
    int taper = 80 - (int)serif;
    if (hook == 4 && kind == 1 && end.x > 35 * SN_SCALE && b.y > p[1] &&
        3 * sn_abs(b.x - p[0]) <= b.y - p[1]) {
      if (strokes < 13) {
        const int extend = (13 - (int)strokes) * (serif ? SN_SCALE : 2 * SN_SCALE);
        reach += minimum(end.x - 11 * SN_SCALE - reach, extend);
        rise += serif ? SN_SCALE : -SN_SCALE;
        if (serif) taper = 48;
      }
    }
    XY point = add(end, hook == 4 ? xy(-reach, -rise) : xy(corner / 2, -2 * corner));
    tick(r, end, point, tb, w2, minimum(w2, (taper * w1) >> 6));
  }
}

// A dot and the stem below a crossbar can look like one unbroken stem.
// Keep a narrow break when the drawing specifies two separate strokes.
static int split_stem(const SNModel* m, const SNDrawing* d, unsigned pos) {
  const int16_t* p = d->strokes[pos].xy;
  int bar = 0;
  for (unsigned j = pos; j > 0; --j) {
    const SNStroke* prior = &d->strokes[j - 1];
    const int16_t* ends = m->tags + 3 * prior->tag;
    if (ends[0] != 1) continue;
    const int16_t* q = prior->xy;
    int gap = p[1] - q[3];
    if (gap <= 0 || gap > 6 * SN_SCALE) continue;
    if (q[1] == q[3] && q[0] < p[0] && q[2] > p[0]) bar = q[3];
    if (bar && q[0] == p[0] && q[2] == p[0] && q[3] == bar && ends[1] == 0 && ends[2] == 32 && q[1] < q[3]) return gap;
  }
  return 0;
}

static int append(VectorPath* v, const Ribbon* r) {
  if (!r->n || r->n > 12 || v->strokes >= PEN_PATHS || v->points + 2 * r->n > PEN_POINTS) return 0;
  v->kind[v->strokes++] = (uint16_t)(1 + 2 * r->n);
  for (unsigned j = 0; j < 2 * r->n; ++j) {
    unsigned k = j < r->n ? j : 2 * r->n - 1 - j;
    Pair p = j < r->n ? r->l[k] : r->r[k];
    unsigned id = v->points++;
    v->x[id] = 2 * p.x + ((r->on >> k) & 1);
    v->y[id] = SN_BASELINE - p.y;
  }
  return 1;
}

static void reflect(VectorPath* v, const int16_t* p, int rotate) {
  int x0 = em(p[0]), x1 = em(p[2]), y0 = SN_BASELINE - em(p[1]), y1 = SN_BASELINE - em(p[3]);
  unsigned start = 0;
  for (unsigned j = 0; j < v->strokes; ++j) {
    unsigned n = v->kind[j] - 1;
    int inside = 1;
    for (unsigned k = start; k < start + n; ++k) {
      int x = v->x[k] >> 1, y = v->y[k];
      if (x < x0 || x > x1 || y > y0 || y < y1) {
        inside = 0;
        break;
      }
    }
    if (inside) {
      for (unsigned k = start; k < start + n; ++k) {
        v->x[k] = 2 * (x0 + x1 - (v->x[k] >> 1)) + (v->x[k] & 1);
        if (rotate) v->y[k] = y0 + y1 - v->y[k];
      }
      if (!rotate) {
        for (unsigned k = 0; k < n / 2; ++k) {
          unsigned l = start + k, h = start + n - k - 1;
          int16_t x = v->x[l], y = v->y[l];
          v->x[l] = v->x[h];
          v->y[l] = v->y[h];
          v->x[h] = x;
          v->y[h] = y;
        }
      }
    }
    start += n;
  }
}

// Dense characters need less added ink to keep their strokes separate.

static int position(int x, const int8_t* curve) {
  int u = sn_clip((x*512 + 62)/125,0,4095);
  const int8_t* p = curve + (u >> 8);
  return p[0]+(((p[1]-p[0])*(u&255)+128)>>8);
}

static int pressure_change(int count,int px,const int8_t* p) {
  int tight=sn_clip(29-px,0,12);
  int display=sn_clip(px-29,0,16);
  return p[0]+((p[1]*(count-12)+p[2]*tight+p[3]*display+4)>>3);
}


// X keeps half-unit precision. Y increases upwards from the baseline.
static void fit_axis(int16_t *a, unsigned count, const int8_t *curve, int vertical) {
  int first = vertical ? 21 : 22;
  int last = vertical ? 988 : 974;
  int lo = first, hi = last;
  for (unsigned i = 0; i < count; ++i) {
    int v = vertical ? SN_BASELINE - a[i] : a[i] >> 1;
    int offset = position(v, curve);
    a[i] += vertical ? -offset : 2 * offset;
    v += offset;
    if (v < lo) lo = v;
    if (v > hi) hi = v;
  }
  if (first == lo && last == hi) return;
  int k = ((16777216 / (hi - lo)) * (last - first) + 512) >> 10;
  for (unsigned i = 0; i < count; ++i) {
    int v = vertical ? SN_BASELINE - a[i] : a[i] >> 1;
    int target = first + (((v - lo) * k + 8192) >> 14);
    a[i] = vertical ? SN_BASELINE - target : target * 2 + (a[i] & 1);
  }
}

static void align_strokes(VectorPath *v, const int8_t *coeff) {
  fit_axis(v->x, v->points, coeff, 0);
  fit_axis(v->y, v->points, coeff + 17, 1);
}
static const int8_t scales[3][38]={
  {17,-11,-27,-20,-15,-11,-9,-8,-6,0,4,14,19,25,28,13,-17,10,-17,-29,-27,-21,-17,-14,-11,-8,-2,-1,5,10,15,21,15,-16,-24,0,14,0},
  {-9,-13,-22,-16,-11,-8,-8,-8,-6,-5,-1,4,6,15,13,34,15,12,-20,-23,-20,-17,-18,-15,-18,-15,-11,-10,-7,-3,2,16,14,-14,-48,-8,0,6},
  {17,-14,-30,-21,-14,-10,-7,-5,1,8,8,19,22,20,32,16,-16,6,-23,-33,-28,-23,-16,-14,-11,-5,-3,5,8,12,10,18,18,-14,-48,-8,8,-4},
};
static const int8_t* lens(SNStyle s) {
  if(s.mono)return NULL;
  return scales[s.serif ? 1 : s.bold ? 2 : 0];
}

static int weight_offset(SNStyle style, int strokes) {
  // Match bold kana while leaving more space between strokes in dense characters.
  if (style.mono) return style.bold ? sn_clip(375 - 14 * strokes, 88, 350) : 0;
  if (style.serif) return style.bold ? 105 : 78;
  const int pressure = style.bold ? 448 - 11 * strokes : 258 - 7 * strokes;
  const int small = sn_clip((30 - (int)style.px) * 2, 0, 26);
  return sn_clip(pressure - small, 36, 400);
}

int sn_outline(const SNModel* m, const void* pressure, size_t bytes, SNDrawing* d, SNStyle style, VectorPath* v) {
  if (!v) return 0;
  v->points = v->strokes = 0;
  if (!m || !pressure || bytes != sizeof(SNPens) || ((uintptr_t)pressure & 3) || !d || !d->count ||
      d->count > SN_STROKES || style.serif > 64 || style.bold > 64)
    return 0;
  const int8_t* curve = lens(style);
  int weightOffset = weight_offset(style, d->count);
  if(curve) weightOffset+=pressure_change(d->count,style.px,curve+34);
  const int maxInk = (style.mono ? !style.bold : style.serif) ? 610 : 768;
  for (unsigned j = 0; j < d->count; ++j) {
    SNStroke* s = d->strokes + j;
    if (s->tag >= m->tag_count) return 0;
    const int16_t* tag = m->tags + 3 * s->tag;
    int kind = tag[0] % 100;
    if (!kind) {
      reflect(v, s->xy, tag[1] == 99);
      continue;
    }
    int8_t* input = d->scratch.pen.features;
    int* ink = d->scratch.pen.ink;
    sn_features(input, style.serif, style.bold, kind, tag[1], tag[2], s->xy, d->count);
    sn_pressure((const SNPens*)pressure, input, ink);
    // Keep a horizontal or vertical stem visible even when it straddles two pixels.
    int floor = style.mono && style.px ? sn_clip((style.slant && style.local ? 6770 : 6640) / style.px, 64, 570) : 64;
    for (unsigned i = 0; i < 3; ++i) {
      ink[i] = sn_clip(ink[i] + weightOffset, floor, maxInk);
    }
    ink[3] = sn_clip(ink[3], 0, 1100);
    ink[4] = sn_clip(ink[4], 0, 1100);
    ink[5] = sn_clip(ink[5], 0, 900);
    if (style.px && kind == 1 && !tag[1] && !tag[2] && s->xy[0] == s->xy[2] && s->xy[3] - s->xy[1] > 45 * SN_SCALE) {
      int gap = split_stem(m, d, j);
      if (gap) {
        int need = minimum(1100, ink[0] + (style.mono ? 12288 : 8200) / style.px);
        ink[3] = minimum(0, gap - need);
      }
    }
    Ribbon* r = &d->scratch.pen.ribbon;
    contour(r, kind, tag[2], s->xy, ink, style.serif, d->count);
    if (!append(v, r)) return 0;
  }
  if (curve) align_strokes(v,curve);
  if (style.slant) {
    for (unsigned i = 0; i < v->points; ++i) v->x[i] += 2 * ((style.slant * (v->y[i] - 380)) >> 6);
  }
  return v->points != 0;
}

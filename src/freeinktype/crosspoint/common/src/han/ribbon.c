// Construct explicit quadratic outlines from a shared, learned pen.
// One model evaluation per stroke. Size enters the existing scan converter.
#include "ribbon.h"

#include "channels.h"
#include "profiles.h"
#include <string.h>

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

// Compact summaries of stroke geometry. The scalar is not an input to the pen adjustment.
enum { SUM_BINS=12, SUM_AXIS=40, SUMMARY=80 };

static void stroke_summary(const SNModel *m, const SNDrawing *d, int8_t *out) {
    int low[2]={12800,12800},high[2]={0,0};
    int total[2]={0,0},span[2]={0,0};
    memset(out,0,SUMMARY);
    int n=0;
    for(unsigned j=0;j<d->count;j++) {
        const SNStroke *p=&d->strokes[j];
        int kind=m->tags[3*p->tag]%100;
        if (!kind)continue;
        int last=2*(int)(sn_points(kind)-1);
        n+=1;
        for(int a=0;a<2;a++) {
            int x=p->xy[a],y=p->xy[last+a];
            int cross=sn_abs(p->xy[1-a]-p->xy[last+1-a]);
            int delta=sn_abs(x-y);
            if(x<low[a])low[a]=x;
            if(y<low[a])low[a]=y;
            if(x>high[a])high[a]=x;
            if(y>high[a])high[a]=y;
            total[a]+=x+y-12800;
            span[a]+=delta;
            int8_t *v=out+a*SUM_AXIS;
            int l=sn_clip((x*15)>>14,0,11);
            int r=sn_clip((y*15)>>14,0,11);
            v[l]=sn_clip(v[l]+7,0,127);
            v[r+12]=sn_clip(v[r+12]+7,0,127);
            int k=sn_clip(((x+y)*15)>>15,0,11);
            if(cross>delta) v[24+k]=sn_clip(v[24+k]+(cross>>7),0,127);
        }
    }
    for(int a=0;a<2;a++) {
        int8_t *v=out+a*SUM_AXIS;
        v[36]=sn_clip((low[a]-960)>>4,-127,127);
        v[37]=sn_clip((high[a]-11840)>>4,-127,127);
        v[38]=sn_clip(total[a]/(32*(n+1)),-127,127);
        v[39]=sn_clip((span[a]>>9)-64,-127,127);
    }
}


static const int8_t lw0[]={2,21,-2,92,14,-42,73,-41,73,52,-10,-127,-28,83,-38,15,42,19,41,36,86,-47,-25,12,31,35,-32,-8,-21,43,-8,5,-28,54,17,37,-56,-32,13,39,40,-3,-19,-49,-56,34,-31,-14,-11,8,49,-18,-8,8,5,26,-27,35,-27,-16,4,30,5,-46,-23,30,44,-12,50,42,41,-8,-21,16,13,62,15,-33,34,-21,-47,12,10,-27,40,33,31,1,-9,-16,23,38,4,-25,31,-10,-29,4,-19,-30,33,0,23,1,-38,-19,15,97,-30,-56,7,-6,-24,2,-37,-12,9,-29,9,3,-12,-40,-10,52,19,-77,-1,52,36,21,-4,-8,-20,-24,5,7,-30,-10,-16,2,33,-113,41,45,127,38,-91,-13,-42,-56,-6,34,26,-10,22,-82,-18,15,79,-27,99,127,48,42,-90,-8,-127,84,97,-62,24,41,-52,-30,-127,127,-127,127,67,-2,-95,19,-11,127,40,127,127,-49,-127,127,7,127,-9,127,-16,96,-127,-127,-51,1,10,-101,-96,127,5,82,-33,-33,-63,39,32,24,-38,-18,-19,75,-11,-83,-93,127,22,112,2,-60,49,-74,-52,12,-2,2,-26,-8,-80,-3,77,-127,41,-42,46,24,26,3,-12,-37,92,-5,15,0,18,-26,-42,-2,20,-20,56,76,3,40,-39,-36,48,-38,58,62,-29,43,6,-18,-33,-24,17,77,5,83,41,-32,36,42,48,21,-29,29,15,28,-41,-13,16,-64,-38,30,57,4,30,64,-32,-39,15,-14,13,-41,4,29,-6,-62,-79,-67,38,6,9,61,-24,-73,-1,-3,-10,-71,-18,-14,-43,-12,-15,-34,35,45,-13,31,-2,-36,62,23,16,-14,-4,4,24,-29,11,-19,27,46,-5,13,28,11,42,37,33,-10,-19,35,33,-26,8,-30,-4,4,54,-77,-5,72,8,20,34,-35,-27,-61,-17,-3,127,126,99,45,45,-58,42,49,-5,47,2,-65,-6,44,-23,104,95,-127,6,32,127,-15,-29,-12,-102,-86,-89,96,10,-21,77,-4,66,-5,-4,-22,44,25,16,-9,26,41,-1,-31,8,-7,32,40,41,0,-14,-13,1,25,60,-2,39,27,-18,42,-3,-23,21,55,31,23,16,0,-20,22,16,17,17,9,11,-12,13,-28,15,-20,12,19,42,-10,-5,46,-42,-17,18,-15,5,-20,48,-24,8,-32,-10,-14,-13,-4,-12,25,-6,-14,-3,-15,8,-6,20,-20,-11,4,-3,-10,-17,-1,0,14,15,1,-14,-2,13,8,0,-28,-8,39,22,9,20,2,1,29,16,13,0,6,30,0,28,-2,21,49,24,8,2,0,-12,25,20,17,16,-4,31,6,12,22,10,37,-2,20,12,-6,5,29,14,10,2,4,23,5,-13,24,-43,20,-22,43,25,-16,19,44,-13,4,-34,-4,1,-6,-55,40,-127,-4,23,25,18,-12,11,25,-13,16,5,18,-7,-25,-10,1,3,5,9,-13,-2,-127,4,24,-25,39,19,-7,38,-62,-4,37,14,-9,18,8,49,-3,9,-4,-79,40,-12,15,-39,11,-19,-78,-84,84,-11,-30,12,-14,-9,10,2,8,-17,11,-8,-9,7,42,-29,115,-32,-15,-5,17,-59,-29,-44,21,-11,-42,5,8,1,-65,-12,20,-80,77,-127,-31,-40,80,-71,127,-15,-127,-124,30,-17,44,16,-1,3,82,22,-41,32,-18,39,-2,-16,43,-63,-1,4,31,14,19,19,35,29,-56,75,-17,22,6,18,-15,-38,-13,-29,-13,-33,10,49,41,54,-5,8,-37,85,-24,41,9,-6,49,28,5,-28,-2,59,27,17,-10,-9,17,38,-44,27,15,45,0,-11,38,-5,-35,4,23,-24,24,-16,25,21,-21,-4,-4,-11,55,-34,15,-29,18,1,47,-23,48,15,39,-12,11,-44,12,5,-36,-40,0,5,-44,-42,15,-20,58,3,-30,-23,-11,20,24,60,-127,65,-23,8,36,-51,22,-19,80,2,-49,33,11,-43,43,64,-91,84,-48,9,-11,38,-18,32,70,82,73,27,19,-88,-21,54,-127,64,-127,3,88,-74,-127,127,15,70,-100,-127,127,127,74,127,-82,-127,-115,101,103,92,-127,127,66,104,-127,19,51,127,-78,127,-8,-127,-62,127,-127,-96,127,-127,77,127,127,-127,127,5,-4,-51,127,43,127,66,-107,-20,94,-127,37,18,-63,-127,127,-65,127,31,43,-85,-107,47,-26,13,22,-5,41,57,-35,-36,40,38,-47,46,-15,39,-49,66,-6,-41,10,21,68,45,-11,-17,-13,21,-23,56,-56,-7,-35,-1,26,-8,-10,9,32,21,-1,1,12,8,34,18,8,-5,-26,4,57,25,24,21,-5,15,-31,9,-8,-42,-26,19,-83,-23,-37,1,18,41,2,9,0,19,-13,88,35,-48,-8,14,20,-28,26,-4,-12,30,6,-25,-41,8,14,64,49,-33,8,-15,77,-39,29,14,5,6,50,-24,-56,-2,-24,-39,8,-30,-48,-35,15,-10,12,-18,-17,-20,92,-8,-53,-18,-21,-40,-9,17,-22,-34,11,-6,22,-26,-23,-28,71,24,-12,-43,24,49,-25,48,-30,-13,3,32,63,-55,20,-121,12,127,-10,68,-21,71,48,127,-63,35,24,-127,108,33,-50,118,-121,-31,-70,-63,94,-29,-104,-127,-127,-127,127,-127,81,127,-11,-15,-14,-16,2,-5,28,15,10,54,45,5,-4,72,46,6,10,10,-12,4,0,-15,13,27,-5,25,20,-8,-7,58,46,16,1,45,-21,15,-5,-8,47,37,11,18,-8,-11,2,26,32,21,-19,42,-16,21,-7,7,69,19,6,-2,-30,-6,-14,-7,19,11,-18,22,-27,-4,-7,2,58,14,-6,3,0,-8,8,-35,1,8,-41,3,-8,3,-21,6,18,-41,-24,12,9,-10,-6,1,-25,2,32,12,26,20,-17,11,1,-59,-25,4,-2,-17,-10,26,-32,5,19,28,19,20,-12,2,-3,-22,-11,12,-3,-17,3,48,4,24,29,6,0,22,-7,-5,-37,-13,-8,-12,23,-15,-23,36,-4,8,29,11,-24,3,-13,-6,-45,20,17,-23,17,-38,-5,28,55,21,-16,-20,14,23,-16,-16,-25,17,-23,8,-3,10,-10,-9,-23,-11,-4,58,-50,82,2,18,-73,38,-85,16,127,12,12,-37,-44,-62,-26,-19,-30,65,8,17,1,6,38,86,28,62,-19,-32,-5,24,44,-35,11,11,-5,50,-2,-13,-32,19,-13,36,-5,-48,-21,-18,30,-20,-61,-26,31,35,-65,-12,-17,-54,-18,14,-21,-38,-66,21,-94,-54,24,110,50,56,31,1,-25,-127,-37,-107,-20,-1,-13,70,32,85,-70,43,56,-75,13,-67,80,127,-52,122,21,22,-97,-66,-21,-52,6,65,34,15,-3,41,-127,-67,-5,-127,17,-4,79,123,-44};
static const int32_t lb0[]={632,-281,2615,1022,-981,326,-1311,-315,1351,-1699,384,-218,1239,1105,1196,-265};
static const int8_t lw1[]={-1,-14,-66,45,-74,67,-56,47,66,-68,61,39,8,-81,105,-5,40,-5,-81,-42,45,-12,69,79,-67,-100,34,-6,76,-33,-96,1,76,-67,58,43,-8,-2,78,50,115,63,-12,-35,-27,60,-29,-27,-65,16,125,31,-27,108,-127,95,-47,127,109,-11,-127,49,-107,32,-127,-34,-50,10,20,-5,-30,-45,-3,-127,34,27,-51,47,-127,127,-18,-69,71,18,116,36,-20,5,50,51,-43,60,101,-5,-29,2,-31,19,-36,-87,-33,-13,106,-49,48,-127,-25,95,-37,-35,-127,-25,-44,-49,100,-56,-27,-122,3,116,-57,-5,-56,-10,20,39,85,-58,-57,-34,-76,127,-31,-59,-4,-4,29,-51,37,21,44,127,-49,-15,-16,-55,32,-127,48,-33,-45,38,-127,56,-49,19,92,6,-31,31,127,-7,56,127,-108,127,-27,-8,-9,-127,-104,-76,-19,89,127,-30,95,12,33,14,-52,63,-7,4,-74,127,30,-106,10,-53,127,3,-14,25,81,-75,-107,65,32,-53,-29,41,101,16,57,-18,-4,71,-64,-39,-17,23,-15,-28,4,127,6,35,-43,-81,-40,-69,-127,127,113,-48,-35,-127,33,30,-68,3,-22,1,-72,63,-14,95,-127,-38,83,11,4,23,14,-71,-10,-7,-15,26,33,58,-22,-44,16,-29};
static const int32_t lb1[]={2332,-2184,125,-1013,3281,677,972,-144,2190,73,2076,-748,2346,2509,2201,-1};
static const int8_t lw2[]={-70,-90,-42,-64,-63,-14,69,-15,-19,-44,-63,-88,-108,-41,-10,-49,5,4,10,15,-4,20,14,-8,41,-18,9,23,-45,8,20,-17,77,16,-127,-101,51,38,-18,-19,73,74,39,46,28,-19,-67,-31,-38,33,39,-23,-20,-20,-67,-49,-39,-44,-102,-127,-127,-127,-125,-16,7,-6,-6,22,30,-26,-103,11,-9,-44,-127,-108,29,78,8,29,127,-68,-87,16,14,6,37,111,-37,-62,-48,-15,-2,-20,60,123,-127,-106,-30,109,54,-15,-127,24,-116,26,85,46,-39,-64,-31,39,71,-38,62,87,-53,-94,-43,-77,47,1,-21,17,34,-23,-59,-34,-34,38,-10,5,51,17,25,-60,-127,-127,8,112,111,44,-43,-58,-22,-102,-127,7,75,127,80,-63,-2,-18,-32,-26,30,39,13,-9,86,98,57,53,4,4,-30,-72,-66,16,36,-16,-45,27,69,63,-52,87,55,-60,-83,-34,66,93,20,48,19,37,22,-25,-14,66,-124,9,0,87,75,32,8,-40,127,47,20,-4,-22,10,87,127,43,4,-36,47,16,27,36,73,-17,37,42,-5,7,66,12,-127,-35,-127,-127,-119,-127,-107,-76,-33,-50,-26,7,23,63,95,99,35,24,119,-94,-48,-22,-32,-68,11,-1,31,37,-58,-84,-60,-64,-21};
static const int32_t lb2[]={924,-442,1607,-3911,686,2799,657,820,1307,1799,775,786,831,511,1239,390};

static SN_FOCUS("O3") void block(const int8_t* input, const int8_t* weights, const int32_t* bias, int8_t* output,
                  int n, int shift, int lower, int upper,int channels) {
  const int rounding=1<<(shift-1);
  for(int j=0;j<channels;j+=8) {
    int z0=bias[j+0]+rounding;
    int z1=bias[j+1]+rounding;
    int z2=bias[j+2]+rounding;
    int z3=bias[j+3]+rounding;
    int z4=bias[j+4]+rounding;
    int z5=bias[j+5]+rounding;
    int z6=bias[j+6]+rounding;
    int z7=bias[j+7]+rounding;
    for(int k=0;k<n;++k) {
      const int8_t* row=weights+j+channels*k;
      int x=input[k];
      if (!x) continue;
      z0+=row[0]*x;
      z1+=row[1]*x;
      z2+=row[2]*x;
      z3+=row[3]*x;
      z4+=row[4]*x;
      z5+=row[5]*x;
      z6+=row[6]*x;
      z7+=row[7]*x;
    }
    output[j+0]=sn_clip(z0>>shift,lower,upper);
    output[j+1]=sn_clip(z1>>shift,lower,upper);
    output[j+2]=sn_clip(z2>>shift,lower,upper);
    output[j+3]=sn_clip(z3>>shift,lower,upper);
    output[j+4]=sn_clip(z4>>shift,lower,upper);
    output[j+5]=sn_clip(z5>>shift,lower,upper);
    output[j+6]=sn_clip(z6>>shift,lower,upper);
    output[j+7]=sn_clip(z7>>shift,lower,upper);
  }
}

static void correction(const SNModel *m,const SNDrawing *d, int style,int8_t *out) {
  int8_t a[83],b[16];
  stroke_summary(m,d,a);
  for (int j=0; j<3; ++j) a[80+j]=j==style?64:0;
  block(a,lw0,lb0,b,83,8,0,127,16);
  block(b,lw1,lb1,a,16,8,0,127,16);
  block(a,lw2,lb2,out,16,9,-32,32,16);
}

static int residual(int x, const int8_t *v) {
  int u=sn_clip((x-50)*1792/900,0,1791);
  v+=u>>8;
  return v[0]+(((v[1]-v[0])*(u&255)+128)>>8);
}

// X keeps half-unit precision. Y increases upwards from the baseline.
static void fit_axis(int16_t *a, unsigned count, const int8_t *curve, const int8_t *local, int vertical) {
  int first = vertical ? 21 : 22;
  int last = vertical ? 988 : 974;
  int lo = first, hi = last;
  for (unsigned i = 0; i < count; ++i) {
    int v = vertical ? SN_BASELINE - a[i] : a[i] >> 1;
    int offset = position(v, curve);
    offset += residual(v + offset, local);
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

static void align_strokes(VectorPath *v, const int8_t *coeff, const int8_t *delta) {
  fit_axis(v->x, v->points, coeff, delta, 0);
  fit_axis(v->y, v->points, coeff + 17, delta + 8, 1);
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

static const int8_t oneW0[]={-127,-127,-127,-127,35,-16,49,112,17,-127,127,127,127,127,-127,-127,12,9,17,28,-18,14,108,34,101,64,31,-8,1,-34,119,1,-56,13,71,1,21,1,-34,-18,23,53,-17,-14,-4,-16,41,-40,127,-53,63,40,-34,43,-38,-11,11,-17,-56,46,55,16,-33,36,-21,-39,2,5,-26,-64,-8,-74,-11,-3,17,-32,-28,8,16,26,-32,-11,20,4,-127,6,-8,82,10,19,-23,-4,34,-62,-13,21,-22,89,9,15,-71,-65,13,-80,27,24,3,33,26,-17,26,-59,59,-94,25,52,-6,77,-72,-21,-20,-61,-30,-17,-31,-70,-34,13,12,-25,-4,19,-108,-61,14,66,37,29,8,27,18,-44,83,-76,76,-53,-4,-55,127,111,44,34,-13,2,34,24,39,-45,-63,-19,-21,102,-127,26,-3,-76,22,44,-24,90,-53,-58,-84,-11,21,-43,-2,-37,-81,0,127,-56,16,-51,-42,19,20,14,-23,-64,63,1,6,-127,-23,115,-25,127,-21,107,-63,-69,-52,27,13,-61,-115,-114,-121,127,-68,17,127,-120,36,-127,-49,38,56,-90,-8,1,31,-48,-63,-50,-70,-1,-89,-12,-127,-5,-2,7,-21,-41,25,30,30,4,-16,-57,-24,25,125,-33,-87,-97,-6,72,14,-112,31,5,-38,0,-12,127,-24,-18,-127,-29,-127,-127,-43,89,-8,25,-78,-53,-2,-17,-85,-127,-68,-35,127,-30,127,4,31,14,15,-43,20,2,83,-43,-3,-38,-45,-35,51,-14,121,39,31,-12,-5,-39,33,-17,76,-3,-55,-127,-77,1,127,-36,-56,-22,-11,58,-2,-44,15,-127,-2,-36,-43,-26,57,-19,27,34,-1,35,81,-127,28,-26,-96,50,-46,17,10,-89,80,10,38,80,5,-127,0,-71,-46,-47,-127,-68,18,-8,38,60,127,-1,-110,32,-30,-127,70,-49,-31,-109,0,-107,-93,-20,-33,61,-28,-12,-111,-47,22,-107,127,-75,-10,9,-75,15,14,-28,-127,-37,43,127,9,-34,110,-43,-111,-96,127,127,57,-113,127,3,-127,51,106,127,-11,15,127,-24,-127,-127,127,76,27,-16,90,58,-127,127,0,40,11,15,18,19,44,-110,51,-29,-89,-14,1,-73,-127,115,56,-127,-70,0,11,38,97,-105,47,41,-39,-36,-41,-9,-80,-127,127,39,-127,127,-127,-127,31,7,43,-62,-38,38,-127,-42,127,-40,9,-5,-111,46,-8,15,-4,-7,-41,-20,2,-3,-7,-55,22,-29,4,19,-12,-10,-26,20,17,-7,-20,16,9,5,-1,32,94,10,15,21,21,-26,-30,23,5,-20,-30,17,23,12,-25,45,-12,-61,-24,-20,7,16,17,-20,-16,12,13,-14,-7,-7,3,127,-84,-18,12,-23,-3,-127,32,57,-4,23,31,-13,-23,-12,30,-32};
static const int32_t oneB0[]={-2261,-544,-1614,173,512,-539,1762,-4575,-715,1113,-1038,-1947,-1141,-2627,367,-648};
static const int8_t oneW1[]={127,127,-40,-6,13,-10,22,-2,-102,7,120,89,110,14,-7,4,-24,-102,58,92,127,-16,-22,-9,24,-118,-19,-9,-14,42,127,7,-20,-7,-44,-52,-52,-37,-6,6,-4,-14,55,43,51,4,11,-2,8,-8,-22,-22,-21,96,8,1,-1,32,62,46,61,12,42,-3,-1,-62,37,45,36,18,-122,12,5,72,87,72,80,127,23,-9,-34,-38,84,111,119,-8,50,16,25,31,-127,-8,127,8,89,-12,-7,11,127,0,-127,14,25,-6,-20,58,-35,-58,-37,18,61,127,-16,36,39,36,38,-98,77,-2,6,-7,90,69,95,-1,3,3};
static const int32_t oneB1[]={253,135,-4128,-3351,-3900,19,-136,-34};

static const int8_t expertW0[]={-127,-18,61,-13,-20,-9,-62,-56,-29,10,-18,-12,4,-49,-47,-47,127,-54,54,41,13,67,2,8,4,2,-44,68,79,48,5,29,-14,-66,11,-25,-18,-44,-87,-60,-58,8,32,-17,-9,28,42,18,-28,-56,10,25,-127,27,-70,102,52,39,-30,14,36,-58,-8,28,-38,54,11,70,-103,1,-33,-64,88,35,-30,13,16,1,-27,-66,61,-127,21,69,-15,117,-77,-38,-27,-21,-19,-26,-37,-23,-50,16,-4,-11,-14,40,-67,-42,17,86,38,-23,-34,39,19,-107,99,-85,63,-45,-8,-38,127,127,59,14,-33,-41,28,30,38,-78,-86,-30,-21,66,-127,46,-5,-56,24,65,-46,101,-66,-61,-94,8,28,-50,-18,-45,-89,-7,127,-25,40,-63,23,-3,35,39,14,-67,118,-4,6,-127,-31,127,-25,127,-29,-10,-61,-69,7,34,57,-40,-115,-114,-121,127,-65,27,127,-127,31,-127,23,29,79,-90,-53,1,-40,-48,-100,-82,-70,32,-41,-8,-127,-9,45,7,7,-46,47,39,-8,-4,-16,-33,-24,-10,127,-100,-79,-127,-15,88,5,-112,39,29,-38,-6,-12,127,-24,-23,-127,-99,-127,-127,-45,69,-18,60,-113,-36,92,-22,-114,-127,-65,-23,127,-74,127,20,9,14,42,-56,25,-55,105,-43,-19,-38,-53,-18,41,-14,127,113,37,-12,-12,-44,25,47,85,-3,-17,-127,-82,-19,127,-22,-127,-25,51,47,8,-42,50,-127,23,-36,-43,-56,57,-79,1,-26,22,2,57,-127,34,-10,-91,109,0,10,10,-107,80,9,47,64,77,-127,1,-87,-73,-17,-127,-127,14,-8,22,74,127,-7,-127,71,47,-127,41,-59,-71,-127,65,-127,-127,-20,-33,-73,-28,-17,-127,-101,-107,-119,127,-69,34,-18,-65,127,-62,-28,-127,-37,43,127,-40,-17,127,13,-111,-101,127,127,39,-113,127,3,-127,51,106,127,-61,-81,127,32,-127,-127,127,68,14,-16,127,58,-127,127,0,-37,16,-53,32,-44,29,-115,96,-4,-90,-14,-5,-73,-127,48,48,-127,-95,-66,110,109,95,-105,-19,77,-82,-13,-61,-14,-80,-127,127,-73,-127,127,-127,-127,-40,7,21,-127,-127,127,-127,-42,127,-118,10,68,-127,65,-26,91,51,-6,-70,-5,1,-12,-93,-60,-2,-127,5,5,-18,-13,-13,25,9,-27,-32,30,39,-40,15,38,91,15,21,20,57,16,-24,34,-12,-14,-31,29,20,17,-35,39,-48,-127,-18,12,56,15,28,19,-20,27,10,9,8,22,-52,127,-118,-53,5,-15,-23,-127,45,39,-10,29,37,-33,-45,7,23,-38};
static const int32_t expertB0[]={-10822,-9238,-10012,-7202,1485,-2734,5235,3159,1342,-6628,7235,6559,7336,6106,-6832,-8973};
static const int8_t expertW1[]={127,127,-127,-127,-95,30,5,4,-127,-127,127,127,127,-40,-20,76,-16,-95,59,90,127,-9,-22,-17,127,-64,-36,4,-22,2,127,-8,-57,-86,-44,-61,-36,-127,-25,42,-3,-10,71,42,55,15,-14,43,21,-40,-19,-25,-41,109,25,18,-23,38,96,62,66,27,-7,-127,127,-71,21,23,37,5,-117,-45,127,101,127,117,92,127,-55,-2,-63,-43,80,127,127,-26,68,6,-38,25,-127,-17,127,-28,36,127,-70,36,127,-4,-127,-34,24,127,-61,31,-43,-38,-16,28,6,127,63,127,0,29,25,27,127,-4,1,0,82,62,88,8,-8,-2};
static const int32_t expertB1[]={-2,507,-4396,-2712,-4705,-800,-967,560};
static __attribute__((noinline)) void pen_motion(int8_t* f,const int16_t* p,int kind,int* ink,int* offset) {
    int8_t h[16],result[8];
    const int last=2*(sn_points(kind)-1);
    if(34>30)for(int i=0;i<4;i++) {
        int x=p[(i>>1)*last+(i&1)];
        f[30+i]=sn_clip((x-6400)>>6,-110,110);
        if(34>34) {
            f[34+i]=sn_clip((2200-x)>>5,0,78);
            f[38+i]=sn_clip((x-10600)>>5,0,78);
        }
    }
    if (f[0]) block(f+2,expertW0,expertB0,h,32,8,0,127,16);
    else block(f,oneW0,oneB0,h,34,8,0,127,16);
    block(h,f[0]?expertW1:oneW1,f[0]?expertB1:oneB1,result,16,8,-127,127,8);
    for(int j=0;j<2;j++) {
        int v=result[j]*8;
        offset[j]=sn_clip((v+8-(v<0))>>4,-18,18);
    }
    for(int j=0;j<3;j++) ink[j]=256+8*result[j+2];
    for(int j=3;j<6;j++) ink[j]=16*result[j+2];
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
  if(curve && !style.serif) weightOffset+=-9;
  if (curve && style.bold && !style.serif && style.px < 20)
    weightOffset -= (20-(int)style.px)*4;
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
    int8_t input[34];
    int offset[2]={0};
    int* ink = d->scratch.pen.ink;
    sn_features(input, style.serif, style.bold, kind, tag[1], tag[2], s->xy, d->count);
    if (curve) pen_motion(input,s->xy,kind,ink,offset);
    else sn_pressure((const SNPens*)pressure,input,ink);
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
    if (offset[0] || offset[1]) {
        for(unsigned a=0;a<r->n;a++){
            r->l[a].x+=offset[0];r->l[a].y+=offset[1];
            r->r[a].x+=offset[0];r->r[a].y+=offset[1];
        }
    }
    if (!append(v, r)) return 0;
  }
  if (curve) {
    int8_t delta[16];
    correction(m,d,style.serif?1:style.bold?2:0,delta);
    align_strokes(v,curve,delta);
  }
  if (style.slant) {
    for (unsigned i = 0; i < v->points; ++i) v->x[i] += 2 * ((style.slant * (v->y[i] - 380)) >> 6);
  }
  return v->points != 0;
}

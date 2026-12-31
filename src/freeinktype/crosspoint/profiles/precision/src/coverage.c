#include "coverage.h"

#include <FreeInkNeural.h>
#include <string.h>

#include "edge.h"
#include "projection.h"
#include "edge_table.h"

// Canonical Unicode decomposition. Interior Latin layers are offset by the selected family and style.
static unsigned marks(uint32_t key) {
  if (key < 0x120000u) return 0;
  unsigned cp = key & 0x3fff;
  if (cp < 192 || cp > 0x1ef9) return 0;
  unsigned lo = 0, hi = sizeof(normalize) / sizeof(normalize[0]);
  while (lo < hi) {
    unsigned m = (lo + hi) / 2;
    unsigned v = normalize[m] & 8191;
    if (cp < v)
      hi = m;
    else if (cp > v)
      lo = m + 1;
    else
      return normalize[m] >> 13;
  }
  return 0;
}

int field_base(const FieldModel* model, uint32_t input) {
  unsigned code = model->installed ? 0 : marks(input);
  if (code) {
    unsigned base = code & 127;
    unsigned top = (code >> 7) & 63;
    if (base == 'i' && signs[top][1] == 0) base = 0x131;
    input = (input & ~0x3fffu) + base;
  }
  return field_has(model, input) ? (int)input : -1;
}

static int round_div(int a, int b) { return (a + (a < 0 ? -b / 2 : b / 2)) / b; }
static int min_i(int a, int b) { return a < b ? a : b; }
static int max_i(int a, int b) { return a > b ? a : b; }
static int floor_div(int a, int b) { return a < 0 ? -((-a + b - 1) / b) : a / b; }
static int em(int x, int grid) { return round_div(x * 4096, grid); }


static __attribute__((noinline)) unsigned read_sign(Stream *s,unsigned bits) {
  return take(s,bits);
}

static int placed(const FieldModel* m, Composition* c, uint32_t input, unsigned letter) {
  Stream a={.model=m,.input=input};
  refill(&a);
  read_sign(&a, a.state >> 31 ? 10 : 1);
  unsigned n=1;
  if (read_sign(&a,1)) {
    n=2;
    if (read_sign(&a,1)) n=read_sign(&a,1)?3:0;
  }
  const Field* f=&c->parts[0];
  uint32_t bank=(input & ~0x3fffu)+0x3000u;
  if(n==3) {
    n=read_sign(&a,2);
    if(n==3) {
      if(field_generate(m,bank+read_sign(&a,6),&c->parts[0])!=1 || a.failed)return -1;
      c->origin[0][0]=em(f->x,4*f->grid);
      c->origin[0][1]=em(f->y,4*f->grid);
      return 1;
    }
    if(!n)return -1;
    c->origin[0][0]+=16*((int)read_sign(&a,6)-32);
  }
  int center=(f->advance*128+500)/1000;
  for(unsigned j=1;j<=n;j++) {
    unsigned s=read_sign(&a,1)?read_sign(&a,6):2*((letter>>(1+6*j))&63)+((letter&127)<96);
    Field *d=&c->parts[j];
    if(s>=64 || field_generate(m,bank+s,d)!=1)return -1;
    d->grid=43;
    int x=d->x-3*d->w+center;
    int y=d->y-2*d->h-92;
    int horizontal=1;
    if(!read_sign(&a,1)) horizontal=read_sign(&a,1);
    else if(!read_sign(&a,1)) y+=(int)read_sign(&a,3)-4;
    else if(!read_sign(&a,1)) y+=(int)read_sign(&a,5)+16;
    else y=(int)read_sign(&a,9)-384;
    if(horizontal) {
      if(!read_sign(&a,1)) x+=(int)read_sign(&a,3)-4;
      else if(!read_sign(&a,1)) x+=(int)read_sign(&a,5)-16;
      else x=(int)read_sign(&a,9)-128;
    }
    c->origin[j][0]=16*x;
    c->origin[j][1]=16*y;
    ++c->count;
  }
  return a.failed?-1:(int)n;
}

int field_layout(const FieldModel* m, uint32_t input, Composition* c, int px, unsigned flags, Region* box) {
  const int base = field_base(m, input);
  if (base < 0 || px < 1 || px > 255 || field_generate(m, base, &c->parts[0]) != 1) return 0;
  const Field* f = &c->parts[0];
  const int g = !m->installed && f->group != 2 ? 4 * f->grid : f->grid;
  const int letter = m->installed ? 0 : marks(input);
  c->origin[0][0] = em(f->x, g);
  c->origin[0][1] = em(f->y, g);
  c->count = 1;
  unsigned upper = (letter & 127) < 96;
  const int learned=letter?placed(m,c,input,letter):0;
  if(learned<0)return 0;
  if (!learned)
  for (unsigned pending = letter >> 7; pending; pending >>= 6) {
    unsigned token = pending & 63;
    unsigned mark = 0x300 + signs[token][0];
    unsigned k = signs[token][1];
    unsigned j = c->count++;
    Field* d = &c->parts[j];
    if (field_generate(m, mark, d) != 1) return 0;
    const unsigned kind = k == 1 ? 0 : k == 3 ? 3 : k == 5 ? 4 : 1 + upper;
    const unsigned place = k == 1 ? 1 : (k == 3 || k == 2) ? 2 : 0;
    const int8_t* a = anchors[2 * token + upper];
    const int8_t* b = anchors[STYLE_WEIGHTS + 5 * ((input - 0x120000u) >> 14) + kind];
    const int8_t* l = anchors[LETTER_WEIGHTS + (letter & 127) - 65 + 58 * place];
    int x = round_div(f->advance * 2048, 1000) + 1024 * (place == 2) + 8 * (a[0] + b[0] + l[0]);
    int y = k == 1 ? 512 : k == 3 ? -2688 : -2688 - 704 * (int)upper + 448 * (k == 2) - 576 * (k == 5);
    y += 8 * (a[1] + b[1] + l[1]);
    d->grid = max_i(10, min_i(44, a[2] + b[2] + l[2]));
    c->origin[j][0] = x - em(d->w, 2 * d->grid);
    c->origin[j][1] = y - em(d->h, 2 * d->grid);
  }
  int x0 = 4096, y0 = 4096, x1 = -4096, y1 = -4096;
  for (unsigned i = 0; i < c->count; i++) {
    const Field* d = &c->parts[i];
    if ((d->w + 2) * (d->h + 2) > 1024) return 0;
    const int u = c->origin[i][0], v = c->origin[i][1];
    x0 = min_i(x0, u - em(1, d->grid));
    y0 = min_i(y0, v - em(1, d->grid));
    x1 = max_i(x1, u + em(d->w + 1, d->grid));
    y1 = max_i(y1, v + em(d->h + 1, d->grid));
  }
  if (flags & FIN_ITALIC) {
    const int tilt = f->group == 2 ? 11 : 12;
    const int center = f->group == 2 ? 1556 : 0;
    x0 -= max_i(0, (y1 + center) * tilt / 64);
    x1 += max_i(0, (-y0 - center) * tilt / 64);
  }
  if (flags & FIN_BOLD) x1 += 96;
  int left = floor_div(x0 * px, 4096), top = floor_div(y0 * px, 4096);
  *box = (Region){left, top, ((x1 * px + 4095) >> 12) - left, ((y1 * px + 4095) >> 12) - top};
  return box->w > 0 && box->h > 0;
}

// The compiled convolution gives four 4-bit coverages per 3 x 3 neighborhood.
#if defined(__riscv) && defined(__GNUC__) && !defined(__clang__)
#define COVERAGE_FAST __attribute__((optimize("O3")))
#else
#define COVERAGE_FAST
#endif

static COVERAGE_FAST void expand(const Field* f, uint8_t* out) {
  unsigned style = 0;
  if (f->group == 3) {
    if (f->scalar >= 0x120000u + 20 * 16384u) style = 512;
    if (f->scalar & 0x4000u) style |= 1024;
  }
  const uint16_t* table = edge_table + style;
  int stride = 2 * (f->w + 2);
  for (int j = 0; j < f->w + 2; j += 20) {
    int n = min_i(20, f->w + 2 - j);
    unsigned above=0, here=0;
    for (int y=-1; y<=f->h; ++y) {
      unsigned a=above, b=here, c=window(f, y+1, j-2);
      above=b;
      here=c;
      uint8_t* at=out+2*((y+1)*stride+j);
      for (int u=0;u<n;++u) {
        const unsigned v = table[(a & 7) | ((b & 7) << 3) | ((c & 7) << 6)];
        uint16_t q = ((v & 15u) | ((v & 0xf0u) << 4)) * 17u;
        uint16_t r = (((v >> 8) & 15u) | ((v >> 4) & 0xf00u)) * 17u;
        __builtin_memcpy(__builtin_assume_aligned(at, 2), &q, 2);
        __builtin_memcpy(__builtin_assume_aligned(at + stride, 2), &r, 2);
        at+=2;
        a>>=1;
        b>>=1;
        c>>=1;
      }
    }
  }
}

// Unsigned prefix differences integrate clipped horizontal strips. A single
// footprint fits in 32 bits even if the running total wraps.
static inline uint32_t area(const uint32_t* prefix, int at, int width) {
  if (at <= 0) return 0;
  unsigned i = (unsigned)at >> 8;
  if (i >= (unsigned)width) return prefix[width] << 8;
  return (prefix[i] << 8) + (prefix[i + 1] - prefix[i]) * (at & 255);
}
static inline void add_pixel(uint8_t* out, unsigned index, unsigned bits) {
  unsigned shift = 6 - 2 * (index & 3);
  unsigned old = (out[index >> 2] >> shift) & 3;
  if (bits > old) out[index >> 2] += (bits - old) << shift;
}
static COVERAGE_FAST void line_integrals(uint32_t* p, const uint8_t* tiles, int w, int h, int v, int step,
                                         unsigned bold) {
  int lo = max_i(v, 0);
  int hi = min_i(v + step, h * 256);
  p[0] = 0;
  const uint8_t* row = tiles + (lo >> 8) * w;
  unsigned a = min_i(hi - lo, 256 - (lo & 255));
  if (!bold) {
    const int tail = hi - lo - (int)a;
    uint32_t sum = 0;
    if (tail == 0) {
      for (int x = 0; x < w; ++x) {
        sum += a * row[x];
        p[x + 1] = sum;
      }
      return;
    } else if (tail <= 256) {
      for (int x = 0; x < w; ++x) {
        sum += a * row[x] + (unsigned)tail * row[w + x];
        p[x + 1] = sum;
      }
      return;
    } else if (tail <= 512) {
      for (int x = 0; x < w; ++x) {
        sum += a * row[x] + (row[w + x]<<8) + (unsigned)(tail-256) * row[2*w + x];
        p[x + 1] = sum;
      }
      return;
    } else if (tail <= 768) {
      for (int x = 0; x < w; ++x) {
        sum += a * row[x] + ((row[w+x]+row[2*w+x])<<8) + (unsigned)(tail-512) * row[3*w + x];
        p[x + 1] = sum;
      }
      return;
    }
  }
  for (int x = 0; x < w; x++) p[x + 1] = a * row[x];
  for (int y = lo + a; y < hi; y += 256) {
    row += w;
    unsigned weight = min_i(256, hi - y);
    for (int x = 0; x < w; x++) p[x + 1] += weight * row[x];
  }
  if (bold) {
    for (int x = w; x > 1; x--) p[x] = min_i(255 * step, p[x] + ((p[x - 1] * bold) >> 8));
  }
  for (int x = 1; x <= w; x++) p[x] += p[x - 1];
}
COVERAGE_FAST int field_render(const Composition* c, const Region* box, int px, unsigned flags, uint8_t* out,
                               size_t capacity, EdgeWorkspace* workspace) {
  unsigned bytes = (box->w * box->h + 3) / 4;
  if (!bytes || bytes > capacity || !out || !workspace) return -1;
  memset(out, 0, bytes);
  for (unsigned q = 0; q < c->count; q++) {
    bool ink = false;
    unsigned best = 0, highest = 0;
    const Field* f = &c->parts[q];
    const int h = 2 * (f->h + 2), w = 2 * (f->w + 2);
    const int scale = 512 * f->grid;
    const int step = round_div(scale, px);
    const int ox = round_div(c->origin[q][0] * scale, 4096) - 512;
    const int oy = round_div(c->origin[q][1] * scale, 4096) - 512;
    const bool regional = f->group == 2 && !(flags & FIN_MONO);
    const bool serif = (flags & FIELD_SERIF) != 0;
    const int stroke = regional ? (serif ? 90 : 214) : min_i(192, scale / 50);
    const int bold = (flags & FIN_BOLD) ? stroke : 0;
    if (step > 2048 || w > 96) return -1;
    expand(f, workspace->tiles);
    uint32_t* p = workspace->prefix;
    const unsigned denom = 255u * step * step;
    // Balance regional shapes with the stroke pen. Keep the menu threshold unchanged.
    const unsigned shape = regional ? (serif ? 36u : 4u) : 0;
    const unsigned bias = shape * step * step;
    const unsigned t1 = flags & FIN_MONO ? 119u * step * step : (denom - denom / 2 + 2) / 3 + bias;
    const unsigned t2 = flags & FIN_MONO ? t1 : (2 * denom - denom / 2 + 2) / 3 + bias;
    const unsigned t3 = flags & FIN_MONO ? t1 : (3 * denom - denom / 2 + 2) / 3 + bias;
    const bool lean = (flags & FIN_ITALIC) && f->group == 2;
    const int tilt = lean ? 11 : 12;
    const int xbase = round_div(box->x * scale, px) - ox + (lean ? (scale * 535) >> 13 : 0);
    for (int y = 0; y < box->h; ++y) {
      int v = round_div((y + box->y) * scale, px) - oy;
      if (v + step <= 0 || v >= 256 * h) continue;
      int slant = flags & FIN_ITALIC ? ((2 * (y + box->y) + 1) * tilt * step) / 128 : 0;
      line_integrals(p, workspace->tiles, w, h, v, step, bold);
      int u = xbase + slant;
      uint32_t a = area(p, u, w);
      for (int x = 0; x < box->w; ++x) {
        u += step;
        unsigned end = area(p, u, w);
        unsigned level = end - a;
        a = end;
        if (!level) continue;
        const unsigned i = y * box->w + x;
        if (level > highest) {
          highest = level;
          best = i;
        }
        unsigned bits = (level >= t1) + (level >= t2) + (level >= t3);
        if (bits) {
          add_pixel(out, i, bits);
          ink = true;
        }
      }
    }
    if (!ink && highest) add_pixel(out, best, 3);
  }
  return (int)bytes;
}

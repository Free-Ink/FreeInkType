#include "gpos_shaper.h"

#include <string.h>

#include "FreeInkNeural.h"

enum { GPOS_HEADER_BYTES = 20 };

static uint16_t rd_u16(const uint8_t* p) { return (uint16_t)((unsigned)p[0] | ((unsigned)p[1] << 8)); }

static int16_t rd_i16(const uint8_t* p) {
  unsigned v = rd_u16(p);
  return (int16_t)((int)(v ^ 32768u) - 32768);
}

static uint32_t rd_u32(const uint8_t* p) {
  return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

int gpos_open(GposTable* g, const uint8_t* blob, size_t length) {
  if (!g || !blob || length < GPOS_HEADER_BYTES) return 0;
  if (memcmp(blob, "GPOS", 4) != 0 || blob[4] != 2) return 0;
  uint8_t kstep = blob[5];
  uint8_t astep = blob[6];
  uint8_t nfonts = blob[7];
  uint16_t ncls = rd_u16(blob + 8);
  uint16_t ncpairs = rd_u16(blob + 10);
  uint16_t nepairs = rd_u16(blob + 12);
  uint16_t nanchors = rd_u16(blob + 14);
  uint32_t total = rd_u32(blob + 16);
  if (!kstep || !astep || !nfonts || total != length) return 0;

  size_t off = GPOS_HEADER_BYTES;
  size_t cmap_bytes = (size_t)ncls * 4u;
  size_t fcls_bytes = (size_t)nfonts * 4u;
  size_t cp_bytes = (size_t)ncpairs * 3u;
  size_t ep_bytes = (size_t)nepairs * 6u;
  size_t an_bytes = (size_t)nanchors * 8u;
  if (length - off != cmap_bytes + fcls_bytes + cp_bytes + ep_bytes + an_bytes) return 0;

  const uint8_t* cmap = blob + off;
  off += cmap_bytes;
  const uint8_t* fcls = blob + off;
  off += fcls_bytes;
  const uint8_t* cpairs = blob + off;
  off += cp_bytes;
  const uint8_t* epairs = blob + off;
  off += ep_bytes;
  const uint8_t* anc = blob + off;

  for (unsigned f = 0; f < nfonts; ++f) {
    uint16_t st = rd_u16(fcls + 4u * f);
    uint16_t cnt = rd_u16(fcls + 4u * f + 2u);
    if ((uint32_t)st + cnt > ncpairs) return 0;
  }

  g->blob = blob;
  g->length = length;
  g->kern_step = kstep;
  g->anchor_step = astep;
  g->num_fonts = nfonts;
  g->num_classes = ncls;
  g->num_cls_pairs = ncpairs;
  g->num_exact_pairs = nepairs;
  g->num_anchors = nanchors;
  g->class_map = cmap;
  g->font_cls = fcls;
  g->cls_pairs = cpairs;
  g->exact_pairs = epairs;
  g->anchors = anc;
  return 1;
}

static int lookup_class(const GposTable* g, uint32_t cp, int right) {
  if (!g->num_classes || cp > 0xFFFFu) return 0;
  unsigned lo = 0, hi = g->num_classes;
  while (lo < hi) {
    unsigned mid = (lo + hi) >> 1;
    const uint8_t* e = g->class_map + (size_t)mid * 4u;
    uint16_t key = rd_u16(e);
    if (key < cp)
      lo = mid + 1;
    else if (key > cp)
      hi = mid;
    else
      return e[right ? 3 : 2];
  }
  return 0;
}

int gpos_kern(const GposTable* g, uint8_t font_id, uint32_t left_cp, uint32_t right_cp) {
  if (!g || left_cp > 0xFFFFu || right_cp > 0xFFFFu) return 0;

  /* 1. Exact BMP pair table (Hebrew / Kana / high-precision exceptions). */
  if (g->num_exact_pairs) {
    uint32_t target = (left_cp << 16) | right_cp;
    unsigned lo = 0, hi = g->num_exact_pairs;
    while (lo < hi) {
      unsigned mid = (lo + hi) >> 1;
      const uint8_t* e = g->exact_pairs + (size_t)mid * 6u;
      uint32_t key = ((uint32_t)rd_u16(e) << 16) | rd_u16(e + 2);
      if (key < target)
        lo = mid + 1;
      else if (key > target)
        hi = mid;
      else
        return (int)rd_i16(e + 4);
    }
  }

  /* 2. Per-font class-based kerning table. */
  if (font_id >= g->num_fonts) return 0;
  uint16_t st = rd_u16(g->font_cls + 4u * font_id);
  uint16_t cnt = rd_u16(g->font_cls + 4u * font_id + 2u);
  if (!cnt) return 0;
  int lc = lookup_class(g, left_cp, 0);
  int rc = lookup_class(g, right_cp, 1);
  if (!lc || !rc) return 0;

  uint16_t target = (uint16_t)((lc << 8) | rc);
  unsigned lo = 0, hi = cnt;
  while (lo < hi) {
    unsigned mid = (lo + hi) >> 1;
    const uint8_t* e = g->cls_pairs + (size_t)(st + mid) * 3u;
    uint16_t key = (uint16_t)(((unsigned)e[0] << 8) | e[1]);
    if (key < target)
      lo = mid + 1;
    else if (key > target)
      hi = mid;
    else
      return (int)(int8_t)e[2] * (int)g->kern_step;
  }
  return 0;
}

static const uint8_t* find_anchor(const GposTable* g, uint32_t cp) {
  if (!g || !g->num_anchors || cp > 0xFFFFu) return NULL;
  unsigned lo = 0, hi = g->num_anchors;
  while (lo < hi) {
    unsigned mid = (lo + hi) >> 1;
    const uint8_t* e = g->anchors + (size_t)mid * 8u;
    uint16_t key = rd_u16(e);
    if (key < cp)
      lo = mid + 1;
    else if (key > cp)
      hi = mid;
    else
      return e;
  }
  return NULL;
}

int gpos_mark_offset(const GposTable* g, uint32_t base_cp, uint32_t mark_cp, int* dx_em, int* dy_em) {
  if (!g || !dx_em || !dy_em) return 0;
  const uint8_t* b = find_anchor(g, base_cp);
  const uint8_t* m = find_anchor(g, mark_cp);
  if (!b || !m || !(m[6] & GPOS_ANCHOR_IS_MARK)) return 0;
  int step = g->anchor_step;
  int is_bot = (m[6] & GPOS_ANCHOR_BOTTOM) != 0;
  int bx = (int)(int8_t)(is_bot ? b[4] : b[2]) * step;
  int by = (int)(int8_t)(is_bot ? b[5] : b[3]) * step;
  int mx = (int)(int8_t)m[2] * step;
  int my = (int)(int8_t)m[3] * step;
  *dx_em = bx - mx;
  *dy_em = by - my;
  return 1;
}

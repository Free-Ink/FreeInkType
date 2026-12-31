#include "channels.h"

// Iterative depth-first traversal. An inline subdecision borrows its containing
// stream. A shared movement starts another forward pass through the same net.

static int stretched(int p, int src, int dest, int lo, int hi) {
  int a = (src + 100) * SN_SCALE, b = (dest + 100) * SN_SCALE;
  int x0 = p < a ? lo : a, x1 = p < a ? a : hi;
  int y0 = p < a ? lo : b, y1 = p < a ? b : hi;
  if (x1 == x0) return p;
  int64_t num = (int64_t)(p - x0) * (y1 - y0) + (int64_t)y0 * (x1 - x0);
  int64_t den = (int64_t)(x1 - x0) * SN_SCALE;
  if (den < 0) {
    num = -num;
    den = -den;
  }
  int whole = (int)(num < 0 ? -((-num + den - 1) / den) : num / den);
  if (whole > 511 || whole < -511) return p;
  return whole * SN_SCALE;
}

static SN_FOCUS("O2") int place(const SNModel* m, const int16_t* v, SNDrawing* d, unsigned first) {
  int l[2] = {200 * SN_SCALE, 200 * SN_SCALE}, h[2] = {0, 0};
  int adjust = v[1] || v[2];
  if (adjust) {
    for (unsigned i = first; i < d->count; ++i) {
      const SNStroke* s = d->strokes + i;
      int kind = m->tags[3 * s->tag];
      if (!kind) continue;
      for (unsigned j = 0; j < 2 * sn_points(kind); ++j) {
        int a = j & 1, p = s->xy[j];
        if (p < l[a]) l[a] = p;
        if (p > h[a]) h[a] = p;
      }
    }
  }
  int diff[2] = {v[5] - v[3], v[6] - v[4]};
  for (unsigned i = first; i < d->count; ++i) {
    SNStroke* s = d->strokes + i;
    unsigned n = sn_points(m->tags[3 * s->tag]) * 2;
    for (unsigned j = 0; j < n; ++j) {
      int a = j & 1, p = s->xy[j];
      if (adjust) p = stretched(p, v[8 + a], v[1 + a], l[a], h[a]);
      int delta = p * diff[a];
      p = v[3 + a] * SN_SCALE + (delta + (delta < 0 ? -100 : 100)) / 200;
      if (p < INT16_MIN || p > INT16_MAX) return 0;
      s->xy[j] = p;
    }
  }
  return 1;
}

static int infer_key(const SNModel* m, uint32_t cp, SNDrawing* d) {
  if (!d) return 0;
  d->count = d->words = d->nodes = d->depth = 0;
  SNFrame* stack = d->scratch.frames;
  unsigned depth = 0;
  SNFrame* f = stack;
  sn_start(&f->own, m, cp);
  f->stream = &f->own;
  for (;;) {
    d->depth = d->depth > depth ? d->depth : (uint16_t)(depth + 1);
    f->first = d->count;
    f->index = 0;
    f->last = (SNOp){0};
    f->count = sn_length(f->stream, f->stream != &f->own);
    for (;;) {
      if (f->stream->failed) return 0;
      if (f->index == f->count) {
        if (f->stream == &f->own) d->words += f->own.step;
        if (!depth) return d->count != 0;
        --depth;
        unsigned first = f->first;
        --f;
        int16_t pos[11];
        for (int i = 0; i < 11; ++i) pos[i] = f->last.v[i];
        // The four bounds share one refinement, consumed after the child.
        unsigned rem = f->stream->precise ? sn_tail(f->stream, 10) : 312;
        if (rem >= 625 || f->stream->failed) return 0;
        for (int i = 0; i < 4; ++i) {
          int ref = i < 2 ? 0 : 200;
          if ((unsigned)pos[7] < sizeof(placement) / sizeof(placement[0])) pos[3 + i] += placement[pos[7]][i];
          pos[3 + i] = ref + (pos[3 + i] - ref) * 4 + (int)(rem % 5) - 2;
          rem /= 5;
        }
        if (!pos[1] && !pos[2] && !pos[3] && !pos[4] && pos[5] == 200 && pos[6] == 200) continue;
        if (!place(m, pos, d, first)) return 0;
        continue;
      }
      if (++d->nodes > SN_OPS) return 0;
      sn_op(f->stream, &f->last, f->index++, f->count);
      if (f->stream->failed) return 0;
      const int16_t* v = f->last.v;
      if (v[0] == 99) {
        if (++depth >= SN_LEVELS) return 0;
        SNFrame* child = f + 1;
        if (v[7] < 0)
          child->stream = f->stream;
        else {
          sn_start(&child->own, m, SN_BASE + v[7]);
          child->stream = &child->own;
        }
        f = child;
        break;
      }
      if (d->count >= SN_STROKES) return 0;
      SNStroke* stroke = &d->strokes[d->count++];
      stroke->tag = f->last.tag;
      // More precision on movements shared by many characters. The range model
      // still sees the coarse coordinates when predicting the next stroke.
      const unsigned points = sn_points(v[0]);
      const int fine = f->stream->precise;
      unsigned digits = fine ? sn_tail(f->stream, 1 + 3 * points) : 0;
      for (unsigned j = 0; j < 8; ++j) {
        if (j >= 2 * points) {
          stroke->xy[j] = 0;
          continue;
        }
        int value = 100 + (v[3 + j] - 100) * 3;
        if (fine) {
          value += (int)(digits % 3) - 1;
          digits /= 3;
        }
        if (value < -511 || value > 511) return 0;
        stroke->xy[j] = value * SN_SCALE;
      }
      if (digits || f->stream->failed) return 0;
    }
  }
}

int sn_infer(const SNModel* m, uint32_t cp, SNDrawing* d) { return sn_covers(m, cp) && infer_key(m, cp, d); }

// Internal use only. The learned locale selector has verified this output.
int sn_variant(const SNModel* m, uint32_t response, SNDrawing* d) {
  if (!m || response < SN_BASE || response >= SN_BASE + 4 * 0x24000) return 0;
  return infer_key(m, response + 0x10000, d);
}

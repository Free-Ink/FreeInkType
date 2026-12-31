#ifndef STROKE_NET_CHANNELS_H
#define STROKE_NET_CHANNELS_H
#if defined(__riscv) && defined(__GNUC__) && !defined(__clang__)
#define SN_FOCUS(n) __attribute__((optimize(n), noinline))
#else
#define SN_FOCUS(n)
#endif

#include <string.h>

#include "../projection.h"
#include "stroke.h"

enum {
  SN_BINS = 24,
  SN_BITS = 12,
  SN_LIMIT = 1 << SN_BITS,
  LENGTH = 0,
  PART = LENGTH + 3,
  RANK = PART + 15,
  RECT = RANK + 16,
  BOUNDS = RECT + 21,
  STRETCH = BOUNDS + 4 * 16 * 2,
  SHIFT = STRETCH + 5,
  FORM = SHIFT + 4,
  LONG_FORM = FORM + 8,
  PATH = LONG_FORM + 1,
  SN_CONTEXTS = PATH + 20 * 8
};

static inline unsigned sn_points(int kind) {
  int k = kind % 100;
  return k < 2 ? 2 : k < 5 ? 3 : 4;
}

static SN_FOCUS("O2") uint32_t sn_word(SNStream* s) {
  const FinWeights* net = &s->model->projection;
  const unsigned index = s->step++;
  if (index >= net->frames) {
    if (index > net->frames) s->failed = 1;
    return 0;
  }
  if (index & 1) return s->second;
  const uint32_t id = s->key | ((index >> 1) << 21);
  uint32_t pair[LANES];
  latent(net, id, pair, LANES);
  const unsigned order = output_order(net, id);
  const unsigned first = order >> 5;
  s->second = rotate(pair[first ^ 1], order);
  return rotate(pair[first], order);
}

static inline void sn_refine(SNStream* s, uint32_t delta, uint32_t interval) {
  s->code -= delta;
  if (s->code >= interval) {
    s->failed = 1;
    return;
  }
  while (interval < (1u << 24)) {
    if (!s->left) {
      s->next = sn_word(s);
      s->left = 32;
    }
    s->left -= 8;
    s->code = (s->code << 8) | ((s->next >> s->left) & 255);
    interval <<= 8;
  }
  s->range = interval;
}

static inline void sn_start(SNStream* s, const SNModel* model, uint32_t key) {
  *s = (SNStream){.model = model, .key = key, .range = UINT32_MAX};
  s->code = sn_word(s);
  // Shared components are more likely to need fine stroke coordinates.
  unsigned bits = key - SN_BASE < model->hidden ? 3 : 9;
  uint32_t unit = UINT32_MAX >> bits;
  s->precise = s->code < unit;
  if (s->precise)
    sn_refine(s, 0, unit);
  else
    sn_refine(s, unit, (unit << bits) - unit);
}

static SN_FOCUS("O2") unsigned sn_category(SNStream* s, unsigned row) {
  if (s->failed) return 0;
  const uint16_t* p = s->model->cuts;
  uint32_t unit = s->range >> SN_BITS;
  const unsigned last = p[row + 1] - p[row];
  p += p[row];
  unsigned a = 0, b = last;
  while (a < b) {
    unsigned mid = (a + b) >> 1;
    if (s->code < unit * p[mid])
      b = mid;
    else
      a = mid + 1;
  }
  unsigned lo = a ? p[a - 1] : 0;
  unsigned hi = a == last ? SN_LIMIT : p[a];
  sn_refine(s, unit * lo, unit * (hi - lo));
  return a;
}

static inline unsigned sn_tail(SNStream* s, unsigned bits) {
  if (!bits || s->failed) return 0;
  uint32_t unit = s->range >> bits;
  unsigned x = s->code / unit;
  if (x >= (1u << bits)) {
    s->failed = 1;
    return 0;
  }
  sn_refine(s, x * unit, unit);
  return x;
}

static int sn_distance(SNStream* s, unsigned row) {
  unsigned label = sn_category(s, row);
  if (!label) return 0;
  unsigned bits = (label - 1) >> 1;
  int delta = (int)((1u << bits) + sn_tail(s, bits));
  return label & 1 ? delta : -delta;
}

static inline unsigned sn_length(SNStream* s, unsigned depth) {
  unsigned row = LENGTH + (depth ? 2 : s->key >= SN_BASE);
  unsigned n = sn_category(s, row);
  return n == 23 ? 24 + sn_tail(s, 4) : n + 1;
}

static inline unsigned sn_role(unsigned i, unsigned n) { return n == 1 ? 0 : n == 2 ? i + 1 : i ? 4 : 3; }

// Select the most frequent shared component in a neighborhood of 32 scalars.
// Training requires a minimum of five distinct scalar users per prediction.
static inline int sn_peer(const SNStream* s) {
  uint32_t cp = s->key;
  unsigned row = (cp - 0x4e00u) >> 5;
  if (row >= s->model->neighborhoods || !s->model->peers[row]) return -3;
  return (int)s->model->peers[row] - 1;
}

#include "coordinate.h"
static void sn_box(SNStream* s, SNOp* op, unsigned role, int prev, unsigned prior) {
  int peer = sn_peer(s);
  unsigned class_row = RANK + role + 5 * (s->key >= SN_BASE) + 10 * (peer >= 0);
  int cls;
  unsigned rank = sn_category(s, class_row);
  if (rank > 16 || (rank == 14 && prev < 0) || (rank == 16 && peer < 0)) {
    s->failed = 1;
    return;
  }
  if (rank < 14) {
    unsigned base = 1u << rank;
    // The final group contains 1,805 components, so eleven bits suffice.
    cls = (int)(base + sn_tail(s, rank == 12 ? 11 : rank) - 1);
  } else
    cls = rank == 14 ? prev : rank == 16 ? peer : -1;
  if (cls >= s->model->hidden) {
    s->failed = 1;
    return;
  }

  unsigned mask = sn_category(s, RECT + (role == 2 && prev != -2 ? 5 + prior : role));
  if (mask > 15) {
    s->failed = 1;
    return;
  }
  op->v[0] = 99;
  op->v[7] = cls;
  op->mask = mask;
  op->v[5] = op->v[6] = 200;
  for (unsigned j = 0, present = mask; present; ++j, present >>= 1) {
    if (present & 1) {
      unsigned state = 4 * (16 * (role == 2 || role == 4) + mask) + j;
      op->v[3 + j] += coord(s, BOUNDS + state, state, 0);
    }
  }
  const uint8_t index[4] = {1, 2, 8, 9};
  unsigned flags = sn_category(s, STRETCH + role);
  if (flags > 15) {
    s->failed = 1;
    return;
  }
  for (unsigned j = 0; j < 4; ++j) {
    if (flags & (1u << j)) op->v[index[j]] = sn_distance(s, SHIFT + j);
  }
}

static void sn_path(SNStream* s, SNOp* op, const SNOp* old, unsigned previous) {
  unsigned tag = sn_category(s, FORM + previous);
  if (tag == 23) {
    unsigned id = sn_category(s, LONG_FORM);
    tag = 23 + id * 8 + sn_tail(s, 3);
  }
  if (tag >= s->model->tag_count) {
    s->failed = 1;
    return;
  }
  op->tag = tag;
  for (unsigned j = 0; j < 3; ++j) op->v[j] = s->model->tags[3 * tag + j];
  unsigned kind = op->v[0] % 100;
  unsigned group = tag < 16 ? tag : 16 + (kind == 1 ? 0 : kind == 2 ? 1 : kind == 7 ? 2 : 3);
  unsigned end = 2 * sn_points(kind);
  for (unsigned t = 0; t < end; ++t) {
    unsigned j = t < 2 ? t : t < 4 ? end + t - 4 : t - 2;
    unsigned state = 128 + group * 8 + j;
    int base = move_base(state, old, op, j, end);
    op->v[3 + j] = coord(s, PATH + 8 * group + j, state, base);
  }
}

static inline void sn_op(SNStream* s, SNOp* op, unsigned i, unsigned n) {
  unsigned role = sn_role(i, n);
  int prev = (!i || op->v[0] != 99) ? -2 : op->v[7];
  unsigned prior = op->mask;
  unsigned last = !i ? 0 : prev != -2 ? 1 : op->tag < 5 ? op->tag + 2 : 7;
  const SNOp old = *op;
  *op = (SNOp){0};
  unsigned part = sn_category(s, PART + 3 * role + (!i ? 0 : prev == -2 ? 1 : 2));
  if (part > 1) {
    s->failed = 1;
    return;
  }
  if (part)
    sn_box(s, op, role, prev, prior);
  else
    sn_path(s, op, &old, last);
}

#endif

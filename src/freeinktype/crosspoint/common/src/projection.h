// A binary projection emits a block of words. The width can be read alone.
#pragma once
#include <FreeInkNeural.h>
#include <string.h>

#include "field.h"
#include "han/activation.h"

enum { WORDS = 10, OUTPUT_LOG = 1, LANES = 1 << OUTPUT_LOG };

static inline uint32_t u32(const uint8_t* p) {
  return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

typedef struct {
  const FinWeights* model;
  uint32_t input, state;
  unsigned frame, left;
  int failed;
  uint32_t packet[LANES];
} Stream;

static inline uint32_t load32(const uint8_t* ptr) {
#if defined(__GNUC__) && __BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__
  uint32_t value;
  __builtin_memcpy(&value, __builtin_assume_aligned(ptr, 4), 4);
  return value;
#else
  return u32(ptr);
#endif
}

static inline void fin_accumulate(uint32_t* s, const uint8_t* row, unsigned count) {
  for (unsigned i = 0; i < count; i++) s[i] ^= load32(row + 4 * i);
}

static inline uint32_t output_order(const FinWeights* v, uint32_t key) {
  return (key * v->multiplier) >> (27 - OUTPUT_LOG);
}

static inline void latent(const FinWeights* v, uint32_t input, uint32_t* s, unsigned count) {
  unsigned start = start_row(input, v->seed, v->groups);
  unsigned shift = count == 1 ? (output_order(v, input) >> 5) : 0;
  const uint8_t* p = v->weight + 4 * shift + 128 * LANES * start;
  for (unsigned i = 0; i < count; i++) s[i] = 0;
  if (start >= 2 && start + 2 < v->groups) {
    // Each 10-bit gate selects one or two rows in the local window.
    uint32_t first = 0, second = 0;
    for (unsigned i = 0; i < WORDS; i += 3) {
      uint32_t gate = mask_for(input, i / 3);
      for (unsigned k = 0; k < 3 && i + k < WORDS; ++k) {
        unsigned a = gate & 31, b = ((gate >> 5) & 3) | (a & 28);
        const uint8_t* row = p + 4 * LANES * a;
        first ^= load32(row);
        if (count == 2) second ^= load32(row + 4);
        if (a != b) {
          row = p + 4 * LANES * b;
          first ^= load32(row);
          if (count == 2) second ^= load32(row + 4);
        }
        p += 128 * LANES;
        gate >>= 10;
      }
    }
    s[0] = first;
    if (count == 2) s[1] = second;
  } else {
    for (unsigned i = 0; i < WORDS; ++i)
      for (uint32_t mask = mask_for(input, i); mask; mask &= mask - 1)
        fin_accumulate(s, p + 4 * LANES * (32 * i + __builtin_ctz(mask)), count);
  }
}

static inline unsigned rotate(uint32_t x, uint32_t key) {
  const unsigned n = key & 31;
  return (x >> n) | (x << ((-n) & 31));
}

static inline void refill(Stream* s) {
  if (s->frame < s->model->frames) {
    unsigned index = s->frame & (LANES - 1);
    const uint32_t key = s->input | ((s->frame >> OUTPUT_LOG) << 21);
    if (!index) latent(s->model, key, s->packet, LANES);
    const uint32_t order = output_order(s->model, key);
    s->state = rotate(s->packet[(index + (order >> 5)) & (LANES - 1)], order);
    ++s->frame;
  } else {
    s->state = 0;
    s->failed = 1;
  }
  s->left = 32;
}

static inline unsigned take(Stream* d, unsigned n) {
  if (!n) return 0;
  unsigned out = 0;
  if (n > d->left) {
    n -= d->left;
    out = (d->state & ((1u << d->left) - 1)) << n;
    refill(d);
  }
  d->left -= n;
  return out | ((d->state >> d->left) & ((1u << n) - 1));
}

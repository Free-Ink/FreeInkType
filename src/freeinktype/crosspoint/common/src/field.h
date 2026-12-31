#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "FreeInkNeural.h"
#include "han/scan.h"

typedef FinWeights FieldModel;

enum { FIELD_LIMIT = 1024 };
typedef struct {
  int x, y, w, h, advance, grid, group;
  uint32_t scalar;
  uint8_t bits[FIELD_LIMIT / 8];
} Field;

static inline bool active(const Field* f, int x, int y) {
  if ((unsigned)x >= (unsigned)f->w || (unsigned)y >= (unsigned)f->h) return false;
  unsigned bit = y * f->w + x;
  return f->bits[bit >> 3] & (1u << (bit & 7));
}
int field_has(const FieldModel*, uint32_t);
int field_open(FieldModel*, const uint8_t*, size_t, bool);
int field_advance(const FieldModel*, uint32_t, uint32_t);
int field_generate(const FieldModel*, uint32_t, Field*);
static inline uint32_t window(const Field* f, int y, int x) {
  if ((unsigned)y >= (unsigned)f->h || x >= f->w) return 0;
  int start = x < 0 ? 0 : x;
  unsigned k = y * f->w + start;
  unsigned left = f->w - start;
  const uint8_t* from = f->bits + (k >> 3);
  unsigned end = (f->h * f->w + 7) / 8;
  uint32_t v = from[0];
  if ((k >> 3) + 1 < end) v |= (uint32_t)from[1] << 8;
  if ((k >> 3) + 2 < end) v |= (uint32_t)from[2] << 16;
  if ((k >> 3) + 3 < end) v |= (uint32_t)from[3] << 24;
  v >>= k & 7;
  if (left < 32) v &= (1u << left) - 1;
  return x < 0 ? v << (-x) : v;
}

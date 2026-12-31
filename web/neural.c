// Browser adapter for the standalone reader library. The canvas uses the reader's packed masks.
#include "FreeInkNeural.h"

#define API(name) __attribute__((export_name(#name)))

static struct {
  FinBounds bounds;
  uint8_t pixels[128 * 128 / 4];
} sample;

API(letter) const void* letter(unsigned family, unsigned flags, unsigned px, uint32_t cp) {
  FinFace face = {.family = family, .pixels = px, .flags = flags};
  if (!fin_open() || !fin_bounds(face, cp, &sample.bounds)) return NULL;
  if (fin_draw(face, cp, sample.pixels, sizeof sample.pixels) < 0) return NULL;
  return &sample;
}

API(spacing) int spacing(unsigned family, unsigned flags, unsigned px, uint32_t cp, uint32_t next) {
  FinFace face = {.family = family, .pixels = px, .flags = flags};
  int advance = fin_advance(face, cp);
  return advance + (next ? fin_kern(face, cp, next) : 0);
}

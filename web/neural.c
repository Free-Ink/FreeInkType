// Browser adapter for the standalone reader library. The canvas uses the reader's packed masks.
#include "FreeInkNeural.h"

#define API(name) __attribute__((export_name(#name)))

static struct {
  FinBounds bounds;
  uint8_t pixels[128 * 128 / 4];
} sample;

// Reuse one aligned input buffer while drawing the downloadable families in sequence.
static _Alignas(4) uint8_t storage[FIN_PACK_LIMIT];
static FinPack pack;

API(family_buffer) void* family_buffer(unsigned length) {
  return length <= sizeof storage ? storage : NULL;
}

API(open_family) int open_family(unsigned length) {
  if (length > sizeof storage || !fin_pack_open(&pack, storage, length)) return -1;
  return FIN_FAMILY_COUNT;
}

static FinFace select_face(unsigned family, unsigned flags, unsigned px) {
  if (family == FIN_FAMILY_COUNT)
    return (FinFace){.family = FIN_NOTO_SANS, .pixels = px, .flags = flags, .pack = &pack};
  return (FinFace){.family = family, .pixels = px, .flags = flags};
}

API(letter) const void* letter(unsigned family, unsigned flags, unsigned px, uint32_t cp) {
  FinFace face = select_face(family, flags, px);
  if (!fin_open() || !fin_bounds(face, cp, &sample.bounds)) return NULL;
  if (fin_draw(face, cp, sample.pixels, sizeof sample.pixels) < 0) return NULL;
  return &sample;
}

API(spacing) int spacing(unsigned family, unsigned flags, unsigned px, uint32_t cp, uint32_t next) {
  FinFace face = select_face(family, flags, px);
  int advance = fin_advance(face, cp);
  return advance + (next ? fin_kern(face, cp, next) : 0);
}

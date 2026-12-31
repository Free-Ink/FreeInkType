#include <string.h>

#include "FreeInkNeural.h"
#include "field.h"
#include "gpos_shaper.h"

static uint32_t number(const uint8_t* p) {
  return p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}

static unsigned space_width(const uint8_t* p, unsigned style) { return p[20 + 2 * style] + 256u * p[21 + 2 * style]; }

bool fin_pack_header(const uint8_t* p, size_t size, uint32_t* checksum) {
  if (!p || size < FIN_PACK_HEADER + 24 + 20 || size > FIN_PACK_LIMIT || memcmp(p, "INKNET\0\1", 8) ||
      number(p + 8) != size || !number(p + 12) || !(p[16] & 1) || p[16] > 15 || p[17] > 1 || p[18] || p[19])
    return false;
  const uint32_t bytes = number(p + 28);
  if (bytes < 24 || bytes > size - FIN_PACK_HEADER - 20 || (bytes & 31)) return false;
  for (unsigned i = 0; i < 4; ++i) {
    const unsigned w = space_width(p, i);
    if (!w || w > 2000) return false;
  }
  if (checksum) *checksum = number(p + 12);
  return true;
}

bool fin_pack_bind(FinPack* pack, const uint8_t* p, const uint8_t* payload, size_t size) {
  uint32_t checksum;
  if (!pack || !payload || !fin_pack_header(p, size, &checksum) || memcmp(p + 16, payload, 16)) return false;
  uint32_t hash = 2166136261u;
  for (size_t i = 16; i < size; ++i) hash = (hash ^ payload[i - 16]) * 16777619u;
  if ((hash | 1u) != checksum) return false;
  const unsigned bytes = number(p + 28);
  const uint8_t* weights = payload + 16;
  FinPack view = {.checksum = checksum, .styles = p[16], .serif = p[17]};
  if (!field_open(&view.projection, weights, bytes, true) ||
      !gpos_open(&view.pairs, weights + bytes, size - FIN_PACK_HEADER - bytes) || view.pairs.num_fonts != 4 ||
      view.pairs.num_anchors || view.pairs.num_exact_pairs || view.pairs.kern_step > 4)
    return false;
  for (unsigned i = 0; i < 4; ++i) view.spaces[i] = (uint16_t)space_width(p, i);
  unsigned last = 0;
  for (unsigned i = 0; i < view.projection.spans; ++i) {
    uint32_t span = number(view.projection.range + 4 * i);
    uint32_t first = (span >> 11) - 0x120000u;
    if (first < last || first >= 4u * 0x4000 || !(view.styles & (1u << (first >> 14))) ||
        (first & 0x3fffu) + (span & 2047) >= 0x4000u)
      return false;
    last = first + (span & 2047) + 1;
  }
  *pack = view;
  return true;
}

bool fin_pack_open(FinPack* pack, const uint8_t* p, size_t size) {
  return p && size >= FIN_PACK_HEADER && fin_pack_bind(pack, p, p + 16, size);
}

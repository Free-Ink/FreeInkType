#include "channels.h"

// Only the firmware supplies this model. Its single range is the Basic Han block.
int sn_open(SNModel* m, const void* blob, size_t bytes) {
  if (!m || !blob || ((uintptr_t)blob & 3) || bytes < 32) return 0;
  const uint8_t* p = blob;
  const uint16_t* h = (const uint16_t*)(p + 16);
  const unsigned rows = u32(p + 8), thresholds = h[6] & 0x3fff;
  if (memcmp(p, "SNP4", 4) || u32(p + 4) != bytes || !(p[12] & 1) || p[19] != OUTPUT_LOG || rows < 32 * LANES * WORDS ||
      rows > bytes / 4 || rows % (32 * LANES) || !h[0] || h[0] > 256 || h[2] > 215 || !h[2] || h[3] != 1 ||
      h[4] > 6143 || h[5] != SN_CONTEXTS || h[6] >> 14 != 2 || thresholds < SN_CONTEXTS + 1 || h[7] > 656)
    return 0;
  size_t need = 40 + 4 * rows + 2 * thresholds + 6 * h[2] + 2 * h[7];
  if (bytes != ((need + 3) & ~3u)) return 0;
  const uint8_t* range = p + 32 + 4 * rows;
  if (u32(range) != 0x4e00 || u32(range + 4) != 0x9fff) return 0;
  const uint16_t* cuts = (const uint16_t*)(range + 8);
  const int16_t* tags = (const int16_t*)(cuts + thresholds);
  const uint16_t* peers = (const uint16_t*)(tags + 3 * h[2]);
  for (unsigned i = 0; i < h[7]; ++i)
    if (peers[i] > h[4]) return 0;
  if (cuts[0] != SN_CONTEXTS + 1 || cuts[SN_CONTEXTS] != thresholds) return 0;
  for (unsigned i = 0; i < SN_CONTEXTS; ++i) {
    unsigned a = cuts[i], b = cuts[i + 1];
    if (b > thresholds || b - a >= SN_BINS) return 0;
    for (unsigned j = a; j < b; ++j)
      if (cuts[j] <= (j > a ? cuts[j - 1] : 0) || cuts[j] >= SN_LIMIT) return 0;
  }
  for (unsigned i = 0; i < h[2]; ++i) {
    int k = tags[3 * i];
    if (k < 0 || k % 100 > 7 || k % 100 == 5) return 0;
  }
  *m = (SNModel){.projection = {.weight = p + 32,
                                .multiplier = u32(p + 12),
                                .groups = rows / (32 * LANES) - WORDS + 1,
                                .seed = p[18],
                                .frames = h[0]},
                 .cuts = cuts,
                 .tags = tags,
                 .tag_count = h[2],
                 .hidden = h[4],
                 .peers = peers,
                 .neighborhoods = h[7]};
  return 1;
}

int sn_covers(const SNModel* m, uint32_t cp) { return m && cp - 0x4e00u < 20992; }

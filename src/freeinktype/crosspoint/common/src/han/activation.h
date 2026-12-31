#ifndef FREEINK_NEURAL_ACTIVATION_H
#define FREEINK_NEURAL_ACTIVATION_H

#include <stdint.h>

/* Fixed features for a binary linear map. Consecutive windows share columns.
   The local band structure follows Dillinger and Walzer, arXiv 2109.01892. */
static inline uint32_t mix_input(uint32_t x) {
  x = (x ^ (x >> 16)) * 0x7feb352du;
  x = (x ^ (x >> 15)) * 0x846ca68bu;
  return x ^ (x >> 16);
}

static inline unsigned start_row(uint32_t key, unsigned seed, unsigned groups) {
  uint32_t u = mix_input(key ^ (0x9e3779b9u * seed));
  return (unsigned)(((uint64_t)u * groups) >> 32);
}

static inline uint32_t mask_for(uint32_t key, unsigned j) { return mix_input(key ^ ((j + 17u) * 0x85ebca77u)); }
#endif

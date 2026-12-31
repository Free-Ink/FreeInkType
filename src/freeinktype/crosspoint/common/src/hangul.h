#pragma once

#include <stddef.h>

#include "han/scan.h"

typedef struct {
  const uint8_t* factors;
  const uint8_t* groups;
  const uint8_t* anchors;
  const uint8_t* offsets;
  const uint8_t* vocab;
  uint16_t rank, anchorBytes, masters, bytes;
} FIHangul;
typedef struct {
  int32_t hidden[32];
  uint32_t sum[72];
} KrpWorkspace;
int krp_open(FIHangul* h, const uint8_t* src, size_t len);
int krp_draw(const FIHangul* h, uint32_t cp, VectorPath* path, KrpWorkspace* work);

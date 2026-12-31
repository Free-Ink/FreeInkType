#ifndef STROKE_NET_RIBBON_H
#define STROKE_NET_RIBBON_H
#include "scan.h"
#include "stroke.h"

enum { SN_BASELINE = 880 };
typedef struct {
  uint8_t serif, bold;  // Each in [0,64].
  int8_t slant;         // Shear in 1/64 em per em of vertical displacement.
  uint8_t px, mono, local;     // Zero px keeps the unhinted teacher comparison.
} SNStyle;

int sn_outline(const SNModel* model, const void* pressure, size_t bytes, SNDrawing* drawing, SNStyle style,
               VectorPath* path);
#endif

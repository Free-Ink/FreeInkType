#ifndef TYPESETTER_SCAN_H
#define TYPESETTER_SCAN_H
#include "stroke.h"

enum { PEN_POINTS = 752, PEN_PATHS = 100 };
typedef struct {
  uint16_t points, strokes;
  int16_t x[PEN_POINTS], y[PEN_POINTS];
  uint16_t kind[PEN_PATHS];
} VectorPath;

#ifdef __cplusplus
extern "C" {
#endif

enum { TILE_WIDTH = 96, SCAN_SLOTS = 1024, SCAN_SAMPLES = 8, SCAN_ROWS = 32 };
typedef struct {
  struct {
    uint16_t cross[SCAN_SLOTS], count[SCAN_ROWS], ink[TILE_WIDTH];
  } grid;
} Paint;

typedef struct {
  int x, y, w, h;
} Region;

// Origins are in 26.6 pixels. The local baseline is (0,0). Positive y is down.
int scan_bounds(const VectorPath* p, int px, int dx, int dy, Region* box);
// Use only immediately after a successful scan_bounds with the same inputs.
int scan_ready(const VectorPath* p, int px, int dx, int dy, uint8_t* mask, unsigned capacity, Region* box, Paint* work,
               int mono_point);

#ifdef __cplusplus
}
#endif
#endif

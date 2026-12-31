#ifndef STROKE_NET_H
#define STROKE_NET_H

#include <FreeInkNeural.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

enum { SN_BASE = 0x110000, SN_STROKES = 100, SN_LEVELS = 9, SN_OPS = 256, SN_SCALE = 64 };
typedef struct {
  FinWeights projection;
  const int16_t* tags;
  const uint16_t *cuts, *peers;
  uint16_t tag_count, hidden, neighborhoods;
} SNModel;

typedef struct {
  const SNModel* model;
  uint32_t key;
  uint32_t code, range, next, second;
  unsigned step;
  uint8_t left, failed, precise;
} SNStream;

typedef struct {
  int16_t v[11];
  uint8_t mask, tag;
} SNOp;

typedef struct {
  SNStream own;
  SNStream* stream;
  SNOp last;
  uint8_t index, count, first;
} SNFrame;

typedef struct {
  int16_t x, y;
} SNPair;

typedef struct {
  SNPair l[12], r[12];
  uint16_t on;
  unsigned n;
} SNRibbon;

typedef struct {
  uint16_t tag;
  int16_t xy[8];  // Q6 in a 200-unit em
} SNStroke;

typedef struct {
  SNStroke strokes[SN_STROKES];
  uint16_t count, words, nodes, depth;
  union {
    SNFrame frames[SN_LEVELS];
    struct {
      SNRibbon ribbon;
      int8_t features[30];
      int ink[6];
    } pen;
  } scratch;
} SNDrawing;

/* Borrow a word-aligned, immutable little-endian model. No allocations. */
int sn_open(SNModel* model, const void* data, size_t bytes);
int sn_covers(const SNModel* model, uint32_t scalar);
int sn_infer(const SNModel* model, uint32_t scalar, SNDrawing* drawing);
int sn_variant(const SNModel* model, uint32_t response, SNDrawing* drawing);

#ifdef __cplusplus
}
#endif
#endif

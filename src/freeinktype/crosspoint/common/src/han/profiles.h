#ifndef STROKE_NET_PROFILES_H
#define STROKE_NET_PROFILES_H

#include <stdint.h>

enum { SN_FEATURES = 30, SN_PRESSURES = 6, SN_HIDDEN = 16 };

typedef struct {
  int8_t weights[SN_HIDDEN][SN_FEATURES];
  int8_t mix[SN_PRESSURES][SN_HIDDEN];
  int32_t offset[SN_HIDDEN];
  int32_t bias[SN_PRESSURES];
  int32_t normalize[SN_HIDDEN], amount[SN_PRESSURES];
} SNPens;

static inline int sn_abs(int x) { return x < 0 ? -x : x; }
static inline int sn_clip(int v, int lo, int hi) { return v < lo ? lo : v > hi ? hi : v; }
static inline int sn_short(int x) { return sn_clip(x, -96, 96); }
static inline int sn_extent(int x, int y) {
  int a = sn_abs(x), b = sn_abs(y);
  return a >= b ? a + (3 * b >> 3) : b + (3 * a >> 3);
}

static void sn_features(int8_t* f, int serif, int bold, int kind, int head, int tail, const int16_t* p,
                        unsigned count) {
  int last = (int)(sn_points(kind) - 1) * 2;
  int ax = p[2] - p[0], ay = p[3] - p[1];
  int bx = p[last] - p[last - 2], by = p[last + 1] - p[last - 1];
  int d1 = sn_extent(ax, ay), d2 = sn_extent(bx, by);
  if (!d1) d1 = 1;
  if (!d2) d2 = 1;
  int length = kind == 1 ? d1 : d1 + d2;
  f[0] = serif;
  f[1] = bold;
  f[2] = sn_clip((int)count * 2, 0, 80);
  f[3] = sn_clip(length / 128, 0, 80);
  f[4] = 64 * ax / d1;
  f[5] = 64 * ay / d1;
  f[6] = 64 * bx / d2;
  f[7] = 64 * by / d2;
  f[8] = sn_abs(f[5]);
  f[9] = sn_abs(f[7]);
  f[10] = (kind == 1) * 64;
  f[11] = (kind == 2 || kind == 6) * 64;
  f[12] = (kind == 3 || kind == 4) * 64;
  f[13] = (kind == 7) * 64;
  head %= 100;
  f[14] = (head == 0) * 64;
  f[15] = (head == 2) * 64;
  f[16] = (head == 7) * 64;
  f[17] = (head == 12) * 64;
  f[18] = (head == 22) * 64;
  f[19] = (head == 32) * 64;
  int t = tail % 100;
  f[20] = (t == 0) * 64;
  f[21] = (t == 2) * 64;
  f[22] = (t == 7) * 64;
  f[23] = (t == 8) * 64;
  f[24] = (t == 13) * 64;
  f[25] = (t == 23) * 64;
  f[26] = (t == 32) * 64;
  f[27] = (t == 4 || t == 5) * 64;
  f[28] = sn_clip((tail / 100) * 8, 0, 64);
  f[29] = sn_clip(64 - (length >> 6), 0, 64);
}

// ReLU layer with fake-quantized host training. The last layer returns Q6.
static SN_FOCUS("O3") void sn_pressure(const SNPens* net, const int8_t* f, int* output) {
  int8_t h[SN_HIDDEN];
  // Movement, start and end are one-hot groups whose nonzero entries equal 64.
  uint8_t active[18];
  int used = 0;
  for (int j = 10; j < 28; ++j)
    if (f[j]) active[used++] = (uint8_t)j;
  for (int i = 0; i < SN_HIDDEN; ++i) {
    const int8_t* w = net->weights[i];
    int x = net->offset[i] + w[28] * f[28] + w[29] * f[29];
    for (int j = 0; j < 10; ++j) x += w[j] * f[j];
    int group = 0;
    for (int j = 0; j < used; ++j) group += w[active[j]];
    x += 64 * group;
    h[i] = (int8_t)sn_clip((x * net->normalize[i] + 8192) >> 14, 0, 127);
  }
  for (int i = 0; i < SN_PRESSURES; ++i) {
    int x = net->bias[i];
    for (int j = 0; j < SN_HIDDEN; ++j) x += net->mix[i][j] * h[j];
    output[i] = (x * net->amount[i] + 8192) >> 14;
  }
}
#endif

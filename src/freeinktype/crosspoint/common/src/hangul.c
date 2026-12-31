#include "hangul.h"

#include <stdbool.h>
#include <string.h>

static uint16_t kr_u16(const uint8_t* p) { return (uint16_t)((unsigned)p[0] | ((unsigned)p[1] << 8)); }

// The 67 groups describe 19 onsets, 21 vowels and 27 codas. Inside each
// group, similar placements follow one another to keep coordinate deltas small.
enum { JOINTS = 151, STRIDE = 6 };

int krp_open(FIHangul* h, const uint8_t* src, size_t len) {
  if (!h || !src || len < 12 || memcmp(src, "KRP3", 4)) return 0;
  unsigned rank = kr_u16(src + 4), masters = kr_u16(src + 6);
  unsigned anchors = kr_u16(src + 8), bytes = kr_u16(src + 10);
  if (!rank || rank > 512 || rank % 32 || !masters || masters > 128 || (anchors & 1) || anchors > 16384) return 0;
  if (12 + 140 * rank + 2 * JOINTS + anchors + bytes != len || bytes <= 2 * (masters + 1)) return 0;
  const uint8_t* groups = src + 12 + 140 * rank;
  unsigned next = anchors;
  for (int i = JOINTS - 1; i >= 0; --i) {
    unsigned descriptor = kr_u16(groups + 2 * i);
    unsigned start = (descriptor & 8191) * 2;
    if (start >= next || (descriptor >> 13) >= 6) return 0;
    next = start;
  }
  if (next) return 0;
  const uint8_t* data = groups + 2 * JOINTS;
  const uint8_t* index = data + anchors;
  unsigned vocab = bytes - 2 * (masters + 1);
  if (kr_u16(index) != 0 || kr_u16(index + 2 * masters) != vocab) return 0;
  *h = (FIHangul){.factors = src + 12,
                  .groups = groups,
                  .anchors = data,
                  .offsets = index,
                  .vocab = index + 2 * (masters + 1),
                  .rank = rank,
                  .anchorBytes = anchors,
                  .masters = masters,
                  .bytes = vocab};
  return 1;
}

typedef struct {
  const uint8_t *next, *end;
  uint32_t bits;
  unsigned count;
  bool failed;
} JointStream;

static inline __attribute__((always_inline)) unsigned read_bits(JointStream* s, unsigned n) {
  if (s->count < n) {
    if (s->next == s->end) {
      s->failed = true;
      return 0;
    }
    s->bits |= (uint32_t)kr_u16(s->next) << s->count;
    s->next += 2;
    s->count += 16;
  }
  unsigned value = s->bits & ((1u << n) - 1);
  s->bits >>= n;
  s->count -= n;
  return value;
}

#if defined(__GNUC__) && !defined(__clang__) && defined(__riscv)
__attribute__((optimize("O2")))
#endif
static int placements(const FIHangul* h, unsigned group, unsigned step, int32_t* output) {
  static const uint8_t widths[] = {0, 3, 6, 10};
  unsigned rec = kr_u16(h->groups + 2 * group);
  unsigned count = (rec >> 13) + 1;
  unsigned end = group + 1 < JOINTS ? (kr_u16(h->groups + 2 * (group + 1)) & 8191) * 2 : h->anchorBytes;
  JointStream reader = {.next = h->anchors + 2 * (rec & 8191), .end = h->anchors + end};
  for (unsigned j = 0; j < count; ++j) {
    int32_t* slot = output + j * 5;
    slot[0] = read_bits(&reader, 7);
    for (unsigned k = 1; k < 5; ++k) slot[k] = read_bits(&reader, 10);
  }
  for (unsigned i = 0; i < step; ++i) {
    for (unsigned j = 0; j < count; ++j) {
      int32_t* slot = output + j * 5;
      if (read_bits(&reader, 1)) slot[0] = read_bits(&reader, 7);
      for (unsigned k = 1; k < 5; ++k) {
        unsigned width = widths[read_bits(&reader, 2)];
        unsigned z = read_bits(&reader, width);
        unsigned delta = (z >> 1) ^ -(z & 1u);
        slot[k] = (slot[k] + delta) & 1023;
      }
    }
  }
  return !reader.failed;
}

static int krp_push(const FIHangul* h, unsigned glyph, const int b[4], VectorPath* p) {
  if (glyph >= h->masters || p->strokes >= PEN_PATHS || b[0] < -100 || b[1] < -200 || b[2] > 1100 || b[3] > 1000 ||
      b[2] <= b[0] || b[3] <= b[1])
    return 0;
  unsigned begin = kr_u16(h->offsets + glyph * 2u), end = kr_u16(h->offsets + glyph * 2u + 2u);
  if (begin >= end || end > h->bytes) return 0;
  const uint8_t* s = h->vocab + begin;
  unsigned kind = *s++, n = kind < 2 ? 4u : kind - 1u;
  unsigned start = p->points;
  if (start + n > PEN_POINTS) return 0;
  if (kind < 2) {
    /* Convert 2-point axis-aligned box stroke to 4-point closed quad. */
    if (end - begin != 1u) return 0;
    int x0 = b[0], y0 = b[1], x1 = b[2], y1 = b[3];
    if (kind == 0) {
      /* CW outer box */
      p->x[start + 0] = (int16_t)(2 * x0 + 1);
      p->y[start + 0] = (int16_t)y0;
      p->x[start + 1] = (int16_t)(2 * x0 + 1);
      p->y[start + 1] = (int16_t)y1;
      p->x[start + 2] = (int16_t)(2 * x1 + 1);
      p->y[start + 2] = (int16_t)y1;
      p->x[start + 3] = (int16_t)(2 * x1 + 1);
      p->y[start + 3] = (int16_t)y0;
    } else {
      /* CCW inner hole box */
      p->x[start + 0] = (int16_t)(2 * x0 + 1);
      p->y[start + 0] = (int16_t)y0;
      p->x[start + 1] = (int16_t)(2 * x1 + 1);
      p->y[start + 1] = (int16_t)y0;
      p->x[start + 2] = (int16_t)(2 * x1 + 1);
      p->y[start + 2] = (int16_t)y1;
      p->x[start + 3] = (int16_t)(2 * x0 + 1);
      p->y[start + 3] = (int16_t)y1;
    }
  } else {
    unsigned mask = (n + 7u) >> 3;
    if (n < 3 || end - begin != 1u + mask + 2u * n || !(s[0] & 1u)) return 0;
    const uint8_t* xy = s + mask;
    for (unsigned j = 0; j < n; ++j) {
      int x = b[0] + ((b[2] - b[0]) * xy[2u * j] + 127) / 255;
      int y = b[1] + ((b[3] - b[1]) * xy[2u * j + 1u] + 127) / 255;
      p->x[start + j] = (int16_t)(2 * x + ((s[j >> 3] >> (j & 7)) & 1u));
      p->y[start + j] = (int16_t)y;
    }
  }
  p->kind[p->strokes++] = (uint16_t)(n + 1);
  p->points = (uint16_t)(start + n);
  return 1;
}

#if defined(__GNUC__) && !defined(__clang__) && defined(__riscv)
__attribute__((optimize("O2")))
#endif
int krp_draw(const FIHangul* h, uint32_t cp, VectorPath* p, KrpWorkspace* work) {
  unsigned syl = cp - 0xAC00u;
  if (syl >= 11172u) return 0;
  p->points = 0;
  p->strokes = 0;

  static const uint8_t placement[21] = {0, 2, 0, 2, 3, 4, 3, 4, 5, 8, 8, 8, 5, 6, 9, 9, 9, 6, 7, 10, 1};
  unsigned l = syl / 588u, v = (syl / 28u) % 21u, t = syl % 28u, layout = placement[v];
  static const uint8_t onset[22] = {1, 8, 0, 7, 4, 5, 2, 9, 3, 6, 20, 16, 19, 17, 21, 18, 10, 15, 12, 13, 11, 14};
  static const uint8_t coda[11] = {7, 6, 4, 5, 3, 9, 8, 10, 1, 0, 2};
  unsigned initial = onset[layout * 2 + (t != 0)], final = coda[layout];
  unsigned groups[3] = {4 * l + initial / STRIDE, 76 + v, 95 + 2 * t + final / STRIDE};
  unsigned steps[3] = {initial % STRIDE, t != 0, final % STRIDE};
  unsigned roles = t ? 3 : 2;
  unsigned length[3];
  for (unsigned r = 0; r < roles; ++r) length[r] = 1 + (kr_u16(h->groups + 2 * groups[r]) >> 13);

  enum { TILE = 32 };
  int32_t* hidden = work->hidden;
  uint32_t* sum = work->sum;
  memset(sum, 0, sizeof(work->sum));
  unsigned rank = h->rank;
  const int8_t* a = (const int8_t*)h->factors + (size_t)l * rank;
  const int8_t* b = (const int8_t*)h->factors + (size_t)(19u + v) * rank;
  const int8_t* c = (const int8_t*)h->factors + (size_t)(40u + t) * rank;
  for (unsigned base = 0; base < rank; base += TILE) {
    const unsigned lim = TILE;
    for (unsigned i = 0; i < lim; ++i) {
      hidden[i] = a[i + base] * b[i + base] * c[i + base];
    }
    for (unsigned r = 0; r < roles; ++r) {
      unsigned end = r * 24u + length[r] * 4u;
      for (unsigned j = r * 24u; j < end; ++j) {
        const int8_t* row = (const int8_t*)(h->factors + (size_t)(68u + j) * rank + base);
        uint32_t dot = 0;
#pragma GCC unroll 8
        for (unsigned i = 0; i < lim; ++i) dot += (uint32_t)(hidden[i] * row[i]);
        sum[j] += dot;
      }
    }
  }
  // The dot products are complete. Reuse the 32 activations for at most six placements.
  for (unsigned r = 0; r < roles; ++r) {
    if (!placements(h, groups[r], steps[r], hidden)) return 0;
    for (unsigned j = 0; j < length[r]; ++j) {
      const int32_t* anc = hidden + 5 * j;
      unsigned pos = (6u * r + j) * 4u;
      int box[4];
      for (unsigned k = 0; k < 4u; ++k) {
        int center = anc[1 + k];
        int delta = (int)(((sum[pos + k] + 131072u) >> 18) ^ 8192u) - 8192;
        box[k] = center + delta - ((k & 1u) ? 128 : 0);
      }
      if (!krp_push(h, anc[0], box, p)) return 0;
    }
  }
  return 1;
}

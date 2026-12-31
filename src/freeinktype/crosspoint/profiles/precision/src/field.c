#include "field.h"

#include "projection.h"

// Four geometry distributions per class and a six-bit scale lookup per script group.
enum { BOUNDS = 4 * 31, SCALE_ENTRIES = 64, BUILTIN_CLASSES = 8 };
static const uint8_t pitch[] = {0,  17, 16, 18, 15, 19, 14, 20, 21, 22, 23, 13, 24,
                                31, 26, 28, 40, 33, 35, 43, 37, 30, 25, 27, 12};

static unsigned token_class(uint32_t cp) {
  if (cp >= 0x120000u) return 3;
  if (cp - 0x80000u < 0x40000) return 2;
  if (cp - 0x900u < 0x500 || cp - 0xf0000u < 0x2000) return 1;
  return 0;
}

int field_open(FieldModel* out, const uint8_t* p, size_t length, bool installed) {
  if (!p || ((uintptr_t)p & 3) || length < 32 || length > 2 * 1024 * 1024 || !out ||
      memcmp(p, installed ? "FNE2" : "FNB9", 4) || u32(p + 4) != length || p[19] != OUTPUT_LOG ||
      u32(p + 20) != (WORDS + 512) || !(p[28] & 1))
    return 0;
  unsigned rows = u32(p + 8), spans = u32(p + 12), table = u32(p + 24), frames = p[16] + p[17] * 256u;
  // The high half gives the number of trailing one-byte leaves. Card packs
  // use a single table of 256 probabilities with no deeper decisions.
  unsigned leaves = table >> 16;
  table &= 65535u;
  if (installed && (table != 512 || leaves)) return 0;
  if (!frames || frames > 256 || !spans || spans > 32768 || rows < 32 * LANES * WORDS || rows % (32 * LANES) ||
      rows > length / 4 || leaves > 2048 || table < 512 + leaves || table - leaves > 4096 || ((table | leaves) & 3))
    return 0;
  const unsigned groups = installed ? 1 : 4;
  const unsigned classes = installed ? 1 : BUILTIN_CLASSES;
  const unsigned parameters = 32 + classes * 2 * BOUNDS + groups * SCALE_ENTRIES, grid = parameters + table;
  const unsigned offset = (grid + 4 * spans + 31u) & ~31u;
  if (offset + 4 * rows != length) return 0;
  *out = (FieldModel){.weight = p + offset,
                      .multiplier = u32(p + 28),
                      .range = p + grid,
                      .spans = spans,
                      .groups = rows / (LANES * 32) - WORDS + 1,
                      .seed = p[18],
                      .frames = frames,
                      .installed = installed};
  out->bounds = (const uint16_t*)(p + 32);
  out->tree = (const uint16_t*)(p + parameters);
  const unsigned decisions = (table - leaves) / 2;
  for (unsigned i = 0; i < decisions; ++i) {
    unsigned node = out->tree[i];
    unsigned children = (node >> 5) * 2;
    if (!node || (installed && node >= 256)) return 0;
    if (node & 0x8000) {
      if (children < 4096 - leaves) return 0;
    } else if (node >= 256 && (children <= i || children + 1 >= decisions))
      return 0;
  }
  for (unsigned i = 1; i <= leaves; ++i)
    if (!out->range[-(int)i]) return 0;
  for (unsigned g = 0; g < classes; ++g) {
    const uint16_t* bounds = out->bounds + g * BOUNDS;
    for (unsigned j = 0; j < 4; j++) {
      unsigned last = 0;
      for (unsigned i = 0; i < 31; ++i) {
        unsigned value = bounds[j * 31 + i];
        if (value <= last || value >= 4096) return 0;
        last = value;
      }
    }
  }
  for (unsigned g = 0; g < groups; ++g) {
    const uint8_t* codes = (const uint8_t*)(out->bounds + classes * BOUNDS) + g * SCALE_ENTRIES;
    for (unsigned i = 0; i < SCALE_ENTRIES; ++i) {
      const unsigned bits = codes[i] >> 5, index = codes[i] & 31;
      if (!bits || bits > 6 || index >= sizeof(pitch) || (installed && !index)) return 0;
    }
  }
  return 1;
}

typedef struct {
  Stream stream;
  unsigned code, range;
} Decode;
static inline void refine(Decode* d, unsigned start, unsigned count) {
  d->code -= start;
  if (d->code >= count) d->stream.failed = 1;
  while (count < (1u << 24)) {
    count <<= 8;
    d->code = (d->code << 8) | take(&d->stream, 8);
  }
  d->range = count;
}

static int read_value(Decode* d, const uint16_t* cdf) {
  unsigned unit = d->range >> 12;
  unsigned lo = 0, hi = 31;
  while (lo < hi) {
    unsigned mid = (lo + hi) >> 1;
    if (d->code < cdf[mid] * unit)
      hi = mid;
    else
      lo = mid + 1;
  }
  unsigned a = lo ? cdf[lo - 1] : 0;
  refine(d, unit * a, unit * ((lo == 31 ? 4096 : cdf[lo]) - a));
  if (lo == 31) {
    unit = d->range >> 8;
    lo = d->code / unit;
    if (lo > 255) {
      d->stream.failed = 1;
      return 0;
    }
    refine(d, unit * lo, unit);
  }
  return lo & 1 ? -(int)((lo + 1) / 2) : (int)(lo / 2);
}

static int contains(const FieldModel* v, uint32_t input) {
  if (!v || !v->range || input >= 0x1ff000u) return 0;
  unsigned lo = 0, hi = v->spans;
  while (lo < hi) {
    unsigned mid = (lo + hi) >> 1;
    const unsigned entry = u32(v->range + 4 * mid), first = entry >> 11;
    if (input < first)
      hi = mid;
    else if (input > first + (entry & 2047))
      lo = mid + 1;
    else
      return 1;
  }
  return 0;
}

int field_has(const FieldModel* model, uint32_t cp) {
  if (model->installed) return contains(model, cp);
  if (cp >= 0x120000u) {
    unsigned family = (cp - 0x120000u) >> 16;
    if (family >= 10) return 0;
    cp = 0x120000u + (family << 14) + (cp & 0x3fffu);
  } else if (cp - 0x80000u < 0x40000) {
    // Only invoked for supplemental forms selected by the regional table.
    return 1;
  }
  return contains(model, cp);
}

static unsigned advance_bits(unsigned group, uint32_t word, unsigned* count) {
  if (group < 2) {
    if (word >> 31) {
      *count = 9;
      return 3 * (64 + ((word >> 23) & 255));
    }
    if (word >> 30) {
      *count = 12;
      return 3 * ((word >> 20) & 1023);
    }
    *count = 3;
    return ((word >> 29) & 1) * 999;
  }
  if (group == 2) {
    *count = 0;
    return 1000;
  }
  unsigned a = word >> 22;
  if (a == 1023) {
    // The escape covers 1023..3070. Its low codes represent widths above two ems.
    *count = 21;
    unsigned width = (word >> 11) & 2047;
    return width < 1023 ? width + 2048 : width;
  }
  *count = 10;
  return a;
}

int field_advance(const FieldModel* model, uint32_t cp, uint32_t original) {
  if (!field_has(model, cp)) return -1;
  uint32_t first;
  unsigned width;
  latent(model, cp, &first, 1);
  int value = advance_bits(token_class(cp), rotate(first, output_order(model, cp)), &width);
  if (cp != original) {
    latent(model, original, &first, 1);
    uint32_t correction = rotate(first, output_order(model, original));
    if (correction >> 31) value += (int)((correction >> 22) & 511) - ((correction >> 30) & 1) * 512;
  }
  return value;
}

// The model predicts a prefix for a whole field. A shared prior expands it into latent bits.

#if defined(__GNUC__) && !defined(__clang__) && defined(__riscv)
__attribute__((optimize("O3"), noinline))
#endif
static int infer(Field* out, Decode* d, const FieldModel* model, int w, int h, unsigned group) {
  unsigned k = 0, left = 0, right = 0, prev = 0, older = 0, empty = 1;
  const uint16_t* tree = model->tree;

  // Scale and stem weight are constant over the field.
  const unsigned profile = ((unsigned)(out->grid >= 24) << 13) | ((unsigned)(out->grid >= 19) << 14) |
                           ((unsigned)(out->grid >= 30) << 15) |
                           ((unsigned)(group == 3 && ((out->scalar >> 14) & 1)) << 20) | ((unsigned)(w >= 12) << 27) |
                           ((unsigned)(h >= 14) << 28) | ((unsigned)(out->grid >= 16) << 31);
  // A mirrored cell is available only when the entire row fits in accum.
  const unsigned mirror = w <= 20;
  unsigned r = d->range, value = d->code;
  for (int j = 0; j < h; ++j) {
    unsigned e = 0, row = 0, mismatch = 0;
    // A tight field has ink on all four sides. An implied final cell costs no bits.
    const int first = j == h - 1 && !left ? 0 : -1;
    unsigned force_right = j == h - 1 && !right;
    unsigned boundary = j == h - 1 || j == 0;
    unsigned prefix = profile | ((j == h - 1) << 18) | ((j < 2) << 21) | ((j + 2 >= h) << 23) | (group << 24) |
                      (empty << 26) | ((j >= h / 2) << 30);

    for (int x = 0; x < w; x += w <= 25 ? 25 : 20) {
      unsigned b = w <= 25 ? older : window(out, j - 2, x - 2);
      unsigned c = w <= 25 ? prev : window(out, j - 1, x - 2);
      unsigned accum = 0;
      int end = w <= 25 || w < x + 20 ? w : x + 20;
      for (int i = x; i < end; i++, c >>= 1, b >>= 1) {
        unsigned bit = 1;
        int known = i == first || (i == w - 1 && (force_right || (boundary && !(row | accum))));
        if (!known) {
          unsigned key = ((c & 31) << 3) | e;
          const unsigned reflected = (accum >> ((w - 1 - i) & 31)) & mirror;
          unsigned context = prefix | ((b & 31) << 8) | ((c & 32u) << 11) | ((~mismatch & 4u) << 15) |
                             (reflected << 19) | ((i + 2 >= w) << 22) | ((i >= w / 2) << 29) | key;
          unsigned node = tree[key];
          while (node >= 256) {
            // A terminal pair uses two adjacent bytes counted back from the end.
            unsigned next = (node >> 5) * 2 + ((context >> (node & 31)) & 1);
            if (node & 0x8000u) {
              node = model->range[(int)next - 4096];
              break;
            }
            node = tree[next];
          }
          const unsigned edge = (r >> 8) * node;
          bit = value >= edge;
          if (bit) {
            r = (r & ~255u) - edge;
            value -= edge;
          } else
            r = edge;
          if (value >= r) return -1;
          if (r < (1u << 24)) {
            value = (value << 8) | take(&d->stream, 8);
            r <<= 8;
          }
        }
        e = ((e << 1) & 7) | bit;
        // Bit two compares the prefix with the same columns one row up.
        mismatch |= (bit << 2) ^ c;
        accum |= bit << (i - x);
      }
      row |= accum;
      if (x == 0) left |= accum & 1;
      if (end == w) right |= accum >> (end - x - 1);
      older = prev;
      prev = accum << 2;
      accum <<= k & 7;
      int used = (k & 7) + end - x;
      uint8_t* outBytes = out->bits + (k >> 3);
      for (int n = 0; n < used; n += 8) *outBytes++ |= (uint8_t)(accum >> n);
      k += end - x;
    }
    empty = !row;
  }
  return d->stream.failed ? -1 : 1;
}

// At most 21 bits of the first word describe the advance.
static unsigned scale(Stream* s, const uint8_t* codes) {
  const unsigned code = codes[(s->state >> (s->left - 6)) & 63u];
  s->left -= code >> 5;
  return code & 31;
}

int field_generate(const FieldModel* model, uint32_t cp, Field* out) {
  const bool accent = !model->installed && cp >= 0x120000u && (cp & 0x3fffu) - 0x3000u < 128;
  if (!accent && !field_has(model, cp)) return 0;
  Decode d = {.stream = {.model = model, .input = cp}, .range = UINT32_MAX};
  unsigned group = token_class(cp);
  unsigned used;
  refill(&d.stream);
  const int original = advance_bits(group, d.stream.state, &used);
  out->advance = original;
  d.stream.left -= used;
  out->scalar = cp;
  out->group = group;
  const unsigned classes = model->installed ? 1 : BUILTIN_CLASSES;
  const uint8_t* codes = (const uint8_t*)(model->bounds + classes * BOUNDS);
  if (!model->installed) codes += group * SCALE_ENTRIES;
  unsigned index = scale(&d.stream, codes);
  if (!index) {
    // Equivalent forms share a second activation. Advances stay independent.
    uint32_t next = take(&d.stream, group == 1 ? 13 : 21);
    if (group == 1) next += next < 2048 ? 0x900u : 0xf0000u - 2048;
    if (model->installed || d.stream.failed || token_class(next) != group) return -1;
    d.stream = (Stream){.model = model, .input = next};
    refill(&d.stream);
    out->advance = advance_bits(group, d.stream.state, &used);
    d.stream.left -= used;
    index = scale(&d.stream, codes);
    if (!index) return -1;
  }
  out->grid = pitch[index];
  d.code = take(&d.stream, 16) << 16;
  d.code |= take(&d.stream, 16);
  // Narrow marks and larger grids have different offsets and extents.
  unsigned label = group;
  if (model->installed)
    label = 0;
  else if (group == 0) {
    if (out->advance < 300)
      label = 4;
    else if (out->grid >= 22)
      label = 5;
  } else if (group == 1 && out->advance < 346)
    label = 6;
  else if (group == 3 && out->grid >= 25)
    label = 7;
  const uint16_t* p = model->bounds + label * BOUNDS;
  out->x = read_value(&d, p);
  out->y = read_value(&d, p + 31);
  out->w = read_value(&d, p + 62);
  out->h = read_value(&d, p + 93);
  int em = (out->advance * out->grid + 500) / 1000;
  out->advance = original;
  const int quarter = !model->installed && group != 2;
  if (quarter && group < 2 && out->y < -96) out->y = 4*(out->y+96)-96;
  out->h += out->grid * 2 / 3 + (quarter ? (out->y >> 2) : out->y);
  out->y -= (quarter ? 4 : 1) * out->h;
  out->x -= (quarter ? 4 : 1) * (out->w >> 1);
  out->w += em;
  int w = out->w, h = out->h;
  if (w < 1 || h < 1 || w * h > FIELD_LIMIT || d.stream.failed) return -1;
  memset(out->bits, 0, (w * h + 7) / 8);
  return infer(out, &d, model, w, h, group);
}

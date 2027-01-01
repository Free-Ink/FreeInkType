#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "FreeInkNeural.h"
#include "field.h"

// Match CANVAS_BYTES in CrossPoint BuiltinFonts.cpp, including installed families.
static uint8_t raster[2432];
_Alignas(32) static uint8_t blob[FIN_PACK_LIMIT + 1];

// The built-ins share one ordered repertoire. Count changes alone miss substitutions.
static const uint64_t mapping_hash = UINT64_C(0x3a5c844ee8d15fe6);

static uint64_t add_code(uint64_t hash, uint32_t cp) {
  return (hash ^ cp) * UINT64_C(1099511628211);
}

static bool blank_code(uint32_t cp) {
  static const uint32_t blanks[] = {
      0x20,    0xa0,    0xad,    0x200b,  0x200c,  0x200d,  0x3000,  0xfeff,
      0xf0001, 0xf0283, 0xf0318, 0xf0501, 0xf0550, 0xf063d, 0xf08c5, 0xf0918,
      0xf0b50, 0xf0bfd, 0xf0ed8, 0xf107d, 0xf118c, 0xf1191,
  };
  for (size_t i = 0; i < sizeof blanks / sizeof blanks[0]; ++i) {
    if (cp == blanks[i]) return true;
  }
  return false;
}

static unsigned check_mask(FinFace face, uint32_t cp, bool blank) {
  FinBounds b = {0};
  bool found = fin_bounds(face, cp, &b);
  size_t pixels = (size_t)b.width * b.height;
  size_t needed = (pixels + 3) / 4;
  if (needed > sizeof raster) {
    fprintf(stderr, "U+%04X at %u px (flags %u) needs %zu bytes. CrossPoint's canvas holds %zu.\n",
            cp, face.pixels, face.flags, needed, sizeof raster);
    exit(EXIT_FAILURE);
  }
  int n = fin_draw(face, cp, raster, sizeof raster);
  unsigned ink = 0, mixed = 0;
  if (n > 0 && (size_t)n == needed) {
    for (int i = 0; i < n; ++i) {
      ink |= raster[i];
      mixed |= raster[i] ^ (raster[i] >> 1);
    }
  }
  unsigned pad = (unsigned)((4 - pixels % 4) % 4) * 2;
  if (!found || n < 0 || (size_t)n != needed || (n == 0) != blank || (n && !ink) ||
      (n && (raster[n - 1] & ((1u << pad) - 1))) || ((face.flags & FIN_MONO) && (mixed & 0x55))) {
    fprintf(stderr, "Invalid %s mask U+%04X / family %u / flags %u / %u px / %d bytes\n",
            face.pack ? "installed" : "built-in", cp, face.family, face.flags, face.pixels, n);
    exit(EXIT_FAILURE);
  }
  return (unsigned)n;
}

#ifdef FIT_ALL_SIZES
static const uint8_t sizes[] = {17, 19, 21, 23, 25, 27, 29, 31, 33, 35, 38, 40, 42, 44, 46};
static unsigned frames, spaces, peak;

static void check_sizes(FinFace face, uint32_t cp) {
  const bool blank = !face.pack && blank_code(cp);
  for (unsigned i = 0; i < sizeof sizes; ++i) {
    face.pixels = sizes[i];
    unsigned n = check_mask(face, cp, blank);
    if (n > peak) peak = n;
    if (!n) ++spaces;
    ++frames;
  }
}

static void all_sizes(void) {
  for (unsigned f = 0; f < FIN_FAMILY_COUNT; ++f) {
    const unsigned before = frames;
    for (unsigned flags = 0; flags < 8; ++flags) {
      FinFace face = {.family = f, .flags = flags, .pixels = sizes[0]};
      const unsigned prior = spaces, first = frames;
      uint64_t hash = UINT64_C(14695981039346656037);
      for (uint32_t cp = 0; cp <= 0x10ffff; ++cp) {
        if (!fin_face_covers(face, cp)) continue;
        assert(fin_advance(face, cp) >= 0);
        hash = add_code(hash, cp);
        check_sizes(face, cp);
      }
      assert(hash == mapping_hash);
      assert(frames - first == (41503 + 5711 + 5) * sizeof sizes);
      assert(spaces - prior == 22 * sizeof sizes);
    }
    printf("Family %u: %u renders across %zu sizes\n", f, frames - before, sizeof sizes);
    fflush(stdout);
  }
  printf("Built-in checks: %u renders, %u spaces and controls, %u bytes peak mask\n",
         frames, spaces, peak);
}
#endif

static unsigned draw(FinFace face, uint32_t cp) {
  unsigned bytes = check_mask(face, cp, false);
  assert(fin_draw(face, cp, raster, bytes - 1) == -1);
  return bytes;
}

// At menu size one thin crossbar can distinguish two characters.
static void distinct(FinFace face, unsigned a, unsigned b, uint8_t secondRegion) {
  uint8_t original[sizeof(raster)];
  unsigned n = draw(face, a);
  memcpy(original, raster, n);
  face.region = secondRegion;
  unsigned second = draw(face, b);
  assert(n != second || memcmp(original, raster, n) != 0);
}

#ifdef FIT_HINTED_UI
static bool ink(unsigned i) { return (raster[i / 4] >> (6 - 2 * (i % 4))) & 3; }

static void hinted_ui(void) {
  for (unsigned px = 15; px <= 46; ++px) {
    for (unsigned bold = 0; bold <= 1; ++bold) {
      FinFace f = {.family = FIN_NOTO_SANS, .pixels = px, .flags = FIN_MONO | bold};
      // Both upright stems follow the width measured in the reference TTFs.
      const unsigned stem = bold ? (px + 3) / 6 : (5 * px + 18) / 36;
      for (const char* c = "FP"; *c; ++c) {
        FinBounds b;
        assert(fin_bounds(f, *c, &b) && b.width > stem && b.height >= 10);
        draw(f, *c);
        for (unsigned y = 0; y < b.height; ++y) {
          for (unsigned x = 0; x < stem; ++x) assert(ink(y * b.width + x));
        }
        assert(!ink((b.height - 1) * b.width + stem));
        if (*c == 'P') assert(!ink((b.height / 3) * b.width + b.width / 2));
      }
      // The dot must stay separate even in the fi ligature.
      const unsigned dotted[] = {'i', 'j', 0xfb01};
      for (unsigned i = 0; i < sizeof dotted / sizeof *dotted; ++i) {
        FinBounds b;
        assert(fin_bounds(f, dotted[i], &b) && b.width >= 2);
        draw(f, dotted[i]);
        unsigned runs = 0;
        bool prev = false;
        for (unsigned y = 0; y < b.height; ++y) {
          const bool on = ink(y * b.width + b.width - 2);
          if (on && !prev) ++runs;
          prev = on;
        }
        assert(runs == 2);
      }
      distinct(f, 0x1eb1, 0x1eb3, FIN_DEFAULT);
      assert(fin_kern(f, 'A', 'V') == -40 && fin_kern(f, 'K', ':') == 0);
      for (unsigned d = '1'; d <= '9'; ++d) assert(fin_advance(f, d) == fin_advance(f, '0'));
    }
  }
  // Probe sizes outside the fitting range. The model and metrics stay the same.
  FinFace small = {.family = FIN_NOTO_SANS, .pixels = 13, .flags = FIN_MONO};
  FinFace large = small;
  large.pixels = 64;
  FinBounds a, b;
  assert(fin_bounds(small, 'P', &a) && fin_bounds(large, 'P', &b));
  assert(fin_advance(small, 'P') == fin_advance(large, 'P'));
  assert(b.width > 4 * a.width && b.height > 4 * a.height);
  draw(small, 'P');
  draw(large, 'P');
}
#endif

#ifdef FIT_REGIONAL
static void regional(void) {
  FinFace sans = {.family = FIN_NOTO_SANS, .pixels = 25};
  FinFace serif = {.family = FIN_MERRIWEATHER, .pixels = 25};
  distinct(sans, 0x623b, 0x623b, FIN_JAPANESE);  // 戻
  sans.region = FIN_JAPANESE;
  distinct(sans, 0x56fd, 0x56ef, FIN_JAPANESE);  // 国 / 囯

  // Hangul follows the family even when the surrounding book is in another language.
  assert(fin_advance(sans, 0xd0c0) == 920 && fin_advance(serif, 0xd0c0) == 966);
  for (unsigned px = 17; px <= 46; ++px) {
    sans.pixels = serif.pixels = px;
    distinct(serif, 0xd0c0, 0xb2e4, FIN_DEFAULT);  // 타 / 다
    uint8_t regular[sizeof raster];
    unsigned bytes = draw(sans, 0xd55c);
    memcpy(regular, raster, bytes);
    unsigned second = draw(serif, 0xd55c);
    assert(second != bytes || memcmp(regular, raster, bytes));
  }
}
#endif

static void builtin(void) {
  assert(!fin_covers(65));
  assert(fin_open() && fin_open());
#ifdef FIT_REGIONAL
  regional();
#endif
#ifdef FIT_HINTED_UI
  hinted_ui();
#endif
  FinFace face = {.family = FIN_INTER, .pixels = 29};
  assert(!fin_covers(0x110000) && !fin_covers(0xd800) && !fin_covers(0x84e00));
  assert(!fin_covers(16) && !fin_covers(20));
  assert(!fin_ligature((FinFace){.family = FIN_INTER}, 0xfb01));
  assert(fin_ligature((FinFace){.family = FIN_LITERATA}, 0xfb01));
  assert(!fin_ligature((FinFace){.family = FIN_LITERATA}, 0xfb05));
  assert(!fin_bounds(face, 0x10ffff, &(FinBounds){0}));
  assert(fin_advance(face, 0x10ffff) == -1);
  assert(fin_draw(face, 32, NULL, 0) == 0);
  assert(fin_kern(face, 'A', 'V') < 0);
  int x, y;
  assert(fin_anchor(0x5d0, 0x5b8, &x, &y));
  assert(!fin_anchor('A', 'V', &x, &y));
  FinFace menu = {.family = FIN_NOTO_SANS, .pixels = 17, .flags = FIN_MONO};
  distinct(menu, 0x233, 0x1ef9, FIN_DEFAULT);
  menu.family = FIN_ATKINSON;
  distinct(menu, 0x232, 0x1ef8, FIN_DEFAULT);
  menu.family = FIN_NOTO_SANS;
  distinct(menu, 0x571f, 0x4e04, FIN_DEFAULT);
  distinct(menu, 0x665d, 0x756b, FIN_DEFAULT);
  distinct((FinFace){.family = FIN_INTER, .pixels = 21, .flags = FIN_BOLD}, 0x665d, 0x756b, FIN_DEFAULT);
  // Two different layout forms must survive a small grayscale rendering.
  distinct((FinFace){.family = FIN_INTER, .pixels = 17}, 0xf0af8, 0xf0b04, FIN_DEFAULT);
  menu.region = FIN_TRADITIONAL;
  menu.flags |= FIN_ITALIC;
  distinct(menu, 0x9aee, 0x9aee, FIN_JAPANESE);
  assert(fin_advance(face, 0x3001) == 1000);
  assert(fin_advance(face, 0xff0c) == 1000);
  assert(fin_covers(0x20ef9) && fin_advance(face, 0x20ef9) == 1000);
  draw(face, 0x20ef9);
  uint64_t hash = UINT64_C(14695981039346656037);
  unsigned visible = 0, layout = 0, blank = 0;
  for (uint32_t cp = 0; cp <= 0x10ffff; ++cp) {
    if (!fin_covers(cp)) continue;
    assert(fin_advance(face, cp) >= 0);
    if (cp >= 0xf0000)
      ++layout;
    else if (cp != 0xad && cp != 0xfeff && cp - 0x200bu >= 3)
      ++visible;
    hash = add_code(hash, cp);
    if (!check_mask(face, cp, blank_code(cp))) ++blank;
  }
  assert(hash == mapping_hash);
  assert(visible == 41503 && layout == 5711 && blank == 22);
  printf("%u public mappings, %u internal codes, %u blank outputs, %u families\n",
         visible, layout, blank, FIN_FAMILY_COUNT);
  for (int f = 0; f < FIN_FAMILY_COUNT; ++f) {
    face.family = (uint8_t)f;
    for (unsigned flags = 0; flags < 8; ++flags) {
      face.flags = flags;
      face.pixels = (flags & FIN_MONO) ? 17 : 46;
      const unsigned letters[] = {'A',   '9',    0x1ebf, 0x22c,  0x231,  0x05d0,
                                  0x905, 0x102a, 0x4e00, 0x9fff, 0xac00, 0xd7a3};
      for (unsigned i = 0; i < sizeof(letters) / sizeof(*letters); ++i) draw(face, letters[i]);
      for (int r = FIN_DEFAULT; r <= FIN_KOREAN; ++r) {
        face.region = r;
        draw(face, 0x9aa8);
      }
    }
  }
}

static void rehash(size_t n) {
  uint32_t tag = 2166136261u;
  for (size_t i = 16; i < n; ++i) tag = (tag ^ blob[i]) * 16777619u;
  tag |= 1;
  for (int j = 0; j < 4; ++j) blob[12 + j] = tag >> (8 * j);
}

static void pack(const char* path, bool bold) {
  FILE* file = fopen(path, "rb");
  assert(file);
  size_t n = fread(blob, 1, sizeof(blob), file);
  fclose(file);
  assert(n && n <= FIN_PACK_LIMIT);
  FinPack selected;
  assert(!fin_pack_open(&selected, blob, n - 1));
  assert(fin_pack_open(&selected, blob, n));
  assert(selected.styles == (bold ? 3 : 1));
  FinFace face = {.family = FIN_NOTO_SANS, .pixels = 29, .pack = &selected};
  assert(fin_advance(face, ' ') == 333);
  const int adjustment = bold ? -70 : -80;
  assert(fin_kern(face, 'A', 'V') == adjustment);
  assert(fin_kern(face, 0x1ea0, 0x1e7c) == adjustment);
  FinFace built_in = face;
  built_in.pack = NULL;
#ifdef FIT_REGIONAL
  // The two-style fixture requests serif even though the host face is sans.
  assert(selected.serif == bold);
  FinFace korean = built_in;
  korean.family = selected.serif ? FIN_MERRIWEATHER : FIN_NOTO_SANS;
  assert(fin_advance(face, 0xd55c) == fin_advance(korean, 0xd55c));
  uint8_t expected[sizeof raster];
  unsigned bytes = draw(korean, 0xd55c);
  memcpy(expected, raster, bytes);
  unsigned rendered = draw(face, 0xd55c);
  assert(rendered == bytes && !memcmp(expected, raster, bytes));
#endif
  assert(fin_kern(built_in, 'A', 0x2019) < 0);
  assert(fin_kern(face, 'A', 0x2019) == 0);
  assert(fin_kern(built_in, 0x05d0, 0x05e6) < 0);
  assert(fin_kern(face, 0x05d0, 0x05e6) == fin_kern(built_in, 0x05d0, 0x05e6));
  for (unsigned flags = 0; flags < 4; ++flags) {
    face.flags = flags;
    const unsigned style = bold ? flags & 1 : 0;
    for (unsigned cp = 33; cp < 127; ++cp) {
      Field field;
      assert(field_generate(&selected.projection, 0x120000 + style * 0x4000 + cp, &field) == 1);
      static const int scales[] = {17, 16, 18, 15, 19, 14, 20, 21, 22, 23, 13, 24,
                                   31, 26, 28, 40, 33, 35, 43, 37, 30, 25, 27, 12};
      assert(field.grid == (bold ? scales[(cp - 33) % 24] : 17));
      assert(field.w == 7 && field.h == 9 && field.x == 1 && field.y == -9);
      for (int i = 1; i < 6; ++i) assert(active(&field, i, 2) == !!(cp & (1u << i)));
      assert(active(&field, 5, 7) == !!style);
      static const int wide[] = {1023, 2047, 2048, 3070};
      if (cp >= 123) assert(field.advance == wide[cp - 123]);
      assert(fin_advance(face, cp) == field.advance + (!bold && (flags & FIN_BOLD) ? 20 : 0));
      draw(face, cp);
    }
    draw(face, 0x9aa8);
    draw(face, 0x905);
    draw(face, 0x1ebf);
  }
  uint8_t prefix[FIN_PACK_HEADER];
  memcpy(prefix, blob, sizeof(prefix));
  blob[16] ^= 2;
  assert(!fin_pack_bind(&selected, prefix, blob + 16, n));
  blob[16] ^= 2;
  blob[n - 1] ^= 1;
  assert(!fin_pack_open(&selected, blob, n));
  blob[n - 1] ^= 1;
  // Invalid prefix lengths, scale indexes and references must fail even with a good checksum.
  const size_t scale = FIN_PACK_HEADER + 32 + 2 * 4 * 31;
  const uint8_t saved = blob[scale];
  const uint8_t invalid[] = {1, (7 << 5) | 1, (1 << 5) | 31, (1 << 5)};
  for (size_t i = 0; i < sizeof(invalid); ++i) {
    blob[scale] = invalid[i];
    rehash(n);
    assert(!fin_pack_open(&selected, blob, n));
  }
  blob[scale] = saved;
  // The one-level pack must never jump into another decision.
  const size_t node = scale + 64;
  blob[node + 1] = 1;
  rehash(n);
  assert(!fin_pack_open(&selected, blob, n));
  blob[node + 1] = 0;
  blob[32 + 32] = blob[32 + 33] = 0;
  rehash(n);
  assert(!fin_pack_open(&selected, blob, n));
}

static void custom(const char *path) {
  FILE *input = fopen(path, "rb");
  assert(input);
  size_t bytes = fread(blob, 1, sizeof(blob), input);
  assert(feof(input) && !ferror(input));
  fclose(input);
  FinPack learned = {0};
  assert(fin_pack_open(&learned, blob, bytes));
  FinFace face = {.family = FIN_INTER, .pixels = 25, .pack = &learned};
  unsigned total = 0;
  for (unsigned style = 0; style < 4; ++style) {
    if (!(learned.styles & (1u << style))) continue;
    face.flags = style;
    unsigned forms = 0;
    for (uint32_t cp = 33; cp < 0x4000; ++cp) {
      uint32_t key = 0x120000 + style * 0x4000 + cp;
      if (!field_has(&learned.projection, key)) continue;
      Field field;
      assert(field_generate(&learned.projection, key, &field) == 1);
      assert(fin_face_covers(face, cp));
      assert(fin_advance(face, cp) == field.advance);
      draw(face, cp);
#ifdef FIT_ALL_SIZES
      check_sizes(face, cp);
      FinFace mono = face;
      mono.flags |= FIN_MONO;
      check_sizes(mono, cp);
#endif
      ++forms;
    }
    assert(forms > 0);
    total += forms;
    // Joining and CJK text still come from shared firmware weights.
    draw(face, 0x05d0);
    draw(face, 0x0628);
    draw(face, 0x0905);
    draw(face, 0x4e00);
    draw(face, 0xd7a3);
  }
  printf("Custom family verified: %u forms, %zu bytes\n", total, bytes);
}

int main(int argc, char** argv) {
  assert(argc == 3 || argc == 4);
  builtin();
#ifdef FIT_ALL_SIZES
  all_sizes();
#endif
  pack(argv[1], false);
  pack(argv[2], true);
  if (argc == 4) custom(argv[3]);
  puts("C11 decoder checks passed");
}

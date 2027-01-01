#include "FreeInkNeural.h"

#include <string.h>

#include "FreeInkNeuralData.inc"
#include "coverage.h"
#include "gpos_shaper.h"
#include "han/pen_bytes.h"
#include "han/ribbon.h"
#include "hangul.h"
#include "regions.h"

static struct {
  FieldModel books;
  GposTable marks;
#ifdef FIN_HINTED_UI
  FieldModel menu;
  GposTable menuPairs;
#endif
  SNModel han;
  FIHangul hangul;
#ifdef FIN_SERIF_HANGUL
  FIHangul hangulSerif;
#endif
  bool ready;
} model;

// These stages never run together. Measurement of advances uses none of this memory.
static struct {
  union {
    struct {
      VectorPath path;
      union {
        Paint scan;
        SNDrawing strokes;
        KrpWorkspace placement;
      } temp;
    };
    struct {
      Composition comp;
      EdgeWorkspace workspace;
    };
  };
  bool field;
  unsigned fieldFlags;
  FinFace face;
  uint32_t scalar, checksum;
  Region bounds;
  bool valid;
} glyph;

bool fin_open(void) {
  if (model.ready) return true;
#ifdef FIN_SERIF_HANGUL
  if (!krp_open(&model.hangulSerif, HANGUL_SERIF, sizeof(HANGUL_SERIF))) return false;
#endif
#ifdef FIN_HINTED_UI
  if (!field_open(&model.menu, MENU, sizeof(MENU), true) ||
      !gpos_open(&model.menuPairs, MENU_PAIRS, sizeof(MENU_PAIRS))) {
    return false;
  }
#endif
  model.ready = field_open(&model.books, BOOKS, sizeof(BOOKS), false) &&
                gpos_open(&model.marks, MARKS, sizeof(MARKS)) && model.marks.num_fonts == FIN_FAMILY_COUNT &&
                krp_open(&model.hangul, HANGUL, sizeof(HANGUL)) && sn_open(&model.han, HAN, sizeof(HAN));
  return model.ready;
}

static bool hangul(uint32_t cp) { return cp - 0xac00u < 11172; }
static bool han(uint32_t cp) { return cp - 0x4e00u < 20992; }
static bool allowed(uint32_t cp) {
  // Reserve the internal regional responses. Only the selected book language addresses them.
  return model.ready && cp >= 32 && cp <= 0x10ffff && cp - 0x80000u >= 0x40000;
}

static unsigned style(FinFace face) { return face.flags & (FIN_BOLD | FIN_ITALIC); }
static bool is_serif(FinFace face) { return face.pack ? face.pack->serif : face.family >= FIN_LITERATA; }

static unsigned available(const FinPack* pack, unsigned requested) {
  if (pack->styles & (1u << requested)) return requested;
  if ((requested & FIN_BOLD) && (pack->styles & 2)) return FIN_BOLD;
  if ((requested & FIN_ITALIC) && (pack->styles & 4)) return FIN_ITALIC;
  return 0;
}

static int whitespace(FinFace face, uint32_t cp) {
  static const uint16_t spaces[FIN_FAMILY_COUNT][4] = {
      {280, 313, 280, 313}, {281, 237, 281, 237}, {260, 260, 260, 260}, {283, 278, 283, 278}, {236, 236, 236, 236},
      {200, 200, 190, 190}, {193, 180, 187, 176}, {235, 236, 190, 190}, {198, 174, 169, 150}, {220, 220, 200, 200}};
  if (cp == 32 || cp == 160)
    return face.pack ? face.pack->spaces[available(face.pack, style(face))] : spaces[face.family][style(face)];
  if (cp == 0x3000) return 1000;
  if (cp == 0xad || cp - 0x200bu < 3 || cp == 0xfeff) return 0;
  if (cp >= 0xf0000 && cp < 0xf2000) {
    // Layout tokens for spaces and zero-width controls in the Indic shaper.
    switch (cp) {
      case 0xf0001:
        return 260;
      case 0xf0283:
        return 0;
      case 0xf0318:
        return 260;
      case 0xf0501:
        return 0;
      case 0xf0550:
        return 260;
      case 0xf063d:
        return 299;
      case 0xf08c5:
        return 0;
      case 0xf0918:
        return 258;
      case 0xf0b50:
        return 260;
      case 0xf0bfd:
        return 283;
      case 0xf0ed8:
        return 288;
      case 0xf107d:
        return 309;
      case 0xf118c:
        return 0;
      case 0xf1191:
        return 500;
    }
  }
  return -1;
}

enum { FIRST_FACE = 0x120000u, FACE_STEP = 0x4000u };
static uint32_t key(unsigned family, unsigned styleId, uint32_t cp) {
  return FIRST_FACE + FACE_STEP * (family * 4 + styleId) + cp;
}

typedef struct {
  const FieldModel* net;
  uint32_t input;
  unsigned synthetic;
} Response;

// Five otherwise unused inputs in each Latin style cover ff, fi, fl, ffi and ffl.
// A literal presentation form still renders with the common model when needed.
static uint32_t ligature_input(uint32_t cp) { return 16 + (cp - 0xfb00u); }

bool fin_ligature(FinFace face, uint32_t cp) {
  return model.ready && !face.pack && cp - 0xfb00u < 5 && face.family < FIN_FAMILY_COUNT &&
         field_has(&model.books, key(face.family, 0, ligature_input(cp)));
}

#ifdef FIN_HINTED_UI
// Size only enters the rasterizer. Each weight has one input per character.
static uint32_t menu_input(FinFace face, uint32_t cp) {
  if ((face.flags & ~FIN_BOLD) != FIN_MONO || face.family != FIN_NOTO_SANS || face.pack || cp > 0xffff) return 0;
  const uint32_t input = FIRST_FACE + (style(face) << 16) + cp;
  return field_has(&model.menu, input) ? input : 0;
}
#endif

static Response select_response(FinFace face, uint32_t cp) {
#ifdef FIN_HINTED_UI
  const uint32_t menu = menu_input(face, cp);
  if (menu) return (Response){&model.menu, menu, 0};
#endif
  const unsigned request = style(face);
  if (cp - 0xfb00u < 5 && fin_ligature(face, cp)) {
    const unsigned native = face.family == FIN_ALEF ? request & FIN_BOLD : request;
    return (Response){&model.books, key(face.family, native, ligature_input(cp)), request & ~native};
  }
  if (cp < FACE_STEP) {
    if (face.pack) {
      const unsigned s = available(face.pack, request);
      const uint32_t id = key(0, s, cp);
      if (field_has(&face.pack->projection, id)) return (Response){&face.pack->projection, id, request & ~s};
    }
    const unsigned s = face.family == FIN_ALEF ? request & FIN_BOLD : request;
    uint32_t id = key(face.family, s, cp);
    if (field_base(&model.books, id) >= 0) return (Response){&model.books, id, request & ~s};
    if (face.family != FIN_INTER) {
      id = key(FIN_INTER, request, cp);
      if (field_base(&model.books, id) >= 0) return (Response){&model.books, id, 0};
    }
  }
  return (Response){&model.books, cp, request};
}

bool fin_covers(uint32_t cp) {
  return allowed(cp) && (han(cp) || hangul(cp) || whitespace((FinFace){0}, cp) >= 0 ||
                         (cp < FACE_STEP && field_base(&model.books, key(FIN_INTER, 0, cp)) >= 0) ||
                         field_base(&model.books, cp) >= 0);
}

bool fin_face_covers(FinFace face, uint32_t cp) {
  if (!allowed(cp) || face.family >= FIN_FAMILY_COUNT) return false;
  if (fin_covers(cp)) return true;
  const Response r = select_response(face, cp);
  return field_base(r.net, r.input) >= 0;
}

static int weight(unsigned flags) { return (flags & FIN_BOLD) ? 20 : 0; }

int fin_advance(FinFace face, uint32_t cp) {
  if (!allowed(cp) || face.family >= FIN_FAMILY_COUNT) return -1;
  if (han(cp)) return 1000;
  if (hangul(cp)) {
#ifdef FIN_SERIF_HANGUL
    if (is_serif(face)) return 966;
#endif
    return 920 + weight(face.flags);
  }
  const int space = whitespace(face, cp);
  if (space >= 0) return space;
  const Response r = select_response(face, cp);
  const int base = field_base(r.net, r.input);
  if (base < 0) return -1;
  const int advance = field_advance(r.net, base, r.input);
  // Shared measurements are quantized in steps of three. Keep a full
  // cell for CJK signs, kana and extra Han even when widening the ink.
  if (advance == 999 && (cp - 0x2460u < 0xa0 || cp - 0x2e80u < 0x7180 || cp - 0xf900u < 0x200 || cp - 0xfe10u < 0x1f0 ||
                         cp - 0x20000u < 0x20000))
    return 1000;
  return advance > 0 && advance <= 3072 ? advance + weight(r.synthetic) : advance ? -1 : 0;
}

int fin_kern(FinFace face, uint32_t left, uint32_t right) {
  if (!model.ready || face.family >= FIN_FAMILY_COUNT) return 0;
#ifdef FIN_HINTED_UI
  if (menu_input(face, left) && menu_input(face, right)) return gpos_kern(&model.menuPairs, 0, left, right);
#endif
  if (face.pack) {
    const unsigned s = available(face.pack, style(face));
    const bool has_left = left < FACE_STEP && field_has(&face.pack->projection, key(0, s, left));
    const bool has_right = right < FACE_STEP && field_has(&face.pack->projection, key(0, s, right));
    if (has_left != has_right) return 0;
    if (has_left) return gpos_kern(&face.pack->pairs, s, left, right);
  }
  return gpos_kern(&model.marks, face.family, left, right);
}

bool fin_anchor(uint32_t base, uint32_t mark, int* dx, int* dy) {
  return model.ready && gpos_mark_offset(&model.marks, base, mark, dx, dy);
}

static int32_t isqrt32(uint32_t x) {
  uint32_t res = 0, bit = 1u << 30;
  while (bit > x) bit >>= 2;
  while (bit) {
    if (x >= res + bit) {
      x -= res + bit;
      res = (res >> 1) + bit;
    } else {
      res >>= 1;
    }
    bit >>= 2;
  }
  return (int32_t)res;
}

static void apply_style(VectorPath* path, int weight_em, int hv_contrast_q10, int slant_q10) {
  if (!path || (!weight_em && !slant_q10)) return;
  if (weight_em > 0) {
    // Widen a contour in place, retaining just the first and previous original points.
    int wy = (weight_em * (1024 - hv_contrast_q10) + 512) >> 10;
    uint16_t base = 0;
    for (uint16_t c = 0; c < path->strokes; ++c) {
      uint16_t n = path->kind[c] - 1;
      if (n < 3) {
        base = (uint16_t)(base + n);
        continue;
      }
      int first_x = path->x[base] >> 1, first_y = path->y[base];
      int prev_x = path->x[base + n - 1] >> 1, prev_y = path->y[base + n - 1];
      for (uint16_t i = 0; i < n; ++i) {
        int cur_x = path->x[base + i] >> 1;
        int cur_y = path->y[base + i];
        int on = path->x[base + i] & 1;
        int next_x = (i + 1 == n) ? first_x : (path->x[base + i + 1] >> 1);
        int next_y = (i + 1 == n) ? first_y : path->y[base + i + 1];

        int dx1 = cur_x - prev_x, dy1 = cur_y - prev_y;
        int dx2 = next_x - cur_x, dy2 = next_y - cur_y;
        int32_t l1 = isqrt32((uint32_t)(dx1 * dx1 + dy1 * dy1));
        int32_t l2 = isqrt32((uint32_t)(dx2 * dx2 + dy2 * dy2));
        if (l1 < 1) l1 = 1;
        if (l2 < 1) l2 = 1;
        int atx = ((dx1 * 1024) / l1 + (dx2 * 1024) / l2) >> 1;
        int aty = ((dy1 * 1024) / l1 + (dy2 * 1024) / l2) >> 1;
        int32_t alen = isqrt32((uint32_t)(atx * atx + aty * aty));
        int nx = 0, ny = 0;
        if (alen > 0) {
          nx = (-aty * 1024) / alen;
          ny = (atx * 1024) / alen;
        }
        int ex = cur_x + ((nx * weight_em + 512) >> 10) + (weight_em >> 1);
        int ey = cur_y + ((ny * wy + 512) >> 10);
        path->x[base + i] = (int16_t)(ex * 2 + on);
        path->y[base + i] = (int16_t)ey;
        prev_x = cur_x;
        prev_y = cur_y;
      }
      base = (uint16_t)(base + n);
    }
  }

  if (slant_q10) {
    for (uint16_t i = 0; i < path->points; ++i) {
      int ex = path->x[i] >> 1;
      int ey = path->y[i];
      int on = path->x[i] & 1;
      ex += (ey * slant_q10 + 512) >> 10;
      path->x[i] = (int16_t)(ex * 2 + on);
    }
  }
}

static unsigned regional_form(uint32_t cp, unsigned region) {
  if (region == FIN_DEFAULT || region > FIN_KOREAN) return 0;
  const unsigned page = (cp - 0x4e00u) >> 9;
  const unsigned code = cp & 511;
  unsigned lo = regional_pages[page], hi = regional_pages[page + 1];
  while (lo < hi) {
    const unsigned mid = (lo + hi) / 2;
    const unsigned value = regional_entries[mid];
    if ((value >> 7) < code)
      lo = mid + 1;
    else if ((value >> 7) > code)
      hi = mid;
    else {
      unsigned forms = regional_forms[value & 127];
      unsigned form = (forms >> (3 * (region - 1))) & 7;
      if (form && (forms & (1u << (form + 11)))) form |= 8;
      return form;
    }
  }
  return 0;
}

#ifdef FIN_HINTED_UI
// Exclusive field mode, outside the weight, slant, mono and serif bits.
enum { FIELD_HINTED = 16 };

// Menu fields use the same pitch codes as books, shifted to finer design grids.
enum { MENU_GRID_OFFSET = 16 };

static int menu_scale(int units, int pixels, int grid) {
  const int bias = units < 0 ? -grid / 2 : grid / 2;
  return (units * pixels + bias) / grid;
}

static bool menu_prepare(uint32_t input, FinFace face) {
  Field* f = &glyph.comp.parts[0];
  if (field_generate(&model.menu, input, f) != 1) return false;
  if ((unsigned)f->w > sizeof(glyph.workspace.prefix) / sizeof(*glyph.workspace.prefix)) return false;
  f->grid += MENU_GRID_OFFSET;
  // Snap both sides of the baseline independently. Keep one pixel before each letter.
  const int x = menu_scale(f->x, face.pixels, f->grid);
  const int y = menu_scale(f->y, face.pixels, f->grid);
  const int bottom = menu_scale(f->y + f->h, face.pixels, f->grid);
  const int width = menu_scale(f->w, face.pixels, f->grid);
  glyph.bounds = (Region){x > 0 ? x : 1, y, width > 0 ? width : 1, bottom > y ? bottom - y : 1};
  return true;
}

static void menu_draw(uint8_t* out, unsigned bytes) {
  const Field* f = &glyph.comp.parts[0];
  const Region box = glyph.bounds;
  const int px = glyph.face.pixels;
  const unsigned threshold = (f->grid * f->h + 1) / 2;
  uint32_t* row = glyph.workspace.prefix;
  unsigned peak = 0, best = 0;
  memset(out, 0, bytes);
  for (int y = 0; y < box.h; ++y) {
    // Integrate the source rows that intersect this output row.
    memset(row, 0, f->w * sizeof(*row));
    int top = y * f->h;
    const int bottom = top + f->h;
    for (int line = top / box.h; top < bottom; ++line) {
      int stop = (line + 1) * box.h;
      if (stop > bottom) stop = bottom;
      unsigned bit = line * f->w;
      for (int k = 0; k < f->w; ++k, ++bit) {
        if (f->bits[bit >> 3] & (1u << (bit & 7))) row[k] += stop - top;
      }
      top = stop;
    }

    // A common horizontal scale keeps equal stems the same weight.
    int at = 0, col = 0;
    for (int x = 0; x < box.w; ++x) {
      const int right = (x + 1) * f->grid;
      unsigned sum = 0;
      while (at < right && col < f->w) {
        const int edge = (col + 1) * px;
        const int stop = edge < right ? edge : right;
        sum += (stop - at) * row[col];
        if (stop == edge) ++col;
        at = stop;
      }
      const unsigned i = y * box.w + x;
      if (sum > peak) {
        peak = sum;
        best = i;
      }
      if (sum >= threshold) out[i >> 2] |= 0xc0u >> (2 * (i & 3));
    }
  }
  // A tiny mark may cover less than half of every pixel.
  if (peak < threshold) out[best >> 2] |= 0xc0u >> (2 * (best & 3));
}
#endif

static bool field_prepare(const FieldModel* net, uint32_t input, FinFace face, unsigned synthetic) {
#ifdef FIN_HINTED_UI
  if (net == &model.menu) {
    glyph.fieldFlags = FIELD_HINTED;
    glyph.field = menu_prepare(input, face);
    return glyph.field;
  }
#endif
  glyph.fieldFlags = synthetic | (face.flags & FIN_MONO);
  glyph.field = field_layout(net, input, &glyph.comp, face.pixels, synthetic, &glyph.bounds);
  if (glyph.field && net->installed && face.pack->serif) glyph.comp.parts[0].scalar += 20 * FACE_STEP;
  return glyph.field;
}

static bool draw_han(FinFace face, uint32_t cp, bool serif) {
  const unsigned form = regional_form(cp, face.region);
  SNDrawing* strokes = &glyph.temp.strokes;
  if (form) {
    uint32_t input = 0x80000 + ((form & 7) - 1) * 0x10000 + cp;
    if (form & 8) return field_prepare(&model.books, input, face, style(face) | (serif ? FIELD_SERIF : 0));
    if (!sn_variant(&model.han, SN_BASE + (form - 1) * 0x24000 + cp, strokes)) return false;
  } else if (!sn_infer(&model.han, cp, strokes))
    return false;
  SNStyle pen = {.serif = serif ? 64 : 0,
                 .bold = weight(face.flags) ? 64 : 0,
                 .slant = (face.flags & FIN_ITALIC) ? 11 : 0,
                 .px = face.pixels,
                 .mono = (face.flags & FIN_MONO) != 0, .local = form != 0};
  return sn_outline(&model.han, pen_weights, sizeof(pen_weights), strokes, pen, &glyph.path);
}

static bool outline(FinFace face, uint32_t cp) {
  const bool serif = is_serif(face);
  if (han(cp)) return draw_han(face, cp, serif);
  unsigned flags = style(face);
  if (hangul(cp)) {
    const FIHangul* bank = &model.hangul;
#ifdef FIN_SERIF_HANGUL
    if (serif) bank = &model.hangulSerif;
#endif
    if (!krp_draw(bank, cp, &glyph.path, &glyph.temp.placement)) return false;
  } else {
    const Response r = select_response(face, cp);
    return field_prepare(r.net, r.input, face, r.synthetic);
  }
  int amount = weight(flags);
  // Keep the gaps between Hangul strokes open on small monochrome screens.
  if (amount && (face.flags & FIN_MONO) && face.pixels < 22) amount = face.pixels < 20 ? 6 : 18;
  if (flags) apply_style(&glyph.path, amount, serif ? 560 : 140, (flags & FIN_ITALIC) ? 180 : 0);
  return true;
}

static bool prepare(FinFace face, uint32_t cp) {
  if (!allowed(cp) || !face.pixels || face.family >= FIN_FAMILY_COUNT) return false;
  uint32_t checksum = face.pack ? face.pack->checksum : 0;
  if (glyph.valid && cp == glyph.scalar && checksum == glyph.checksum && glyph.face.family == face.family &&
      glyph.face.pixels == face.pixels && glyph.face.flags == face.flags && glyph.face.region == face.region)
    return true;
  glyph.valid = false;
  glyph.field = false;
  if (whitespace(face, cp) >= 0) {
    glyph.bounds = (Region){0};
  } else if (!outline(face, cp) || (!glyph.field && !scan_bounds(&glyph.path, face.pixels, 0, 0, &glyph.bounds))) {
    return false;
  }
  glyph.scalar = cp;
  glyph.face = face;
  glyph.face.pack = NULL;
  glyph.checksum = checksum;
  glyph.valid = true;
  return true;
}

bool fin_bounds(FinFace face, uint32_t cp, FinBounds* box) {
  if (!box) return false;
  // Words and page labels are measured with a space. Keep the preceding glyph ready.
  if (cp == 32 || cp == 160) {
    if (!model.ready || !face.pixels || face.family >= FIN_FAMILY_COUNT) return false;
    *box=(FinBounds){0};
    return true;
  }
  if (!prepare(face, cp)) return false;
  Region b = glyph.bounds;
  *box = (FinBounds){b.x, b.y, b.w, b.h};
  return true;
}

int fin_draw(FinFace face, uint32_t cp, uint8_t* out, size_t capacity) {
  if (cp == 32 || cp == 160) {
    return (model.ready && face.pixels && face.family < FIN_FAMILY_COUNT) ? 0 : -1;
  }
  if (!prepare(face, cp)) return -1;
  const Region b = glyph.bounds;
  const unsigned bytes = ((unsigned)b.w * b.h + 3) / 4;
  if (!bytes) return 0;
  if (!out || bytes > capacity) return -1;
#ifdef FIN_HINTED_UI
  if (glyph.field && glyph.fieldFlags == FIELD_HINTED) {
    menu_draw(out, bytes);
    return (int)bytes;
  }
#endif
  if (glyph.field) return field_render(&glyph.comp, &b, face.pixels, glyph.fieldFlags, out, bytes, &glyph.workspace);
  const bool mono = face.flags & FIN_MONO;
  if (!scan_ready(&glyph.path, face.pixels, 0, 0, out, bytes, &glyph.bounds, &glyph.temp.scan, mono)) return -1;
  if (mono) {
    for (unsigned i = 0; i < bytes; ++i) {
      unsigned bits = out[i] & 0xaa;
      out[i] = (uint8_t)(bits | (bits >> 1));
    }
  }
  return (int)bytes;
}

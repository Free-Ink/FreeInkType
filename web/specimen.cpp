// Offline browser adapter. The files are the same v4 bytes offered for download.
#include "InkFamily.h"
namespace type = freeink::inktype;
namespace card = freeink::noto::card;

constexpr unsigned families = 3;
alignas(8) static uint8_t serif[12 * 1024 * 1024], sans[2 * 1024 * 1024], han[512 * 1024];
static card::Family files[families];
static type::Workspace work;
static type::Outline outline;
static card::DisplayOutline decoded;
static type::Metrics box;
static uint8_t pixels[128 * 1024];

// The embedded rasterizer projects into int16_t. For display type use the
// SDK's tiled scan converter and retain 32-bit projected coordinates.
static bool large(int px) {
  using namespace type;
  const auto& o = decoded;
  const int w = box.width, h = box.height;
  if (size_t(w * h + 3) / 4 > sizeof pixels) return false;
  memset(pixels, 0, (w * h + 3) / 4);
  Point points[sizeof(decoded.x) / sizeof(decoded.x[0])];
  for (int x = 0; x < w; x += CONTOUR_WIDTH) {
    const int width = w - x < CONTOUR_WIDTH ? w - x : CONTOUR_WIDTH;
    ScanRaster<true> scan{work.hits,
                          work.count,
                          work.ink,
                          0,
                          {(int64_t(px) * UNIT * 65536 + 500) / 1000, x, w},
                          width,
                          h,
                          0,
                          {0, box.top * UNIT},
                          false,
                          MAX_HITS,
                          false,
                          false};
    if (!x) {
      for (unsigned i = 0; i < o.points; i++) {
        auto p = scan.project(o.x[i] >> 1, o.y[i]);
        p.x = p.x < 0 ? 0 : p.x > w * UNIT ? w * UNIT : p.x;
        p.y = p.y < 0 ? 0 : p.y > h * UNIT ? h * UNIT : p.y;
        points[i] = p;
      }
    }
    while (scan.band < h) {
      scan.rows = Workspace::capacity / scan.stride;
      if (scan.rows > h - scan.band) scan.rows = h - scan.band;
      memset(work.count, 0, scan.rows * SAMPLES);
      unsigned i = 0;
      bool ok = true;
      for (unsigned j = 0; ok && j < o.strokes; j++) {
        const auto kind = o.kind[j];
        if (kind < 2) {
          Point a = points[i++], b = points[i++];
          if (kind) {
            int t = a.x;
            a.x = b.x;
            b.x = t;
          }
          ok = scan.line(a, {a.x, b.y}) && scan.line(b, {b.x, a.y});
          continue;
        }
        const unsigned stop = i + kind - 1;
        Point first = points[i++], cur = first, control = first;
        bool pending = false;
        for (; ok && i < stop; i++) {
          const auto q = points[i];
          if (o.x[i] & 1) {
            ok = pending ? scan.curve(cur, control, q) : scan.line(cur, q);
            cur = q;
            pending = false;
          } else {
            if (pending) {
              Point m = middle(control, q);
              ok = scan.curve(cur, control, m);
              cur = m;
            }
            control = q;
            pending = true;
          }
        }
        ok = ok && (pending ? scan.curve(cur, control, first) : scan.line(cur, first));
      }
      if (!ok) {
        if (!scan.overflow || scan.stride >= 48) return false;
        scan.stride = 48;
        scan.overflow = false;
        continue;
      }
      if (!scan.emit(pixels, 0, w, x)) return false;
      scan.band += scan.rows;
    }
  }
  return true;
}

#ifdef __wasm__
#define API(name) extern "C" __attribute__((export_name(#name)))
#else
#define API(name) extern "C"
#endif
API(buffer) uint8_t* buffer(unsigned id) { return id == 0 ? serif : id == 1 ? sans : id == 2 ? han : nullptr; }
API(capacity) unsigned capacity(unsigned id) {
  return id == 0 ? sizeof serif : id == 1 ? sizeof sans : id == 2 ? sizeof han : 0;
}
API(load) int load(unsigned id, unsigned bytes) {
  if (id >= families) return false;
  // Every failed load invalidates the former view, including an oversized replacement.
  return files[id].open(buffer(id), bytes <= capacity(id) ? bytes : 0);
}
API(metrics) const type::Metrics* metrics() { return &box; }
API(glyph) int glyph(unsigned id, unsigned style, unsigned cp) {
  return id < families ? files[id].lookup(style, cp) : -1;
}
API(hasRegions) int hasRegions(unsigned id, int g) {
  return id < families && g >= 0 && files[id].hasRegions(unsigned(g));
}
API(kern) int kern(unsigned id, unsigned style, int first, int second, int px) {
  return id < families ? files[id].kern(style, first, second, px) : 0;
}
API(drawRegion) const uint8_t* drawRegion(unsigned id, unsigned style, int g, int px, unsigned region) {
  if (id >= families || style >= 4 || px < 1 || px > 512 || g < 0 || region > 2) return nullptr;
  auto& file = files[id];
  if (unsigned(g) >> 16 == 1) {
    const auto key = unsigned(g) - card::Family::regional;
    if (card::blank(key)) {
      box = card::metrics(key, px);
      return pixels;
    }
    unsigned hint;
    if (!file.decode(key, region, decoded, hint)) return nullptr;
    if (key >= card::keyCount) {
      // Hangul uses a deeper box than Han. The Serif bank also has
      // outlines extending to 960 units past the origin on a 920-unit advance.
      box = freeink::noto::han::box(4096 + key, px, true);
      box.width = (960 * px + 999) / 1000;
    } else {
      box = card::metrics(key, px);
    }
    if (px > 47) return large(px) ? pixels : nullptr;
    return freeink::noto::han::raster(decoded, px, box.top, box.width, box.height, work, pixels, hint) ? pixels
                                                                                                       : nullptr;
  }
  auto* record = file.face(style, g, region);
  if (!record || !record->render(g & 65535, px, work, outline, box, pixels, sizeof pixels)) return nullptr;
  return pixels;
}
API(draw) const uint8_t* draw(unsigned id, unsigned style, int g, int px) {
  return id < families ? drawRegion(id, style, g, px, files[id].region) : nullptr;
}

// Export unhinted ordinary contours before projection. This is the same small
// glyph record used by the Han experiment, with a 1000-unit em and big-endian
// fields. The caller copies the record before decoding the next character.
API(textOutline) const uint8_t* textOutline(unsigned id, unsigned style, unsigned cp) {
  if (id >= 2 || style >= 4) return nullptr;
  const int g = files[id].lookup(style, cp);
  if (g < 0 || unsigned(g) >= card::Family::regional) return nullptr;
  auto* face = files[id].face(style, g, 0);
  type::CardGlyph record;
  if (!face || !face->openGlyph(g, record)) return nullptr;
  static uint8_t result[18 + 2 * type::Outline::MAX_CONTOURS + 5 * type::Outline::MAX_POINTS];
  auto put = [](unsigned pos, int value) {
    result[pos] = uint16_t(value) >> 8;
    result[pos + 1] = uint8_t(value);
  };
  put(2, face->card.advance16(g, 1000) / 16);
  if (!record.face.banks) {
    put(0, 0);
    return result;
  }
  const auto& bank = *record.face.banks;
  const auto& shape = *bank.shapes;
  if (!outline.load(bank.refs, shape.count(), bank.geometry, bank.length)) return nullptr;
  const unsigned flags = 18 + 2 * outline.contours;
  const int scale = 1000 / shape.em();
  put(0, flags + 5 * outline.points - 6);
  put(4, outline.points);
  put(6, outline.contours);
  put(8, shape.xMin() * scale);
  put(10, shape.yMin() * scale);
  put(12, shape.xMax() * scale);
  put(14, shape.yMax() * scale);
  for (unsigned i = 0; i < outline.contours; i++) put(16 + 2*i, outline.ends[i] - 1);
  put(flags - 2, 0);
  int x = 0, y = 0;
  for (unsigned i = 0; i < outline.points; i++) {
    result[flags+i] = outline.isOn(i);
    put(flags + outline.points + 2*i, (outline.x[i] - x) * scale);
    put(flags + 3*outline.points + 2*i, (outline.y[i] - y) * scale);
    x = outline.x[i];
    y = outline.y[i];
  }
  return result;
}

#include "vector.h"
API(pathFor) const webink::Path* pathFor(unsigned id, unsigned style, unsigned g, int region) {
  static webink::Path path;
  if (id >= families || style >= 4 || region > 2) return nullptr;
  auto& file = files[id];
  if (region < 0) region = file.region;
  if (g >> 16 != 1) {
    auto* face = file.face(style, g, region);
    type::CardGlyph record;
    if (!face || !face->openGlyph(g & 65535, record)) return nullptr;
    return path.ordinary(record);
  }
  unsigned hint;
  if (!file.decode(g - card::Family::regional, region, decoded, hint)) return nullptr;
  path.em = 1000;
  path.count = 0;
  unsigned i = 0;
  for (unsigned j = 0; j < decoded.strokes; ++j) {
    const unsigned kind = decoded.kind[j];
    if (kind < 2) {
      // Axis-aligned rectangles store two corners and their winding.
      int a = decoded.x[i + kind] >> 1, b = decoded.x[i + 1 - kind] >> 1;
      int low = decoded.y[i], high = decoded.y[i + 1];
      path.add(a, low, true, false);
      path.add(a, high, true, false);
      path.add(b, high, true, false);
      path.add(b, low, true, true);
      i += 2;
    } else {
      for (unsigned k = 1; k < kind; ++k, ++i)
        path.add(decoded.x[i] >> 1, decoded.y[i], decoded.x[i] & 1, k + 1 == kind);
    }
  }
  return &path;
}

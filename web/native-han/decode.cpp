// Convert the bundled Han bank into simple, unhinted TrueType glyph records.
// The browser supplies cmap order. Each call returns one reusable record.
#include "HanCard.h"
namespace card = freeink::noto::card;
#define API(name) extern "C" __attribute__((export_name(#name)))

alignas(8) static uint8_t data[512 * 1024];
static card::Header header;
static card::DisplayIndex indexView;
static card::DisplayOutline drawing;
static uint8_t record[4096];

API(buffer) uint8_t* buffer() { return data; }
API(openBank) bool openBank(unsigned size) {
  return size <= sizeof data && header.open(data, size, size) &&
         card::check(data + header.payload.offset, header.payload.size) == header.payload.hash &&
         indexView.open(data + header.index.offset, header.index.size, header);
}

static void put(unsigned offset, int value) {
  record[offset] = uint16_t(value) >> 8;
  record[offset + 1] = uint8_t(value);
}

API(glyph) const uint8_t* glyph(unsigned cp, unsigned region) {
  const unsigned key = card::keyFor(cp);
  unsigned at, bytes, hint;
  auto& o = drawing;
  if (region > 2 || !indexView.place(key, at, bytes) ||
      !indexView.decode(key, region, data + header.payload.offset + at, bytes, o, hint)) return nullptr;

  // Prefix the glyf bytes with length, advance and point count for the JS packer.
  constexpr unsigned start = 6;
  unsigned flags = start + 12 + 2 * o.strokes;
  unsigned count = o.points;
  for (unsigned j = 0; j < o.strokes; ++j)
    if (o.kind[j] < 2) count += 2;
  if (!count || flags + 5 * count > sizeof record) return nullptr;
  int xmin = 32767, ymin = 32767, xmax = -32768, ymax = -32768, x = 0, y = 0;
  unsigned n = 0;
  auto point = [&](int a, int b, bool on) {
    if (a < xmin) xmin = a;
    if (b < ymin) ymin = b;
    if (a > xmax) xmax = a;
    if (b > ymax) ymax = b;
    record[flags + n] = on;
    put(flags + count + 2 * n, a - x);
    put(flags + 3 * count + 2 * n, b - y);
    x = a;
    y = b;
    ++n;
  };
  unsigned i = 0;
  for (unsigned j = 0; j < o.strokes; ++j) {
    const unsigned kind = o.kind[j];
    if (kind < 2) {
      // Rectangles encode two opposite corners and a winding bit.
      int a = o.x[i + kind] >> 1, b = o.x[i + 1 - kind] >> 1;
      int low = o.y[i], high = o.y[i + 1];
      point(a, low, true);
      point(a, high, true);
      point(b, high, true);
      point(b, low, true);
      i += 2;
    } else {
      for (unsigned k = 1; k < kind; ++k, ++i)
        point(o.x[i] >> 1, o.y[i], o.x[i] & 1);
    }
    put(start + 10 + 2 * j, n - 1);
  }
  if (i != o.points || n != count) return nullptr;
  put(0, flags + 5 * count - start);
  put(2, freeink::noto::han::box(4096 + key, 1000).advance16 / 16);
  put(4, count);
  put(start, o.strokes);
  put(start + 2, xmin);
  put(start + 4, ymin);
  put(start + 6, xmax);
  put(start + 8, ymax);
  put(flags - 2, 0); // No instructions.
  return record;
}

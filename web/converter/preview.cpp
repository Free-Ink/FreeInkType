#include <cstring>
// Preview just the generated single-face SD file, through the reader SDK.
#include <InkTypeCard.h>
namespace type = freeink::inktype;
#define API(name) extern "C" __attribute__((export_name(#name)))

static type::CardFace face;
static type::Workspace work;
static type::Outline outline;
static type::Metrics box;
static uint8_t pixels[65536];
static uint8_t* records;
static unsigned size;
extern "C" unsigned char __heap_base;

API(buffer) uint8_t* buffer() { return &__heap_base; }
API(openFile) bool openFile(unsigned length) {
  const auto* data = buffer();
  if (length < 120 || memcmp(data, "INKFONT\3", 8)) return false;
  auto word = [&](unsigned offset) {
    uint32_t value;
    memcpy(&value, data + offset, 4);
    return value;
  };
  const unsigned n = word(12), at = word(100);
  if (word(8) != 120 || n > length - 120 || at < 120+n || at > length || at % 8 ||
      word(68) || word(72) != n) return false;
  uint32_t hash = 2166136261u;
  for (unsigned i=0; i<n; ++i) hash = (hash ^ data[120+i]) * 16777619u;
  if ((hash|1) != word(16) || !face.open(data+120,n) || !face.recordsFit(length-at)) return false;
  records = buffer() + at;
  size = length - at;
  return true;
}
API(metrics) const type::Metrics* metrics() { return &box; }
API(lookup) int lookup(unsigned cp) { return type::lookup(face.face, cp); }
API(kern) int kern(int a, int b, int px) { return face.kerning(a,b,px); }
API(draw) uint8_t* draw(int glyph, int px) {
  if (glyph < 0 || unsigned(glyph) >= face.glyphs || px < 8 || px > 64) return nullptr;
  unsigned offset, length;
  box = {};
  if (face.place(glyph, offset, length)) {
    type::CardGlyph record;
    if (offset > size || length > size-offset || !record.open(face,records+offset,length) ||
        type::drawHinted(work,outline,record.face,0,px,box,pixels,sizeof pixels) < 0) return nullptr;
  }
  box.advance16 = face.advance16(glyph,px);
  return pixels;
}

#include "../vector.h"
API(pathFor) const webink::Path* pathFor(unsigned glyph) {
  static webink::Path path;
  unsigned offset, length;
  type::CardGlyph record;
  if (glyph >= face.glyphs || !face.place(glyph, offset, length) ||
      offset > size || length > size-offset || !record.open(face,records+offset,length)) return nullptr;
  return path.ordinary(record);
}

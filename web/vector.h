#pragma once
#include <InkTypeCard.h>

// Transfer unhinted points to the browser. One record per point with flags
// for on-curve (bit 0) and end of contour (bit 1). Reused on the next call.
namespace webink {
struct Path {
  // Unlike the device hinter, the browser also needs detailed unhinted
  // symbols with more than 176 points. Decode straight into the path.
  static constexpr int capacity = 2048;
  int16_t em, count, points[capacity][3];

  void add(int x, int y, bool on, bool end) {
    points[count][0] = x;
    points[count][1] = y;
    points[count++][2] = int(on) | (int(end) << 1);
  }

  const Path* ordinary(const freeink::inktype::CardGlyph& record) {
    using namespace freeink::inktype;
    if (!record.face.banks) return nullptr;
    const auto& bank = *record.face.banks;
    const auto& shape = *bank.shapes;
    em = shape.em();
    count = 0;
    for (unsigned j = 0; j < shape.count(); ++j) {
      const auto* ref = bank.refs + 5*j;
      int x = ref[0] + 256*(ref[1]&15) - 2048;
      int y = (ref[1]>>4) + 16*ref[2] - 2048;
      const unsigned at = ref[3] + 256*ref[4];
      if (at >= bank.length) return nullptr;
      PhraseCursor cursor{Cursor{bank.geometry + at, bank.geometry + bank.length, true, false}, bank.geometry};
      const int header = cursor.read(), n = header >> 1;
      if (n < 1 || n > capacity - count) return nullptr;
      add(x, y, !(header & 1), n == 1);
      // Packed deltas are relative to the previous step's dominant axis.
      int major = 0, minor = 0;
      bool swap = false;
      for (int i = 1; i < n; ++i) {
        int a, b;
        bool on;
        if (!cursor.delta(a, b, on)) return nullptr;
        if (major < 0) a = -a;
        if (minor < 0) b = -b;
        const int dx = swap ? b : a, dy = swap ? a : b;
        swap = (dy < 0 ? -dy : dy) > (dx < 0 ? -dx : dx);
        major = swap ? dy : dx;
        minor = swap ? dx : dy;
        x += dx;
        y += dy;
        if (x < -8192 || x > 8192 || y < -8192 || y > 8192) return nullptr;
        add(x, y, on, i + 1 == n);
      }
    }
    return this;
  }
};
}

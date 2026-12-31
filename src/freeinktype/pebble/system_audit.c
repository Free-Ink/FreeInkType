/* SPDX-FileCopyrightText: 2026 Justin Mitchell */
/* SPDX-License-Identifier: Apache-2.0 */

// Decode the complete host supervision stream through the firmware's C implementation.
#include "freeink_system.h"

#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static FILE *s_bank;
static size_t s_reads;
static bool s_fault;
bool freeink__read(unsigned offset, void *out, size_t length) {
  assert(length == 256 && offset % 256 == 0);
  s_reads++;
  return !s_fault && fseek(s_bank, offset, SEEK_SET) == 0 &&
         fread(out, 1, length, s_bank) == length;
}

int main(int argc, char **argv) {
  assert(argc == 3);
  FILE *references = fopen(argv[1], "rb");
  s_bank = fopen(argv[2], "rb");
  assert(references && s_bank);
  unsigned count = 0, colors = 0, largest = 0;
  uint8_t header[13], expected[FI_MAX_BITMAP], buffer[FI_MAX_BITMAP + 16];
  unsigned per_slot[64] = {};
  for (;;) {
    size_t n = fread(header, 1, sizeof(header), references);
    if (!n)
      break;
    assert(n == sizeof(header));
    uint32_t cp;
    memcpy(&cp, header, sizeof(cp));
    unsigned face = header[4];
    bool color = header[5];
    size_t length = header[11] + 256u * header[12];
    assert(length <= sizeof(expected) && fread(expected, 1, length, references) == length);
    assert(face < 64 && freeink__face(face) && freeink__face(face)->color == color);
    size_t old = s_reads;
    int advance = freeink__advance(face, cp);
    assert(old == s_reads);
    FreeInkMetrics a = {}, b = {};
    memset(buffer, 0xA5, sizeof(buffer));
    if (advance != header[10] || !freeink__decode(face, cp, &a, buffer + 8, sizeof(expected)) ||
        memcmp(&a, header + 6, 5) || memcmp(expected, buffer + 8, length)) {
      fprintf(
          stderr,
          "Mismatch %u face %u U+%04X advance %d expected %d, shape %dx%d %d,%d vs %dx%d %d,%d\n",
          count, face, cp, advance, header[10], a.width, a.height, a.left, a.top, header[6],
          header[7], (int8_t)header[8], (int8_t)header[9]);
      return 1;
    }
    assert(s_reads - old == (face != 0));
    unsigned required = color ? length : (length + 3) & ~3u;
    for (unsigned i = 0; i < sizeof(buffer); i++)
      if (i < 8 || i >= 8 + required)
        assert(buffer[i] == 0xA5);
    assert(freeink__decode(face, cp, &b, nullptr, 0) && !memcmp(&a, &b, sizeof(a)));
    if (required) {
      memset(buffer, 0xAA, sizeof(buffer));
      assert(!freeink__decode(face, cp, &b, buffer + 8, required - 1) && !memcmp(&a, &b, sizeof(a)));
      for (unsigned i = 0; i < sizeof(buffer); i++)
        assert(buffer[i] == 0xaa);
    }
    s_fault = true;
    assert(freeink__decode(face, cp, &b, buffer + 8, sizeof(expected)) == (face == 0));
    s_fault = false;
    if (required > largest)
      largest = required;
    ++count;
    colors += color;
    ++per_slot[face];
  }
  unsigned slots = 0;
  for (; freeink__face(slots); slots++) {
    assert(freeink__face(slots)->characters == per_slot[slots]);
    unsigned face = slots;
    assert(freeink__advance(face, 0x110000) == -1 && freeink__advance(face, 0xffffffff) == -1);
  }
  printf(
      "Exact system targets %u including %u color, %u slots plus shared fallback, max %u bytes\n",
      count, colors, slots, largest);
  fclose(references);
  fclose(s_bank);
  return 0;
}

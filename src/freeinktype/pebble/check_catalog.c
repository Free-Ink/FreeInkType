/* SPDX-FileCopyrightText: 2026 Justin Mitchell */
/* SPDX-License-Identifier: Apache-2.0 */

// Host-side test for the same catalog entry point used by the watch.
#include "freeink_catalog.h"

#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static uint8_t storage[FI_MENU_TOTAL];
static unsigned calls;
static bool fail;
int freeink_catalog__read_resource(uint32_t offset, void *buf, size_t count) {
  if (fail)
    return -1;
  assert(offset <= FI_MENU_TOTAL && count <= FI_MENU_TOTAL - offset);
  memcpy(buf, storage + offset, count);
  calls++;
  return 0;
}

static uint8_t text[32768];
static uint8_t expected[32768];

static void read_one(FILE *f, const FreeInkLocale *locale, uint32_t descriptor) {
  uint32_t n = 0;
  assert(fread(&n, 4, 1, f) == 1 && n < sizeof(text));
  assert(fread(expected, 1, n, f) == n);
  uint32_t entry[2];
  assert(freeink_catalog__read((void *)locale, descriptor, entry, 8) == 0);
  assert(n == entry[0]);
  assert(entry[1] >= FI_MENU_TEXTS && entry[1] < FI_MENU_VIRTUAL_SIZE);
  for (unsigned len = 0; len <= n; len += len < 9 ? 1 : 17) {
    text[len] = 0xcd;
    assert(freeink_catalog__read((void *)locale, entry[1], text, len) == 0);
    assert(!memcmp(expected, text, len) && text[len] == 0xcd);
  }
  text[n] = 0xab;
  assert(freeink_catalog__read((void *)locale, entry[1], text, n) == 0);
  assert(!memcmp(expected, text, n) && text[n] == 0xab);
}

int main(int argc, char **argv) {
  assert(argc == 3);
  FILE *p = fopen(argv[1], "rb"), *f = fopen(argv[2], "rb");
  assert(p && f && fread(storage, sizeof(storage), 1, p) == 1 && fgetc(p) == EOF);
  fclose(p);
  uint32_t head[7];
  void *loc = (void *)&freeink_catalog__locales[0];
  assert(freeink_catalog__read(loc, 0, &head, sizeof(head)) == 0);
  assert(head[0] == 0x950412de && head[3] == FI_MENU_ORIG && head[4] == FI_MENU_TRANS);
  uint32_t table[FI_MENU_ORIG / 4 - 7];
  assert(head[6] == 28 && head[5] * 4 == sizeof(table));
  assert(freeink_catalog__read(loc, head[6], table, sizeof(table)) == 0);
  for (unsigned i = 0; i < head[5]; i++) {
    unsigned src = head[6] + 2 * i;
    assert(table[i] == (unsigned)storage[src] + 256u * storage[src + 1]);
    uint32_t single;
    assert(freeink_catalog__read(loc, head[6] + 4 * i, &single, sizeof(single)) == 0);
    assert(table[i] == single && single <= head[2]);
  }
  assert(freeink_catalog__read(loc, FI_MENU_TOTAL + FI_MENU_VIRTUAL_SIZE, text, 1) != 0);
  assert(freeink_catalog__read(loc, FI_MENU_VIRTUAL_SIZE, text, 1) != 0);
  assert(freeink_catalog__read(loc, FI_MENU_TRANS + 1, text, 8) != 0);
  assert(freeink_catalog__read(loc, FI_MENU_TRANS, text, 7) != 0);
  assert(freeink_catalog__read(loc, FI_MENU_ORIG - 1, text, 2) != 0);
  assert(freeink_catalog__read(nullptr, 0, text, 1) != 0);
  fail = true;
  assert(freeink_catalog__read(loc, FI_MENU_TRANS, text, 8) != 0);
  assert(freeink_catalog__read(loc, FI_MENU_TEXTS, text, 3) != 0);
  fail = false;
  for (unsigned k = 0; k < FI_MENU_COUNT; k++) {
    for (uint32_t i = 0; i < head[2]; i++) {
      read_one(f, &freeink_catalog__locales[k], FI_MENU_ORIG + 8 * i);
      read_one(f, &freeink_catalog__locales[k], FI_MENU_TRANS + 8 * i);
    }
  }
  assert(fgetc(f) == EOF);
  fclose(f);
  printf(
      "Verified %u descriptors, all keys, translations, missing entries, byte prefixes and I/O failures, %u reads\n",
      2 * head[2] * FI_MENU_COUNT, calls);
}

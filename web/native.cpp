// Reference stream for the browser parity check. Only the pinned assets are used.
#include <cstdio>
#include <initializer_list>

#include "specimen.cpp"

int main(int argc, char** argv) {
  if (argc != 4) return 1;
  for (int f = 0; f < 3; ++f) {
    FILE* file = std::fopen(argv[1 + f], "rb");
    if (!file) return 2;
    unsigned n = std::fread(buffer(f), 1, capacity(f), file);
    std::fclose(file);
    if (!load(f, n)) return 3;
    if (f == 2) {
      unsigned cp;
      while (std::scanf("%u", &cp) == 1) {
        auto mask = draw(0, 0, glyph(0, 0, cp), 160);
        if (!mask || !metrics()->width || !metrics()->height) return 5;
        std::fwrite(mask, 1, (metrics()->width * metrics()->height + 3) / 4, stdout);
      }
      continue;
    }
    for (int s = 0; s < 4; ++s) {
      for (int px : {12, 29, 64, 160}) {
        for (int ch = 32; ch <= 126; ++ch) {
          auto mask = draw(f, s, glyph(f, s, ch), px);
          if (!mask) return 4;
          auto m = metrics();
          std::fwrite(m, sizeof(*m), 1, stdout);
          std::fwrite(mask, 1, (m->width * m->height + 3) / 4, stdout);
        }
      }
    }
  }
}

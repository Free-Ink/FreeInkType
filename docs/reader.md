# Reader fonts

The small profile draws 41,503 characters across ten families from 543 KB
of model data. All ten work without installed files. The reference reader
offers 15 sizes from 17 to 46 px. The runtime draws each size on demand.

An optional [`.inkpack`](https://font.ink/#families) adds one family to the
model. The [web converter](https://font.ink/convert/) produces standalone
`.inkfont` outlines for the FreeInk SDK. To make a neural pack, use the
[original TTF or OTF faces](#train-a-family).

## Build the library

After [installing the CLI](../README.md#get-started), use a fresh output
directory. The export uses the Python standard library. Verification compiles
and runs a native test program with a C11 compiler.

```sh
freeinktype crosspoint build --profile small -o out/reader
freeinktype crosspoint verify out/reader
```

Add `--sanitize` to the verification command to check with AddressSanitizer
and UBSan. To build the static library with CMake, run

```sh
cmake -S out/reader -B out/build
cmake --build out/build
```

The default export includes `CMakeLists.txt`, `library.json`, `include/FreeInkNeural.h`,
the C sources, notices, four binary assets and a manifest with their hashes.
Use `add_subdirectory` and link `FreeInkNeural`, or place the export in a
PlatformIO project's library directory. The generated C includes the
selected assets. **Do not also link the files under `data/`.**

For [hinted monochrome menus](hinted-ui.md), add `--hinted-ui` to the build
command. One scalable fit for Noto Sans adds 32,478 bytes of weights and
kerning data. Keep menu widths separate from book widths in the cache.

Choose a profile before compiling. All four expose the same families and
character set. The `compact` and `precision` profiles spend more space on
finer detail. The `regional` profile keeps the `small` book families and
adds Japanese forms and Korean serif. Exporting a library regenerates the
edge table and embeds pretrained weights. It requires no training tools.

| Profile | Model bytes | RV32 code and read-only data | Static RAM |
| --- | ---: | ---: | ---: |
| `small` | 542,550 B | 586,409 B | 5,796 B |
| `compact` | 605,142 B | 658,003 B | 5,796 B |
| `precision` | 733,526 B | 785,449 B | 5,796 B |
| `regional` | 758,526 B | 810,211 B | 5,824 B |
| `regional --hinted-ui` | 791,004 B | 843,531 B | 5,896 B |

These are unlinked object totals with `riscv32-esp-elf-gcc` 14.2.0,
`-march=rv32imc -mabi=ilp32 -Os`. They exclude the caller, stack, display,
text layout, bitmap cache and optional family packs. Use the final firmware
map for an app partition decision. From the source checkout, run
`python tools/measure_rv32.py out/reader` with the Espressif toolchain in
`PATH` to repeat the object measurement.

## Japanese and Korean text

```sh
freeinktype crosspoint build --profile regional --hinted-ui -o out/regional
freeinktype crosspoint verify out/regional
```

Set `FinFace.region` to `FIN_JAPANESE` for Japanese text, including titles.
The regional profile selects 4,231 Japanese forms in the basic Han block.
The additional forms were fitted to Noto Sans CJK JP. The decoder uses
the default drawing where the model has no alternate. Include the
region in the glyph cache key. A regional change can alter the shape while
the advance stays at one em.

The family selects the Hangul style independently of language. The five
serif families and packs trained with `--serif` share one model trained on
Noto Serif KR. It covers all 11,172 modern syllables. The model places
consonant and vowel shapes with the same decoder and workspace used for
sans. Bold and italic are synthesized. Use `fin_advance` for spacing and
invalidate cached lines when switching profiles. The serif advance is
966 units per 1,000. Other profiles use the shared sans model for Hangul.

## Load a family

The ten built-in families work without an extra file. To add another family,
unzip a [sample pack](https://font.ink/#families) or use the
[files in this repository](../web/families/). Keep the license with the pack.
The C runtime takes bytes, so your application controls storage and filenames.

Check a pack against your exported runtime before copying it to a device.

```sh
freeinktype crosspoint verify out/reader --font web/families/FreeInkBook/FreeInkBook.inkpack
```

Call `fin_open()`, then `fin_pack_open()` and assign the resulting pack to
`FinFace.pack`. See [buffer lifetime and drawing](#draw-a-character).
The model supplies shared scripts. If you need a self-contained file with
stored curves, use the SDK outline renderer and an `.inkfont` file.

## Train a family

Install the training dependencies in the same environment. A regular face
is enough for a first build. Use the library you exported above to check it.

```sh
python -m pip install '.[crosspoint]'
freeinktype crosspoint train --regular MyFont.ttf -o out/MyFont.inkpack
freeinktype crosspoint verify out/reader --font out/MyFont.inkpack
```

To include four styles in one family, supply each face separately.

```sh
freeinktype crosspoint train \
  --regular Literata-Regular.ttf --bold Literata-Bold.ttf \
  --italic Literata-Italic.ttf --bolditalic Literata-BoldItalic.ttf \
  --serif -o out/Literata.inkpack
freeinktype crosspoint verify out/reader --font out/Literata.inkpack
```

For a variable source, pass a local path
like `'Inter.ttf@wght=700'`. The default selection is Latin and book
punctuation. Use `--scripts latin,greek,cyrillic` for a wider selection. Each
style uses the available characters in those ranges. The trainer skips
blank placeholders. Check the printed form counts against the original
family. `--serif` selects the serif reconstruction and Han style, plus
Korean serif in the `regional` profile.

The compiler measures advances and fits a pair adjustment table. For each
form, it selects one binary grid and trains a shared projection to reproduce
it. The renderer scales that grid at draw time. The compiler tries smaller
grids down to 16 if needed. If the family
cannot fit one 128 KiB slot, reduce the selection or the number of styles.
The file starts with `INKNET` and a version number. Load it with the
runtime exported by the CLI.

| Reference input | Native styles | Learned forms | File size |
| --- | ---: | ---: | ---: |
| Inter | 1 | 817 | 28,615 B |
| Literata | 4 | 2,324 | 96,198 B |
| Noto Sans, Latin + Greek + Cyrillic | 1 | 1,471 | 44,042 B |

## Draw a character

The C11 runtime targets little-endian machines. Call `fin_open()` once before
starting other tasks. Serialize `fin_bounds` and `fin_draw` because the
decoder reuses one workspace. Supply the bitmap buffer. A repeated call
with the same face and scalar can reuse the prepared shape.

```c
#include "FreeInkNeural.h"

int letter(uint32_t scalar, FinBounds *bounds, uint8_t *pixels, size_t capacity) {
    FinFace face = {.family = FIN_LITERATA, .pixels = 29};
    if (!fin_bounds(face, scalar, bounds)) return -1;
    return fin_draw(face, scalar, pixels, capacity);
}
```

Place the mask at the pen plus `left` and the baseline plus `top`, with
positive y down. Allocate `(width * height + 3) / 4` bytes. Each byte stores
four consecutive two-bit pixels, most significant first, without row
padding. Level 0 is clear and level 3 is ink. `FIN_MONO` still packs two
bits per pixel and uses only 0 and 3. A space can return zero bytes.
A negative result indicates a missing glyph, invalid request or short buffer.

Use `fin_advance` and `fin_kern` in thousandths of an em. Accumulate
fractional advances before rounding to pixels. Use `fin_ligature` before
choosing a presentation ligature. `fin_anchor` supplies selected mark
positions. The host still handles shaping, direction, line breaking,
caching, and drawing on the panel.

For a custom family, call `fin_pack_open` with the complete file in
aligned immutable memory. Keep the bytes and `FinPack` alive, and set
`face.pack` to the opened pack. `fin_pack_bind` also accepts a separate
header and a mapped payload starting at file byte 16. The size argument
is the complete file size.

## Check all reading sizes

```sh
freeinktype crosspoint verify out/reader --all-sizes --font out/Literata.inkpack
```

The optional `--font` adds the custom family's learned forms. Without it,
the sweep still checks 47,219 built-in mappings at each of 15 sizes in
ten families, four styles and two rendering modes. This includes shared
fallbacks, controls and internal layout codes. The size list in pixels is
17, 19, 21, 23, 25, 27, 29, 31, 33, 35, 38, 40, 42, 44 and 46.

Each profile produces 56,662,800 renders in the default region. The test
checks the built-in code point list, the 22 expected blank outputs, advances,
bounds, mask length, padding bits and monochrome levels. Every learned
custom form must produce ink. Other regions have separate spot checks.

The largest reference mask used 2,419 bytes. Verification enforces the
2,432-byte canvas in CrossPoint's `BuiltinFonts.cpp` even for installed
families. A larger mask can work in a standalone caller with a larger buffer.
Use `--all-sizes` before installing a custom font to catch oversized masks.

The sweep exercises the compiled renderer. It never retrains the model
or compares it to reference pixels. A fidelity test needs a rendering
of the original typeface at each size.

## Coverage and limits

The decoder reports 41,503 public mappings, including spaces and five
presentation ligatures. The count excludes five invisible controls and
5,711 internal layout codes. Check `fin_face_covers` before substituting
characters. The audit scans coverage and advances and exercises selected
glyphs across styles, regional preferences and sizes. It also decodes each
learned form in a supplied family.

Family selection primarily affects Latin. The sans families are Atkinson
Hyperlegible Next, Inter, Noto Sans, Alef and IBM Plex Sans. The serif
families are Literata, Bitter, Merriweather, Alegreya and Gentium Book Plus.
Some styles are synthesized. A missing design may fall back to Inter or a
shared script model. The shared repertoire includes 20,992 Basic Han
characters, all 11,172 modern Hangul syllables and selected Indic and
right-to-left scripts. The reader's normal em range is 17–46 px.

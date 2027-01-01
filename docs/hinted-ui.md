# Scalable monochrome menus

Enable this option if Noto Sans menus need stronger, more consistent stems
on a one-bit display. The same weights draw every size.

```sh
freeinktype crosspoint build --profile small --hinted-ui -o out/menu
freeinktype crosspoint verify out/menu --sanitize
```

Use `FIN_NOTO_SANS` with `FIN_MONO` or `FIN_MONO | FIN_BOLD` and no installed
pack. Include the face, flags and size when caching pixel widths. Book text
and menus can use different advances even at the same size.

The fit covers 525 Latin and Cyrillic letters, digits, punctuation, symbols
and ligatures. The existing renderer handles all other characters, italic
text, other families, installed packs and grayscale. The C API accepts a
pixel size from 1 to 255. Call `fin_bounds` to size the output buffer.
Very small sizes can lose detail and large sizes can show the design grid.
The reference reader uses a smaller set of sizes and a fixed buffer.

## From the TTF to the screen

The offline fitter uses Noto Sans SemiBold for regular labels and ExtraBold
for bold labels. FreeType auto-hints both faces at every whole pixel size
from 15 through 46. It uses the original 150 dpi point size where it maps
to the requested pixel count.

The fitter chooses one design grid for each character and weight. It scores
each candidate against all 32 reference sizes for ink, position, stem width
and the separation of marks. It can adjust edge cells to preserve counters
and dots. Each result must match the component and hole counts of either
the same-size reference or the larger 90 px reference at each training size.
That check permits pixel differences. The fitter adjusts advances for the
reader's rounding and Latin kerning, and gives all digits the same advance.

The reader's binary projection learns these 1,050 fields. Only the character
and weight select a field. On a cache miss the decoder snaps the top and
bottom to the pixel grid relative to the baseline. It sums the ink in each
output pixel and paints it black at half coverage. A tiny mark that falls
below this threshold keeps its strongest pixel. The output uses only 0 and
3 in the usual two-bit mask.

The fit adds 30,112 bytes of weights and 2,366 bytes of kerning data.
The small profile then uses 575,028 bytes of model data. On RV32 the code
and read-only data together grow by 33,328 bytes. Two extra views into
the embedded data use 72 bytes of static RAM. Drawing reuses the shared
workspace and needs no heap. Both files under `hints/` are embedded in
the generated C. Link the export once.

## Reproduce the fit

Only the offline fitter needs FreeType, NumPy and the source fonts. Use
the [reference dependency versions](reference-requirements.txt) for
`numpy`, `fonttools`, `freetype-py` and `uharfbuzz`. The reference build
used Python 3.13 and FreeType 2.13.2.

Copy `NotoSans-SemiBold.ttf` and `NotoSans-ExtraBold.ttf` from the
[reference Noto Sans directory](https://github.com/crosspoint-reader/crosspoint-reader/tree/238f07be2ec9c2744f7514b3065a13191c2724a6/lib/EpdFont/builtinFonts/source/NotoSans)
into `inputs/NotoSans`. The fitter checks both hashes. From the FreeInkType
source checkout with the package installed, run

```sh
python tools/fit_menu.py inputs/NotoSans -o out/hints
diff -r src/freeinktype/crosspoint/common/hints out/hints
```

The two directories should match. The `verify` command checks F and P stems,
dots in i, j and ﬁ, Vietnamese tone marks, tabular digits and kerning.
It also draws outside the training range. Use `--all-sizes` for the
[full reader sweep](reader.md#check-all-reading-sizes).

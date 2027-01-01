# PebbleOS system fonts

The watch build uses a fixed-size model for its system fonts. It preserves
the pixels and spacing of the source bitmaps. The build takes a model
directory or a board kit. Reader `.inkpack` families and SDK `.inkfont`
outlines are separate formats.

Use a normal PebbleOS build for the board you intend to support. The
trainer reads its resolved font resources, including the internal emergency
font. It never needs to load a Python object from the build or to find an
SDK checkout. [Install the CLI](../README.md#get-started), then add the
training dependencies. Training uses PyTorch on the CPU. Verification
requires a C23 compiler.

```sh
python -m pip install '.[pebble]'
freeinktype pebble train --stock build-stock -o out/watch
freeinktype pebble verify out/watch --stock build-stock
```

The CLI works locally and never flashes a device. To use the output on a
watch, build PebbleOS with the FreeInkType integration.

## Start from the existing watch

```sh
freeinktype pebble extract --stock build-stock -o inputs/stock/flint
freeinktype pebble train --stock inputs/stock/flint -o out/stock-fit
freeinktype pebble verify out/stock-fit --stock inputs/stock/flint --sanitize
```

The extracted directory contains `stock.json`, version 3 `fonts/*.pbf` and
the message template `pebbleos.pot` when available. Extraction checks the
resource IDs, per-resource and bank CRCs, and the firmware's resource
version. Use the build directory that produced the pack. Copy the export
to another machine to train there. You can also give `train` the original
build directly. Use trusted local inputs. The verification commands compile
the generated C includes.

This first fit preserves the stock repertoire. For example, a Basalt fit
used 6,020 original targets and no extra letters or menus. To add Cyrillic
and symbols, specify `--fonts`. To include translations and the corresponding
extra characters, add `--packs`. For the reference results, use both options.

## Add languages

```sh
freeinktype pebble train --stock inputs/stock/flint \
  --fonts inputs/fonts --packs inputs/packs -o out/flint
freeinktype pebble verify out/flint --stock inputs/stock/flint \
  --packs inputs/packs --sanitize
```

The [input guide](reproducing.md) identifies each teacher and translation
pack. Gothic regular and bold use distinct fits at 14, 18, 24, 28 and 36.
The compiler keeps every existing drawing and adds missing characters.
Some additional scripts share 14 and 24 px masters across nearby sizes.
Emery retains its original palette emoji. Older boards keep monochrome
bitmaps. Basalt needs Flint's monochrome masters to fill missing menu icons.
Add `--emoji-dir inputs/stock/flint/fonts` on that board.

| Platform | Original unique characters | With additions | Exact targets | Menu locales added |
| --- | ---: | ---: | ---: | ---: |
| Basalt | 585 | 990 | 9,834 | 8 |
| Flint | 1,833 | 2,701 | 16,059 | 16 |
| Emery | 1,833 | 3,528 | 17,795 | 19 |

English was already built in. The added locales include regional variants
and partial translations. See the [matched builds](reproducing.md#matched-watch-builds)
for app and resource sizes.

Unique characters count the union of Unicode numbers across system faces,
including symbols. Targets count separate character, size and face
combinations. The emergency fallback shares Gothic 14. Counts come from
`labels.json`. A missing character in one face may be present in another.

* Basalt includes German, Spanish, French, Italian, Polish, Portuguese,
  Russian and Ukrainian alongside English.
* Flint adds Catalan, Czech, Danish, Canadian French, Dutch, Slovak,
  Swedish and Bulgarian.
* Emery adds Japanese, Simplified Chinese and Traditional Chinese to the
  Flint selection.

Two French locales count separately. A menu can
include English fallback strings. The translated entries come from the
selected pack release, including a partial legacy Bulgarian catalogue.
The additions include Hebrew on all three boards, selected kana on Flint
and Emery, and Arabic on Flint. East Asian menu characters are a subset
of book coverage. Verify your own text before deployment.

## How the watch recovers a glyph

1. On the host, the trainer records each bitmap, advance and bearing. A
   PyTorch network learns the probability of a one-bit pixel from eleven
   neighboring bits. The compiler evaluates all 2,048 contexts once.
2. An entropy coder records the remaining decisions, so a rare stroke
   survives even when the predictor gives it low probability. Sparse binary
   projections mix many supervised examples into shared weights.
3. At layout time a query with the face and Unicode number returns the
   advance and a group number from internal flash. On a cold draw the C
   decoder reads one 256-byte group for a nonresident face. Gothic 14
   can draw from the app without that read.
4. The decoder reconstructs the metrics and mask and uses the existing
   text renderer. A small shared ring caches masks that fall between the
   platform cache and the ring's limit. Custom app fonts keep their
   existing path.

Trained weights retain information about every target. This is lossless
compression for known examples. The device does not predict unseen letters.
The checker compares the original bitmaps and metrics independently with
the labels, then decodes every target with the C runtime. It also tests
short output buffers, failed reads and menu lookups. The verification set
includes a digest of the labels and masks. Keep it together with the
generated weights. Regenerate the set if a source or the trainer changes.

## Use the result

If you have the prebuilt board kit, you can skip training. In a PebbleOS
tree with the opt-in integration, pass
`-DFREEINK_SYSTEM_ZIP:FILEPATH=/absolute/path/to/FreeInkType-Pebble-0.1.0.zip`
when configuring the build. CMake checks the ZIP against its pinned
checksum and extracts the files for the selected board.

For a custom model, set `FREEINK_SYSTEM_DIR` to the absolute model directory.
Choose only one of these options. Use a separate build directory for the
stock firmware.

```sh
pbl -b build-fit configure --board asterix -DCONFIG_RELEASE=y \
  -DFREEINK_SYSTEM_DIR:PATH="$PWD/out/flint" pebble/apps/normal
pbl -b build-fit build
freeinktype pebble verify out/flint --stock inputs/stock/flint \
  --packs inputs/packs --source . --build build-fit
```

`--source` checks the firmware copies of the decoder against the compiler.
`--build` checks the final `system_resources.pbpack` and internal fallback.
It rejects a build with the original font bodies, a missing resource, or
weights that differ from the model. The integration keeps font resource
identities and replaces their bodies with one-byte placeholders.

Only `manifest.json`, `FreeInkModel.inc`, `FreeInkSlots.inc` and `experts.bin`
are required for a firmware build without translations. With menus the build
also needs `FreeInkMenus.h`, `FreeInkDictionary.inc` and `menus.bin`. Keep the
remaining inputs and verification records on the host.

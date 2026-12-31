# Reproduce the reference builds

The source checkout, an offline input directory and two host C compilers
(or one compiler that supports both C11 and C23) are enough to repeat the
model builds. No reader firmware checkout or connected watch is needed.
For an ordinary build with your own inputs use the individual
[reader](reader.md) or [watch](watch.md) commands. The reference run
also checks the exact output bytes.

## Environment

The reference host used Python 3.13.18 on Apple silicon, Apple Clang 21,
and the package versions in [reference-requirements.txt](reference-requirements.txt).
Torch uses a fixed seed and one CPU thread. Results on another system can
vary with the floating-point kernels, font libraries and Unicode tables.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -c docs/reference-requirements.txt '.[crosspoint,pebble]'
python -m unittest discover -s tests -v
```

The unit tests make their own small watch resources. The reference run uses
the real stock resources and fonts below. The terminal commands assume a
POSIX shell. Set `CC` to a compiler executable if `cc` lacks C23 support.
Use `--sanitize` when AddressSanitizer and UBSan are available.

## Inputs

Keep your own local copy of the original resources. The project ships
checksums and recipes. Put your copies in this layout.

```text
inputs/
  stock/
    flint/    stock.json, fonts/*.pbf, pebbleos.pot
    basalt/   stock.json, fonts/*.pbf, pebbleos.pot
    emery/    stock.json, fonts/*.pbf, pebbleos.pot
  fonts/      ten teacher files
  packs/      manifest.json, 21 locale.pbl files
    legacy/   one SHA-256-named Bulgarian pack
```

For each stock build, export its own board's resources. Use a normal release
build with `FREEINK_SYSTEM_DIR` unset. The reference builds were checked at
PebbleOS revision `e2014b5085fda08d5d724cf6ec00a4b0fb4bf197` with
PebbleOS SDK 0.1.21. Use `asterix` for Flint, `snowy@dvt` for Basalt and
`obelix@pvt` for Emery. For example, from a PebbleOS environment with
the CLI on your path, run

```sh
pbl -b build-stock configure --board asterix -DCONFIG_RELEASE=y pebble/apps/normal
pbl -b build-stock build
freeinktype pebble extract --stock build-stock -o inputs/stock/flint
```

The font teachers below identify the exact variants. [Input hashes](../src/freeinktype/inputs.sha256)
are authoritative. Upstream branches and even TTF timestamps can change.
You can run a new fit with different inputs using `pebble train` and
`crosspoint train` independently.

| Local file | Reference teacher |
| --- | --- |
| `Inter-regular.ttf` | Inter 4.001, static instance at `wght=400,opsz=14` from [Inter](https://github.com/google/fonts/tree/main/ofl/inter) |
| `Literata-regular.ttf`, `Literata-bold.ttf`, `Literata-italic.ttf`, `Literata-bolditalic.ttf` | [Literata](https://github.com/googlefonts/literata/tree/main/fonts/ttf) 3.103 static TTFs |
| `NotoSansExtended-regular.ttf` and `NotoSansExtended-bold.ttf` | Noto Sans 2.015, the regular and bold sources under `lib/EpdFont/builtinFonts/source/NotoSans` in the reader source archive |
| `NotoSansKR-oracle.ttf` | [Noto Sans KR](https://github.com/google/fonts/tree/main/ofl/notosanskr) variable 2.004-H2 |
| `SofiaSansCondensed[wght].ttf` and `SofiaSansCondensed-SemiBold.ttf` | [Sofia Sans Condensed](https://github.com/googlefonts/Sofia-Sans) 4.101 variable and static semibold |

For menus, use [the reference translation release](https://github.com/coredevices/pebbleos-translations/releases/tag/packs-52908478909-1).
The manifest's `languages` entries identify each `<locale>.pbl`.
In `legacyLanguages`, take the `bg_BG` entry and save its pack as
`legacy/<sha256>.pbl`. Keep the original manifest. No pack is downloaded
by the CLI. The `.pot` timestamp can vary, so the file checksum is
excluded. The resulting menu hashes still check the selected keys.

## Run the reference recipes

```sh
(cd inputs && shasum -a 256 -c ../src/freeinktype/inputs.sha256)
freeinktype reproduce --inputs inputs -o out/reference --sanitize
```

The CLI checks 147 input hashes before training. It runs the three board fits, trains three custom families, exports all
three reader libraries and tests their C decoders. It compares 36 files
against [the reference manifest](../src/freeinktype/reference.json).
On success, `verified.json` lists those hashes. A different hash is
reported even if the native decoder passes. To retain nonreference output,
use an individual command on a fresh path.

**Watch checks.** Compare the original metrics and pixels to the targets,
then reconstruct all 43,688 targets with the watch C decoder. These include
28,736 stock targets, with the internal fallback shared, plus 14,952
additions. Check every key, translation, missing entry, byte prefix and
resource-read failure. The integrated firmware test is separate. Run
`pebble verify` with `--build` and `--source` after compiling the watch.

**Reader checks.** Walk Unicode coverage, metrics and shared layout codes,
test selected styles, scripts and regions, malformed packs and capacity
checks, and render all 4,612 trained forms in the three example families.
The [15-size sweep](reader.md#check-all-reading-sizes) runs separately.
It checks mask integrity. The comparison to the original pixels applies
only to the watch builds.

## Matched watch builds

The table measures `pebbleos.bin` plus `system_resources.pbpack` on the
revision above. The new builds include the companion PebbleOS patch
(`PebbleOS-FreeInkType.patch`, SHA-256
`6452c7a2256de923106e827b9c2f8dd8c3e04cb1d915235d869f9c4acafb77ef`).
App space and system resources occupy separate regions.
The Emery image includes a 4,096-byte header. RAM is the linker's static
RAM delta. Runtime stacks, heaps, energy and battery life require separate
measurements.

| Board | Stock app | New app | Stock resources | New resources | Combined saving | Extra static RAM |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Flint | 951,987 | 1,007,027 | 760,508 | 663,293 | 42,175 | 1,536 |
| Basalt | 920,363 | 966,187 | 522,280 | 466,432 | 10,024 | 1,440 |
| Emery | 2,007,404 | 2,083,628 | 891,919 | 793,850 | 21,845 | 928 |

All quantities are bytes. The reference Flint build reserves less app
space for the translation dictionary, leaving 8,781 bytes free in the app
partition. A different compiler, resource set or firmware version can move
these totals. Watch emulator tests cover the display and locale selection.
No battery estimate follows from a byte count.

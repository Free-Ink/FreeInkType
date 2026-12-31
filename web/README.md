# FreeInkType on the web

This directory builds [font.ink](https://font.ink/), the downloadable research paper and a single-file edition for offline reading.

The **neural specimen** compiles this checkout’s small C11 library to WebAssembly. It reads the same four model assets as the embedded decoder. Web smoothing renders at triple resolution and filters the coverage for a browser display. Turn it off to see the original 42 px and 27 px masks with four levels of ink. The fixed-size example reports exact reconstruction of the training bitmaps and spacing.

The **outline specimen** uses the FreeInk SDK. It supplies the typography on the page, the script atlas, three downloadable outline files, the converter and the browser kit. Use `.inkfont` for SDK outlines. Readers with the neural decoder install `.inkpack` families built by the [CLI](../docs/reader.md#train-a-family).

The three [downloadable neural families](families/) each contain four styles.
The live previews read the actual `.inkpack` bytes from the download ZIP and
pass them to the C decoder with the same fallback family as the reader.
The ZIP contains one neural pack and its license. The model works without any packs.
The [storage comparison](measurements/family-sizes.json) includes the small model
once and adds the uncompressed pack sizes. To reproduce it, install the CLI training
dependencies, put the twelve source files from [the manifest](families/sources.json)
in a directory and run `python web/measurements/family_sizes.py /path/to/fonts`.
It checks the input hashes, trains each pack again and measures four standalone
outline faces using the same characters. The watch results use the
[matched builds](../docs/reproducing.md#matched-watch-builds) and
[character and menu counts](../docs/watch.md#add-languages).

## Build

Use Python 3.11 or later, uv, Zig 0.17.1, Node.js, curl and Playwright Chromium. The checks also use a C++17 compiler and Poppler’s PDF tools. Run the following from the repository root.

The combined site needs a [FreeInk SDK checkout](https://github.com/Free-Ink/freeink-sdk) for the outline tools. The default location is `../freeink-sdk`. Set `FREEINK_SDK` to an absolute path for another location. This edition was tested with SDK revision `554e5141b67806c3371a50e1297b3115fbeead1b`. The build checks the digest of the relevant sources in [edition.json](edition.json). The standalone CLI builds neural fonts without the SDK.

```sh
uv run --no-project --with playwright==1.66.1 playwright install chromium
uv run --no-project web/stage.py
python3 -m http.server 8774 --bind 127.0.0.1 --directory build/font-ink
```

Open [the preview](http://127.0.0.1:8774/). The first build fetches checksum-verified converter dependencies into `build/converter-cache`. The converter processes selected fonts in the browser. To build only the offline HTML and authored PDF, run `uv run --no-project web/build.py`. Open `build/FreeInk.html` or `build/FreeInkType.pdf` directly.

## Verify

Leave the preview server running and open a second terminal at the repository root.

```sh
uv run --no-project --with playwright==1.66.1 --with fonttools==4.69.1 python web/check.py --screenshots
uv run --no-project --with playwright==1.66.1 python web/browser/check.py
uv run --no-project --with playwright==1.66.1 python web/converter/check.py
```

The checks cover offline rendering, all ten neural families in four styles, native two-bit output, desktop and mobile layouts, the PDF, the downloadable files, the converter and a browser kit on an isolated origin. Screenshots go to `build/site-qa`.

## Rebuild a downloadable family

Use the [reader training setup](../docs/reader.md#train-a-family). The source
directories and SHA-256 checksums of the four input faces are in
[sources.json](families/sources.json). Verify the files before training.
Pass the faces as regular, bold, italic and bold italic. The Adobe filenames
use `It` for italic and `BoldIt` for bold italic.

| Output family | Source | Training options |
| --- | --- | --- |
| FreeInkBook | Lora | `--serif --scripts latin,cyrillic` |
| FreeInkClear | Source Sans 3 | `--scripts latin,greek,cyrillic` |
| FreeInkMono | Source Code Pro | `--scripts latin` |

Write to a fresh output directory. Verify the trained family against the
small library before replacing its copy in `web/families/`. Keep the
copyright notices and SIL Open Font License with each family.

## Edition data

The HTML uses decimal KB and MB. The paper and [measurements](measurements/) preserve precise measurements for the tested editions. The outline flash study measures built-in data. The model totals exclude layout tables and decoder code. The three outline downloads each have their own headers and indexes.

Keep [the outline notices](Edition-LICENSE.txt) with the downloads. The build includes the model’s source notices and licenses in the credits. Source terms are in [LICENSE](LICENSE) and the [repository notices](../NOTICE.md).

Only `build/font-ink` is the public asset directory. The main Wrangler configuration stages it from this repository. The separate www configuration redirects to the canonical domain. Building or checking the site does not publish it.

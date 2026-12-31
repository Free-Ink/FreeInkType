# FreeInk Han in native browser text

Build from the repository root with the [web edition prerequisites](../README.md) and run the offline Chromium checks.

```sh
uv run --no-project web/native-han/build.py
uv run --no-project web/native-han/check.py
```

Open `build/FreeInkHanLab.html` locally. Select Simplified Chinese, Traditional Chinese or Japanese regional forms, edit the sample and use the browser zoom controls. The page contains the bank, decoder, font metadata and license notices. Wrangler excludes the demo from the public site.

The build uses FontTools for standard TrueType metadata. In the browser, the WebAssembly decoder reads FreeInk Han v4 and expands each drawing into a simple TrueType glyph. JavaScript assembles the character map, metrics, offsets and table checksums. A FontFace registered with the document supplies native text. Changing region rebuilds the font and removes the previous face from the document.

## Scope and measurements

The input bank is 394,830 bytes. Each reconstructed font covers the same 10,891 BMP code points. In this build the Simplified Chinese font uses 4,827,152 bytes, Traditional Chinese 4,869,928 bytes and Japanese 4,818,464 bytes. These are in-memory font file lengths. Peak memory also includes temporary tables, the decoder and browser caches. The displayed time includes reconstruction and FontFace loading, excluding WebAssembly startup, network transfer and painting.

The checks parse all three fonts, compare their Unicode maps with the edition, verify contours and checksums, and inspect the actual font Chromium selects for the sample. They do not establish visual equivalence for every glyph. The outlines retain the lossy fitting of the source bank. This experiment supports one regional setting at a time and has no shaping or hinting tables. It only handles the bundled file.

Before using this on a production site, benchmark initial load and memory on mobile against WOFF2 subsets for the same pages. Check Safari and Firefox, missing glyph fallback, and mixed-language passages. The synchronous conversion currently runs on the main thread.

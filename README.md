# FreeInkType

FreeInkType turns fonts into compact models for embedded displays. Train on
your computer, then use the C runtime to draw each glyph as you need it.
The device runs without Python, PyTorch or FreeType.

## Choose an output

| What you want | Where to start |
| --- | --- |
| Scalable multilingual text | [Build a C11 library](docs/reader.md#build-the-library) with ten book families and shared script models. Three storage profiles cover the same characters. |
| A family to test in your project | [Load a sample pack](docs/reader.md#load-a-family) with four styles. |
| Your own typeface | [Train an `.inkpack` family](docs/reader.md#train-a-family) from TTF or OTF files. Supply a regular face and optionally bold, italic and bold italic. |
| Pixel-perfect monochrome text | [Train a fixed-size font](docs/watch.md) from existing system fonts. Verify every pixel, bearing and advance at each trained size. |

For small screens where a single pixel can change a letter, the fixed-size
model reproduces the source bitmaps exactly. For adjustable reading sizes,
the scalable model learns a compact shape and reconstructs it at the requested
size. Both draw from the character set you build into the model.

The small model includes 41,503 characters across ten families in 543 KB
of model data. It needs no installed font files. Load an optional `.inkpack`
to add a family. For fine detail at any scale, [convert a TrueType face](https://font.ink/convert/)
and install the standalone `.inkfont` with the FreeInk SDK outline renderer.
[Compare storage costs](https://font.ink/#font-cost)
or [build the site locally](web/README.md).

## Get started

From the repository root, use Python 3.11 or newer.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
freeinktype --help
```

The quickest first build is the [small multilingual library](docs/reader.md#build-the-library).
It includes pretrained models, so you can build and verify it with a C11
compiler and no font files or SDK checkout. The training guides above cover
the extra dependencies for your own fonts.

See [verification and reference builds](docs/reproducing.md) for the test
inputs, measurements and commands to reproduce them.

## License

The CLI and documentation use the [MIT License](LICENSE). See the
[component notices](NOTICE.md) for the watch decoder, pretrained models
and training inputs.

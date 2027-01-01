# FreeInkType

FreeInkType turns fonts into compact models for embedded displays. Train on
your computer, then use the C runtime to draw each glyph as you need it.
The device runs without Python, PyTorch or FreeType.

## Choose a renderer

| What you want | Where to start |
| --- | --- |
| Multilingual text at preset sizes | [Embed the pretrained C11 reader model](docs/reader.md#build-the-library). The small profile draws 41,503 characters across ten families from 543 KB of model data. No font installation is required. |
| More families for the reader model | [Load a sample](docs/reader.md#load-a-family) or [train an `.inkpack`](docs/reader.md#train-a-family) from TTF or OTF files. One pack adds up to four styles and reuses shared scripts. |
| Exact pixels at fixed sizes | [Train a system font model](docs/watch.md) from existing bitmaps and optionally include menu translations in the device build. |
| Scalable outlines | [Convert a TrueType face](https://font.ink/convert/) to a standalone `.inkfont` for the [FreeInk SDK outline renderer](https://github.com/Free-Ink/freeink-sdk/blob/main/libs/font/FreeInkNoto/CARD-FONTS.md). |

The fixed-size model reproduces source bitmaps exactly. The scalable model
reconstructs each character at the requested size. Fine details can differ
from the original. Both draw from the character set built into the model.

The [FreeInk Han outline file](https://font.ink/#outlines) used 89% less
space than a TrueType subset covering the same 10,891 characters. This
measurement applies to the regional Han format. Savings depend on the font.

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

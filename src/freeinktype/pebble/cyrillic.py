"""Fit Cyrillic to the optical sizes of the board's Gothic family."""

import unicodedata

import freetype as ft
import numpy as np
import uharfbuzz as hb

from .fit_symbols import symbols
from .gothic_hint import fitted, trim
from .system_labels import SIZES, Label


def raster(font, index):
    font.load_glyph(index, ft.FT_LOAD_RENDER | ft.FT_LOAD_MONOCHROME | ft.FT_LOAD_TARGET_MONO)
    g = font.glyph
    data = np.array(g.bitmap.buffer, "u1").reshape(g.bitmap.rows, g.bitmap.pitch)
    pixels = np.unpackbits(data, axis=1)[:, : g.bitmap.width]
    return trim((g.bitmap_left, -g.bitmap_top, (g.advance.x + 32) // 64, pixels))


def gothic_targets(directory, face, height, bold, stock):
    # Match the source used for notifications, including the localized letter forms.
    idx = SIZES.index(height)
    path = directory / (
        "SofiaSansCondensed-SemiBold.ttf" if bold else "SofiaSansCondensed[wght].ttf"
    )
    sofia = ft.Face(str(path))
    shaper = hb.Font(hb.Face(path.read_bytes()))
    if sofia.has_multiple_masters:
        weight = 600 if bold else 400
        sofia.set_var_design_coords([weight])
        shaper.set_variations({"wght": weight})
    sofia.set_pixel_sizes(0, (14, 17, 22, 28, 34 - int(bold))[idx])
    noto = ft.Face(
        str(directory / ("NotoSansExtended-bold.ttf" if bold else "NotoSansExtended-regular.ttf"))
    )
    noto.set_pixel_sizes((10, 12, 15, 19, 23)[idx], (12, 15, 20, 25, 31)[idx])
    base = {}
    for cp, item in stock.items():
        pixels = np.unpackbits(np.frombuffer(item.pixels, dtype="u1"), bitorder="little")
        base[chr(cp)] = (
            item.left,
            item.top - height,
            item.advance,
            pixels[: item.width * item.height].reshape(item.height, item.width),
        )
    targets = fitted(base)
    for cp in range(0x400, 0x530):
        c = chr(cp)
        if c in targets or unicodedata.category(c).startswith("M"):
            continue
        if sofia.get_char_index(cp):
            buf = hb.Buffer()
            buf.add_str(c)
            buf.guess_segment_properties()
            buf.language = "ru"
            hb.shape(shaper, buf, {"locl": True})
            targets[c] = raster(sofia, buf.glyph_infos[0].codepoint)
        else:
            index = noto.get_char_index(cp)
            if not index:
                raise ValueError(f"Missing letter U+{cp:04X}")
            x, y, a, mask = raster(noto, index)
            x = max(0, x)
            targets[c] = (x, y, max(a, x + mask.shape[1] + 1), mask)
    targets.update(symbols(directory, height))
    for c, (x, y, advance, mask) in targets.items():
        if not mask.any():
            raise ValueError(f"Empty shape for U+{ord(c):04X}")
        h, w = mask.shape
        yield Label(
            ord(c),
            face,
            0,
            w,
            h,
            x,
            height + y,
            advance,
            np.packbits(mask, bitorder="little").tobytes(),
        )

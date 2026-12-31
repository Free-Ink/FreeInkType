"""Optical masters for shared symbols, independent of the chosen typeface."""

from pathlib import Path

import freetype as ft
import numpy as np

from .gothic_hint import trim


def outline_star(height=36):
    # An even pen and slightly rounded tips keep the five points distinct at ten pixels.
    angle = np.arange(10) * np.pi / 5
    r, pen = {
        14: (5, 0.56),
        18: (6, 0.64),
        24: (8, 0.80),
        28: (10, 0.91),
        36: (12, 1.05),
    }[height]
    radius = np.tile([r, r * 0.48], 5)
    points = np.c_[14 + radius * np.sin(angle), 14 - radius * np.cos(angle)]
    grid = np.stack(np.meshgrid(np.arange(29), np.arange(29)), axis=-1)
    d = np.full(grid.shape[:2], np.inf)
    for p, q in zip(points, np.roll(points, 1, 0)):
        v = q - p
        t = ((grid - p) @ v / (v @ v)).clip(0, 1)
        d = np.minimum(d, np.linalg.norm(grid - p - v * t[..., None], axis=-1))
    _, _, _, m = trim((0, 0, 0, (d <= pen).astype("u1")))
    return 1, -m.shape[0] + 1, m.shape[1] + 2, m


def raster(face, char, px):
    face.set_pixel_sizes(0, px)
    face.load_char(char, ft.FT_LOAD_RENDER | ft.FT_LOAD_MONOCHROME | ft.FT_LOAD_TARGET_MONO)
    g = face.glyph
    a = np.array(g.bitmap.buffer, dtype=np.uint8).reshape(g.bitmap.rows, g.bitmap.pitch)
    mask = np.unpackbits(a, axis=-1)[:, : g.bitmap.width]
    return trim((g.bitmap_left, -g.bitmap_top, int(g.advance.x + 32) // 64, mask))


def symbols(source: Path, height=36):
    em = {14: 12, 18: 15, 24: 20, 28: 25, 36: 31}[height]
    noto = ft.Face(str(source / "NotoSansExtended-regular.ttf"))
    korea = ft.Face(str(source / "NotoSansKR-oracle.ttf"))
    korea.set_var_design_coords([500])
    inter = ft.Face(str(source / "Inter-regular.ttf"))
    table = {}
    for face, px, cps in (
        (korea, 27, "☆★♩♪♫♬♭♯✓≤≥≠≈∑∞∫∆√∂∇∏∈∧∨∅∝∠∩∪∴≡≪≫−⊕◊◉●▲△☏◆◯◎■□←↑→↓"),
        (inter, 29, "⌘⌥⌫⏎⌃⎋✗↳"),
        (noto, 30, "".join(map(chr, range(0x20A0, 0x20D0))) + "№"),
    ):
        for c in cps:
            if not face.get_char_index(ord(c)):
                continue
            _x, y, adv, m = raster(face, c, round(px * em / 31))
            h, w = m.shape
            if c in "♩♪♫♬♭♯":
                adv = w + 3
            if h and w and h * w <= 1024:
                table[c] = (max(1, (adv - w) // 2), y, max(adv, w + 2), m)
    table["☆"] = outline_star(height)
    return table

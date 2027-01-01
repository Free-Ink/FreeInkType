"""Fit one scalable monochrome Noto Sans projection from hinted TTF samples."""

import argparse
import hashlib
import json
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

import freetype as ft
import numpy as np

from freeinktype.crosspoint import field_fit, neural_pack
from freeinktype.output import destination

# The native book alphabet, its ligatures, and the additional Latin and Cyrillic UI letters.
RANGES = """
0021-007E 00A1-00AC 00AE-0107 010C-0113 0116-011B 011E-011F 0122-0123 0128-012B
012E-0131 0136-0137 0139-013E 0141-0148 014C-014D 0150-0155 0158-015B 015E-0165
016A-016B 016E-017E 018F 01A0-01A1 01AF-01B0 0218-021B 0226-0233 0259
0401-040C 040E-044F 0451-045C 045E-045F 0490-0493 049A-049B 04A2-04A3 04AE-04B1
04D8-04D9 04E8-04E9 1EA0-1EF9 2013-2026 2116 FB00-FB04
"""
FONTS = {
    "NotoSans-SemiBold.ttf": "f392c1b0ca7861be781481fb661b337370c3261e1f9e5613be21a8ac4f068495",
    "NotoSans-ExtraBold.ttf": "d68a0c2644d859f6555ffd75141f3ac27f37811fdad92bce029b0e723ee21b81",
}


def characters():
    for token in RANGES.split():
        ends = token.split("-")
        yield from range(int(ends[0], 16), int(ends[-1], 16) + 1)


# The same 1024-cell response budget as a book letter. Shift the projection's
# pitch codes up to reach finer grids for small counters and accents.
GRID_OFFSET = 16
SAMPLES = range(15, 47)


def field(key, grid, x, y, image):
    rows, cols = np.nonzero(image)
    if not len(rows):
        raise ValueError(f"Empty training sample {key:x} at {grid} px")
    top, left = int(min(rows)), int(min(cols))
    tight = image[top : max(rows) + 1, left : max(cols) + 1]
    packed = np.packbits(tight, axis=1, bitorder="little")
    return field_fit.Example(
        key,
        0,
        grid,
        max(1, x + left),
        y + top,
        tight.shape[1],
        tight.shape[0],
        tuple(int.from_bytes(row, "little") for row in packed),
    )


@lru_cache(maxsize=512)
def pixels(example):
    return np.array(
        [[(row >> x) & 1 for x in range(example.w)] for row in example.rows], dtype=np.int32
    )


@lru_cache
def font(path):
    return ft.Face(str(path))


def sample(path, key, px, threshold, reference=False):
    face = font(path)
    cp = key & 0xFFFF
    if not face.get_char_index(cp):
        raise ValueError(f"No reference for U+{cp:04X}")
    # Use the source TTF's fractional point size when sampling at 150 dpi.
    pt = round(px * 72 / 150)
    if reference and round(pt * 150 / 72) == px:
        face.set_char_size(pt << 6, pt << 6, 150, 150)
    else:
        face.set_pixel_sizes(0, px)
    face.load_char(cp, ft.FT_LOAD_RENDER | ft.FT_LOAD_NO_BITMAP | ft.FT_LOAD_FORCE_AUTOHINT)
    glyph = face.glyph
    bitmap = glyph.bitmap
    cells = np.asarray(bitmap.buffer, dtype=np.uint8).reshape(bitmap.rows, bitmap.pitch)
    return field(
        key, px, glyph.bitmap_left, -glyph.bitmap_top, cells[:, : bitmap.width] >= threshold
    )


@lru_cache(maxsize=8192)
def overlaps(n, out, source_step, output_step):
    # Integer intersection lengths, in the same units as menu_draw in the C decoder.
    start = np.arange(n, dtype=np.int32) * source_step
    dest = np.arange(out, dtype=np.int32)[:, None] * output_step
    end = np.minimum(start + source_step, dest + output_step)
    return np.maximum(0, end - np.maximum(start, dest))


def resample(e, h, w, step, grid):
    x = overlaps(e.w, w, step, grid)
    y = overlaps(e.h, h, h, e.h)
    coverage = y @ pixels(e) @ x.T
    ink = 2 * coverage >= grid * e.h
    if not ink.any():
        ink.flat[coverage.argmax()] = True
    return ink


def project(e, px):
    def scale(n):
        r = (abs(n) * px + e.grid // 2) // e.grid
        return -r if n < 0 else r

    y = scale(e.y)
    w = max(1, scale(e.w))
    h = max(1, scale(e.y + e.h) - y)
    return max(1, scale(e.x)), y, resample(e, h, w, px, e.grid)


def structure(mask):
    """Count 8-connected components and their holes on a padded bit grid."""
    width = mask.shape[1] + 1
    padded = np.zeros((len(mask), width), np.uint8)
    padded[:, :-1] = mask
    cells = int.from_bytes(np.packbits(padded, bitorder="little"), "little")
    # Euler characteristic = vertices - edges + faces.
    x, y = cells | cells << 1, cells | cells << width
    euler = (x | x << width).bit_count() - x.bit_count() - y.bit_count() + cells.bit_count()
    parts = 0
    while cells:
        island = cells & -cells
        while True:
            row = island | (island << 1) | (island >> 1)
            grown = cells & (row | row << width | row >> width)
            if grown == island:
                break
            island = grown
        parts += 1
        cells ^= island
    return parts, parts - euler


def geometry(e, references, weights):
    # Fit both sides of the baseline so descenders do not change the x-height.
    def box(a):
        return a.x, -a.y, a.w, a.y + a.h

    offsets = np.arange(-5, 6)
    options = np.array(box(e))[:, None] + offsets
    estimates = (options[:, :, None] * np.array(SAMPLES) + e.grid // 2) // e.grid
    estimates[0] = estimates[0].clip(min=1)
    targets = np.array([box(a) for a in references])
    errors = (abs(estimates - targets.T[:, None]) * weights).sum(2) + abs(offsets) * 0.016
    x, top, w, bottom = map(int, options[np.arange(4), errors.argmin(axis=1)])
    return field(
        e.key, e.grid, x, -top, resample(e, max(1, top + bottom), max(1, w), max(1, w), e.w)
    )


@lru_cache
def references(path, key):
    def cutoff(px):
        return round(np.interp(px, [14, 17, 21, 25], [112, 120, 128, 144]))

    return [sample(path, key, p, cutoff(p), reference=True) for p in SAMPLES]


def train_letter(job):
    path, key = job
    samples = references(path, key)
    high = structure(pixels(sample(path, key, 90, 128)))
    # Estimate the face's straight stem from lowercase L. Only supervise it on
    # letters with the same baseline stroke across the reference renders.
    stems = [t.rows[-1].bit_count() for t in references(path, ord("l"))]
    straight = sum(t.rows[-1].bit_count() == w for t, w in zip(samples, stems)) >= 0.85 * len(
        samples
    )
    # Favor small text, where one misplaced cell can close a counter.
    weights = np.array(SAMPLES, dtype=float) ** -1.45
    weights /= weights.sum()
    targets = [
        (t, pixels(t), structure(pixels(t)), s, float(w))
        for t, s, w in zip(samples, stems, weights)
    ]

    def score(e):
        loss = 0.00002 * e.w * e.h
        damaged = 0
        for t, truth, expected, stem, weight in targets:
            x, y, mask = project(e, t.grid)
            h, w = mask.shape
            rows, cols = min(h, t.h), min(w, t.w)
            common = int((mask[:rows, :cols] & truth[:rows, :cols]).sum())
            ink, source = int(mask.sum()), int(truth.sum())
            error = (ink + source - 2 * common + 0.6 * abs(ink - source)) / source
            distance = abs(x - t.x) + abs(y - t.y) + 0.55 * (abs(t.w - w) + abs(t.h - h))
            shape = structure(mask)
            damaged += shape not in (expected, high)
            error += 0.85 * (shape != high)
            if 0 in t.rows and mask.any(axis=1).all():
                error += 0.85
            if straight:
                error += 6 * abs(int(mask[-1].sum()) - stem)
            loss += weight * (error + 1.45 * distance / t.grid)
        return loss + 0.45 * damaged, damaged

    candidates = {}
    for thresholds in ((100, 128, 156), (84, 112, 144, 172)):
        for pitch in sorted(field_fit.PITCH):
            for cutoff in thresholds:
                original = sample(path, key, pitch + GRID_OFFSET, cutoff)
                for e in (original, geometry(original, samples, weights)):
                    if e.w * e.h <= 1024 and e not in candidates:
                        candidates[e] = score(e)
        if candidates and min(candidates.values())[1] == 0:
            break
    if not candidates:
        raise ValueError(f"No field fits U+{key & 0xFFFF:04X}")
    best = refine(candidates, score, high)
    if candidates[best][1]:
        raise ValueError(f"Unresolved stroke joins or holes for U+{key & 0xFFFF:04X}")
    return best


def refine(candidates, score, high):
    best = min(candidates, key=candidates.get)
    # A small mark can join its neighbor when resampled. Try nearby edges
    # on the best fields, keeping edits only if they fix more sizes.
    for e in sorted(candidates, key=candidates.get)[:18]:
        loss, errors = candidates[e]
        if not candidates[best][1]:
            break
        while errors:
            ink = pixels(e)
            before = structure(ink)
            padded = np.pad(ink, 1, mode="edge")
            adjacent = [
                padded[: e.h, 1:-1],
                padded[2:, 1:-1],
                padded[1:-1, : e.w],
                padded[1:-1, 2:],
            ]
            trial = None
            for y, x in zip(*np.nonzero(np.any(np.array(adjacent) != ink, axis=0))):
                changed = ink.copy()
                changed[y, x] ^= 1
                if not changed.any() or structure(changed) not in (before, high):
                    continue
                option = field(e.key, e.grid, e.x, e.y, changed)
                if (option.w, option.h) != (e.w, e.h):
                    continue
                value, count = score(option)
                if count < errors and value < loss:
                    trial, loss, remaining = option, value, count
            if trial is None:
                break
            e, errors = trial, remaining
            candidates[e] = loss, errors
            if loss < candidates[best][0]:
                best = e
    return best


def negative_pairs(codes, assignments, adjustments):
    groups = defaultdict(list)
    for i, cp in enumerate(codes):
        if cp in assignments:
            groups[assignments[cp]].append(i)
    pairs = []
    for a, b, value in neural_pack.KERN_PAIR.iter_unpack(adjustments):
        if value < 0:
            for left in groups[a]:
                for right in groups[b]:
                    pairs.append((left, right, -neural_pack.KERN_STEP * value))
    return np.array(pairs, dtype=np.int32).T


def fit_spacing(source, letters, assignments, adjustments):
    """Find one advance per character that leaves a gap after pixel rounding."""
    codes = [e.key & 0xFFFF for e in letters]
    advances = np.array([source.width(c) for c in codes])
    left, right, kern = negative_pairs(codes, assignments, adjustments)
    for px in SAMPLES:
        # Inactive rows must impose no minimum on either partner.
        sides = np.full((2, len(letters), 4 * px), -10000, dtype=np.int32)
        for i, e in enumerate(letters):
            x, y, ink = project(e, px)
            edge = x + ink.shape[1]
            advances[i] = max(advances[i], ((2 * edge - 1) * 500 + px - 1) // px)
            rows = sides[:, i, 2 * px + y : 2 * px + y + len(ink)]
            rows[0] = edge - ink[:, ::-1].argmax(1)
            rows[1] = 1 - x - ink.argmax(1)
            rows[:, ~ink.any(1)] = -10000

        # The reader rounds advance and kern separately in sixteenths of a pixel.
        gap = (sides[0, left] + sides[1, right]).max(1)
        scale = px * 16
        required = gap * 16 - 8 + (kern * scale + 500) // 1000
        np.maximum.at(advances, left, (required * 1000 - 500 + scale - 1) // scale)

    digits = [codes.index(c) for c in range(48, 58)]
    advances[digits] = max(advances[digits])
    return [
        replace(e, advance=int(a), grid=e.grid - GRID_OFFSET) for e, a in zip(letters, advances)
    ]


def fit(directory, jobs):
    paths = []
    for name, expected in FONTS.items():
        path = directory / name
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f"Unexpected reference font: {path}")
        paths.append(path)

    codes = list(characters())
    examples, pairs = [], []
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        for weight, path in enumerate(paths):
            source = neural_pack.Source(path)
            inputs = [(path, 0x120000 + (weight << 16) + cp) for cp in codes]
            letters = list(pool.map(train_letter, inputs, chunksize=4))
            assignments, adjustments = neural_pack.pair_data([source, None, None, None], codes)
            examples.extend(fit_spacing(source, letters, assignments, adjustments[0]))
            pairs.append(neural_pack.encode_pairs(assignments, adjustments))
    if pairs[0] != pairs[1]:
        raise ValueError("The two UI faces no longer share kerning")
    weights = field_fit.fit(examples, neural_pack.LIMIT)
    if weights is None:
        raise ValueError("The menu projection exceeds the decoder limit")
    return {"Menu.net": weights, "Menu.gpos": pairs[0]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fonts", type=Path)
    parser.add_argument("-o", "--output", required=True, type=Path)
    parser.add_argument("-j", "--jobs", type=int, default=4)
    args = parser.parse_args()
    assets = fit(args.fonts, args.jobs)
    with destination(args.output) as out:
        sums = {}
        for name, payload in assets.items():
            (out / name).write_bytes(payload)
            sums[name] = hashlib.sha256(payload).hexdigest()
        (out / "checksums.json").write_text(json.dumps(sums, indent=2, sort_keys=True) + "\n")
    print(f"{sum(map(len, assets.values())):,} bytes in {args.output}")

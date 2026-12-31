"""Fit shared one-bit row predictors. Keep *every* weight and side bearing exact."""

import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

MASK = 0xFFFFFFFF
NETWORK = 1 << 11
COLOR = NETWORK + 4


def palette(item):
    data = item.pixels
    if data[0] == 8:
        raise ValueError("Tinted icon uses monochrome model")
    for i, b in enumerate(data):
        if i < 4:
            group = 0
        elif i < 4 + data[1]:
            group = 1
        else:
            group = 2 + (data[0] >> 2)
        prefix = 1
        for bit in range(7, -1, -1):
            v = (b >> bit) & 1
            yield COLOR + group * 255 + prefix, v
            prefix = 2 * prefix + v


def tinted(item):
    width = item.width
    stride = (width + 7) // 8
    assert item.pixels[:2] == b"\x08\0"
    assert int.from_bytes(item.pixels[2:4], "little") == stride * item.height
    for y in range(item.height):
        data = item.pixels[4 + y * stride : 4 + (y + 1) * stride]
        row = int.from_bytes(data, "big")
        assert not (row & ((1 << (stride * 8 - width)) - 1))
        yield int(f"{row:0{8 * stride}b}"[::-1], 2)


def events(item, size):
    if item.color:
        yield COLOR, int(item.pixels[0] == 8)
        if item.pixels[0] != 8:
            yield from palette(item)
            return
    # Most upright stems repeat entire scanlines, even across unrelated languages.
    older = prev = 0
    repeated = 0
    for row in tinted(item) if item.color else item.rows():
        yield NETWORK + int(bool(prev)) + 2 * repeated, int(row == prev)
        repeated = int(row == prev)
        if not repeated:
            state = 0
            context = prev << 2
            history = older << 1
            for x in range(item.width):
                bit = (row >> x) & 1
                yield ((history & 7) << 8) | ((context & 31) << 3) | state, bit
                state = ((state << 1) & 7) | bit
                context >>= 1
                history >>= 1
        older, prev = prev, row


def geometry(item, size):
    return item.width - item.advance, item.left, item.top + item.height - size, item.top - size // 4


def sign(v):
    return 2 * v if v >= 0 else -2 * v - 1


def priors(dataset, fonts):
    color = any(d["color"] for d in fonts.values())
    counts = [[0, 0] for _ in range(COLOR + 1 + 4 * 255 if color else COLOR)]
    axes = [Counter() for _ in range(4)]
    total = 0
    for name, group in dataset.items():
        size = fonts[name]["size"]
        for item in group.values():
            for count, v in zip(axes, geometry(item, size), strict=True):
                count[sign(v)] += 1
            for index, bit in events(item, size):
                counts[index][bit] += 1
            total += 1
    cuts = []
    for count in axes:
        amount = 0
        axis = [0]
        for i in range(31):
            amount += count[i]
            axis.append(i + 1 + (amount * 4064 + total // 2) // total)
        cuts.append(axis + [4096])
    p = [min(255, max(1, (a * 256 + 128 + (a + b) // 2) // (a + b + 1))) for a, b in counts]
    return cuts, p, counts[:NETWORK]


def neural_probabilities(counts, python=sys.executable):
    # The board build never imports PyTorch. Training may use a separate venv.
    predictor = Path(__file__).with_name("system_predictor.py")
    result = subprocess.run(
        [python, "-B", str(predictor)],
        input=json.dumps(counts),
        text=True,
        stdout=subprocess.PIPE,
        check=True,
    )
    report = json.loads(result.stdout)
    compiled = report.pop("prob")
    assert len(compiled) == NETWORK and all(0 < p < 256 for p in compiled)
    print("Stroke predictor", report, flush=True)
    return compiled, report


def encode(item, size, cuts, prob):
    low, span, bits = 0, MASK, 32

    def scale(start, count, shift):
        nonlocal low, span, bits
        unit = span >> shift
        low += start * unit
        span = count * unit
        while span < 1 << 24:
            span <<= 8
            low <<= 8
            bits += 8

    for axis, v in zip(cuts, geometry(item, size), strict=True):
        n = sign(v)
        if n > 255:
            raise ValueError("Metric outside 8-bit residual range")
        i = min(31, n)
        scale(axis[i], axis[i + 1] - axis[i], 12)
        if n >= 31:
            scale(n, 1, 8)
    for index, bit in events(item, size):
        p = prob[index]
        scale(p if bit else 0, 256 - p if bit else p, 8)

    # Any suffix leads to the same decoded result, including decoder lookahead.
    shift = span.bit_length() - 1
    unit = 1 << shift
    if (-low & (unit - 1)) + unit > span:
        shift -= 1
    bits -= shift
    code = (low + (1 << shift) - 1) >> shift
    n = (bits + 7) // 8
    return (code << (8 * n - bits)).to_bytes(n, "big")

"""Fit the same two-output binary projection the embedded reader evaluates.

The inputs are code points with style selectors. Each response starts with a
width and a sample scale. The remaining bits refine a local edge prediction.
The training examples and address matrix stay on the host.
"""

from collections import Counter
from dataclasses import dataclass
from itertools import pairwise
from struct import pack

WORD = 0xFFFFFFFF
WIDTH = 10
LANES = 2
MULTIPLIER = 0xF1A4CB3F
PITCH = (
    17,
    16,
    18,
    15,
    19,
    14,
    20,
    21,
    22,
    23,
    13,
    24,
    31,
    26,
    28,
    40,
    33,
    35,
    43,
    37,
    30,
    25,
    27,
    12,
)


@dataclass(frozen=True)
class Example:
    key: int
    advance: int
    grid: int
    x: int
    y: int
    w: int
    h: int
    rows: tuple

    def geometry(self):
        difference = self.w - (self.advance * self.grid + 500) // 1000
        return (self.x + difference // 2, self.y + self.h, difference, -self.y - self.grid * 2 // 3)

    def decisions(self):
        # Each row's first cell is its least significant bit. The box is tight.
        prev = left = right = 0
        for j, row in enumerate(self.rows):
            state = prior = 0
            for i in range(self.w):
                bit = (row >> i) & 1
                known = (
                    j == self.h - 1 and ((not i and not left) or (i == self.w - 1 and not right))
                ) or (i == self.w - 1 and j in (0, self.h - 1) and not prior)
                if known:
                    if not bit:
                        raise ValueError("Training example has an empty border")
                else:
                    yield ((prev >> i & 31) << 3) | state, bit
                state = (state << 1 & 7) | bit
                prior |= bit
            prev = row << 2
            left |= row & 1
            right |= row >> (self.w - 1)


def signed_code(value):
    return 2 * value if value >= 0 else -2 * value - 1


def train(examples):
    # This pack only trains the fourth token class, the family-specific letters.
    cuts = []
    for axis in zip(*(e.geometry() for e in examples)):
        count = Counter(map(signed_code, axis))
        total = 0
        cdf = [0]
        for i in range(31):
            total += count[i]
            cdf.append(1 + i + (total * 4064 + len(axis) // 2) // len(axis))
        cuts.append(cdf + [4096])
    counts = [[0, 0] for _ in range(256)]
    for example in examples:
        for key, bit in example.decisions():
            counts[key][bit] += 1
    p = [max(1, min(255, (256 * a + 128 + (a + b) // 2) // (1 + a + b))) for a, b in counts]
    return cuts, p


def scale_codes(grids):
    """Optimal prefix codes with a six-bit lookahead. Zero reuses another activation."""
    counts = Counter(grids)
    tokens = sorted(counts, key=lambda g: (-counts[g], g))
    # State is the number of occupied entries in a 64-entry decode table.
    states = {0: (0, ())}
    for grid in tokens:
        choices = {}
        for used, (cost, lengths) in states.items():
            for length in range(1, 7):
                end = used + (64 >> length)
                if end <= 64:
                    trial = cost + counts[grid] * length, lengths + (length,)
                    if end not in choices or trial < choices[end]:
                        choices[end] = trial
        states = choices
    _, lengths = min(states.values())
    result = {}
    table = bytearray()
    for length, grid in sorted(zip(lengths, tokens)):
        index = PITCH.index(grid) + 1 if grid else 0
        result[grid] = len(table) >> (6 - length), length
        table.extend([(length << 5) | index] * (64 >> length))
    # A single scale still consumes one bit. Both branches use the same scale.
    if len(tokens) == 1:
        table *= 2
    assert len(table) == 64
    return result, bytes(table)


def response(example, cuts, probabilities, codes):
    # Keep the high bits in a Python integer so carries reach earlier bytes.
    low, width, length = 0, WORD, 32

    def refine(start, count, shift):
        nonlocal low, width, length
        unit = width >> shift
        low += unit * start
        width = unit * count
        while width < 1 << 24:
            low <<= 8
            width <<= 8
            length += 8

    for cdf, value in zip(cuts, example.geometry()):
        n = signed_code(value)
        if n > 255:
            raise ValueError("Position exceeds model bounds")
        i = min(n, 31)
        refine(cdf[i], cdf[i + 1] - cdf[i], 12)
        if n >= 31:
            refine(n, 1, 8)
    for key, bit in example.decisions():
        p = probabilities[key]
        refine(p if bit else 0, 256 - p if bit else p, 8)

    # The shortest aligned subinterval fixes all the decisions. Remaining
    # bits may take either value, including those read by the last refill.
    shift = width.bit_length() - 1
    unit = 1 << shift
    if (-low & (unit - 1)) + unit > width:
        shift -= 1
    length -= shift
    value = (low + (1 << shift) - 1) >> shift
    advance = example.advance
    if not 0 <= advance < 3071:
        raise ValueError("Advance exceeds model bounds")
    head, n = (advance, 10) if advance < 1023 else ((1023 << 11) | (advance & 2047), 21)
    code, count = codes[example.grid]
    head = (head << count) | code
    n += count
    return (head << length) | value, n + length


def mix(x):
    x = ((x ^ (x >> 16)) * 0x7FEB352D) & WORD
    x = ((x ^ (x >> 15)) * 0x846CA68B) & WORD
    return x ^ (x >> 16)


def gates(key, edge):
    # Ten adjacent groups. Each sparse pair shares one 32-byte flash line.
    bits = 0
    for i in range(WIDTH):
        if edge or i % 3 == 0:
            gate = mix(key ^ (((17 + (i if edge else i // 3)) * 0x85EBCA77) & WORD))
        a, b = gate & 31, ((gate >> 5) & 3) | (gate & 28)
        bits |= (gate if edge else (1 << a) | (1 << b)) << (32 * i)
        gate >>= 10
    return bits


def rotate(value, shift):
    value &= WORD
    return ((value << shift) | (value >> (32 - shift))) & WORD


def packets(examples, cuts, p, codes):
    for example in examples:
        value, length = response(example, cuts, p, codes)
        padding = -length % 64
        value <<= padding
        for k in range((length + padding) // 64):
            key = example.key | (k << 21)
            order = (key * MULTIPLIER & WORD) >> 26
            shift = order & 31

            block = value >> (length + padding - (k + 1) * 64)
            a, b = rotate(block >> 32, shift), rotate(block, shift)
            yield key, (a << 32 | b) if order >= 32 else (b << 32 | a)


def solve(labels, rows, seed):
    # A banded linear solve over binary features. Each pivot carries 64
    # outputs together. A dependent row requests a new global seed.
    pivots = [None] * rows
    groups = rows // 32 - WIDTH + 1
    checks = []
    for key, (target, sparse) in labels.items():
        start = (mix(key ^ (0x9E3779B9 * seed & WORD)) * groups) >> 32
        bits = gates(key, True) if start < 2 or start + 2 >= groups else sparse
        pos = start * 32
        checks.append((pos, bits, target))
        while bits:
            offset = (bits & -bits).bit_length() - 1
            bits >>= offset
            pos += offset
            pivot = pivots[pos]
            if pivot is None:
                pivots[pos] = (bits, target)
                break
            bits ^= pivot[0]
            target ^= pivot[1]
        else:
            return None

    weights = [0] * rows

    def predict(pos, active):
        x = 0
        while active:
            x ^= weights[pos + (active & -active).bit_length() - 1]
            active &= active - 1
        return x

    for i in reversed(range(rows)):
        if pivots[i] is not None:
            bits, value = pivots[i]
            weights[i] = value ^ predict(i, bits)
    if any(predict(i, b) != y for i, b, y in checks):
        raise ArithmeticError("Training response mismatch")
    return pack(f"<{rows}Q", *weights)


def spans(examples):
    runs = []
    for e in examples:
        if runs and e.key == runs[-1][1] + 1 and e.key - runs[-1][0] < 2048:
            runs[-1][1] = e.key
        else:
            runs.append([e.key, e.key])
    return b"".join(pack("<I", (a << 11) | (b - a)) for a, b in runs)


def fit(examples, available):
    """Return the model bytes or None when a coarser training grid is needed."""
    if not examples or any(a.key >= b.key for a, b in pairwise(examples)):
        raise ValueError("Expected sorted, unique training keys")
    cuts, p = train(examples)
    codes, scales = scale_codes(x.grid for x in examples)
    labels = {k: (value, gates(k, False)) for k, value in packets(examples, cuts, p, codes)}
    frames = (max(labels) >> 21) * 2 + 3
    intervals = spans(examples)
    bounds = b"".join(pack("<31H", *c[1:-1]) for c in cuts)
    tree = pack("<256H", *p)
    payload = bounds + scales + tree + intervals
    payload += bytes(-len(payload) % 32)
    if frames > 256:
        return None
    for percent in (101, 103, 108, 120):
        rows = max(32 * WIDTH, (len(labels) * percent + 3199) // 3200 * 32)
        size = 32 + len(payload) + rows * 8
        if size > available:
            return None
        for seed in range(1, 9):
            weights = solve(labels, rows, seed)
            if weights is not None:
                header = pack(
                    "<4sIIIHBBIII",
                    b"FNE2",
                    size,
                    rows * LANES,
                    len(intervals) // 4,
                    frames,
                    seed,
                    1,
                    WIDTH | (2 << 8),
                    len(tree),
                    MULTIPLIER,
                )
                return header + payload + weights
    raise ValueError("Could not fit the projection with the allowed seeds")

"""Learn binary projections for width, expert selection and glyph shape.

The first layer stays in firmware. The second mixes several character targets
into each 256-byte group so an SPI watch needs just one bounded resource read.
No codepoint-to-glyph offset list is exported.
"""

import struct
from collections import defaultdict

MASK = (1 << 32) - 1
ROWS = 128
TAPS = 11


def mix(x):
    x &= MASK
    x = ((x ^ (x >> 16)) * 0x7FEB352D) & MASK
    x = ((x ^ (x >> 15)) * 0x846CA68B) & MASK
    return x ^ (x >> 16)


def head(key, seed, groups):
    start = (mix(key ^ (seed * 0x9E3779B9)) * groups) >> 32
    dense = start < 2 or start + 2 >= groups
    mask = 0
    for pos in range(10):
        if dense or pos % 3 == 0:
            gate = mix(key ^ ((17 + (pos if dense else pos // 3)) * 0x85EBCA77))
        a = gate & 31
        b = ((gate >> 5) & 3) | (a & 28)
        mask |= (gate if dense else ((1 << a) | (1 << b))) << (32 * pos)
        gate >>= 10
    return start * 32, mask


def gate(key, seed, lane):
    r = (key ^ (seed * 0x9E3779B9)) + (lane * 0x85EBCA77)
    mask = 0
    for i in range(TAPS):
        if not i % 4:
            val = mix(r)
            r += 0xC2B2AE35
        mask ^= 1 << (val & (ROWS - 1))
        val >>= 7
    return mask


def solve(labels, n):
    pivots = [None] * n
    for pos, mask, target in labels:
        while mask:
            shift = (mask & -mask).bit_length() - 1
            pos += shift
            mask >>= shift
            p = pivots[pos]
            if p is None:
                pivots[pos] = mask, target
                break
            mask ^= p[0]
            target ^= p[1]
        else:
            return None
    weights = [0] * n
    for pos in reversed(range(n)):
        if pivots[pos] is None:
            continue
        mask, value = pivots[pos]
        mask ^= 1
        while mask:
            value ^= weights[pos + (mask & -mask).bit_length() - 1]
            mask &= mask - 1
        weights[pos] = value
    return struct.pack(f"<{n}H", *weights)


def routing(labels):
    start = (len(labels) + 31) // 32
    for extra in (2, 4, 7, 11, 18, 30):
        # Even the smallest test set uses a ten-word band in the C decoder.
        n = max(10, start + extra) * 32
        for seed in range(1, 25):
            w = solve(((*head(k, seed, n // 32 - 9), v) for k, v in labels.items()), n)
            if w is not None:
                return seed, w
    raise ValueError("No routing fit")


def experts(items):
    # Longest targets first. Spread any unused capacity over small items.
    queue = sorted(items, key=lambda v: (-len(v[1]), v[0].key))
    if len(queue[0][1]) > ROWS:
        item = queue[0][0]
        raise ValueError(f"Activation too large for face {item.face} U+{item.cp:04X}")
    bins = defaultdict(list)
    groups = []
    for item, words in queue:
        n = len(words)
        for free in range(n, ROWS + 1):
            if bins.get(free):
                group = bins[free].pop()
                break
        else:
            group = len(groups)
            groups.append([])
            free = ROWS
        groups[group].append((item, words))
        bins[free - n].append(group)
    if len(groups[-1]) < 2:
        for group in reversed(groups[:-1]):
            last = group[-1]
            if len(group) > 2 and len(last[1]) + len(groups[-1][0][1]) <= ROWS:
                groups[-1].append(group.pop())
                break
    return groups


def fit_group(group):
    goals = [(item.key, lane, value) for item, target in group for lane, value in enumerate(target)]
    for seed in range(1, 256):
        weights = solve(((0, gate(k, seed, t), y) for k, t, y in goals), ROWS)
        if weights:
            return seed, weights
    raise ValueError("Unsolved expert")


def train(dataset, metadata, encode):
    # The emergency fallback must not read from external resources.
    partitions = defaultdict(list)
    for name, labels in dataset.items():
        md = metadata[name]
        block = 0 if md["n"] == 0 else (2 + int(md["size"] >= 24) if name.endswith("EMOJI") else 1)
        for item in labels.values():
            raw = encode(item, md["size"])
            assert len(raw)
            response = tuple(v[0] for v in struct.iter_unpack(">H", raw + bytes(len(raw) % 2)))
            partitions[block].append((item, response))
    selections = {}
    seeds = bytearray()
    body = bytearray()
    resident = 0
    maximum = 0
    users = []
    for band in sorted(partitions):
        groups = experts(partitions[band])
        print("Bank", band, len(partitions[band]), "examples", len(groups), "experts", flush=True)
        if len(groups) > 1024:
            raise ValueError("Expert index outside 10-bit range")
        base = len(seeds)
        for index, group in enumerate(groups):
            seed, block = fit_group(group)
            seeds.append(seed)
            body.extend(block)
            users.append(len(group))
            for item, response in group:
                assert item.key not in selections
                selections[item.key] = index << 6 | item.advance
                maximum = max(maximum, len(response))
                metadata[next_name(metadata, item.face)]["first"] = base
        if band == 0:
            resident = len(body)
    assert len(body) == 2 * ROWS * len(seeds) and min(users) > 1
    seed, layer = routing(selections)
    print(
        len(selections),
        "inputs",
        len(layer),
        "routing",
        len(body),
        "field bytes",
        min(users),
        max(users),
        "min/max inputs per expert",
        maximum,
        "longest response",
        flush=True,
    )
    return seed, layer, bytes(seeds), bytes(body[:resident]), bytes(body[resident:])


def next_name(metadata, index):
    return next(name for name, md in metadata.items() if md["n"] == index)

"""Lossless, independent strings for the Pebble gettext adapter.

Menu strings are partitioned into shared and private pools.
Each referenced string starts on a byte boundary, so reading a translation
does not require decompressing other strings or keeping a dictionary in RAM.
"""

import heapq
import itertools
from collections import Counter, defaultdict


class Merge:
    """Train byte pair tokens on the distinct messages. Avoid quadratic rescans."""

    def __init__(self, strings):
        self.rows = [list(s) for s in strings]
        self.parents = []
        self.lengths = [1] * 256
        self.positions = defaultdict(set)
        self.counts = Counter()
        self.todo = []
        for i, row in enumerate(self.rows):
            for pair in itertools.pairwise(row):
                self.positions[pair].add(i)
                self.counts[pair] += 1
        for pair, n in self.counts.items():
            if n >= 3:
                self.todo.append((-n, pair))
        heapq.heapify(self.todo)

    def extend(self, limit):
        while len(self.parents) < limit and self.todo:
            neg, pair = heapq.heappop(self.todo)
            if self.counts[pair] != -neg:
                continue
            a, b = pair
            size = self.lengths[a] + self.lengths[b]
            if size > 24:
                continue
            new = len(self.lengths)
            self.lengths.append(size)
            self.parents.append(pair)
            changed = set()
            for i in tuple(self.positions[pair]):
                row = self.rows[i]
                result = []
                j = 0
                while j < len(row):
                    if row[j] == a and j + 1 < len(row) and row[j + 1] == b:
                        result.append(new)
                        j += 2
                    else:
                        result.append(row[j])
                        j += 1
                prev = Counter(itertools.pairwise(row))
                after = Counter(itertools.pairwise(result))
                for p in prev.keys() | after.keys():
                    diff = after[p] - prev[p]
                    if diff:
                        self.counts[p] += diff
                        if not after[p]:
                            self.positions[p].discard(i)
                        elif not prev[p]:
                            self.positions[p].add(i)
                        changed.add(p)
                self.rows[i] = result
            for p in changed:
                if self.counts[p] >= 3:
                    heapq.heappush(self.todo, (-self.counts[p], p))


def codes(rows):
    """Canonical prefix code. Limit the decoder to a 16-bit lookahead."""
    freq = Counter(x for row in rows for x in row)
    minimum = 1
    while True:
        heap = [(max(minimum, w), i, [i]) for i, w in freq.items()]
        heapq.heapify(heap)
        depth = Counter()
        while len(heap) > 1:
            a, _, lhs = heapq.heappop(heap)
            b, _, rhs = heapq.heappop(heap)
            depth.update(lhs)
            depth.update(rhs)
            heapq.heappush(heap, (a + b, min(lhs[0], rhs[0]), lhs + rhs))
        if max(depth.values()) <= 16:
            break
        minimum *= 2
    pairs = sorted((n, i) for i, n in depth.items())
    nbits, value = 0, 0
    order, words = {}, {}
    first, start = [0] * 17, [0] * 17
    for n, symbol in pairs:
        if n != nbits:
            value <<= n - nbits
            nbits = n
            first[n] = value
            start[n] = len(words)
        order[symbol] = len(words)
        words[symbol] = (value, n)
        value += 1
    assert value == 1 << nbits
    groups = [(n, first[n], start[n]) for n in sorted(set(depth.values()))]
    return order, words, groups


def encode(row, words):
    data = bytearray()
    bits = n = 0
    for k in row:
        v, length = words[k]
        bits = (bits << length) | v
        n += length
        while n >= 8:
            n -= 8
            data.append((bits >> n) & 255)
        bits &= (1 << n) - 1
    if n:
        data.append((bits << (8 - n)) & 255)
    return bytes(data)


def dictionary(state):
    order, words, groups = codes(state.rows)
    total = len(order)
    for token in range(len(state.lengths)):
        if token not in order:
            order[token] = len(order)
    table = [None] * len(order)
    depth = [1] * 256
    for letter in range(256):
        table[order[letter]] = (0x8000 | letter, 0)
    for i, (a, b) in enumerate(state.parents):
        table[order[i + 256]] = (order[a], order[b])
        depth.append(max(depth[a] + 1, depth[b]))
    assert len(table) < 0x8000 and max(depth) <= 24
    symbols = [encode(row, words) for row in state.rows]
    upper = []
    for i, (bits, first, start) in enumerate(groups):
        stop = groups[i + 1][2] if i + 1 < len(groups) else total
        upper.append((((first + stop - start) << (16 - bits)) - 1, first, start, bits))
    assert upper[-1][0] == 65535
    return table, upper, symbols, max(depth)


def arrays(name, values):
    content = [f"static const uint16_t {name}[] = {{"]
    for i in range(0, len(values), 16):
        content.append("  " + ",".join(str(x) for x in values[i : i + 16]) + ",")
    return content + ["};"]


def train(packed, rows, limit):
    # A suffix shared between several strings can start an independent coded stream.
    raw = {}
    for lang, (_, offsets) in packed.items():
        for off, text in zip(offsets, rows[lang], strict=True):
            key = ("en_US" if off & 0x8000 else lang, off & 0x7FFF)
            data = text.encode()
            assert raw.setdefault(key, data) == data
    # All strings of equal decoded byte length are contiguous within a pool.
    # One length per run keeps each gettext descriptor down to two bytes.
    keys = sorted(raw, key=lambda key: (key[0], len(raw[key]), key[1]))
    state = Merge([raw[k] for k in keys])
    best = None
    for count in sorted(
        set(
            [limit]
            + [
                i
                for i in (128, 256, 512, 768, 1024, 1536, 2048, 3072, 4096, 6144, 8192)
                if i < limit
            ]
        )
    ):
        state.extend(count)
        table, groups, strings, depth = dictionary(state)
        lengths = sorted(set(map(len, raw.values())))
        blobs = {lang: bytearray() for lang in packed}
        offsets = {}
        for k, data in zip(keys, strings, strict=True):
            offsets[k] = len(blobs[k[0]]) if data else 0x7FFF
            blobs[k[0]].extend(data)
        pool_bytes = sum(map(len, blobs.values()))
        rom = len(table) * 4 + len(groups) * 8 + 2 * len(lengths)
        print(
            "Merge",
            count,
            "ROM",
            rom,
            "streams",
            pool_bytes,
            "combined",
            rom + pool_bytes,
            "max pool",
            max(map(len, blobs.values())),
            flush=True,
        )
        if best is None or rom + pool_bytes < best[0]:
            best = rom + pool_bytes, blobs, offsets, table, groups, depth, rom, lengths
    _, blobs, offsets, table, groups, depth, rom, lengths = best
    assert len(lengths) <= 256
    assert max(map(len, blobs.values())) < 32768
    result = {}
    for lang, (_, old) in packed.items():
        index = [
            offsets["en_US" if off & 0x8000 else lang, off & 0x7FFF] | (off & 0x8000) for off in old
        ]
        result[lang] = (bytes(blobs[lang]), index)
    lines = [
        "// Generated by pack_menus.py. All dictionary links point to immutable flash.",
        f"#define FI_MENU_DEPTH {depth}u",
    ]
    lines += arrays("s_lengths", lengths)
    limits = [0]
    runs = []
    for name in packed:
        first = {}
        for k in keys:
            if k[0] == name and raw[k]:
                first.setdefault(len(raw[k]), offsets[k])
        for length, pos in first.items():
            runs.extend([pos & 255, pos >> 8, lengths.index(length)])
        limits.append(len(runs) // 3)
    assert limits[-1] <= 65535 and lengths[0] == 0
    lines += arrays("s_pools", limits)
    lines.append("static const uint8_t s_runs[] = {")
    for i in range(0, len(runs), 18):
        lines.append("  " + ",".join(map(str, runs[i : i + 18])) + ",")
    lines.append("};")
    rom += 2 * len(limits) + len(runs)
    lines += arrays("s_tokens", [v for pair in table for v in pair])
    lines += arrays("s_prefix", [v for group in groups for v in group])
    return (
        result,
        ("\n".join(lines) + "\n"),
        rom,
    )

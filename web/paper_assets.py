"""Figures and examples computed from the same data as the public downloads."""
from base64 import b64decode
import json
from pathlib import Path
import struct

from font_metadata import metadata


def faces():
    return [(face, style, metadata("FreeInk " + ("Sans" if face else "Serif"),
                                   bold=style == 1, italic=style == 2))
            for face, style in ((0, 0), (0, 1), (0, 2), (1, 0), (1, 1))]


def write_fonts(folder, paper):
    folder.mkdir(exist_ok=True)
    for name, data in zip(("Serif", "Serif-Bold", "Serif-Italic", "Sans", "Sans-Bold"),
                          paper["fonts"], strict=True):
        (folder / (name + ".ttf")).write_bytes(b64decode(data, validate=True))


def trace_han(data, char):
    """Walk the compact directory independently of the WASM decoder."""
    index, n, _, payload, size = struct.unpack_from("<5I", data, 116)
    assert data[index:index + 4] == b"HNC1" and len(data) == payload + size
    key = ord(char) - 0x4E00
    assert 0 <= key < 0x51F0
    page, slot = divmod(key, 32)
    pages = (21531 + 31) // 32
    table = index + n - 4 * pages
    start = table - 3 * (pages + 1 - page)
    a, b = (int.from_bytes(data[i:i+3], "little") for i in (start, start + 3))
    block = data[payload + a:payload + b]
    mask = int.from_bytes(block[:4], "little")
    assert mask & (1 << slot) and mask == int.from_bytes(data[table + 4*page:table + 4*page + 4], "little")
    bits = int.from_bytes(block[5:5+block[4]], "little")
    consumed = 0

    def take(width):
        nonlocal bits, consumed
        value = bits & ((1 << width) - 1)
        bits >>= width
        consumed += width
        return value

    def length(tag):
        return tag & 31 or take(8)

    at = 5 + block[4]
    for i in range(32):
        if not mask & (1 << i):
            continue
        first = take(6)
        sizes = [length(first)]
        if first & 32:
            second = take(7)
            sizes.append(length(second))
            if not second >> 5:
                sizes.append(length(take(5)))
        if i == slot:
            selected = sizes
            offset = at
        at += sum(sizes)
    assert at == len(block) and (consumed + 7) // 8 == block[4]
    assert len(selected) == 3
    return dict(key=key, page=page, slot=slot, mask=f"{mask:032b}"[::-1], present=mask.bit_count(),
                payload=payload, begin=a, end=b, file=payload+a, length=len(block),
                header=block[4]+5, offset=offset, sizes=selected)


def figures(root, paper, char, data, total):
    bank = json.loads((Path(root) / "web/measurements/han-compact-bytes.json").read_text())
    parts = [bank["drawings"], bank["directory"], bank["components"] + bank["spans"],
             bank["shapes"] + bank["shapeOffsets"],
             sum(bank[k] for k in ("prefix", "limits", "offsets", "symbols"))]
    assert sum(parts) == total == bank["total"]
    return {"cover": json.dumps(paper["cover"]), "bank": json.dumps(parts),
            "water": json.dumps(paper["water"]), "repair_rows": json.dumps(paper["rows"]),
            "trace": json.dumps(trace_han(data, char))}

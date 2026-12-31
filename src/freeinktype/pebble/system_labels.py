"""Extract host-only supervision from the actual resources selected for a board."""

import hashlib
import json
import re
import struct
from dataclasses import dataclass

from .stock import read_fonts

SIZES = (14, 18, 24, 28, 36)
FALLBACK = "FONT_FALLBACK_INTERNAL"
BASE = "GOTHIC_14"
GOTHIC = re.compile(r"GOTHIC_(14|18|24|28|36)(_BOLD)?$")
RECORD = struct.Struct("<I4BbbBH")


def hashes(resources):
    return {name: hashlib.sha256(data).hexdigest() for name, data in resources.items()}


@dataclass(frozen=True)
class Label:
    cp: int
    face: int
    color: int
    width: int
    height: int
    left: int
    top: int
    advance: int
    pixels: bytes

    @property
    def key(self):
        return self.face << 21 | self.cp

    def export(self):
        return (
            RECORD.pack(
                self.cp,
                self.face,
                self.color,
                self.width,
                self.height,
                self.left,
                self.top,
                self.advance,
                len(self.pixels),
            )
            + self.pixels
        )

    def rows(self):
        v = int.from_bytes(self.pixels, "little")
        mask = (1 << self.width) - 1
        return tuple(v >> (self.width * y) & mask for y in range(self.height))


def validate_target(name, slot, item):
    """Enforce the watch decoder's limits after all substitutions and layout changes."""
    where = f"{name} U+{item.cp:04X}"
    if item.face != slot["n"] or not 0 <= item.face < 256:
        raise ValueError(f"Invalid face for {where}")
    if not 0 <= item.cp <= 0x10FFFF or 0xD800 <= item.cp < 0xE000:
        raise ValueError(f"Invalid scalar in {where}")
    if not (0 <= item.advance < 64 and -128 <= item.left < 128 and -128 <= item.top < 128):
        raise ValueError(f"Metrics outside the watch range for {where}")
    w, h = item.width, item.height
    if not (0 <= w <= 57 and 0 <= h <= 255 and w * h <= 608 * 8):
        raise ValueError(f"Unsupported {w} by {h} mask for {where}")
    if item.color not in (0, 1) or item.color != slot["color"]:
        raise ValueError(f"Wrong color mode for {where}")
    size = len(item.pixels)
    if not item.color:
        if size != (w * h + 7) // 8:
            raise ValueError(f"Wrong bitmap length for {where}")
        return
    if not 4 <= size <= 256:
        raise ValueError(f"Unsupported color bitmap size for {where}")
    mode, palette, body = struct.unpack_from("<BBH", item.pixels)
    if palette > 16 or size != 4 + palette + body or mode not in (0, 1, 2, 4, 5, 6, 8):
        raise ValueError(f"Invalid color header for {where}")
    if mode == 8 and (palette or body != ((w + 7) // 8) * h):
        raise ValueError(f"Invalid tinted bitmap for {where}")


def from_pbf(data, face):
    if len(data) < 10:
        raise ValueError("Truncated PBF header")
    version, _, count, _, buckets, width, start, features = struct.unpack_from("<BBHHBBBB", data)
    if version != 3 or features & ~5 or width not in (2, 4):
        raise ValueError("Expected v3 bitmap or palette teachers")
    fmt = struct.Struct("<" + ("H" if width == 2 else "I") + ("H" if features & 1 else "I"))
    table = start + 4 * buckets
    pixels = table + count * fmt.size
    if not count or not buckets or start < 10 or pixels > len(data):
        raise ValueError("Invalid PBF glyph directory")
    result = {}
    for cp, ofs in fmt.iter_unpack(data[table:pixels]):
        if cp in result or cp > 0x10FFFF or 0xD800 <= cp < 0xE000:
            raise ValueError(f"Duplicate or invalid PBF character U+{cp:04X}")
        ptr = pixels + ofs + 5
        if ptr > len(data):
            raise ValueError(f"Truncated PBF metrics at U+{cp:04X}")
        w, h, x, y, a = struct.unpack_from("<BBbbb", data, pixels + ofs)
        color = (features >> 2) & 1
        if color:
            if ptr + 4 > len(data):
                raise ValueError(f"Truncated color header at U+{cp:04X}")
            kind, palette, n = struct.unpack_from("<BBH", data, ptr)
            n += 4 + palette
            if n > 256 or palette > 16 or (kind > 6 and kind != 8):
                raise ValueError(f"Unsupported color glyph at U+{cp:04X}")
        else:
            n = (w * h + 7) // 8
        if ptr + n > len(data):
            raise ValueError(f"Truncated PBF bitmap at U+{cp:04X}")
        raw = data[ptr : ptr + n]
        if not color:
            bits = int.from_bytes(raw, "little")
            raw = (bits & ((1 << (w * h)) - 1)).to_bytes(n, "little")
        if not 0 <= a < 64:
            raise ValueError(f"Advance outside the six-bit range at U+{cp:04X}")
        result[cp] = Label(cp, face, color, w, h, x, y, a, raw)
    return result


def read(stock, teacher, out, extras=None):
    resources = read_fonts(stock)
    if resources[BASE] != resources[FALLBACK]:
        raise ValueError("Fallback needs a distinct training set")
    if len(resources) < 3:
        raise ValueError("Expected another system face alongside Gothic 14 and the fallback")
    faces = [BASE] + sorted(set(resources) - {BASE, FALLBACK})
    dataset = {}
    original = set()
    counts = {}
    if teacher:
        from .cyrillic import gothic_targets
    catalogue = {}
    for i, name in enumerate(faces):
        data = resources[name]
        glyphs = from_pbf(data, i)
        original.update(glyphs)
        counts[name] = len(glyphs)
        matched = GOTHIC.fullmatch(name)
        if matched and teacher:
            for item in gothic_targets(teacher, i, int(matched[1]), bool(matched[2]), glyphs):
                glyphs.setdefault(item.cp, item)
        catalogue[name] = {
            "n": i,
            "size": data[1],
            "color": (data[9] >> 2) & 1,
            "wildcard": int.from_bytes(data[4:6], "little"),
            "characters": len(glyphs),
            "stock": counts[name],
        }
        dataset[name] = {k: glyphs[k] for k in sorted(glyphs)}
    if extras:
        extras.add(dataset, catalogue)
    for name, glyphs in dataset.items():
        for glyph in glyphs.values():
            validate_target(name, catalogue[name], glyph)
    all_chars = set().union(*dataset.values())
    report = {
        "hashes": hashes(resources),
        "fonts": catalogue,
        "entries": len(resources),
        "fallback": FALLBACK,
        "original": len(original),
        "characters": len(all_chars),
        "stock_labels": sum(counts.values()),
        "labels": sum(map(len, dataset.values())),
        "stock_font_bytes": sum(map(len, resources.values())),
    }
    print({k: v for k, v in report.items() if k not in ("hashes", "fonts")}, flush=True)
    out.mkdir(exist_ok=True, parents=True)
    (out / "labels.json").write_text(json.dumps(report, indent=2) + "\n")
    (out / "labels.bin").write_bytes(
        b"".join(x.export() for t in dataset.values() for x in t.values())
    )
    return dataset, catalogue

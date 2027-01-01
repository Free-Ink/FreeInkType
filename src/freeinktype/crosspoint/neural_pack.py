"""Train a single card family for FreeInkNeural from local TrueType or OpenType fonts."""

import io
import struct
import unicodedata
from pathlib import Path

from .field_fit import PITCH, Example, fit

MAGIC = b"INKNET\0\1"
STYLES = ("regular", "bold", "italic", "bolditalic")
LIMIT = 128 * 1024
HEADER = struct.Struct("<8sII2B2x4HI")
KERN_PAIR = struct.Struct("<BBb")
KERN_STEP = 2
BASE = 0x120000
STEP = 0x4000
LATIN_BOOK = ((0x21, 0x024F), (0x1E00, 0x1EFF), (0x2010, 0x203F))


def checksum(payload):
    value = 2166136261
    for byte in payload:
        value = ((value ^ byte) * 16777619) & 0xFFFFFFFF
    return value | 1


def assemble(weights, pairs, spaces, styles, serif):
    size = HEADER.size + len(weights) + len(pairs)
    if size > LIMIT:
        raise ValueError("The model exceeds one 128 KiB card cache slot")
    payload = (
        HEADER.pack(MAGIC, size, 0, styles, serif, *spaces, len(weights))[16:] + weights + pairs
    )
    return struct.pack("<8sII", MAGIC, size, checksum(payload)) + payload


def read_header(data):
    if len(data) < HEADER.size or len(data) > LIMIT:
        raise ValueError("Wrong pack length")
    magic, size, tag, styles, serif, *spaces, length = HEADER.unpack_from(data)
    if (
        magic != MAGIC
        or len(data) != size
        or tag != checksum(data[16:])
        or not styles & 1
        or styles > 15
        or serif > 1
        or any(data[18:20])
        or not all(0 < s <= 2000 for s in spaces)
        or length < 32
        or length % 32
        or length > size - HEADER.size - 20
        or data[32:36] != b"FNE2"
        or struct.unpack_from("<I", data, 36)[0] != length
        or data[32 + length : 37 + length] != b"GPOS\2"
    ):
        raise ValueError("Invalid neural family pack")
    return [name for i, name in enumerate(STYLES) if styles & (1 << i)]


def resolve_font(path):
    from fontTools.ttLib import TTFont, TTLibError
    from fontTools.varLib.instancer import instantiateVariableFont

    location = {}
    name = str(path)
    if not Path(name).is_file() and "@" in name:
        name, spec = name.rsplit("@", 1)
        for axis in spec.split(","):
            tag, equals, value = axis.partition("=")
            if not equals or len(tag) != 4 or tag in location:
                raise ValueError(f"Expected a variable font axis like @wght=700, got {axis!r}")
            location[tag] = float(value)

    try:
        font = TTFont(name, recalcTimestamp=False)
    except TTLibError as exc:
        raise ValueError(f"Could not open {name}: {exc}") from exc
    try:
        if "fvar" in font:
            axes = {a.axisTag: a for a in font["fvar"].axes}
            for tag, value in location.items():
                if tag not in axes:
                    raise ValueError(f"{name} has no axis {tag}")
                axis = axes[tag]
                if not axis.minValue <= value <= axis.maxValue:
                    raise ValueError(f"{tag} must be in {axis.minValue:g}..{axis.maxValue:g}")
            coords = {tag: location.get(tag, axis.defaultValue) for tag, axis in axes.items()}
            instantiateVariableFont(font, coords, inplace=True)
        elif location:
            raise ValueError(f"{name} is a static font")
        stream = io.BytesIO()
        font.save(stream)
        return stream.getvalue()
    finally:
        font.close()


class Source:
    def __init__(self, path):
        import freetype as ft

        self.raw = resolve_font(path)
        self.face = ft.Face(io.BytesIO(self.raw))
        self.em = self.face.units_per_EM
        if not self.em:
            raise ValueError(f"{path} has no scalable outlines")
        self.space = self.width(32) if self.face.get_char_index(32) else 250
        if not 0 < self.space <= 2000:
            raise ValueError(f"{path} has an invalid space width")

    def width(self, cp):
        import freetype as ft

        self.face.load_char(cp, ft.FT_LOAD_NO_SCALE | ft.FT_LOAD_NO_BITMAP)
        if cp != 32 and self.face.glyph.outline.n_points == 0:
            return None  # Some cmap entries name blank placeholders.
        return round(self.face.glyph.advance.x * 1000 / self.em)

    def sample(self, key, cp, limit, advance):
        import freetype as ft

        flags = ft.FT_LOAD_RENDER | ft.FT_LOAD_NO_BITMAP | ft.FT_LOAD_NO_HINTING
        for grid in sorted((g for g in PITCH if g <= limit), reverse=True):
            self.face.set_pixel_sizes(0, grid)
            self.face.load_char(cp, flags)
            glyph = self.face.glyph
            bitmap = glyph.bitmap
            data = bytes(bitmap.buffer)
            if not any(data):
                continue
            threshold = min(112, max(data))
            rows = []
            for j in range(bitmap.rows):
                start = j * bitmap.pitch
                row = 0
                for i, level in enumerate(data[start : start + bitmap.width]):
                    if level >= threshold:
                        row |= 1 << i
                rows.append(row)
            begin = next(i for i, x in enumerate(rows) if x)
            end = len(rows) - next(i for i, x in enumerate(reversed(rows)) if x)
            h = end - begin
            active = 0
            for row in rows:
                active |= row
            left = (active & -active).bit_length() - 1
            w = active.bit_length() - left
            if w > 46 or (w + 2) * (h + 2) > 1024:
                continue
            return Example(
                key,
                advance,
                grid,
                glyph.bitmap_left + left,
                begin - glyph.bitmap_top,
                w,
                h,
                tuple(v >> left for v in rows[begin:end]),
            )
        raise ValueError(f"Cannot represent U+{cp:04X} in this family")

    def kern(self, letters):
        import uharfbuzz as hb

        font = hb.Font(hb.Face(self.raw))
        font.scale = (1000, 1000)

        def measure(a, b, enabled):
            buf = hb.Buffer()
            buf.add_codepoints([a, b])
            buf.guess_segment_properties()
            hb.shape(font, buf, {"kern": enabled, "liga": False, "clig": False})
            return sum(g.x_advance for g in buf.glyph_positions)

        for i, a in enumerate(letters, 1):
            for j, b in enumerate(letters, 1):
                diff = measure(a, b, True) - measure(a, b, False)
                value = max(-128, min(127, round(diff / KERN_STEP)))
                if value:
                    yield KERN_PAIR.pack(i, j, value)


def pair_data(sources, characters):
    """Use the same classes and quantized adjustments for spacing and export."""
    # Latin accents use the class of their first decomposed letter.
    letters = sorted(c for c in characters if 33 <= c <= 126)
    classes = {c: i for i, c in enumerate(letters, 1)}
    assignments = {}
    for c in sorted(characters):
        base = ord(unicodedata.normalize("NFD", chr(c))[0])
        if base in classes:
            assignments[c] = classes[base]
    return assignments, [b"".join(s.kern(letters)) if s else b"" for s in sources]


def encode_pairs(assignments, adjustments):
    mapping = b"".join(struct.pack("<HBB", c, i, i) for c, i in assignments.items())
    index = bytearray()
    pairs = bytearray()
    for data in adjustments:
        index.extend(struct.pack("<HH", len(pairs) // KERN_PAIR.size, len(data) // KERN_PAIR.size))
        pairs.extend(data)
    size = 20 + len(mapping) + len(index) + len(pairs)
    return (
        struct.pack(
            "<4s4B4HI",
            b"GPOS",
            2,
            KERN_STEP,
            1,
            4,
            len(assignments),
            len(pairs) // KERN_PAIR.size,
            0,
            0,
            size,
        )
        + mapping
        + index
        + pairs
    )


def pair_table(sources, characters):
    return encode_pairs(*pair_data(sources, characters))


def letters(intervals):
    # Joining, reordering, positioning and regional scripts stay together
    # in the firmware. A style pack must not override individual parts.
    from fontTools.unicodedata import script

    for c in sorted({c for a, b in intervals for c in range(max(a, 33), min(b + 1, STEP))}):
        category = unicodedata.category(chr(c))
        if category[0] in "CMZ":
            continue
        if script(chr(c)) in ("Latn", "Grek", "Cyrl") or (script(chr(c)) == "Zyyy" and c < 0x2900):
            yield c


def write(output, fonts, intervals, serif=False, say=print):
    if not fonts.get("regular"):
        raise ValueError("A regular face is required")
    sources = [Source(fonts[s]) if fonts.get(s) else None for s in STYLES]
    styles = sum(1 << i for i, src in enumerate(sources) if src)
    spaces = [src.space if src else sources[0].space for src in sources]
    training = []
    selected = set()
    for i, source in enumerate(sources):
        if not source:
            continue
        found = {
            c: width
            for c in letters(intervals)
            if source.face.get_char_index(c) and (width := source.width(c)) is not None
        }
        if not found:
            raise ValueError(f"No supported letters in the {STYLES[i]} face for these intervals")
        say(f"{STYLES[i]} uses {len(found)} characters from the supplied font")
        selected.update(found)
        for c, width in found.items():
            training.append((source, BASE + i * STEP + c, c, width))
    pairs = pair_table(sources, selected)
    room = LIMIT - HEADER.size - len(pairs)
    for resolution in (37, 31, 26, 22, 19, 16):
        examples = [source.sample(k, c, resolution, w) for source, k, c, w in training]
        weights = fit(examples, room)
        if weights:
            data = assemble(weights, pairs, spaces, styles, serif)
            read_header(data)
            Path(output).write_bytes(data)
            say(
                f"{len(data):,} bytes for {len(training):,} forms, maximum training grid {resolution}"
            )
            return
    raise ValueError("Family exceeds 128 KiB. Request fewer intervals or styles.")

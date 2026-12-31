"""Single-face INKFONT v3 for the reader's regular SD-card slot."""
import json
import struct
from pathlib import Path

from tools import inktype_font as ft
from fontTools.ttLib import TTFont


def convert(mode, sample):
    path = 'input.ttf'
    with TTFont(path, lazy=True) as font:
        if 'glyf' not in font or not font.getBestCmap():
            raise ValueError("Choose a TrueType font with a Unicode character map and glyph outlines.")
        codes = set(font.getBestCmap())
        name = font['name'].getBestFullName() or 'Custom font'
        variable = 'fvar' in font
        flags = font['OS/2'].fsType if 'OS/2' in font else 0
    wanted = codes
    if mode == 'latin':
        wanted = codes.intersection(ft.parse_characters(ft.LATIN))
    elif mode == 'sample':
        wanted = codes.intersection(map(ord, sample + ' '))
    if not wanted.difference({32}):
        raise ValueError("No matching characters. Change the character selection or preview text.")
    index, records, refused = ft.card_face(path, sorted(wanted))
    if not records:
        raise ValueError("No drawable glyphs in this selection.")
    if len(index) > 128 * 1024:
        raise ValueError("The reader index exceeds 128 KB. Choose a smaller character set.")
    # Match the reader's four-slot header. No per-script shaping tables.
    checksum = 2166136261
    for byte in index:
        checksum = ((checksum ^ byte) * 16777619) & 0xffffffff
    header = bytearray(120)
    struct.pack_into('<8sIII', header, 0, b'INKFONT\x03', 120, len(index), checksum | 1)
    struct.pack_into('<II', header, 68, 0, len(index))
    for slot in (76, 84, 92):
        struct.pack_into('<I', header, slot, len(index))
    data = header + index + bytes(-len(index) % 8)
    struct.pack_into('<I', data, 100, len(data))
    Path('output.inkfont').write_bytes(data + records)
    included = sorted(wanted.difference(refused))
    return json.dumps(dict(name=name, included=len(included), total=len(codes), variable=variable,
                           omitted=len(refused), flags=flags, examples=''.join(
                               chr(c) for c in included if chr(c).isprintable() and c != 32)[:32]))


try:
    result = convert(mode, sample)
except (ValueError, SystemExit) as error:
    result = json.dumps({'error': str(error).replace('input.ttf: ', '')})
result

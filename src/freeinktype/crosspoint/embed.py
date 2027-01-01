"""Embed the checked-in font data. No font compiler or learning framework is required."""

import json
from hashlib import sha256

INPUTS = {"Books.net": "BOOKS", "Marks.gpos": "MARKS", "Han.snet": "HAN", "Hangul.krp": "HANGUL"}
HINTS = {"Menu.net": "MENU", "Menu.gpos": "MENU_PAIRS"}


def append_assets(data, inputs, lines, sizes):
    hashes = json.loads((data / "checksums.json").read_text())
    for name, array in inputs.items():
        asset = (data / name).read_bytes()
        if sha256(asset).hexdigest() != hashes[name]:
            raise ValueError(f"Font asset checksum mismatch for {name}")
        sizes[name] = len(asset)
        lines.append(f"_Alignas(32) static const uint8_t {array}[] = {{")
        for start in range(0, len(asset), 32):
            lines.append("  " + ",".join(map(str, asset[start : start + 32])) + ",")
        lines.append("};")


def generate(root, directory, *, hinted_ui=False, serif_hangul=False):
    directory.mkdir(parents=True, exist_ok=True)
    header = directory / "FreeInkNeuralData.inc"
    lines = ["// Generated from the immutable font assets."]
    sizes = {}
    append_assets(root / "data", INPUTS, lines, sizes)
    if serif_hangul:
        lines.append("#define FIN_SERIF_HANGUL 1")
        append_assets(root / "data", {"HangulSerif.krp": "HANGUL_SERIF"}, lines, sizes)
    if hinted_ui:
        lines.append("#define FIN_HINTED_UI 1")
        append_assets(root / "hints", HINTS, lines, sizes)
    content = ("\n".join(lines) + "\n").encode()
    if not header.exists() or header.read_bytes() != content:
        output = header.with_suffix(".tmp")
        output.write_bytes(content)
        output.replace(header)
    return sizes

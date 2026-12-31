"""Embed the checked-in font data. No font compiler or learning framework is required."""

import json
from hashlib import sha256

INPUTS = {"Books.net": "BOOKS", "Marks.gpos": "MARKS", "Han.snet": "HAN", "Hangul.krp": "HANGUL"}


def generate(root, directory):
    data = root / "data"
    hashes = json.loads((data / "checksums.json").read_text())
    directory.mkdir(parents=True, exist_ok=True)
    header = directory / "FreeInkNeuralData.inc"
    lines = ["// Generated from the four immutable font assets."]
    for name, array in INPUTS.items():
        asset = (data / name).read_bytes()
        if sha256(asset).hexdigest() != hashes[name]:
            raise ValueError(f"Font asset checksum mismatch for {name}")
        lines.append(f"_Alignas(32) static const uint8_t {array}[] = {{")
        for start in range(0, len(asset), 32):
            lines.append("  " + ",".join(map(str, asset[start : start + 32])) + ",")
        lines.append("};")
    content = ("\n".join(lines) + "\n").encode()
    if not header.exists() or header.read_bytes() != content:
        output = header.with_suffix(".tmp")
        output.write_bytes(content)
        output.replace(header)

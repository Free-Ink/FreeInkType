"""Read the released Pebble binary resource format or a portable training set.

No PebbleOS Python, serialized Python objects, or linked firmware are required.
"""

import hashlib
import json
import re
import shutil
import struct

RESOURCE_CAPACITY = 768
PAYLOAD = 12 + 16 * RESOURCE_CAPACITY
FALLBACK = "FONT_FALLBACK_INTERNAL"
PLATFORM = re.compile(r'^CONFIG_PLATFORM_NAME="([a-z0-9_]+)"', re.MULTILINE)


def _table_entry(value):
    value <<= 24
    for _ in range(8):
        value = (value << 1) ^ (0x04C11DB7 if value & 0x80000000 else 0)
    return value & 0xFFFFFFFF


_TABLE = tuple(map(_table_entry, range(256)))


def resource_crc(data):
    """Match the hardware CRC used in Pebble system packs."""
    state = 0xFFFFFFFF
    for i in range(0, len(data), 4):
        # Complete words enter most significant byte first. The final
        # partial word has leading zero bytes followed by file order.
        word = data[i : i + 4]
        for byte in reversed(word) if len(word) == 4 else word.rjust(4, b"\0"):
            state = ((state << 8) & 0xFFFFFFFF) ^ _TABLE[(state >> 24) ^ byte]
    return state


def unpack(blob):
    """Validate the fixed system directory and return resources by their IDs."""
    if len(blob) < PAYLOAD:
        raise ValueError("Truncated system resource pack")
    count, checksum = struct.unpack_from("<II", blob)
    if not 0 < count <= RESOURCE_CAPACITY:
        raise ValueError("Invalid system resource count")
    result = {}
    entries = struct.iter_unpack("<4I", blob[12 : 12 + 16 * count])
    for index, (tag, start, size, crc) in enumerate(entries, 1):
        end = PAYLOAD + start + size
        if tag != index or end > len(blob):
            raise ValueError(f"Invalid system resource {tag} at entry {index}")
        body = blob[PAYLOAD + start : end]
        if resource_crc(body) != crc:
            raise ValueError(f"Invalid CRC for system resource {tag}")
        result[tag] = body
    # The watch computes the bank length from the last resource. Entries
    # can share bytes, so summing the resource lengths would be wrong.
    if end != len(blob) or resource_crc(blob[PAYLOAD:]) != checksum:
        raise ValueError("Invalid system resource pack length or CRC")
    return result


def read_build(build):
    generated = build / "pebble"
    version = (generated / "resource/resource_version.auto.h").read_text()
    blob = (build / "system_resources.pbpack").read_bytes()
    packed = unpack(blob)
    for key, value in zip(("crc", "timestamp"), struct.unpack_from("<II", blob, 4), strict=True):
        field = re.search(rf"\.{key}\s*=\s*(0x[\da-fA-F]+|\d+)\b", version)
        if not field or int(field[1], 0) != value:
            raise ValueError(f"System resource {key} differs from the firmware header")
    ids = (generated / "resource/resource_ids.auto.h").read_text()
    names = {name: int(key) for name, key in re.findall(r"RESOURCE_ID_(\w+)\s*=\s*(\d+)", ids)}
    table = (generated / "font_resource_table.auto.h").read_text()
    fonts = set(re.findall(r"FONT_KEY_\w+,\s*RESOURCE_ID_(\w+),", table))
    resources = {name: packed[key] for name, key in names.items() if key in packed}
    builtin = (generated / "builtin_resources.auto.c").read_text()
    fallback = re.search(
        r"FONT_FALLBACK_INTERNAL_builtin_bytes\[\]\s*=\s*\{(.*?)\};", builtin, re.DOTALL
    )
    if not fallback or FALLBACK not in fonts or "GOTHIC_14" not in fonts:
        raise ValueError("Expected a normal PebbleOS system build with a Gothic fallback")
    resources[FALLBACK] = bytes(int(k, 16) for k in re.findall(r"0x([0-9a-fA-F]{2})", fallback[1]))
    if fonts - resources.keys():
        raise ValueError(f"Missing font resources: {sorted(fonts - resources.keys())}")
    return {name: resources[name] for name in sorted(fonts)}, resources


def read_fonts(stock):
    manifest = stock / "stock.json"
    if not manifest.is_file():
        fonts, resources = read_build(stock)
        if "FREEINK_SYSTEM" in resources:
            raise ValueError("Use an original build with FREEINK_SYSTEM_DIR unset")
    else:
        spec = json.loads(manifest.read_text())
        if spec.get("format") != 1 or not spec.get("fonts"):
            raise ValueError("Unsupported stock input")
        fonts = {}
        for name, digest in spec["fonts"].items():
            if not re.fullmatch(r"[A-Z0-9_]+", name):
                raise ValueError(f"Invalid font key {name}")
            data = (stock / "fonts" / f"{name}.pbf").read_bytes()
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(f"Changed stock data for {name}")
            fonts[name] = data
        if not {FALLBACK, "GOTHIC_14"} <= fonts.keys():
            raise ValueError("The stock input needs Gothic and the fallback")
    if any(len(body) < 10 or body[0] != 3 for body in fonts.values()):
        raise ValueError("Training requires intact PBF version 3 fonts")
    return fonts


def board_name(stock):
    if (stock / "stock.json").is_file():
        return json.loads((stock / "stock.json").read_text())["platform"]
    match = PLATFORM.search((stock / ".config").read_text())
    if not match:
        raise ValueError("Missing CONFIG_PLATFORM_NAME")
    return match[1]


def extract(stock, out):
    fonts = read_fonts(stock)
    platform = board_name(stock)
    out.joinpath("fonts").mkdir()
    for name, body in fonts.items():
        (out / "fonts" / f"{name}.pbf").write_bytes(body)
    if (stock / "pebbleos.pot").exists():
        shutil.copyfile(stock / "pebbleos.pot", out / "pebbleos.pot")
    hashes = {name: hashlib.sha256(data).hexdigest() for name, data in fonts.items()}
    spec = {"format": 1, "platform": platform, "fonts": hashes}
    (out / "stock.json").write_text(json.dumps(spec, indent=2) + "\n")
    print(f"Exported {len(fonts)} {platform} resources including the fallback")

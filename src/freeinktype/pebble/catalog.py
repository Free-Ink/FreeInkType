"""Read the offline Pebble translation manifest and GNU MO resources."""

import hashlib
import json
import re
import struct


def resources(blob):
    n = struct.unpack_from("<I", blob)[0]
    assert n <= 256
    for j, start, size, _ in struct.iter_unpack("<4I", blob[12 : 12 + n * 16]):
        if size:
            assert 4108 + start + size <= len(blob)
            yield j, blob[4108 + start : 4108 + start + size]


def messages(data):
    magic, _, n, original, translated = struct.unpack_from("<5I", data)
    if magic != 0x950412DE:
        raise ValueError("expected UTF-8 GNU MO")

    def entry(t, i):
        size, offset = struct.unpack_from("<II", data, t + i * 8)
        assert offset + size < len(data) and data[offset + size] == 0
        return data[offset : offset + size].decode("utf8")

    rows = {entry(original, i): entry(translated, i) for i in range(n)}
    assert len(rows) == n and "" in rows
    return rows


def validate_menu(code, entries):
    """Mirror the metadata window and text buffer in PebbleOS subsys/i18n."""
    header = entries.get("", "").encode()[:399].split(b"\0", 1)[0]
    locale = re.search(rb"Language: ([^\n]{1,5})\n", header)
    version = re.search(rb"Project-Id-Version: ([^\n]{1,9})\n", header)
    expected = {"zh_Hant": "zh_TW", "bg_BG": "bg"}.get(code, code)
    if not locale or locale[1] != expected.encode():
        raise ValueError(f"Unusable watch language metadata for {code}")
    if not version or not re.match(rb"\s*[+-]?[0-9]", version[1]):
        raise ValueError(f"Unusable watch version metadata for {code}")
    if not any(k and v for k, v in entries.items()):
        raise ValueError(f"No usable translated firmware keys for {code}")
    for key, value in entries.items():
        if "\0" in key or "\0" in value or len(value.encode()) > 1024:
            raise ValueError(f"Unsupported watch translation in {code}: {key!r}")


def read_packs(folder, legacy=False):
    catalog = json.loads((folder / "manifest.json").read_text())
    seen = set()
    locales = set()
    for a in catalog["legacyLanguages" if legacy else "languages"]:
        if legacy and a["locale"] != "bg_BG":
            continue
        tag = a["sha256"]
        if not re.fullmatch("[0-9a-f]{64}", tag) or not re.fullmatch(
            r"[a-z]{2}_[A-Za-z]{2,4}", a["locale"]
        ):
            raise ValueError("Invalid entry in pack manifest")
        path = folder / "legacy" / (tag + ".pbl") if legacy else folder / (a["locale"] + ".pbl")
        if tag in seen:
            continue
        if not legacy and a["locale"] in locales:
            raise ValueError(f"Duplicate pack locale: {a['locale']}")
        locales.add(a["locale"])
        seen.add(tag)
        if legacy and not path.is_file():
            continue
        data = path.read_bytes()
        if len(data) != a["size"] or hashlib.sha256(data).hexdigest() != tag:
            raise ValueError(f"Invalid pack {path}")
        yield a, data

"""Pack release catalogs once, keeping Pebble's original message keys and fallback rules."""

import json
import struct
import zlib
from collections import Counter
from math import isqrt

from .catalog import messages, read_packs, resources, validate_menu
from .menu_codec import train

SHARED = 1 << 15
U32 = (1 << 32) - 1
# Several releases use English display names even in the nativeName field.
ENDONYMS = {
    "cs_CZ": "Čeština",
    "da_DK": "Dansk",
    "fr_CA": "Français (Canada)",
    "ja_JP": "日本語",
    "ru_RU": "Русский",
    "sk_SK": "Slovenčina",
    "sv_SE": "Svenska",
    "uk_UA": "Українська",
    "zh_Hant": "繁體中文",
}


def gettext_hash(key):
    value = 0
    for b in key.encode():
        value = (value << 4) + b
        upper = value & 0xF0000000
        value ^= upper ^ (upper >> 24)
    return value


def gnu_hash_table(keys):
    if len(keys) < 2:
        raise ValueError("A menu requires translated firmware keys")
    n = (len(keys) * 4 + 2) // 3
    while any(n % k == 0 for k in range(2, isqrt(n) + 1)):
        n += 1
    table = [0] * n
    for i, k in enumerate(keys):
        h = gettext_hash(k)
        p = h % n
        while table[p]:
            p = (p + 1 + h % (n - 2)) % n
        table[p] = i + 1
    return struct.pack(f"<{n}H", *table)


def roots(strings):
    ordered = sorted(set(strings), key=lambda x: x[::-1])
    return [
        s for i, s in enumerate(ordered) if i + 1 == len(ordered) or not ordered[i + 1].endswith(s)
    ]


def pool(strings, wanted):
    offsets = {}
    data = bytearray()
    for s in roots(strings):
        data.extend(s.encode() + b"\0")
        for i in range(len(s) + 1):
            suffix = s[i:]
            if suffix in wanted:
                offsets.setdefault(suffix, len(data) - 1 - len(suffix.encode()))
    if len(data) > SHARED:
        raise ValueError("Translation pool exceeded 15-bit addressing")
    return bytes(data), offsets


def compress(keys, rows):
    wanted = set(keys).union(*map(set, rows.values()))
    shared = roots(keys)
    common, known = pool(shared, wanted)
    used = len(common)
    counts = Counter(s for r in rows.values() for s in roots(set(r) - known.keys()))
    for s in sorted(counts, key=lambda x: (-counts[x], -len(x.encode()), x)):
        if counts[s] > 1 and used + len(s.encode()) + 1 <= SHARED:
            used += len(s.encode()) + 1
            shared.append(s)
    common, known = pool(shared, wanted)
    result = {"en_US": (common, [known[k] for k in keys])}
    for name, values in rows.items():
        local, indices = pool(set(values) - known.keys(), wanted)
        result[name] = (
            local,
            [known[s] | SHARED if s in known else indices[s] for s in values],
        )
    return result


def firmware_keys(pot):
    import polib

    keys = {""}
    for msg in polib.pofile(str(pot)):
        context = (msg.msgctxt + "\x04") if msg.msgctxt else ""
        keys.add(context + msg.msgid)
    return keys


def build(packs, output, pot, locales, merges):
    menus = {}
    labels = {}
    sizes = {}
    verified = {}
    for a, d in read_packs(packs):
        verified[a["locale"]] = d
        body = dict(resources(d))[1]
        entries = messages(body)
        if len(entries) == 1:
            continue
        name = a["locale"]
        labels[name] = ENDONYMS.get(name, a["nativeName"])
        menus[name] = entries
        sizes[name] = len(body)
    if "bg_BG" in locales:
        # One distinct additional menu in the legacy catalog. Other old menus
        # have current editions or only supply glyphs for an English menu.
        for a, d in read_packs(packs, True):
            if a["locale"] == "bg_BG" and "bg_BG" not in menus:
                body = dict(resources(d))[1]
                menus["bg_BG"] = messages(body)
                labels["bg_BG"] = a["nativeName"]
                sizes["bg_BG"] = len(body)
    if locales:
        requested = set(locales)
        if requested - menus.keys():
            raise ValueError(f"Unknown language {requested - menus.keys()}")
        menus = {k: menus[k] for k in locales}
        sizes = {k: sizes[k] for k in menus}
    if pot:
        used = firmware_keys(pot)
        menus = {k: {q: s for q, s in v.items() if q in used} for k, v in menus.items()}
    keys = sorted(set().union(*(r.keys() for r in menus.values())))
    for code, entries in menus.items():
        validate_menu(code, entries)
    values = {lang: [table.get(k, "") for k in keys] for lang, table in menus.items()}
    packed = compress(keys, values)
    rows = {"en_US": keys, **values}
    output.mkdir(exist_ok=True, parents=True)
    original = packed
    packed, code, dictionary_bytes = train(packed, rows, merges)
    (output / "FreeInkDictionary.inc").write_text(code)
    table = gnu_hash_table(keys)
    orig = 28 + 2 * len(table)
    trans = orig + 8 * len(keys)
    texts = trans + 8 * len(keys)
    payload = bytearray(
        struct.pack("<7I", 0x950412DE, 0, len(keys), orig, trans, len(table) // 2, 28) + table
    )
    offsets = {}
    locations = {}
    records = bytearray()
    unique = sum(len(block) + len(index) * 2 for block, index in original.values())
    for code, (block, index) in packed.items():
        offsets[code] = len(payload)
        for k, text, off in zip(keys, rows[code], index, strict=True):
            if code == "en_US":
                off |= SHARED
            if "\x00" in text:
                raise ValueError("Unsupported plural translation")
            payload += struct.pack("<H", off)
        locations[code] = len(records)
        records += block
    for name in locations:
        locations[name] += len(payload)
    payload += records
    info = {
        "source_bytes": sum(sizes.values()),
        "keys": len(keys),
        "messages": sum(len(data) - 1 for data in menus.values()),
        "pools": len(records),
        "uncompressed_pools_with_offsets": unique,
        "dictionary": dictionary_bytes,
        "index": len(payload) - len(records),
        "total": len(payload),
        "hash_heap": 2 * len(table),
        "virtual_size": texts + 2 * SHARED,
        "orig": orig,
        "trans": trans,
        "texts": texts,
        "shared": locations["en_US"],
        "keys_at": offsets["en_US"],
    }
    print(len(menus), "menus", info)
    entries = []
    for name in values:
        checksum = zlib.crc32(name.encode(), zlib.crc32(payload)) & U32
        entries.append((name, labels[name], offsets[name], locations[name], checksum or 1))
    constants = ["#pragma once", f"#define FI_MENU_COUNT {len(entries)}"]
    for k in ("virtual_size", "orig", "trans", "texts", "shared", "keys_at", "total"):
        constants.append(f"#define FI_MENU_{k.upper()} {info[k]}u")
    constants += ["#define FI_MENU_ROWS(X) \\"]
    for i, (name, label, start, base, checksum) in enumerate(entries):
        constants.append(
            f'  X("{name}",{json.dumps(label, ensure_ascii=False)},{start}u,{base}u,{checksum}u)'
            + (" \\" if i + 1 < len(entries) else "")
        )
    (output / "FreeInkMenus.h").write_text("\n".join(constants) + "\n")
    (output / "menus.bin").write_bytes(payload)
    (output / "keys.json").write_text(json.dumps(keys, ensure_ascii=False) + "\n")
    charset = sorted(
        set(
            "".join(
                labels[k] + "".join(s for q, s in table.items() if q) for k, table in menus.items()
            )
        )
    )
    (output / "menu-characters.txt").write_text("".join(charset))
    (output / "menu_info.json").write_text(
        json.dumps(dict(info, entries=entries), indent=2, ensure_ascii=False) + "\n"
    )
    return verified

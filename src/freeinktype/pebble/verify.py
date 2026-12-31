"""Check stock glyphs, the C decoder, firmware resource replacement and translations."""

import hashlib
import json
import os
import struct
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from .catalog import messages, read_packs, resources, validate_menu
from .pack_menus import gettext_hash

HERE = Path(__file__).resolve().parent
RUNTIME = HERE / "runtime"


def audit(build, tool, srcdir, source, sanitize, *args):
    with TemporaryDirectory() as temp:
        exe = Path(temp) / "verify"
        subprocess.run(
            [
                os.environ.get("CC", "cc"),
                "-std=c23",
                "-O2",
                "-g",
                "-Wall",
                "-Wextra",
                "-Werror",
                *(
                    ["-fsanitize=address,undefined", "-fno-sanitize-recover=all"]
                    if sanitize
                    else []
                ),
                "-I",
                srcdir,
                "-I",
                build,
                srcdir / source,
                HERE / tool,
                "-o",
                exe,
            ],
            check=True,
        )
        subprocess.run([exe, *args], check=True)


def verify_menus(packs, compressed, pot, runtime, sanitize):
    doc = json.loads((compressed / "menu_info.json").read_text())
    names = [entry[0] for entry in doc["entries"]]
    reference = {}
    for legacy in [False, True] if "bg_BG" in names else [False]:
        for entry, data in read_packs(packs, legacy):
            code = entry["locale"]
            if code in names and code not in reference:
                reference[code] = messages(dict(resources(data))[1])
    assert len(reference) == len(names)
    keys = sorted(set().union(*map(set, reference.values())))
    if pot:
        from .pack_menus import firmware_keys

        keys = sorted(firmware_keys(pot).intersection(keys))
    for code, entries in reference.items():
        validate_menu(code, {key: entries.get(key, "") for key in keys})
    assert len(keys) == doc["keys"]
    payload = compressed / "menus.bin"
    data = payload.read_bytes()
    n, off = struct.unpack_from("<II", data, 20)
    if n <= 2 or n > len(data) // 2:
        raise ValueError("Invalid menu hash table size")
    slots = struct.unpack_from(f"<{n}H", data, off)
    for index, key in enumerate(keys, 1):
        h = gettext_hash(key)
        start = h % n
        step = 1 + h % (n - 2)
        for _ in range(n):
            assert slots[start] != 0
            if slots[start] == index:
                break
            start = (start + step) % n
        else:
            raise ValueError(f"Unreachable {key}")
    print(len(keys), "keys reachable through the firmware hash table", flush=True)
    with TemporaryDirectory() as temp:
        expected = Path(temp) / "expected.bin"
        with expected.open("wb") as f:
            for code in names:
                for key in keys:
                    for text in (key, reference[code].get(key, "")):
                        raw = text.encode()
                        f.write(struct.pack("<I", len(raw)) + raw)
        audit(
            compressed, "check_catalog.c", runtime, "freeink_catalog.c", sanitize, payload, expected
        )


def compare_stock(labels, fonts=None):
    """Check each stock bitmap against the same records the C test will consume."""
    from .system_labels import BASE, FALLBACK, RECORD, from_pbf

    if fonts and fonts[BASE] != fonts[FALLBACK]:
        raise ValueError("The emergency fallback is different from Gothic 14")
    names = [BASE, *sorted(set(fonts) - {BASE, FALLBACK})] if fonts else []
    expected = {
        (slot, cp): item.export()
        for slot, name in enumerate(names)
        for cp, item in from_pbf(fonts[name], slot).items()
    }
    count = len(expected)
    seen = set()
    with labels.open("rb") as source:
        while header := source.read(RECORD.size):
            cp, slot, *_, n = RECORD.unpack(header)
            pixels = source.read(n)
            key = slot, cp
            if len(pixels) != n or key in seen:
                raise ValueError(f"Incomplete or duplicate label for slot {slot} U+{cp:04X}")
            seen.add(key)
            reference = expected.pop(key, None)
            if reference is not None and reference != header + pixels:
                raise ValueError(f"Changed stock glyph in {names[slot]} U+{cp:04X}")
    if expected:
        slot, cp = next(iter(expected))
        raise ValueError(f"Missing stock glyph in {names[slot]} U+{cp:04X}")
    if fonts:
        print(f"{count:,} stock metrics and bitmaps matched", flush=True)


def check_replacement(build, model, manifest):
    from .stock import read_build

    actual, resources = read_build(build)
    if actual.keys() != manifest["fonts"].keys() or any(
        body != bytes(1) for body in actual.values()
    ):
        raise ValueError("Original font resources remain or keys changed")
    for name, filename in [("FREEINK_SYSTEM", "experts.bin"), ("FREEINK_MENUS", "menus.bin")]:
        if name == "FREEINK_MENUS" and not manifest["menus"]:
            if name in resources:
                raise ValueError("Unexpected menu resource")
            continue
        if resources.get(name) != (model / filename).read_bytes():
            raise ValueError(f"Mismatched {name} in the final resource pack")
    print(f"{len(actual)} original system font bodies removed")


def check(model, *, stock=None, packs=None, build=None, source=None, sanitize=False):
    from .stock import read_fonts
    from .system_assets import MENU, MODEL, signature
    from .system_labels import hashes

    manifest = json.loads((model / "manifest.json").read_text())
    files = MODEL + (MENU if manifest["menus"] else ())
    if manifest.get("version") != 2 or signature(model, files) != manifest["files"]:
        raise ValueError("Mismatched Pebble model files")
    originals = None
    if stock:
        originals = read_fonts(stock)
        if hashes(originals) != manifest["fonts"]:
            raise ValueError("This model was trained with different stock fonts")
    labels = model / "labels.bin"
    compare_stock(labels, originals)
    if hashlib.sha256(labels.read_bytes()).hexdigest() != manifest.get("labels_sha256"):
        raise ValueError("Changed reference labels")
    if source:
        for path in RUNTIME.iterdir():
            if path.suffix not in (".c", ".h"):
                continue
            folder = (
                "apps/common/services/language_pack"
                if path.stem == "freeink_catalog"
                else "subsys/graphics/text"
            )
            if (source / "pebble" / folder / path.name).read_bytes() != path.read_bytes():
                raise ValueError(f"Firmware decoder changed: {path.name}")
        print("PebbleOS and CLI decoder sources match", flush=True)
    if manifest["menus"]:
        if not packs or not stock:
            raise ValueError("Provide --packs and --stock to verify all translations")
        verify_menus(packs, model, stock / "pebbleos.pot", RUNTIME, sanitize)
    audit(
        model,
        "system_audit.c",
        RUNTIME,
        "freeink_system.c",
        sanitize,
        model / "labels.bin",
        model / "experts.bin",
    )
    if build:
        check_replacement(build, model, manifest)

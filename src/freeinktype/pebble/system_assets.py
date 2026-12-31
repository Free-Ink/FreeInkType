"""Make the firmware's two projection layers and remove the teacher bitmaps."""

import hashlib
import json
import struct
import unicodedata


def accent_pairs(coverage):
    marks = [*range(0x300, 0x346), 0x3099, 0x309A]
    groups = {c: [] for c in marks}
    for cp in (*range(0x2000), *range(0x3000, 0x3100)):
        if cp not in coverage:
            continue
        fields = unicodedata.decomposition(chr(cp)).split()
        if len(fields) != 2 or fields[0].startswith("<"):
            continue
        base, mark = (int(s, 16) for s in fields)
        if mark not in groups or unicodedata.normalize("NFC", chr(base) + chr(mark)) != chr(cp):
            continue
        groups[mark].append((base << 16) | cp)
    offsets = [0]
    pairs = []
    for mark in marks:
        pairs.extend(sorted(groups[mark]))
        offsets.append(len(pairs))
    yield ("static const uint16_t s_first_pair[] = {" + ",".join(map(str, offsets)) + "};")
    yield "static const uint32_t s_pairs[] = {"
    for i in range(0, len(pairs), 8):
        yield "  " + ",".join(f"0x{v:08X}" for v in pairs[i : i + 8]) + ","
    yield "};"


def array(name, width, values):
    yield f"static const uint{width}_t {name}[] = {{"
    for i in range(0, len(values), 16):
        yield "  " + ",".join(map(str, values[i : i + 16])) + ","
    yield "};"


def u16(path):
    return [w[0] for w in struct.iter_unpack("<H", path.read_bytes())]


def include(root, output):
    cfg = json.loads((root / "model.json").read_text())
    if cfg.get("format") != 2:
        raise ValueError("Stale system model. Run freeinktype pebble train again.")
    lines = [f"enum {{ FI_SEED = {cfg['seed']}, FI_RESIDENT = {cfg['resident']} }};"]
    lines += array("s_head", 16, u16(root / "routes.bin"))
    lines += array("s_seeds", 8, (root / "seeds.bin").read_bytes())
    lines += array("s_local", 16, u16(root / "resident.bin"))
    lines += array("s_regions", 32, cfg["spans"])
    lines += array("s_bounds", 16, cfg["cuts"])
    lines += array("s_p", 8, cfg["prob"])
    lines.append(f"#define FI_SYSTEM_COLOR {int(any(m['color'] for m in cfg['fonts'].values()))}")
    # Build composition only for scalars present in a Gothic face.
    coverage = set()
    for name, face in cfg["fonts"].items():
        if name.startswith(("GOTHIC_", "EXTRA_")) and not name.endswith("_EMOJI"):
            for span in cfg["spans"][face["ranges"] : face["ranges"] + face["count"]]:
                lo = span & 0x1FFFFF
                coverage.update(range(lo, lo + 1 + (span >> 21)))
    lines += accent_pairs(coverage)
    lines.append("static const FreeInkFace s_fonts[] = {")
    cases = []
    for index, (name, m) in enumerate(cfg["fonts"].items()):
        assert m["n"] == index
        fields = ("ranges", "count", "first", "wildcard", "characters", "size", "color")
        values = [m[k] for k in fields] + [m.get("extension", 0)]
        lines.append("  {" + ",".join(map(str, values)) + "},")
        if not m.get("internal"):
            cases.append(f"FI_SYSTEM_FACE({name},{m['n']})")
    lines.append("};")
    cases.append("FI_SYSTEM_FACE(FONT_FALLBACK_INTERNAL,0)")
    output.mkdir(exist_ok=True, parents=True)
    (output / "FreeInkSlots.inc").write_text("\n".join(cases) + "\n")
    (output / "FreeInkModel.inc").write_text("\n".join(lines) + "\n")


MODEL = ("FreeInkModel.inc", "FreeInkSlots.inc", "experts.bin")
MENU = ("FreeInkMenus.h", "FreeInkDictionary.inc", "menus.bin")


def signature(root, names):
    return {file: hashlib.sha256((root / file).read_bytes()).hexdigest() for file in names}


def finish(root, menus):
    include(root, root)
    labels = json.loads((root / "labels.json").read_text())
    files = signature(root, MODEL + (MENU if menus else ()))
    info = {"version": 2, "menus": menus, "fonts": labels["hashes"], "files": files}
    info["labels_sha256"] = hashlib.sha256((root / "labels.bin").read_bytes()).hexdigest()
    (root / "manifest.json").write_text(json.dumps(info, indent=2) + "\n")

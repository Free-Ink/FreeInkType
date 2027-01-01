"""Replay the release recipes from portable inputs and check frozen outputs."""

import json
import sys
from pathlib import Path

from .crosspoint import library
from .output import destination


def add_replay(targets):
    parser = targets.add_parser(
        "reproduce", help="Rebuild and check the Pebble and CrossPoint reference outputs"
    )
    parser.add_argument(
        "--inputs", type=Path, required=True, help="Local stock/, fonts/ and packs/ directories"
    )
    parser.add_argument("-o", "--output", type=Path, required=True, help="New output directory")
    parser.add_argument(
        "--sanitize", action="store_true", help="Enable sanitizer checks on both C decoders"
    )
    parser.set_defaults(handler=reproduce)


def watches(inputs, root, sanitize):
    from .pebble.system_fit import compile_assets
    from .pebble.verify import check

    packs = inputs / "packs"
    for platform in ("flint", "basalt", "emery"):
        print(f"Training {platform}", flush=True)
        stock = inputs / "stock" / platform
        out = root / platform
        out.mkdir(parents=True)
        emoji = inputs / "stock/flint/fonts" if platform == "basalt" else None
        compile_assets(stock, out, inputs / "fonts", packs, sys.executable, emoji)
        check(out, stock=stock, packs=packs, sanitize=sanitize)


def readers(inputs, root, sanitize):
    from .crosspoint.neural_pack import LATIN_BOOK, STYLES, write

    fonts = inputs / "fonts"
    root.mkdir()
    extended = (*LATIN_BOOK, (0x370, 0x3FF), (0x1F00, 0x1FFF), (0x400, 0x52F))
    recipes = {
        "small": ("Inter", {"regular": fonts / "Inter-regular.ttf"}, LATIN_BOOK, False),
        "compact": ("Literata", {k: fonts / f"Literata-{k}.ttf" for k in STYLES}, LATIN_BOOK, True),
        "precision": (
            "NotoSans",
            {"regular": fonts / "NotoSansExtended-regular.ttf"},
            extended,
            False,
        ),
    }
    for profile in library.PROFILES:
        family = None
        if profile in recipes:
            name, styles, ranges, serif = recipes[profile]
            print(f"Training {name}", flush=True)
            family = root / (name + ".inkpack")
            write(family, styles, ranges, serif)
        library.build(profile, root / profile)
        library.verify(root / profile, font=family, sanitize=sanitize)


def check_inputs(root):
    checksums = Path(__file__).with_name("inputs.sha256").read_text().splitlines()
    for entry in checksums:
        expected, name = entry.split("  ", 1)
        path = root / name
        if not path.is_file() or library.digest(path) != expected:
            raise ValueError(f"Missing or changed reference input: {name}")
    print(f"Checked {len(checksums)} reference inputs", flush=True)


def reproduce(args):
    expected = json.loads(Path(__file__).with_name("reference.json").read_text())
    for item in ("fonts", "packs", "stock/flint", "stock/basalt", "stock/emery"):
        if not (args.inputs / item).is_dir():
            raise ValueError(
                f"Missing {args.inputs / item}. See the reference inputs in docs/reproducing.md"
            )
    check_inputs(args.inputs)
    with destination(args.output) as out:
        readers(args.inputs, out / "crosspoint", args.sanitize)
        watches(args.inputs, out / "pebble", args.sanitize)
        observed = {path: library.digest(out / path) for path in expected}
        changed = [name for name, sha in observed.items() if expected[name] != sha]
        if changed:
            raise ValueError(
                "C checks passed but the reference bytes differ. Check the inputs and pinned tools for "
                + ", ".join(changed)
            )
        (out / "verified.json").write_text(json.dumps(observed, indent=2) + "\n")
    print(f"All {len(expected)} reference files match. Wrote {args.output}")

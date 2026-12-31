"""Build or check training inputs and firmware resources."""

import sys
from pathlib import Path

from ..output import destination


def add_commands(parser):
    commands = parser.add_subparsers(dest="operation", required=True)
    extract = commands.add_parser(
        "extract", help="Export just the stock fonts and message template"
    )
    extract.add_argument("--stock", type=Path, required=True, help="Original PebbleOS build")
    extract.add_argument(
        "-o", "--output", type=Path, required=True, help="New directory for portable inputs"
    )
    train = commands.add_parser("train", help="Fit the exact system font model and optional menus")
    train.add_argument(
        "--stock", type=Path, required=True, help="Original build or an extracted input directory"
    )
    train.add_argument(
        "-o", "--output", type=Path, required=True, help="New directory for the model"
    )
    train.add_argument("--fonts", type=Path, help="Gothic Cyrillic and symbol source directory")
    train.add_argument("--packs", type=Path, help="Offline pack release with manifest.json")
    train.add_argument(
        "--emoji-dir", type=Path, help="Monochrome EMOJI_*.pbf sources for missing menu icons"
    )
    train.add_argument(
        "--torch-python", default=sys.executable, help="Python interpreter with PyTorch"
    )
    verify = commands.add_parser("verify", help="Test every label with the C decoders")
    verify.add_argument("model", type=Path)
    verify.add_argument(
        "--stock", type=Path, help="Compare to original system fonts and message keys"
    )
    verify.add_argument("--packs", type=Path, help="Compare to original language packs")
    verify.add_argument(
        "--build", type=Path, help="Check replacement in the finished PebbleOS build"
    )
    verify.add_argument(
        "--source", type=Path, help="Require PebbleOS decoder sources to match this version"
    )
    verify.add_argument(
        "--sanitize", action="store_true", help="Run with AddressSanitizer and UBSan"
    )


def run(args):
    if args.operation == "verify":
        from .verify import check

        return check(
            args.model,
            stock=args.stock,
            packs=args.packs,
            build=args.build,
            source=args.source,
            sanitize=args.sanitize,
        )
    with destination(args.output) as out:
        if args.operation == "extract":
            from .stock import extract

            extract(args.stock, out)
        else:
            from .system_fit import compile_assets

            if args.emoji_dir and not args.packs:
                raise ValueError("--emoji-dir is used with --packs")
            compile_assets(
                args.stock, out, args.fonts, args.packs, args.torch_python, args.emoji_dir
            )
    print(f"Wrote {args.output}")

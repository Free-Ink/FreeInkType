"""Fit custom fonts or export the complete multilingual C library."""

from pathlib import Path

from ..output import destination
from .library import PROFILES


def require_pack(path):
    if path.suffix != ".inkpack":
        raise ValueError("Choose a file ending in .inkpack")


def add_commands(parser):
    commands = parser.add_subparsers(dest="operation", required=True)
    train = commands.add_parser("train", help="Learn a custom .inkpack family from local fonts")
    for name in ("regular", "bold", "italic", "bolditalic"):
        train.add_argument(
            "--" + name,
            required=name == "regular",
            help="TTF, OTF or a variable instance like font.ttf@wght=700",
        )
    train.add_argument(
        "--serif", action="store_true", help="Use serif forms for shared scripts where available"
    )
    train.add_argument(
        "--scripts", default="latin", help="Comma-separated selections from latin,greek,cyrillic"
    )
    train.add_argument("-o", "--output", type=Path, required=True, help="New .inkpack file")
    build = commands.add_parser("build", help="Export a complete pre-trained C11 library")
    build.add_argument("--profile", choices=PROFILES, default="small")
    build.add_argument(
        "--hinted-ui",
        action="store_true",
        help="Include the scalable Noto Sans fit for monochrome menus",
    )
    build.add_argument("-o", "--output", type=Path, required=True, help="New library directory")
    verify = commands.add_parser("verify", help="Compile and exercise the exported C library")
    verify.add_argument("library", type=Path)
    verify.add_argument(
        "--all-sizes",
        action="store_true",
        help=(
            "Check default-region mappings and any supplied family's learned forms "
            "at 15 sizes in gray and monochrome (slow). Checks mask integrity only."
        ),
    )
    verify.add_argument("--font", type=Path, help="Also open a custom .inkpack family")
    verify.add_argument(
        "--sanitize", action="store_true", help="Run with AddressSanitizer and UBSan"
    )


def run(args):
    if args.operation == "train":
        from .neural_pack import LATIN_BOOK, STYLES, write

        choices = {
            "latin": LATIN_BOOK,
            "greek": ((0x370, 0x3FF), (0x1F00, 0x1FFF)),
            "cyrillic": ((0x400, 0x52F),),
        }
        scripts = {name.strip().lower() for name in args.scripts.split(",")}
        if not scripts <= choices.keys():
            raise ValueError("Choose from latin,greek,cyrillic")
        require_pack(args.output)
        intervals = [pair for tag in sorted(scripts) for pair in choices[tag]]
        fonts = {key: getattr(args, key) for key in STYLES}
        with destination(args.output, file=True) as out:
            write(out, fonts, intervals, args.serif)
        print(f"Wrote {args.output}")
    elif args.operation == "build":
        from .library import build

        with destination(args.output) as out:
            build(args.profile, out, hinted_ui=args.hinted_ui)
        print(f"Wrote {args.output}")
    else:
        from .library import verify

        if args.font is not None:
            require_pack(args.font)
        verify(args.library, font=args.font, sanitize=args.sanitize, all_sizes=args.all_sizes)

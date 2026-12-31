"""FreeInkType command-line interface."""

import argparse
import struct
import subprocess


def main(argv=None):
    from .crosspoint import commands as crosspoint
    from .pebble import commands as pebble
    from .replay import add_replay

    parser = argparse.ArgumentParser(
        prog="freeinktype", description="Train fonts and build native embedded runtimes."
    )
    parser.add_argument("--version", action="version", version="%(prog)s 0.1.0")
    targets = parser.add_subparsers(dest="target", required=True)
    for name, module, description in [
        ("pebble", pebble, "Exact watch fonts and offline menus"),
        ("crosspoint", crosspoint, "Scalable family packs and multilingual firmware libraries"),
    ]:
        target = targets.add_parser(name, help=description)
        module.add_commands(target)
        target.set_defaults(handler=module.run)

    add_replay(targets)
    args = parser.parse_args(argv)
    if not __debug__:
        parser.error("Run with assertions enabled. They protect training and verification.")
    try:
        args.handler(args)
    except ModuleNotFoundError as error:
        extra = "crosspoint,pebble" if args.target == "reproduce" else args.target
        parser.error(f"{error}. Install freeinktype[{extra}] for this command.")
    except (
        OSError,
        ValueError,
        KeyError,
        struct.error,
        subprocess.CalledProcessError,
        AssertionError,
    ) as error:
        parser.error(str(error) or f"{type(error).__name__} during {args.target}")
    return 0

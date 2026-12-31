"""Compile the exported library for ESP32-C3 and count object sections before linking."""

import argparse
import json
import subprocess
import tempfile
from pathlib import Path


def measure(root, prefix):
    manifest = json.loads((root / "freeinktype.json").read_text())
    with tempfile.TemporaryDirectory() as temp:
        build = Path(temp)
        objects = []
        for src in sorted((root / "src").rglob("*.c")):
            obj = build / f"{src.stem}.o"
            subprocess.run(
                [
                    prefix + "gcc",
                    "-std=c11",
                    "-Os",
                    "-march=rv32imc",
                    "-mabi=ilp32",
                    "-ffunction-sections",
                    "-fdata-sections",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    "-I",
                    root / "include",
                    "-I",
                    root / "src",
                    "-c",
                    src,
                    "-o",
                    obj,
                ],
                check=True,
            )
            objects.append(obj)
        summary = subprocess.check_output([prefix + "size", "-B", *objects], text=True)
        sizes = [tuple(map(int, row.split()[:3])) for row in summary.splitlines()[1:]]
        text, data, bss = map(sum, zip(*sizes, strict=True))
    print(
        f"{manifest['profile']:<10} {manifest['model_bytes']:>9} {text + data:>10} "
        f"{data:>6} {bss:>6} {text + data - manifest['model_bytes']:>9}"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("libraries", nargs="+", type=Path)
    parser.add_argument(
        "--prefix", default="riscv32-esp-elf-", help="Toolchain prefix including trailing hyphen"
    )
    args = parser.parse_args()
    print(subprocess.check_output([args.prefix + "gcc", "--version"], text=True).splitlines()[0])
    print("Profile        Files    RO+data   Data    BSS    Excess")
    for library in args.libraries:
        measure(library, args.prefix)

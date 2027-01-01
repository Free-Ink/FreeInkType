"""Combine matched model files and decoder sources into a portable C11 library."""

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import compile_edge_model, embed

HERE = Path(__file__).resolve().parent
PROFILES = ("small", "compact", "precision", "regional")


def files(root):
    return sorted(p for p in root.rglob("*") if p.is_file())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(profile, out, *, quiet=False, hinted_ui=False):
    if profile not in PROFILES:
        raise ValueError("Unknown firmware profile")
    # The profile overrides some common sources. Never include local experiments.
    inventory = (HERE / "exports.txt").read_text().splitlines()
    # Regional preserves the small profile's Han strokes, rasterizer and book families.
    layers = ("common", "profiles/small") if profile == "regional" else ("common",)
    for folder in (*layers, f"profiles/{profile}"):
        for name in inventory:
            if not name.startswith(folder + "/"):
                continue
            if name.startswith("common/hints/") and not hinted_ui:
                continue
            src = HERE / name
            if not src.is_file() or src.resolve() != src:
                raise ValueError(f"Missing or linked library input: {name}")
            dst = out / src.relative_to(HERE / folder)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
    compiled = compile_edge_model.header((HERE / "edges.ecn").read_bytes())
    (out / "src/edge_table.h").write_text(compiled)
    sizes = embed.generate(
        out, out / "src", hinted_ui=hinted_ui, serif_hangul=profile == "regional"
    )
    report = {
        "format": 1,
        "profile": profile,
        "model_bytes": sum(sizes.values()),
        "assets": sizes,
        "files": {p.relative_to(out).as_posix(): digest(p) for p in files(out)},
    }
    (out / "freeinktype.json").write_text(json.dumps(report, indent=2) + "\n")
    if not quiet:
        print(f"{profile}: {sum(sizes.values()):,} model bytes, plus the compiled C runtime")
    return report


def verify(library, *, font=None, sanitize=False, all_sizes=False):
    from .fixture import family
    from .neural_pack import LIMIT, read_header

    root = library.resolve()
    manifest = json.loads((root / "freeinktype.json").read_text())
    match manifest:
        case {"profile": str() as profile, "assets": dict() as assets}:
            hinted_ui = "Menu.net" in assets
        case _:
            raise ValueError("Invalid library manifest")
    if font:
        if font.stat().st_size > LIMIT:
            raise ValueError("The pack exceeds one 128 KiB card slot")
        read_header(font.read_bytes())
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        expected = build(profile, work / "expected", quiet=True, hinted_ui=hinted_ui)
        if manifest != expected:
            raise ValueError("The library manifest differs from this CLI release")
        for folder in ("src", "include"):
            known = {name for name in expected["files"] if name.startswith(folder + "/")}
            actual = {p.relative_to(root).as_posix() for p in files(root / folder)}
            if actual != known:
                raise ValueError(f"Unexpected library inputs in {folder}: {sorted(actual ^ known)}")
        for name, sha in expected["files"].items():
            if digest(root / name) != sha:
                raise ValueError(f"Changed library file: {name}")
        regular, pair = work / "regular.inkpack", work / "pair.inkpack"
        regular.write_bytes(family(False))
        pair.write_bytes(family(True))
        binary = work / "audit"
        flags = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all"] if sanitize else []
        if all_sizes:
            flags.append("-DFIT_ALL_SIZES")
        if hinted_ui:
            flags.append("-DFIT_HINTED_UI")
        if profile == "regional":
            flags.append("-DFIT_REGIONAL")
        sources = [root / k for k in expected["files"] if k.startswith("src/") and k.endswith(".c")]
        subprocess.run(
            [
                os.environ.get("CC", "cc"),
                "-std=c11",
                "-O2",
                "-Wall",
                "-Wextra",
                "-Werror",
                *flags,
                "-I",
                root / "include",
                "-I",
                root / "src",
                *sources,
                HERE / "audit.c",
                "-o",
                binary,
            ],
            check=True,
        )
        subprocess.run([binary, regular, pair, *([font] if font else [])], check=True)

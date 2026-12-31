"""Measure the same four source faces and character selection in both scalable renderers."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import sys
from tempfile import TemporaryDirectory

web = Path(__file__).resolve().parents[1]
sdk = Path(os.environ.get("FREEINK_SDK", web.parent.parent / "freeink-sdk"))
sys.path[:0] = [str(web.parent / "src"), str(sdk.resolve() / "libs/font/FreeInkType")]
from freeinktype.crosspoint import neural_pack as pack

scripts = {
    "FreeInkBook": pack.LATIN_BOOK + ((0x400, 0x52F),),
    "FreeInkClear": pack.LATIN_BOOK + ((0x370, 0x3FF), (0x1F00, 0x1FFF), (0x400, 0x52F)),
    "FreeInkMono": pack.LATIN_BOOK,
}


def outline(path, ranges):
    source = pack.Source(str(path))
    sample = "".join(chr(cp) for cp in pack.letters(ranges)
                     if source.face.get_char_index(cp) and source.width(cp) is not None)
    shutil.copyfile(path, "input.ttf")
    result = runpy.run_path(str(web / "converter/compile_font.py"),
                            init_globals={"mode": "sample", "sample": sample})
    report = json.loads(result["result"])
    # Both formats also carry the space advance.
    if report.get("omitted") != 0 or report["included"] != len(sample) + 1:
        raise ValueError(f"Different character selection in {path.name}: {report}")
    return len(sample), Path("output.inkfont").stat().st_size


def measure(inputs):
    result = {}
    manifest = json.loads((web / "families/sources.json").read_text())
    for name, ranges in scripts.items():
        faces = {}
        counts = []
        for style, (file, digest) in zip(pack.STYLES, manifest[name]["sha256"].items(), strict=True):
            path, = inputs.rglob(file)
            if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                raise ValueError(f"Source changed: {file}")
            faces[style] = str(path)
            counts.append(outline(path, ranges))
        trained = Path(name + ".inkpack")
        pack.write(trained, faces, ranges, serif=name == "FreeInkBook", say=lambda message: None)
        if trained.read_bytes() != (web / "families" / name / trained.name).read_bytes():
            raise ValueError(f"Training did not reproduce {name}")
        result[name] = {
            "forms": sum(count for count, size in counts),
            "outline_bytes": sum(size for count, size in counts),
            "neural_bytes": trained.stat().st_size,
        }
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path, help="Folder containing the 12 faces in web/families/sources.json")
    inputs = parser.parse_args().inputs.resolve()
    original = Path.cwd()
    with TemporaryDirectory() as tmp:
        try:
            os.chdir(tmp)
            print(json.dumps(measure(inputs), indent=2))
        finally:
            os.chdir(original)

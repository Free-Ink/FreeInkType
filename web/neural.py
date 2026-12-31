"""Compile the standalone C decoder from this checkout for the live specimen."""
from base64 import b64encode
from io import BytesIO
import json
import subprocess
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo
from pathlib import Path
from tempfile import TemporaryDirectory

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent / "src"))


def downloads(model_bytes):
    from freeinktype.crosspoint.neural_pack import STYLES, read_header

    sizes = []
    rows = []
    costs = json.loads((here / "measurements/family-sizes.json").read_text())
    for name, description in [
        ("FreeInkBook", "Serif · Latin and Cyrillic"),
        ("FreeInkClear", "Sans · Latin, Greek and Cyrillic"),
        ("FreeInkMono", "Monospace · Latin"),
    ]:
        folder = here / "families" / name
        data = (folder / f"{name}.inkpack").read_bytes()
        if costs[name]["neural_bytes"] != len(data):
            raise ValueError(f"Remeasure the four styles of {name}")
        sizes.append(len(data) / 1000)
        if read_header(data) != list(STYLES):
            raise ValueError(f"{name} must include all four styles")
        # The preview reads the uncompressed family directly from its downloadable ZIP.
        bundle = BytesIO()
        with ZipFile(bundle, "w") as archive:
            with archive.open(ZipInfo(f"{name}/{name}.inkpack"), "w") as entry:
                start = bundle.tell()
                entry.write(data)
            archive.writestr(ZipInfo(f"{name}/LICENSE.txt"), (folder / "LICENSE.txt").read_bytes(),
                             compress_type=ZIP_DEFLATED)
        assert bundle.getvalue()[start:start + len(data)] == data
        url = "data:application/zip;base64," + b64encode(bundle.getvalue()).decode("ascii")
        rows.append(f'''<div class="family-row">
<div><h4>{name}</h4><span>{description}</span></div>
<canvas width="390" height="66" role="img" hidden></canvas>
<div><a download="{name}.zip" href="{url}" data-start="{start}" data-size="{len(data)}"
 aria-label="Download {name} ZIP with font and license">Download ZIP ↓</a>
<small>{name}.inkpack · {len(data) / 1000:.0f} KB</small></div>
</div>''')
    if len(costs) != len(rows):
        raise ValueError("Family measurements must match the downloads")
    return "\n".join(rows), f"{min(sizes):.0f}–{max(sizes):.0f}", cost_table(costs, model_bytes)


def cost_table(costs, model_bytes):
    def kb(n):
        return f"{n / 1000:,.0f} KB"

    rows = []
    neural = model_bytes
    outlines = 0
    for name, sizes in costs.items():
        pack, faces = sizes["neural_bytes"], sizes["outline_bytes"]
        neural += pack
        outlines += faces
        rows.append(f'''<tr><th scope="row"><label><input type="checkbox" checked hidden
 data-pack="{pack}" data-faces="{faces}" aria-label="{name}">{name.removeprefix("FreeInk")}</label></th>
<td>{kb(pack)}</td><td>{kb(faces)}</td></tr>''')
    return f'''<table data-model="{model_bytes}" aria-label="Font data by family">
<thead><tr><th scope="col">Family</th><th scope="col">Neural</th><th scope="col">Outlines</th></tr></thead>
<tbody><tr><th scope="row">Model</th><td>{kb(model_bytes)}</td><td>—</td></tr>
{"".join(rows)}</tbody>
<tfoot aria-live="polite" aria-atomic="true"><tr><th scope="row">Total</th>
<td>{kb(neural)}</td><td>{kb(outlines)}</td></tr></tfoot></table>'''


def specimen():
    from freeinktype.crosspoint import library

    with TemporaryDirectory(dir=here.parent / "build") as tmp:
        root = Path(tmp)
        report = library.build("small", root, quiet=True)
        wasm = root / "neural.wasm"
        subprocess.run([
            "zig", "cc", "-target", "wasm32-wasi", "-mexec-model=reactor", "-std=c11",
            "-Os", "-I", root / "include", "-I", root / "src", here / "neural.c",
            *sorted((root / "src").rglob("*.c")), "-o", wasm,
        ], check=True)
        payload = b64encode(wasm.read_bytes()).decode("ascii")
        notices = BytesIO()
        with ZipFile(notices, "w") as archive:
            for path in [root / "LICENSE", root / "NOTICE.md", *sorted((root / "licenses").rglob("*.txt"))]:
                entry = ZipInfo(path.relative_to(root).as_posix())
                archive.writestr(entry, path.read_bytes(), compress_type=ZIP_DEFLATED)
    preview = (here / "neural.js").read_text()
    if f'{report["model_bytes"]:,}' not in (here / "whitepaper.typ").read_text():
        raise ValueError("Update the published size of the small reader model")
    return preview.replace("NEURAL_WASM", payload), b64encode(notices.getvalue()).decode("ascii"), report["model_bytes"]

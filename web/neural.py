"""Compile the standalone C decoder from this checkout for the live specimen."""
from base64 import b64encode
from io import BytesIO
import subprocess
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo
from pathlib import Path
from tempfile import TemporaryDirectory

here = Path(__file__).resolve().parent


def specimen():
    sys.path.insert(0, str(here.parent / "src"))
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
    return preview.replace("NEURAL_WASM", payload), b64encode(notices.getvalue()).decode("ascii"), f'{report["model_bytes"] / 1000:.0f}'

"""Pin the SDK source files used by the outline specimen and converter."""
import hashlib
import os
from pathlib import Path


def header_digest(sdk):
    font = sdk / "libs/font"
    headers = [
        *(font / "FreeInkNoto/include/noto" / name for name in (
            "InkFamily.h", "InkCompanions.h", "HanCard.h", "HanRaster.h", "HanCodec.h",
        )),
        *(font / "FreeInkType/include" / name for name in (
            "FreeInkType.h", "InkTypeCard.h", "InkTypeFile.h", "InkTypeHint.h", "InkTypeRaster.h",
        )),
        font / "FreeInkType/tools/inktype_font.py",
    ]
    digest = hashlib.sha256()
    for source in headers:
        if not source.is_file():
            raise SystemExit(f"Set FREEINK_SDK to the SDK checkout. Missing {source}")
        digest.update(source.relative_to(sdk).as_posix().encode() + b"\0")
        digest.update(source.read_bytes() + b"\0")
    return digest.hexdigest()


if __name__ == "__main__":
    sdk = Path(os.environ.get("FREEINK_SDK", Path(__file__).resolve().parents[2] / "freeink-sdk"))
    print(header_digest(sdk))

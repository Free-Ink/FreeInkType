# /// script
# dependencies = ["fonttools==4.69.1"]
# ///
"""Build a standalone native text experiment, separate from the site."""
from base64 import b64encode
import html
import sys
import json
import os
from pathlib import Path
import subprocess

here = Path(__file__).resolve().parent
web = here.parent
root = web.parent
out = root / 'build'
out.mkdir(exist_ok=True)
sdk = Path(os.environ.get('FREEINK_SDK', root.parent / 'freeink-sdk'))
wasm = out / 'han-web.wasm'
def build_decoder():
    subprocess.run([
        'zig', 'c++', '-target', 'wasm32-wasi', '-mexec-model=reactor', '-std=c++17',
        '-Os', '-fno-exceptions', '-fno-rtti', '-I' + str(sdk / 'libs/font/FreeInkNoto/include/noto'),
        *['-I' + str(sdk / 'libs/font' / lib / 'include') for lib in ('FreeInkNoto', 'FreeInkType')],
        here / 'decode.cpp', '-o', wasm,
    ], check=True)

    return wasm.read_bytes()

sys.path.insert(0, str(web))
from font_metadata import metadata

def encode(data):
    return b64encode(data).decode()

if __name__ == '__main__':
    build_decoder()
    tables = metadata('FreeInk Han Lab', han=True)
    count = len(json.loads((web / "coverage.json").read_text())["FreeInkHan.inkfont"])
    page = (here / 'demo.html').read_text()
    for key, value in dict(count=str(count), characters=f'{count:,}',
                           script=(web / 'native-font.js').read_text(), tables=json.dumps(tables),
                           bank=encode((web / 'FreeInkHan.inkfont').read_bytes()),
                           decoder=encode(wasm.read_bytes()), notices=html.escape((web / 'Edition-LICENSE.txt').read_text())).items():
        page = page.replace('{{' + key + '}}', value)
    assert '{{' not in page
    (out / 'FreeInkHanLab.html').write_text(page)

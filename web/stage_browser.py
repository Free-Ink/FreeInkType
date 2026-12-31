"""Build the downloadable browser library and use the same files on the demo page."""
from base64 import b64encode
from pathlib import Path
import json
import runpy
import zipfile

from font_metadata import metadata

web = Path(__file__).resolve().parent
src = web / 'browser'


def stage_browser(out):
    build = runpy.run_path(str(web / 'native-han/build.py'))
    dest = out / 'web'
    dest.mkdir(exist_ok=True)
    bank = (web / 'FreeInkHan.inkfont').read_bytes()
    count = len(json.loads((web / "coverage.json").read_text())["FreeInkHan.inkfont"])
    script = (src / 'library.js').read_text()
    for key, value in dict(writer=(web / 'native-font.js').read_text(), bytes=str(len(bank)), count=str(count),
                           decoder=b64encode(build['build_decoder']()).decode(),
                           tables=json.dumps(metadata('FreeInk Han Web', han=True))).items():
        script = script.replace('{{' + key + '}}', value)
    notices = [web / 'LICENSE', web.parent / 'LICENSE', build['sdk'] / 'LICENSE', build['sdk'] / 'NOTICE',
               web / 'Edition-LICENSE.txt']
    files = {'freeink-han.js': script.encode(), 'FreeInkHan.inkfont': bank,
             'licenses.txt': b'\n\n'.join(p.read_bytes() for p in notices),
             'example.html': (src / 'example.html').read_bytes(), 'README.md': (src / 'README.md').read_bytes()}
    archive = dest / 'freeink-web.zip'
    with zipfile.ZipFile(archive, 'w') as z:
        for name, data in files.items():
            z.writestr(zipfile.ZipInfo(name), data, zipfile.ZIP_DEFLATED)
            (dest / name).write_bytes(data)
    page = (src / 'index.html').read_text().replace('{{zip}}', f'{archive.stat().st_size / 1000:.0f}')
    page = page.replace('{{characters}}', f'{count:,}')
    page = page.replace('{{bank}}', f'{len(bank) / 1000:.0f}')
    page = page.replace('{{script}}', f'{len(files["freeink-han.js"]) / 1000:.0f}')
    (dest / 'index.html').write_text(page)
    for name in ('demo.js', 'style.css'):
        (dest / name).write_bytes((src / name).read_bytes())
    return ['web/' + name for name in (*files, archive.name, 'index.html', 'demo.js', 'style.css')]

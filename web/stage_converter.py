"""Self-host converter dependencies so a selected file never leaves the browser."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import zipfile

here = Path(__file__).resolve().parent
src = here / 'converter'
root = here.parent
cache = root / 'build/converter-cache'
sdk = Path(os.environ.get('FREEINK_SDK', root.parent / 'freeink-sdk'))
engine = sdk / 'libs/font/FreeInkType'


def get(name, url, digest):
    file = cache / name
    if not file.exists():
        subprocess.run(['curl', '-fsSL', '--retry', '2', url, '-o', file], check=True)
    if hashlib.sha256(file.read_bytes()).hexdigest() != digest:
        raise ValueError(f'Invalid dependency at {file}')
    return file


def stage_converter(out):
    dest = out / 'convert'
    dest.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)
    runtime = get('pyodide.tgz', 'https://registry.npmjs.org/pyodide/-/pyodide-0.28.3.tgz',
                  'bc3accb122c2c5d840b26ce56b100a21ab94aea4fe387a5b5c072ec6a88b7a62')
    tools = get('fonttools.zip', 'https://files.pythonhosted.org/packages/43/ef/3575cacafe63d7d78b639e815bb3637cd0a66c6365efc5aed636a92cdb12/fonttools-4.69.1-py3-none-any.whl',
                '20e9dfac71694d9eeae48bb53c877bdf43b914794d69a769940728a1929cc835')
    license = get('pyodide-license.txt', 'https://raw.githubusercontent.com/pyodide/pyodide/0.28.3/LICENSE',
                  '1f256ecad192880510e84ad60474eab7589218784b9a50bc7ceee34c2b91f1d5')
    files = ['pyodide.js', 'pyodide.asm.js', 'pyodide.asm.wasm', 'python_stdlib.zip', 'pyodide-lock.json']
    with tarfile.open(runtime) as archive:
        for name in files:
            (dest/name).write_bytes(archive.extractfile('package/'+name).read())
    shutil.copyfile(tools, dest/'fonttools.zip')
    with zipfile.ZipFile(dest/'compiler.zip', 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, path in [('compile_font.py', src/'compile_font.py'),
                           ('tools/inktype_font.py', engine/'tools/inktype_font.py'),
                           ('include/InkTypeRaster.h', engine/'include/InkTypeRaster.h')]:
            archive.writestr(zipfile.ZipInfo(name), path.read_bytes(), zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(tools) as wheel:
        notices = [wheel.read(n).decode() for n in wheel.namelist() if '/licenses/' in n]
    notices.append((here/'Edition-LICENSE.txt').read_text())
    notices += [(sdk/n).read_text() for n in ('LICENSE', 'NOTICE')]
    notices += ['Pyodide source https://github.com/pyodide/pyodide/tree/0.28.3',license.read_text()]
    (dest/'licenses.txt').write_text('\n\n'.join(notices))
    subprocess.run(['zig','c++','-target','wasm32-wasi','-mexec-model=reactor','-std=c++17',
                    '-Os','-fno-exceptions','-fno-rtti','-I'+str(engine/'include'),
                    src/'preview.cpp','-o',dest/'preview.wasm'],check=True)
    for name in ('index.html','converter.css','worker.js'):
        shutil.copyfile(src/name,dest/name)
    (dest/'converter.js').write_text((here/'vector.js').read_text() + (src/'converter.js').read_text())
    shutil.copyfile(here/'fi.svg',dest/'fi.svg')
    files += ['fonttools.zip','compiler.zip','licenses.txt','preview.wasm','fi.svg',
              'index.html','converter.css','converter.js','worker.js']
    return ['convert/'+n for n in files]

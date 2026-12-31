# /// script
# dependencies = ["playwright==1.66.1"]
# ///
"""Exercise the public demo and run the downloaded kit on an isolated origin."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from zipfile import ZipFile

from playwright.sync_api import sync_playwright

bank = Path(__file__).resolve().parents[1] / 'FreeInkHan.inkfont'
url = sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:8774/web/'
with sync_playwright() as pw, TemporaryDirectory() as folder:
    browser = pw.chromium.launch()
    page = browser.new_page()
    requests = []
    page.on('request', lambda r: requests.append(r.url))
    page.goto(url)
    page.wait_for_selector('#sample[lang="zh-Hans"]')
    for width in (320, 375, 768, 821, 1280):
        page.set_viewport_size(dict(width=width, height=900))
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), width
    sample = page.locator('#sample')
    original = sample.inner_text()
    images = set()
    for lang in ('zh-Hans', 'zh-Hant', 'ja'):
        page.select_option('#region', lang)
        page.wait_for_selector(f'#sample[lang="{lang}"]')
        assert 'loaded' in page.inner_text('#status')
        assert page.inner_text('#time').endswith(' ms')
        assert page.inner_text('#bank') == f'{bank.stat().st_size / 1000:.0f} KB'
        assert page.inner_text('#font').startswith('4.8')
        assert sample.inner_text() == original
        assert page.evaluate("[...document.fonts].filter(f=>f.family.startsWith('FreeInkHan-')).length") == 1
        images.add(sample.screenshot())
    assert len(images) == 3
    assert requests.count(url + 'FreeInkHan.inkfont') == 1
    sample.fill('漢字')
    page.locator('#size').press('End')
    assert page.inner_text('output') == '88 px'
    page.click('#reset')
    assert sample.inner_text() == original
    with page.expect_download() as info:
        page.click('#download')
    with ZipFile(info.value.path()) as kit:
        assert set(kit.namelist()) == {'freeink-han.js', 'FreeInkHan.inkfont', 'licenses.txt', 'README.md', 'example.html'}
        assert kit.read('FreeInkHan.inkfont') == (Path(__file__).resolve().parents[1] / 'FreeInkHan.inkfont').read_bytes()
        kit.extractall(folder)
    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(SimpleHTTPRequestHandler, directory=folder))
    Thread(target=server.serve_forever, daemon=True).start()
    origin = f'http://127.0.0.1:{server.server_port}/'
    requests.clear()
    page.goto(origin + 'example.html')
    page.wait_for_function("document.querySelector('p').style.fontFamily === 'FreeInkHan-ja'")
    assert all(r.startswith(origin) for r in requests)
    server.shutdown()
    server.server_close()
    page = browser.new_page()
    page.route('**/FreeInkHan.inkfont', lambda r: r.abort())
    assert page.goto(url).ok
    page.locator("#status").filter(has_text="system fonts").wait_for(timeout=6000)
    page.unroute('**/FreeInkHan.inkfont')
    page.select_option('#region', 'ja')
    page.wait_for_selector('#sample[lang="ja"]')
    browser.close()
    print('Regional faces, measurements, editing, fallback, retry and isolated ZIP example passed')

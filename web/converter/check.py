"""Run against the staged or deployed converter. Uses the SDK's open test face."""
import hashlib
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[2]
sdk = Path(os.environ.get('FREEINK_SDK', root.parent / 'freeink-sdk'))
font = sdk / 'libs/font/FreeInkNoto/source/FreeInkSerif-Regular.ttf'
url = sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:8774/convert/'
# Golden output from the desktop inkfont.py --no-shaping --intervals '(0x0000-0x10FFFF)'.
golden = '5449825375a24a671aa0fd44aa1eb383f05746ed727ac0de1e0f76914f4b86f2'

with sync_playwright() as pw:
    browser = pw.chromium.launch()
    page = browser.new_page()
    requests, errors = [], []
    page.context.on('request', requests.append)
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(url)

    def preview():
        page.wait_for_selector('#status.error,#result:visible', timeout=90000)
        assert page.is_visible('#result'), page.inner_text('#status')
        assert page.locator('#curves:visible path').count() > 0
        page.check('#pixel-mode')
        assert page.is_visible('#preview') and page.is_hidden('#curves')
        assert page.eval_on_selector('#preview', """c => c.getContext('2d')
            .getImageData(0,0,c.width,c.height).data.some(v => v > 0)""")

        page.uncheck('#pixel-mode')

    page.set_input_files('#file', dict(name='bad.ttf', mimeType='font/ttf', buffer=b'x'*16))
    page.wait_for_selector('#status.error')
    assert not page.is_visible('#download')
    page.set_input_files('#file', font)
    preview()
    with page.expect_download() as info:
        page.click('#download')
    assert info.value.suggested_filename == font.with_suffix('.inkfont').name
    assert hashlib.sha256(info.value.path().read_bytes()).hexdigest() == golden
    for width in (320, 390, 768, 1280):
        page.set_viewport_size(dict(width=width, height=850))
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), width
    page.set_viewport_size(dict(width=375, height=812))
    page.fill('#text', 'ABBA')
    page.select_option('#coverage', 'sample')
    preview()
    assert page.inner_text('#count').startswith('3 of ')
    page.fill('#text', 'ABC')
    assert not page.get_attribute('#download', 'href')
    page.select_option('#coverage', 'latin')
    page.click('#cancel')
    assert page.is_enabled('#convert') and not page.is_visible('#result')
    page.click('#convert')
    preview()
    for request in requests:
        method, target = request.method, urlsplit(request.url)
        # Chromium reports the edge-injected beacon even when CSP prevents network access.
        if target.hostname == 'static.cloudflareinsights.com' and request.failure == 'csp':
            assert method == 'GET' and target.path.startswith('/beacon.min.js/') and not target.query
            continue
        assert method == 'GET' and target[:2] == urlsplit(url)[:2] and not target.query, target
    assert not errors, errors
    browser.close()
    print('Desktop parity, preview, widths, selection, cancellation and same-origin GET checks passed')

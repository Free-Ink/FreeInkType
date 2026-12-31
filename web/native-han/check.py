# /// script
# dependencies = ["playwright==1.66.1", "fonttools==4.69.1"]
# ///
"""Confirm Chromium uses each reconstructed face and audit its native tables."""
from base64 import b64decode
from io import BytesIO
import json
from pathlib import Path

from fontTools.ttLib import TTFont
from playwright.sync_api import sync_playwright

web = Path(__file__).resolve().parent.parent
out = web.parent / 'build'
expected = set(json.loads((web / 'coverage.json').read_text())['FreeInkHan.inkfont'])
with sync_playwright() as pw:
    browser = pw.chromium.launch()
    p = browser.new_page(viewport={'width': 1060, 'height': 830})
    p.context.set_offline(True)
    p.add_init_script("""window.FontFace = new Proxy(FontFace, {
        construct(target, args) {
            window.lastFont = args[1];
            return new target(...args);
        }
    })""")
    p.goto((out / 'FreeInkHanLab.html').as_uri())
    cdp = p.context.new_cdp_session(p)
    cdp.send("DOM.enable")
    cdp.send("CSS.enable")
    root = cdp.send("DOM.getDocument")["root"]["nodeId"]
    node = cdp.send("DOM.querySelector", {"nodeId":root, "selector":"#sample"})["nodeId"]
    rendered = set()
    for i, lang in enumerate(('zh-Hans','zh-Hant','ja')):
        p.select_option("select", index=i)
        p.wait_for_selector(f'#sample[lang="{lang}"]', timeout=5000)
        p.wait_for_function("!document.querySelector('select').disabled")
        p.evaluate('document.fonts.ready')
        assert p.evaluate('document.fonts.size') == 1
        fonts = cdp.send("CSS.getPlatformFontsForNode", {"nodeId":node})['fonts']
        assert fonts and all(f['isCustomFont'] and f['glyphCount'] for f in fonts), fonts
        raw = b64decode(p.evaluate("lastFont.toBase64()"))
        assert sum(int.from_bytes(raw[i:i+4],'big') for i in range(0,len(raw),4)) % 2**32 == 0xb1b0afba
        font = TTFont(BytesIO(raw), checkChecksums=2)
        assert set(font.getBestCmap()) == expected
        assert len(font['hmtx'].metrics) == len(expected)+1
        assert all(font['glyf'][name].numberOfContours > 0 for name in font.getBestCmap().values())
        print(lang, len(raw), p.inner_text('#stats'), fonts)
        rendered.add(p.locator('#sample').screenshot())
    assert len(rendered) == 3
    p.set_viewport_size({'width': 360,'height': 800})
    assert p.evaluate('document.documentElement.scrollWidth <= innerWidth')
    browser.close()

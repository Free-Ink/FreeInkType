# /// script
# dependencies = ["playwright==1.66.1", "fonttools==4.69.1", "typst==0.15.2"]
# ///
"""Stage the self-contained site and its public link previews for Wrangler."""
from base64 import b64decode
import json
import subprocess
import sys
from pathlib import Path
from shutil import copyfile

from playwright.sync_api import sync_playwright
from stage_browser import stage_browser
from stage_converter import stage_converter

here = Path(__file__).resolve().parent
subprocess.run([sys.executable, here / "build.py"], check=True)
out = here.parent / "build/font-ink"
out.mkdir(parents=True, exist_ok=True)
copyfile(here / "eli5.js", out / "eli5.js")
assets = ("index.html", "freeinktype.png", "apple-touch-icon.png",
          "FreeInkType.pdf", "llms.txt", "robots.txt", "sitemap.xml", "eli5.js", "convert/faces.js", *stage_converter(out), *stage_browser(out))
(out / ".assetsignore").write_text("*\n!web/\nweb/*\n!convert/\nconvert/*\n" + "".join(f"!{name}\n" for name in assets))
site = out / "index.html"
copyfile(here.parent / "build/FreeInk.html", site)

# Reuse the actual renderer, colors, brand and first specimen on every deploy.
with sync_playwright() as pw:
    browser = pw.chromium.launch()
    page = browser.new_page(viewport={"width": 1200, "height": 630})
    page.context.set_offline(True)
    page.goto(site.as_uri())
    page.wait_for_selector(".ink #title")
    assert page.locator("#spread svg:visible").count() == 9
    page.wait_for_selector("#neural-preview[data-family]", state="attached")
    # Extract the embedded paper from the same edition, even on a clean checkout.
    link = page.locator("#print")
    (out / "FreeInkType.pdf").write_bytes(b64decode(link.get_attribute("href").split(",", 1)[1]))
    link.evaluate("a => a.setAttribute('href','/FreeInkType.pdf')")
    guide = (here / "llms.txt").read_text()
    for key, selector in {"comparison": ".opening p:first-of-type", "saving": "#bitmap-study .saving"}.items():
        guide = guide.replace("{{" + key + "}}", " ".join(page.locator(selector).all_text_contents()))
    assert "{{" not in guide
    (out / "llms.txt").write_text(guide)
    (out / "robots.txt").write_text("User-agent: *\nAllow: /\nSitemap: https://font.ink/sitemap.xml\n")
    (out / "sitemap.xml").write_text(
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        '<url><loc>https://font.ink/</loc></url>'
        '<url><loc>https://font.ink/web/</loc></url>'
        '<url><loc>https://font.ink/convert/</loc></url>'
        '<url><loc>https://font.ink/FreeInkType.pdf</loc></url></urlset>\n')
    header, hero, fonts = page.evaluate((here / "preview.js").read_text())
    (out / "convert/faces.js").write_text("const readingFaces = " + json.dumps(fonts) + ";\n")
    original = site.read_text()
    # Keep tool links on the same deployment, including private previews.
    for route in ("web", "convert"):
        remote = f'href="https://font.ink/{route}/"'
        local = f'href="/{route}/"'
        header = header.replace(remote, local)
        original = original.replace(remote, local)
    site.write_text(original[:original.index("<header>")] + """
<script>
if (!matchMedia('(forced-colors: active)').matches && window.WebAssembly && window.FontFace) {
  window.previewFaces = (""" + json.dumps(fonts) + """).map(([family, weight, base64, style]) =>
    new FontFace(family, Uint8Array.from(atob(base64), c => c.charCodeAt(0)), {weight, style}));
  previewFaces.forEach(face => document.fonts.add(face));
  document.documentElement.classList.add('preview', 'ink');
}
</script>
""" + header + "\n<main>\n" + hero + "\n" + original[original.index('<section id="neural"'):])
    page.add_style_tag(content="""
        body { width:100%; overflow:hidden }
        header { position:absolute; left:60px; top:52px; height:auto; border:0 }
        .brand { font-size:29px }
        .brand img { width:44px }
        header nav, #print, .opening p, .type-note, .links, #sampler, #proof .picker, #proof .spec-meta { display:none!important }
        .hero { display:block; padding:0 }
        #wordmark { position:absolute; left:60px; top:176px; width:563px }
        .opening { position:absolute; left:60px; top:333px; padding:0 }
        .opening h2 { font-size:60px; line-height:1.07 }
        .opening::after { content:attr(data-card); display:block;
            font:23px/1.35 system-ui; color:#454852; margin-top:32px }
        #proof { display:block; position:absolute; right:0; top:0; width:520px; height:630px;
            padding:82px 30px; border-radius:0 }
        #spread { height:100% }
        main > :not(.hero), footer { display:none!important }
    """)
    page.evaluate("compose()")
    page.screenshot(path=out / assets[1])
    page.add_style_tag(content="""
        :root, body {background:var(--accent)}
        main, .brand > :not(img) {display:none!important}
        header {left:22px;top:22px}
        .brand {font-size:0;gap:0}
        .brand img {width:132px;transform:none;filter:brightness(0) invert(1)}
    """)
    page.screenshot(path=out / assets[2], clip={"x":0,"y":0,"width":180,"height":180})
    browser.close()

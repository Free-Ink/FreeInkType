"""Verify the offline edition, downloads, native parity and responsive controls."""
import argparse
import base64
import csv
import hashlib
import html
import json
import os
from pathlib import Path
import re
from statistics import median
import struct
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import sync_playwright

from paper_assets import trace_han

here = Path(__file__).resolve().parent
root = here.parent
build = root / "build"
sdk = Path(os.environ.get("FREEINK_SDK", root.parent / "freeink-sdk")).resolve()
site = here.parent / "build/FreeInk.html"
pdf = build / "FreeInkType.pdf"
fonts = [here / f"FreeInk{name}.inkfont" for name in ("Serif", "Sans", "Han")]
coverage = json.loads((here / "coverage.json").read_text())
scripts = [row.split("\t") for row in (here / "scripts.tsv").read_text().splitlines()]
atlas = "".join(row[2] for row in scripts)
fixture = json.loads((here / "han-proof.json").read_text())
edition = json.loads((here / "edition.json").read_text())
c3_reader = "160 MHz ESP32-C3 e-reader without PSRAM"
s3_reader = "ESP32-S3 e-reader with 8 MB PSRAM"
s31_reader = "320 MHz ESP32-S31 e-reader with 16 MB PSRAM"
csv_readers = {
    "esp32-s31-render.csv": s31_reader,
    "esp32-c3-sd-turns.csv": c3_reader,
    "esp32-s3-chapter-open.csv": s3_reader,
    "esp32-c3-han-turns.csv": c3_reader,
}
title = "FreeInkType — Fonts for embedded devices"


def check_reader_names(text, *, binary=False):
    pattern = r"xteink|cross[ -]?point|eego|metalio|pebble|flint|basalt|emery"
    # Two-byte model names occur by chance in compressed contours.
    if not binary:
        pattern += r"|(?<![a-z0-9])(?:x[34]|a4)(?![a-z0-9])"
    match = re.search(pattern, text, re.I)
    assert not match, f"Unexpected product name near {text[max(0, match.start()-25):match.end()+25]!r}"


def check_metadata(data):
    # The paper size reported by pdfinfo is independent of the reader model.
    info = subprocess.check_output(["pdfinfo", "-"], input=data).decode()
    assert title in info
    check_reader_names("\n".join(line for line in info.splitlines() if not line.startswith("Page size:")))
    check_reader_names(subprocess.check_output(["pdfinfo", "-meta", "-"], input=data).decode())


def check_download_labels(page):
    # Base64 sequences can contain arbitrary letter pairs. Inspect the decoded files separately.
    markup = re.sub(r'(<script [^>]*id="assets">).*?</script>', r'\1</script>', page, flags=re.S)
    markup = re.sub(r'data:[^";]+;base64,[A-Za-z0-9+/=]+', '', markup)
    payload, = re.findall(r"bytes\('([A-Za-z0-9+/=]{200000,})'\)", markup)
    assert base64.b64decode(payload, validate=True).startswith(b"\0asm")
    check_reader_names(html.unescape(markup.replace(payload, "")))
    assert f"<title>{title}</title>" in markup
    assert set(re.findall(r'download="([^"]+\.csv)"', markup)) == set(csv_readers)
    for filename, reader in csv_readers.items():
        content = (build / ("site-" + filename)).read_text()
        check_reader_names(content)
        records = list(csv.DictReader(content.splitlines()))
        assert {row["Reader"] for row in records} == {reader}, filename
    for svg in re.findall(r'data:image/svg\+xml;base64,([^"]+)', page):
        check_reader_names(base64.b64decode(svg, validate=True).decode())
    print("Reader names checked in markup, metadata, controls, illustrations and all CSV files")


def check_index(size_label):
    # Compare the published count and block size against the supplied v4 file.
    data = fonts[2].read_bytes()
    offset, size, _, start, length = struct.unpack_from("<5I", data, 116)
    index = data[offset:offset + size]
    assert index.startswith(b"HNC1") and start + length == len(data)
    sans = fonts[1].read_bytes()
    sans_index, sans_size, _, sans_payload, sans_length = struct.unpack_from("<5I", sans, 116)
    assert index == sans[sans_index:sans_index + sans_size]
    assert data[start:] == sans[sans_payload:sans_payload + sans_length]
    grid, _, components, curves = struct.unpack_from("<4I", index, 8)
    blocks = (21531 + 31) // 32
    locations = index[-(7 * blocks + 3):-4 * blocks]
    offsets = [int.from_bytes(locations[i:i+3], "little") for i in range(0, len(locations), 3)]
    largest = max(b - a for a, b in zip(offsets, offsets[1:]))
    return [size_label(n) for n in (size, length, largest)] + [f"{components:,}", f"{curves:,}", f"{grid}/1000"]


def check_paper(text, *, web=False):
    def size_label(n):
        if not web:
            return f"{n:,}"
        return f"{n / 1000:,.0f}" if n >= 10000 else f"{n / 1000:.1f}".removesuffix(".0")

    if web:
        assert not re.search(r"\d+(?:,\d{3})+ (?:bytes|B)\b", text)
        sizes = ("1,116 KB", "1,144 KB", "630 KB", "2.7 KB", "28 KB", "466 KB", "0.5 KB",
                 "120 KB index", "6.1 KB", "543 KB", "0.7 KB")
    else:
        sizes = ("1,115,756 bytes", "1,143,960 bytes", "629,974", "2,685", "28,204 bytes", "466,107",
                 "512 bytes", "119,648-byte index", "6,076 bytes", "542,550 bytes", "712 bytes")
    text = " ".join(text.split())
    check_reader_names(text)
    forbidden = (r"prototype|prior |paired |earlier (encoder|vs)|matched savings|200 KB|LVGL|RGB565|roadmap"
                 r"|budget|firmware|experimental regional|neural inference")
    assert not re.search(forbidden, text, re.I)
    assert not re.search(r"\b8\d\d(?:\.\d+)?\s*(?:ms\b|milliseconds?\b)", text)
    for claim in ("6.8–15.5% less time", "within 0.2%", "25.1% less time", "60 page turns"):
        assert claim in text, claim
    bank = edition["regional_bytes"]
    stroke_library = edition["stroke_library_bytes"]
    comparison_bank = edition["benchmark_bytes"]
    total = bank + edition["hangul_bytes"] + edition["print_bytes"]
    units = sum(fixture["absolute"])
    source = sum(fixture["source"])
    with (root / "web/measurements" / edition["distinct"]).open() as stream:
        masks = {int(r["px"]): r for r in csv.DictReader(stream)}
    assert set(masks) == set(range(8, 48))
    distinct_from = 1 + max(px for px, row in masks.items() if int(row["shared_by_different_keys"]))
    forms_from = 1 + max(px for px, row in masks.items() if int(row["shared_by_forms_of_same_key"]))
    assert all(int(masks[px]["unique_masks"]) == fixture["drawings"] for px in range(forms_from, 48))
    assert f"distinct pixel patterns at every size from {forms_from} to 47 px" in text
    for phrase in ("closer to its own source",
                   f"{fixture['drawings'] * (48 - forms_from):,} renders"):
        assert phrase in text, phrase
    assert re.search(rf"distinct masks .*?from {distinct_from} (to|through) 47 px", text)
    numbers = [size_label(v) if k.endswith("_bytes") else f"{v:,}" for k, v in edition.items() if isinstance(v, int)]
    for item in (*numbers, *sizes, *check_index(size_label), f"one {c3_reader}", f"one {s3_reader}", f"one {s31_reader}",
                 "less than 1 ms", "before the screen refreshed",
                 f"{size_label(total)}", f"{size_label(stroke_library-comparison_bank)}", f"{1-comparison_bank/stroke_library:.1%}",
                 f"Shared stroke library {size_label(stroke_library)}", f"FreeInk Han {size_label(comparison_bank)}",
                 "sharing groups of strokes", "reuses component placements",
                 "share instructions for common parts", "separate instructions for regional details",
                 f"{size_label(fixture['bitmap_bytes'])}", f"{fixture['drawings']:,}",
                 f"{fixture['keys']:,}", f"{units / source:.2%}",
                 f"{units:,}", f"{source:,}", "U+6C7D", "Noto Sans SC", "FreeInk Han", "lossy",
                 "human review", "RIDIBatang", "20,992", "U+9FE1",
                 "10,336 Han characters", "555 keys",
                 "11,172", "157 drawings", "GB2312", "JIS X 0208", "Big5 level 1",
                 f"Korean Hangul 11,172 syllables {size_label(edition['hangul_bytes'])}",
                 "72.7%", "36 sets", "504",
                 "29,035 code points", "28,515", "485", "35 entries", f"{fonts[0].stat().st_size / 1e6:.2f} MB",
                 "42,072 characters", "42,065", "783.8 ms", "21.4 ms", "32,541 masks"):
        assert item in text, item
    assert f"East Asian subtotal {size_label(total)}" in text or f"All three banks {size_label(total)}" in text
    assert "exclude code and RAM" in text or "code, RAM, shared tables and unrelated data" in text
    for batch in (fixture, fixture["other"]):
        columns = [batch[k] for k in ("source", "fitted", "absolute")]
        for px, values in zip(batch["sizes"], zip(*columns, strict=True), strict=True):
            if px in fixture["sizes"] or px == 25:
                label = f"{px} px" + (" alone" if px == 25 else "")
                check_ink(text, label, *values)
        label = "4 fitting sizes" if batch is fixture else "36 other sizes"
        check_ink(text, label, *map(sum, columns))


def check_ink(text, label, source, fitted, delta):
    net = f"{(fitted-source)/source:+.3%}".replace("-", "−")
    expected = f"{label} {delta/source:.2%} {net}"
    assert expected in text, expected


def check_turns(page, paper):
    def compare(label, changes):
        values = [f"{v:+.1f}%".replace("-", "−") if v else "0.0%" for v in changes]
        assert " ".join([label, *values]) in " ".join(paper.split()), label
        assert f"<th scope=row>{label}</th>" + "".join(f"<td>{v}</td>" for v in values) in page

    with (root / "web/measurements" / edition["timings"]).open() as stream:
        log = list(csv.DictReader(stream))
    with (build / "site-esp32-c3-han-turns.csv").open() as stream:
        header, *samples = csv.reader(stream)
    assert header == ["Language", "Run", "Page", "Font size (px)", "Black and white change (%)",
                      "Gray change (%)", "Total time change (%)", "Reader"]
    languages = {"zh-Hans": "Simplified Chinese", "ja": "Japanese", "zh-Hant": "Traditional Chinese"}
    expected = []
    for row in log:
        changes = []
        for field in ("bw_render", "gray_render", "total"):
            old, new = (int(row[prefix + field]) for prefix in ("old_", "new_"))
            changes.append(f"{100 * (new - old) / old:.6f}")
        assert float(changes[-1]) < 0
        expected.append([languages[row["language"]], row["trial"], row["page"], row["px"], *changes, c3_reader])
    assert len(samples) == 60 and sorted(samples) == sorted(expected)
    for name in languages.values():
        group = [r for r in samples if r[0] == name]
        assert len(group) == 20
        compare(name, [median(float(row[i]) for row in group) for i in (4, 5, 6)])

    with (root / "web/measurements/inkfont-c3-14pt.csv").open() as stream:
        captures = {(r["fixture"], r["condition"]): list(map(int, r["render_ms_in_log_order"].split()))
                    for r in csv.DictReader(stream)}
    with (build / "site-esp32-c3-sd-turns.csv").open() as stream:
        header, *samples = csv.reader(stream)
    assert header == ["Book", "SD font and page preparation", "Render", "Change from standard median (%)", "Reader"]
    expected = []
    for book, name in (("Libron", "Latin"), ("Hindi", "Hindi"), ("Novel", "Japanese novel"), ("Kanji", "Dense kanji")):
        base = median(captures[book, "stock"])
        outline = median(captures[book, "outline"])
        bitmap = median(captures[book, "bitmap"])
        compare(name, [100 * (outline - before) / before for before in (base, bitmap)])
        for key, label in (("stock", "Standard bitmap reader"), ("bitmap", "Bitmap with preparation"),
                           ("outline", "FreeInkType with preparation")):
            expected.extend([name, label, str(i), f"{100 * (t-base)/base:.6f}", c3_reader]
                            for i, t in enumerate(captures[book, key], 1))
    assert sorted(samples) == sorted(expected)
    print(f"All 60 Han comparisons and {len(samples)} normalized SD draws verified against device logs")


def check_shades(page, paper):
    names = {"reading_page": "Reading page", "grid_page": "Atlas page", "latin": "Latin",
             "atlas": "36 sets", "indic": "Indic", "han": "Han", "hangul": "Hangul"}
    with (root / "web/measurements/han-shared-s31-draw.csv").open() as stream:
        rows = [r for r in csv.DictReader(stream) if r["file"] == "Serif"]
    with (build / "site-esp32-s31-render.csv").open() as stream:
        header, *samples = csv.reader(stream)
    assert header == ["Sample", "Run", "Sequence", "Font size (px)", "Glyphs", "Shades", "Draw time (us)", "Reader"]
    expected = [[names[r["workload"]], r["run"], r["sequence"], r["px"], r["glyphs"],
                 r["levels"], r["render_us"], s31_reader] for r in rows]
    assert len(samples) == 280 and sorted(samples) == sorted(expected)
    for name in names.values():
        group = [row for row in samples if row[0] == name]
        values = []
        for depth in ("4", "16"):
            times = [int(row[6]) for row in group if row[5] == depth]
            assert len(times) == 20
            values.append(f"{median(times)/1000:.2f} ms")
        label = name + (" · " + group[0][4] if group[0][4] else "")
        assert " ".join([label, *values]) in " ".join(paper.split()), label
        assert f"<th scope=row>{label}</th>" + "".join(f"<td>{v}</td>" for v in values) in page
    print("All 280 ESP32-S31 Serif draws and fourteen medians verified")


def display_size(path):
    size = path.stat().st_size
    return f"{size/1e6:.2f} MB" if size >= 1_000_000 else f"{size/1e3:.0f} KB"


def check_storage(page, section):
    # The two columns compare formats for different character sets.
    with (root / "web/measurements/bitmap-flash.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    sizes = {}
    for source, count in (("builtin", 28515), ("sc", 10891)):
        group = [r for r in rows if r["source"] == source]
        assert [int(r["pt"]) for r in group] == list(range(8, 23))
        assert all(int(r["characters"]) == count for r in group)
        sizes[source] = sum(int(r["total"]) for r in group), int(group[4]["total"])
    reference = json.loads((here / "font-comparison.json").read_text())
    saving = 1 - (here / "FreeInkHan.inkfont").stat().st_size / reference["ttf"]
    assert f"FreeInk Han used {saving:.0%} less space than a TrueType subset covering the same 10,891 characters." in page
    with (root / "web/measurements/han-compact-linked.csv").open() as stream:
        linked, = (r for r in csv.DictReader(stream) if r["image"] == "default")
    data = int(linked["font_data"])
    rows = (
        ("Bitmaps, all 15 sizes", sizes["builtin"][0], sizes["sc"][0]),
        ("Bitmaps, 12 pt only", sizes["builtin"][1], sizes["sc"][1]),
        ("TrueType subset", None, reference["ttf"]),
        ("WOFF2 subset", None, reference["woff2"]),
        ("FreeInkType outlines", data, int(linked["han"])),
    )
    table = page.split('id="han-formats">')[1].split("</table>")[0]
    lines = {" ".join(line.split()) for line in section.splitlines()}
    for label, full, han in rows:
        first = f"{full/1e6:.2f} MB" if full else "—"
        second = f"{han/1e6:.2f} MB"
        assert f"{label} {first} {second}" in lines, label
        if full is not None:
            assert first in page.split('id="bitmap-study">')[1].split("</figure>")[0]
        name = "FreeInk Han" if label == "FreeInkType outlines" else label
        assert f'<th scope="row">{name}</th><td>{second}</td>' in table, name
    return 1 - data / sizes["builtin"][0]


def check_files():
    assert fixture["capture"] == edition["capture"]
    page = site.read_text()
    check_download_labels(page)
    ids = re.findall(r'\sid="([a-zA-Z0-9_-]+)"', page.split("<script")[0])
    assert len(ids) == len(set(ids)), "Duplicate HTML id"
    assert "@font-face" not in page.lower()
    assert 'id="world"' not in page and "Atlas.inkfont" not in page
    assets = json.loads(page.split('id="assets">', 1)[1].split("</script>", 1)[0])
    assert len(assets) == 4
    headers = (b"\0asm", b"INKFONT\x84", b"INKFONT\x84", b"INKFONT\x04")
    for path, payload, magic in zip([build / "site-renderer.wasm", *fonts], assets, headers, strict=True):
        data = path.read_bytes()
        assert data.startswith(magic), path
        assert base64.b64decode(payload, validate=True) == data, path
        check_reader_names(b"\n".join(re.findall(rb"[ -~]{8,}", data)).decode("ascii"), binary=path.suffix == ".inkfont")
        print(path.name, f"{len(data):,} bytes", hashlib.sha256(data).hexdigest())
    check_metadata(pdf.read_bytes())
    content = subprocess.check_output(["pdftotext", "-layout", pdf, "-"], text=True)
    pages = content.rstrip().split("\f")
    assert len(pages) == 13
    assert all(len(p) > 850 for p in pages)
    for value in ("Learning from pixels", "41,503", "542,550", "43,688", "5,576"):
        assert value in pages[-1], value
    assert "Abstract" in pages[0] and "Contents" in pages[0]
    # Each contents entry must name the page that carries its heading.
    entries = re.findall(r"(?:^| )(\d+) +(\D+?) +(\d+)(?= |$)", pages[0].split("Contents")[1].split("FreeInkType")[0], re.M)
    assert [int(n) for n, *_ in sorted(entries, key=lambda e: int(e[0]))] == list(range(1, 15)), entries
    for n, heading, at in entries:
        assert re.search(rf"(?m)^ *{n} +{re.escape(heading)}", pages[int(at) - 1]), heading
    lookup = " ".join(content.split("Example: looking up one character")[-1].split("Accuracy of the Han shapes")[0].split())
    trace = trace_han(fonts[2].read_bytes(), "骨")
    assert all(value in lookup for value in (
        "U+9AA8", f"{trace['file']:,}", f"{trace['length']}-byte", *(f"{n} bytes" for n in trace["sizes"])
    ))
    for phrase in ("When one pixel matters", "Drawing in sixteen shades", "A library in ten languages"):
        assert phrase in page, phrase
    assert not re.search(r"(?m)^\s*[()]\s*$", content)
    embedded = subprocess.check_output(["pdffonts", pdf], text=True).splitlines()[2:]
    names = {line.split()[0].split("+")[-1] for line in embedded}
    assert names == {"FreeInkSans-Regular", "FreeInkSans-Bold", "FreeInkSerif-Regular", "FreeInkSerif-Bold",
                     "FreeInkSerif-Italic"}, names
    assert all(re.search(r"\byes\s+yes\s+yes\b", line) for line in embedded)
    copied = subprocess.check_output(["pdftotext", "-f", "1", "-l", "1", pdf, "-"], text=True)
    assert "FreeInkType" in copied and "1,115,756 bytes" in copied
    check_paper(content)
    check_paper(re.sub("<[^>]*>", " ", page.split("<footer>")[0]), web=True)
    assert "The built-in font" in pages[2] and "Where the flash goes" in pages[2]
    saving = check_storage(page, pages[2])
    headline = "Fonts for embedded devices"
    front = " ".join(pages[0].split())
    assert "28,515 visible characters" in front and f"{saving:.0%} less" in front
    opening = page.split('<div class="opening"')[1].split(">", 1)[1].split("</h2>")[0]
    assert headline == " ".join(re.sub("<[^>]*>", " ", opening).split())
    intro = re.sub("<[^>]*>", "", page.split('<div class="opening"')[1].split(">", 1)[1].split('<div class="links">')[0])
    assert "outlines" in intro and "neural fonts" in intro and len(intro.split()) <= 18
    assert "28,515 visible characters" in page and "15 presets" in page
    fixed = page.split('<figure class="pixel-test"', 1)[1].split("</figure>", 1)[0]
    assert "<span>19</span>more locales" in fixed and "<span>22 KB</span>less flash overall" in fixed
    watch_table = page.split('id="watch-results"', 1)[1].split("</table>", 1)[0]
    assert "Locales added" in watch_table
    assert re.findall(r'<th scope="row">(\d+)</th>', watch_table) == ["8", "16", "19"]
    assert "43,688 glyphs" in page and "1,833 to 3,528 characters" in page
    assert f'<span class="saving">{saving:.0%}</span>' in page.split('id="bitmap-study"')[1].split("</figure>")[0]
    assert "Uncompressed 2-bit bitmaps" in front and "reader’s 15 presets" in front
    assert "FreeInk · scalable" in page
    assert "without FreeType or external RAM" in page
    assert "10,891 characters in 392 KB" in page.split('id="compression"')[1]
    assert "42,072 characters" in page.split('id="type-heading"')[1].split("</p>")[0]
    assert "60.6%" not in pages[0] and "60.6%" not in page.split('id="engine"')[0]
    assert "grayscale rendering" in " ".join(content.split())
    assert page.index('id="shades"') < page.index('id="turn-comparison"') < page.index('id="results"')
    scripts_page = content.split("Scripts in FreeInk Serif")[-1]
    assert all(row[0] in scripts_page for row in edition["readings"])
    detail = page.split('<div id="distinct">', 1)[1].split('</div>', 1)[0]
    assert re.findall(r'<img class="han-letter" [^>]*alt="(.)"', detail) == list("宣亨臼")
    labels = subprocess.check_output(["pdftotext", "-raw", pdf, "-"], text=True)
    assert all(name in " ".join(labels.split()) for name, _, _ in scripts)
    assert "U+9AA8" in content
    assert "17 px enlarged" not in page and "enlarged 17 px" not in content
    assert 'id="regional-proof"' not in page
    subprocess.run(["node", here / "proof.mjs", build / "site-renderer.wasm", "--all-masks",
                    here / "coverage.json", fonts[2]], check=True)
    check_turns(page, content)
    check_shades(page, content)
    for path in fonts:
        count = f"{len(coverage[path.name]):,}"
        size = f"{path.stat().st_size:,}"
        assert f"{path.name} {count} {size}" in " ".join(content.split()), path.name
        row = page.split(f'download="{path.name}"', 1)[1].split("</div>", 1)[0]
        assert f'<small>{count} characters</small><small>{display_size(path)}</small>' in row, path.name
    print(f"{len(pages)}-page research paper, embedded FreeInk faces, text extraction and edition payloads verified")


def check_proof(tab):
    # Read the actual embedded illustration back at one output pixel per mask sample.
    def read_mask(image, width, height):
        pixels = image.evaluate("""async (img, [w,h]) => {
          await img.decode();
          const canvas = document.createElement('canvas');
          canvas.width = w; canvas.height = h;
          const ctx = canvas.getContext('2d');
          ctx.fillStyle = 'white'; ctx.fillRect(0, 0, w, h);
          ctx.drawImage(img, 0, 0, w, h);
          return [...ctx.getImageData(0, 0, w, h).data.filter((_, i) => i % 4 === 0)];
        }""", [width, height])
        return bytes(pixels)

    assert tab.locator(".proof-row").count() == 2
    detail = []
    for i, key in enumerate(("source", "fitted")):
        row = tab.locator(".proof-row").nth(i)
        assert row.locator(".proof-text").get_attribute("alt") == " / ".join(fixture["lines"])
        for selector, lines in ((".proof-text", fixture["lines"]), (".proof-detail", ["汽"])):
            px = fixture["px"]
            width = len(lines[0]) * px
            expected = bytearray()
            for line in lines:
                if expected:
                    expected.extend([255] * (width * 12))
                masks = [base64.b64decode(fixture["glyphs"][ch][key]) for ch in line]
                for y in range(px):
                    for mask in masks:
                        for x in range(px):
                            j = y * (px + 1) + x
                            expected.append(255 - ((mask[j // 4] >> (6 - 2 * (j % 4))) & 3) * 85)
            actual = read_mask(row.locator(selector), width, len(expected) // width)
            assert actual == expected, (key, selector)
            if selector == ".proof-detail":
                detail.append([(255 - value) // 85 for value in actual])
    source, fitted = detail
    absolute = sum(abs(a - b) for a, b in zip(source, fitted, strict=True))
    caption = tab.locator("#han-proof figcaption").text_content()
    for item in (str(sum(source)), str(sum(fitted)), str(absolute), f"{absolute / sum(source):.2%}"):
        assert item in caption
    print("Both Chinese lines and the Methods detail match their 2-bit masks")


def check_readings(tab):
    examples = tab.locator("#readings button")
    assert examples.count() == 10
    for button, (name, lang, word, region) in zip(examples.all(), edition["readings"], strict=True):
        text = button.locator("b").get_attribute("aria-label")
        assert text == word and button.locator("b").get_attribute("lang") == lang
        assert button.locator("span").first.inner_text() == name and int(button.get_attribute("data-region")) == region
        button.click()
        assert tab.input_value("#query") == text and tab.input_value("#face") == "0"
        assert tab.inner_text("#drawing-source") == fonts[0].name
        assert tab.evaluate("[...$('sheet').children].map(b=>b.dataset.ch).join('')") == text.replace(" ", "")
        assert button.evaluate("""button => {
          const lines = [...button.querySelectorAll('svg')];
          const preview = [...$('line').querySelectorAll('svg')];
          const text = [...button.querySelector('b').getAttribute('aria-label').replaceAll(' ', '')];
          return lines.length === text.length && lines.every((c, i) => {
            const expected = glyph(0, 0, text[i], 160, Number(button.dataset.region));
            return c.innerHTML === graphic(expected).innerHTML && c.innerHTML === preview[i].innerHTML;
          });
        }""")
    tab.fill("#query", "안녕하세요")
    # A Han-sized bitmap cut off the bottom of 안녕 before CSS scaling.
    assert tab.evaluate("""() => {
      const letters = [...document.querySelectorAll('#line svg')];
      return letters.length === 5 && letters.every((svg,i) => {
        const bounds = svg.getBBox();
        const bottom = bounds.y + bounds.height;
        return bottom < svg.viewBox.baseVal.height && (i === 4 || bottom > 167);
      });
    }""")
    tab.click("#clear")
    print("Ten live lines verified against FreeInk Serif and the specimen preview")


def parity(tab, directory):
    exe = directory / "reference"
    subprocess.run([
        "c++", "-std=c++17", "-O2", "-I" + str(sdk / "libs/font/FreeInkNoto/include/noto"),
        "-I" + str(sdk / "libs/font/FreeInkNoto/include"),
        "-I" + str(sdk / "libs/font/FreeInkType/include"), here / "native.cpp", "-o", exe,
    ], check=True)
    assert len(scripts) == 36 and len(atlas) == len(set(atlas)) == 504
    assert tab.evaluate("JSON.parse($('samples').textContent)") == scripts
    codes = " ".join(str(ord(ch)) for ch in atlas).encode()
    native = subprocess.check_output([exe, *fonts], input=codes)
    digest = tab.evaluate("""async () => {
      const out = [];
      function emit(face, style, cp, px, metrics) {
        const ptr = sdk.draw(face, style, sdk.glyph(face, style, cp), px);
        if (!ptr) throw Error('Missing ' + cp);
        const [, , w, h] = new Int32Array(sdk.memory.buffer, sdk.metrics(), 5);
        const mask = new Uint8Array(sdk.memory.buffer, ptr, Math.ceil(w * h / 4));
        if (metrics) out.push(...new Uint8Array(sdk.memory.buffer, sdk.metrics(), 20));
        else if (!mask.some(Boolean)) throw Error('Empty ' + cp);
        out.push(...mask);
      }
      for (let f = 0; f < 2; f++) for (let s = 0; s < 4; s++)
        for (const px of [12, 29, 64, 160]) for (let cp = 32; cp <= 126; cp++) emit(f, s, cp, px, true);
      for (const [, , text] of JSON.parse($('samples').textContent))
        for (const ch of text) emit(0, 0, ch.codePointAt(0), 160, false);
      return [...new Uint8Array(await crypto.subtle.digest('SHA-256', new Uint8Array(out)))];
    }""")
    assert hashlib.sha256(native).digest() == bytes(digest)
    print("Native parity for 3,040 masks with metrics and 504 atlas masks", bytes(digest).hex())


def check_sheet(tab):
    assert tab.input_value("#face") == "0" and tab.input_value("#jump") == "sample"
    sample = tab.evaluate("[...$('sheet').children].map(b => b.dataset.ch)")
    assert len(set(sample)) == len(sample) == 48 and "".join(sample[:36]) == "".join(edition["spreads"])
    assert tab.locator("#sheet svg").count() == 48 and tab.is_disabled("#earlier")
    tab.click("#later")
    assert tab.inner_text("#selected-code") == f"U+{coverage[fonts[0].name][0]:04X}"
    tab.select_option("#jump", value="sample")
    assert tab.evaluate("[...$('sheet').children].map(b => b.dataset.ch)") == sample
    for i, path in enumerate(fonts):
        tab.select_option("#face", str(i))
        points = coverage[path.name]
        assert tab.evaluate("f => repertoire(f).map(ch => ch.codePointAt(0))", i) == points
        assert tab.evaluate("""face => repertoire(face).every(ch => {
          const id = sdk.glyph(face, 0, ch.codePointAt(0));
          const ptr = sdk.pathFor(face, 0, id, -1);
          return ptr && new Int16Array(sdk.memory.buffer, ptr, 2)[1] > 0;
        })""", i), path.name
        assert f"{len(points):,}" in tab.inner_text("#coverage")
        assert tab.locator("#examples button svg").count() == 6
        tab.evaluate("""() => {
          const face = Number($('face').value);
          for (const b of $('examples').children) {
            b.click();
            const ch = b.dataset.ch, g = sdk.glyph(face, 0, ch.codePointAt(0));
            const regional = sdk.hasRegions(face, g);
            if ($('drawing-source').textContent !== files[face].download) throw Error('Wrong source');
            if (g < 0 || $('selected-code').textContent !== code(ch)) throw Error(ch);
            const proofs = [...$('drawings').querySelectorAll('svg')];
            if (proofs.length !== (regional ? 3 : 1)) throw Error('Missing proof for ' + ch);
            if (face === 2 && ((g >>> 16) !== 1 || new Set(proofs.map(c => c.innerHTML)).size !== 3))
              throw Error('Regional drawings coincide for ' + ch);
            proofs.forEach((svg, r) => {
              const m = glyph(face, 0, ch, 360, regional ? r : null);
              if (!m.shape || svg.innerHTML !== graphic(m).innerHTML) throw Error('Wrong outline');
              // Check browser-filled contours against the independent SDK raster.
              const ptr = regional ? sdk.drawRegion(face, 0, g, 360, r) : sdk.draw(face, 0, g, 360);
              const {w,h} = m;
              const packed = new Uint8Array(sdk.memory.buffer, ptr, Math.ceil(w * h / 4));
              const canvas = document.createElement('canvas');
              canvas.width = w;
              canvas.height = h;
              const ctx = canvas.getContext('2d');
              ctx.translate(-m.left, m.top);
              ctx.scale(360/m.shape.em,360/m.shape.em);
              ctx.fill(new Path2D(svg.firstChild.getAttribute('d')));
              const ink = ctx.getImageData(0, 0, w, h).data;
              let diff = 0, total = 0;
              for (let j = 0; j < w * h; j++) {
                const alpha = ((packed[j>>2] >> (6-2*(j%4))) & 3)*85;
                diff += Math.abs(ink[4*j+3] - alpha);
                total += alpha;
              }
              if (!total || diff / total > .05) throw Error('Outline mismatch ' + ch + ' ' + diff/total);
            });
          }
        }""")
        tab.select_option("#jump", label="First page")
        assert tab.is_disabled("#earlier")
        assert tab.locator("#sheet button").count() == 48
        tab.click("#later")
        assert tab.inner_text("#drawing-source") == path.name
        assert tab.inner_text("#selected-code") == f"U+{points[48]:04X}"
        tab.locator("#sheet [aria-pressed=true]").press("ArrowLeft")
        assert tab.inner_text("#selected-code") == f"U+{points[47]:04X}"
        tab.select_option("#jump", label="Last page")
        assert tab.is_disabled("#later")
        assert tab.inner_text("#selected-code") == f"U+{points[-1]:04X}"
        tab.click("#earlier")
        assert tab.is_enabled("#later")
    query = tab.locator("#query")
    query.fill("A")
    assert "0 of 1" in tab.inner_text("#found")
    tab.select_option("#face", "0")
    assert tab.inner_text("#selected-code") == "U+0041"
    for text, value in [("U+9aa8", "U+9AA8"), ("0X0041", "U+0041"), ("한", "U+D55C"), ("𐐀", "U+10400")]:
        query.fill(text)
        assert tab.inner_text("#selected-code") == value
        assert tab.inner_text("#drawing-source") == fonts[0].name
        assert tab.locator("#drawings svg").count() in (1, 3)
    for text in ("U+4E00","U+9FE1","U+9FFF","U+3105","U+AC00","U+D7A3","球"):
        query.fill(text)
        assert tab.inner_text("#drawing-source") == "FreeInkSerif.inkfont"
        assert tab.locator("#drawings svg").count() > 0
        if text in ("U+AC00","U+D7A3"):
            assert tab.locator("#drawings svg").count() == 1
    extras = "嘅佢咗喺祂㗎𠵱𨋢㖞𠺘㨃𥄫⑴⒇㈠㈩"
    query.fill(extras)
    assert tab.locator("#sheet svg").count() == tab.locator("#line svg").count() == len(extras)
    for script in ("Devanagari","Bengali","Gurmukhi","Gujarati","Odia","Tamil","Telugu",
                   "Kannada","Malayalam","Sinhala","Bopomofo","Han","Hangul"):
        tab.select_option("#jump",label=script)
        assert tab.locator("#sheet svg").count() == 48
    query.fill("AÅ骨한𐐀A")
    assert tab.locator("#sheet svg").count() == tab.locator("#line svg").count() == 6
    tab.locator("#sheet button").nth(2).click()
    assert tab.inner_text("#selected-code") == "U+9AA8"
    query.fill("A" * 60)
    assert tab.locator("#sheet svg").count() == 48
    for text in ["U+E000", "U+0020", "U+10FFFF", "U+D800", "U+110000", "U+QQQ"]:
        query.fill(text)
        assert not tab.locator("#sheet svg, #drawings svg").count(), text
    tab.click("#clear")
    assert query.input_value() == "" and tab.locator("#sheet svg").count() == 48
    tab.click("#regional-example")
    assert tab.input_value("#face") == "2" and tab.inner_text("#selected-code") == "U+9AA8"
    assert tab.inner_text("#forms") == "Three distinct drawings"
    print("Coverage, 48 mixed samples, 18 file-specific proofs, search and paging passed")


def check_atlas(tab):
    tab.locator("#sets button").last.click()
    assert tab.inner_text("#code") == f"U+{ord(atlas[-1]):04X}"
    tab.keyboard.press("Escape")
    tab.locator("#sets button").first.press("ArrowRight")
    tab.keyboard.press("Enter")
    assert tab.inner_text("#code") == f"U+{ord(atlas[1]):04X}"
    tab.evaluate("""() => {
      for (let i = 0; i < 36; i++) {
        if ($('detail').scrollWidth > $('detail').clientWidth) throw Error('Dialog overflow');
        for (const b of $('choices').children) {
          b.click();
          if ($('code').textContent !== code(b.dataset.ch)) throw Error('Wrong glyph');
          if (!$('focus-glyph').querySelector('svg path')?.getTotalLength()) throw Error('Empty glyph');
        }
        $('forward').click();
      }
    }""")
    tab.click("#locate")
    assert tab.is_hidden("#detail") and tab.inner_text("#selected-code") == "U+0041"


def download(tab, selector, path):
    with tab.expect_download() as result:
        tab.locator(selector).click()
    saved = result.value
    assert saved.suggested_filename == path.name
    assert saved.path().read_bytes() == path.read_bytes(), path


def check_family_downloads(tab):
    rows = tab.locator(".family-row")
    assert rows.count() == 3
    for row in rows.all():
        name = row.locator("h4").inner_text()
        folder = here / "families" / name
        font = folder / (name + ".inkpack")
        link = row.locator("a[download]")
        with tab.expect_download() as result:
            link.click()
        saved = result.value
        assert saved.suggested_filename == name + ".zip"
        archive = saved.path()
        with ZipFile(archive) as bundle:
            assert sorted(bundle.namelist()) == [f"{name}/{font.name}", f"{name}/LICENSE.txt"]
            assert bundle.read(f"{name}/{font.name}") == font.read_bytes()
            assert bundle.read(f"{name}/LICENSE.txt") == (folder / "LICENSE.txt").read_bytes()
        start = int(link.get_attribute("data-start"))
        size = int(link.get_attribute("data-size"))
        assert archive.read_bytes()[start:start + size] == font.read_bytes()
        assert row.locator("small").inner_text() == f"{font.name} · {size / 1000:.0f} KB"
    print("Three installable ZIPs match preview data, card folder names, font files and notices")


def check_downloads(tab):
    for path in fonts:
        link = f'[download="{path.name}"]'
        assert tab.get_attribute(link, "href").startswith("blob:")
        download(tab, link, path)
    download(tab, "#license", here / "Edition-LICENSE.txt")
    tab.click("#read-credits")
    assert tab.is_visible("#notices")
    tab.click("#credits summary")
    for selector, reader in csv_readers.items():
        link = tab.locator(f'[download="{selector}"]')
        chip = next(word for word in reader.split() if word.startswith("ESP32-"))
        assert chip in link.inner_text() and chip in link.get_attribute("aria-label")
        assert chip in link.locator("xpath=../preceding-sibling::div[@role='region'][1]").inner_text()
        with tab.expect_download() as result:
            link.click()
        assert result.value.suggested_filename == selector
        assert result.value.path().read_bytes() == (build / ("site-" + selector)).read_bytes()
    download(tab, "#print", pdf)
    print("Three Blob fonts, licenses, four CSV files and authored PDF match disk byte for byte")


def rendered_fonts(tab, selector):
    session = tab.context.new_cdp_session(tab)
    try:
        session.send("DOM.enable")
        session.send("CSS.enable")
        root = session.send("DOM.getDocument")["root"]["nodeId"]
        node = session.send("DOM.querySelector", {"nodeId": root, "selector": selector})["nodeId"]
        fonts = session.send("CSS.getPlatformFontsForNode", {"nodeId": node})["fonts"]
        return {f["postScriptName"] for f in fonts if f["isCustomFont"] and f["glyphCount"]}
    finally:
        session.detach()


def layout(tab, width, height, screenshots):
    tab.set_viewport_size({"width": width, "height": height})
    tab.wait_for_timeout(280)
    assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
    assert tab.evaluate("[...document.querySelectorAll('.scroll')].every(s => s.scrollWidth <= s.clientWidth)"), width
    assert tab.locator("#sets svg:visible").count() == 504
    assert tab.locator("#sampler svg:visible").count() == 36
    navigation = ["Downloads", "Converter", "Web", "Research"]
    assert tab.locator("nav a:visible").all_text_contents() == navigation
    assert not tab.locator("aside button").count()
    assert tab.locator("#title").bounding_box()["width"] > 200
    assert tab.locator(".opening h2").evaluate(
        "el => Math.round(el.offsetHeight / parseFloat(getComputedStyle(el).lineHeight))"
    ) == 2, width
    intro = tab.inner_text(".opening p:first-of-type")
    tab.click("#eli5")
    assert not tab.locator("dialog[open]").count()
    assert tab.inner_text("#eli5") == "Full details"
    assert tab.inner_text(".opening p:first-of-type") != intro
    assert "building blocks" in tab.inner_text("#engine")
    assert tab.is_hidden("#workspace") and tab.is_visible("#specimen")
    assert tab.locator("footer [data-eli5]").get_attribute("aria-pressed") == "true"
    tab.click("#eli5")
    assert tab.inner_text(".opening p:first-of-type") == intro and tab.is_visible("#workspace")
    assert tab.evaluate("document.activeElement.id") == "eli5"
    tab.locator(".references summary").click()
    assert tab.locator(".references .scroll").evaluate("s => s.scrollWidth <= s.clientWidth"), width
    tab.locator(".references summary").click()
    assert not tab.evaluate("$('fit').open")
    assert tab.is_hidden("#han-proof")
    tab.locator(".technical summary").scroll_into_view_if_needed()
    tab.locator(".technical summary").press("Enter")
    tab.locator(".technical p").first.scroll_into_view_if_needed()
    assert rendered_fonts(tab, ".technical p") == {"FreeInkSerif-Regular"}
    assert tab.locator(".technical p").last.is_visible()
    tab.locator("#fit summary").press("Enter")
    tab.wait_for_selector("#han-proof")
    assert tab.locator(".proof-text").evaluate_all(
        "imgs => imgs.every(img => img.clientWidth === 174 && img.clientHeight === 70)")
    assert tab.evaluate("[...document.querySelectorAll('.scroll, #readings b')].every(s => s.scrollWidth <= s.clientWidth)"), width
    sections = ["top", "type", "files", "atlas", "engine", "specimen", "storage", "compression",
                "bench", "turn-comparison", "chapters", "gray", "results", "shades", "fit", "ink-change", "edition"]
    for section in sections:
        tab.eval_on_selector("#" + section, "el => el.scrollIntoView()")
        tab.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
        if screenshots:
            tab.screenshot(path=build / "site-qa" / f"{section}-{width}.png", scale="css")
    tab.locator("#fit summary").click()
    tab.locator(".technical summary").click()
    tab.wait_for_selector("#han-proof", state="hidden")
    tab.eval_on_selector("#methods", "el => el.scrollIntoView()")
    assert rendered_fonts(tab, "#edition .lead") == {"FreeInkSerif-Regular"}
    tab.locator('aside a.active[href="#methods"]').wait_for(state="attached")
    if screenshots:
        tab.screenshot(path=build / "site-qa" / f"methods-{width}.png", scale="css")
    print(f"Offline layout {width} × {height} passed")


def controls(tab):
    assert tab.evaluate("$('title').querySelectorAll('path').length === 11 && $('title').getBBox().width > 1800")
    assert tab.evaluate("spreads") == edition["spreads"]
    assert tab.locator("#spread button:visible").count() == 9
    for i, letters in enumerate(edition["spreads"]):
        assert tab.inner_text("#position") == f"{i + 1:02d} / 04"
        tab.evaluate("""letters => {
          [...letters].forEach((ch, index) => {
            const tile = $('spread').children[index];
            const name = JSON.parse($('samples').textContent).find(row => row[2].includes(ch))[0];
            if (tile.querySelector('svg').innerHTML !== atlasGlyph(ch, 300).innerHTML)
              throw Error('Wrong opening sample for ' + ch);
            tile.click();
            if (!$('detail').open || $('script-name').textContent !== name || $('code').textContent !== code(ch))
              throw Error('Wrong character or set for ' + ch);
            $('close').click();
          });
        }""", letters)
        tab.click("#next")
    assert tab.inner_text("#position") == "01 / 04"
    tab.click("#prev")
    assert tab.inner_text("#position") == "04 / 04"
    tab.locator("#spread button").first.press("Enter")
    tab.click("#locate")
    assert tab.inner_text("#selected-code") == f"U+{ord(edition['spreads'][-1][0]):04X}"
    assert tab.inner_text("#drawing-source") == fonts[0].name
    tab.click("#next")
    assert tab.locator("#letter").get_attribute("aria-label") == "Library"
    for i, path in enumerate(fonts[:2]):
        if i:
            tab.click("#family")
        assert tab.inner_text("#filename") == path.name
        tab.evaluate("""face => {
          for (const b of $('letters').children) {
            const {ch, word, lang} = b.dataset;
            b.click();
            const canvas = $('letter');
            if (!$('word-view').querySelector('path') || !canvas.hidden || canvas.lang !== lang || canvas.getAttribute('aria-label') !== word ||
                !$('status').textContent.startsWith(b.textContent)) throw Error('Wrong word');
            $('pixels').click();
            if (canvas.getAttribute('aria-label') !== ch ||
                !$('status').textContent.startsWith(code(ch))) throw Error('Wrong letter');
            const drawings = new Set();
            for (let style = 0; style < 4; style++) {
              $('weight').selectedIndex = style;
              $('weight').dispatchEvent(new Event('change'));
              const g = glyph(face, style, ch, Number($('size').value));
              if (!g || !$('status').textContent.includes(g.w + ' × ' + g.h)) throw Error('Style ' + style);
              drawings.add($('letter').toDataURL());
            }
            if (drawings.size !== 4) throw Error('Repeated styles for ' + ch);
            $('pixels').click();
          }
        }""", i)
    tab.locator("#letters button").nth(1).click()
    assert tab.locator("#letter").get_attribute("aria-label") == "Biblioteca"
    tab.locator("#size").press("End")
    assert tab.inner_text("#size + output") == "64 px"
    assert tab.inner_text("#packed-shades") == "5.4"
    assert tab.inner_text("#packed-total") == tab.inner_text("#amount") == "10"
    assert tab.inner_text("#method") == "Packed shades with transfer strip"
    tab.locator("#density").fill("217000")
    assert tab.inner_text("#packed-total") == tab.inner_text("#amount") == "48"
    tab.locator("#density").press("End")
    assert tab.inner_text("#packed-total") == "81.4"
    assert tab.inner_text("#amount") == "48"
    assert tab.inner_text("#method") == "Full plane"
    switches = tab.locator("#skip-mode, #footer-mode")
    assert switches.all_text_contents() == ["Use your system font"] * 2
    tab.click("#footer-mode")
    assert switches.all_text_contents() == ["Use FreeInkType"] * 2
    assert tab.is_hidden(".type-note")
    assert not rendered_fonts(tab, "#engine p.lead")
    assert not tab.locator("#spread svg:visible").count() and tab.is_hidden("#title")
    assert tab.locator("#spread span:visible").count() == 9
    tab.click("#footer-mode")
    assert switches.all_text_contents() == ["Use your system font"] * 2
    assert tab.is_visible(".type-note")
    assert rendered_fonts(tab, "#engine p.lead") == {"FreeInkSerif-Regular"}
    tab.emulate_media(forced_colors="active")
    tab.wait_for_selector("#title", state="hidden")
    assert not rendered_fonts(tab, "#engine p.lead")
    tab.emulate_media(forced_colors="none")
    tab.wait_for_selector("#title")


def check_neural(tab):
    canvas = tab.locator("#neural-preview[data-family]")
    canvas.wait_for()
    assert tab.locator("#neural-family option:checked").inner_text() == "Merriweather"
    assert canvas.get_attribute("data-family") == "7"
    assert "FreeInkType" in canvas.get_attribute("aria-label")
    assert canvas.evaluate("c => c.width >= 2 * c.clientWidth")
    for smooth in (True, False):
        tab.set_checked("#neural-smooth", smooth)
        for flags in (0, 1, 3, 2):
            tab.set_checked("#neural-bold", bool(flags & 1))
            tab.set_checked("#neural-italic", bool(flags & 2))
            samples = set()
            for family in range(10):
                tab.select_option("#neural-family", str(family))
                assert canvas.get_attribute("data-family") == str(family)
                assert canvas.get_attribute("data-flags") == str(flags)
                samples.add(canvas.evaluate("c => c.toDataURL()"))
            assert len(samples) == 10
    tab.select_option("#neural-family", "7")
    tab.uncheck("#neural-italic")
    tab.uncheck("#neural-smooth")
    assert canvas.evaluate("c => c.width === 400 && c.height === 90")
    levels = canvas.evaluate("""c => [...new Set(c.getContext('2d').getImageData(0,0,400,90).data
                              .filter((_, i) => i % 4 === 3))]""")
    assert sorted(levels) == [0, 85, 170, 255]
    tab.check("#neural-smooth")
    print("Checked ten distinct families in all four styles and native two-bit coverage")
    assert tab.locator(".file-choice a").evaluate_all("links => links.map(a => a.hash)") == [
        "#build-the-library", "#outlines", "#families"
    ]
    tab.click("#font-cost summary")
    costs = json.loads((here / "measurements/family-sizes.json").read_text())
    for selection in range(8):
        neural, outlines = 542550, 0
        for i, (name, sizes) in enumerate(costs.items()):
            include = bool(selection & (1 << i))
            tab.set_checked(f'#font-cost input[aria-label="{name}"]', include)
            if include:
                neural += (here / "families" / name / f"{name}.inkpack").stat().st_size
                outlines += sizes["outline_bytes"]
        totals = tab.locator("#font-cost tfoot td").all_inner_texts()
        assert totals == [f"{value / 1000:,.0f} KB" for value in (neural, outlines)], totals
    tab.click("#font-cost summary")
    previews = tab.locator(".family-row canvas:visible")
    assert previews.count() == 3
    for smooth in (False, True):
        tab.set_checked("#family-smooth", smooth)
        images = set()
        for flags in (1, 3, 2, 0):
            tab.select_option("#family-style", str(flags))
            for sample in previews.all():
                assert "FreeInkType" in sample.get_attribute("aria-label")
                assert sample.evaluate("c => c.width") == (1170 if smooth else 390)
                images.add(sample.evaluate("c => c.toDataURL()"))
        assert len(images) == 12
    print("All twelve downloadable styles draw distinct samples in both display modes")


def check_print(tab, screenshots):
    printed = tab.pdf(format="A4", print_background=True)
    check_metadata(printed)
    if screenshots:
        (build / "site-qa/browser-print.pdf").write_bytes(printed)
    content = subprocess.check_output(["pdftotext", "-layout", "-", "-"], input=printed).decode()
    check_paper(content, web=True)
    pages = content.rstrip().split("\f")
    assert len(pages) == 12 and all(len(p) > 850 for p in pages[1:])
    assert "Fonts for embedded devices" in " ".join(pages[0].split())
    assert "22 KB" in pages[1] and "less flash overall" in pages[1] and "543 KB" in pages[1]
    for path in fonts:
        row = f"{path.name} {len(coverage[path.name]):,} characters {display_size(path)}"
        assert row in " ".join(pages[1].split()), row
    assert "Drawing in sixteen shades" in pages[4] and "A check against bitmaps" in pages[5]
    assert "When one pixel matters" in pages[8]
    assert "How the component fit works" in pages[9] and "Opening the file twice" in pages[9]
    assert "Noto Sans SC" in pages[10] and "FreeInk Han" in pages[10]
    assert "A library in ten languages" in pages[11]
    tab.locator("#fit:not([open])").wait_for(state="attached")
    assert not tab.locator(".technical").evaluate("el => el.open")


def run(screenshots):
    check_files()
    errors = []
    with TemporaryDirectory(dir=build, prefix="site-check-") as directory, sync_playwright() as pw:
        browser = pw.chromium.launch(downloads_path=directory)

        def open_offline(**options):
            tab = browser.new_page(**options)
            tab.context.set_offline(True)
            tab.on("pageerror", lambda error: errors.append(str(error)))
            tab.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            tab.on("request", lambda r: errors.append(r.url[:120]) if r.url.startswith("http") else None)
            tab.set_default_timeout(8000)
            tab.goto(site.as_uri())
            return tab

        # Simulate lower pixel density without changing the available CSS width.
        heights = []
        for density in (0.75, 0.9, 1, 2):
            sample = open_offline(viewport={"width": 1360, "height": 900}, device_scale_factor=density)
            sample.wait_for_selector(".running #title")
            body = sample.locator("#engine p").nth(1)
            body.scroll_into_view_if_needed()
            assert not body.locator("canvas").count()
            assert rendered_fonts(sample, "#engine p.lead") == {"FreeInkSerif-Regular"}
            assert rendered_fonts(sample, ".opening p:first-of-type") == {"FreeInkSans-Regular"}
            assert rendered_fonts(sample, ".brand") == {"FreeInkSans-Bold"}
            heights.append(body.evaluate("el => el.offsetHeight"))
            sample.close()
        assert len(set(heights)) == 1, heights
        print("Native Serif, Sans, bold and line wrapping passed at four pixel densities")

        tab = open_offline(viewport={"width": 1360, "height": 900})
        tab.wait_for_selector(".running #letters button")
        assert tab.title() == title
        check_reader_names(tab.inner_text("body"))
        tree = tab.context.new_cdp_session(tab).send("Accessibility.getFullAXTree")
        for node in tree["nodes"]:
            for key in ("name", "description"):
                check_reader_names(node.get(key, {}).get("value", ""))
        assert tab.evaluate("document.fonts.size") == 4
        parity(tab, Path(directory))
        check_proof(tab)
        for width in (1360, 1024, 768, 1680):
            layout(tab, width, 960, screenshots)
        check_neural(tab)
        check_print(tab, screenshots)
        check_sheet(tab)
        check_readings(tab)
        check_atlas(tab)
        check_downloads(tab)
        controls(tab)
        tab.close()
        phone = open_offline(is_mobile=True, has_touch=True, device_scale_factor=3, viewport={"width": 390, "height": 844})
        phone.wait_for_selector(".running #sheet svg")
        for width, height in [(390, 844), (320, 640)]:
            layout(phone, width, height, screenshots)
        phone.locator("#spread button").nth(1).tap()
        assert phone.inner_text("#code") == "U+0905"
        phone.locator("#close").tap()
        phone.locator("#regional-example").tap()
        phone.locator("#examples button").last.tap()
        assert phone.inner_text("#forms") == "Three distinct drawings"
        check_readings(phone)
        check_atlas(phone)
        phone.close()
        static = open_offline(java_script_enabled=False, viewport={"width": 320, "height": 640})
        assert static.is_visible("#fallback") and static.is_visible("#unavailable")
        check_family_downloads(static)
        assert static.is_hidden("#type") and static.locator("table").count() == 11
        assert static.is_visible("#workspace") and static.inner_text("#packed-total") == "10"
        assert static.is_visible("#han-formats") and static.inner_text("#han-formats tfoot td") == "0.39 MB"
        assert static.locator("#shades tbody tr:visible").count() == 7
        static.click("#fit summary")
        assert static.locator("#han-proof img:visible").count() == 4
        assert static.evaluate("document.documentElement.scrollWidth <= innerWidth")
        download(static, "#print", pdf)
        assert not errors, errors
        browser.close()
    print("Atlas, touch, controls, forced colors, printing and JavaScript-free PDF passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", action="store_true", help="Save the layout review under build/site-qa")
    run(parser.parse_args().screenshots)

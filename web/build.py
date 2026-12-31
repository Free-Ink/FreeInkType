# /// script
# dependencies = ["typst==0.15.2", "fonttools==4.69.1"]
# ///
"""Assemble the offline reading edition. Run from any directory."""
import base64
import csv
import hashlib
import html
import io
import json
import os
from pathlib import Path
import statistics
import struct
import subprocess

import typst
from font_metadata import metadata
import paper_assets
import neural
from sdk_stamp import header_digest

here = Path(__file__).resolve().parent
root = here.parent
build = root / "build"
edition = json.loads((here / "edition.json").read_text())
fixture = json.loads((here / "han-proof.json").read_text())
if fixture["capture"] != edition["capture"]:
    raise ValueError("The Han reference masks do not match this edition.")
sdk = Path(os.environ.get("FREEINK_SDK", root.parent / "freeink-sdk")).resolve()
if header_digest(sdk) != edition["sdk_headers"]:
    raise SystemExit("SDK headers do not match this edition. Check the font files and run web/sdk_stamp.py.")

# File order is the renderer ABI. Do not reconstruct payloads from an older edition.
files = [here / f"FreeInk{name}.inkfont" for name in ("Serif", "Sans", "Han")]
fonts = [path.read_bytes() for path in files]
for path, data, marker in zip(files, fonts, (0x84, 0x84, 4), strict=True):
    if data[:8] != b"INKFONT" + bytes([marker]):
        raise ValueError(f"{path.name} does not match the edition's v4 record layout")
notices = (here / "Edition-LICENSE.txt").read_text(encoding="utf-8")
if not notices.strip():
    raise ValueError("The edition must include its licenses.")

scripts = [line.split("\t") for line in (here / "scripts.tsv").read_text().splitlines()]
assert len(scripts) == 36 and all(len(chars) == 14 for _, _, chars in scripts)
assert len(set("".join(row[2] for row in scripts))) == 504
spreads = edition["spreads"]
readings = edition["readings"]
opening = set("".join(spreads))
assert len(spreads) == 4 and all(len(s) == 9 for s in spreads)
assert all(len(opening.intersection(chars)) == 1 for _, _, chars in scripts)
assert len(set(lang for _, lang, _, _ in readings)) == len(readings) == 10

wasm = build / "site-renderer.wasm"
build.mkdir(exist_ok=True)
subprocess.run([
    "zig", "c++", "-target", "wasm32-wasi", "-mexec-model=reactor", "-std=c++17",
    "-Os", "-fno-exceptions", "-fno-rtti",
    "-I" + str(sdk / "libs/font/FreeInkNoto/include/noto"),
    "-I" + str(sdk / "libs/font/FreeInkNoto/include"),
    "-I" + str(sdk / "libs/font/FreeInkType/include"),
    here / "specimen.cpp", "-o", wasm,
], check=True)


def encoded(data):
    return base64.b64encode(data).decode("ascii")


def regional_index(data):
    # V4 HNC1. The directory ends with one 32-bit presence mask per block,
    # preceded by packed 24-bit offsets into the drawing payload.
    offset, size, _, payload, length = struct.unpack_from("<5I", data, 116)
    tag, n, grid, _, parts, curves = struct.unpack_from("<4s5I", data, offset)
    assert tag == b"HNC1" and n == size and payload + length == len(data)
    blocks = (21531 + 31) // 32
    start = offset + size - (3 * (blocks + 1) + 4 * blocks)
    offsets = [int.from_bytes(data[i:i+3], "little") for i in range(start, start + 3 * (blocks + 1), 3)]
    assert offsets[0] == 0 and offsets[-1] == length - 4
    return {
        "index_bytes": size, "payload_bytes": length,
        "block_bytes": max(b - a for a, b in zip(offsets, offsets[1:])),
        "components": parts, "curves": curves, "grid": grid,
    }


def rows(name):
    with (root / "web/measurements" / name).open() as f:
        return list(csv.reader(f))[1:]


turns = rows("inkfont-c3-14pt.csv")
opens = rows("inkfont-s3-open.csv")
labels = {"Libron": "Latin", "Hindi": "Hindi", "Novel": "Japanese novel", "Kanji": "Dense kanji"}
c3_reader = "160 MHz ESP32-C3 e-reader without PSRAM"
s3_reader = "ESP32-S3 e-reader with 8 MB PSRAM"
s31_reader = "320 MHz ESP32-S31 e-reader with 16 MB PSRAM"


def download(name, reader, header, records):
    stream = io.StringIO()
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow([*header, "Reader"])
    writer.writerows([*row, reader] for row in records)
    data = stream.getvalue().encode("utf-8")
    (build / ("site-" + name)).write_bytes(data)
    return encoded(data)


def change(new, baseline):
    return 100 * (new / baseline - 1)


def signed(value):
    return f"{value:+.1f}%".replace("-", "−") if value else "0.0%"


def card_turns():
    out, samples = [], []
    for book, label in labels.items():
        medians = []
        for key, condition in (("stock", "Standard bitmap reader"),
                               ("bitmap", "Bitmap with preparation"),
                               ("outline", "FreeInkType with preparation")):
            group, = [r for r in turns if r[:2] == [book, key]]
            timings = list(map(int, group[-1].split()))
            assert len(timings) in (10, 11) and min(timings) > 0
            medians.append(statistics.median(timings))
            samples.extend([label, condition, i, f"{change(t, medians[0]):.6f}"]
                           for i, t in enumerate(timings, 1))
        standard, prepared, outlines = medians
        out.append([label, change(outlines, standard), change(outlines, prepared)])
    return out, download("esp32-c3-sd-turns.csv", c3_reader,
                         ["Book", "SD font and page preparation", "Render", "Change from standard median (%)"], samples)


def chapter_openings(conditions):
    out = []
    samples = []
    for book, label in labels.items():
        values = []
        for key, condition in conditions.items():
            records = [r for r in opens if r[:2] == [book, key]]
            if not records and key == "SubsetClean" and book in ("Libron", "Hindi"):
                values.append("—")
                continue
            else:
                assert len(records) == 2
                timings = [int(r[-1]) for r in records]
                values.append(f"{statistics.mean(timings) / 1000:.1f}")
            samples.extend([label, condition, i, t] for i, t in enumerate(timings, 1))
        out.append([label, *values])
    return out, download("esp32-s3-chapter-open.csv", s3_reader,
                         ["Book", "Font and width measurement", "Run", "Chapter ready (ms)"], samples)


def regional_turns():
    path = root / "web/measurements" / edition["timings"]
    with path.open() as f:
        log = list(csv.DictReader(f))
    if len(log) != 60:
        raise ValueError(f"Expected 60 measured turns in {path.name}, found {len(log)}")
    fields = ("bw_render", "gray_render", "total")
    result = []
    samples = []
    for lang, label in [
        ("zh-Hans", "Simplified Chinese"),
        ("ja", "Japanese"),
        ("zh-Hant", "Traditional Chinese"),
    ]:
        group = [row for row in log if row["language"] == lang]
        pages = {(int(r["trial"]), int(r["page"])) for r in group}
        assert len(group) == 20 and pages == {(trial, page) for trial in (1, 2) for page in range(2, 12)}
        differences = []
        for row in group:
            assert row["px"] == "25" and int(row["miss"]) == 0
            delta = [change(int(row["new_" + k]), int(row["old_" + k])) for k in fields]
            assert delta[-1] < 0
            differences.append(delta)
            samples.append([label, row["trial"], row["page"], row["px"], *(f"{v:.6f}" for v in delta)])
        result.append([label, *(signed(statistics.median(column)) for column in zip(*differences))])
    return result, download("esp32-c3-han-turns.csv", c3_reader, [
        "Language", "Run", "Page", "Font size (px)", "Black and white change (%)",
        "Gray change (%)", "Total time change (%)",
    ], samples)


def serif_rendering():
    # Keep file rendering separate from the C3 page turns, which include refresh.
    # Keep the measured binaries separate from the downloads. Replay each mask set
    # against both hardware runs before quoting the timings for the tested file.
    with (root / "web/measurements/han-shared-s31-coverage.csv").open() as f:
        device = list(csv.DictReader(f))
    with (root / "web/measurements/han-compact-parity.csv").open() as f:
        replay = list(csv.DictReader(f))
    assert len(device) == 12 and len(replay) == 6
    for path, data, counts_for_file in zip(files, fonts, coverage, strict=True):
        name = path.stem.removeprefix("FreeInk")
        audit = [r for r in device if r["file"] == name]
        assert len(audit) == 4 and {(r["run"], r["levels"]) for r in audit} == {
            (run, level) for run in ("1", "2") for level in ("4", "16")
        }
        assert len({(r["bytes"], r["sha256"]) for r in audit}) == 1
        for depth in ("4", "16"):
            ref, = (r for r in replay if r["file"] == name and r["levels"] == depth)
            assert int(ref["bytes"]) == len(data) and ref["sha256"] == hashlib.sha256(data).hexdigest()
            for r in audit:
                if r["levels"] == depth:
                    assert r["px"] == "29"
                    added = 7 if name == "Serif" else fixture["keys"] - edition["benchmark_keys"]
                    assert int(r["visible"]) + added == counts_for_file["visible"]
                    assert (r["renders"], r["fnv32"]) == (ref["renders"], ref["fnv32"])
    measured, tested = next((int(r["bytes"]), int(r["visible"])) for r in device if r["file"] == "Serif")
    with (root / "web/measurements/han-shared-s31-draw.csv").open() as f:
        records = [r for r in csv.DictReader(f) if r["file"] == "Serif"]
    workloads = [
        ("reading_page", "Reading page", ""), ("grid_page", "Atlas page", ""),
        ("latin", "Latin", "504"), ("atlas", "36 sets", "504"),
        ("indic", "Indic", "140"), ("han", "Han", "504"), ("hangul", "Hangul", "504"),
    ]
    assert len(records) == 40 * len(workloads)
    timings, samples = [], []
    for key, label, count in workloads:
        group = [r for r in records if r["workload"] == key]
        for run in ("1", "2"):
            sequence = [r for r in group if r["run"] == run]
            assert [int(r["sequence"]) for r in sequence] == list(range(1, 21))
            assert [int(r["levels"]) for r in sequence] == [4, 16, 16, 4] * 5
        for r in group:
            assert r["glyphs"] == count and r["px"] == ("29" if count else "")
            assert int(r["render_us"]) > 0
            samples.append([label, r["run"], r["sequence"], r["px"], count, r["levels"], r["render_us"]])
        medians = []
        for depth in ("4", "16"):
            subset = [r for r in group if r["levels"] == depth]
            assert len(subset) == 20 and len({r["fnv32"] for r in subset}) == 1
            medians.append(statistics.median(int(r["render_us"]) for r in subset))
        if not count:
            assert abs(medians[1] - medians[0]) < 1000
        timings.append([label + (" · " + count if count else ""), *(f"{t/1000:.2f}" for t in medians)])
    return measured, tested, timings, download("esp32-s31-render.csv", s31_reader, [
        "Sample", "Run", "Sequence", "Font size (px)", "Glyphs", "Shades", "Draw time (us)",
    ], samples)


def html_rows(records):
    return "".join(
        "<tr><th scope=row>" + label + "</th>" +
        "".join(f"<td>{v}</td>" for v in values) + "</tr>"
        for label, *values in records
    )


# Use the actual two-bit regional drawings in both the printed and the live proof.
# This attribution follows the Serif exhibition asset, independently of file 2.
serif_cjk = "Noto Serif CJK"
examples = "骨令道花返器"
evidence = json.loads(subprocess.check_output(
    ["node", here / "proof.mjs", wasm, examples[0], here / "coverage.json", *files],
    input=json.dumps({"scripts": scripts, "front": spreads[0], "readings": readings,
                      "paper": paper_assets.faces(),
                      "characters": "".join(sorted(set((here / "whitepaper.typ").read_text())))}), text=True,
))
coverage = evidence["coverage"]
counts = [f"{item['visible']:,}" for item in coverage]
hangul = sum(max(0, min(end, 0xd7a3) - max(start, 0xac00) + 1)
             for start, end in coverage[0]["ranges"])
basic = sum(max(0, min(end, 0x9fff) - max(start, 0x4e00) + 1)
            for start, end in coverage[0]["ranges"])
assert basic == 20992 and hangul == 11172
regional_han = sum(max(0, min(end, 0x9fff) - max(start, 0x4e00) + 1)
                   for start, end in coverage[2]["ranges"])
assert fixture["keys"] == coverage[2]["visible"] and regional_han == 10336
assert edition["host_renders"] == fixture["keys"] * 3 * 40
with (root / "web/measurements" / edition["repertoire"]).open() as f:
    repertoire = list(csv.DictReader(f))
assert sorted(int(row["pixels"]) for row in repertoire) == list(range(8, 48))
builtin, = {int(row["mapped"]) for row in repertoire}
public, = {int(row["public_visible"]) for row in repertoire}
internal, = {int(row["private_forms"]) for row in repertoire}
blank, = {int(row["empty"]) for row in repertoire}
assert public + internal + blank == builtin
# Two keys resolve to existing symbols before lookup reaches the regional bank.
assert all(int(row["regional"]) == fixture["keys"] - 2 for row in repertoire)
with (root / "web/measurements" / edition["index_test"]).open() as f:
    cold, warm = list(csv.DictReader(f))
index = regional_index(fonts[2])
assert int(cold["staged"]) == int(cold["index"]) and not int(warm["staged"])
assert all(cold[key] == warm[key] for key in ("index", "scratch", "n", "digest", "blocks", "max"))
assert int(cold["n"]) == edition["benchmark_keys"] * 3
with (root / "web/measurements" / edition["distinct"]).open() as f:
    masks = [{key: int(value) for key, value in row.items()} for row in csv.DictReader(f)]
assert sorted(row["px"] for row in masks) == list(range(8, 48))
for row in masks:
    shared = row["shared_by_different_keys"] + row["shared_by_forms_of_same_key"]
    assert row["unique_masks"] + shared == row["drawings"] == fixture["drawings"]
coincident = sorted(row["px"] for row in masks if row["shared_by_different_keys"])
forms_from = 1 + max(row["px"] for row in masks if row["unique_masks"] < row["drawings"])
assert coincident and max(coincident) < min(fixture["sizes"])
assert forms_from == min(fixture["sizes"]) == 17
mask_checks = sum(row["drawings"] for row in masks if row["px"] >= forms_from)
with (root / "web/measurements/han-edition-before.csv").open() as f:
    before = {int(row["px"]): row for row in csv.DictReader(f)}
assert all(int(before[px]["drawings"]) == fixture["drawings"] for px in range(forms_from, 48))
assert [(px, int(before[px]["shared_by_forms_of_same_key"])) for px in range(forms_from, 48)
        if int(before[px]["unique_masks"]) != fixture["drawings"]] == [(17, 2), (18, 1)]
han, han_csv = regional_turns()
sd_turns, turns_csv = card_turns()
chapter_times, opens_csv = chapter_openings({
    "Ttf": "Full desktop font, render to measure", "WidthsClean": "Full desktop font, read widths",
    "SubsetClean": "Desktop subset, read widths", "Ink": "FreeInk .inkfont",
})

sd = {name: times for name, *times in sd_turns}
books = ("Latin", "Hindi", "Japanese novel")
reading_gap = max(abs(sd[label][1]) for label in books)
assert reading_gap <= 0.2 and sd["Dense kanji"][1] < 0 and all(sd[k][0] < 0 for k in books)
sd_turns = [[name, *map(signed, times)] for name, times in sd.items()]
chapters = {name: times for name, *times in chapter_times}
chapter_times = [[name, *("—" if t == "—" else f"{t} s" for t in times)] for name, times in chapters.items()]


def ink_row(label, batch, px=None):
    def amount(key):
        if px is None:
            return sum(batch[key])
        return batch[key][batch["sizes"].index(px)]

    source = amount("source")
    net = f"{(amount('fitted') - source) / source:+.3%}".replace("-", "−")
    return [label, f"{amount('absolute') / source:.2%}", net]


assert fixture["sizes"] == [17, 23, 29, 47] and fixture["px"] == 29
other = fixture["other"]
assert sorted(fixture["sizes"] + other["sizes"]) == list(range(8, 48))
quality = [ink_row(f"{px} px", fixture, px) for px in fixture["sizes"]]
quality.extend([ink_row("4 fitting sizes", fixture), ink_row("36 other sizes", other),
                ink_row("25 px alone", other, 25)])
absolute = sum(fixture["absolute"])
source_ink = sum(fixture["source"])


def detail_pixels(key):
    data = base64.b64decode(fixture["glyphs"]["汽"][key], validate=True)
    return [(byte >> shift) & 3 for byte in data for shift in (6, 4, 2, 0)]


raw, fit = detail_pixels("source"), detail_pixels("fitted")
detail_delta = sum(abs(a - b) for a, b in zip(raw, fit, strict=True))
bank = edition["regional_bytes"]
stroke_library = edition["stroke_library_bytes"]
packed = json.loads((root / "web/measurements/han-compact-bytes.json").read_text())
assert packed["total"] == bank and 0 < packed["before_repairs"] < bank
with (root / "web/measurements/han-compact-linked.csv").open() as f:
    linked = {row["image"]: {k: int(v) for k, v in row.items() if k != "image"} for row in csv.DictReader(f)}
current = linked["default"]
comparison_bank = edition["benchmark_bytes"]
assert 0 < comparison_bank < bank < stroke_library
total = bank + edition["hangul_bytes"] + edition["print_bytes"]
assert (bank, edition["hangul_bytes"], edition["print_bytes"], total) == tuple(
    current[k] for k in ("han", "hangul", "signs", "cjk"))
assert current["font_data"] == total + current["other_font"] + current["shared"]
assert current["with_reader"] == current["font_data"] + current["reader_tables"]
# Keep the expensive rasterization step outside the offline website build.
reference = json.loads((here / "font-comparison.json").read_text())
points = json.loads((here / "coverage.json").read_text())["FreeInkHan.inkfont"]
assert hashlib.sha256(b"".join(c.to_bytes(4, "big") for c in sorted(points))).hexdigest() == reference["han_sha256"]
with (root / "web/measurements/bitmap-flash.csv").open() as f:
    rows = list(csv.DictReader(f))
bitmap = {}
for source, count in (("builtin", public), ("sc", len(points))):
    selected = [row for row in rows if row["source"] == source]
    assert [int(r["pt"]) for r in selected] == list(range(8, 23))
    for r in selected:
        assert int(r["characters"]) == count
        assert int(r["metadata"]) == 64 + 16 * count + 12 * int(r["ranges"])
        assert int(r["total"]) == int(r["bitmaps"]) + int(r["metadata"])
    bitmap[source] = {int(r["pt"]): int(r["total"]) for r in selected}
all_sizes = sum(bitmap["builtin"].values())
single = bitmap["builtin"][12]
font_data = current["font_data"]
tested_bytes, tested_serif, shades, shades_csv = serif_rendering()
card_indexes = edition["card_indexes"]
assert card_indexes["Han"] == [index["index_bytes"]]
assert card_indexes["Sans"] == [struct.unpack_from("<I", fonts[1], 12)[0], *card_indexes["Han"]]
assert len(card_indexes["Serif"]) == 5 and max(card_indexes["Serif"]) <= 128 * 1024
for name, data in zip(("Serif", "Sans"), fonts):
    assert card_indexes[name][:2] == [struct.unpack_from("<I", data, pos)[0] for pos in (12, 120)]
shade_rows = [[label, f"{four} ms", f"{sixteen} ms"] for label, four, sixteen in shades]
facts = {
    "s31_reader": s31_reader, "tested_mb": f"{tested_bytes/1e6:.2f}", "four_ms": shades[0][1], "sixteen_ms": shades[0][2],
    "bitmap_reduction": f"{1 - font_data/all_sizes:.0%}",
    "full_mb": f"{font_data/1e6:.2f}", "all_mb": f"{all_sizes/1e6:.2f}",
    "single_mb": f"{single/1e6:.2f}", "single_reduction": f"{1 - font_data/single:.1%}",
    "delta_mb": f"{(all_sizes-font_data)/1e6:.2f}", "per_character": f"{font_data/public:.1f}",
    "sc_single": f"{bitmap['sc'][12]/1e6:.2f}", "sc_all": f"{sum(bitmap['sc'].values())/1e6:.2f}",
    "ttf_mb": f"{reference['ttf']/1e6:.2f}", "woff_mb": f"{reference['woff2']/1e6:.2f}",
    "ttf_saved": f"{1-bank/reference['ttf']:.1%}", "woff_saved": f"{1-bank/reference['woff2']:.1%}",
    **{key+"_maps": f"{reference[key]['mappings']:,}" for key in ("rounded", "regular", "jp", "sc")},
    **{key+"_size": f"{reference[key]['bytes']/1e6:.2f}" for key in ("rounded", "regular", "jp", "sc")},
    "c3_reader": c3_reader, "s3_reader": s3_reader,
    **{k: f"{v:,}" for k, v in edition.items() if isinstance(v, int)},
    **{k: f"{v:,}" for k, v in index.items()},
    "regional_kb": f"{bank / 1000:,.0f}", "regional_mb": f"{bank / 1e6:.2f}",
    "public_count": f"{public:,}", "private_count": f"{internal:,}", "blank_count": f"{blank:,}",
    **{k: f"{current[k]:,}" for k in ("font_data", "other_font", "shared", "reader_tables", "with_reader")},
    "builtin_count": f"{builtin:,}", "serif_mb": f"{len(fonts[0])/1e6:.2f}",
    "tested_serif": f"{tested_serif:,}", "serif_indexes": f"{sum(card_indexes['Serif']):,}",
    "tested_index": f"{int(cold['index']):,}",
    "first_open": f"{int(cold['open_us']) / 1000:.1f}", "reopen": f"{int(warm['open_us']) / 1000:.1f}",
    "blocks": f"{int(cold['blocks']):,}", "masks": f"{int(cold['n']):,}",
    "card_scratch": f"{int(cold['scratch']):,}",
    "cjk_bytes": f"{total:,}", "saved": f"{stroke_library - comparison_bank:,}", "saving": f"{1 - comparison_bank/stroke_library:.1%}",
    "coincident": ", ".join(map(str, coincident[:-1])) + f" and {coincident[-1]}",
    "distinct_from": str(max(coincident) + 1), "forms_from": str(forms_from),
    "mask_checks": f"{mask_checks:,}", "repair_cost": f"{bank - packed['before_repairs']:,}",
    "drawings": f"{fixture['drawings']:,}", "keys": counts[2],
    "regional_han": f"{regional_han:,}", "related": f"{fixture['keys'] - regional_han:,}",
    "bitmap_bytes": f"{fixture['bitmap_bytes']:,}", "ratio": f"{comparison_bank / stroke_library:.2%}",
    "change": f"{absolute / source_ink:.2%}", "absolute": f"{absolute:,}", "source_ink": f"{source_ink:,}",
    "detail_delta": str(detail_delta), "detail_source": str(sum(raw)), "detail_fit": str(sum(fit)),
    "detail_change": f"{detail_delta / sum(raw):.2%}",
    "max_gap": f"{reading_gap:.1f}%", "kanji_gain": f"{-sd['Dense kanji'][1]:.1f}%",
    "stock_range": f"{min(-sd[k][0] for k in books):.1f}–{max(-sd[k][0] for k in books):.1f}%",
    "latin_chapter": chapters["Latin"][3], "hindi_chapter": chapters["Hindi"][3],
    "novel_subset": chapters["Japanese novel"][2], "novel_ink": chapters["Japanese novel"][3],
}
samples = evidence["samples"]
paper_fonts = build / "paper-fonts"
paper_assets.write_fonts(paper_fonts, evidence["paper"])
pdf = typst.compile(
    str(here / "whitepaper.typ"),
    root=str(root),
    font_paths=[str(paper_fonts)],
    sys_inputs={
        **paper_assets.figures(root, evidence["paper"], examples[0], fonts[2], bank),
        **facts, "atlas": json.dumps(evidence["atlas"], ensure_ascii=False),
        "front": evidence["front"], "scales": json.dumps(evidence["scales"]),
        "readings": json.dumps(evidence["readings"], ensure_ascii=False),
        "han": json.dumps(han), "sd_turns": json.dumps(sd_turns), "chapters": json.dumps(chapter_times),
        "shades": json.dumps(shade_rows),
        "proof": json.dumps(evidence["drawings"]),
        "repairs": json.dumps(evidence["repairs"]),
        "code": f"U+{ord(examples[0]):04X}",
        "samples": json.dumps(samples), "lines": " / ".join(fixture["lines"]),
        "quality": json.dumps(quality),
        "basic": f"{basic:,}", "hangul": f"{hangul:,}", "visible": json.dumps(counts), "serif_cjk": serif_cjk,
        "sizes": json.dumps([f"{len(font):,}" for font in fonts]),
    },
    timestamp=0,
)

mark = "data:image/svg+xml;base64," + encoded((here / "fi.svg").read_bytes())
data = {
    **{k.upper(): v for k, v in facts.items()},
    **{f"PAIR_{i}": encoded(svg.encode()) for i, svg in enumerate(evidence["repairs"])},
    "PAGE_TITLE": "FreeInkType — Fonts for embedded devices",
    "DESCRIPTION": ("Try scalable outlines and neural fonts. Explore ten families, "
                    "lossless bitmap compression and an atlas of 504 characters."),
    "IMAGE_ALT": "FreeInkType. Fonts for embedded devices with nine glyphs from FreeInk Serif.",
    "MARK": mark, "ICON": mark,
    "SCRIPTS": json.dumps(scripts),
    "FRONT": encoded(evidence["front"].encode()), "SPREADS": html.escape(" ".join(spreads)),
    "READINGS": "\n".join(
        f'<button disabled data-region="{region}"><span>{html.escape(name)}</span>'
        f'<b lang="{html.escape(lang)}">{html.escape(word)}</b></button>'
        for name, lang, word, region in readings
    ),
    "RANGES": json.dumps([item["ranges"] for item in coverage]),
    "EXAMPLES": examples, "SERIF_COUNT": counts[0], "HAN_BYTES": f"{len(fonts[2]):,}",
    "BASIC": f"{basic:,}", "HANGUL": f"{hangul:,}", "SERIF_CJK": html.escape(serif_cjk),
    "DIFFERENT": f"{evidence['different']:,}",
    "STYLE": (here / "style.css").read_text(), "SCRIPT": (here / "eli5.js").read_text() + (here / "native-font.js").read_text() + (here / "vector.js").read_text() + (here / "reader.js").read_text(),
    "FONT_TABLES": json.dumps([metadata('FreeInk Serif'), metadata('FreeInk Sans'), metadata('FreeInk Sans', bold=True), metadata('FreeInk Serif', italic=True)]),
    "INK": json.dumps([encoded(wasm.read_bytes()), *map(encoded, fonts)]),
    "NOTICES": html.escape(notices),
    "PDF": encoded(pdf),
    "HAN": html_rows(han),
    "HAN_CSV": han_csv,
    "SHADES": html_rows(shade_rows), "SHADES_CSV": shades_csv,
    "QUALITY": html_rows(quality),
    **{f"{part.upper()}_{i}": encoded(svg.encode()) for i, sample in enumerate(samples) for part, svg in sample.items()},
    "FULL_WIDTH": f"{font_data/all_sizes:.3%}", "SINGLE_WIDTH": f"{single/all_sizes:.3%}",
    "SD_TURNS": html_rows(sd_turns),
    "CHAPTERS": html_rows(chapter_times),
    "OPEN": opens_csv,
    "TURNS": turns_csv,
    "HAN_FILE_SAVING": f"{1 - len(fonts[2]) / reference['ttf']:.0%}",
    **{f"VISIBLE_{i}": value for i, value in enumerate(counts)},
    **{f"DISPLAY_SIZE_{i}": f"{len(font)/1e6:.2f} MB" if len(font) >= 1_000_000 else f"{len(font)/1e3:.0f} KB"
       for i, font in enumerate(fonts)},
}
# Preserve exact bytes for the paper and CSV exports. Round only the web labels.
for key in (
    "FONT_DATA", "OTHER_FONT", "SHARED", "READER_TABLES", "WITH_READER", "CJK_BYTES",
    "REPAIR_COST", "SAVED", "STROKE_LIBRARY_BYTES", "BENCHMARK_BYTES", "REGIONAL_BYTES",
    "HANGUL_BYTES", "PRINT_BYTES", "HAN_BYTES", "SCRATCH_BYTES", "BAND_BYTES", "ROW_BYTES",
    "BITMAP_BYTES", "SERIF_INDEXES", "INDEX_BYTES", "PAYLOAD_BYTES", "BLOCK_BYTES",
    "TESTED_INDEX", "CARD_SCRATCH",
):
    size = int(data.pop(key).replace(",", "")) / 1000
    data[key.removesuffix("_BYTES") + "_KB"] = f"{size:,.0f}" if size >= 10 else f"{size:.1f}".removesuffix(".0")
script, data["NEURAL_NOTICES"], model_bytes = neural.specimen()
data["MODEL_KB"] = f"{model_bytes / 1000:.0f}"
data["FAMILIES"], data["FAMILY_RANGE"], data["FAMILY_COST"] = neural.downloads(model_bytes)
data["SCRIPT"] += "\n" + script
page = (here / "index.template.html").read_text()
for key, value in data.items():
    token = "{{" + key + "}}"
    assert token in page, token
    page = page.replace(token, value)
assert "crosspoint" not in page.lower() and "{{" not in page
(build / "FreeInkType.pdf").write_bytes(pdf)
(here.parent / "build/FreeInk.html").write_text(page, encoding="utf-8")

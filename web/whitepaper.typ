// The web build extracts the five reading faces and all illustrations from the same .inkfont files.
#set document(title: "FreeInkType — Fonts for embedded devices", author: "FreeInk Research",
  description: "Outline compression, scalable neural fonts and lossless bitmap compression.", date: none)

// Style
#let blue = rgb("#2546de")
#let ink = rgb("#17181c")
#let muted = rgb("#454852")
#let pale = rgb("#eff2ff")
#let line-color = rgb("#d1d2ce")
#let sans(body, size: 9.5pt, color: ink) = text(font: "FreeInk Sans", size: size, fill: color, body)
#let rule = line(length: 100%, stroke: .55pt + line-color)
#set page(paper: "a4", margin: (x: 25mm, top: 31mm, bottom: 27mm), fill: rgb("#f9f9f6"),
  header-ascent: 9mm, footer-descent: 8mm,
  header: {
    grid(columns: (auto, 1fr, auto), column-gutter: 6pt, align: horizon,
      image("fi.svg", width: 17pt, alt: "FreeInk"),
      sans(size: 10.5pt)[*FreeInk Research*],
      sans(size: 9pt, color: muted)[December 2026])
    v(7pt, weak: true)
    rule
  },
  footer: {
    rule
    v(7pt, weak: true)
    grid(columns: (1fr, auto),
      sans(size: 9pt, color: muted)[FreeInkType, #link("https://font.ink/")[font.ink]],
      sans(size: 9pt, color: muted, context counter(page).display("1 / 1", both: true)))
  })
#set text(font: "FreeInk Serif", size: 10.5pt, fill: ink, lang: "en")
#set par(leading: .68em, spacing: 1.35em)
#show link: set text(fill: blue)
#set enum(spacing: 1.2em)
#set heading(numbering: "1", supplement: [Section])
#show heading.where(level: 1): it => block(above: 30pt, below: 15pt, sticky: true, {
  set text(size: 19pt, weight: "regular", tracking: -.015em)
  set par(leading: .4em)
  if it.numbering == none { it.body } else {
    grid(columns: (auto, 1fr), column-gutter: 10pt, text(fill: blue, counter(heading).display(it.numbering)), it.body)
  }
})
#show heading.where(level: 2): it => block(above: 20pt, below: 11pt, sticky: true, sans(size: 11pt, it.body))
#let sub(t) = heading(level: 2, numbering: none, outlined: false, bookmarked: true, t)
#show figure: set block(above: 18pt, below: 20pt)
#set figure(gap: 8pt)
#show figure.caption: it => block(width: 100%, {
  set align(left)
  set par(leading: .55em)
  sans(size: 8.5pt, color: muted)[*#it.supplement #context it.counter.display(it.numbering).* #it.body]
})
#let fig(caption, body) = figure(kind: image, caption: caption, block(width: 100%, align(left, body)))
// The first column aligns left and the others right, unless listed in `words`.
#let tab(columns, headers, rows, caption, bold: none, words: ()) = figure(kind: table, caption: caption, {
  set text(font: "FreeInk Sans", size: 9pt)
  set par(leading: .5em)
  table(columns: columns, stroke: none, inset: (x: 6pt, y: 5.5pt),
    align: (x, y) => (if x == 0 or x in words {left} else {right}) + if y == 0 {bottom} else {horizon},
    fill: (x, y) => if y > 0 and calc.even(y) {pale},
    table.hline(stroke: .9pt + ink),
    table.header(..headers.map(h => strong(h))),
    table.hline(stroke: .5pt + ink),
    ..rows.enumerate().map(((i, row)) => row.map(value => if i == bold {strong(value)} else {value})).flatten(),
    table.hline(stroke: .9pt + ink))
})
#let benchmark(key, headers, caption, bold: none) = tab((1.6fr,) + (1fr,) * (headers.len() - 1), headers,
  json(bytes(sys.inputs.at(key))), caption, bold: bold)
#let bars(rows, label: 150pt, value: 62pt) = grid(columns: (label, 1fr, value), column-gutter: 8pt, row-gutter: 8pt, align: horizon,
  ..rows.map(((name, share, total)) => (sans(size: 9pt, name),
    block(width: 100% * share, height: 10pt, fill: blue), align(right, sans(size: 9pt, total)))).flatten())
#let number(n) = {
  let s = str(n)
  if s.len() < 4 { return s }
  number(int(s.slice(0, -3))) + "," + s.slice(-3)
}

// Data from the build
#let visible = json(bytes(sys.inputs.visible))
#let cover = json(bytes(sys.inputs.cover))
#let drawings = json(bytes(sys.inputs.proof))
#let names = ("Simplified Chinese", "Traditional Chinese", "Japanese")
#let bank = json(bytes(sys.inputs.bank))
#let trace = json(bytes(sys.inputs.trace))
#let sizes = json(bytes(sys.inputs.sizes))

// Title
#let badge = block(width: 150pt, fill: blue, inset: 9pt, radius: 2.5pt, grid(
  columns: (44pt,) * 3, rows: (44pt,) * 3, align: center + horizon,
  stroke: (x,y) => (left: if x > 0 {.45pt + rgb("#7186ed")}, top: if y > 0 {.45pt + rgb("#7186ed")}),
  ..cover.map(((character, svg)) => image(bytes(svg), width: 29pt, height: 29pt, fit: "contain", alt: character))))
#grid(columns: (1fr, auto), column-gutter: 12pt, align: left + horizon,
  {
    text(38pt, tracking: -.04em)[FreeInk#emph[Type]]
    v(20pt, weak: true)
    text(17pt, fill: muted, tracking: -.01em)[Fonts for #text(blue)[embedded] devices]
  },
  badge)

#heading(level: 1, numbering: none, outlined: false)[Abstract]
The FreeInk SDK’s outline engine fits #sys.inputs.public_count visible characters into #sys.inputs.font_data bytes of flash on an ESP32-C3 without external RAM. The reader draws each size from the same outlines. Uncompressed 2-bit bitmaps for the reader’s 15 presets would take an estimated #sys.inputs.all_mb~MB for the regular face alone. The built-in font uses #sys.inputs.bitmap_reduction less space.

The compiler stores repeated shapes once and reuses them across Han characters. Deciding when two shapes are close enough to share requires looking at the finished pixels. At 17~px, one light gray pixel distinguishes the Japanese and Simplified Chinese forms of U+5BA3. The compiler checks that this difference survives compression.

We tested three ESP32 e-readers. On the ESP32-C3, median page turn times for FreeInkType and bitmaps were within #sys.inputs.max_gap in three books when both formats prepared the next page in advance. On the ESP32-S31, drawing a multilingual page from a #sys.inputs.tested_mb~MB FreeInk Serif file took #sys.inputs.sixteen_ms~ms at sixteen shades, before display refresh.

The final section compares these outlines with two trained models. One scales text on demand. The other reproduces fixed sizes pixel for pixel.

#v(1fr)
#sans(size: 10.5pt)[*Contents*]
#v(9pt, weak: true)
#rule
#v(9pt, weak: true)
#context {
  let items = query(heading.where(level: 1, outlined: true)).map(h => link(h.location(), sans(size: 9.5pt, grid(
    columns: (16pt, 1fr, auto), column-gutter: 4pt,
    text(blue, numbering("1", ..counter(heading).at(h.location()))), h.body,
    text(muted, str(counter(page).at(h.location()).first()))))))
  let half = calc.ceil(items.len() / 2)
  grid(columns: (1fr, 1fr), column-gutter: 24pt,
    stack(spacing: 9pt, ..items.slice(0, half)), stack(spacing: 9pt, ..items.slice(half)))
}
#pagebreak()

= How the reader uses a font <architecture>
Changing the type size can move every line break in a chapter. The reader needs widths for the entire chapter but only needs pixels for the page on screen.

A glyph is a particular drawing of a character. The Han character for “bone” has three forms in the built-in font. The reader chooses one based on the language of the book (@lookup).

For Korean, the reader builds each syllable from an initial consonant, a vowel and an optional final consonant. It adjusts the shapes to fit their neighbors. This lets one initial consonant serve 588 syllables.

Each glyph has an advance, the distance to the next glyph. The reader keeps advances with the character index and adds them in sixteenths of a pixel. It can wrap a paragraph without fetching any outlines from the card.

As it draws the page, the reader looks for each glyph in a cache. If the pixels are missing, it fetches the outline from flash or the card and draws it. Later occurrences at the same size and style can reuse those pixels.

= Drawing at any size <drawing>
FreeInkType measures outlines in fractions of the type size, or em. A stroke 40 units wide in a 1,000-unit em spans one pixel at 25 px and two at 50 px.

After scaling the outline, the renderer approximates its curves with short lines. It measures the length inside the outline along four sample lines per row of pixels and rounds the coverage to one of four shades. Four pixels fit in a byte.

#let scales = json(bytes(sys.inputs.scales))
#let families = ("Serif", "Sans")
#fig([The letter g drawn from the downloadable files at four sizes, enlarged to the same height.],
  grid(columns: (58pt,) + (1fr,) * 4, align: (left + horizon, center, center, center, center),
    row-gutter: 10pt, column-gutter: 8pt,
    [], ..scales.first().map(((px, _)) => sans(size: 9pt)[#px px]),
    ..scales.enumerate().map(((i, sizes)) => (
      sans(size: 9pt, families.at(i)),
      ..sizes.map(((px, svg)) => image(bytes(svg), height: 45pt,
        alt: "FreeInk " + families.at(i) + " lowercase g at " + str(px) + " pixels per em")),
    )).flatten()))

The decoder uses #sys.inputs.scratch_bytes bytes of shared workspace. Drawing twelve rows at a time takes another #sys.inputs.band_bytes bytes. Drawing one row takes #sys.inputs.row_bytes bytes. Both figures exclude output pixels.

#pagebreak()
= The built-in font <builtin>
The reader offers 15 sizes from 8 to 22 pt. Uncompressed bitmaps at 12 pt alone would take more than four times the space of the scalable font.

#tab((1.35fr, 1fr, 1fr), ("Storage format", "Built-in set\n" + sys.inputs.public_count + " characters", "Han and kana\n" + sys.inputs.keys + " characters"), (
    ("Bitmaps, all 15 sizes", sys.inputs.all_mb + " MB", sys.inputs.sc_all + " MB"),
    ("Bitmaps, 12 pt only", sys.inputs.single_mb + " MB", sys.inputs.sc_single + " MB"),
    ("TrueType subset", "—", sys.inputs.ttf_mb + " MB"),
    ("WOFF2 subset", "—", sys.inputs.woff_mb + " MB"),
    ("FreeInkType outlines", sys.inputs.full_mb + " MB", sys.inputs.regional_mb + " MB")),
[A dash marks an unmeasured combination. One MB is one million bytes.], bold: 4)

*Built-in set.* The bitmap estimate counts one regular drawing per character, four pixels per byte, plus a header, metrics and an index for each size. Compression could reduce it. The built-in font pairs Sans with Latin Serif in regular, bold, italic and bold italic. Both families share spacing and regional forms.

*Han and kana.* We used the same character codes from Noto Sans SC Regular in the first four rows. We removed hinting and layout tables from the outline subsets. FreeInk Han includes regional forms and uses lossy compression (@accuracy).

#sub[Where the flash goes]
#tab((1.45fr, 1.25fr, .8fr), ("Font data", "Coverage", "Bytes"), (
    ("Han and kana", sys.inputs.keys + " keys", sys.inputs.regional_bytes),
    ("Korean Hangul", sys.inputs.hangul + " syllables", sys.inputs.hangul_bytes),
    ("Signs and Cantonese", sys.inputs.print_signs + " drawings", sys.inputs.print_bytes),
    ("East Asian subtotal", "", sys.inputs.cjk_bytes),
    ("Other scripts and styles", "", sys.inputs.other_font),
    ("Shared tables", "", sys.inputs.shared),
    ("Built-in font", "", sys.inputs.font_data)),
[The reader’s own tables add #sys.inputs.reader_tables bytes, for #sys.inputs.with_reader bytes in all. Both totals exclude code and RAM.], bold: 6)

Of #sys.inputs.builtin_count code points, #sys.inputs.public_count produced visible characters at every size from 8 to 47 px. We excluded #sys.inputs.private_count private forms used for shaping and #sys.inputs.blank_count entries with no ink.

The #sys.inputs.regional_han Han characters include the Han in GB2312, JIS X 0208 and Big5 level 1. The other #sys.inputs.related keys in the first row include kana, Bopomofo and punctuation.

#pagebreak()

= Sharing parts of Han characters <compiler>
The three strokes in blue form the water component. Both characters use the same drawing. The second places it slightly farther left to make room for a wider shape on the right.

#let water = json(bytes(sys.inputs.water))
#fig([At 250 pixels per em, the blue strokes in U+6C5F match those in U+6CB3 pixel for pixel after a three-pixel shift.],
  grid(columns: (1fr, 1fr), align: center, column-gutter: 12pt,
    ..water.enumerate().map(((i, glyph)) => stack(spacing: 5pt,
      image(bytes(glyph), height: 77pt, alt: ("江", "河").at(i)),
      sans(size: 9pt, color: muted, ("U+6C5F", "U+6CB3").at(i))))))

The compiler searches Noto Sans CJK outlines for curves that recur at different sizes and positions. It stores a group of curves as a component when the references and one definition take less space than repeating the curves.

The #sys.inputs.keys character codes have #sys.inputs.drawings distinct drawings. Regional forms share instructions for common parts and keep separate instructions for regional details. The dictionary contains #sys.inputs.components components and #sys.inputs.curves curves.

#let parts = ("Drawing instructions", "Index", "Components", "Curves", "Decoding tables")
#fig([The instructions include #sys.inputs.programs short programs for repeated placements. Uncompressed 2-bit bitmaps for all #sys.inputs.drawings forms at 29 px alone would take #sys.inputs.bitmap_bytes bytes before indexing.],
  bars(parts.enumerate().map(((i, label)) => (label, bank.at(i) / bank.first(), number(bank.at(i)) + " B"))))

#sub[Fitting the shapes]
The compiler first places parts on an eight-unit grid in a 1,000-unit em. It refines the fit in steps of #sys.inputs.grid/1000 of an em. Moving a long exposed edge displaces more ink than moving a short one, so the compiler spends more bits there. It checks gaps and joins separately.

#tab((1.6fr, 1fr), ("Format", "Bytes"), (
    ("Shared stroke library", sys.inputs.stroke_library_bytes),
    ("FreeInk Han", sys.inputs.benchmark_bytes)),
  [The stroke library saves space by sharing groups of strokes. FreeInk Han also reuses component placements, saving #sys.inputs.saved bytes (#sys.inputs.saving) across #sys.inputs.benchmark_drawings drawings for #sys.inputs.benchmark_keys characters.])

#pagebreak()

= Example: looking up one character <lookup>
Suppose the reader encounters the character for “bone” in a Japanese novel. The text gives its Unicode value, #sys.inputs.code. The language of the book tells the reader which drawing to use. All three forms fit in the same #(trace.length)-byte block of FreeInkHan.inkfont.

#fig([Instruction lengths for each form. A later form can reuse parts of the first. These counts exclude the index and the shared components.],
  grid(columns: (1fr, 1fr, 1fr), gutter: 12pt,
    ..drawings.enumerate().map(((i, svg)) => align(center, stack(spacing: 8pt,
      image(bytes(svg), width: 84pt, alt: sys.inputs.code + " in " + names.at(i)),
      sans(size: 9pt, names.at(i)),
      sans(size: 9pt, color: muted)[#trace.sizes.at(i) bytes])))))

#sub[Finding the right block]
The index groups 32 consecutive codes in each block. Subtracting U+4E00, the start of the basic Han range, from #sys.inputs.code gives #number(trace.key). Dividing by 32 gives block #trace.page with a remainder of #trace.slot. Counting from zero puts the character in the ninth position.

#fig([Block #trace.page. The #trace.present filled cells have drawings. Blue marks #sys.inputs.code. Empty positions take no drawing space.],
  grid(columns: (1fr,) * 32, gutter: 1.6pt, ..trace.mask.clusters().enumerate().map(((i, value)) =>
    block(width: 100%, height: 18pt, fill: if i == trace.slot {blue} else if value == "1" {ink} else {rgb("#e1e2e6")}))))

#sub[Reading from the card]
The index gives the start of each block relative to the drawing data. Subtracting two successive offsets gives the read length. The reader can fetch the block in a single read once it has the index.

#tab((1fr, auto), ("Location", "Byte offset"), (
    ("Start of the drawing data in the file", number(trace.payload)),
    ("Start of this block within the drawing data", number(trace.begin)),
    ("Start of the next block within the drawing data", number(trace.end)),
    ("Start of this block in the file", number(trace.file))),
  [Offsets read from the downloadable file. Add the first two values to find the block in the file.], bold: 3)

The first #trace.header bytes identify the occupied positions and give the lengths of their drawings. The reader skips to byte #trace.offset of the block and selects the Japanese form. It can draw the character without decoding any of its neighbors.

#pagebreak()

= Accuracy of the Han shapes <accuracy>
Look at the first character on the second line, U+6C7D. In the original, a strip of gray runs under the long horizontal stroke halfway down. The fitted stroke has a sharper lower edge. The vertical stroke on the right grows a little wider.
#let samples = json(bytes(sys.inputs.samples))
#let faces = ("Noto Sans SC, original", "FreeInk Han, compressed")
#fig([Simplified Chinese at 29 px. The detail at right shows U+6C7D at three times the scale. Its total falls from #sys.inputs.detail_source units of ink to #sys.inputs.detail_fit, while #sys.inputs.detail_delta units change across individual pixels (#sys.inputs.detail_change).],
  grid(columns: (1fr, 1.35fr, 1fr), align: (left + horizon, center + horizon, center + horizon), row-gutter: 14pt,
    ..samples.enumerate().map(((i, sample)) => (
      sans(size: 9pt, faces.at(i)),
      image(bytes(sample.text), width: 130.5pt, alt: faces.at(i) + " · " + sys.inputs.lines),
      image(bytes(sample.detail), width: 65.25pt, alt: faces.at(i) + " · 汽"))).flatten()))

#sub[Stroke position and weight]
Each pixel carries zero to three units of ink. Move one black pixel onto a white neighbor. The first pixel loses three units and the second gains three. The *absolute change* is six units. The *net change* is zero. We divide both by the total ink in the original.

We drew all #sys.inputs.drawings forms with the same renderer before and after fitting. At the four sizes the compiler used to choose the shapes, #sys.inputs.absolute of #sys.inputs.source_ink units changed (#sys.inputs.change). The other 36 sizes gave a similar result. The small negative net change means the fitted text is slightly lighter overall.
#benchmark("quality", ("Size", "Absolute change", "Net ink change"),
  [Change in ink for all #sys.inputs.drawings drawings. The 36 other sizes include 25 px. For groups of sizes, we added up the units before dividing.], bold: 4)

#pagebreak()
#sub[When a single pixel matters]
At 17 px, the Japanese and Simplified Chinese forms of U+5BA3 differ in just one place. The ninth pixel of the top row is light gray in Japanese and white in Simplified Chinese. Sharing the contours had erased that distinction.

#let repairs = json(bytes(sys.inputs.repairs))
#let pixel-rows = json(bytes(sys.inputs.repair_rows))
#fig([The top row of U+5BA3 at 17 px. Each square represents one pixel. The blue outline marks the only difference between the two drawings.],
  grid(columns: (64pt, 1fr), column-gutter: 14pt, align: left + horizon,
    image(bytes(repairs.first()), height: 59pt, alt: "宣"),
    grid(columns: (93pt,) + (1fr,) * 17, gutter: 2pt, row-gutter: 7pt, align: left + horizon,
      ..pixel-rows.enumerate().map(((i, row)) => (
        sans(size: 8.6pt, (names.first(), names.last()).at(i)),
        ..row.enumerate().map(((x, v)) => square(size: 13pt,
          fill: (white, rgb("#aaaaaa"), rgb("#555555"), black).at(v),
          stroke: if x == 8 {1.3pt + blue} else {.45pt + line-color})))).flatten())))

#sub[Two tests for the compiler]
The first test asks whether a compressed drawing is closer to its own source than to any other original with the same pixel dimensions. The compiler adds up the differences at four sizes. A good match at three sizes can hide a lost detail at the fourth.

The second test compares regional forms at each size from #sys.inputs.forms_from to 47 px. If two originals differ at that size and compression makes them identical, the compiler restores their separate contours and runs the test again. This cost #sys.inputs.repair_cost bytes for three pairs.

#tab((1.1fr, .65fr, 1fr, 1fr, 1fr), ("Character", "Size", "Original", "First fit", "After repair"),
  (("U+5BA3", "17 px", "1", "0", "1"), ("U+4EA8", "17 px", "2", "0", "2"), ("U+81FC", "18 px", "10", "0", "9")).enumerate().map(((i, row)) => (
    grid(columns: (22pt, 1fr), align: horizon,
      image(bytes(repairs.at(i)), height: 15pt, alt: ("宣", "亨", "臼").at(i)), row.first()),
    ..row.slice(1))),
  [Number of pixels that differ between the Japanese and Simplified Chinese forms of each character. A zero means the two forms look identical at that size.])

#sub[What the test establishes]
In #sys.inputs.mask_checks renders, all #sys.inputs.drawings drawings had distinct pixel patterns at every size from #sys.inputs.forms_from to 47 px. Different characters had distinct masks from #sys.inputs.distinct_from to 47 px. At 14–16 px some regional forms of the same character coincided.

Two patterns that differ by a single gray step can still be hard to tell apart on a screen. Judging legibility takes human review by readers of each language.

#pagebreak()

= Page turns with the built-in font <han-turns>
FreeInk Han finished sooner on all 60 page turns we timed on the ESP32-C3. We compared it with the shared stroke library from @compiler. Both drew the same pages at 12 pt (25 px), with antialiasing on and next-page preparation off.

We shuffled the characters to limit repetition. A novel gives the reader more chances to reuse a glyph it has already drawn.

#benchmark("han", ("Language", "Black & white\ndrawing", "Gray\ndrawing", "Total\ntime"),
  [Median change from shared strokes. Negative values mean less time. We compared each page with its counterpart in two runs per language, dropping the first turn of each run and keeping the next ten.])

The first pass draws the text. The second shades the edges. Total time includes the display call and cleanup, which can overlap with drawing. The screen may finish refreshing after the call returns.

= Storing gray pixels in less memory <shading>
Only 7% of the pixels on our sample page carried ink. The black-and-white image already tells us where they are. Each of these pixels can be black or one of two grays. Five pixels have 243 possible combinations, which fit in a byte.

#tab((1.4fr, 1fr, 1fr), ("Workspace", "Sample page", "Break-even point"), (
    ("Pixels with ink", "26,942", "217,000"),
    ("Packed shades", "5,389 bytes", "43,400 bytes"),
    ("Transfer strip", "4,600 bytes", "4,600 bytes"),
    ("Packed total", "9,989 bytes", "48,000 bytes"),
    ("Full plane", "48,000 bytes", "48,000 bytes")),
  [Calculated workspace for an 800 × 480 page. Both methods also need the black-and-white image. The figures exclude that image and the glyph cache.], bold: 3)

The reader rounds up to the next whole byte, then adds the space for a strip of pixels to send to the display. Above 217,000 marked pixels a full plane takes less memory. The reader checks both the page and available RAM before choosing.

#pagebreak()
= Drawing with sixteen shades <shades>
On both pages, the median drawing times at four and sixteen shades differed by less than 1 ms. We timed the renderer on one #sys.inputs.s31_reader. The timer stopped before the screen refreshed.

#fig([The two 684 × 1,216 test pages at sixteen shades. The reading page uses prose and ten translations of “library”. The atlas contains 504 characters from 36 sets.],
  align(center, grid(columns: (auto, auto), column-gutter: 20pt,
    ..("reading", "atlas").map(name => box(stroke: .55pt + line-color,
      image("measurements/han-s31-" + name + "-16.png", height: 198pt,
        alt: "FreeInk Serif " + name + " page at sixteen gray levels"))))))

#benchmark("shades", ("Test", "4 shades", "16 shades"),
  [Median of 20 draws per cell with the glyph cache off. The first two rows include clearing and drawing a page. The remaining rows time only glyph lookup and drawing at 29 px. The number beside each name is the glyph count.])

The difference was larger for batches of 504 distinct Han or Hangul characters. The Latin batch repeats one sentence. None of the batches include line breaking or shaping.

We kept the #sys.inputs.tested_mb MB Serif file in external RAM. For the #sys.inputs.tested_serif characters tested, the #sys.inputs.serif_mb MB download matched the 29 px checksums at both depths. Both wrote four bits per pixel. We alternated shades (4, 16, 16, 4) and reversed the test order on the second run.

#pagebreak()

= Page turns with SD card fonts <sd-turns>
We tested one #sys.inputs.c3_reader. In three books, page turns took #sys.inputs.stock_range less time after we switched from bitmaps to FreeInkType and started preparing the next page in advance.

When we enabled the same preparation for bitmaps, median times were within #sys.inputs.max_gap in all three books. In the dense kanji test, FreeInkType still took #sys.inputs.kanji_gain less time.

#benchmark("sd_turns", ("Book", "vs. standard bitmaps", "vs. prepared bitmaps"),
  [Change in median time for prepared FreeInkType pages against each bitmap baseline at 14 pt. We allowed 1.6 seconds between presses and kept 10 or 11 turns per run, excluding long refreshes. The novel was Natsume Soseki’s _I Am a Cat_.])

The timer includes grayscale rendering and the display update. Preparing a page moves work ahead of the button press and costs 8 to 24 KB on top of a glyph cache of up to 28 KB. The reader can release either when memory runs low.

= Opening a chapter with SD card fonts <chapters>
We timed chapter layout on one #sys.inputs.s3_reader. The first desktop font test drew glyphs to measure their widths. The second read widths directly. The third also limited the Japanese font to the characters in the .inkfont file.

#benchmark("chapters", ("Book", "TTF,\ndrawn", "TTF,\nwidths", "TTF,\nsubset", "FreeInk\n.inkfont"),
  [Mean time from opening the book to completing chapter layout, two runs. TTF includes OpenType for Japanese. We tested subsets only for Japanese.])

#let openings = json(bytes(sys.inputs.chapters))
For the novel, reading widths directly brought layout time down from #openings.at(2).at(1) to #openings.at(2).at(2). With character coverage matched, the comparison narrows to #openings.at(2).at(3) against #openings.at(2).at(4). The builds also scheduled work differently, so this test cannot isolate the cost of the file format.

#pagebreak()
= The font files <files>
FreeInk Han contains the regional drawings from the built-in font. FreeInk Sans adds alphabetic text in four styles. FreeInk Serif covers the full basic Han block, all modern Hangul syllables and ten Indic scripts.

#tab((1.6fr, 1fr, 1fr), ("File", "Visible characters", "Bytes"),
  ("FreeInkSerif", "FreeInkSans", "FreeInkHan").enumerate().map(((i, name)) => (name + ".inkfont", visible.at(i), sizes.at(i))),
  [The three version 4 outline files at #link("https://font.ink/#outlines")[font.ink]. Character counts are for the regular style.])

FreeInk Serif uses RIDIBatang for #sys.inputs.hangul Hangul syllables. Of the #sys.inputs.basic characters in the basic Han block, all but one come from #sys.inputs.serif_cjk. The exception, U+9FE1, comes from Noto Sans CJK.

Each style has its own character map and spacing. When two styles share an identical drawing, the second can point to the first with an eight-byte reference.

#sub[Storage on an SD card]
In a separate catalog of 67 families, replacing six bitmap sizes with one scalable file per family saved 679.6 MB, or 72.7%.
#fig([SD card space for the same 67 families.],
  bars((("Bitmaps, six sizes", 1, "934.2 MB"), ("Outlines, one file per family", .2725, "254.6 MB"))))

#sub[Reading from SD on an ESP32-C3]
FreeInk Serif works without external RAM. Five indexes occupy #sys.inputs.serif_indexes bytes in flash before alignment. The reader fetches outlines from the card. Eight contours share a starting offset. Their lengths and the offset fit in 12 bytes. Locating any contour takes at most seven additions, then a read of at most 512 bytes.

FreeInk Han has a 144-byte header, a #(sys.inputs.index_bytes)-byte index and #sys.inputs.payload_bytes bytes of drawing data. Blocks span at most #sys.inputs.block_bytes bytes. All #sys.inputs.host_renders comparisons with the built-in bank matched in pixels and metrics across three regions from 8 to 47 px.

In a separate Han test, copying and checking a #(sys.inputs.tested_index)-byte index took #sys.inputs.first_open ms. Reopening it took #sys.inputs.reopen ms. We shuffled all #sys.inputs.blocks occupied blocks. Checksums matched across #sys.inputs.masks masks at 25 px using #sys.inputs.card_scratch bytes of static memory, including the pixels.

#pagebreak()

= Scripts in FreeInk Serif <scripts>
The browser specimen and both samples below use the same file with #visible.first() characters.
#let readings = json(bytes(sys.inputs.readings))
#fig([The word “library” in ten languages.],
  grid(columns: (1fr, 1fr), column-gutter: 14pt, row-gutter: 5pt,
    ..readings.map(((name, word, svg)) => grid(
      columns: (62pt, 1fr), gutter: 4pt, align: left + horizon,
      sans(name, size: 9pt, color: muted),
      image(bytes(svg), height: 21pt, alt: name + " · " + word)))))
#let atlas = json(bytes(sys.inputs.atlas))
#fig([Characters from 36 sets, 504 in all. These are single characters. Continuous text in some scripts also needs joining and mark positioning.],
  grid(columns: (1fr, 1fr), column-gutter: 16pt, row-gutter: 4pt,
    ..atlas.map(((name, chars, svg)) => grid(
      columns: (72pt, 1fr), align: (left + horizon, right + horizon), gutter: 3pt,
      sans(name, size: 7.8pt, color: muted),
      image(bytes(svg), width: 100%, height: 15pt, fit: "contain", alt: name + " · " + chars)))))
This paper is set in FreeInk Serif and FreeInk Sans, using outlines extracted from the downloadable files. The fonts and the full measurements are at #link("https://font.ink/")[font.ink].

#pagebreak()
= Learning from pixels <neural>

A designer can place the dot on an italic “i” exactly at 14 px. What happens when the reader chooses 23 px?

#sub[Reading a Japanese book]
The original e-reader required an extra font on the SD card for Japanese books. We embedded a model that reconstructed each character as the page needed it. Readers could then open the book and change sizes without installing a font. The reconstructed edges could differ from the source.

The ten families shared Han and Hangul. The small model covered 41,503 public mappings in 542,550 bytes, excluding layout tables, cached bitmaps and display memory.

#tab((1.4fr, 1fr, 1fr, 1fr), ("Profile", "Assets", "Code + data", "Static RAM"),
  (("Small", "542,550", "586,375", "5,796"), ("Compact", "605,142", "657,975", "5,796"),
   ("Precision", "733,526", "785,421", "5,796")),
  [Bytes in RV32IMC objects before linking, GCC 14.2.0 at -Os. Code and data include the assets.])

#sub[Reading a notification in Cyrillic]
For a one-bit glyph, a network predicts each bit from eleven neighboring pixels. Training turns the 2,048 possible neighborhoods into a probability table. The decoder uses the table to recover the original rows. An unexpected dot costs extra bits and stays in the drawing.

The original watch needed a download to switch its menus from English to Japanese. A Russian notification also needed Cyrillic in both the bold title and the regular body, regardless of the menu language.

We compressed and decoded three font collections. Each test compared one character in one face at one size with its source bitmap. All 43,688 tests matched every pixel, bearing and advance. The total includes 5,576 color images. A letter tested at two sizes counts twice.

We built in 19 translations alongside English and expanded the watch fonts from 1,833 to 3,528 characters. Both weights gained Cyrillic at five sizes. System resources shrank by 98 KB and the app grew by 76 KB, saving 22 KB overall.

The scalable model needs no separate font files. An #link("https://font.ink/#families")[.inkpack] adds a family. For fine curves at any size, install an .inkfont file and use the FreeInk SDK outline renderer.

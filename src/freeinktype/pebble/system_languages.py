"""Additional training targets from the public language packs.

The original font is always authoritative. Only uncovered scalars enter an
extension. All Gothic sizes and weights can borrow a common language model.
"""

from dataclasses import replace

from .catalog import resources
from .system_labels import GOTHIC, SIZES, from_pbf

CONTROLS = {9, 10, 13, 0xFE0E, 0xFE0F}
EAST = ("ja_JP", "zh_CN", "zh_Hant", "en_TW")
ADDITIONAL = {"hebrew", "arabic", "kana", "east"}


class Languages:
    def __init__(self, packs, menus, extras, sizes, emoji_dir=None):
        self.emoji_dir = emoji_dir
        self.packs = packs
        self.cache = {}
        self.required = set(map(ord, (menus / "menu-characters.txt").read_text())) - CONTROLS
        self.extras = set(extras)
        if not self.extras <= ADDITIONAL:
            raise ValueError(f"Unexpected script {self.extras - ADDITIONAL}")
        self.sizes = sorted(set(sizes))
        if not self.sizes or not set(self.sizes) <= set(SIZES):
            raise ValueError("Use one or more Gothic optical sizes")

    def pack(self, lang):
        if lang not in self.cache:
            if lang not in self.packs:
                raise ValueError(f"Missing validated language pack: {lang}")
            self.cache[lang] = dict(resources(self.packs[lang]))
        return self.cache[lang]

    def glyphs(self, lang, h, face, wanted=None):
        rid = 2 + SIZES.index(h) * 2
        data = self.pack(lang)[rid]
        glyphs = from_pbf(data, face)
        # Some packs contain a smaller master for large Gothic. Align its baseline.
        dy = h - data[1]
        for cp in glyphs.keys() if wanted is None else glyphs.keys() & wanted:
            label = glyphs[cp]
            if cp == 0x25AF:
                continue
            if dy and lang != "en_SA":
                label = replace(label, top=label.top + (dy * 3 + 2) // 4)
            yield label

    def add(self, data, md):
        # Early boards have a short emoji table. Supply only missing menu icons
        # from the public one-bit masters for those same point sizes.
        for name, slot in md.items():
            if name.endswith("_EMOJI") and not slot["color"] and self.emoji_dir:
                path = self.emoji_dir / f"EMOJI_{slot['size']}.pbf"
                if not path.is_file():
                    path = self.emoji_dir / (name + ".pbf")
                body = from_pbf(path.read_bytes(), slot["n"])
                for cp in self.required & body.keys():
                    data[name].setdefault(cp, body[cp])
                slot["characters"] = len(data[name])
        emoji = set.intersection(*(set(g) for name, g in data.items() if name.endswith("_EMOJI")))
        gothic = [name for name in data if GOTHIC.fullmatch(name)]
        base = set.intersection(*(set(data[name]) for name in gothic))
        missing = self.required - base - emoji
        extra = {}
        for h in self.sizes:
            idx = len(md)
            chars = {}
            for lang in ("ru_RU", "uk_UA"):
                for glyph in self.glyphs(lang, h, idx):
                    if glyph.cp not in base and 0x400 <= glyph.cp < 0x530:
                        chars.setdefault(glyph.cp, glyph)
            for lang in EAST:
                for glyph in self.glyphs(
                    lang, h, idx, None if "east" in self.extras else missing | {0x2116}
                ):
                    if glyph.cp not in base and glyph.cp not in emoji:
                        chars.setdefault(glyph.cp, glyph)
            if "kana" in self.extras:
                for glyph in self.glyphs("ja_JP", h, idx):
                    if 0x3000 <= glyph.cp < 0x3100 and glyph.cp not in base:
                        chars.setdefault(glyph.cp, glyph)
            for tag, lang in (("hebrew", "en_IL"), ("arabic", "en_SA")):
                if tag in self.extras:
                    for glyph in self.glyphs(lang, h, idx):
                        if glyph.cp not in base and glyph.cp not in emoji:
                            chars.setdefault(glyph.cp, glyph)
            if missing - chars.keys():
                codes = " ".join(f"U+{cp:04X}" for cp in sorted(missing - chars.keys()))
                raise ValueError(
                    f"Missing menu glyphs at {h} px ({codes}). For icons, supply --emoji-dir with the monochrome emoji masters."
                )
            if chars:
                name = f"EXTRA_{h}"
                data[name] = dict(sorted(chars.items()))
                md[name] = {
                    "n": idx,
                    "size": h,
                    "color": 0,
                    "wildcard": 0,
                    "characters": len(chars),
                    "stock": 0,
                    "internal": True,
                }
                extra[h] = idx
        if extra:
            for name in gothic:
                h = md[name]["size"]
                master = min(extra, key=lambda x: (abs(x - h), x))
                md[name]["extension"] = extra[master]
                self.check(data[name], data[f"EXTRA_{master}"], emoji)
        print(
            "Menu coverage",
            len(self.required),
            "visible scalars",
            len(missing),
            "from extra masters",
            self.sizes,
            flush=True,
        )

    def check(self, main, extra, emoji):
        for cp in self.required - emoji:
            glyph = main.get(cp, extra.get(cp))
            if glyph is None or (not chr(cp).isspace() and not any(glyph.pixels)):
                raise ValueError(f"Empty menu character U+{cp:04X}")

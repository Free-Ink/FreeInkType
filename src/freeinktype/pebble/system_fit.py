"""Fit the replacement system model for a specific Pebble system build."""

import json
import sys

from . import system_entropy as entropy
from . import system_projection as projection
from .system_assets import finish
from .system_labels import read


def spans(points):
    rows = []
    for i in sorted(points):
        if rows and i == rows[-1][1] + 1 and i - rows[-1][0] < 2048:
            rows[-1][1] = i
        else:
            rows.append([i, i])
    return tuple(lo | ((hi - lo) << 21) for lo, hi in rows)


def train(stock, teacher, out, extras=None, python=sys.executable):
    ds, md = read(stock, teacher, out, extras)
    cuts, probs, counts = entropy.priors(ds, md)
    probs[: entropy.NETWORK], predictor = entropy.neural_probabilities(counts, python)
    seed, weights, seeds, local, flash = projection.train(
        ds, md, lambda glyph, h: entropy.encode(glyph, h, cuts, probs)
    )
    unique = {}
    ranges = []
    for name, items in ds.items():
        runs = spans(items)
        if runs not in unique:
            unique[runs] = len(ranges)
            ranges.extend(runs)
        md[name]["ranges"] = unique[runs]
        md[name]["count"] = len(runs)
    assert len(ranges) < 65536 and len(md) < 63
    model = {
        "format": 2,
        "predictor": predictor,
        "seed": seed,
        "resident": len(local) // 256,
        "fonts": md,
        "cuts": [k for axis in cuts for k in axis[1:-1]],
        "prob": probs,
        "spans": ranges,
    }
    (out / "model.json").write_text(json.dumps(model, indent=2) + "\n")
    for name, data in zip(
        ["routes", "seeds", "resident", "experts"], [weights, seeds, local, flash], strict=True
    ):
        (out / (name + ".bin")).write_bytes(data)
    print(
        "Firmware weights",
        sum(map(len, (weights, seeds, local))) + 4 * len(ranges) + len(probs) + 248,
        "resource weights",
        len(flash),
        "range entries",
        len(ranges),
        flush=True,
    )


# The order on each platform is also the order of the saved language preference.
BASALT = ["de_DE", "es_ES", "fr_FR", "it_IT", "pl_PL", "pt_PT", "ru_RU", "uk_UA"]
FLINT = [
    "ca_ES",
    "cs_CZ",
    "da_DK",
    "de_DE",
    "es_ES",
    "fr_CA",
    "fr_FR",
    "it_IT",
    "nl_NL",
    "pl_PL",
    "pt_PT",
    "ru_RU",
    "sk_SK",
    "sv_SE",
    "uk_UA",
    "bg_BG",
]
EMERY = FLINT[:8] + ["ja_JP"] + FLINT[8:-1] + ["zh_CN", "zh_Hant", "bg_BG"]
PROFILES = {
    "basalt": (BASALT, ["hebrew"], 3072),
    # A smaller dictionary leaves more room in Flint's 992 KiB app partition.
    "flint": (FLINT, ["hebrew", "arabic", "kana"], 1536),
    "emery": (EMERY, ["hebrew", "kana"], 4096),
}


def compile_assets(stock, out, fonts, packs, python, emoji_dir=None):
    extras = None
    if packs:
        from .pack_menus import build
        from .stock import board_name
        from .system_languages import Languages

        platform = board_name(stock)
        if platform not in PROFILES:
            raise ValueError(f"No menu profile for {platform}")
        languages, scripts, merges = PROFILES[platform]
        verified = build(packs, out, stock / "pebbleos.pot", languages, merges)
        extras = Languages(verified, out, scripts, (14, 24), emoji_dir)
    train(stock, fonts, out, extras, python)
    finish(out, packs is not None)

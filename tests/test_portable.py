"""Every fixture here is synthetic. The larger comparison uses the local reference kit."""

import errno
import io
import json
import struct
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from freeinktype.cli import main
from freeinktype.crosspoint import fixture, library, neural_pack
from freeinktype.crosspoint.neural_pack import LIMIT, read_header
from freeinktype.output import destination
from freeinktype.pebble import stock
from freeinktype.pebble.catalog import read_packs
from freeinktype.pebble.system_fit import spans
from freeinktype.pebble.system_labels import from_pbf


def source_face(size):
    """Build one small PBF3 using a different one-bit picture for each test character."""
    codes = range(33, 225)
    header = struct.pack("<BBHHBBBB", 3, size, len(codes), 0x3F, 1, 2, 10, 1)
    directory = bytearray(struct.pack("<BBH", 0, len(codes), 0))
    body = bytearray()
    for cp in codes:
        directory.extend(struct.pack("<HH", cp, len(body)))
        body.extend(struct.pack("<BBbbb", 8, 6, 0, 2, 9))
        body.extend(bytes([255, cp, 0x44, cp ^ 255, 0x44, 255]))
    return header + directory + body


def stock_build(folder):
    generated = folder / "pebble"
    (generated / "resource").mkdir(parents=True)
    (folder / ".config").write_text('CONFIG_PLATFORM_NAME="flint"\nCONFIG_OTHER=y\n')
    (generated / "resource/resource_ids.auto.h").write_text(
        "RESOURCE_ID_GOTHIC_14 = 1,\nRESOURCE_ID_GOTHIC_18 = 2,\nRESOURCE_ID_FONT_FALLBACK_INTERNAL = 3,\n"
    )
    (generated / "font_resource_table.auto.h").write_text(
        "".join(
            "{ FONT_KEY_" + name + ", RESOURCE_ID_" + name + ", 0 },\n"
            for name in ["GOTHIC_14", "GOTHIC_18", "FONT_FALLBACK_INTERNAL"]
        )
    )
    first, second = source_face(14), source_face(18)
    fallback = ",".join(f"0x{b:02x}" for b in first)
    (generated / "builtin_resources.auto.c").write_text(
        "const uint8_t FONT_FALLBACK_INTERNAL_builtin_bytes[] = {" + fallback + "};"
    )
    directory = bytearray(stock.PAYLOAD)
    crc = stock.resource_crc(first + second)
    (generated / "resource/resource_version.auto.h").write_text(f".crc = {crc},\n.timestamp = 0\n")
    struct.pack_into("<II", directory, 0, 2, crc)
    struct.pack_into("<4I", directory, 12, 1, 0, len(first), stock.resource_crc(first))
    struct.pack_into("<4I", directory, 28, 2, len(first), len(second), stock.resource_crc(second))
    (folder / "system_resources.pbpack").write_bytes(directory + first + second)


class PortableTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def invoke(self, *args):
        with redirect_stdout(io.StringIO()):
            return main([str(arg) for arg in args])

    def test_failure_preserves_input_and_no_partial_build(self):
        output = self.root / "my.inkpack"
        output.write_bytes(b"my original data")
        with self.assertRaises(ValueError), destination(output, file=True):
            self.fail()
        self.assertEqual(output.read_bytes(), b"my original data")
        with (
            self.assertRaisesRegex(RuntimeError, "incomplete"),
            destination(self.root / "new") as folder,
        ):
            (folder / "manifest.json").write_text("{}")
            raise RuntimeError("incomplete")
        self.assertEqual(list(self.root.iterdir()), [output])

    def test_write_to_card_without_links(self):
        output = self.root / "ok.inkpack"
        with (
            patch.object(Path, "hardlink_to", side_effect=OSError(errno.ENOTSUP, "no links")),
            destination(output, file=True) as path,
        ):
            path.write_bytes(b"model")
        self.assertEqual(output.read_bytes(), b"model")

    def test_resource_truncation_and_duplicates(self):
        stock_build(self.root)
        data = bytearray((self.root / "system_resources.pbpack").read_bytes())
        self.assertEqual(stock.unpack(data)[1], source_face(14))
        for bad in (b"", bytes(data[:-1]), bytes(stock.PAYLOAD)):
            with self.assertRaises(ValueError):
                stock.unpack(bad)
        struct.pack_into("<I", data, 28, 1)
        with self.assertRaises(ValueError):
            stock.unpack(data)

    def test_resource_crc_and_order(self):
        self.assertEqual(stock.resource_crc(b"123456789"), 0xAFF19057)
        self.assertEqual(stock.resource_crc(b"\xfe\xff\xfe\xff"), 0x0519B130)
        self.assertEqual(stock.resource_crc(b"\xfe\xff\xfe\xff\x88"), 0x495E02CA)
        stock_build(self.root)
        data = bytearray((self.root / "system_resources.pbpack").read_bytes())
        for offset in [4, 24, len(data) - 1]:
            copy = bytearray(data)
            copy[offset] ^= 1
            with self.assertRaisesRegex(ValueError, "CRC"):
                stock.unpack(copy)
        copy = bytearray(data)
        copy[12:28], copy[28:44] = data[28:44], data[12:28]
        with self.assertRaisesRegex(ValueError, "entry"):
            stock.unpack(copy)
        copy = bytearray(data)
        copy[16:28] = data[32:44]
        self.assertEqual(stock.unpack(copy)[1], stock.unpack(copy)[2])
        header = self.root / "pebble/resource/resource_version.auto.h"
        header.write_text(".crc = 0,\n.timestamp = 0\n")
        with self.assertRaisesRegex(ValueError, "firmware header"):
            stock.read_build(self.root)

    def test_extract_only_the_necessary_resources(self):
        stock_build(self.root)
        folder = self.root / "extracted"
        self.invoke("pebble", "extract", "--stock", self.root, "-o", folder)
        self.assertEqual(stock.board_name(folder), "flint")
        self.assertEqual(stock.read_fonts(folder), stock.read_fonts(self.root))
        self.assertEqual({f.name for f in folder.iterdir()}, {"stock.json", "fonts"})
        (folder / "fonts/GOTHIC_14.pbf").write_bytes(b"broken")
        with self.assertRaisesRegex(ValueError, "Changed stock"):
            stock.read_fonts(folder)

    def test_span_limits_and_pbf(self):
        self.assertEqual(spans(range(2049)), (2047 << 21, 2048))
        labels = from_pbf(source_face(14), 0)
        self.assertEqual(labels[33].rows(), (255, 33, 68, 222, 68, 255))
        with self.assertRaises(ValueError):
            from_pbf(bytes(10), 0)

    def test_reject_truncated_glyphs_before_padding(self):
        body = source_face(14)
        for short in (body[:8], body[:114], body[:-9], body[:-1]):
            with self.assertRaises(ValueError):
                from_pbf(short, 0)

    def test_short_routing_tables_cover_the_full_decoder_band(self):
        from freeinktype.pebble.system_projection import head, routing

        labels = {k: k * 11 for k in range(24)}
        seed, weights = routing(labels)
        words = [v for (v,) in struct.iter_unpack("<H", weights)]
        self.assertGreaterEqual(len(words), 320)
        for k, value in labels.items():
            start, mask = head(k, seed, len(words) // 32 - 9)
            actual = 0
            for i in range(mask.bit_length()):
                if mask >> i & 1:
                    actual ^= words[start + i]
            self.assertEqual(actual, value)

    def test_stock_oracle_is_independent_of_training_labels(self):
        from freeinktype.pebble.verify import compare_stock

        stock_build(self.root)
        fonts = stock.read_fonts(self.root)
        records = [
            item.export()
            for slot, size in enumerate([14, 18])
            for item in from_pbf(source_face(size), slot).values()
        ]
        path = self.root / "labels.bin"
        path.write_bytes(b"".join(records))
        compare_stock(path, fonts)
        altered = records[0][:-1] + b"\x00"
        for bad, error in (
            ([altered] + records[1:], "Changed"),
            (records[1:], "Missing"),
            (records + records[:1], "duplicate"),
            (records[:-1] + [records[-1][:-1]], "Incomplete"),
        ):
            path.write_bytes(b"".join(bad))
            with self.assertRaisesRegex(ValueError, error):
                compare_stock(path, fonts)

    def test_unusable_watch_targets(self):
        from freeinktype.pebble.system_labels import Label, validate_target

        slot = {"n": 1, "color": 0}
        glyph = Label(65, 1, 0, 8, 8, 0, 0, 8, bytes(8))
        validate_target("Fixture", slot, glyph)
        for bad in (
            replace(glyph, width=58, pixels=bytes(58)),
            replace(glyph, width=48, height=102, pixels=bytes(612)),
            replace(glyph, top=128),
            replace(glyph, advance=64),
            replace(glyph, pixels=bytes(7)),
            replace(glyph, color=1),
        ):
            with self.assertRaisesRegex(ValueError, r"Fixture U\+0041"):
                validate_target("Fixture", slot, bad)
        color = replace(glyph, color=1, pixels=b"\x08\0\x08\0" + bytes(8))
        slot["color"] = 1
        validate_target("Fixture", slot, color)
        with self.assertRaisesRegex(ValueError, "tinted"):
            validate_target("Fixture", slot, replace(color, height=9))

    def test_language_inputs_and_watch_limits(self):
        from freeinktype.pebble.catalog import validate_menu
        from freeinktype.pebble.pack_menus import gnu_hash_table
        from freeinktype.pebble.system_languages import Languages

        header = "Language: fr_FR\nProject-Id-Version: 1.0\n"
        good = {"": header, "Test": "é" * 512}
        validate_menu("fr_FR", good)
        for bad in [
            {"": header},
            {**good, "": " " * 380 + header},
            {**good, "": "Language: fr_FR\nProject-Id-Version: x\n"},
            {**good, "": header.replace("fr_FR", "es_ES")},
            {**good, "Test": "é" * 513},
        ]:
            with self.assertRaises(ValueError):
                validate_menu("fr_FR", bad)
        with self.assertRaises(ValueError):
            gnu_hash_table([""])
        (self.root / "menu-characters.txt").write_text("A")
        (self.root / "en_IL.pbl").write_bytes(b"not in the manifest")
        supplements = Languages({}, self.root, ["hebrew"], [14])
        with self.assertRaisesRegex(ValueError, "Missing validated"):
            supplements.pack("en_IL")

    def test_reference_inputs_checked_before_training(self):
        from freeinktype.replay import check_inputs

        with self.assertRaisesRegex(ValueError, "reference input"):
            check_inputs(self.root)

    def test_changed_pack_is_rejected(self):
        (self.root / "manifest.json").write_text(
            json.dumps({"languages": [{"locale": "fr_FR", "sha256": "0" * 64, "size": 3}]})
        )
        (self.root / "fr_FR.pbl").write_bytes(b"bad")
        with self.assertRaisesRegex(ValueError, "Invalid pack"):
            list(read_packs(self.root))

    @unittest.skipUnless(find_spec("torch"), "install the pebble extra for exact re-training")
    def test_watch_roundtrip(self):
        stock_build(self.root)
        target = self.root / "model"
        self.invoke("pebble", "train", "--stock", self.root, "--output", target)
        self.invoke("pebble", "verify", target, "--stock", self.root)
        self.assertFalse((target / "menus.bin").exists())
        self.assertEqual(json.loads((target / "labels.json").read_text())["stock_labels"], 384)
        from freeinktype.pebble.system_labels import RECORD
        from freeinktype.pebble.verify import check

        path = target / "labels.bin"
        labels = path.read_bytes()
        stride = RECORD.size + 6
        path.write_bytes(labels[:stride] + labels[:-stride])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            check(target)
        path.write_bytes(labels[:-1] + bytes([labels[-1] ^ 1]))
        with self.assertRaisesRegex(ValueError, "reference labels"):
            check(target)
        path.write_bytes(labels)
        (target / "experts.bin").write_bytes(b"bad")
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.invoke("pebble", "verify", target)

    def test_family_integrity(self):
        data = fixture.family(True)
        self.assertEqual(read_header(data), ["regular", "bold"])
        for bad in (data[:-1], data[:-1] + bytes([data[-1] ^ 1]), bytes(LIMIT + 1)):
            with self.assertRaises(ValueError):
                read_header(bad)

    def test_reader_profiles_are_reproducible(self):
        expected = {"small": 542550, "compact": 605142, "precision": 733526, "regional": 758526}
        for name in library.PROFILES:
            report = library.build(name, self.root / name, quiet=True)
            self.assertEqual(report["model_bytes"], expected[name])
            self.assertEqual(len(report["assets"]), 5 if name == "regional" else 4)
            self.assertEqual("HangulSerif.krp" in report["assets"], name == "regional")
            self.assertFalse((self.root / name / "hints").exists())
            self.assertTrue((self.root / name / "src/FreeInkNeuralData.inc").exists())
        stale = self.root / "small/src/stale.c"
        stale.write_text("void unused(void) {}")
        with self.assertRaisesRegex(ValueError, "Unexpected library inputs"):
            library.verify(self.root / "small")
        stale.unlink()
        weights = "data/Han.snet"
        (self.root / "small" / weights).write_bytes((self.root / "compact" / weights).read_bytes())
        with self.assertRaisesRegex(ValueError, "Changed library file"):
            library.verify(self.root / "small")

    def test_menu_and_pack_share_kerning_classes(self):
        class Source:
            def kern(self, letters):
                yield neural_pack.KERN_PAIR.pack(letters.index(65) + 1, letters.index(86) + 1, -20)

        sources = [Source(), None, None, None]
        codes = list(map(ord, "VÁAЖ"))
        classes, pairs = neural_pack.pair_data(sources, codes)
        self.assertEqual(classes, {65: 1, 86: 2, 193: 1})
        self.assertEqual(pairs, [b"\x01\x02\xec", b"", b"", b""])
        table = neural_pack.pair_table(sources, codes)
        self.assertEqual(table, neural_pack.encode_pairs(classes, pairs))
        self.assertEqual(table[5], 2)
        self.assertEqual(table[-3:], pairs[0])

    def test_hinted_menu_export(self):
        out = self.root / "menu"
        self.invoke("crosspoint", "build", "--hinted-ui", "-o", out)
        report = json.loads((out / "freeinktype.json").read_text())
        self.assertEqual(report["model_bytes"], 575028)
        self.assertEqual(report["assets"]["Menu.net"], 30112)
        self.assertEqual(report["assets"]["Menu.gpos"], 2366)
        library.verify(out)
        (out / "hints/Menu.net").write_bytes(b"invalid")
        with self.assertRaisesRegex(ValueError, "Changed library file: hints/Menu.net"):
            library.verify(out)

    def test_regional_profile_with_hinted_menus(self):
        out = self.root / "regional"
        self.invoke("crosspoint", "build", "--profile", "regional", "--hinted-ui", "-o", out)
        report = json.loads((out / "freeinktype.json").read_text())
        self.assertEqual(report["model_bytes"], 791004)
        self.assertEqual(report["assets"]["HangulSerif.krp"], 50088)
        self.assertIn("licenses/shared/NotoSerifKR.txt", report["files"])
        library.verify(out)

    def test_invalid_export_assets(self):
        manifest = self.root / "freeinktype.json"
        for assets in (None, [], "Menu.net"):
            manifest.write_text(json.dumps({"profile": "small", "assets": assets}))
            with self.assertRaisesRegex(ValueError, "Invalid library manifest"):
                library.verify(self.root)

    def test_neural_trainer_rejects_outline_filename(self):
        output = self.root / "Book.inkfont"
        with redirect_stderr(io.StringIO()) as errors, self.assertRaises(SystemExit):
            self.invoke("crosspoint", "train", "--regular", "Book.ttf", "-o", output)
        self.assertIn(".inkpack", errors.getvalue())
        self.assertFalse(output.exists())

    def test_neural_verifier_rejects_outline_filename(self):
        font = self.root / "Book.inkfont"
        font.write_bytes(fixture.family(True))
        with redirect_stderr(io.StringIO()) as errors, self.assertRaises(SystemExit):
            self.invoke("crosspoint", "verify", self.root, "--font", font)
        self.assertIn(".inkpack", errors.getvalue())

    def test_no_build_or_train_on_invalid_options(self):
        with redirect_stderr(io.StringIO()):
            for args in (
                ("build", "--profile", "unknown"),
                ("train", "--regular", "missing.ttf", "--scripts", "thai"),
            ):
                with self.assertRaises(SystemExit):
                    self.invoke("crosspoint", *args, "-o", self.root / "bad.inkpack")
        self.assertEqual(list(self.root.iterdir()), [])


if __name__ == "__main__":
    unittest.main()

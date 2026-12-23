"""Finding a new build's addresses and names, and choosing its lab; no game files needed."""
import hashlib
from pathlib import Path
import struct
import tempfile
import unittest
from unittest import mock

import numpy as np

from aov import paths, update
from aov.core import device
from aov.native import build

BL = lambda at, to: 0x94000000 | (to - at) // 4 & 0x3FFFFFF


class Build(unittest.TestCase):
    def test_branches_both_ways(self):
        words = np.array([BL(0x1000, 0x1008), 0xD503201F, BL(0x1008, 0x1000)], np.uint32)
        at, to = build.branches(words, 0x1000)
        self.assertEqual((at.tolist(), to.tolist()), ([0x1000, 0x1008], [0x1008, 0x1000]))

    def test_unscrambler_is_called_after_the_magic(self):
        words = np.full(64, 0xD503201F, np.uint32)
        words[8] = 0x72A00000 | 0xEAB1 << 5 | 9                      # movk w9, #0xeab1, lsl 16
        words[4], words[12], words[14] = BL(16, 200), BL(48, 128), BL(56, 128)
        self.assertEqual(build.Places(words.tobytes(), (0, 256)).unscramble(), [128])

    def test_every_field_path_can_be_split(self):
        for name, path in build.FIELDS.items():
            owner, _, field = path.partition("+")[0].split("/")[0].rpartition(".")
            self.assertTrue(owner.startswith("NucleusDrive."), name)
            self.assertRegex(field, r"^(\w+|<\w+>k__BackingField)$", name)

    def test_dump_listing(self):
        text = ("// Namespace: A.B\npublic class Child : Parent, IThing // TypeDefIndex: 1\n{\n\t// Fields\n"
                "\tprivate uint <Id>k__BackingField; // 0x24\n\tpublic int[] list; // 0x28\n\n\t// Methods\n"
                "\tpublic void Go(int a, bool b = True) { }\n}\n")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "dump.cs")
            path.write_text(text)
            fields, methods, base = build.read_dump(path)["A.B.Child"]
        self.assertEqual(fields, {"<Id>k__BackingField": 0x24, "list": 0x28})
        self.assertEqual((methods["Go"], base), (["int a, bool b = True"], "Parent"))


class Update(unittest.TestCase):
    def test_a_new_build_gets_its_own_lab(self):
        with tempfile.TemporaryDirectory() as folder:
            lab = Path(folder, "aov-lab-1.64.1.14")
            native = lab / "input/native"
            native.mkdir(parents=True)
            with mock.patch.multiple(paths, LAB=lab, NATIVE=native):
                phone = dict(name="1.65.1.2", md5=[hashlib.md5(b"new").hexdigest(), ""])
                self.assertEqual(update.choose_lab(phone), lab)                 # empty: fill it
                (native / "libil2cpp.so").write_bytes(b"old")
                self.assertEqual(update.choose_lab(phone), lab.with_name("aov-lab-1.65.1.2"))
                (native / "libil2cpp.so").write_bytes(b"new")
                self.assertEqual(update.choose_lab(phone), lab)

    def test_what_is_left_on_the_phone(self):
        skipped = [n for n in ("assetbundle", "Sound_DLC", "MallLua.pkg.bytes", "ILua_1.pkg.bytes", "puffer_res.eifs", "Ages", "Blueprint",
                               "Databin", "Behaviac.pkg.bytes", "SceneExport", "AILab_Model.pkg.bytes") if update.SKIPPED.fullmatch(n)]
        self.assertEqual(skipped, ["assetbundle", "Sound_DLC", "MallLua.pkg.bytes", "ILua_1.pkg.bytes", "puffer_res.eifs"])

    def test_batches_respect_count_and_size(self):
        rows = [(str(k), 60, 0) for k in range(5)]
        self.assertEqual([len(b) for b in device._batches(rows, count=3, size=1000)], [3, 2])
        self.assertEqual([len(b) for b in device._batches(rows, count=9, size=130)], [2, 2, 1])


if __name__ == "__main__":
    unittest.main()

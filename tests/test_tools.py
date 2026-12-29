"""What the toolkit does without programs of the system: fetching the tables, the ready-made machine code, the sheet of a draft."""
import hashlib
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest import mock
import zipfile

import numpy as np

from aov import paths
from aov.core import tools


class ToolsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.lab = Path(folder.name)
        self.enterContext(mock.patch.object(paths, "TOOLS", self.lab))

    def test_a_table_that_is_not_the_expected_one_is_not_kept(self):
        with mock.patch.object(tools, "fetched", lambda address, say: b"something else"), self.assertRaises(OSError):
            tools.get("tables", lambda line: None)
        self.assertEqual(list(self.lab.rglob("*.*")), [])
        right = [(address, hashlib.sha256(b"right").hexdigest(), file) for address, _, file in tools.TABLES]
        with mock.patch.object(tools, "TABLES", right), mock.patch.object(tools, "fetched", lambda address, say: b"right"):
            self.assertIsNone(tools.places()["tables"])
            tools.get("tables", lambda line: None)
            self.assertEqual(tools.places()["tables"], str(self.lab))

    def test_adb_is_unpacked_and_nothing_leaves_its_folder(self):
        pack = io.BytesIO()
        with zipfile.ZipFile(pack, "w") as out:
            for name in (f"platform-tools/adb{tools.machine.EXE}", "platform-tools/NOTICE.txt", "platform-tools/../../out.txt", "other/adb"):
                out.writestr(name, "x")
        with mock.patch.object(tools, "fetched", lambda address, say: pack.getvalue()):
            tools.get("adb", lambda line: None)
        self.assertEqual(sorted(str(f.relative_to(self.lab).as_posix()) for f in self.lab.rglob("*") if f.is_file()), ["platform-tools/NOTICE.txt", f"platform-tools/adb{tools.machine.EXE}"])
        self.assertFalse((self.lab.parent / "out.txt").exists())

    def test_the_machine_code_belongs_to_its_source(self):
        source = paths.REPO / "aov/native/libc_shim.c"
        self.assertEqual(json.loads(source.with_suffix(".json").read_text())["of"], hashlib.sha1(source.read_text(encoding="utf-8").encode()).hexdigest(),
                         "libc_shim.c was changed: compile it (vm.shim) and put .bin and .json beside it")

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
    def test_the_sheet_of_a_draft_holds_its_pictures(self):
        from PIL import Image
        from aov.scene.film import contact
        for n, grey in enumerate((40, 120, 200)):
            Image.fromarray(np.full((90, 160, 3), grey, np.uint8)).save(self.lab / f"{n * 7:05d}.png")
        contact(self.lab, self.lab / "sheet.jpg")
        sheet = np.asarray(Image.open(self.lab / "sheet.jpg").convert("L")).astype(int)
        self.assertEqual(sheet.shape, (360 * 5, 640 * 3))
        self.assertTrue(np.allclose([sheet[180, 320 + 640 * k] for k in range(3)], (40, 120, 200), atol=4))
        contact(self.lab / "none", self.lab / "other.jpg")
        self.assertFalse((self.lab / "other.jpg").exists())


if __name__ == "__main__":
    unittest.main()

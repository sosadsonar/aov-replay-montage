"""What happens when a render needs more memory than there is: only the render falls, and the window says why."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

from aov.core import machine

REPO = Path(__file__).parent.parent
APP = """
import json, os, sys, time
from PySide6.QtCore import QCoreApplication
from aov.core import machine
from aov.studio import work as place
from pathlib import Path
root = Path(sys.argv[1])
place.HOME, place.FILMS = root / "home", root / "films"
machine.all_memory = lambda: .3
machine.SPARE, machine.LEAST, machine.SWAP = 0, .3, 0                     # GB that something heavy may have here
if sys.argv[2] == "as before":
    machine.units = lambda: False
app = QCoreApplication([])
work = place.Work()
job = work.run("render", "x", ["eater"])
end = time.time() + 30
while work.jobs and time.time() < end:
    app.processEvents(); time.sleep(.02)
time.sleep(3)                                            # systemd ends the rest of a unit a moment later
(root / "told").write_text(json.dumps({"text": work._text, "jobs": len(work.jobs)}))
"""


class MemoryTests(unittest.TestCase):
    def test_a_heavy_command_stays_as_it_is_where_there_is_no_systemd(self):
        with mock.patch.object(machine, "units", lambda: False):
            self.assertEqual(machine.apart(["a", Path("b"), 3]), ["a", "b", "3"])

    def test_it_never_gets_the_last_of_the_memory(self):
        with mock.patch.object(machine, "units", lambda: True), mock.patch.object(machine, "all_memory", lambda: 32.0):
            words = machine.apart(["a"])
        self.assertIn("MemoryMax=29000000000", words)
        self.assertIn("OOMPolicy=continue", words)
        self.assertEqual(words[-2:], ["--", "a"])

    @unittest.skipUnless(machine.units(), "needs systemd of a user")
    def test_the_window_lives_on_when_linux_ends_the_render(self):
        """Unreal was once ended for its memory, and systemd ended the window and its terminal with it, because all of them stood in one unit."""
        def fate(how):
            with tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                (root / "eater.py").write_text("import time\nkept = []\nfor _ in range(90):\n    kept.append(bytearray(b'x') * 10_000_000)\n    time.sleep(.01)\ntime.sleep(20)\n")
                terminal = ["systemd-run", "--user", "--scope", "--quiet", "--collect", "-p", "OOMPolicy=stop", "-p", "MemoryMax=600M", "-p", "MemorySwapMax=0"]
                subprocess.run([*terminal, "--", sys.executable, "-c", APP, str(root), how], capture_output=True, timeout=90, cwd=REPO,
                               env={**os.environ, "PYTHONPATH": f"{REPO}{os.pathsep}{root}", "QT_QPA_PLATFORM": "offscreen"})
                return json.loads((root / "told").read_text()) if (root / "told").exists() else "ended with it"
        self.assertEqual(fate("as before"), "ended with it")            # or this test shows nothing
        self.assertEqual(fate("apart"), {"text": "no-memory", "jobs": 0})

    def test_what_is_new_is_brought_in_by_an_editor_of_its_own(self):
        """One that has brought in a shot keeps 6 GB for it; another one draws the pictures."""
        from aov.scene import film_unreal
        with tempfile.TemporaryDirectory() as folder:
            root, begun = Path(folder), []
            for name in ("a", "b"):
                (root / name).mkdir()
                (root / name / "stamp").write_text(name)

            def editor(words, **_):
                order = json.loads((root / "p/job.json").read_text())
                begun.append(("draws" if order["render"] else "brings", [s["name"] for s in order["shots"]]))
                Path(order["report"]).write_text('{"good": true, "notes": []}')
                return types.SimpleNamespace(returncode=0)
            (root / "p").mkdir()
            work = lambda *names: {"shots": [{"name": n, "folder": str(root / n)} for n in names], "render": True}
            with mock.patch.multiple(film_unreal, make_project=lambda film, lane: root / "p/x.uproject", editor=lambda film: "unreal"), \
                 mock.patch.object(film_unreal.Editor, "reach", lambda *_: None), mock.patch.object(film_unreal.subprocess, "run", editor):
                film_unreal.run({}, work("a"))
                film_unreal.run({}, work("a"))
                film_unreal.run({}, work("b"))
                (root / "a/stamp").write_text("changed")
                film_unreal.run({}, work("a", "b"))
        self.assertEqual(begun, [("brings", ["a"]), ("draws", ["a"]), ("draws", ["a"]), ("brings", ["b"]), ("draws", ["b"]), ("brings", ["a", "b"]), ("draws", ["a", "b"])])

    def test_an_editor_that_was_ended_for_its_memory_says_so(self):
        from aov.scene import film_unreal
        with tempfile.TemporaryDirectory() as folder, mock.patch.multiple(film_unreal, make_project=lambda film, lane: Path(folder) / "x.uproject", editor=lambda film: "unreal"), \
             mock.patch.object(film_unreal.Editor, "reach", lambda *_: None), mock.patch.object(film_unreal.subprocess, "run", lambda *_, **__: types.SimpleNamespace(returncode=-9)), \
             self.assertRaises(SystemExit) as end:
            film_unreal.run({}, {"shots": [], "render": True})
        self.assertEqual(str(end.exception), film_unreal.FULL)


if __name__ == "__main__":
    unittest.main()

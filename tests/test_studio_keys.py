"""The keys of the window: which one does what, giving one to something else, and the page of the settings where that is done."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

READY = importlib.util.find_spec("PySide6")


class Kept:
    """As much of Work as the keys need."""
    def __new__(cls, keys=None):
        from PySide6.QtCore import QObject

        class Work(QObject):
            saved = 0
            kept = {} if keys is None else {"keys": keys}

            def keep(self):
                self.saved += 1
        return Work()


@unittest.skipUnless(READY, "needs PySide6")
class KeysTests(unittest.TestCase):
    def setUp(self):
        from PySide6.QtCore import Qt
        self.K, self.M = Qt.Key, Qt.KeyboardModifier

    def keys(self, kept=None):
        from aov.studio.keys import Keys
        self.work = Kept(kept)
        return Keys(self.work)

    def press(self, keys, key, *held):
        return keys.means(key.value, sum(h.value for h in held))

    def test_no_key_does_two_things(self):
        from aov.studio.keys import ACTIONS
        every = [k for _, keys in ACTIONS.values() for k in keys]
        self.assertEqual(len(every), len(set(every)))

    def test_they_start_as_in_after_effects(self):
        keys, K, M = self.keys(), self.K, self.M
        for what, *how in (("play", K.Key_Space), ("forward", K.Key_PageDown), ("back", K.Key_PageUp, M.ShiftModifier), ("start", K.Key_Home), ("split", K.Key_D, M.ControlModifier, M.ShiftModifier),
                           ("beat", K.Key_Asterisk, M.KeypadModifier), ("beat", K.Key_Asterisk, M.ShiftModifier), ("undo", K.Key_Z, M.ControlModifier), ("redo", K.Key_Z, M.ControlModifier, M.ShiftModifier),
                           ("from", K.Key_B), ("to", K.Key_N), ("earlier", K.Key_J), ("later", K.Key_K), ("full", K.Key_QuoteLeft), ("closer", K.Key_Equal), ("export", K.Key_M, M.ControlModifier),
                           ("", K.Key_Shift, M.ShiftModifier), ("", K.Key_B, M.ControlModifier), ("", K.Key_Q)):
            self.assertEqual(self.press(keys, *how), what, how)

    def test_a_key_taken_from_something_else_is_exchanged(self):
        keys, K = self.keys(), self.K
        self.assertEqual(keys.put("loop", K.Key_G.value, 0), {"done": True, "lost": "grid"})
        self.assertEqual((self.press(keys, K.Key_G), self.press(keys, K.Key_L)), ("loop", "grid"))
        self.assertEqual(keys.put("grid", K.Key_M.value, 0), {"done": True, "lost": "beat"})       # that has another one left
        self.assertEqual((self.press(keys, K.Key_M), self.press(keys, K.Key_Asterisk), self.press(keys, K.Key_L)), ("grid", "beat", ""))
        self.assertTrue(all(keys.table().values()))
        self.assertEqual(self.work.kept["keys"], {"loop": ["G"], "grid": ["M"], "beat": ["*"]})
        keys.reset()
        self.assertEqual((self.press(keys, K.Key_G), self.work.kept["keys"]), ("grid", {}))

    def test_what_cannot_be_given_changes_nothing(self):
        keys, K = self.keys(), self.K
        for key in (K.Key_Shift, K.Key_Escape, K.Key_Return, K.Key_Tab):
            self.assertEqual(keys.put("loop", key.value, 0), {})
        self.assertEqual(self.work.saved, 0)

    def test_settings_that_cannot_be_read_are_left_aside(self):
        for kept in ([], {"loop": "G", "grid": [], "play": [3], "what": ["G"]}):
            keys = self.keys(kept)
            self.assertEqual((self.press(keys, self.K.Key_L), self.press(keys, self.K.Key_G), self.press(keys, self.K.Key_Space)), ("loop", "grid", "play"))

    def test_they_are_chosen_in_the_settings(self):
        with tempfile.TemporaryDirectory() as folder:
            done = subprocess.run([sys.executable, "-c", """
import json, os, sys, time
from pathlib import Path
from PySide6.QtCore import QMetaObject, QObject, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from aov.studio import work as place
root = Path(sys.argv[1])
place.HOME, place.FILMS = root / "home", root / "films"
for n in range(20):
    (place.FILMS / f"f{n}").mkdir(parents=True)
    (place.FILMS / f"f{n}/f{n}.aovm").write_text(json.dumps({"title": f"f{n}", "shots": []}))
QQuickStyle.setStyle("Basic")
app = QGuiApplication(sys.argv[:1])
from aov.studio.app import window
engine, work, bench = window(start=False)
top = engine.rootObjects()[0]
def wait(seconds):
    end = time.time() + seconds
    while time.time() < end: app.processEvents()
def find(name, item=None):
    item = item or top.contentItem()
    return item if item.objectName() == name else next((f for c in item.childItems() if (f := find(name, c))), None)
click = lambda name: (QMetaObject.invokeMethod(find(name), "clicked"), wait(.3))
wait(.5)
lately = find("lately")
films = [lately.property("count"), 90 <= lately.height() < 20 * 30]
click("gear"); click("tab_keys"); click("key_play")
QTest.keyClick(top, Qt.Key.Key_O, Qt.KeyboardModifier.ControlModifier)       # had been "open a project", which must not happen now
wait(.2)
kept = work.kept.get("keys")
click("key_back"); QTest.keyClick(top, Qt.Key.Key_Escape); wait(.2)          # does not want another key after all
same, page = work.kept.get("keys") == kept, find("keyList") is not None
QTest.keyClick(top, Qt.Key.Key_Escape); wait(.4)
print(json.dumps({"films": films, "kept": kept, "same": same, "page": page, "shut": not top.findChild(QObject, "settings").property("opened"), "file": json.loads((place.HOME / "state.json").read_text())["keys"] == kept}), flush=True)
os._exit(0)
""", folder], capture_output=True, text=True, timeout=90, cwd=Path(__file__).parent.parent, env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONPATH": str(Path(__file__).parent.parent)})
        rows = [line for line in done.stdout.splitlines() if line.startswith("{")]
        self.assertTrue(rows, done.stderr[-2500:])
        self.assertEqual(json.loads(rows[-1]), {"films": [20, True], "kept": {"play": ["Ctrl+O"], "open": ["Space"]}, "same": True, "page": True, "shut": True, "file": True})
        for word in ("TypeError", "ReferenceError", "Cannot assign"):
            self.assertNotIn(word, done.stderr)


if __name__ == "__main__":
    unittest.main()

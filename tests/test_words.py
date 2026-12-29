"""The texts of the app: complete in every language, none left in the code, put together as the languages want it."""
import os
from pathlib import Path
import unittest

from aov.core import words


class WordsTests(unittest.TestCase):
    def test_every_language_is_complete_and_no_text_is_in_the_code(self):
        self.assertEqual(list(words.problems()), [])

    def test_a_shot_somebody_named_keeps_its_name(self):
        self.assertEqual(words.ready_made("3-duel"), "shot.duel")
        self.assertEqual(words.ready_made("my shot"), "my shot")

    def test_parameters(self):
        self.assertEqual(words.parameters("{n, plural, one {# shot} other {# shots}}, {seconds} s"), ({"n", "seconds"}, {"n": {"one", "other"}}))


class LookTests(unittest.TestCase):
    """The same rules in Look.qml, which is what the window uses."""
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        try:
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QGuiApplication
            from PySide6.QtQml import QQmlComponent, QQmlEngine
        except ImportError:
            raise unittest.SkipTest("needs PySide6")
        cls.app = QGuiApplication.instance() or QGuiApplication([])
        cls.engine = QQmlEngine()
        cls.part = part = QQmlComponent(cls.engine)              # kept, or what it made goes with it
        part.setData(b'import QtQuick\nQtObject { property var words; property var ask; onWordsChanged: Look.words = words\n'
                     b'readonly property var said: ask ? ask.map((a) => a[0] === "minutes" ? Look.minutes(a[1]) : Look.t(a[0], a[1])) : [] }', QUrl.fromLocalFile(str(words.SCREENS / "Test.qml")))
        cls.look = part.create()
        assert cls.look, part.errorString()

    def test_look(self):
        self.look.setProperty("words", {"a.many": "{n, plural, =0 {none} one {# hit is} other {# hits are}} off, {who}", "a.plain": "Plain", "common.seconds": "{n} s", "common.minutes": "{n} min"})
        self.look.setProperty("ask", [*(["a.many", {"n": n, "who": "A"}] for n in (0, 1, 3)), ["a.plain", {}], ["my shot", {}], ["minutes", 40], ["minutes", 130]])
        said = self.look.property("said")
        said = said.toVariant() if hasattr(said, "toVariant") else said
        self.assertEqual(said, ["none off, A", "1 hit is off, A", "3 hits are off, A", "Plain", "my shot", "40 s", "2 min"])


if __name__ == "__main__":
    unittest.main()

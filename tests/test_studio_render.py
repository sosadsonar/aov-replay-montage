"""The render screen: one line above the list that counts for the ticked shots, or for all; and the pages of the settings."""
import json
import unittest

from tests import test_studio_bench as bench             # not its class by name, or its tests would run here again

READY, SHOWN = bench.READY, bench.SHOWN


@unittest.skipUnless(READY, "needs OpenCV, PySide6, ffmpeg and the skill highlight-montage")
class RenderTests(unittest.TestCase):
    setUp, run_ = bench.BenchTests.setUp, bench.BenchTests.run_

    def test_the_line_above_the_list_counts_for_the_ticked_shots(self):
        told = self.run_(SHOWN + """
from PySide6.QtCore import QMetaObject, QPoint, QPointF, Qt
from PySide6.QtTest import QTest
from aov.scene import film_raw
def find(name, item=None):
    item = item or top.contentItem()
    return item if item.objectName() == name else next((f for c in item.childItems() if (f := find(name, c))), None)
rows, rendered = [f"c{n}" for n in range(3)], []         # the shots of the film that is open
film = {"fps": 30, "shots": [{"name": n} for n in rows]}
def renders():
    told = {s["name"]: s for s in film["shots"]}
    return [{"name": n, "n": k + 1, "says": n, "long": 2., "state": "none", "done": 0, "count": 60, "fps": 30, "folder": "", "ending": "", "light": "", "sketched": 0, "stamp": "0", "cost": 60., "there": True, "real": 0,
             "hands": [], "mine": False, "own_": False, "own_folder": "", "shift": 0, "raw_fps": 30, "wants": film_raw.rate(film, told[n]), "chosen": told[n].get("raw", {}).get("fps") or film.get("raw", {}).get("fps") or 0} for k, n in enumerate(rows)]
kind = type(work)
kind.get_renders.__code__ = (lambda self: self.renders_()).__code__
work.renders_ = renders
kind.render.__code__ = (lambda self, names: self.rendered_(names)).__code__
work.rendered_ = lambda names: rendered.append(list(names))
work._mode, work._step = "match", "build"
work.opened.emit(); work.steered.emit(); work.rendered.emit()
wait(lambda: find("every"), 5); wait(lambda: False, .4)
def screen():
    item = find("every")
    while item.property("ticked") is None: item = item.parentItem()
    return item
s = screen()
var = lambda name: (lambda v: v.toVariant() if hasattr(v, "toVariant") else v)(s.property(name))
def press(n, held=Qt.KeyboardModifier.NoModifier):
    spot = find("list").mapToScene(QPointF(300, 0))
    high = find("list").property("tall") + 36
    QTest.mouseClick(top, Qt.MouseButton.LeftButton, held, QPoint(int(spot.x()), int(spot.y() + n * high + 40))); wait(lambda: False, .1)
def choose(fps):
    film_raw.choose(film, fps or None, var("ticked")); work.rendered.emit(); wait(lambda: False, .1)
state = lambda: [var("ticked"), var("common"), [r["wants"] for r in renders()]]
out = [state()]
choose(60); out.append(state())                          # nothing ticked: all of them
press(0); press(1, Qt.KeyboardModifier.ControlModifier); out.append(var("ticked"))
choose(120); out.append(state())
press(2, Qt.KeyboardModifier.ShiftModifier); out.append(state())
choose(0); out.append(state())                           # back to the app; the others keep 60
QMetaObject.invokeMethod(find("render"), "clicked")
QMetaObject.invokeMethod(find("every"), "clicked"); wait(lambda: False, .1); out.append(var("ticked"))
QMetaObject.invokeMethod(find("every"), "clicked"); wait(lambda: False, .1); out.append(var("ticked"))
QMetaObject.invokeMethod(find("render"), "clicked")
print(json.dumps({"out": out, "rendered": rendered}), flush=True)
os._exit(0)
""")
        every = ["c0", "c1", "c2"]
        self.assertEqual(told["out"], [[[], 0, [30] * 3], [[], 60, [60] * 3], ["c1"], [["c1"], 120, [60, 120, 60]], [["c1", "c2"], -1, [60, 120, 60]], [["c1", "c2"], 0, [60, 30, 30]], every, []])
        self.assertEqual(told["rendered"], [["c1", "c2"], every])

    def test_the_pages_of_the_settings_slide_under_their_tabs(self):
        told = self.run_(SHOWN + """
from PySide6.QtCore import QMetaObject
def find(name, item=None):
    item = item or top.contentItem()
    return item if item.objectName() == name else next((f for c in item.childItems() if (f := find(name, c))), None)
click = lambda name: QMetaObject.invokeMethod(find(name), "clicked")
click("gear"); wait(lambda: False, .6)
out, high = [], find("slide").parentItem().height()
for name in ("look", "keys", "app", "look"):
    click("tab_" + name); wait(lambda: False, .5)
    tab, line = find("tab_" + name), find("tabLine", find("tab_" + name).parentItem().parentItem())
    out.append([round(find("slide").x() / find("slide").parentItem().width(), 2), abs(line.x() - tab.x()) < 1 and abs(line.width() - tab.width()) < 1, find("slide").parentItem().height() == high])
print(json.dumps({"out": out}), flush=True)
os._exit(0)
""")
        self.assertEqual(told["out"], [[0, True, True], [-1, True, True], [-2, True, True], [0, True, True]])


if __name__ == "__main__":
    unittest.main()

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

    def test_no_words_lie_on_one_another(self):
        """The list as narrow and as wide as it gets, in every language, with every state a shot can have and a time of more than an hour on the button."""
        told = self.run_(SHOWN + """
from PySide6.QtCore import QRectF
states, chosen = ["none", "part", "old", "no scene", "queue", "ready", "render", "final", "own"], []
def renders():
    return [{"name": f"c{n}", "n": n + 1, "says": ("At eye level", "Over the shoulder", "Face to face")[n % 3], "long": 12.9, "state": s, "done": 100, "count": 387, "fps": 30, "folder": "", "ending": "", "light": "", "sketched": 0, "stamp": "0", "cost": 1000., "there": True, "real": 0,
             "hands": [], "mine": False, "own_": False, "own_folder": "", "shift": 0, "raw_fps": 30, "wants": (120, 30)[n % 2], "chosen": chosen[0] if chosen[0] >= 0 else n % 2 * 30} for n, s in enumerate(states)]
kind = type(work)
kind.get_renders.__code__ = (lambda self: self.renders_()).__code__
work.renders_ = renders
def all_(item):
    if item.isVisible() and item.opacity() > .01:
        yield item
        for child in item.childItems(): yield from all_(child)
def screen():
    return next(i for i in all_(top.contentItem()) if i.property("ticked") is not None and i.property("widest") is not None)
def boxes(item, limit, out):                             # words by their ink, buttons whole; what stands in a button belongs to it
    if not item.isVisible() or item.opacity() < .01: return
    here = item.mapRectToScene(QRectF(0, 0, item.width(), item.height()))
    if item.inherits("QQuickText"):
        if item.property("text"): out.append((item.property("text"), QRectF(here.x(), here.y() + 4, min(here.width(), item.property("contentWidth")), here.height() - 8).intersected(limit)))
        return
    if item.inherits("QQuickButton"):
        out.append(("[" + (item.property("text") or item.property("icon_") or "") + "]", here.intersected(limit))); return
    if item.clip(): limit = limit.intersected(here)
    for child in item.childItems(): boxes(child, limit, out)
chosen[:] = [0]
work._mode, work._step = "match", "build"
work.opened.emit(); work.steered.emit(); work.rendered.emit()
wait(lambda: False, .5)
found, count, rows = {}, 0, set()
for wide in (1100, 1440, 1840):
    top.resize(wide, 1100)
    for tongue in ("en", "vi", "zh-TW"):
        work.lang = tongue
        for side in (340, 420, 9999):                    # the column at the right; 9999: as far as it can be pulled, which leaves 380 for the list
            for fps in (0, 60, -1):                      # by itself, chosen, and different from shot to shot
                for ticked in ([], ["c0", "c1"]):
                    chosen[0] = fps
                    s = screen(); s.setProperty("side", side); s.setProperty("ticked", ticked); work.rendered.emit(); wait(lambda: False, .06)
                    out = []
                    boxes(s, QRectF(0, 0, top.width(), top.height()), out)
                    out = [(t, b) for t, b in out if b.width() > 1 and b.height() > 1]
                    count += len(out)
                    rows.add(sum(t.strip().startswith(tuple(f"{n} " for n in range(1, 10))) for t, _ in out) >= 9)
                    bad = [[a, b] for k, (a, p) in enumerate(out) for b, q in out[k + 1:] if (i := p.intersected(q)).width() > 1 and i.height() > 1]
                    if bad: found[f"{tongue} {wide} {side} {fps} {len(ticked)}"] = bad[:3]
print(json.dumps({"found": found, "looked": count > 3000, "rows": list(rows)}), flush=True)
os._exit(0)
""")
        self.assertEqual(told, {"found": {}, "looked": True, "rows": [True]})

    def test_rendered_pictures_are_seen_while_they_play(self):
        """Pictures as heavy as those of Unreal, which take longer to be read than they are shown. They are looked at on the screen of the player, for the number of the picture went on when nothing moved."""
        import cv2
        import numpy as np
        noise = np.random.default_rng(1).integers(0, 60, (1080, 1920, 3), np.uint8)
        for folder, low in (("app", 0), ("mine", 100)):
            (self.root / folder).mkdir()
            for n in range(24):
                cv2.imwrite(str(self.root / folder / f"{n:05d}.png"), noise + np.uint8(low + 4 * n), [cv2.IMWRITE_PNG_COMPRESSION, 1])
        (self.root / "app/00005.png").write_bytes(b"broken")      # must not hold up the rest
        told = self.run_(SHOWN + """
from PySide6.QtCore import QMetaObject
mine = [False]
place = lambda name: place_.fromLocalFile(str(root / name)).toString()
from PySide6.QtCore import QUrl as place_
def renders():
    return [{"name": "c0", "n": 1, "says": "c0", "long": .8, "state": "own" if mine[0] else "final", "done": 24, "count": 24, "fps": 30, "folder": place("app"), "ending": ".png", "light": "", "sketched": 0, "stamp": "0", "cost": 0., "there": True, "real": 24,
             "hands": [], "mine": mine[0], "own_": mine[0], "own_folder": place("mine"), "shift": 0, "raw_fps": 30, "wants": 30, "chosen": 0}]
kind = type(work)
kind.get_renders.__code__ = (lambda self: self.renders_()).__code__
work.renders_ = renders
work._mode, work._step = "match", "build"
work.opened.emit(); work.steered.emit(); work.rendered.emit()
wait(lambda: False, .5)
def all_(item):
    yield item
    for child in item.childItems(): yield from all_(child)
reel = next(i for i in all_(top.contentItem()) if i.metaObject().className().startswith("Reel_"))
rolls = [i for i in all_(reel) if i.metaObject().className().startswith("Roll_")]
seen = [[], []]
def watch(k, roll):
    screen = next(i for i in all_(roll) if i.inherits("QQuickVideoOutput"))
    def came(frame):
        c = frame.toImage().pixelColor(640, 360).red() if frame.isValid() else -1
        seen[k].append([screen.isVisible(), c])
    sink = screen.property("videoSink"); sink.videoFrameChanged.connect(came); return sink
sinks = [watch(k, roll) for k, roll in enumerate(rolls)]
click = lambda: QMetaObject.invokeMethod(reel, "toggle")
def play(seconds):
    for rows in seen: rows.clear()
    click(); wait(lambda: False, seconds)
    moved = [len({c for _, c in rows}) for rows in seen]
    click(); return moved
first = play(3)
wait(lambda: False, .6)
stands = [reel.property("playing"), rolls[0].property("held").endswith("%05d.png" % reel.property("at"))]
mine[0] = True; work.rendered.emit(); reel.setProperty("both", True); wait(lambda: False, .5)
print(json.dumps({"first": first, "stands": stands, "both": play(3)}), flush=True)
os._exit(0)
""")
        self.assertGreater(told["first"][0], 12)         # it was none; pictures next to one another may look alike in the middle
        self.assertEqual(told["first"][1], 0)            # the own version is not read for nothing
        self.assertEqual(told["stands"], [False, True])
        self.assertGreater(min(told["both"]), 12)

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

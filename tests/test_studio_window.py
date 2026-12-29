"""Is every line of the window on the screen: no text without its feet, at a scale such as 133 % and in every language?"""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).parent.parent
START = """
import json, os, subprocess, sys, time
from pathlib import Path
import numpy as np
root = Path(sys.argv[1])
from aov.studio import app as studio                     # says before Qt starts who draws the frame
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtQuickControls2 import QQuickStyle
from aov.studio import work as place
place.HOME, place.FILMS = root / "home", root / "films"  # nothing of the person who runs the tests
place.Work.prepare = lambda self: None                   # and no work of an hour
QQuickStyle.setStyle("Basic")
app = QGuiApplication(sys.argv[:1])
engine, work, bench = studio.window(str(root / "film.json"), 1, start=False)
top = engine.rootObjects()[0]
def wait(seconds):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents(); time.sleep(.002)
kills = [{"at": 20. * n + 9, "by": n % 2, "who": 1 - n % 2, "place": [n, n]} for n in range(30)]
fight = lambda n, k: {"number": n + 1, "start": k["at"] - 7, "end": k["at"] + 4, "kind": ("solo", "small", "team")[n % 3], "people": [n % 3 + 1, 2], "who": [0, 1], "blows": [k] if n >= 24 else [],
                      "multi": None, "score": [1, 0], "ready": False, "main": n % 2, "low": [] if n < 24 else [[1, .123]], "kills": [k] if n < 24 else []}
work.told = {"1": {"length": 610., "heroes": [{"name": "Triệu Vân", "skin": 0, "camp": 1}, {"name": "Nguyệt Tộc", "skin": 0, "camp": 2}], "kills": kills[:24],
                   "fights": [fight(n, k) for n, k in enumerate(kills)]}}
def fights():
    work.select("1"); work.enter(); wait(.6)
"""
FILM = {"title": "t", "match": "1", "size": [1920, 1080], "fps": 30, "cast": {"hero": "A", "foe": "B"}, "shots": [
    {"name": name, "clip": "none", "fight": 1, "span": [a, a + 2], "camera": [{"at": t, "on": ["A"], "yaw": 0, "pitch": 10, "distance": 8, "fov": 45} for t in (a, a + 2)]}
    for name, a in (("1-hero", 10), ("2-kill", 12))]}


class WindowTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "film.json").write_text(json.dumps({**FILM, "folder": str(self.root)}))

    def told(self, command, **env):
        done = subprocess.run(command, capture_output=True, text=True, timeout=150, cwd=HERE, env={**os.environ, "PYTHONPATH": str(HERE), "AOV_LAB": str(self.root / "lab"), **env})
        rows = [line for line in done.stdout.splitlines() if line.startswith("{")]
        self.assertTrue(rows, (done.stdout + done.stderr)[-2500:])
        return json.loads(rows[-1])

    @unittest.skipUnless(importlib.util.find_spec("PySide6"), "needs PySide6")
    def test_no_text_is_cut_in_any_language(self):
        """Not by what holds it, nor by the edge of the window; what ends in dots says so itself."""
        told = self.told([sys.executable, "-c", START + """
from PySide6.QtCore import QMetaObject, QRectF
from PySide6.QtQml import QQmlExpression
def asked(item):                                         # Python cannot read these kinds
    said = QQmlExpression(engine.rootContext(), item, "[elide === 3, horizontalAlignment === 2 ? 1 : horizontalAlignment === 4 ? .5 : 0, verticalAlignment === 64 ? 1 : verticalAlignment === 128 ? .5 : 0]").evaluate()[0]
    return said.toVariant() if hasattr(said, "toVariant") else said
def cut(item, limit, out):
    if not item.isVisible() or item.opacity() < .01:
        return
    here = item.mapRectToScene(QRectF(0, 0, item.width(), item.height()))
    kind = item.metaObject().className()
    if item.inherits("QQuickText") and item.property("text") and (how := asked(item))[0]:
        _, side, up = how
        wide, high = item.property("contentWidth"), item.property("contentHeight")
        ink = QRectF(here.x() + (here.width() - wide) * side, here.y() + (here.height() - high) * up + 2, wide, high - 4)        # a line is a little higher than its letters
        if not limit.adjusted(-1, -1, 1, 1).contains(ink) and limit.intersects(here.united(ink)):
            out.append(item.property("text")[:40])
    if kind.startswith("QQuickFlickable") or item.inherits("QQuickFlickable"):
        limit = QRectF(-1e5, -1e5, 2e5, 2e5)             # one scrolls to the rest of it
    elif item.clip():
        limit = limit.intersected(here)
    for child in item.childItems():
        cut(child, limit, out)
def by(name, item=None):
    item = item or top.contentItem()
    return item if item.objectName() == name else next(filter(None, (by(name, child) for child in item.childItems())), None)
found = {}
def look(name):
    wait(.3)
    out = []
    cut(top.contentItem(), QRectF(0, 0, top.width(), top.height()), out)
    if out:
        found[work.lang + " " + name + " " + str(top.width())] = out
for wide, high in ((1440, 860), (1100, 680)):
    top.resize(wide, high)
    for tongue in ("en", "vi", "zh-TW"):
        work.lang = tongue
        for step in ("match", "shots", "build", "edit"):
            if step in work.get_steps():
                work.go(step); look(step)
        for tab in ("move", "fine"):
            work.go("shots"); by("shots").setProperty("tab", tab); look("shots " + tab)
        by("shots").setProperty("tab", "angle")
        for key in ("again", "gear"):                    # what they open lies over the window
            by(key).setProperty("enabled", True)
            QMetaObject.invokeMethod(by(key), "clicked"); look(key); QMetaObject.invokeMethod(by(key), "clicked"); wait(.3)
        fights(); look("fight")
        work.go("match")
        for root in (True, False):                       # a replay without the files of the game
            work.lacks = {"files": ["libil2cpp.so", "global-metadata.dat", "Resources"], "phone": root}
            work.listed.emit(); look("bare")
        work.lacks = {"files": [], "phone": False}
        work.found = [{"name": name, "path": "/x" if name == "ffmpeg" else "", "get": name in ("adb", "tables"), "page": ""} for name in ("adb", "tables", "ffmpeg", "blender", "unreal")]
        work.listed.emit()
        settings = by("gear"); QMetaObject.invokeMethod(settings, "clicked"); wait(.3)
        QMetaObject.invokeMethod(by("tab_app"), "clicked"); wait(.4); look("tools"); QMetaObject.invokeMethod(by("tab_look"), "clicked"); QMetaObject.invokeMethod(settings, "clicked"); wait(.3)
print(json.dumps({"cut": found}), flush=True)
os._exit(0)
""", str(self.root)], QT_QPA_PLATFORM="offscreen")
        self.assertEqual(told, {"cut": {}})

    @unittest.skipUnless(importlib.util.find_spec("PySide6"), "needs PySide6")
    def test_settings_stand_in_straight_columns(self):
        """Every key is as wide as the next one, whatever stands on it, and what stands at the right of a line ends where the line ends."""
        told = self.told([sys.executable, "-c", START + """
from PySide6.QtCore import QMetaObject
def all_(item, test):
    return [*([item] if test(item) else []), *(x for child in item.childItems() for x in all_(child, test))]
whole = top.contentItem().parentItem() or top.contentItem()
by = lambda name: all_(whole, lambda i: i.objectName() == name)[0]
click = lambda name: (QMetaObject.invokeMethod(by(name), "clicked"), wait(.4))
place = lambda i: (round(i.mapToItem(whole, 0, 0).x(), 2), round(i.width(), 2), round(i.height(), 2))
work.found = [{"name": name, "path": "/x" if name in ("adb", "ffmpeg") else "", "get": name in ("adb", "tables"), "page": ""} for name in ("adb", "tables", "ffmpeg", "blender", "unreal")]
work.keys_.put("loop", 0x01000017, 0x0E000000)           # Ctrl+Alt+Shift+PgDown: as long as they get
top.resize(1440, 860); click("gear"); work.listed.emit()
out = {}
for tongue in ("en", "vi", "zh-TW"):
    work.lang = tongue
    click("tab_keys"); keys = by("keyList"); chips, cut = {}, set()
    for down in range(0, int(keys.property("contentHeight")), 200):
        keys.setProperty("contentY", down); wait(.1)
        for chip in all_(keys, lambda i: i.objectName().startswith("key_") and i.isVisible()):
            chips[chip.objectName()] = place(chip)
            cut |= {t.property("text") for t in all_(chip.parentItem(), lambda i: i.property("text") and i.property("truncated") and i.isVisible())}
    click("key_" + "loop" if chips and all_(keys, lambda i: i.objectName() == "key_loop") else next(iter(chips)))
    chips["asks"] = next(place(c) for c in all_(keys, lambda i: i.objectName().startswith("key_") and i.isVisible()))
    click("tab_app"); wait(.4)
    ends = set()
    for seat in all_(whole, lambda i: i.objectName() == "seat" and i.isVisible()):
        line = place(seat.parentItem())
        inks = [i for i in all_(seat, lambda i: i.isVisible() and i.opacity() > 0 and (i.property("text") and i.inherits("QQuickText") or i.inherits("QQuickRectangle") and i.width() == 16))]
        ends.add(round(max(sum(place(i)[:2]) for i in inks) - sum(line[:2])))
    out[tongue] = {"keys": len(chips) - 1, "sizes": len(set(chips.values())), "cut": sorted(cut), "ends": sorted(ends)}
print(json.dumps(out), flush=True)
os._exit(0)
""", str(self.root)], QT_QPA_PLATFORM="offscreen")
        from aov.studio.keys import ACTIONS
        self.assertEqual(told, {tongue: {"keys": len(ACTIONS), "sizes": 1, "cut": [], "ends": [0]} for tongue in ("en", "vi", "zh-TW")})

    @unittest.skipUnless(importlib.util.find_spec("PySide6"), "needs PySide6")
    def test_what_lies_in_another_lies_in_its_middle(self):
        """The ring round a chosen circle, the number in it, and the kills between their brackets. In several windows, for half a pixel is lost at some sizes only."""
        told = self.told([sys.executable, "-c", START + """
def all_(item, test):
    return [*([item] if test(item) else []), *(x for child in item.childItems() for x in all_(child, test))]
def off(item, up=True):                                  # how far its middle is from that of what holds it
    held = item.parentItem()
    return max(abs(item.x() + item.width() / 2 - held.width() / 2), abs(item.y() + item.height() / 2 - held.height() / 2) if up else 0)
for n, f in enumerate(work.told["1"]["fights"]):         # circles and columns of many sizes
    f["acts"] = [[f["start"] + k * .1, 0, 3, 1, .2] for k in range(n)]
    f["kills"] = [{**k, "at": k["at"] + more} for k in f["kills"] for more in ((0, n % 7) if n % 3 else (0,))]
fights()
wrong, count = [], []
for wide, high in ((1100, 680), (1367, 771), (1440, 860), (1693, 951), (1920, 1200)):
    top.resize(wide, high); work.choose(list(range(1, 25)), False); wait(.2); work.choose(list(range(1, 25)), True); wait(.5)
    things = all_(top.contentItem(), lambda i: i.isVisible() and (i.objectName() in ("ring", "part") or i.parentItem() and i.parentItem().objectName().startswith("fight ") and i.property("text")))
    count.append([sum(i.objectName() == name for i in things) for name in ("ring", "part", "")])
    wrong += [[wide, i.objectName() or "number", i.parentItem().objectName(), round(off(i, i.objectName() != "part"), 2)] for i in things if off(i, i.objectName() != "part") > .01]
print(json.dumps({"wrong": wrong[:8], "count": count}), flush=True)
os._exit(0)
""", str(self.root)], QT_QPA_PLATFORM="offscreen")
        self.assertEqual(told, {"wrong": [], "count": [[48, 24, 24]] * 5})        # two rings to a circle: the one that stays and the one that opens

    @unittest.skipUnless(importlib.util.find_spec("PySide6"), "needs PySide6")
    def test_fights_are_circles_the_shots_grow_out_of(self):
        """Their size says how fierce they were, none lies on another, every number can be read; and there and back it goes through those that are chosen."""
        told = self.told([sys.executable, "-c", START + """
from aov.studio import colours
def all_(item, test):
    return [*([item] if test(item) else []), *(x for child in item.childItems() for x in all_(child, test))]
by = lambda name: all_(top.contentItem().parentItem() or top.contentItem(), lambda i: i.objectName() == name)[0]
for n, f in enumerate(work.told["1"]["fights"]):         # the same place for many of them, and each fiercer than the one before
    f["acts"] = [[f["start"] + k * .1, 0, 3, 1, .2] for k in range(n)]
    for k in f["kills"]: k["place"] = [n % 3, 0]
wrong, sizes = [], []
top.resize(1440, 860); fights(); wait(.5)
def circles():
    return [s for s in all_(top.contentItem(), lambda i: i.objectName().startswith("fight ")) if s.isVisible()]
spots = sorted(circles(), key=lambda s: int(s.objectName()[6:]))
at = [(s.x() + s.width() / 2, s.y() + s.width() / 2, s.width() / 2) for s in spots]
side = spots[0].parentItem().width()
out = {"count": len(spots), "grow": [a[2] <= b[2] + .01 for a, b in zip(at, at[1:])].count(False), "first_last": at[-1][2] > 1.8 * at[0][2],
       "on one another": sum(((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** .5 < a[2] + b[2] - 1 for n, a in enumerate(at) for b in at[:n]), "outside": sum(x - r < 0 or y - r < 0 or x + r > side or y + r > side for x, y, r in at)}
unread = []
for look in ("AoV Montage", "Catppuccin Latte", "Dracula", "Solarized Light"):
    work.wear_look(look, ""); work.choose([2], True); wait(.4)
    for s in spots:
        word = next(c for c in s.childItems() if c.property("text"))
        if colours.contrast(word.property("color").name(), s.property("color").name()) < 4.4:
            unread.append([look, s.objectName()])
out["unread"] = unread
bloom, under = by("bloom"), by("under")
def trip(step):
    work.go(step); seen, slid, end = [], [], time.time() + 6
    while time.time() < end and (bloom.property("runs") or not seen):
        app.processEvents(); seen.append(bloom.property("grown")); slid.append(under.x()); time.sleep(.002)
    wait(.4)
    return seen, slid
work.choose([2, 5], True)
place_of = [round(v) for v in (under.x(), under.width())]
seen, slid = trip("shots")
rings = bloom.property("rings"); rings = rings.toVariant() if hasattr(rings, "toVariant") else rings
out.update(rings=len(rings), out=[seen[0], seen == sorted(seen), bloom.property("grown"), bloom.property("runs")], slides=len(set(slid)) > 3)
seen, slid = trip("fight")
out.update(back=[seen[0], seen == sorted(seen, reverse=True), bloom.property("grown"), bloom.property("runs")], home=[round(v) for v in (under.x(), under.width())] == place_of)
work.go("shots"); wait(.1); work.go("match"); wait(.2)       # somewhere else in the middle of it
out["left"] = [bloom.property("runs"), work._step]
print(json.dumps(out), flush=True)
os._exit(0)
""", str(self.root)], QT_QPA_PLATFORM="offscreen")
        self.assertEqual(told, {"count": 24, "grow": 0, "first_last": True, "on one another": 0, "outside": 0, "unread": [], "rings": 2, "out": [0, True, 1, False], "slides": True,
                                "back": [1, True, 0, False], "home": True, "left": [False, "match"]})

    @unittest.skipUnless(importlib.util.find_spec("PySide6"), "needs PySide6")
    def test_a_match_with_a_hundred_kills_leaves_the_map_to_be_seen(self):
        """Seventy fights, most of them round one place. Circles as large as in a quiet match would hide the map and push one another far from where they belong."""
        told = self.told([sys.executable, "-c", START + """
import random
random.seed(4)
def all_(item, test):
    return [*([item] if test(item) else []), *(x for child in item.childItems() for x in all_(child, test))]
some = work.told["1"]["fights"][0]
def match(many):
    out = []
    for n in range(many):
        start, place = 8. * n, [random.gauss(5, 22), random.gauss(0, 22)] if n % 4 else [random.uniform(-58, 58), random.uniform(-58, 58)]
        out.append({**some, "number": n + 1, "start": start, "end": start + 11, "kills": [{**some["kills"][0], "at": start + 7 + k * .1, "place": place} for k in range(1 + (n % 7 == 0) * 3)],
                    "acts": [[start + 1 + k * .05, 0, 1 + k % 3, 1, .2] for k in range(random.choice((2, 4, 9, 30)))]})
    work.told["1"]["fights"] = out
def look(wide, high):
    top.resize(wide, high); work.opened.emit(); wait(.6)
    spots = [s for s in all_(top.contentItem(), lambda i: i.objectName().startswith("fight ")) if s.isVisible()]
    side = spots[0].parentItem().width()
    at = [(s.x() + s.width() / 2, s.y() + s.width() / 2, s.width() / 2) for s in spots]
    words = [next(c for c in s.childItems() if c.property("text")).isVisible() for s in spots]
    return {"count": len(at), "cover": round(sum(3.14 * r * r for _, _, r in at) / side ** 2, 2), "words": all(s.width() >= 24 for s, w in zip(spots, words) if w), "dots": words.count(False),
            "on one another": sum(((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** .5 < a[2] + b[2] - 2 for n, a in enumerate(at) for b in at[:n])}, spots
match(70); fights(); work.see(2)
many = [look(*size)[0] for size in ((1920, 1200), (1440, 860), (1100, 680))]
spots = look(1440, 860)[1]
dot = next(s for s in spots if s.width() < 12)
number = int(dot.objectName()[6:]); work.choose([number], True); wait(.3)
opened = [dot.width(), next(c for c in dot.childItems() if c.property("text")).isVisible()]
match(20); work.choose([number], False); few = look(1440, 860)[0]
print(json.dumps({"many": many, "opened": opened, "few": few}), flush=True)
os._exit(0)
""", str(self.root)], QT_QPA_PLATFORM="offscreen")
        for seen in told["many"]:
            self.assertEqual((seen["count"], seen["words"]), (70, True))
            self.assertLess(seen["cover"], .15)
            self.assertGreater(seen["dots"], 10)
            self.assertLessEqual(seen["on one another"], 3)
        self.assertEqual((told["opened"], told["few"]["count"], told["few"]["dots"]), ([24, True], 20, 0))

    @unittest.skipUnless(importlib.util.find_spec("PySide6"), "needs PySide6")
    def test_every_skill_has_a_row_and_its_circles_stand_on_it(self):
        told = self.told([sys.executable, "-c", START + """
def all_(item, test):
    return [*([item] if test(item) else []), *(x for child in item.childItems() for x in all_(child, test))]
f = work.told["1"]["fights"][0]
f["acts"] = [[10.1 + n * .07, n % 2, n % 4, 1 - n % 2, (0, .05, .3, .9, 1.4)[n % 5] or (.05 if n % 4 == 0 else 0)] for n in range(24)]
f["spells"] = [[11, 0, 80115], [11.5, 1, 80108]]
work.takes.film["cast"] = {"hero": "Triệu Vân"}
fights(); work.go("shots"); work.takes.changed.emit(); wait(1)
lane = all_(top.contentItem(), lambda i: i.objectName() == "lane")[0]
def seen():
    wait(.2)
    find = lambda name: all_(lane, lambda i: i.objectName() == name and i.isVisible())
    middle = lambda i: i.mapToItem(lane, i.width() / 2, i.height() / 2)
    rows, acts = [middle(i).y() for i in find("rank")], find("act")
    return [len(rows), len(acts), max((min(abs(middle(a).y() - y) for y in rows) for a in acts), default=0), len({a.width() for a in acts})]
out = [seen()]
for name, on in (("spells", True), ("attacks", False), ("empty", False), ("alone", True)):
    work.show_in_lane(name, on); out.append(seen())
kept = json.loads((root / "home/state.json").read_text())["lane"]
print(json.dumps({"seen": out, "kept": kept}), flush=True)
os._exit(0)
""", str(self.root)], QT_QPA_PLATFORM="offscreen")
        self.assertEqual([row[2] for row in told["seen"]], [0] * 5)             # not half a pixel beside the line
        self.assertEqual([row[:2] for row in told["seen"]], [[4, 24], [5, 26], [4, 20], [4, 17], [4, 6]])
        self.assertGreater(told["seen"][0][3], 3)                               # as large as what it took
        self.assertEqual(told["kept"], {"spells": True, "attacks": False, "empty": False, "alone": True})

    @unittest.skipUnless(importlib.util.find_spec("PySide6"), "needs PySide6")
    def test_nothing_reaches_into_the_round_corners(self):
        """On GNOME the window draws its own corners. Whatever a screen puts into one of them has to be as round, or the corner is square on that screen."""
        told = self.told([sys.executable, "-c", START + """
fights()
top.setProperty("bare", True); top.setProperty("rim", 36); top.resize(1300, 860); top.setColor("#ff00ff")      # what is seen of it is outside the window
seen = {}
def corners():
    picture = top.grabWindow()
    k, w, h = picture.width() / top.width(), top.width() - 1, top.height() - 1
    ink = lambda d: [picture.pixelColor(int(x * k), int(y * k)) for x in (d, w - d) for y in (d, h - d)]
    shadow = lambda c: c.green() < 12 and c.red() > 60 and abs(c.red() - c.blue()) < 12                   # the red and blue ground, darker
    return ["".join("o" if shadow(c) else "X" for c in ink(38)), "".join("o" if shadow(c) else "X" for c in ink(43))]
for step in ("match", "fight", "shots", "build", "edit"):
    work.go(step); wait(.5); seen[step] = corners()
top.setProperty("rim", 0); top.showMaximized(); wait(.5)
picture = top.grabWindow()
seen["large"] = "#ff00ff" in [picture.pixelColor(x, y).name() for x in (0, picture.width() - 1) for y in (0, picture.height() - 1)]
print(json.dumps(seen), flush=True)
os._exit(0)
""", str(self.root)], QT_QPA_PLATFORM="offscreen")
        self.assertEqual(told, {**{step: ["oooo", "XXXX"] for step in ("match", "fight", "shots", "build", "edit")}, "large": False})

    @unittest.skipUnless(importlib.util.find_spec("PySide6") and all(map(shutil.which, ("gnome-shell", "gdctl", "gdbus", "dbus-run-session"))), "needs GNOME")
    def test_every_line_reaches_the_screen_at_133_percent(self):
        """On a screen of its own that nobody sees. The room for the shadow is not part of the window and lets clicks through; a window that fills the screen has none. The frame Qt draws in GNOME loses a line in the middle of the window, through whatever stands there."""
        (self.root / "look.py").write_text(START + """
def frame():                                             # as GNOME sees it: its size, what else is drawn around it, and whom a click 30 and 5 points beside it would reach
    job = subprocess.Popen(["gdbus", "call", "--session", "--dest", "org.gnome.Shell", "--object-path", "/org/gnome/Shell", "--method", "org.gnome.Shell.Eval",
        "(() => { const w = global.get_window_actors().map(a => a.meta_window).find(w => w.title && w.title.includes('AoV')), r = w.get_frame_rect(), b = w.get_buffer_rect(), at = (d) => { const a = global.stage.get_actor_at_pos(1, r.x + d, r.y + 200); return a ? a.toString().includes('SurfaceActor') : false }; return JSON.stringify([r.width, r.height, r.x - b.x, at(-30), at(-5)]) })()"], stdout=subprocess.PIPE, text=True)
    while job.poll() is None:
        app.processEvents()
    return json.loads(json.loads(job.stdout.read().split("'")[1]))
top.resize(1180 + 72, 740 + 72); fights(); wait(1)
frames = [frame()]
top.showMaximized(); wait(1.5)
frames.append(frame()[:3])
def lines(picture):
    picture.setDevicePixelRatio(1)
    picture = picture.convertToFormat(QImage.Format.Format_RGB888)
    return np.frombuffer(picture.constBits(), np.uint8).reshape(picture.height(), picture.bytesPerLine())[:, :picture.width() * 3].astype(int)
ask = ["gdbus", "call", "--session", "--dest", "org.gnome.Shell.Screenshot", "--object-path", "/org/gnome/Shell/Screenshot", "--method", "org.gnome.Shell.Screenshot.Screenshot", "false", "false", str(root / "screen.png")]
mine = lines(top.grabWindow())
job = subprocess.Popen(ask, stdout=subprocess.DEVNULL)
while job.poll() is None:
    app.processEvents()
screen = lines(QImage(str(root / "screen.png")))
half = mine.shape[1] // 2                                # the list of the fights
mine, screen = mine[:, half:], screen[:, half:]
far = lambda y, at: np.abs(screen[at] - mine[y]).mean() if 0 <= at < len(screen) else 1e9
top_ = min(range(len(screen) - 60), key=lambda d: np.abs(screen[d:d + 60] - mine[:60]).mean())
lost = [y for y in range(len(mine)) if far(y, y + top_) > 2]
print(json.dumps({"scale": round(top.devicePixelRatio(), 2), "high": len(mine) > 1000, "lost": lost[:5], "frames": frames}), flush=True)
os._exit(0)
""")
        (self.root / "screen.sh").write_text("""
for d in CONFIG DATA CACHE STATE; do export XDG_${d}_HOME=$1/$d; mkdir -p $1/$d; done
export XDG_RUNTIME_DIR=$1/run GSETTINGS_BACKEND=keyfile XDG_CURRENT_DESKTOP=GNOME; mkdir -m 700 $1/run
unset DISPLAY WAYLAND_DISPLAY QT_QPA_PLATFORM QT_SCALE_FACTOR QT_WAYLAND_DISABLE_WINDOWDECORATION
gsettings set org.gnome.mutter experimental-features "['scale-monitor-framebuffer']"
gsettings set org.gnome.shell welcome-dialog-last-shown-version 999
gnome-shell --headless --no-x11 --unsafe-mode --virtual-monitor 1920x1200 --wayland-display aov-test >/dev/null 2>&1 &
shell=$!
for n in $(seq 40); do sleep .5; name=$(gdctl show 2>/dev/null | grep -o 'Meta-[0-9]*' | head -1); [ -n "$name" ] && break; done
gdctl set --logical-monitor --primary --monitor $name --scale 1.3333333730697632 >/dev/null 2>&1; sleep 1
WAYLAND_DISPLAY=aov-test QT_QPA_PLATFORM=wayland "$2" $1/look.py $1
kill $shell; wait $shell 2>/dev/null
""")
        told = self.told(["dbus-run-session", "--", "bash", str(self.root / "screen.sh"), str(self.root), sys.executable])
        self.assertEqual(told, {"scale": 1.33, "high": True, "lost": [], "frames": [[1180, 740, 36, False, True], [1440, 868, 0]]})


if __name__ == "__main__":
    unittest.main()

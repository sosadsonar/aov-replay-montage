"""The timeline as the window drives it, the render queue's arithmetic, and the light pictures' neighbours that need no 3D scene."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

SKILL = Path(os.environ.get("AOV_SKILL", Path.home() / "skill-builder")) / "scripts/keyframe_render.py"
READY = importlib.util.find_spec("cv2") and importlib.util.find_spec("PySide6") and shutil.which("ffmpeg") and SKILL.exists()
START = """
import json, os, sys, time
from pathlib import Path
import cv2, numpy as np
from PySide6.QtCore import QEventLoop
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuickControls2 import QQuickStyle
from aov.studio import work as place
root = Path(sys.argv[1])
place.HOME, place.FILMS = root / "home", root / "films"         # nothing of the person who runs the tests
"""
SHOWN = START + """
QQuickStyle.setStyle("Basic")
app = QGuiApplication(sys.argv[:1])
from aov.studio.app import window
engine, work, bench = window(str(root / "film.json"), 2, start=False)
bench.speaker.setMuted(True)
top = engine.rootObjects()[0]                            # kept, or PySide drops the children with it
def wait(until, most=20):
    end = time.time() + most
    while time.time() < end and not until():
        app.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 20)
    return until()
"""


@unittest.skipUnless(READY, "needs OpenCV, PySide6, ffmpeg and the skill highlight-montage")
class BenchTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        self.addCleanup(self.folder.cleanup)
        import cv2
        import numpy as np
        clips = []
        for k in range(3):
            out = self.root / f"raw/c{k}"
            out.mkdir(parents=True)
            for n in range(75):
                cv2.imwrite(str(out / f"{n:05d}.jpg"), np.full((180, 320, 3), 40 * k + n, np.uint8))
            clips.append({"name": f"c{k}", "src": str(out), "fps": 30, "from": .5, "long": 1.5, "view": "top", "match": [100 * k, 100 * k + 1.5]})
        (self.root / "film.json").write_text(json.dumps({"title": "t", "size": [320, 180], "fps": 30, "shots": [{"name": f"c{k}", "video": "x.mp4", "span": [0, 1.5]} for k in range(3)]}))
        (self.root / "raw/raw.json").write_text(json.dumps({"film": str(self.root / "film.json"), "fps": 30, "size": [320, 180], "seed": "t", "clips": clips, "marks": [
            {"at": .8, "kind": "hit", "strength": .8}, {"at": 1.5, "kind": "cut"}, {"at": 3.0, "kind": "cut"}, {"at": 3.8, "kind": "hit", "strength": .8, "what": "A > B"}]}))

    def run_(self, program):
        """What the program prints as JSON; a window without a screen, in a process of its own."""
        done = subprocess.run([sys.executable, "-c", program, str(self.root)], capture_output=True, text=True, timeout=90, cwd=Path(__file__).parent.parent,
                              env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONPATH": str(Path(__file__).parent.parent)})
        rows = [line for line in done.stdout.splitlines() if line.startswith("{")]
        self.assertTrue(rows, done.stderr[-2500:])
        for word in ("TypeError", "ReferenceError", "Cannot assign", "unavailable"):
            self.assertNotIn(word, done.stderr)
        return json.loads(rows[-1])

    def film(self):
        return json.loads((self.root / "film.json").read_text())

    def test_velocity_is_set_pulled_and_taken_back(self):
        told = self.run_(SHOWN + """
wait(lambda: bench.desk)
work.go("edit")
of = lambda: bench.get_pieces()[0]["velocity"]
out = {"before": of()["on"]}
out["room"] = [[p["low"] < 0, 1.5 < p["high"] < 2.1, p["above"], p["close"]] for p in bench.get_pieces()]
bench.pick("piece:c0", False)
bench.leap("c0", "{}", "")
wait(lambda: False, .3)
out.update(on=of()["on"], speeds=len(of()["speed"]), fastest=of()["fastest"], locked=next(c["why"] for c in bench.choices(bench.get_marks()[0]["key"]) if c["name"] == "speed_ramp"))
bench.leap("c0", '{"slow": 0.4}', "velocity slow")
bench.leap("c0", '{"slow": 0.5}', "velocity slow")
out["slow"] = of()["values"]["slow"]
bench.step(True)
out["step"] = of()["set"]
bench.leap("c0", "none", "")
out["off"] = of()["on"]
bench.leap("all", "{}", "")
out["all"] = [p["velocity"]["on"] for p in bench.get_pieces()]
bench.leap("none", "{}", "")
out["none"] = [p["velocity"]["on"] for p in bench.get_pieces()]
bench.restyle("velocity")
out["style"] = [p["velocity"]["on"] for p in bench.get_pieces()]
bench.step(True)
out["back"] = [p["velocity"]["on"] for p in bench.get_pieces()] + [bench.desk.now_style]
bench.restyle("velocity"); bench.leap("c1", '{"zoom": 0.1}', ""); bench.restyle("hype")
out["left"] = [p["velocity"]["on"] for p in bench.get_pieces()]
print(json.dumps(out), flush=True)
os._exit(0)
""")
        self.assertEqual([told[k] for k in ("before", "on", "off", "all", "none")], [False, True, False, [True] * 3, [False] * 3])
        self.assertEqual((told["slow"], told["step"], told["locked"]), (.5, {}, "velocity"))
        self.assertEqual((told["style"], told["back"], told["left"]), ([True] * 3, [False] * 3 + [None], [False, True, False]))
        self.assertEqual(told["room"], [[True, True, True, False]] * 3)          # how far a piece can be pulled is not whether it is seen from above
        self.assertGreater(told["speeds"], 10)
        self.assertGreater(told["fastest"], 1.4)

    def test_an_effect_plays_under_the_mouse_and_a_shot_jumps(self):
        told = self.run_(SHOWN + """
wait(lambda: bench.desk)
work.go("edit")
hit, before = bench.get_marks()[0], (bench.desk.film_path.read_text(), list(bench.desk.signs))
bench.go(hit["at"]); bench.pick(hit["key"], False)
wait(lambda: len(bench.pictures_of) == len(bench.choices(hit["key"])))
out = {"stills": len(bench.pictures_of), "all": len(bench.choices(hit["key"])), "picture": bench.pictures_of["freeze"][:15]}
bench.taste(hit["key"], '{"use": "freeze", "ease": "easeOutBack"}')
wait(lambda: bench.trial["rows"] and all(bench.trial["rows"]) and bench.trial["at"] > 3)
out.update(plays=bench.trial["at"] > 3, same=before == (bench.desk.film_path.read_text(), bench.desk.signs), told=bench.trial["values"]["use"])
bench.taste("", "")
out["ended"] = [bench.trial is None, bench.spin.isActive()]
bench.taste(hit["key"], '{"use": "freeze"}'); bench.start(); out["film"] = [bench.trial is None, bench._playing]
bench.set_rate(2.0); wait(lambda: bench._frame > 60, 6); out["fast"] = bench._frame > 60; bench.stop()
bench.set_share(.25); wait(lambda: bench.desk.share == .25 and not bench.busy_)
out.update(small=bench.desk.small, stays=bench.get_marks()[0]["key"] == hit["key"] and bench._picked == [hit["key"]], share=bench.share_now())
bench.go(.4); bench.jump()
cut = next(m for m in bench.get_marks() if m["key"] == bench._picked[0])
out.update(cut=cut["key"], skips=cut["skips"], plain=cut["technique"])
bench.skip(cut["piece"], .1); bench.skip(cut["piece"], .2); out["less"] = next(m for m in bench.get_marks() if m["key"] == cut["key"])["skips"][0]
bench.step(True); out["back"] = next(m for m in bench.get_marks() if m["key"] == cut["key"])["skips"][0]
out["curves"] = len(bench.eases())
other = bench.desk.film_path.with_name("other.json"); other.write_text(bench.desk.film_path.read_text())
raw = json.loads((root / "raw/raw.json").read_text()); raw["film"] = str(other); (root / "raw/other.json").write_text(json.dumps(raw))
hit = bench.get_marks()[-1]; bench.want_stills(hit["key"], ["freeze"]); bench.pictures_of["of the first film"] = ""
bench.open(root / "raw/other.json"); wait(lambda: bench.desk and bench.desk.film_path == other)
bench.want_stills(hit["key"], ["freeze"]); out["fresh"] = "of the first film" not in bench.pictures_of
print(json.dumps(out), flush=True)
os._exit(0)
""")
        self.assertEqual((told["stills"], told["picture"]), (told["all"], "data:image/jpeg"))
        self.assertEqual((told["plays"], told["same"], told["told"], told["ended"], told["film"], told["fast"]), (True, True, "freeze", [True, False], [True, True], True))
        self.assertEqual((told["small"], told["stays"], told["share"]), ([80, 44], True, .25))
        self.assertEqual((told["cut"], told["skips"][0], told["plain"], told["less"], told["back"]), ("cut:c0#2", .4, "", .2, .4))
        self.assertEqual(told["curves"], 37)
        self.assertTrue(told["fresh"])                    # another film with the same names does not show the pictures of this one

    def test_the_window_shows_the_film_and_every_screen(self):
        told = self.run_(SHOWN + """
wait(lambda: bench.desk)
size = lambda: bench.sink.videoSize().width() if bench.sink else 0
wait(lambda: size() == 320)
steps = [work.step]
for name in ("export", "match", "edit"):                  # the way out is a part of the timeline, no step
    work.go(name)
    app.processEvents()
    steps.append(work.step)
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
def find(item):
    return item if item.objectName() == "out" else next((f for c in item.childItems() if (f := find(c))), None)
here = lambda: find(top.contentItem()).isVisible()
way = [here()]
QTest.keyClick(top, Qt.Key.Key_M, Qt.KeyboardModifier.ControlModifier); way.append(here())
QTest.keyClick(top, Qt.Key.Key_Escape); way.append(here())
QTest.keyClick(top, Qt.Key.Key_K); way.append(round(bench.now(), 1))                         # the first hit
QTest.keyClick(top, Qt.Key.Key_K); way.append(round(bench.now(), 1))                         # the first cut
QTest.keyClick(top, Qt.Key.Key_J); way.append(round(bench.now(), 1))
QTest.keyClick(top, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier); way.append(round(bench.now(), 1))      # ten pictures
print(json.dumps({"size": size(), "way": way, "steps": steps, "can": work.get_steps(), "pieces": len(bench.get_pieces())}))
work.close(); bench.close(); sys.stdout.flush(); os._exit(0)
""")
        self.assertEqual(told, {"size": 320, "way": [False, True, False, .8, 1.5, .8, 1.1], "steps": ["edit", "edit", "match", "edit"], "can": ["match", "edit"], "pieces": 3})

    def test_another_film_leaves_nothing_of_the_one_before(self):
        (self.root / "other").mkdir()
        (self.root / "other/film.json").write_text(json.dumps({**self.film(), "title": "o", "folder": str(self.root)}))
        told = self.run_(SHOWN + """
out = {"early": bench.desk is None}
work.open_file(str(root / "other/film.json"))            # while the first one is still being read
wait(lambda: not bench.busy_)
out["late"] = [bench.desk is None or bench.desk.film_path == work.film, work.film.parent.name]
work.open_file(str(root / "film.json"))
wait(lambda: bench.desk and len(bench.get_pieces()) == 3)
out["here"] = bench.desk.film_path == work.film
bench.pick("piece:c0", False)
work.open_file(str(root / "other/film.json"))
out["gone"] = [bench.desk is None, bench.get_pieces(), bench._picked, bench.get_marks()]
for name in ("match", "edit"):
    work.go(name)
    wait(lambda: False, .3)
work.open_file(str(root / "film.json"))
wait(lambda: bench.desk and len(bench.get_pieces()) == 3)
out["again"] = len(bench.get_pieces())
print(json.dumps(out), flush=True)
os._exit(0)
""")
        self.assertEqual(told, {"early": True, "late": [True, "other"], "here": True, "gone": [True, [], [], []], "again": 3})

    def test_a_beat_lies_where_it_was_tapped_and_hover_notes_are_dark(self):
        told = self.run_(SHOWN + """
wait(lambda: bench.desk)
class Player:                                            # says its time as seldom as the real one
    isPlaying = lambda self: True
bench.player, bench._playing, beats, start = Player(), True, [], time.perf_counter()
for n in range(90):
    if n % 10 == 0:
        bench.told = time.perf_counter() - start, time.perf_counter()
    time.sleep(.01)
    beats.append(bench.heard_at() - (time.perf_counter() - start))
bench.told = None
from PySide6.QtQml import QQmlExpression
note = QQmlExpression(engine.rootContext(), top, "palette.toolTipBase.toString()").evaluate()[0]
print(json.dumps({"off": max(map(abs, beats)), "lost": bench.heard_at() == bench.now(), "note": note}), flush=True)
os._exit(0)
""")
        self.assertLess(told["off"], .005)
        self.assertTrue(told["lost"])
        self.assertEqual(told["note"], "#2b2b2b")

    def test_what_the_mouse_does_is_written_as_commands_would(self):
        told = self.run_(SHOWN + """
wait(lambda: bench.desk)
out = {}
bench.go(2.0); bench.split(); out["split"] = [bench._picked, len(bench.get_pieces())]
bench.step(True); out["undone"] = len(bench.get_pieces())
bench.put_beats([1.0, 3.5]); out["off"] = [m["off"] for m in bench.get_marks() if m["kind"] == "hit"]
last = bench.get_marks()[-1]; out["kill"] = last["kill"]
bench.shift(last["key"], 3.5); out["slid"] = [bench.get_marks()[-1]["off"], round(bench.get_pieces()[2]["from"], 3)]
bench.go(1.2); bench.mark(); mine = bench._picked[0]; out["mine"] = [m["mine"] for m in bench.get_marks() if m["key"] == mine]
bench.shift(mine, 1.3); out["moved"] = [round(m["at"], 2) for m in bench.get_marks() if m["mine"]]
bench.erase([bench._picked[0], last["key"]]); out["left"] = [[m["mine"], m["technique"]] for m in bench.get_marks() if m["kind"] == "hit"]
bench.erase(["beat:0"]); out["beats"] = bench.get_beats()
bench.start(); bench.tap(); early = len(bench.desk.now.get("beats", [])); out["collected"] = [early, len(bench.get_beats())]
bench.stop(); out["kept"] = len(bench.desk.now["beats"])
bench.add_sound("boom"); bench.loud("game", .5); bench.loud("game", .4); bench.mute("sfx"); out["layers"] = [[l["name"], round(l["loud"], 2), l["mute"]] for l in bench.get_layers()]
bench.run([["trim", "c0", 0, 99]], ""); out["refused"] = bool(bench._text)
print(json.dumps(out))
work.close(); bench.close(); sys.stdout.flush(); os._exit(0)
""")
        self.assertEqual(told["split"][1], 4)
        self.assertTrue(told["split"][0][0].startswith("cut:c1"))
        self.assertEqual((told["undone"], told["off"], told["kill"]), (3, [-6, 9], True))
        self.assertEqual(told["slid"], [0, .3])                          # the picture slid, no cut moved
        self.assertEqual((told["mine"], told["moved"]), ([True], [1.3]))
        self.assertEqual([m[0] for m in told["left"]], [False, False])
        self.assertEqual(told["beats"], [3.5])
        self.assertEqual((told["collected"], told["kept"]), ([1, 2], 2))
        self.assertEqual(told["layers"], [["music", 1.0, False], ["game", .4, False], ["sfx", 1.0, True]])
        self.assertTrue(told["refused"])
        film = self.film()
        self.assertEqual((film["mix"], len(film["beats"]), film["timeline"][2]["from"]), ({"game": .4, "mute": ["sfx"]}, 2, .3))
        self.assertEqual(len(film["shots"]), 3)                          # what belongs to others is left alone

    def test_pictures_are_counted_while_they_are_rendered_and_a_job_is_stopped_with_its_children(self):
        told = self.run_(START + """
from PySide6.QtCore import QCoreApplication
app = QCoreApplication([])
folder = root / "shot"; folder.mkdir()
for n in range(3):
    for name in ("FinalImage.png", "FinalImageMovieRenderQueue_WorldDepth.exr"):
        (folder / f"{n:05d}.{name}").touch()
out = {"many": place.numbered(folder), "none": place.numbered(root / "nothing")}
(root / "child.py").write_text("import os, pathlib, sys, time\\npathlib.Path(sys.argv[1]).write_text(str(os.getpid()))\\ntime.sleep(60)\\n")
(root / "slow.py").write_text(f"import subprocess, sys\\nsubprocess.run([sys.executable, {str(root / 'child.py')!r}, {str(root / 'pid')!r}])\\n")
os.environ["PYTHONPATH"] += os.pathsep + str(root)
work = place.Work()
job = work.run("slow", "slow", ["slow"])
end = time.time() + 20
while not (root / "pid").exists() or not (root / "pid").read_text():
    app.processEvents(); time.sleep(.02)
    assert time.time() < end
number = int((root / "pid").read_text())
job.stop()
while work.jobs and time.time() < end:
    app.processEvents(); time.sleep(.02)
time.sleep(.3)
def lives(n):
    try:
        return Path(f"/proc/{n}/stat").read_text().split()[2] not in "ZX"
    except OSError:
        return False
out.update(lives=lives(number), jobs=len(work.jobs), text=work._text)
print(json.dumps(out))
""")
        self.assertEqual(told, {"many": [3, ".FinalImage.png"], "none": [0, ""], "lives": False, "jobs": 0, "text": ""})

    def test_the_scene_one_waits_for_is_built_before_the_others(self):
        """Of a film of 45 fights the first scenes came in the order of the match, wherever one was looking."""
        told = self.run_(START + """
from types import SimpleNamespace
from PySide6.QtCore import QCoreApplication
app = QCoreApplication([])
place.Job.start = lambda self, phone="": (setattr(self, "state", "run"), setattr(self, "begun", 1.0))
work = place.Work()
shot = {"fight": 7}
work.takes = SimpleNamespace(film={"match": 1}, shot=lambda: shot)
order = []
for n in (3, 5, 7, 9):
    work.run("scene", f"1 {n}", ["nothing"])
def ended():
    job = next(j for j in work.jobs if j.state == "run")
    order.append(job.name); job.state = "done"; work.after(job)
left = [work.scenes_left]
ended(); shot = {"fight": 9}; ended(); left.append(work.scenes_left); ended(); shot = None; ended()
print(json.dumps({"order": order, "left": left, "cost": work.scenes_cost(2) == 2 * work.scene_seconds}))
""")
        self.assertEqual(told, {"order": ["1 3", "1 7", "1 9", "1 5"], "left": [4, 2], "cost": True})

    def test_the_timeline_waits_for_scenes_that_are_not_built(self):
        """Light pictures were asked for at once, and the window showed what their program says on the command line."""
        told = self.run_(START + """
from types import SimpleNamespace
from PySide6.QtCore import QCoreApplication
app = QCoreApplication([])
place.Job.start = lambda self, phone="": (setattr(self, "state", "run"), setattr(self, "begun", 1.0))
(root / "film.json").write_text(json.dumps({"match": "1", "folder": str(root), "shots": [{"name": "1-a", "clip": "one", "fight": 1, "span": [0, 1]}, {"name": "2-b", "clip": "two", "fight": 2, "span": [0, 1]}]}))
(root / "one.glb").touch()
work = place.Work()
nothing = SimpleNamespace(emit=lambda *a: None)
work.film, work._mode, work._step = root / "film.json", "match", "edit"
work.takes = SimpleNamespace(film={"match": 1}, shot=lambda: None, save=lambda: None, again=lambda: None, changed=nothing, renew=lambda key: None)
work.scan = work.status = lambda: None
work.ask = lambda *a, **k: None
laid = []
work.dress = lambda then=None: laid.append(True)
work.lay()
seen = [[(j.kind, j.name) for j in work.jobs], work.laying]
(root / "two.glb").touch()
job = work.jobs[0]; job.state = "done"; work.after(job)
seen.append([j.kind for j in work.jobs if j.kind != "map"])
job = work.busy("light"); job.state = "done"; work.after(job)
print(json.dumps({"seen": seen, "laid": laid, "text": work._text}))
""")
        self.assertEqual(told, {"seen": [[["scene", "1 2"]], "scene", ["light"]], "laid": [True], "text": ""})

    def test_the_time_of_a_render_is_not_measured_by_what_lay_there_before(self):
        told = self.run_(START + """
from types import SimpleNamespace
from PySide6.QtCore import QCoreApplication
app = QCoreApplication([])
work, clock = place.Work(), [1000.]
place.time = SimpleNamespace(monotonic=lambda: clock[0])
work.film = root / "film.json"
job = SimpleNamespace(kind="render", state="run", names=["a", "b"], first=None, least=None, begun=1000.)
work.jobs = [job]
work.shots = [{"name": n, "state": "part", "done": 0, "count": 100} for n in "ab"]
def see(at, a, b):
    clock[0] = 1000. + at
    for name, n in (("a", a), ("b", b)):
        folder = work.raw_folder(name); folder.mkdir(parents=True, exist_ok=True)
        for old in folder.iterdir(): old.unlink()
        for k in range(n): (folder / f"{k:05d}.png").touch()
    work.count()
see(2, 40, 0)                                            # forty pictures of a render that was stopped
early = work.kept.get("until_first")
see(100, 0, 0); see(180, 1, 0); see(230, 100, 0)
work.shots[0].update(state="final", done=100)
see(255, 100, 50)
work.jobs = []
print(json.dumps({"early": early, "ready": work.kept["until_first"], "pace": list(work.kept["per_picture"].values())}))
""")
        self.assertEqual(told, {"early": None, "ready": 180, "pace": [.5]})

    def test_a_phone_that_is_plugged_in_while_the_window_is_open(self):
        """Its replays come by themselves and go with it; one that is only on the phone is not left selected."""
        told = self.run_(START + """
from PySide6.QtCore import QCoreApplication
app = QCoreApplication([])
place.AGAIN = 10
lists = root / "lists"; lists.mkdir()
row = lambda match, here: {"match": match, "start": int(match), "seconds": 60, "hero": None, "heroes": [], "here": here, "read": False, "fits": True}
(lists / "here.json").write_text(json.dumps({"phone": None, "matches": [row("1", True)], "lacks": {"files": [], "phone": False}}))
(lists / "phone.json").write_text(json.dumps({"phone": True, "matches": [row("2", False), row("1", True)], "lacks": {"files": [], "phone": False}}))
(lists / "bad.json").write_text(json.dumps({"phone": "no such folder", "matches": [row("1", True)], "lacks": {"files": [], "phone": False}}))
(lists / "tell.py").write_text("import pathlib, sys\\nprint(pathlib.Path(sys.argv[1]).read_text())\\n")
os.environ["PYTHONPATH"] += os.pathsep + str(lists)
work, run, answer, asked = place.Work(), place.Work.run, ["phone"], []
def instead(self, kind, name, words, **how):
    asked.append(name)
    return run(self, kind, name, ["tell", lists / f"{answer[0] if name == 'phone' else name}.json"], **how)
place.Work.run = instead
def settle():
    end = time.time() + 20
    while time.time() < end:
        app.processEvents(); time.sleep(.01)
        if not work.jobs and (work.phone != "yes" or work.asked_phone):
            return
def now(state):
    work.plug(None, "phone: " + state); settle()
    return [work.phone, [r["match"] for r in work.rows], work._match]
work.look(); settle()
out = {"none": now("none"), "ask": now("unauthorized"), "in": now("device")}
work.select("2")
work.look(); settle()
out["kept"] = [r["match"] for r in work.rows]
out["new"] = [work.phone_new]
rows = json.loads((lists / "phone.json").read_text()); rows["matches"].insert(0, row("3", False))      # one more is played with the cable in
(lists / "phone.json").write_text(json.dumps(rows))
work.again(); settle(); out["new"].append(work.phone_new)
rows["matches"].pop(0); (lists / "phone.json").write_text(json.dumps(rows))
out["out"] = now("none")
work.plug(None, "phone: device"); out["quick"] = now("none")          # pulled while it is being read
work.plug(None, 'phones: [{"serial": "7", "name": "A"}, {"serial": "8", "name": "B"}]'); now("device")
(lists / "env.py").write_text("import os; print(os.environ.get('ANDROID_SERIAL'))\\n")
def told():                                              # which phone a command is sent to
    got = []; run(work, "env", "", ["env"], heavy=False, done=lambda job: got.extend(job.out)); settle(); return got[0]
out["which"] = [work.phone_used, told()]
work.use_phone("8"); out["mine only"] = [r["match"] for r in work.rows]; settle()
out["which"] += [work.phone_used, told(), place.read(place.HOME / "state.json", {})["phone"]]
work.plug(None, 'phones: [{"serial": "7", "name": "7"}]'); out["which"].append(work.phone_used)       # 8 is pulled; it is remembered
work.plug(None, "phones: []"); out["which"].append(work.phone_used); now("none")
answer[0] = "bad"; asked.clear()
out["bad"] = now("device") + [len(asked)]
answer[0] = "phone"; place.SOON = 300
def later(state):                                        # adb does not come to an end with it
    work.plug(None, "phone: " + state); first = work.phone
    end = time.time() + .6
    while time.time() < end:
        app.processEvents(); time.sleep(.01)
    return [first, work.phone]
out["stuck"], out["went on"] = later("authorizing"), later("device")
work.phone = "look"; lost = []
place.Work.run = lambda self, *a, **how: lost.append(how["done"])        # the watcher says nothing, then ends
work.wait_for_phone(); end = time.time() + .6
while time.time() < end:
    app.processEvents(); time.sleep(.01)
class Job: stopped = False
out["silent"] = work.phone; work.phone = "look"; lost[0](Job); end = time.time() + .3
while time.time() < end:
    app.processEvents(); time.sleep(.01)
out["ended"] = [work.phone, len(lost)]
print(json.dumps(out))
""")
        self.assertEqual(told, {"none": ["no", ["1"], "1"], "ask": ["ask", ["1"], "1"], "in": ["yes", ["2", "1"], "1"], "kept": ["2", "1"], "new": [1, 2], "out": ["no", ["1"], "1"],
                                "quick": ["no", ["1"], "1"], "which": ["7", "7", "8", "8", "8", "7", ""], "mine only": ["1"], "bad": ["blind", ["1"], "1", 3], "stuck": ["look", "ask"], "went on": ["yes", "yes"], "silent": "no", "ended": ["no", 2]})


    def test_a_match_that_was_played_stays_so_when_the_list_was_made_anew(self):
        """The list came again while it was played, so the row it had begun with was no longer the one on the screen."""
        told = self.run_(START + """
from PySide6.QtCore import QCoreApplication
app = QCoreApplication([])
row = lambda match: {"match": match, "start": int(match), "seconds": 60, "hero": None, "heroes": [], "here": True, "read": False, "fits": True}
store = root / "native-battle"; store.mkdir(); place.paths.OUT = root
work, begun = place.Work(), []
place.Work.run = lambda self, kind, name, words, **how: begun.append(how["done"])
place.Work.ask = lambda self, match, fresh=False: None
class Job: state = "done"
work.show([row("2"), row("1")]); work.select("1"); work.analyse()
work.show([row("2"), row("1")], whole=True)
begun[0](Job); out = [[r["read"] for r in work.rows]]
(store / "2.pkl.gz").write_bytes(b""); work.show([row("2"), row("1")], whole=True)       # this list was begun before the match was done
out.append([r["read"] for r in work.rows])
print(json.dumps({"out": out}))
""")
        self.assertEqual(told["out"], [[False, True], [True, False]])

    def test_heroes_get_their_faces_when_the_pictures_come(self):
        """On a new computer the window is open before the files of the game are copied; it went on showing letters."""
        told = self.run_(START + """
from PySide6.QtCore import QSize
from PySide6.QtGui import QColor, QGuiApplication, QImage
from aov.studio import art
app = QGuiApplication([])
art.paths.SKIN_CATALOG, art.pictures.KEPT, art.pictures.FOLDER, art.SKINS = root / "skins.json", root / "pictures.json", root, root / "none"
maker, colour = art.Art(), lambda: maker.requestImage("hero/Ann/0/" + art.stamp(), None, QSize(40, 40)).pixelColor(2, 2).name()
out = [colour()]
red = QImage(8, 8, QImage.Format.Format_RGB32); red.fill(QColor("#ff0000")); red.save(str(root / "ann.png"))
art.paths.SKIN_CATALOG.write_text(json.dumps({"heroes": {"7": {"name": "Ann", "skins": {"0": {"name": "Ann"}}}}}))
art.pictures.KEPT.write_text(json.dumps({"7": {"0": {"small": "ann.png"}}}))
out.append(colour())
print(json.dumps({"out": out}))
""")
        self.assertEqual(told["out"], ["#343434", "#ff0000"])

    def test_another_match_with_more_or_fewer_fights(self):
        """run_ fails on every TypeError of the screen, also while its lists change."""
        told = self.run_(SHOWN + """
def match(count):
    kills = [{"at": 10. * n, "by": 0, "who": 1, "place": [n, n]} for n in range(count)]
    return {"length": 600., "heroes": [{"name": "A", "skin": 0, "camp": 1}, {"name": "B", "skin": 0, "camp": 2}], "kills": kills, "fights": [
        {"number": n + 1, "start": k["at"], "end": k["at"] + 5, "kind": "solo", "people": [1, 1], "who": [0, 1], "blows": [], "multi": None, "score": [1, 0], "ready": False, "main": 0, "kills": [k]} for n, k in enumerate(kills)]}
work.told = {"1": match(2), "2": match(9), "3": match(0)}
work.select("1"); work.enter()
out = {"step": work.step, "counts": []}
for name in "21321":
    work.select(name); wait(lambda: False, .2)
    out["counts"].append(len(work.fights))
print(json.dumps(out))
""")
        self.assertEqual(told, {"step": "fight", "counts": [9, 2, 0, 9, 2]})

if __name__ == "__main__":
    unittest.main()

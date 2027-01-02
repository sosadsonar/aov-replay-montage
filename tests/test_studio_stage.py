"""Where a camera stands and what it sees, on a stage made by hand; the copy of a clip for the window; and the commands the window added to the timeline."""
import importlib.util
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest

import numpy as np

from aov.scene.film_edit import covered, retimed
from aov.studio import templates


def stage_file(folder, body=False):
    """A clip of ten seconds, without a map: A stands at the origin, B walks ten metres to the east; body: B is a red board of two metres to be seen."""
    times, b = np.arange(0, 10.1, .5, np.float32), np.zeros((21, 3), np.float32)
    b[:, 0] = np.linspace(0, 10, 21)
    b[:, 2] = -5
    data = times.tobytes() + b.tobytes()
    tree = {"asset": {"version": "2.0"}, "buffers": [{"byteLength": len(data)}], "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": times.nbytes}, {"buffer": 0, "byteOffset": times.nbytes, "byteLength": b.nbytes}],
            "accessors": [{"bufferView": 0, "componentType": 5126, "count": 21, "type": "SCALAR"}, {"bufferView": 1, "componentType": 5126, "count": 21, "type": "VEC3"}],
            "nodes": [{"name": "A tracking root", "translation": [0, 0, 0]}, {"name": "B tracking root"}, {"name": "Minion 3 tracking root"}],
            "animations": [{"samplers": [{"input": 0, "output": 1}], "channels": [{"sampler": 0, "target": {"node": 1, "path": "translation"}}]}]}
    if body:
        board = np.array([[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, -1, 0], [1, 1, 0], [-1, 1, 0]], np.float32)
        tree["bufferViews"].append({"buffer": 0, "byteOffset": len(data), "byteLength": 2 * board.nbytes})
        data += board.tobytes() + np.tile(np.array([0, 0, 1], np.float32), (6, 1)).tobytes()
        tree["buffers"][0]["byteLength"] = len(data)
        tree["accessors"] += [{"bufferView": 2, "componentType": 5126, "count": 6, "type": "VEC3", "min": [-1, -1, 0], "max": [1, 1, 0]},
                              {"bufferView": 2, "byteOffset": board.nbytes, "componentType": 5126, "count": 6, "type": "VEC3"}]
        tree |= {"scene": 0, "scenes": [{"nodes": [0, 1, 2]}], "materials": [{"doubleSided": True, "pbrMetallicRoughness": {"baseColorFactor": [1, 0, 0, 1], "metallicFactor": 0}}],
                 "meshes": [{"primitives": [{"attributes": {"POSITION": 2, "NORMAL": 3}, "material": 0}]}]}
        tree["nodes"][1]["mesh"] = 0
    head = json.dumps(tree).encode()
    head += b" " * (-len(head) % 4)
    file = Path(folder) / "clip.glb"
    file.write_bytes(struct.pack("<III", 0x46546C67, 2, 28 + len(head) + len(data)) + struct.pack("<II", len(head), 0x4E4F534A) + head + struct.pack("<II", len(data), 0x004E4942) + data)
    file.with_suffix(".report.json").write_text(json.dumps({"window_start": 100.0, "seconds": 10.0}))
    return file


class StageTests(unittest.TestCase):
    def setUp(self):
        from aov.studio.stage import Stage
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.stage = Stage(stage_file(folder.name))

    def test_places_follow_the_clock_of_the_match(self):
        self.assertEqual(set(self.stage.ways), {"A", "B"})               # no minions
        np.testing.assert_allclose(self.stage.place("B", 105), (5, 0, -5), atol=1e-5)

    def test_a_camera_stands_where_its_numbers_say_and_looks_at_its_hero(self):
        row = {"at": 100, "on": ["A"], "yaw": 0, "pitch": 0, "distance": 10, "fov": 40, "lift": 1}
        pose = self.stage.pose([row], 105)
        np.testing.assert_allclose(pose["place"], (0, 1, 10), atol=1e-6)      # yaw 0 is the south
        x, y, far = self.stage.seen(pose, (0, 1, 0), 16 / 9)
        self.assertAlmostEqual(x, .5)
        self.assertAlmostEqual(y, .5)
        self.assertAlmostEqual(far, 10)
        self.assertGreater(self.stage.seen(pose, (1, 1, 0), 16 / 9)[0], .5)       # the east is at the right
        self.assertIsNone(self.stage.seen(pose, (0, 1, 20), 16 / 9)[0])

    def test_toward_counts_the_yaw_from_the_line_to_the_other(self):
        rows = [{"at": at, "on": ["A"], "toward": "B", "yaw": 0, "pitch": 0, "distance": 10} for at in (104, 106)]
        place = self.stage.pose(rows, 105)["place"] - (0, 1, 0)
        line = self.stage.place("B", 105)
        self.assertAlmostEqual(float(place @ line / np.linalg.norm(place) / np.linalg.norm(line)), -1, 3)      # behind A, B in front

    def test_facing_counts_the_yaw_from_the_way_a_hero_looks(self):
        half = np.sqrt(.5)
        from aov.studio.stage import backs
        np.testing.assert_allclose(backs(np.array([[0, 0, 0, 1], [0, half, 0, half]])), [[0, 1], [1, 0]], atol=1e-6)       # looking north the back is south; a quarter to the left, east
        self.stage.looks["B"] = np.array([0., 10]), np.array([[1., 0], [1, 0]])             # B walks east with the back to the east: it goes backwards
        rows = [{"at": at, "on": ["B"], "facing": True, "yaw": 0, "pitch": 0, "distance": 10} for at in (104, 106)]
        behind = self.stage.pose(rows, 105)["place"] - self.stage.place("B", 105) - (0, 1, 0)
        np.testing.assert_allclose(behind, (10, 0, 0), atol=1e-3)
        self.assertEqual(self.stage.back("A", 104, 106), 0)              # a clip that does not say

    def test_grass_close_to_a_hero_is_told_but_does_not_push_the_camera(self):
        rows = [{"at": at, "on": ["A"], "yaw": 0, "pitch": 5, "distance": 10} for at in (100, 102)]
        self.stage.walls = np.zeros((0, 3, 3))
        self.assertIsNone(self.stage.check(rows, (100, 102), 16 / 9))
        self.stage.walls, self.stage.near = np.array([[[-3., 0, 1], [3, 0, 1], [0, 4, 1]]]), None        # a metre in front of A, who stands at the origin
        self.assertEqual(self.stage.room(rows, (100, 102))[1].min(), 1)
        self.assertEqual(self.stage.check(rows, (100, 102), 16 / 9), ["hid", 0, "A"])
        self.stage.walls, self.stage.near = self.stage.walls - (0, 3.4, 0), None                         # only the feet
        self.assertIsNone(self.stage.check(rows, (100, 102), 16 / 9))

    def test_the_numbers_of_a_place_bring_the_camera_there(self):
        rows = [{"at": 102, "on": ["B"], "yaw": 10, "pitch": 20, "distance": 9}, {"at": 104, "on": ["B"], "yaw": 40, "pitch": 30, "distance": 12}]
        there = self.stage.pose(rows, 104)["place"] + (2, 1, -1)
        rows[1].update(self.stage.numbers(rows, 1, 104, there))
        np.testing.assert_allclose(self.stage.pose(rows, 104)["place"], there, atol=.06)

    def test_a_point_pulled_on_the_screen_lies_under_the_mouse(self):
        from aov.studio.way import Eye, near, pulled
        eye, size, start = Eye(np.array([0., 12, 20]), np.array([0., 0, 0]), .4, 16 / 9), (1280, 720), np.array([1., 3, 2])
        for upright in (False, True):
            spot = pulled(eye, size, *(eye.on([start], size)[0] + (30, -40)), start, upright)
            seen = eye.on([spot], size)[0] - eye.on([start], size)[0]
            self.assertAlmostEqual(seen[1], -40, 1)
            if upright:
                np.testing.assert_allclose(spot[[0, 2]], start[[0, 2]])
            else:
                self.assertAlmostEqual(spot[1], start[1])
                self.assertAlmostEqual(seen[0], 30, 1)
        self.assertEqual(near(eye, size, [start], *eye.on([start], size)[0]), 0)
        self.assertIsNone(near(eye, size, [start], 5, 5))


class CommandTests(unittest.TestCase):
    def test_a_cover_comes_grows_and_goes(self):
        one = covered(None, "bars", ["801", "803"])
        self.assertEqual(one, {"when": [[801, 803]]})
        self.assertEqual(covered(one, "bars", ["none", "802"]), None)
        self.assertEqual(covered({"height": 2, **one}, "bars", ["all"]), {"height": 2})
        self.assertIs(covered(None, "fog", ["all"]), True)
        self.assertRaises(ValueError, covered, None, "fog", ["803", "803"])

    def test_pieces_keep_their_pictures_when_the_shot_begins_earlier(self):
        rows = [{"id": "a", "shot": "a", "from": 0, "long": 1.0}, {"id": "b", "shot": "b", "from": 0, "long": 2.0}, {"id": "a#2", "shot": "a", "from": 1.0, "long": 1.0}]
        new = retimed(rows, "a", -.5, .25)
        self.assertEqual([(r["from"], r["long"]) for r in new], [(0, 1.5), (0, 2.0), (1.5, 1.25)])



class CopyTests(unittest.TestCase):
    """Qt's loader knows no steps and drops a key that equals the one before it."""

    def test_a_step_gets_a_key_just_before_it(self):
        from aov.studio.light import steps
        times, rows = steps(np.array([0., 4, 9]), np.array([[1.], [0], [1]]))
        for at, value in ((0, 1), (3.9, 1), (4, 0), (8.9, 0), (9, 1)):
            self.assertAlmostEqual(float(np.interp(at, times, rows[:, 0])), value, 3)

    def test_the_last_key_of_a_rest_differs_from_the_one_before(self):
        from aov.studio.light import NOTHING, held
        rows = np.array([[5.], [5], [5], [9], [9]])
        out = held(rows)
        self.assertNotEqual(out[2, 0], out[1, 0])
        np.testing.assert_allclose(out, rows, atol=10 * NOTHING)
        self.assertEqual(out[1, 0], out[0, 0])                           # that one may go

    def test_no_track_of_the_copy_jumps(self):
        from aov.studio.light import MADE, rewritten
        from aov.studio.stage import numbers_of
        times, shown = np.array([0, 4], np.float32), np.array([[1, 1, 1], [0, 0, 0]], np.float32)
        body = times.tobytes() + shown.tobytes()
        tree = {"asset": {"version": "2.0"}, "buffers": [{"byteLength": len(body)}], "bufferViews": [{"buffer": 0, "byteLength": 8}, {"buffer": 0, "byteOffset": 8, "byteLength": 24}], "nodes": [{"name": "A"}],
                "accessors": [{"bufferView": 0, "componentType": 5126, "count": 2, "type": "SCALAR"}, {"bufferView": 1, "componentType": 5126, "count": 2, "type": "VEC3"}],
                "animations": [{"samplers": [{"input": 0, "output": 1, "interpolation": "STEP"}], "channels": [{"sampler": 0, "target": {"node": 0, "path": "scale"}}]}]}
        head = json.dumps(tree).encode()
        head += b" " * (-len(head) % 4)
        data = rewritten(struct.pack("<III", 0x46546C67, 2, 28 + len(head) + len(body)) + struct.pack("<II", len(head), 0x4E4F534A) + head + struct.pack("<II", len(body), 0x004E4942) + body)
        self.assertIn(MADE.encode(), data[:300])
        size = struct.unpack_from("<I", data, 12)[0]
        tree, body = json.loads(data[20:20 + size]), data[28 + size:]
        sampler = tree["animations"][0]["samplers"][0]
        self.assertEqual(sampler["interpolation"], "LINEAR")
        times, rows = numbers_of(tree, body, sampler["input"])[:, 0], numbers_of(tree, body, sampler["output"])
        self.assertGreater(np.interp(3.9, times, rows[:, 0]), .999)      # there until the end, not half gone after half the time
        self.assertEqual(rows[-1, 0], 0)


class MapTests(unittest.TestCase):
    def test_every_tower_stands_and_nobody_walks_on_it(self):
        from aov.studio.light import untouched
        tree = {"asset": {"version": "2.0"}, "scenes": [{"nodes": [0, 1, 2, 3]}],
                "nodes": [{"name": "Map art scene"}, {"name": "Tower_Blue_Up_01", "scale": [0, 0, 0], "extras": {"kind": "tower"}},
                          {"name": "Tower_Red_Up_01", "scale": [1, 1, 1], "extras": {"kind": "tower"}}, {"name": "A tracking root", "children": [4]}, {"name": "body"}],
                "animations": [{"samplers": [], "channels": [{"sampler": 0, "target": {"node": 1, "path": "scale"}}, {"sampler": 1, "target": {"node": 3, "path": "translation"}}]}]}
        head, body = json.dumps(tree).encode(), b"12345678"
        head += b" " * (-len(head) % 4)
        data = untouched(struct.pack("<III", 0x46546C67, 2, 28 + len(head) + len(body)) + struct.pack("<II", len(head), 0x4E4F534A) + head + struct.pack("<II", len(body), 0x004E4942) + body)
        size = struct.unpack_from("<I", data, 12)[0]
        out = json.loads(data[20:20 + size])
        self.assertEqual((struct.unpack_from("<I", data, 8)[0], data[-8:]), (len(data), body))
        self.assertEqual(out["scenes"][0]["nodes"], [0, 1, 2])
        self.assertEqual([out["nodes"][n]["scale"] for n in (1, 2)], [[1, 1, 1]] * 2)
        self.assertNotIn("animations", out)


class BelowTests(unittest.TestCase):
    def test_a_clip_that_was_exported_again_is_not_taken_for_the_one_on_the_stage(self):
        from types import SimpleNamespace
        from aov.studio.light import Theatre
        with tempfile.TemporaryDirectory() as folder:
            glb = stage_file(folder)
            thing = SimpleNamespace(findChild=lambda *_: None)
            theatre = Theatre(thing, thing)
            theatre.clip, theatre.made = str(glb), glb.stat().st_mtime
            self.assertTrue(theatre.holds(glb))
            os.utime(glb, (1, 1))
            self.assertFalse(theatre.holds(glb))

    def test_the_keys_of_movements_are_left_alone(self):
        from aov.studio.light import below

        class Thing:
            def __init__(self, kind, *inside):
                self.kind, self.inside = kind, inside

            def children(self):
                assert self.kind != "QQuickKeyframeGroup", "a million objects"
                return self.inside

            def metaObject(self):
                return self

            def className(self):
                return self.kind
        found = below(Thing("Loader", Thing("Timeline", Thing("QQuickKeyframeGroup", Thing("Keyframe"))), Thing("Node", Thing("Material"))))
        self.assertEqual({one.kind for one in found}, {"Timeline", "QQuickKeyframeGroup", "Node", "Material"})


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "needs PySide6")
class DrawnTests(unittest.TestCase):
    """Only here something is really drawn in 3D without a window, as the light pictures and the map are."""

    def run_(self, *words, **env):
        world = {k: v for k, v in os.environ.items() if k not in ("QT_QPA_PLATFORM", "QSG_RHI_BACKEND")} | env | {"PYTHONPATH": str(Path(__file__).parent.parent)}
        return subprocess.run([sys.executable, *map(str, words)], capture_output=True, text=True, timeout=120, cwd=Path(__file__).parent.parent, env=world)

    @unittest.skipUnless(sys.platform in ("win32", "darwin") or os.environ.get("DISPLAY"), "Qt's offscreen asks an X server for OpenGL")
    def test_a_body_is_seen_where_it_walks(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            done = self.run_("-c", """
import json, sys, time
from aov.studio.light import hall
app, view, theatre = hall([640, 360])
theatre.open(sys.argv[1]); app.processEvents()
pose, out, begun = theatre.stage.pose([{"at": 100, "on": ["A"], "yaw": 0, "pitch": 0, "distance": 20, "fov": 60, "lift": 0}], 100), [], time.time()
for second in (100, 105, 110):
    theatre.at(second); theatre.aim(theatre.eye, pose); theatre.focus(pose)
    picture = view.grabWindow()
    across = [picture.pixelColor(x, 180) for x in range(picture.width())]
    red = [x for x, c in enumerate(across) if c.red() > 2 * c.blue() + 20]
    out.append([picture.width(), picture.height(), picture.pixelColor(5, 5).name(), sum(red) / len(red) / 640 if red else None])
from PySide6.QtQuick import QSGRendererInterface
print(json.dumps({"seen": out, "by": view.rendererInterface().graphicsApi().name, "on": app.platformName(), "took": time.time() - begun}))
""", stage_file(folder, body=True))
            self.assertEqual(done.returncode, 0, done.stderr[-1500:])
            told = json.loads(done.stdout.splitlines()[-1])
            self.assertEqual([row[:2] for row in told["seen"]], [[640, 360]] * 3)
            self.assertEqual({row[2] for row in told["seen"]}, {"#93a4b4"})
            at = [row[3] for row in told["seen"]]
            self.assertAlmostEqual(at[0], .5, 1)
            self.assertTrue(at[0] + .1 < at[1] < at[2] - .1, at)
            map_ = Path(folder) / "map.jpg"
            done = self.run_("-m", "aov.studio.light", Path(folder) / "clip.glb", "--map", map_)
            self.assertTrue(map_.exists(), done.stderr[-1500:])

    @unittest.skipUnless(sys.platform == "win32", "only there Qt opens a box")
    def test_without_a_graphics_card_the_command_ends_and_says_why(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            done = self.run_("-m", "aov.studio.light", stage_file(folder, body=True), "--map", Path(folder) / "map.jpg", QT_QPA_PLATFORM="offscreen", QSG_RHI_BACKEND="opengl")
            self.assertEqual(done.returncode, 1)
            self.assertIn("Failed to initialize graphics backend", done.stderr)


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "needs PySide6")
class NeedleTests(unittest.TestCase):
    def setUp(self):
        from types import SimpleNamespace
        from aov.studio.takes import Takes
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        stage_file(folder.name)
        self.takes = Takes(SimpleNamespace(told={}, reshaped=lambda: None))
        row = {"on": ["A"], "yaw": 0}
        self.takes.film = {"folder": folder.name, "shots": [{"name": n, "clip": "clip", "span": [a, b], "camera": [{"at": a, **row}, {"at": b, **row}]} for n, a, b in (("one", 102, 104), ("two", 104, 105))]}
        self.takes.name = "one"
        self.takes.first = {s["name"]: json.loads(json.dumps(s)) for s in self.takes.film["shots"]}

    def test_a_shot_without_a_scene_takes_the_one_before_off_the_screen(self):
        told = []
        self.takes.loaded.connect(lambda: told.append(self.takes.ready()))
        self.takes.film["shots"][1]["clip"] = "not there"
        self.takes.see("two")
        self.assertEqual(told[-1:], [False])

    def test_a_drawing_the_window_took_away_is_told_nothing_more(self):
        """With many shots the cards are made anew all the time; those gone were still called: "Internal C++ object (Setup) already deleted"."""
        import gc
        import shiboken6
        from unittest import mock
        from PySide6.QtGui import QGuiApplication
        from aov.studio.takes import Path_, Plan, Setup
        self.app = QGuiApplication.instance() or QGuiApplication([])
        signals = [getattr(self.takes, n) for n in ("looked", "changed", "loaded", "settled")]
        for kind in (Setup, Path_, Plan):
            for card in ("", "angle:side"):
                item, wrong = kind(), []
                item.setProperty("takes", self.takes)
                if kind is Setup:
                    item.setProperty("card", card)
                    self.takes.playing_ = bool(card)     # a card waits until the film stands, which is when it was called after its end
                    item.later()
                    self.takes.playing_ = False
                    self.assertEqual(item.late, bool(card))
                shiboken6.delete(item)                   # as QML does; Python still holds it
                with mock.patch.object(sys, "excepthook", lambda *a: wrong.append(a[1])):
                    for signal in signals:
                        signal.emit()
                self.assertEqual(wrong, [], kind.__name__)
        gc.collect()

    def test_no_scene_is_loaded_while_the_window_moves(self):
        from types import SimpleNamespace
        opened, takes = [], self.takes
        takes.theatre = SimpleNamespace(open=opened.append, clip=None, theme=lambda *_: None, holds=lambda glb: False, stage=None)
        takes.paint = lambda: None
        takes.wait(True)
        takes.raise_()
        self.assertEqual(opened, [])
        takes.wait(False)
        self.assertEqual(len(opened), 1)
        takes.wait(True)
        takes.wait(False)                                # nothing was asked for meanwhile
        self.assertEqual(len(opened), 1)

    def test_the_needle_goes_both_ways_and_a_little_beside_the_shot(self):
        for w, there in ((.8, .8), (.1, .1), (-.5, -.5), (-9, -1), (9, 2.5)):          # the clip begins two seconds before the shot; three are looked at after it
            self.takes.seek(w)
            self.assertAlmostEqual(self.takes.w, there)

    def test_picture_by_picture_into_the_next_shot_and_back(self):
        self.takes.seek(0)
        for _ in range(3):
            self.takes.frame(1)
        self.assertAlmostEqual(self.takes.second(), 102.1)
        self.takes.frame(-1)
        self.assertAlmostEqual(self.takes.second(), 102 + 2 / 30)
        self.takes.frame(-10)
        self.takes.frame(-1)
        self.assertEqual((self.takes.name, self.takes.w), ("one", 0))    # nothing comes before the first
        self.takes.seek(1)
        self.takes.frame(1)
        self.assertEqual((self.takes.name, self.takes.w), ("two", 0))
        self.takes.frame(-1)
        self.assertEqual((self.takes.name, self.takes.w), ("one", 1))

    def test_shots_are_cut_added_joined_and_all_of_it_taken_back(self):
        takes, names = self.takes, lambda: [s["name"] for s in self.takes.film["shots"]]
        takes.seek(.5)
        self.assertEqual((takes.able["split"], takes.able["join"], takes.able["drop"]), (True, True, True))
        takes.split_here()
        self.assertEqual((names(), takes.name), (["one", "one+2", "two"], "one+2"))
        self.assertEqual([s["span"] for s in takes.film["shots"]], [[102, 103], [103, 104], [104, 105]])
        takes.join_next()
        self.assertEqual((names(), takes.shot("one+2")["span"]), (["one", "one+2"], [103, 105]))
        takes.drop_shot()
        self.assertEqual((names(), takes.name), (["one"], "one"))
        takes.drop_shot()                                # the last one stays
        self.assertEqual(names(), ["one"])
        for _ in range(3):
            takes.step(True)
        self.assertEqual((names(), takes.shot("one")["span"]), (["one", "two"], [102, 104]))

    @unittest.skipUnless(templates.catalog(), "needs camera-movements of the skill")
    def test_time_stops_at_the_needle_and_everything_behind_it_follows(self):
        takes = self.takes
        takes.seek(.5)
        self.assertTrue(takes.able["stop"])
        takes.stop_here()
        shots = takes.film["shots"]
        self.assertEqual([s.get("joins") for s in shots], [None, "one", takes.name, None])
        self.assertEqual((takes.reach(takes.shot())[0], takes.get_now()["move"], takes.able["split"]), (103, "time_slice", False))
        takes.pull(takes.name, 1, 105, 0)                # longer than the match goes on: it stands
        self.assertEqual(takes.shot()["span"], [103, 105])
        takes.pull("one", 1, 102.8, 0)                   # stops earlier now
        self.assertEqual([takes.film["shots"][1]["camera"][0]["freeze"], takes.film["shots"][2]["span"]], [102.8, [102.8, 104]])

    def test_a_choice_by_hand_is_left_alone_by_the_search(self):
        shot = self.takes.shot()
        shot["aim"] = []
        self.takes.move("in")
        self.assertNotIn("aim", self.takes.shot())
        self.assertEqual(self.takes.get_now()["move"], "in")
        self.takes.whole("distance", 10)
        self.assertAlmostEqual(self.takes.get_now()["whole"]["distance"], 10, 1)
        self.assertEqual(self.takes.get_now()["move"], "in")                  # the move stays

    @unittest.skipUnless(templates.catalog(), "needs camera-movements of the skill")
    def test_a_move_is_tried_without_changing_anything_and_ends_with_the_hand(self):
        takes = self.takes
        before, names = json.dumps(takes.film["shots"]), {r["name"] for r in takes.templates()}
        self.assertTrue({"orbit", "dolly_zoom", "in"} <= names)
        self.assertIsNotNone(takes.tried("orbit"))
        self.assertIsNone(takes.tried("teleport"))
        self.assertEqual(json.dumps(takes.film["shots"]), before)
        takes.move("orbit")
        self.assertEqual((takes.get_now()["move"], takes.get_now()["flip"]), ("orbit", False))
        takes.flip(True)
        takes.much(.8)
        self.assertEqual((takes.get_now()["amount"], takes.get_now()["flip"]), (.8, True))
        takes.pull("one", 1, 104.5, 0)
        self.assertEqual((takes.shot()["camera"][-1]["at"], takes.get_now()["move"]), (takes.shot()["span"][1], "orbit"))
        takes.take_end(0)
        takes.put("pitch", 20)                           # a point by hand: from now on a way of its own
        self.assertNotIn("move", takes.shot())
        while takes.past:
            takes.step(True)
        self.assertEqual(json.loads(json.dumps(takes.film["shots"])), json.loads(before))

    @unittest.skipUnless(templates.catalog(), "needs camera-movements of the skill")
    def test_a_move_that_cannot_be_made_says_why_instead_of_failing(self):
        takes, said = self.takes, []
        takes.work.tell = said.append
        off = lambda: {r["name"]: r["why"] for r in takes.templates() if r["off"]}
        self.assertNotIn("time_slice", off())
        takes.film["shots"][0]["clip"] = "not there"
        self.assertEqual(off(), {n: "scene" for n in ("tripod", "rack_focus", "time_slice")})
        before = json.dumps(takes.film["shots"])
        takes.move("rack_focus")
        self.assertEqual((said, json.dumps(takes.film["shots"])), (["shots.move_scene"], before))

    def on_stage(self):
        """The takes with a scene that needs no window."""
        from aov.studio.stage import Stage
        takes, clip = self.takes, next(iter(Path(self.takes.film["folder"]).glob("*.glb")))
        takes.theatre = SimpleNamespace(clip=str(clip), holds=lambda glb: True, stage=Stage(clip))
        takes.paint, takes.look_ahead, takes.work.tell = lambda: None, lambda: None, lambda text="": None
        return takes

    @unittest.skipUnless(templates.catalog(), "needs camera-movements of the skill")
    def test_the_camera_in_somebodys_eyes_can_still_be_changed(self):
        from aov.studio.takes import tunable
        takes = self.on_stage()
        seen = lambda: takes.stage_of(takes.shot()).pose(takes.shot()["camera"], 103)
        before = seen()
        for change in (lambda: takes.show_path(True), lambda: takes.put("yaw", 20), lambda: takes.style("side"), lambda: takes.move("orbit")):
            takes.move("pov")
            self.assertIn("eyes", takes.shot()["camera"][0])
            change()
            self.assertTrue(tunable(takes.shot()))
            self.assertFalse(any({"eyes", "turn", "nod"} & set(row) for row in takes.shot()["camera"]))
            takes.show_path(False)
        takes.move("pov")
        ahead = lambda: (seen()["target"] - seen()["place"]) / 5
        straight = ahead()
        takes.whole("turn", 90)
        self.assertAlmostEqual(float(straight @ ahead()), 0, 5)
        self.assertGreater(float(np.cross(straight, ahead())[1]) * -1, .99)              # to the right
        takes.whole("nod", 30)
        self.assertAlmostEqual(float(ahead()[1]), .5, 5)
        self.assertEqual(takes.now["eyes"], {"turn": 90, "nod": 30})
        self.assertEqual((takes.now["says"], takes.now["angle"]), ("move.pov", ""))             # not "over the shoulder", where the move began
        takes.seek(.5)
        takes.split_here()                               # both halves stay in the eyes
        self.assertEqual([(s["camera"][0].get("eyes"), s["camera"][0].get("turn"), tunable(s)) for s in takes.film["shots"][:2]], [("A", 90, True)] * 2)
        while takes.past:
            takes.step(True)
        np.testing.assert_allclose(seen()["place"], before["place"])

    @unittest.skipUnless(templates.catalog(), "needs camera-movements of the skill")
    def test_a_film_whose_first_person_shot_was_locked_opens_again(self):
        from aov.studio.takes import tunable
        row = {"on": ["A"], "facing": True, "yaw": -19.0, "pitch": 8.5, "distance": 5.88, "fov": 75.0, "lift": 1.6, "eyes": "A"}
        shot = {"name": "one", "clip": "clip", "span": [102, 104], "camera": [{"at": 102, **row}, {"at": 104, **row, "distance": 3}]}     # as a drawn path left it
        self.assertFalse(tunable(shot))
        self.assertTrue(tunable(templates.healed(shot)))
        self.assertEqual((shot["move"]["name"], shot["camera"][0]["eyes"]), ("pov", "A"))
        cut = {"name": "x", "clip": "clip", "span": [1, 2], "camera": [{"at": 1, "eyes": "A", "on": ["B"]}, {"at": 1.5, "on": ["A"], "cut": True}]}      # made by a script on purpose
        self.assertEqual(templates.healed(json.loads(json.dumps(cut))), cut)

    @unittest.skipUnless(templates.catalog(), "needs camera-movements of the skill")
    def test_nothing_the_window_offers_locks_a_shot(self):
        """Hundreds of clicks in any order: every shot can still be changed, its camera stands somewhere, and all of it can be taken back."""
        import random
        from aov.scene.film_shots import recipes
        from aov.studio.stage import KEYS, LIMITS
        from aov.studio.takes import tunable
        dice = random.Random(7)
        takes = self.on_stage()
        first = json.dumps(takes.film["shots"])
        row = lambda: dice.randrange(len(takes.shot()["camera"]))
        hits = {
            "angle": lambda: takes.style(dice.choice(list(recipes()["angles"]))), "move": lambda: takes.move(dice.choice(list(templates.catalog()))), "pov": lambda: takes.move("pov"),
            "much": lambda: takes.much(dice.random()), "flip": lambda: takes.flip(dice.random() > .5), "whole": lambda: takes.whole(k := dice.choice(KEYS), dice.uniform(*LIMITS[k])),
            "look": lambda: takes.shot()["camera"][0].get("eyes") and takes.whole(dice.choice(["turn", "nod"]), dice.uniform(-90, 90)),
            "path": lambda: takes.show_path(dice.random() > .5), "end": lambda: takes.take_end(row()), "put": lambda: takes.put(k := dice.choice(KEYS), dice.uniform(*LIMITS[k])),
            "split": lambda: (takes.seek(dice.random()), takes.split_here()), "join": takes.join_next, "add": takes.add_shot, "drop": takes.drop_shot, "stop": lambda: (takes.seek(dice.random()), takes.stop_here()),
            "match": takes.meet_last, "pull": lambda: takes.pull(takes.name, dice.randrange(2), dice.uniform(100, 110), .05), "reset": takes.reset, "clear": takes.clear,
            "see": lambda: takes.see(dice.choice(takes.film["shots"])["name"]), "back": lambda: takes.step(dice.random() > .3), "tall": lambda: takes.set_upright(dice.random() > .5),
            "look at": lambda: takes.look_at(dice.choice("AB")), "swing": lambda: takes.swing(dice.uniform(-40, 40), dice.uniform(-20, 20), dice.uniform(.7, 1.4)), "head": lambda: takes.head(dice.choice(["turn", "nod", "fov"]), dice.uniform(-90, 90)),
            "mark": lambda: takes.mark(dice.uniform(99, 111), dice.uniform(99, 111)), "here": lambda: takes.mark_here(dice.randrange(2)), "take": takes.take, "go": lambda: takes.go_to(dice.uniform(98, 112)), "other": takes.other_angle,
            "taste": lambda: takes.taste("move:" + dice.choice(list(templates.catalog()))), "drop point": takes.drop}
        done = []
        for _ in range(700):
            name = dice.choice(list(hits))
            if len(takes.film["shots"]) > 9 and name in ("add", "split", "stop", "take"):
                name = "drop"
            hits[name]()
            done.append(name)
            self.assertIsNotNone(takes.shot(), f"{takes.name} is gone after {done[-6:]}")
            for shot in takes.film["shots"]:
                told = f"{shot['name']} after {done[-6:]}: {json.dumps(shot)}"
                self.assertTrue(tunable(shot), told)
                self.assertGreater(shot["span"][1] - shot["span"][0], .39, told)
                for second in (*shot["span"], sum(shot["span"]) / 2):
                    pose = takes.stage_of(shot).pose(shot["camera"], second)
                    self.assertTrue(np.isfinite([*pose["place"], *pose["target"], pose["fov"]]).all(), told)
                    self.assertTrue(5 < pose["fov"] < 120, told)
            json.dumps(takes.now), takes.able, takes.shots
        while takes.past:
            takes.step(True)
        self.assertEqual(json.loads(json.dumps(takes.film["shots"])), json.loads(first))

    def test_the_window_and_a_command_make_the_light_copy_at_once(self):
        """A clip that has just been exported is wanted by both; one wrote into the half file of the other, and the picture stayed grey."""
        from concurrent.futures import ThreadPoolExecutor
        from unittest import mock
        from aov.studio import light
        clip, real = next(iter(Path(self.takes.film["folder"]).glob("*.glb"))), light.rewritten

        def slow(data):
            time.sleep(.05)
            return real(data)
        with mock.patch.object(light, "rewritten", slow), ThreadPoolExecutor(4) as pool:
            made = list(pool.map(light.light, [clip] * 4))
        self.assertEqual(made, [clip.with_suffix(".light.glb")] * 4)
        self.assertEqual(made[0].read_bytes(), real(clip.read_bytes()))
        self.assertEqual(list(clip.parent.glob("*.part")), [])

    def acted(self):
        """The takes with a fight that is told: A hits B at 103 and 105 and B falls at 106; C is somewhere."""
        takes = self.on_stage()
        takes.film["match"] = "1"
        for shot in takes.film["shots"]:
            shot["fight"] = 1
        fight = {"number": 1, "clip": "clip", "start": 100, "end": 110, "kind": "solo", "main": 0, "who": [0, 1], "people": [1, 1], "score": [1, 0], "blows": [], "low": [], "multi": None,
                 "kills": [{"at": 106, "by": 0, "who": 1, "place": [0, 0]}], "acts": [[101, 1, 1, 0, .1], [103, 0, 1, 1, .3], [105, 0, 3, 1, .5]]}
        takes.work.told = {"1": {"heroes": [{"name": "A"}, {"name": "B"}], "folder": takes.film["folder"], "clips": [], "fights": [fight]}}
        return takes

    def test_any_seconds_of_the_fight_become_a_shot(self):
        takes = self.acted()
        lane = takes.lane
        self.assertEqual((lane["span"], len(lane["shots"]), len(lane["acts"]), len(lane["kills"])), ([100, 110], 2, 3, 1))
        takes.film["cast"] = {"hero": "A"}
        takes.work.told["1"]["fights"][0]["spells"] = [[102, 0, 80115], [104, 1, 80108], [120, 0, 80115]]
        self.assertEqual([(a["at"], a["slot"], a["star"], a.get("flash")) for a in takes.lane["acts"]], [(101, 1, False, None), (103, 1, True, None), (105, 3, True, None), (102, 5, True, True), (104, 5, False, False)])
        takes.mark(107.5, 105.5)
        self.assertEqual(takes.range, [105.5, 107.5])
        name = takes.take()
        made = takes.shot()
        self.assertEqual((takes.name, made["span"], takes.range), (name, [105.5, 107.5], []))
        self.assertEqual(made["camera"][0]["on"], ["A", "B"])            # the kill: who did it, and whom
        self.assertEqual([s["span"][0] for s in takes.film["shots"]], sorted(s["span"][0] for s in takes.film["shots"]))
        takes.step(True)
        self.assertEqual(len(takes.film["shots"]), 2)
        for a, b in ((102, 102), (102, 102.2)):
            takes.mark(a, b)
            self.assertEqual((takes.take(), len(takes.film["shots"])), ("", 2))                 # nothing, or too short
        takes.go_to(104.5)
        self.assertEqual((takes.name, takes.second()), ("two", 104.5))
        takes.go_to(109)                                                 # no shot shows it: the camera waits
        self.assertEqual((takes.name, takes.second()), ("two", 109))
        takes.mark_here(1)
        self.assertEqual(takes.range[1], 109)
        self.assertLess(takes.range[0], 108.5)

    def test_all_shots_are_chosen_again_and_the_old_ones_come_back(self):
        takes = self.acted()
        takes.film["cast"] = {"hero": "A", "foe": "B"}
        takes.film["rest"] = {"timeline": {"clips": ["mine"]}}
        takes.quiet_stage = lambda glb: takes.theatre.stage
        takes.behind = lambda work: work()                               # no thread
        first = json.loads(json.dumps(takes.film["shots"]))
        seen = set()
        for pace, other in (("quick", False), ("", True), ("", True), ("calm", False)):
            takes.choose(pace, other)
            self.assertFalse(takes.choosing)
            shots = takes.film["shots"]
            self.assertTrue(all(s["fight"] == 1 and s["clip"] == "clip" for s in shots))
            self.assertTrue(any(s["span"][0] < 106 < s["span"][1] for s in shots))
            self.assertIn(takes.name, [s["name"] for s in shots])
            self.assertIsNone(takes.film["rest"]["timeline"])            # an edit of shots that are gone
            seen.add(json.dumps(shots))
        self.assertEqual((takes.pace, takes.film["plan"]), ("calm", {"pace": "calm", "variant": 2}))
        self.assertGreater(len(seen), 2)
        for _ in range(4):
            takes.step(True)
        self.assertEqual((json.loads(json.dumps(takes.film["shots"])), takes.film["rest"]["timeline"]), (first, {"clips": ["mine"]}))

    def test_the_hand_on_the_picture_goes_round_and_nearer(self):
        takes = self.on_stage()
        row = lambda: takes.shot()["camera"][0]
        takes.style("side")
        takes.past.clear()
        yaw, far = row()["yaw"], row()["distance"]
        takes.hold(True)
        for _ in range(4):
            takes.swing(5, 0, 1)
        takes.hold(False)
        self.assertEqual((round(row()["yaw"] - yaw), len(takes.past)), (20, 1))                  # one pull is one step back
        takes.swing(0, 0, 1.5)
        self.assertAlmostEqual(row()["distance"] / far, 1.5, 1)
        for _ in range(40):
            takes.swing(0, 20, 2)                                        # never out of what a camera can do
        self.assertTrue(takes.able["split"] or takes.now["tunable"])
        takes.move("pov")
        takes.swing(30, 10, 1)
        self.assertEqual(takes.now["eyes"], {"turn": 30, "nod": 10})
        takes.head("turn", 0)
        self.assertEqual(takes.now["eyes"]["turn"], 0)

    def test_somebody_else_is_filmed_from_the_same_side(self):
        takes = self.on_stage()
        takes.style("side")
        before = {k: takes.shot()["camera"][0][k] for k in ("pitch", "distance")}
        takes.look_at("B")
        now = takes.shot()["camera"][0]
        self.assertEqual((now["on"][0], {k: now[k] for k in before}), ("B", before))
        takes.step(True)
        self.assertEqual(takes.shot()["camera"][0]["on"][0], "A")

    def test_neighbours_that_look_alike_are_told_and_changed(self):
        from aov.studio import camera
        takes = self.on_stage()
        one, two = takes.film["shots"]
        for shot in (one, two):
            takes.name = shot["name"]
            takes.style("side")
        one, two = takes.film["shots"]
        self.assertTrue(camera.alike(one, two, takes.stage_of))
        self.assertEqual(takes.alike, [1, 2])                            # their numbers
        takes.name = "two"
        takes.other_angle()
        self.assertFalse(camera.alike(*takes.film["shots"], takes.stage_of))
        self.assertEqual(takes.alike, [])

    def test_the_film_is_played_through_once_and_a_shot_again_only_when_asked(self):
        takes = self.takes
        clip = next(iter(Path(takes.film["folder"]).glob("*.glb")))
        takes.theatre = SimpleNamespace(clip=str(clip), holds=lambda glb: True)
        takes.paint = takes.settle = takes.look_ahead = lambda: None

        def play(most=400):
            """The shots that were gone through."""
            takes.toggle()
            gone = [takes.name]
            for _ in range(most):
                if not takes.playing_:
                    break
                takes.tick -= .1                         # a tenth of a second has passed
                takes.on_beat()
                gone += [takes.name] if takes.name != gone[-1] else []
            takes.stop()
            return gone
        self.assertEqual((play(), takes.w, takes.playing_), (["one", "two"], 1.0, False))
        self.assertEqual(play(), ["one", "two"])         # from the end of the film: from its start
        takes.loop = True
        takes.visit("one", .5)
        self.assertEqual(play(100), ["one"])
        takes.loop = False
        takes.trial = {"name": "move:in", "rows": takes.shot()["camera"], "w": .9, "span": [102, 104]}
        for _ in range(5):
            takes.tick = time.perf_counter() - .1
            takes.on_beat()
        self.assertEqual(takes.trial["w"], 1.0)          # what is tried stands at its end too

    @unittest.skipUnless(templates.catalog(), "needs camera-movements of the skill")
    def test_a_card_keeps_its_picture_while_nothing_it_shows_has_changed(self):
        takes = self.takes
        clip = next(iter(Path(takes.film["folder"]).glob("*.glb")))
        takes.theatre = SimpleNamespace(clip=str(clip), holds=lambda glb: True)
        takes.paint = takes.settle = takes.look_ahead = lambda: None
        orbit = takes.picture_of("move:orbit")
        self.assertTrue(orbit)
        self.assertNotEqual(orbit, takes.picture_of("move:in"))
        self.assertEqual(takes.picture_of("angle:close"), "")                # not found yet
        takes.seek(.7)
        self.assertEqual(takes.picture_of("move:orbit"), orbit)
        takes.whole("distance", 15)
        self.assertNotEqual(takes.picture_of("move:orbit"), orbit)
        takes.step(True)
        self.assertEqual(takes.picture_of("move:orbit"), orbit)              # taken back: the old picture will do

    def test_another_angle_does_not_ask_for_the_pictures_again(self):
        shot = self.takes.shot()
        before = self.takes.key_of(shot)
        shot["camera"] = [{**r, "facing": True, "yaw": 40, "pitch": 12} for r in shot["camera"]]
        self.assertEqual(self.takes.key_of(shot), before)
        shot["span"] = [102, 103]
        self.assertNotEqual(self.takes.key_of(shot), before)

    def test_a_tilted_camera_turns_the_picture(self):
        row, spot = {"at": 102, "on": ["A"], "yaw": 0, "pitch": 5, "distance": 8, "fov": 50}, [0, 1, 0]
        stage = self.takes.stage_of(self.takes.shot())
        level, tilted = (stage.pose([{**row, "roll": r}], 102) for r in (0, 90))
        spot = level["target"] + (0, 1, 0)
        x, y, _ = stage.seen(level, spot, 1)
        self.assertAlmostEqual(x, .5, 3)
        self.assertLess(y, .45)
        x, y, _ = stage.seen(tilted, spot, 1)            # turned to the left as in Blender: what was up lies to the right
        self.assertGreater(x, .55)
        self.assertAlmostEqual(y, .5, 2)
        moved = stage.pose([{**row, "side": 2, "ahead": 3}], 102)
        np.testing.assert_allclose(moved["target"] - level["target"], (2, 0, -3), atol=1e-6)

    def test_a_drawing_that_is_gone_is_not_asked_to_draw(self):
        program = """
from PySide6.QtCore import QEvent, QObject, QUrl, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine, qmlRegisterType
from aov.studio.takes import Path_, Plan
class Takes(QObject):
    changed, loaded, looked = Signal(), Signal(), Signal()
    name = "one"
app = QGuiApplication([])
for kind in (Plan, Path_):
    qmlRegisterType(kind, "Studio", 1, 0, kind.__name__.strip("_") + "Drawing")
engine, takes = QQmlEngine(), Takes()
engine.rootContext().setContextProperty("theirs", takes)
part = QQmlComponent(engine)
part.setData(b'import QtQuick; import Studio; Item { property bool on: true; Loader { active: parent.on; sourceComponent: Item { PlanDrawing { takes: theirs } PathDrawing { takes: theirs } } } }', QUrl())
root = part.create()
assert root, part.errorString()
takes.looked.emit()
root.setProperty("on", False)
app.processEvents()
app.sendPostedEvents(None, QEvent.Type.DeferredDelete)          # processEvents alone leaves it for later
takes.looked.emit(); takes.changed.emit(); takes.loaded.emit()
print("done")
"""
        done = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=60, cwd=Path(__file__).parent.parent, env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
        self.assertIn("done", done.stdout, done.stderr[-1500:])
        self.assertNotIn("Error", done.stderr)


if __name__ == "__main__":
    unittest.main()

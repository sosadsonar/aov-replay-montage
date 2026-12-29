"""The search for a camera place from which nothing hides the heroes, the camera in plain words, and cutting shots."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

from aov.studio import aim, camera, templates
from aov.studio.stage import Stage
from tests.test_studio_stage import stage_file


def rows(on=("A",), a=100, b=102, **row):
    return [{"at": at, "on": list(on), "yaw": 0, "pitch": 8, "distance": 7, "fov": 50, "lift": 1.5, **row} for at in (a, b)]


class AimTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = stage_file(folder.name)
        self.stage = Stage(self.file)
        self.stage.walls = np.zeros((0, 3, 3))

    def wall(self, *corners):
        self.stage.walls, self.stage.near, self.stage.boxes = np.array([corners], float), None, None

    def test_a_free_view_stays_as_it_is(self):
        way = rows()
        self.assertIs(aim.aimed(self.stage, way, (100, 102), 16 / 9)[0], way)

    def test_grass_in_front_makes_the_camera_go_round_or_up(self):
        self.wall([-3, 0, 1], [3, 0, 1], [0, 4, 1])
        found, left = aim.aimed(self.stage, rows(), (100, 102), 16 / 9)
        self.assertNotEqual(found, rows())
        self.assertLess(left["hid"], .35)
        self.assertLessEqual(found[0]["pitch"], aim.LOW)                 # still a view from low down
        self.assertIsNone(self.stage.check(found, (100, 102), 16 / 9))

    def test_another_hero_in_front_counts_as_well(self):
        self.stage.ways["B"] = np.zeros(1), np.array([[0., 0, 2]])       # right between A and the camera in the south
        self.assertEqual(self.stage.check(rows(), (100, 102), 16 / 9), ["front", 0, "A"])
        self.assertEqual(self.stage.hidden(self.stage.pose(rows(), 100), "A", 100), 0)
        found, left = aim.aimed(self.stage, rows(), (100, 102), 16 / 9)
        self.assertLess(left["front"], .35)

    def test_two_who_stand_apart_are_both_in_the_picture(self):
        way = rows(("A", "B"), 108, 110, pitch=65, distance=10)          # B is ten metres away by then
        self.assertEqual(self.stage.check(way, (108, 110), 16 / 9)[0], "out")
        found, left = aim.aimed(self.stage, way, (108, 110), 16 / 9)
        self.assertEqual(left["out"], 0)

    def test_two_no_picture_can_hold_are_filmed_one_by_one(self):
        self.stage.ways["B"] = np.zeros(1), np.array([[40., 0, 0]])
        shot = lambda **more: {"name": "1-duel", "clip": "clip", "span": [100, 102], "aim": [], "unreal": {}, "camera": rows(("A", "B"), pitch=65, distance=18), **more}
        for one, seen in ((shot(), "A"), (shot(hits=[[101, "B"]]), "B")):                      # who falls has to be seen
            film = {"shots": [one], "bars": {"when": [[100, 102]]}}
            told, = aim.aim(film, stage_of=lambda s: self.stage)
            self.assertEqual((film["shots"][0]["camera"][0]["on"], told["left"]), ([seen], {}))
        self.stage.ways["B"] = np.zeros(1), np.array([[12., 0, 0]])
        film = {"shots": [shot()]}
        aim.aim(film, stage_of=lambda s: self.stage)
        self.assertEqual(film["shots"][0]["camera"][0]["on"], ["A", "B"])

    def test_who_rides_a_dragon_keeps_the_head_on(self):
        self.assertEqual(self.stage.size("A", 101), (2.2, .55))          # nobody measured this one
        way = rows(distance=6)
        self.assertIs(aim.aimed(self.stage, way, (100, 102), 16 / 9)[0], way)
        self.stage.sizes = {("A", second): (4.0, 1.2) for second in range(100, 103)}
        found, left = aim.aimed(self.stage, way, (100, 102), 16 / 9)
        self.assertGreater(found[0]["distance"], 7)
        self.assertEqual(left["out"], 0)

    def test_the_camera_does_not_stand_in_a_dragon_nor_behind_it(self):
        for z in (7, 3):                                                 # where the camera stands; between it and A
            self.stage.beasts, self.stage.sizes = {"Monster 1": (np.zeros(1), np.array([[0., 0, z]]))}, {("Monster 1", second): (6.0, 2.0) for second in range(100, 103)}
            self.assertGreater(self.stage.fronted(self.stage.pose(rows(), 100), "A", 100), .9)
            found, left = aim.aimed(self.stage, rows(), (100, 102), 16 / 9)
            self.assertLess(left["front"], .35)
        self.stage.sizes = {("Monster 1", second): (2.2, .55) for second in range(100, 103)}
        self.assertEqual(self.stage.fronted(self.stage.pose(rows(), 100), "A", 100), 0)         # a frog hides nobody

    def test_a_shot_with_grass_all_round_gets_another_angle(self):
        self.stage.walls = np.array([[[np.sin(a) * 1.4 - np.cos(a) * 2, 0, np.cos(a) * 1.4 + np.sin(a) * 2], [np.sin(a) * 1.4 + np.cos(a) * 2, 0, np.cos(a) * 1.4 - np.sin(a) * 2], [np.sin(a) * 1.4, 6, np.cos(a) * 1.4]]
                                     for a in np.linspace(0, 2 * np.pi, 12, endpoint=False)])
        self.stage.near = self.stage.boxes = None
        film = {"shots": [{"name": "1-after", "clip": "clip", "span": [100, 102], "aim": [], "unreal": {}, "camera": rows()}], "bars": {"when": []}}
        aim.aim(film, stage_of=lambda s: self.stage)
        self.assertGreater(film["shots"][0]["camera"][0]["pitch"], aim.LOW)
        self.assertEqual(film["bars"]["when"], [[100, 102]])             # from above health bars are seen

    def test_the_squares_of_the_map_lose_no_stone(self):
        dice = np.random.default_rng(4)
        middles = dice.uniform(-40, 40, (400, 1, 3)) * (1, .1, 1)
        self.stage.walls = middles + dice.normal(size=(400, 3, 3)) * np.where(np.arange(400) % 40, 1, 12)[:, None, None]
        for spot, reach in ((np.array([3., 1, -8]), 5), (np.array([-38., 0, 38]), 12), (np.array([0., 0, 0]), 2)):
            self.stage.near = self.stage.boxes = None
            low, high = self.stage.walls.min(1), self.stage.walls.max(1)
            want = (np.maximum(np.maximum(low - spot, spot - high), 0) ** 2).sum(1) < (reach + 6) ** 2
            self.assertEqual(sorted(self.stage.about(spot, reach)[:, 0, 0].tolist()), sorted(self.stage.walls[want][:, 0, 0].tolist()))

    def test_an_angle_is_called_by_where_the_camera_stands(self):
        self.stage.looks["A"] = np.zeros(1), np.array([[0., 1]])         # the back to the south, where yaw 0 is
        name = lambda **row: aim.angle_of(rows(**row), self.stage)
        self.assertEqual([name(), name(yaw=180), name(yaw=80), name(yaw=180, distance=3.6), name(pitch=70), name(pitch=45, distance=25)], ["shoulder", "face", "side", "close", "top", "wide"])
        self.assertEqual(aim.angle_of(rows(("A", "B")), self.stage), "versus")

    def test_the_command_writes_only_shots_nobody_touched(self):
        shots = [{"name": n, "clip": "clip", "span": [100, 102], "camera": rows(), **more} for n, more in (("new", {"aim": []}), ("mine", {}))]
        film = self.file.parent / "film.json"
        film.write_text(json.dumps({"folder": str(self.file.parent), "title": "t", "shots": shots}))
        done = subprocess.run([sys.executable, "-m", "aov.studio.aim", film, "--json"], capture_output=True, text=True, cwd=Path(__file__).parent.parent)
        self.assertEqual([r["name"] for r in json.loads(done.stdout)], ["new"], done.stderr)
        new, mine = json.loads(film.read_text())["shots"]
        self.assertEqual(new["aim"], new["camera"])
        self.assertNotIn("aim", mine)
        subprocess.run([sys.executable, "-m", "aov.studio.camera", film, "mine", "move=in", "amount=0.5"], check=True, capture_output=True, cwd=Path(__file__).parent.parent)
        far, near = (r["distance"] for r in json.loads(film.read_text())["shots"][1]["camera"])
        self.assertAlmostEqual(np.log(far / near), .5, 2)


class CameraWordsTests(unittest.TestCase):
    def test_every_move_is_told_as_it_was_set(self):
        for name in camera.MOVES:
            way = camera.moving(rows(pitch=30), name, .5)
            self.assertEqual(camera.move_of(way)[0], name)
            self.assertAlmostEqual(camera.move_of(way)[1], 0 if name == "still" else .5, 2)
            for key, was in camera.middle(rows(pitch=30)).items():
                self.assertAlmostEqual(camera.middle(way)[key], was, 1)
        self.assertEqual(camera.move_of([*rows(), rows()[1]]), ("own", 1.0))
        self.assertAlmostEqual(camera.move_of(camera.moving(rows(pitch=4), "down", .5))[1], .5, 2)      # near the ground the whole way goes up a little
        with self.assertRaises(ValueError):
            camera.moving(rows(), "sideways")

    def test_one_number_changes_the_whole_shot_and_stays_within_what_is_allowed(self):
        way = camera.moving(rows(), "in", .4)
        self.assertAlmostEqual(camera.move_of(camera.shifted(way, "distance", 12))[1], .4, 2)
        self.assertGreaterEqual(min(r["distance"] for r in camera.shifted(way, "distance", 1)), 3)
        self.assertLessEqual(max(r["pitch"] for r in camera.shifted(way, "pitch", 99)), 85)

    def film(self):
        return [{"name": n, "clip": "c", "span": [a, b], "hits": [[a + .5, "B"]], "camera": rows(a=a, b=b)} for n, a, b in (("1-hero", 100, 102), ("2-duel", 102, 105))]

    def test_the_timeline_follows_what_is_done_to_the_shots(self):
        old = self.film()
        lay = lambda new: [(r["id"], r["from"], r["long"]) for r in camera.laid({"timeline": [{"id": s["name"], "shot": s["name"], "from": 0, "long": s["span"][1] - s["span"][0]} for s in old]}, old, new)["timeline"]]
        new = camera.split(old, "2-duel", 103)
        self.assertEqual([(s["name"], s["span"], len(s["hits"])) for s in new], [("1-hero", [100, 102], 1), ("2-duel", [102, 103], 1), ("2-duel+2", [103, 105], 0)])
        self.assertEqual(new[1]["camera"][-1]["yaw"], new[2]["camera"][0]["yaw"])
        self.assertEqual(lay(new), [("1-hero", 0, 2), ("2-duel", 0, 1), ("2-duel+2", 0, 2)])
        self.assertEqual(lay(camera.drop(old, "1-hero")), [("2-duel", 0, 3)])
        self.assertEqual(lay(camera.join(old, "1-hero")), [("1-hero", 0, 5)])
        added = camera.add(old, "2-duel", (90, 106))
        self.assertEqual((added[-1]["name"], added[-1]["span"]), ("2-duel+2", [105, 106]))
        self.assertEqual(camera.add(old, "2-duel", (90, 105))[-1]["span"], [103, 105])        # the clip is over: its last seconds again
        for wrong in (lambda: camera.split(old, "2-duel", 102.1), lambda: camera.join(old, "2-duel"), lambda: camera.drop(old[:1], "1-hero"), lambda: camera.drop(old, "nobody")):
            with self.assertRaises(ValueError):
                wrong()

    @unittest.skipUnless(templates.catalog(), "needs camera-movements of the skill")
    def test_a_ready_made_move_goes_round_the_framing_and_can_be_changed(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        stage, base = Stage(stage_file(folder.name)), camera.middle(rows(a=100, b=104))
        shot = lambda **more: {"name": "s", "clip": "c", "span": [100, 104], "hits": [[102, "B"]], "camera": rows(a=100, b=104), **more}
        for name, says in templates.catalog().items():
            one = shot()
            camera.go(one, name, stage)
            now = camera.told(one)
            self.assertEqual(now[0], name)
            if name in camera.MOVES:
                continue
            self.assertEqual(one["move"]["was"]["pose"] if "was" in one["move"] else one["move"]["pose"], base, name)
            self.assertEqual("was" in one["move"], name in ("tracking", "leading", "overhead", "aerial", "pov"), name)
            self.assertEqual([r["at"] for r in one["camera"]][::len(one["camera"]) - 1], [100, 104])
            self.assertEqual(one.get("path"), "smooth" if len(one["camera"]) > 2 else None)
            before = json.dumps(one["camera"])
            camera.go(one, name, stage, flip=True)
            self.assertEqual(json.dumps(one["camera"]) != before, "flip" in says, name)
            camera.whole(one, "distance", 12, stage)
            self.assertEqual((one["move"]["pose"]["distance"], one["move"]["name"]), (12, name))
            camera.go(one, "in", stage)
            self.assertEqual((camera.told(one)[0], "move" in one, "path" in one, len(one["camera"])), ("in", False, False, 2))
            self.assertAlmostEqual(camera.middle(one["camera"])["distance"], 12, 1)
        crash = shot()
        camera.go(crash, "crash_zoom", stage)
        self.assertLess(stage.pose(crash["camera"], 102)["fov"] + 10, stage.pose(crash["camera"], 101.8)["fov"])        # it lands on the kill
        still = shot()
        camera.go(still, "tripod", stage)
        spots = [stage.pose(still["camera"], t)["place"] for t in (100, 101, 102, 103, 104)]
        self.assertLess(max(np.linalg.norm(p - spots[0]) for p in spots), .4)
        halves = camera.split([crash], "s", 102.5, stage)
        self.assertFalse(any("move" in h for h in halves))
        with self.assertRaises(ValueError):
            camera.go(shot(), "teleport", stage)

    def scene(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        stage = Stage(stage_file(folder.name))
        stage.walls = np.zeros((0, 3, 3))
        return stage

    def test_time_stands_still_while_the_camera_goes_round(self):
        stage = self.scene()
        old = [{"name": "s", "clip": "c", "span": [100, 104], "hits": [[102, "B"]], "camera": rows(a=100, b=104)}, {"name": "t", "clip": "c", "span": [104, 106], "camera": rows(a=104, b=106)}]
        one, still, rest, last = camera.slice_(old, "s", 102, stage, .5)
        self.assertEqual((one["span"], still["span"], rest["span"], last), ([100, 102], [102, 103.2], [102, 104], old[1]))
        self.assertEqual({r["freeze"] for r in still["camera"]}, {102})
        self.assertFalse(any("freeze" in r for s in (one, rest) for r in s["camera"]))
        at = lambda shot, t: stage.pose(shot["camera"], t)["place"]
        np.testing.assert_allclose(at(one, 102), at(still, 102), atol=.05)               # one way, without a jump
        np.testing.assert_allclose(at(still, 103.2), at(rest, 102), atol=.05)
        self.assertGreater(np.linalg.norm(at(still, 102) - at(still, 103.2)), 8)         # a quarter of a circle, seven metres from the hero
        self.assertEqual(len(camera.slice_(old, "s", 103.9, stage)), 3)                  # nothing worth a shot is left behind it
        whole = camera.join(camera.join([one, still, rest], "s", stage), "s", stage)
        self.assertEqual([s["span"] for s in whole], [[100, 104]])
        for second in (100.1, 105):
            with self.assertRaises(ValueError):
                camera.slice_(old, "s", second, stage)

    def test_what_follows_a_shot_follows_its_changes(self):
        stage = self.scene()
        shots = camera.slice_([{"name": "s", "clip": "c", "span": [100, 104], "camera": rows(a=100, b=104)}], "s", 102, stage)
        shots, _ = camera.change({"shots": shots}, ["s", "distance=11"], lambda shot: stage)
        at = lambda n, end: camera.begins(shots[n], stage, end)
        self.assertFalse(camera.apart(at(0, True), at(1, False)))
        self.assertFalse(camera.apart(at(1, True), at(2, False)))
        self.assertAlmostEqual(at(2, False)["distance"], 11, 1)
        shots, _ = camera.change({"shots": shots}, [shots[2]["name"], "distance=5"], lambda shot: stage)
        self.assertNotIn("joins", shots[2])              # it begins somewhere else now

    def test_a_match_cut_puts_the_next_hero_where_the_last_one_was(self):
        stage = self.scene()
        two = [{"name": "s", "clip": "c", "span": [100, 102], "camera": camera.moving(rows(a=100, b=102, yaw=40, distance=6, lift=1.1), "in", .5)},
               {"name": "t", "clip": "c", "span": [106, 109], "camera": camera.moving(rows(("B",), 106, 109, distance=15, pitch=40), "up", .3)}]
        self.assertEqual(camera.change({"shots": two}, ["match", "t"], lambda shot: stage)[1], "matched")
        one, new = camera.match(two, "t", lambda shot: stage)
        seen = [stage.seen(stage.pose(s["camera"], t), stage.place(n, t) + (0, 1, 0), 16 / 9) for s, n, t in ((one, "A", 102), (new, "B", 106))]
        np.testing.assert_allclose(seen[0], seen[1], atol=.05)
        self.assertEqual((new["fits"], new["span"]), ("s", [106, 109]))
        self.assertGreater(new["camera"][1]["pitch"], new["camera"][0]["pitch"])         # and it still goes up
        with self.assertRaises(ValueError):
            camera.match(two, "s", lambda shot: stage)

    @unittest.skipUnless(templates.catalog(), "needs camera-movements of the skill")
    def test_the_focus_goes_to_somebody_farther_away(self):
        stage = self.scene()
        stage.ways["B"] = np.zeros(1), np.array([[0., 0, -8]])           # eight metres behind A
        shot = {"name": "s", "clip": "c", "span": [100, 102], "camera": rows()}
        camera.go(shot, "rack_focus", stage)
        self.assertEqual([r["focus"] for r in shot["camera"]], ["A", "A", "B", "B"])
        near, far = stage.pose(shot["camera"], 100), stage.pose(shot["camera"], 102)
        self.assertAlmostEqual(far["focus"] - near["focus"], 8, 0)
        self.assertGreater(near["fstop"], 0)
        camera.go(shot, "still", stage)
        self.assertFalse(any(k in r for r in shot["camera"] for k in ("focus", "fstop", "rack")))
        del stage.ways["B"]
        with self.assertRaises(ValueError):              # nobody else is in the picture
            camera.go(shot, "rack_focus", stage)

    @unittest.skipUnless(templates.catalog(), "needs camera-movements of the skill")
    def test_a_camera_in_the_eyes_looks_where_the_hero_looks_and_leaves_again(self):
        stage = self.scene()
        stage.looks["A"] = np.zeros(1), np.array([[0., 1]])
        shot = {"name": "s", "clip": "c", "span": [100, 102], "camera": rows(yaw=25)}
        base = camera.middle(shot["camera"])
        camera.go(shot, "pov", stage)
        pose = stage.pose(shot["camera"], 101)
        self.assertLess(np.linalg.norm(pose["place"] - stage.place("A", 101)), 2)
        self.assertIsNone(stage.check(shot["camera"], (100, 102), 16 / 9))
        camera.go(shot, "helix", stage)
        self.assertNotIn("eyes", shot["camera"][0])
        self.assertEqual(shot["move"]["pose"], base)

    def test_a_cut_does_not_turn_the_camera(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        stage = Stage(stage_file(folder.name))
        shot = [{"name": "s", "clip": "c", "span": [100, 110], "camera": rows(a=100, b=110, toward="B")}]
        parts = camera.split(shot, "s", 105, stage)      # B walks, so the line to B is another one in each half
        for second in (100, 105, 110):
            part = parts[0] if second < 105 else parts[1]
            np.testing.assert_allclose(stage.pose(part["camera"], second)["place"], stage.pose(shot[0]["camera"], second)["place"], atol=.05)


if __name__ == "__main__":
    unittest.main()

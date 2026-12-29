"""Films with a script: ready-made cameras, lengths on the beat, painted places, music that follows the scenes."""
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from aov.scene import film as F
from aov.scene import film_script as W

try:
    import cv2
except ImportError:
    cv2 = None


class ScriptTests(unittest.TestCase):
    def test_every_camera_can_be_filled_in(self):
        for name, ready in W.cameras().items():
            shot = {"name": "a", "use": name, "clip": "c", "span": [10, 14], "purpose": "x", "beats": 3}
            out = W.expand({"cast": {"hero": "Murad", "foe": "Raz", "friend": "Aya"}, "shots": [shot]})["shots"][0]
            self.assertTrue(ready["for"])
            self.assertNotRegex(json.dumps(out), "HERO|FOE|FRIEND")
            self.assertEqual((out["camera"][0]["at"], out["speed"][0][0]), (10, 10))
            self.assertTrue(all(10 <= r["at"] <= 14 for r in out["camera"]))

    def test_a_shot_changes_its_camera(self):
        shot = {"name": "a", "use": "strike", "clip": "c", "span": [0, 1], "hero": "Murad", "foe": "Raz", "set": {"yaw": [5, 9], "fov": 40, "on": ["Raz", "Aya"]}}
        rows = W.expand({"shots": [shot]})["shots"][0]["camera"]
        self.assertEqual([(r["yaw"], r["fov"], r["on"]) for r in rows], [(5, 40, ["Raz", "Aya"]), (9, 40, ["Raz", "Aya"])])
        with self.assertRaises(SystemExit):
            W.expand({"shots": [{**shot, "use": "nothing"}]})
        with self.assertRaises(SystemExit):
            W.expand({"shots": [{k: v for k, v in shot.items() if k != "foe"}]})

    def test_the_script_to_fill_in_is_sound(self):
        film = W.expand(json.loads(W.CAMERAS.with_name("film_story.json").read_text(encoding="utf-8")))
        self.assertEqual(W.problems(film), [])
        self.assertIn("42.0 s", W.table(film))

    def test_problems_are_named(self):
        film = {"bpm": 60, "seconds": 5, "shots": [{"name": "a", "beats": 2, "clip": "c", "span": [0, 1], "hits": [[3, "Raz"]]}]}
        self.assertEqual(len(W.problems(film)), 3)

    def test_cuts_stay_on_the_beat(self):
        film = {"bpm": 97, "fps": 30, "shots": [{"name": str(k), "beats": 1 + k % 3} for k in range(20)]}
        total = sum(F.pictures(film, s) for s in film["shots"])
        self.assertEqual(total, round(sum(s["beats"] for s in film["shots"]) * 60 / 97 * 30))

    def test_a_hit_falls_on_its_beat(self):
        shot = {"name": "a", "use": "strike", "clip": "c", "hero": "Murad", "foe": "Raz", "span": [10, 11.5], "beats": 4, "purpose": "x"}
        for beat in (1, 2, 3):
            film = {"bpm": 90, "shots": [{**shot, "hits": [[10.9, "Raz"]], "hit_beat": beat}]}
            out = W.expand(film)
            self.assertAlmostEqual(W.hit_beat(out["shots"][0], film), beat, delta=.1)
            self.assertEqual(W.problems(out), [])

    def test_a_shot_gets_exactly_its_pictures(self):
        clock = W.moments
        for speeds in ([], [[0, 1]], [[0, 1.0], [.4, .1], [.6, .1], [1, 2.0]]):
            for wanted in (7, 60, 61, 140):
                times = clock([0, 1], speeds, 30, wanted)
                self.assertEqual(len(times), wanted)
                self.assertTrue(all(b >= a for a, b in zip(times, times[1:])))
                self.assertLess(times[-1], 1)
                self.assertGreater(times[-1], .75)


@unittest.skipUnless(cv2, "no OpenCV")
class PaintTests(unittest.TestCase):
    def place(self, folder, **more):
        from aov.scene.film_paint import Place
        picture = np.zeros((120, 280, 3), np.uint8) + 40
        depth = np.zeros((120, 280), np.uint8)
        depth[:, 180:] = 255
        cv2.imwrite(f"{folder}/a.png", picture)
        cv2.imwrite(f"{folder}/b.png", picture + 120)
        cv2.imwrite(f"{folder}/d.png", depth)
        return Place({"picture": "a.png", "depth": "d.png", **more}, (280, 120), folder)

    def test_light_goes_behind_near_things(self):
        from aov.scene.film_paint import paint
        with tempfile.TemporaryDirectory() as folder:
            bright = {}
            for near in (.2, 1.0):
                p = paint(self.place(folder, light=[[0, .85, .5, near, .05], [1, .85, .5, near, .05]]), .5, 2)
                bright[near] = float(p[60, 238].min())
            self.assertGreater(bright[1.0], .8)
            self.assertLess(bright[.2], bright[1.0] - .3)

    def test_second_picture_spreads_from_the_light(self):
        from aov.scene.film_paint import paint
        with tempfile.TemporaryDirectory() as folder:
            place = self.place(folder, to="b.png", wave=[.2, .8], light=[[0, .1, .5, .1, .02], [1, .1, .5, .1, .02]])
            edge = [float(paint(place, part, 2)[20, 270].mean()) for part in (.1, .5, 1)]
            self.assertLess(edge[0], .3)
            self.assertGreater(edge[2], .55)

    def test_shots_open_and_close(self):
        p = np.full((40, 90, 3), .4, np.float32)
        for kind in ("light", "whip", "fade"):
            self.assertTrue(np.allclose(F.opening(p, kind, 1.0), p, atol=.02), kind)
        self.assertGreater(F.opening(p, "light", 0).min(), .8)
        self.assertEqual(F.opening(p, "fade", 0).max(), 0)


class ScoreTests(unittest.TestCase):
    def test_follows_the_scenes(self):
        try:
            import scipy                                                   # noqa: F401
        except ImportError:
            self.skipTest("no scipy")
        from aov.scene.film_score import RATE, score
        shots = [{"music": "alone"}, {"music": "fight"}, {"music": "silence"}]
        out = score(shots, [0, 6, 12], .5, 10)
        loud = [float(np.sqrt((out[int(a * RATE):int(b * RATE)] ** 2).mean())) for a, b in ((0, 3), (3, 6), (8.5, 10))]
        self.assertEqual(out.shape, (10 * RATE, 2))
        self.assertGreater(loud[1], loud[0] * 2)
        self.assertLess(loud[2], loud[0])


    def test_peaks_are_turned_down_not_cut(self):
        try:
            import scipy                                                   # noqa: F401
        except ImportError:
            self.skipTest("no scipy")
        from aov.scene.film_sound import RATE, limit
        t = np.arange(RATE) / RATE
        tone = np.sin(2 * np.pi * 220 * t) * np.where((t > .5) & (t < .6), 3.0, .2)
        out = limit(np.stack([tone, tone], 1))
        self.assertLessEqual(float(np.abs(out).max()), .8201)
        self.assertLess(float((np.abs(out) > .8199).mean()), .02)


if __name__ == "__main__":
    unittest.main()

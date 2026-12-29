"""The rulebook numbers: flashes, changes of speed, where the peak falls."""
import unittest

import numpy as np

from aov.scene.film_check import RULES, alone, flashes, ramps, script, tremble
from aov.scene.film_score import RATE, score


class Checks(unittest.TestCase):
    def test_flashes(self):
        dark, bright = np.full((9, 16), .05), np.full((9, 16), .9)
        strobe = np.array([bright if n % 4 < 2 else dark for n in range(60)])
        self.assertGreater(flashes(strobe, 30)[0], 3)
        one = np.array([bright if 10 <= n < 14 else dark for n in range(60)])
        self.assertEqual(flashes(one, 30)[0], 1)
        slow = np.array([dark + .85 * n / 60 for n in range(60)])
        self.assertEqual(flashes(slow, 30)[0], 0)
        small = np.array([np.where(np.arange(16) < 2, s, dark) for s in strobe])     # an eighth of the picture
        self.assertEqual(flashes(small, 30)[0], 0)

    def test_a_trembling_camera(self):
        def path(jump):
            rows = []
            for n in range(60):
                turn = n * .004 + jump(n)
                rows.append({"place": [n * .1, 0, 2], "ahead": [np.sin(turn), np.cos(turn), 0], "right": [np.cos(turn), -np.sin(turn), 0], "up": [0, 0, 1], "fov": 50, "focus": 6})
            return tremble(rows)
        self.assertLess(path(lambda n: 0), .1)
        self.assertLess(path(lambda n: .005 * np.sin(n / 30 * 2 * np.pi * .4)), .5)      # a hand, slowly
        self.assertGreater(path(lambda n: .005 * np.sin(n / 30 * 2 * np.pi * 7)), RULES["tremble"])

    def test_a_picture_that_stands_alone(self):
        shot = np.stack([np.full((27, 64, 3), 20 + 2 * n, np.uint8) for n in range(30)])
        self.assertLess(alone(shot)[0], RULES["alone"])
        shot[15:] += 90                                                         # a cut is none
        self.assertLess(alone(shot)[0], RULES["alone"])
        shot[9, 5:15] += 60
        self.assertEqual(alone(shot)[1], 9)
        self.assertGreater(alone(shot)[0], RULES["alone"])

    def test_ramps(self):
        self.assertTrue(ramps({"speed": [[0, 1], [1, .3]]}))
        self.assertFalse(ramps({"speed": [[0, .3]]}))
        self.assertFalse(ramps({}))

    def film(self, **last):
        shot = lambda name, beats, **k: {"name": name, "beats": beats, "span": [0, beats], "music": "fight", **k}
        return {"bpm": 60, "fps": 30, "shots": [shot("a", 3), shot("b", 3), shot("c", 2), shot("d", 3, hits=[[2, "X"]], **last)]}

    def test_peak_and_breath(self):
        out = script(self.film(hush=1.5), RULES)
        self.assertTrue(out["N-07"][0], out)                  # 10 of 11 s
        self.assertTrue(out["N-06"][0], out)                  # half a second
        self.assertTrue(out["N-03"][0] and out["TR-15"][0])
        self.assertFalse(script(self.film(hush=0), RULES)["N-06"][0])

    def test_hush_stops_the_music(self):
        shots = [{"music": "fight"}, {"music": "fight", "hush": 2}]
        with_it, without = (score([shots[0], s], [0, 6], .5, 6.0) for s in (shots[1], {"music": "fight"}))
        part = slice(int(4.6 * RATE), int(4.95 * RATE))
        loud = lambda x: float(np.sqrt((x[part] ** 2).mean()))
        self.assertLess(loud(with_it), .4 * loud(without))


if __name__ == "__main__":
    unittest.main()

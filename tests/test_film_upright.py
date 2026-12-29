"""Cameras of a tall picture."""
import math
import unittest

import numpy as np

from aov.scene import film_upright as U


def across(yaw, d):
    """How far a line on the map runs to the side of the picture, 0..1."""
    yaw = math.radians(yaw)
    return abs(d @ np.array([math.cos(yaw), math.sin(yaw)])) / np.hypot(*d)


class UprightTests(unittest.TestCase):
    def path(self, d):
        d = np.asarray(d, float)
        return lambda hero, a, b: np.outer(np.linspace(.5, 1.5, 9) if hero == "B" else np.zeros(9), d)

    def test_from_above_the_two_stand_above_each_other(self):
        for d in ((5, 0), (0, 5), (3, -4), (-2, -1)):
            shot = {"span": [0, 2], "camera": [{"at": 0, "on": ["A", "B"], "yaw": 80, "pitch": 65, "fov": 46}, {"at": 2, "on": ["A", "B"], "yaw": 90, "pitch": 60, "fov": 46}]}
            rows = U.upright(shot, self.path(d))
            self.assertLess(across(rows[0]["yaw"], np.array(d, float)), .02)
            self.assertAlmostEqual(U.turn(rows[1]["yaw"] - rows[0]["yaw"]), 5, places=1)
            self.assertLessEqual(abs(U.turn(rows[0]["yaw"] - 80)), 90.1)                 # not from the other side
            self.assertLess(rows[0]["fov"], 46)

    def test_the_next_view_from_above_keeps_the_side(self):
        shot = lambda yaw: {"name": str(yaw), "span": [0, 1], "camera": [{"at": 0, "on": ["A", "B"], "yaw": yaw, "pitch": 60}]}
        tall = U.film_of({"size": [16, 9], "shots": [shot(80), shot(-100)]}, (9, 16), self.path((5, 1)))
        one, two = (s["camera"][0]["yaw"] for s in tall["shots"])
        self.assertAlmostEqual(one, two)

    def test_low_cameras_leave_the_side(self):
        for yaw, wanted in ((-62, -32), (90, 32), (20, 20), (168, 168), (120, 148)):
            rows = U.upright({"span": [0, 1], "camera": [{"at": 0, "on": ["A"], "toward": "B", "yaw": yaw, "pitch": 10, "fov": 50}]}, self.path((1, 0)))
            self.assertAlmostEqual(U.turn(rows[0]["yaw"] - wanted), 0)
            self.assertEqual(rows[0]["toward"], "B")

    def test_what_is_written_by_hand_stays(self):
        mine = [{"at": 0, "on": ["A"], "yaw": 1}]
        wide = {"size": [1920, 1080], "shots": [{"name": "x", "span": [0, 1], "camera": [{"at": 0, "on": ["A"]}], "upright": mine}, {"name": "card", "title": "t"}]}
        tall = U.film_of(wide, (1080, 1920), None)
        self.assertEqual((tall["size"], tall["shots"][0]["camera"]), ([1080, 1920], mine))
        self.assertNotIn("upright", tall["shots"][0])
        self.assertEqual(wide["size"], [1920, 1080])


if __name__ == "__main__":
    unittest.main()

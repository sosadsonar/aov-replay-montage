"""Choosing the clips of a match, and thinning the keys of their animation."""
import unittest

import numpy as np

from aov.scene import export_match as E
from aov.scene.hero_model import needed_keys

ROSTER = [{"hero_name": n, "heroId": i, "bCamp": 1 + i // 2} for i, n in enumerate(("Raz", "Murad", "Krixi", "Thane"))]
KILLS = [(20.0, 2, 0), (30.0, 1, 3), (36.0, 1, 2), (90.0, None, 1)]


def chosen(*words):
    return E.windows(E.options().parse_args(["1", *words]), KILLS, ROSTER, 100.0)


class WindowTests(unittest.TestCase):
    def test_times(self):
        self.assertEqual([E.seconds(t) for t in ("200.5", "3:20.5", "1:00:01")], [200.5, 200.5, 3601])
        self.assertRaises(ValueError, E.seconds, "5m")

    def test_stretch_and_moment(self):
        a, b = chosen("--at", "0:10-0:21", "--at", "50")
        self.assertEqual((a["start"], a["end"], a["focus"]), (10, 21, 2))
        self.assertEqual((b["start"], b["end"], b["focus"]), (43, 53, None))

    def test_deaths(self):
        rows = chosen("--deaths")
        self.assertEqual([r["name"] for r in rows], ["00m13_Raz-dies-by-Krixi", "00m23_Thane-dies-by-Murad", "00m29_Krixi-dies-by-Murad",
                                                     "01m23_Murad-dies"])
        self.assertEqual([r["focus"] for r in chosen("--deaths", "team2")], [3, 2])
        self.assertEqual(len(chosen("--deaths", "--from", "0:25", "--to", "0:40")), 2)
        self.assertRaises(ValueError, chosen, "--deaths", "Nobody")

    def test_streak_and_merge(self):
        row, = chosen("--streaks", "2", "--before", "5", "--after", "2")
        self.assertEqual((row["start"], row["end"], row["focus"], len(row["moments"])), (25, 38, 1, 2))
        self.assertEqual([(r["start"], r["end"]) for r in chosen("--deaths", "--merge")], [(13, 39), (83, 93)])

    def test_streaks_count_as_the_game_does(self):
        run = lambda *times: [len(r[0]) for r in E.streaks([(t, 1, 2) for t in times], 1)]
        self.assertEqual(run(0, 9.9, 19.8), [3])
        self.assertEqual(run(0, 10), [1, 1])                       # exactly ten seconds is too late
        self.assertEqual(run(0, 5, 10, 15, 34.9), [5])             # the fifth may take twenty
        self.assertEqual(run(0, 5, 10, 15, 35), [4, 1])
        self.assertEqual(run(0, 5, 10, 22), [3, 1])                # the fourth may not

    def test_full(self):
        self.assertEqual([(r["start"], r["end"]) for r in chosen("--full", "--part", "40")], [(0, 40), (40, 80), (80, 100)])
        self.assertEqual(len(chosen("--full", "--one-file")), 1)

    def test_plan_stays_inside(self):
        row, = chosen("--at", "0:19.8-0:31")
        plan = E.plan(row, ROSTER, .3, 60, [1920, 1080])
        times = [c["at"] for c in plan["camera"]]
        self.assertEqual(times, sorted(times))
        self.assertTrue(all(19.8 <= t <= 31 for t in times + [s[0] for s in plan["speed"]]))


    def test_eyes(self):
        row, = chosen("--at", "0:26-0:33", "--focus", "Murad")
        rows = E.plan(row, ROSTER, .3, 60, [1920, 1080], True)["camera"]
        own = [c for c in rows if c.get("eyes")]
        self.assertEqual([(c["eyes"], c["on"]) for c in own], [("Murad", ["Thane"])] * 2)
        self.assertEqual((own[0]["at"], own[1]["at"]), (27.5, 30.25))
        self.assertTrue(own[0]["cut"] and rows[rows.index(own[1]) + 1]["cut"])
        quiet = E.plan({**row, "moments": []}, ROSTER, .3, 60, [1920, 1080], True)["camera"]
        self.assertTrue(all(c["eyes"] == "Murad" for c in quiet))


class KeyTests(unittest.TestCase):
    def test_keys_stay_within_tolerance(self):
        times = np.linspace(0, 10, 601)
        values = np.c_[np.sin(times), np.where(times < 5, 0, 1), np.zeros(601)]
        at = needed_keys(times, values, 1e-3)
        back = np.stack([np.interp(times, times[at], values[at, k]) for k in range(3)], axis=1)
        self.assertLessEqual(np.abs(back - values).max(), 1e-3)
        self.assertLess(len(at), 200)


if __name__ == "__main__":
    unittest.main()

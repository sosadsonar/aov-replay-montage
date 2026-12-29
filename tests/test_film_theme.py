"""The theme of a film: its arc, and what every shot gets."""
import unittest

from aov.scene import film_theme


def film(**more):
    shots = [{"name": n, "clip": "c", "span": [a, a + 2], "camera": []} for n, a in (("a", 0), ("b", 10), ("c", 20))]
    return {"fps": 30, "shots": shots, "unreal_look": {"sun": 5.0}, "theme": {"from": [3, -4], "use": "frost", "arc": [["a:end", 0, 0], ["b:end", 1, 10], ["c:0.5", 1, 20], ["c:end", 0, 20]]}, **more}


class ThemeTests(unittest.TestCase):
    def test_it_starts_spreads_and_ends(self):
        got = film_theme.of_film(film())
        self.assertEqual(list(got), ["b", "c"])                                     # nothing before the start
        much = [s[1] for s in got["b"]["theme"]["steps"]]
        self.assertEqual((much[0], much[-1], much), (0, 1, sorted(much)))
        self.assertEqual(got["c"]["theme"]["steps"][-1], [1.0, 0, 20])
        self.assertEqual(got["b"]["theme"]["at"], [3, -4])
        for first, then in zip(got["b"]["theme"]["steps"][-1][1:], got["c"]["theme"]["steps"][0][1:]):
            self.assertAlmostEqual(first, then)                                     # no jump at the cut

    def test_the_light_is_between_the_film_and_the_theme(self):
        got = film_theme.of_film(film(theme={"from": [0, 0], "look": {"sun": 1.0}, "ground": {"colour": [1, 0, 0]}, "arc": [["a", 0, 0], ["c:end", 1, 9]]}))
        self.assertEqual([round(v["sun"], 2) for v in got.values()], sorted([round(v["sun"], 2) for v in got.values()], reverse=True))
        self.assertAlmostEqual(got["b"]["sun"], 3.0, places=2)

    def test_a_shot_may_stay_out_and_wrong_names_are_named(self):
        one = film()
        one["shots"][1]["theme"] = False
        self.assertEqual(list(film_theme.of_film(one)), ["c"])
        self.assertEqual(film_theme.of_film(film(theme=None)), {})
        for wrong in ({"use": "nothing"}, {"arc": [["x", 0, 0]]}, {"arc": [["b", 0, 0], ["a", 1, 1]]}):
            with self.assertRaises(SystemExit):
                film_theme.of_film(film(theme={**film()["theme"], **wrong}))

    def test_raw_shots_carry_the_arc_past_their_ends(self):
        one = film()
        spans = film_theme.lengths(one)
        long = {n: (a - .5, b + .5) for n, (a, b) in spans.items()}
        got = film_theme.of_film(one, long, arc_spans=spans)
        plain = film_theme.of_film(one)
        middle = lambda rows: rows["theme"]["steps"][4]
        self.assertEqual(middle(got["b"]), middle(plain["b"]))
        self.assertGreater(got["a"]["theme"]["steps"][-1][1], 0)                   # the handle reaches into the next shot


if __name__ == "__main__":
    unittest.main()

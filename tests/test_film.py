"""The film's plan and finish, and the script that travels inside a .blend."""
import ast
from pathlib import Path
import tempfile
import unittest

import numpy as np

from aov.scene import film as F

REPO = Path(__file__).resolve().parent.parent


class FilmTests(unittest.TestCase):
    def test_plan(self):
        film = {"size": [1920, 804], "fps": 30, "samples": 5, "look": {"haze": .1}}
        shot = {"name": "a", "clip": "c", "span": [1, 2], "camera": [], "samples": 16}
        self.assertEqual(F.plan(film, shot, False)["samples"], 16)
        draft = F.plan(film, shot, True)
        self.assertEqual((draft["size"], draft["subframes"], draft["span"]), ([640, 268], 1, [1, 2]))

    def test_a_shot_changes_the_look_of_the_film(self):
        film = {"size": [960, 402], "fps": 24, "look": {"haze": .1, "sky": [1, 1, 1]}, "effect_light": .5}
        shot = {"name": "a", "clip": "c", "span": [1, 2], "camera": []}
        self.assertEqual(F.plan({**film, "effect_light": 1.0}, shot, False)["look"], film["look"])
        own = F.plan(film, {**shot, "look": {"haze": 0}, "effect_light": .3}, False)
        self.assertEqual((own["look"], own["effect_light"]), ({"haze": 0, "sky": [1, 1, 1]}, .3))
        self.assertEqual((F.plan(film, shot, False)["effect_light"], "effect_light" in F.plan({"size": [1, 1], "fps": 1}, shot, False)), (.5, False))

    def test_kept_pictures(self):
        with tempfile.TemporaryDirectory() as folder:
            film = {"root": Path(folder)}
            (film["root"] / "a").mkdir()
            (film["root"] / "a/times.json").write_text('{"times": [0, 1, 2, 3, 4], "window_start": 9}')
            for keep, times in ((None, [0, 1, 2, 3, 4]), ([1, 3], [1, 2]), ([3, None], [3, 4])):
                self.assertEqual(F.clock(film, {"name": "a", **({"keep": keep} if keep else {})})["times"], times)

    def test_eyes_close_for_good(self):
        shut = [F.closing(x) for x in np.linspace(0, 1, 101)]
        self.assertLess(shut[0], .01)
        self.assertGreater(min(shut[97:]), .99)
        self.assertGreater(max(shut[25:35]), max(shut[38:44]))          # opens again after the first blink

    def test_flipbook_leaves_out_the_marked_cell(self):
        sheet = np.zeros((64, 64, 3), np.float32)
        sheet[48:, 48:] = 1
        self.assertEqual(max(F.cell(sheet, k).max() for k in np.linspace(0, 15, 61)), 0)

    def test_stamp_stays_inside(self):
        try:
            import cv2                                                     # noqa: F401
        except ImportError:
            self.skipTest("no OpenCV")
        page = np.zeros((40, 60, 3), np.float32)
        for x, y in ((0, 0), (59, 39), (-200, 10), (30, 20)):
            F.stamp(page, np.ones((8, 8, 3), np.float32), x, y, 30, 1)
        self.assertLessEqual(page.max(), 1)
        self.assertGreater(page[20, 30].min(), .9)


class StarterTests(unittest.TestCase):
    def test_script_inside_the_project_is_valid(self):
        tree = ast.parse((REPO / "blender/make_blend.py").read_text(encoding="utf-8"))
        text = next(n.value.value for n in tree.body if isinstance(n, ast.Assign) and n.targets[0].id == "STARTER")
        names = {n.name for n in ast.parse(text).body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
        self.assertLessEqual({"start", "render_all", "AOV_OT_render_video", "AOV_PT_render"}, names)


if __name__ == "__main__":
    unittest.main()

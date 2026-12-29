"""The interface without its window: choices, undo, what is drawn again."""
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
import unittest

import numpy as np

try:
    import cv2
except ImportError:
    cv2 = None
SKILL = Path(os.environ.get("AOV_SKILL", Path.home() / "skill-builder")) / "scripts/keyframe_render.py"


@unittest.skipUnless(cv2 and shutil.which("ffmpeg") and SKILL.exists(), "needs OpenCV, ffmpeg and the skill highlight-montage")
class DeskTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        root, rng, clips = Path(cls.folder.name), np.random.default_rng(1), []
        for k, view in enumerate(("top", "top", "close")):
            (root / f"c{k}").mkdir()
            still = cv2.GaussianBlur(rng.integers(0, 255, (180, 320, 3), np.uint8), (0, 0), 6)
            for n in range(75):
                cv2.imwrite(str(root / f"c{k}/{n:05d}.png"), np.roll(still, n, 1))
            clips.append({"name": f"c{k}", "src": str(root / f"c{k}"), "fps": 30, "from": .5, "long": 1.5, "view": view, "match": [100 * k, 100 * k + 1.5]})
        cls.film = {"title": "t", "style": "velocity", "shots": [], "bars": True}
        cls.raw = {"film": str(root / "film.json"), "fps": 30, "size": [320, 180], "seed": "t", "clips": clips,
                   "marks": [{"at": .8, "kind": "hit", "strength": .8}, {"at": 1.5, "kind": "cut"}, {"at": 3.0, "kind": "cut"}, {"at": 3.8, "kind": "hit", "strength": .8}]}
        (root / "raw.json").write_text(json.dumps(cls.raw))
        cls.root = root

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def setUp(self):
        from aov.studio.desk import Desk
        (self.root / "film.json").write_text(json.dumps(self.film))
        self.desk = Desk(self.root)

    def script(self):
        return json.loads((self.root / "film.json").read_text())

    def offered(self, index):
        return {c["name"] for c in self.desk.choices(index) if not c["why"]}

    def test_covered_pictures_know_what_was_painted_not_what_is_wished_now(self):
        from aov.studio.desk import Desk
        (self.root / "dressed.json").write_text(json.dumps({**self.raw, "covers": {"bars": True, "fog": None}}))
        self.addCleanup((self.root / "dressed.json").unlink)
        (self.root / "film.json").write_text(json.dumps({**self.film, "bars": None}))        # taken back while they were painted
        self.assertEqual(json.loads(Desk(self.root / "dressed.json").painted), [True, None])

    def test_nothing_is_locked_and_what_suits_the_camera_comes_first(self):
        rows = [self.desk.choices(n) for n in range(4)]
        everything = set(self.desk.keyframes.catalog())
        self.assertEqual([{c["name"] for c in r} == everything for r in rows], [False, True, True, False])
        self.assertEqual(everything - {c["name"] for c in rows[0]}, {n for n in everything if self.desk.needs_cut(n)})      # what joins two shots has nothing to do inside of one
        for r in rows:
            whys = [bool(c["why"]) for c in r]
            self.assertEqual(whys, sorted(whys))
        self.assertIn("smooth_shake", self.offered(1))                   # from above to above
        self.assertNotIn("smooth_shake", self.offered(2))                # from above to a close-up: it can be had, with a word about it
        self.assertNotIn("speed_ramp", self.offered(3))
        for index, values in ((3, {"use": "speed_ramp", "ease": "easeOutBack"}), (2, {"use": "smooth_shake"}), (2, {"use": "hit_shake"}), (0, {"use": "drift", "ease": "easeInSine"})):
            self.assertEqual(self.desk.change(index, values), "", values)
            self.assertEqual(self.desk.marks[index]["effects"][0]["technique"], values["use"])

    def test_an_effect_is_tried_on_the_own_shots_and_changes_nothing(self):
        from aov.studio.desk import Taster
        before, signs = self.script(), self.desk.signs
        for index in (0, 2):
            for c in self.desk.choices(index):
                film, rows, tells = self.desk.sample(index, {"use": c["name"]})
                self.assertGreater(len(rows), 20, c["name"])
                self.assertTrue(rows[0] < tells <= rows[-1] < film.count, c["name"])
        self.assertEqual((self.script(), self.desk.signs), (before, signs))
        film, rows, tells = self.desk.sample(2, {"use": "none"})           # the pictures are those of the film itself
        cut = film.starts[-1]
        self.assertGreater(cv2.PSNR((film.frame(cut) * 255).astype(np.uint8), (self.desk.film.frame(90) * 255).astype(np.uint8)), 30)
        told = []
        taster = Taster(self.desk, lambda *a: told.append(a))
        try:
            taster.ask([("still", 0, {"use": "hit_kick"})])
            taster.ask([("all", 0, {"use": "hit_shake"})], first=True)
            self.assertTrue(self.until(lambda: not taster.busy()))
        finally:
            taster.close()
        many = [t for t in told if t[0] == "all"]
        self.assertEqual((sorted(t[1] for t in many), [t[1:3] for t in told if t[0] == "still"]), (list(range(many[0][2])), [(-1, 1)]))
        self.assertEqual({t[3][:2] for t in told}, {b"\xff\xd8"})

    def test_the_preview_is_as_large_as_somebody_wants(self):
        from aov.studio.desk import Desk, share_of, small_size
        self.assertEqual([share_of(s) for s in ([960, 540], [1920, 1080], [1080, 1920], [3840, 2160])], [1, .5, .5, .25])
        self.assertEqual((share_of([1920, 1080], 1), share_of([1920, 1080], .3)), (1, .5))
        self.assertEqual((small_size([1920, 804], .5), small_size([320, 180], .25)), ([960, 402], [80, 44]))
        quarter = Desk(self.root, share=.25)
        self.assertEqual((quarter.small, quarter.film.frame(0).shape[:2], quarter.signs == self.desk.signs), ([80, 44], (44, 80), True))
        self.assertNotEqual(quarter.proxies, self.desk.proxies)          # both stay: going back costs nothing

    def test_a_choice_is_written_can_be_undone_and_wrong_ones_change_nothing(self):
        signs = self.desk.signs
        self.assertEqual(self.desk.change(1, {"use": "smooth_shake", "variant": "roll"}), "")
        self.assertEqual(self.script()["marks"], [{"cut": "c1", "use": "smooth_shake", "variant": "roll", "force": True}])
        self.assertTrue(self.script()["bars"])
        self.assertEqual([(e["technique"], e["variant"]) for e in self.desk.marks[1]["effects"]], [("smooth_shake", "roll")])
        chosen = self.desk.signs
        self.assertIn("quick", self.desk.change(3, {"use": "hit_kick", "ease": "quick"}))
        self.assertEqual((self.desk.signs, len(self.script()["marks"])), (chosen, 1))
        self.assertTrue(self.desk.step(True))
        self.assertEqual(self.desk.signs, signs)
        self.assertNotIn("marks", self.script())
        self.assertTrue(self.desk.step(False))
        self.assertEqual(self.desk.signs, chosen)
        self.assertEqual(self.desk.change(1, {"use": None, "variant": None}), "")
        self.assertNotIn("marks", self.script())

    def test_marks_of_the_song_come_move_and_go(self):
        self.assertEqual(self.desk.add(.4, "drop"), "")
        self.assertNotEqual(self.desk.add(.4, "drop"), "")
        self.assertEqual(self.desk.change(0, {"at": .5}), "")
        self.assertEqual((self.desk.marks[0]["at"], self.desk.marks[0]["kind"]), (.5, "drop"))
        self.assertEqual(self.desk.remove(1), "")                        # a mark of the match stays, without its effect
        self.assertEqual((len(self.desk.marks), self.desk.marks[1]["effects"]), (5, []))
        self.assertEqual(self.desk.remove(0), "")
        self.assertEqual(len(self.desk.marks), 4)

    def test_only_touched_pictures_are_made_again(self):
        from aov.studio.desk import Pictures
        self.desk.change(3, {"use": "none"})
        pictures = Pictures(self.desk, 2)
        try:
            self.assertTrue(self.until(lambda: all(pictures.ready())))
            first = pictures.get(5)
            self.desk.change(3, {"use": "hit_shake"})
            ready = pictures.ready()
            self.assertTrue(all(ready[:60]))
            self.assertFalse(all(ready[90:]))
            self.assertIs(pictures.get(5), first)
            self.assertTrue(self.until(lambda: all(pictures.ready())))
            n = 116
            seen = cv2.imdecode(np.frombuffer(pictures.get(n), np.uint8), 1)
            self.assertGreater(cv2.PSNR(seen, (self.desk.film.frame(n) * 255 + .5).astype(np.uint8)), 32)
            self.assertEqual(pictures.problem, "")
        finally:
            pictures.close()

    def until(self, done, most=20):
        end = time.time() + most
        while not done() and time.time() < end:
            time.sleep(.02)
        return done()


if __name__ == "__main__":
    unittest.main()

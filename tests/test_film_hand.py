"""A shot that somebody rendered by hand comes back into the film."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from aov.scene import film_hand
from aov.scene.film import load


@unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
class HandTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.film = self.root / "film.json"
        camera = [{"at": 100, "on": ["A"]}, {"at": 102, "on": ["A"]}]
        self.film.write_text(json.dumps({"title": "t", "folder": str(self.root), "size": [64, 36], "fps": 30, "raw": {"handles": .5}, "shots": [{"name": "s", "clip": "c", "span": [100, 101], "camera": camera}]}))
        (self.root / "c.report.json").write_text(json.dumps({"window_start": 90, "seconds": 30}))
        light, n = self.root / "film.light/s", 60                        # what light.py leaves: 99.5 to 101.5
        light.mkdir(parents=True)
        (light / "shot.json").write_text(json.dumps({"fps": 30, "count": n, "size": [64, 36], "camera": [{"n": k} for k in range(n)]}))
        (light / "people.json").write_text(json.dumps({"rows": [{"A": [k, 0, 0]} for k in range(n)], "hidden": {}}))
        (light / "times.json").write_text(json.dumps({"fps": 30, "times": [k / 30 for k in range(n)], "window_start": 99.5}))

    def clip(self, seconds, fps=25):
        file = self.root / f"{seconds}.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=s=128x72:r={fps}:d={seconds}", str(file)], check=True)
        return file

    def shot(self):
        return load(self.film)["shots"][0]

    def test_a_video_as_long_as_the_shot_takes_its_place(self):
        folder = film_hand.take(load(self.film), "s", self.clip(1))
        self.assertEqual(len(list(folder.glob("?????.png"))), 30)        # at the film's number a second
        rows = json.loads((folder / "people.json").read_text())["rows"]
        self.assertEqual((rows[0]["A"][0], rows[-1]["A"][0]), (15, 44))  # the places of the same moments
        own = film_hand.owned(self.shot())
        self.assertEqual((own["span"], own["handles"], own["fps"]), ([100, 101], [0, 0], 30))
        film_hand.use(load(self.film), "s", "app")
        self.assertIsNone(film_hand.owned(self.shot()))
        self.assertTrue(folder.exists())                                 # kept, to change back

    def test_with_handles_it_can_be_cut_differently_later(self):
        film_hand.take(load(self.film), "s", self.clip(2))
        self.assertEqual(film_hand.owned(self.shot())["handles"], [.5, .5])
        self.assertEqual(film_hand.owned({**self.shot(), "span": [99.8, 101.2]})["handles"], [.3, .3])
        self.assertIsNone(film_hand.owned({**self.shot(), "span": [99, 101]}))        # no pictures of these seconds

    def test_another_length_is_refused_and_a_second_take_keeps_the_first(self):
        with self.assertRaisesRegex(SystemExit, r"1\.5\d s long, the shot needs 1\.00 s, or 2\.00 s"):
            film_hand.take(load(self.film), "s", self.clip(1.5))
        self.assertNotIn("own", self.shot())
        film_hand.take(load(self.film), "s", self.clip(1))
        pictures = self.root / "pictures"
        pictures.mkdir()
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(self.clip(1, 30)), str(pictures / "FinalImage.%04d.png")], check=True)
        folder = film_hand.take(load(self.film), "s", pictures)
        self.assertEqual(len(list(folder.glob("?????.png"))), 30)
        self.assertEqual(len(list(folder.parent.glob("s-*"))), 1)


if __name__ == "__main__":
    unittest.main()

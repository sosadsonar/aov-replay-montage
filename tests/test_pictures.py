"""The list of the game's own pictures, made without them."""
import importlib.util
from pathlib import Path
import struct
import tempfile
import unittest
import unittest.mock

import numpy as np

from aov.tables import pictures


def table(*rows):
    out = bytes(140)
    for number, hero, names in rows:
        row = struct.pack("<2I", number, hero) + b"".join(struct.pack("<I", len(n) + 1) + n.encode() + b"\0" for n in names)
        out += struct.pack("<I", len(row)) + row
    return out


class PictureTests(unittest.TestCase):
    def test_a_skin_gets_the_files_called_after_its_addresses(self):
        rows = pictures.skin_rows(table((10600, 106, ["Share_10600.jpg", "301060_B37.jpg", "301060head.jpg"]), (10601, 106, ["301061.jpg"]), (10610, 106, ["3010610.jpg"])))
        self.assertEqual([r[:2] for r in rows], [(106, 0), (106, 1), (106, 10)])
        name = pictures.file_name
        files = {name("HeroHeadPath", n): n for n in ("301060_B37.jpg", "301060head.jpg", "3010610.jpg")} | {name("SkinLabel", "10610.png"): "badge"}
        self.assertEqual(pictures.catalogue(rows, files), {"106": {"0": {"head": "301060_B37.jpg", "small": "301060head.jpg"},
                                                                   "10": {"head": "3010610.jpg", "label": "badge"}}})

    def test_a_skin_without_any_head_or_badge_is_missing(self):
        rows = [(106, 0, ["301060.jpg"]), (106, 1, ["Share_10601.jpg", "301061.jpg", "301061head.jpg"]), (106, 2, ["301062.jpg"]), (106, 3, ["301063.jpg"])]
        kept = {"106": {"0": {"small": "a"}, "2": {"label": "b"}}}
        lacking = pictures.lacking(rows, kept, {(106, 0), (106, 1), (106, 2)}, {(106, 1): "T6limited.png"})
        self.assertEqual(lacking, {(106, 1): {"head": [("HeroHeadPath", "301061.jpg"), ("HeroHeadPath", "301061head.jpg")],
                                              "label": [("SkinLabel", "T6limited.png"), ("SkinLabel", "10601.png")]},
                                   (106, 2): {"head": [("HeroHeadPath", "301062.jpg")]}})

    def test_the_badge_of_the_shop_goes_before_the_skins_own(self):
        shop = pictures.badges(pictures.skin_rows(table((10601, 106, ["T6limited.png", "other.png"]), (10602, 106, ["note.jpg"]))))
        self.assertEqual(shop, {(106, 1): "T6limited.png"})
        files = {pictures.file_name("SkinLabel", n): n for n in ("T6limited.png", "10601.png", "10602.png")}
        self.assertEqual(pictures.catalogue([(106, 1, []), (106, 2, [])], files, shop), {"106": {"1": {"label": "T6limited.png"}, "2": {"label": "10602.png"}}})

    def test_art_is_found_however_the_name_is_written(self):
        art = {"elandorr": [(1, "eland orr", "a"), (2, "eland orr mong gioi than chu", "b")],
               "telannas": [(1, "tel annas quang vinh", "d"), (2, "tel annas s quang vinh", "e")]}, {19909: "c"}
        with unittest.mock.patch.object(pictures, "shelf", lambda: art):
            self.assertEqual([pictures.named("Elando'rr", *look) for look in (("", 0), ("Mộng GiớiThần Chủ (Khung)", 0), ("[ex]", 19909), ("[ex]", 19908))], ["a", "b", "c", None])
            self.assertEqual(pictures.named("Tel'Annas", "S - Quang Vinh"), "e")
        self.assertEqual((pictures.plain("Eland'orr Mộng Giới"), pictures.plain("Elando'rr", "")), ("eland orr mong gioi", "elandorr"))

    def test_only_a_picture_that_is_clearly_the_same_is_taken(self):
        rng = np.random.default_rng(1)
        art = rng.normal(size=(3, 1920))
        art /= np.linalg.norm(art, axis=1, keepdims=True)
        near = art[1] + .2 * rng.normal(size=1920) / 1920 ** .5
        between = art[0] + art[2]
        found = pictures.pairs([near / np.linalg.norm(near), between / np.linalg.norm(between)], art)
        self.assertEqual(found, [(0, 1)])

    @unittest.skipUnless(importlib.util.find_spec("cv2"), "needs OpenCV")
    def test_a_skin_nobody_named_yet_finds_its_large_picture_by_its_head(self):
        """The skin of a new season had a head but no name in ref/skins: the window showed the map instead of its splash."""
        import cv2
        rng = np.random.default_rng(3)
        paint = lambda: cv2.resize(rng.integers(0, 255, (60, 98, 3), np.uint8), (1386, 852), interpolation=cv2.INTER_CUBIC)
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            arts = [paint() for _ in range(3)]
            for n, art in enumerate(arts):
                cv2.imwrite(str(folder / f"{n}.png"), art)
            cv2.imwrite(str(folder / "1small.png"), cv2.resize(arts[1], (1041, 640)))                    # the same one, as another menu shows it
            cv2.imwrite(str(folder / "head.png"), cv2.resize(arts[1][200:500, 500:800], (256, 256)))
            cv2.imwrite(str(folder / "other.png"), cv2.resize(paint()[200:500, 500:800], (256, 256)))   # its large picture is not there
            found = pictures.by_head({("1", "10"): folder / "head.png", ("2", "4"): folder / "other.png"}, [folder / f for f in ("0.png", "1small.png", "1.png", "2.png")])
            self.assertEqual(found, {("1", "10"): folder / "1.png"})
            self.assertEqual(pictures.by_head({}, [folder / "0.png"]), {})
            self.assertEqual(pictures.by_head({("1", "10"): folder / "head.png"}, []), {})


if __name__ == "__main__":
    unittest.main()

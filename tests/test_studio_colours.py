"""The colours of the window: every palette can be read, and no colour is written anywhere but in the style sheet."""
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest import mock

from aov.studio import colours

UI = colours.UI
PICTURE = {"Scene.qml", "World.qml"}      # light and sky of the 3D scene, no part of the window


class Colours(unittest.TestCase):
    def test_every_palette_can_be_read(self):
        sheet, need = colours.sheet(), {"text": 4.5, "bright": 4.5, "quiet": 4, "accent": 3, "ink": 4.5, **{f"heat_{n}_ink": 4.5 for n in ("low", "mid", "high", "top")}}
        self.assertGreater(len(sheet["palettes"]), 1000)
        for name in sheet["palettes"]:
            worn = colours.roles(name, rules=sheet)
            for word, least in need.items():
                for ground in sheet["legible"][word][0].split():
                    self.assertGreaterEqual(colours.contrast(worn[word], worn[ground]), least, f"{name}: {word} on {ground}")

    def test_the_usual_one_is_the_one_look_falls_back_to(self):
        said = dict(re.findall(r'color (\w+): now\.\w+ \?\? "(#\w+)"', (UI / "Look.qml").read_text(encoding="utf-8")))
        self.assertEqual({k: v for k, v in colours.roles().items() if k in said}, said)
        self.assertEqual(set(colours.roles()), set(said))

    def test_no_colour_outside_the_sheet(self):
        for file in UI.glob("*.qml"):
            if file.name in PICTURE | {"Look.qml"}:
                continue
            text = file.read_text(encoding="utf-8")
            found = [c for c in re.findall(r'"(#[0-9a-fA-F]{3,8})"', text) if c[-6:] not in ("000000",) and c != "#fff"]      # shadows on pictures stay black, words on them white
            self.assertEqual(found, [], file.name)
            for word in set(re.findall(r"Look\.([a-z_]+)\b(?!\()", text)):
                self.assertRegex((UI / "Look.qml").read_text(encoding="utf-8"), rf"\b(property|function) ?\w* {word}\b", f"{file.name}: Look.{word}")

    def test_white_words_stand_on_pictures_only(self):
        """The numbers on the map were white whatever palette was worn, also on white circles."""
        white = {f.name for f in UI.glob("*.qml") if '"#fff"' in f.read_text(encoding="utf-8")}
        self.assertEqual(white, {"Edit.qml", "Shots.qml", "Strip.qml"})

    def test_a_fiercer_fight_stands_out_more(self):
        for name in ("AoV Montage", "Dracula", "Catppuccin Latte", "Solarized Light"):
            worn = colours.roles(name)
            strong = [colours.contrast(worn[f"heat_{n}"], worn["well"]) for n in ("low", "mid", "high", "top")]
            self.assertEqual(strong, sorted(strong), name)
            self.assertNotEqual(worn["heat_top"], worn["accent"], name)                                # that is a chosen one

    def test_the_well_known_ones_are_there(self):
        sheet = colours.sheet()
        self.assertEqual([n for n in [*sheet["first"], *sheet["only"]] if n not in sheet["palettes"]], [])
        self.assertEqual({p["dark"] for p in colours.listing() if p["first"]}, {True, False})

    def test_an_accent_is_followed_by_what_belongs_to_it(self):
        own, other = colours.roles("Nord"), colours.roles("Nord", "red")
        self.assertEqual(own["panel"], other["panel"])
        for word in ("accent", "glow", "dim", "deep", "mark"):
            self.assertNotEqual(own[word], other[word], word)

    def test_rules_of_ones_own_win_and_mistakes_are_named(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(colours, "OWN", Path(folder) / "colours.json"):
            colours.OWN.write_text(json.dumps({"palettes": {"Mine": " ".join(["101010", "eeeeee", "ff00ff"] + ["808080"] * 16)}, "only": {"Mine": {"accent": "cursor", "panel": "back fore 50%"}}}), encoding="utf-8")
            self.assertEqual(colours.roles("Mine")["panel"], "#7f7f7f")
            self.assertEqual(colours.listing()[0]["name"], "Mine")
            colours.OWN.write_text(json.dumps({"places": {"dim": "nothing @ 15%"}}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "nothing"):
                colours.roles()
            colours.OWN.write_text("{", encoding="utf-8")
            self.assertEqual(colours.roles()["room"], "#1b1b1b")


if __name__ == "__main__":
    unittest.main()

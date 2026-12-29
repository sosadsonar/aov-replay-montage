"""What a Flowborn wears, read out of a message made here (aov/scene/flowborn.py)."""
import io
import struct
import unittest
from unittest import mock

from PIL import Image

from aov.scene import clip_rows, flowborn, hero_model
from aov.scene.flowborn import FEMALE, MALE, PLAIN, UNSAID


def record(sex, parts, outfit=0, colour=1, address=b""):
    """A player's piece of the message, between other numbers that look a little like it."""
    pairs = b"".join(struct.pack(">II", p // 10_000_000, p) for p in parts)
    return (b"\0\0\0\1\0" + struct.pack(">II", 0, 0) + b"\xff" * 30 + b"\0\0\0\1\0" + struct.pack(">II", outfit, len(parts)) + pairs
            + struct.pack(">IIBBII", 0, 0, sex, colour, 4, len(address) + 1) + address + b"\0" + b"\0" * 40)


class Worn(unittest.TestCase):
    def test_every_player_has_their_own(self):
        wears = [(FEMALE, (12007011, 22000000, 52007005, 92007018, 112000000), PLAIN), (MALE, (), 5), (MALE, (161002007,), 3), UNSAID]
        message, starts = b"\1" * 50, []
        for n, (sex, parts, colour) in enumerate(wears):
            starts.append(len(message))
            message += b"\2" * 60 + record(sex, parts, 7022 * (n == 0), colour, address=b"https://example.org/a.png" * (n % 2))
        self.assertEqual([wear for _, wear in flowborn.worn(message)], wears)
        self.assertEqual([flowborn.of_player(message, at) for at in starts], wears)
        self.assertEqual(flowborn.of_player(message, len(message)), UNSAID)
        self.assertEqual(flowborn.worn(message[:-60])[:3], flowborn.worn(message)[:3])         # cut off: what is whole is still read
        self.assertEqual(flowborn.worn(b"\0\0\0\1\0" + b"\0" * 9), [])

    def test_parts_of_the_other_sex_are_no_clothes(self):
        self.assertEqual(flowborn.worn(record(MALE, (12007011,))), [])

    def test_what_goes_without_saying(self):
        self.assertEqual(set(flowborn.dressing((MALE, (), 1))), {51000001, 21000000, 11000000})
        self.assertEqual(set(flowborn.dressing((FEMALE, (), 1))), {52000001, 22000000, 12000000})
        self.assertEqual(flowborn.dressing((MALE, (31000000, 41000000, 61007006), 1)), [31000000, 41000000, 61007006])      # a helmet hides head and hair
        self.assertIn(22000000, flowborn.dressing((FEMALE, (52007005,), 1)))

    def test_the_colour_of_the_match_goes_on_the_skin_only(self):
        rows = [bytes([n]) + b"".join(struct.pack("<I", len(w)) + w for w in (closet, battle, b"x\0")) + b"\1\1" for n, closet, battle in ((1, b"FFFFFF\0", b"FFFFFF\0"), (5, b"605D5C\0", b"336699\0"))]
        table = b"MSES" + bytes(8) + struct.pack("<I", len(rows)) + bytes(0x84 - 16) + struct.pack("<II", 0x8C, 0) + b"".join(struct.pack("<I", len(r)) + r for r in rows)
        colours = flowborn.read_colours(table)
        self.assertEqual(colours, {1: (1, 1, 1), 5: (.2, .4, .6)})
        with mock.patch.object(flowborn, "tables", lambda: (colours, {162000009: 5})):
            self.assertIsNone(flowborn.skin_colour((FEMALE, (), 1)))
            self.assertEqual(flowborn.skin_colour((MALE, (), 5)), (.2, .4, .6))
            self.assertEqual(flowborn.skin_colour((FEMALE, (162000009,), 1)), (.2, .4, .6))      # this face has a colour of its own
        with mock.patch.object(flowborn, "tables", lambda: ({}, {})):
            self.assertIsNone(flowborn.skin_colour((MALE, (), 5)))
        picture, mask = Image.new("RGB", (2, 1), (200, 100, 50)), Image.new("RGB", (2, 1))
        mask.putpixel((1, 0), (255, 255, 255))
        png = io.BytesIO()
        picture.save(png, "PNG")
        with Image.open(io.BytesIO(hero_model.skinned(png.getvalue(), mask, (.2, .4, .6)))) as out:
            self.assertEqual([out.getpixel((x, 0)) for x in (0, 1)], [(200, 100, 50, 255), (40, 40, 30, 255)])

    def test_clips_with_everybody_as_the_woman_of_the_start_are_made_again(self):
        row = {"bodies": 6, "models": {"Flowborn": "Prefab_F_P0000_Onesie_A0001_Lod1"}, "bodiless": []}
        self.assertTrue(clip_rows.outdated(row))
        self.assertFalse(clip_rows.outdated({**row, "bodies": clip_rows.BODIES}))
        self.assertFalse(clip_rows.outdated({**row, "models": {"Murad": "13111_Murad_LOD1"}}))


if __name__ == "__main__":
    unittest.main()

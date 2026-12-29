"""What a Flowborn wears, read out of a message made here (aov/scene/flowborn.py)."""
import struct
import unittest

from aov.scene import clip_rows, flowborn
from aov.scene.flowborn import FEMALE, MALE


def record(sex, parts, outfit=0, colour=1, address=b""):
    """A player's piece of the message, between other numbers that look a little like it."""
    pairs = b"".join(struct.pack(">II", p // 10_000_000, p) for p in parts)
    return (b"\0\0\0\1\0" + struct.pack(">II", 0, 0) + b"\xff" * 30 + b"\0\0\0\1\0" + struct.pack(">II", outfit, len(parts)) + pairs
            + struct.pack(">IIBBII", 0, 0, sex, colour, 4, len(address) + 1) + address + b"\0" + b"\0" * 40)


class Worn(unittest.TestCase):
    def test_every_player_has_their_own(self):
        wears = [(FEMALE, (12007011, 22000000, 52007005, 92007018, 112000000)), (MALE, ()), (MALE, (161002007,)), (FEMALE, ())]
        message, starts = b"\1" * 50, []
        for n, (sex, parts) in enumerate(wears):
            starts.append(len(message))
            message += b"\2" * 60 + record(sex, parts, outfit=7022 * (n == 0), address=b"https://example.org/a.png" * (n % 2))
        self.assertEqual([wear for _, wear in flowborn.worn(message)], wears)
        self.assertEqual([flowborn.of_player(message, at) for at in starts], wears)
        self.assertEqual(flowborn.of_player(message, len(message)), (FEMALE, ()))
        self.assertEqual(flowborn.worn(message[:-60])[:3], flowborn.worn(message)[:3])         # cut off: what is whole is still read
        self.assertEqual(flowborn.worn(b"\0\0\0\1\0" + b"\0" * 9), [])

    def test_parts_of_the_other_sex_are_no_clothes(self):
        self.assertEqual(flowborn.worn(record(MALE, (12007011,))), [])

    def test_what_goes_without_saying(self):
        self.assertEqual(set(flowborn.dressing((MALE, ()))), {51000001, 21000000, 11000000})
        self.assertEqual(set(flowborn.dressing((FEMALE, ()))), {52000001, 22000000, 12000000})
        self.assertEqual(flowborn.dressing((MALE, (31000000, 41000000, 61007006))), [31000000, 41000000, 61007006])      # a helmet hides head and hair
        self.assertIn(22000000, flowborn.dressing((FEMALE, (52007005,))))

    def test_clips_with_everybody_as_the_woman_of_the_start_are_made_again(self):
        row = {"bodies": 5, "models": {"Flowborn": "Prefab_F_P0000_Onesie_A0001_Lod1"}, "bodiless": []}
        self.assertTrue(clip_rows.outdated(row))
        self.assertFalse(clip_rows.outdated({**row, "bodies": clip_rows.BODIES}))
        self.assertFalse(clip_rows.outdated({**row, "models": {"Murad": "13111_Murad_LOD1"}}))


if __name__ == "__main__":
    unittest.main()

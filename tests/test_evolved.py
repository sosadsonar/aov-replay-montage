"""Which body a skin that evolves shows, with tables made here."""
import struct
import unittest

from aov.scene import evolved


def text(word):
    return struct.pack("<I", len(word) + 1) + word.encode() + b"\0"


def table(*rows):
    return bytes(140) + b"".join(struct.pack("<I", len(row)) + row for row in rows)


class EvolvedTests(unittest.TestCase):
    def setUp(self):
        feature = lambda number, level, spot, kind, word: struct.pack("<3I4B", number, 116, 11620, level, spot, 0, 2) + text("icon") + struct.pack("<H", kind) + text(word)
        conditions = table(feature(1, 1, 1, 20, "20011"), feature(2, 2, 1, 3, "20014"), feature(3, 3, 1, 20, "20013"), feature(4, 4, 3, 20, "20014"))
        models = table(*(struct.pack("<I", n) + text(lobby) + text(battle) for n, lobby, battle in (
            (20011, "Hero_01", ""), (20013, "Hero_03", "Hero_03"), (20014, "Hero_04", "Hero_04"))))
        self.rows = evolved.read(conditions, models)[116, 20]

    def test_only_features_that_replace_the_body_are_read(self):
        self.assertEqual(self.rows, [(1, 1, ""), (3, 1, "Hero_03"), (4, 3, "Hero_04")])

    def test_the_highest_row_below_the_level_counts(self):
        self.assertEqual([evolved.body(self.rows, level) for level in range(1, 6)], [None, None, None, "Hero_03", "Hero_04"])

    def test_a_row_of_the_same_level_needs_its_feature_switched_on(self):
        self.assertEqual(evolved.body(self.rows, 4, [3]), "Hero_04")
        self.assertEqual(evolved.body(self.rows, 4, [1]), "Hero_03")


if __name__ == "__main__":
    unittest.main()

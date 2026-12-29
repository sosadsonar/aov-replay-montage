"""Rare commands of a recording: each must take exactly its own bytes, or all that follows is lost."""
import unittest

from aov.replay.replay_decode import commands


class CommandTests(unittest.TestCase):
    def test_a_player_who_drops_out_does_not_end_the_reading(self):
        moves = "01 00000245 04 0002 0a01"                # any known command after it must be found again
        rows = {"03 000003e9 01": {"object_id": 1001, "state": "disconnected"}, "05 02 0000034d": None, "05 01 0000034d": None,
                "09 01 00000618 00000509": None}
        for rare, fields in rows.items():
            with self.subTest(rare=rare):
                data = bytes.fromhex(rare + moves)
                found = list(commands(data, 0, len(data), 2, typed=True))
                self.assertEqual([r["tag"] for r in found], [int(rare[:2]), 1])
                self.assertIsNone(found[0]["actor_id"])
                self.assertEqual(found[0].get("decoded", {}).get("fields"), fields)

    def test_an_unknown_command_is_told_not_guessed(self):
        with self.assertRaisesRegex(ValueError, "unsupported command 8"):
            list(commands(bytes(b"\x08" + bytes(12)), 0, 13, 1))


if __name__ == "__main__":
    unittest.main()

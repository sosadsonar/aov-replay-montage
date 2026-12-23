"""The montage's view of a recorded game run (aov.native.track), on a small made-up record."""
import unittest

import numpy as np

from aov.native.track import TICK, Track

COLUMNS = 10
S1 = "Prefab_Characters/Prefab_Hero/196_Elsu/skill/S1"


def cast(frame, actor, skill, action, slot, appoint=3, target=0, vector=(0, 0, 1000), position=(0, 0, 0)):
    return dict(frame=frame, actor=actor, skill=skill, action=action, slot=slot, appoint=appoint, target=target,
                vector=vector, position=position, speed=1.25)


def record():
    """Hero 7 (camp 1) walks along +x and casts S1; hero 8 (camp 2) stands, loses HP and dies at frame 20."""
    heroes = np.zeros((40, 2, COLUMNS), np.int32)            # frames 1..40; x z fx fz hp level gold behaviour skill y
    heroes[:, :, 2], heroes[:, :, 4], heroes[:, :, 5] = 1000, 100, 1
    heroes[:10, 0, 0], heroes[10:, 0, 0] = np.arange(10) * 200, 1800
    heroes[:9, 0, 7] = 2
    heroes[11:16, 0, 7], heroes[11:16, 0, 8] = 9, 19610       # the skill runs on frames 12..16
    heroes[:, 1, 1] = 5000
    heroes[10:19, 1, 4], heroes[19:30, 1, 4], heroes[19:30, 1, 7] = 40, 0, 1
    units = {900: dict(config=7200, kind=1, camp=1, host=0, rows=np.array([[5, 0, 0, 0, 1000, 50, 5, 200], [6, 0, 100, 0, 1000, 0, 1, 200]]))}
    deaths = [dict(frame=20, victim=101, killer=0, owner=100, revives=False),
              dict(frame=6, victim=900, killer=101, owner=101, revives=False)]
    heroes[:, 0, 9], heroes[:, 1, 9] = 200, 2400               # hero 8 sits on somebody's head
    return dict(events=dict(rows=[], statics=[], objects={}, paths={}), ids=[7, 8], camps=[1, 2], objects=[100, 101], frames=np.arange(1, 41), heroes=heroes,
                max_hp={1: [100, 100]}, units=units, bullets={}, deaths=deaths,
                casts=[cast(12, 100, 19610, S1, 1, vector=(0, 0, 1000), position=(1800, 0, 0)),
                       cast(14, 100, 90003, "Actions/commonresource/Heal5v5", 5, appoint=1, target=100)])


class TrackTests(unittest.TestCase):
    def setUp(self):
        # Roster order is not the record's order.
        self.track = Track(record(), [{"bCamp": 2, "heroId": 8, "actor_id": 22}, {"bCamp": 1, "heroId": 7, "actor_id": 11}])

    def test_roster_order_and_scene_axes(self):
        self.assertEqual(self.track.position[40].tolist(), [[0, -5], [1.8, 0]])
        self.assertEqual(self.track.index, {101: 0, 100: 1})
        self.assertEqual(self.track.height[40].tolist(), [2.4, .2])

    def test_states(self):
        states = self.track.states(1)
        self.assertEqual(states[5], "run")
        self.assertEqual(set(states[12:17]), {"skill:S1:12:1.250"})       # the heal does not interrupt it
        self.assertEqual(states[-1], "idle")
        self.assertEqual([s == "dead" for s in self.track.states(0)].index(True), 20)

    def test_casts_kills_and_events(self):
        time, skill, position, facing, aim, target = self.track.cast_rows(1)[0]
        self.assertEqual((round(time / TICK), skill, position.tolist(), facing, aim, target),
                         (12, 19610, [1.8, 0], -90, None, None))
        self.assertEqual(self.track.kills(), [(20 * TICK, 1, 0)])
        events = self.track.events(0, self.track.states(0))
        self.assertEqual([(e["event"], e.get("killer")) for e in events], [("death", 11), ("respawn", None)])

    def test_units(self):
        unit, = self.track.units()
        self.assertEqual((unit.config, unit.dead, unit.max_hp), (7200, 6, 50))
        np.testing.assert_allclose(unit.facing, -90)
        np.testing.assert_allclose(unit.height, .2)


if __name__ == "__main__":
    unittest.main()

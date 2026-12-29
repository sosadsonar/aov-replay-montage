"""Raw export and what post paints on it: health bars, fog, who may be seen, marks for the edit."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import types
import unittest

import numpy as np

from aov.replay.replay_motion import TICK
from aov.scene import film_fog, film_post, film_raw, film_sight, health_bars

try:
    import cv2
except ImportError:
    cv2 = None

NAMES = ["A", "B"]
ROSTER = [{"heroId": 1, "bCamp": 1}, {"heroId": 2, "bCamp": 2}]


def track(last=200, dies=90):
    hp = np.full((last + 1, 2), 4000)
    hp[60:, 1] = 2000
    hp[dies:, 1] = 0
    out = types.SimpleNamespace(last=last, hp=hp, max_hp=np.full_like(hp, 4000), level=np.full_like(hp, 7), dead=hp <= 0, index={11: 0, 22: 1}, order=[0, 1],
                                kills=lambda: [(dies * TICK, 0, 1)])
    out.record = {"sight": {f: [1, 0 if 30 <= f < 60 else 1] for f in range(0, last, 3)}, "deaths": [{"frame": dies, "victim": 22}]}
    return out


class PostTests(unittest.TestCase):
    def setUp(self):
        self.known = health_bars.hero_names
        health_bars.hero_names = lambda roster: NAMES

    def tearDown(self):
        health_bars.hero_names = self.known

    def rows(self, say, hidden=None, count=240):
        times = [k / 30 for k in range(count)]
        people = [{"A": [.3, .5, .05], "B": [.7, .5, .05]} for _ in times]
        return times, health_bars.rows(people, hidden or {}, times, track(), ROSTER, {"when": None, "who": "all", "level": True, **say}, "A")

    def test_bars_follow_health_and_go_with_the_dead(self):
        times, rows = self.rows({})
        share = {round(times[n], 2): r["now"] for n, line in enumerate(rows) for r in line if r["name"] == "B"}
        self.assertAlmostEqual(share[2.0], 1.0)
        self.assertAlmostEqual(share[5.0], .5)
        death = 90 * TICK
        self.assertTrue(any(r["name"] == "B" for r in rows[int(death * 30) + 3]))          # the white part still falls
        self.assertFalse(any(r["name"] == "B" for r in rows[int(death * 30) + 50]))
        self.assertEqual({r["color"] for line in rows for r in line}, {health_bars.OURS, health_bars.THEIRS})

    def test_bars_only_when_and_for_whom_they_are_wanted(self):
        times, rows = self.rows({"when": [[2, 3]], "who": "theirs"})
        shown = [times[n] for n, line in enumerate(rows) if line]
        self.assertEqual({r["name"] for line in rows for r in line}, {"B"})
        self.assertTrue(1.8 < min(shown) <= 2 and 3 <= max(shown) < 3.2, (min(shown), max(shown)))
        alphas = [line[0]["alpha"] for line in rows if line]
        self.assertLess(max(abs(np.diff(alphas))), .4)                                      # they fade
        _, rows = self.rows({}, hidden={"B": [True] * 240})
        self.assertEqual({r["name"] for line in rows for r in line}, {"A"})

    def test_bars_go_into_the_light_with_the_picture(self):
        film, there = {"fps": 20, "change": .5}, lambda shot: [health_bars.at_change(film, shot, n, 40) for n in range(40)]
        self.assertEqual(set(there({})), {1.0})                                             # a plain cut
        out = there({"out": "light"})
        self.assertEqual((out[:30], out[-1]), ([1.0] * 30, 0.0))
        self.assertEqual(there({"in": "light"}), out[::-1])
        picture, layer = np.full((1, 1, 3), .5), np.array([[[.8, .8, .8, 1.0]]])
        self.assertAlmostEqual(health_bars.over(picture, layer, 0)[0, 0, 0], .5)
        self.assertAlmostEqual(health_bars.over(picture, layer)[0, 0, 0], .8)

    def test_bars_change_at_the_cut_and_stay_in_the_picture(self):
        say = {"when": [[2, 3], [3, 4]], "who": "all", "level": True}
        self.assertIsNone(health_bars.by_cut(say, [1, 2]))                                  # only the shot beside it has them
        self.assertIsNone(health_bars.by_cut(say, [2, 4])["when"])                          # all of it: its handles too
        self.assertEqual(health_bars.by_cut(say, [3, 6]), say)
        line = lambda y: health_bars.part_ways([[{"name": "A", "x": .5, "y": y, "unit": .06}] for _ in range(9)], [1920, 1080])[4][0]
        place = lambda y: y - health_bars.LIFT * .06 * 16 / 9 - line(y)["up"]
        self.assertAlmostEqual(place(.12), health_bars.TOP)
        self.assertEqual(line(.6)["up"], 0)
        self.assertLess(place(-.1), 0)                                                      # goes out with its hero

    def test_no_flag_no_bars(self):
        self.assertIsNone(health_bars.wish({}, {}))
        self.assertIsNone(health_bars.wish({"bars": True}, {"bars": False}))
        self.assertIsNone(film_fog.wish({}, {}))
        self.assertEqual(film_sight.unseen({}, {"span": [0, 1]}, None, None), {})

    @unittest.skipUnless(cv2, "no OpenCV")
    def test_a_bar_is_drawn_over_the_hero_and_nowhere_else(self):
        row = {"name": "A", "x": .5, "y": .6, "unit": .04, "now": .5, "late": .7, "top": 4000, "level": 12, "color": health_bars.OURS, "alpha": 1.0, "up": 0.0}
        for size in ((1920, 1080), (1080, 1920)):
            layer = health_bars.paint([row], size)
            ys, xs = np.nonzero(layer[..., 3] > .5)
            self.assertAlmostEqual(ys.mean() / size[1], .6 - 1.6 * .04 * size[0] / size[1], delta=.01)
            self.assertLess(abs(xs.mean() / size[0] - .5), .02)
            y = int(round(ys.mean()))
            long = health_bars.LONG * max(size)
            at = lambda part: layer[y, int(size[0] / 2 + (part - .5) * long)]
            self.assertGreater(at(.3)[1], at(.3)[2] * 1.5)                                  # green: health
            self.assertGreater(at(.6)[:3].min(), .8)                                        # white: just lost
            self.assertLess(at(.9)[:3].max(), .1)                                           # dark: gone
        health_bars.paint([{**row, "x": 1.02, "y": .02}], (640, 360))                       # over the edge

    def test_bars_make_room_for_each_other(self):
        base = {"unit": .02, "alpha": 1, "up": 0.0}
        lines = [[{**base, "name": "A", "x": .5, "y": .50}, {**base, "name": "B", "x": .51, "y": .505}] for _ in range(20)]
        line = health_bars.part_ways(lines, (1920, 1080))[10]
        tops = [r["y"] - r["up"] for r in line]
        self.assertGreater(abs(tops[0] - tops[1]), 1.5 * health_bars.THICK * 1920 / 1080)

    def test_who_is_not_seen_is_left_out(self):
        film = {"cast": {"hero": "A"}, "match": "1", "sight": "ours"}
        found = film_sight.unseen(film, {"span": [0, 8]}, track(), ROSTER)
        self.assertEqual(list(found), ["B"])
        (a, b), = found["B"]["when"]
        self.assertAlmostEqual(a, 30 * TICK, delta=.01)
        self.assertAlmostEqual(b, 60 * TICK, delta=.01)
        self.assertEqual(film_sight.unseen({**film, "sight": {"see": "ours", "but": [[0, 9, "all"]]}}, {"span": [0, 8]}, track(), ROSTER), {})
        self.assertEqual(film_sight.unseen({**film, "sight": "theirs"}, {"span": [0, 8]}, track(), ROSTER), {})

    @unittest.skipUnless(cv2, "no OpenCV")
    def test_fog_is_clear_near_and_thick_far_away(self):
        down = {"place": [0, 0, 30], "right": [1, 0, 0], "up": [0, 1, 0], "ahead": [0, 0, -1], "fov": 90}
        say = film_fog.wish({"fog": True}, {"camera": [{}]})
        amount, _ = film_fog.cover(say, down, (320, 180), None, [(0, 0)], 1.0, 0.0)
        self.assertLess(amount[90, 160], .01)
        self.assertGreater(amount[90, 2], .95)
        eyes = {"place": [0, 0, 1.6], "right": [1, 0, 0], "up": [0, 0, 1], "ahead": [0, 1, 0], "fov": 75}
        say = film_fog.wish({"fog": True}, {"camera": [{"eyes": "A"}]})
        self.assertEqual(say["kind"], "eyes")
        self.assertEqual([film_fog.wish({"fog": True}, {"camera": [{"pitch": p}]})["kind"] for p in (8, 64)], ["eyes", "map"])
        near, middle, far = (float(film_fog.cover(say, eyes, (32, 18), np.full((18, 32), d, np.float32), [], 0, 0)[0][9, 16]) for d in (5, 14, 60))
        self.assertLess(near, .05)
        self.assertTrue(.2 < middle < .97, middle)
        self.assertGreater(far, .99)
        with self.assertRaises(SystemExit):
            film_fog.cover(say, eyes, (32, 18), None, [], 0, 0)
        self.assertEqual(film_fog.shown({"when": [[2, 3]]}, 5), 0)
        self.assertEqual(film_fog.shown({"when": [[2, 3]]}, 2.5), 1)

    def test_depth_survives_packing(self):
        metres = np.array([0, .3, 5, 40, 380.0])
        self.assertTrue(np.allclose(film_fog.unpack(film_fog.pack(metres)), metres, rtol=2e-3, atol=2e-3))

    @unittest.skipUnless(cv2 and shutil.which("ffmpeg"), "no OpenCV or ffmpeg")
    def test_depth_of_unreal_is_read_in_metres(self):
        far = np.linspace(100, 30000, 64 * 32, dtype="<f4").reshape(32, 64)                 # centimetres
        with tempfile.TemporaryDirectory() as folder:
            for kind in ("float", "half"):                                                  # both with an alpha channel, as Unreal writes them
                file, out = Path(folder) / "00000.exr", Path(folder) / "00000.png"
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gbrapf32le", "-s", "64x32", "-i", "-", "-c:v", "exr", "-format", kind,
                                "-frames:v", "1", str(file)], input=np.stack([far] * 4).tobytes(), check=True)
                film_raw.one_depth((file, out))
                self.assertTrue(np.allclose(film_fog.unpack(cv2.imread(str(out), cv2.IMREAD_UNCHANGED)), far / 100, rtol=3e-3))

    def test_raw_shot_has_nothing_added(self):
        film = {"fps": 30, "size": [1920, 1080], "folder": "/nowhere", "raw": {"handles": .25}}
        shot = {"name": "a", "clip": "c", "span": [10, 12], "speed": [[10, .4]], "beats": 3, "in": "whip", "hits": [[11, "B"]], "bars": True, "unreal": {"sun": 3},
                "camera": [{"at": 10, "on": ["A"], "fov": 40, "shake": .1, "fstop": .3}]}
        film_raw.window, known = (lambda *_: (9, 12.1)), film_raw.window
        try:
            raw = film_raw.raw_shot(film, shot)
        finally:
            film_raw.window = known
        self.assertEqual((raw["name"], raw["speed"], raw["span"], raw["fps"]), ("raw-a", [], [9.75, 12.07], 60))
        self.assertFalse({"beats", "in", "bars"} & set(raw))
        self.assertEqual(raw["camera"], [{"at": 10, "on": ["A"], "fov": 40}])
        self.assertEqual({**film_raw.CLEAN, "sun": 3}, raw["unreal"])
        self.assertEqual(shot["camera"][0]["shake"], .1)                                    # the script itself stays

    def test_a_rewound_clip_is_heard_in_parts(self):
        from aov.scene.film_post import runs
        self.assertEqual(runs([1.0, 1.1, 1.2]), [(0, 3, False)])
        self.assertEqual(runs([1.0, 1.0, 1.1, 1.1]), [(0, 4, False)])
        found = runs([1.0, 1.1, 1.2, 1.1, 1.0, 1.1, 1.2])
        self.assertEqual(found, [(0, 3, False), (3, 5, True), (5, 7, False)])
        self.assertEqual(runs([1.0]), [(0, 1, False)])

    def test_the_sound_is_cut_before_or_after_the_picture(self):
        from aov.scene.film_post import heard, splits
        clock = {"fps": 10, "clips": [{"name": n, "seconds": [k / 10 for k in range(20)]} for n in "abc"]}
        found = splits({"marks": [{"cut": "b", "sound": -.4}, {"cut": "c", "sound": .5}, {"match": 3, "sound": 1}]}, clock)
        self.assertEqual(found, [(0, -4), (4, 5), (-5, 0)])
        long = [len(heard(c["seconds"], *more, 10)) for c, more in zip(clock["clips"], found)]
        self.assertEqual((long, sum(long)), ([16, 29, 15], 60))                             # together as long as the film, without a gap
        self.assertAlmostEqual(heard([0, .05, .1], 2, 1, 10)[0], -.2)
        self.assertEqual(splits({"marks": [{"cut": "b", "sound": -9}, {"cut": "c", "sound": -9}]}, {**clock, "clips": [{"name": n, "seconds": [0] * 5} for n in "abc"]}), [(0, -2), (2, -4), (4, 0)])

    def test_a_smash_cut_comes_out_of_silence(self):
        from aov.scene.film_post import hush
        from aov.scene.match_sound import RATE
        effect = {"at": 2.0, "span": [-15, 10], "tracks": {"hush": [[-15, 0, [0, 0, 1, 1]], [-9, 1, [0, 0, 1, 1]], [0, 1, [0, 0, 1, 1]], [0, 0, [0, 0, 1, 1]]]}}
        left = hush({"effects": [effect]}, 30, 3 * RATE)
        self.assertEqual([round(float(left[int(t * RATE)]), 2) for t in (0, 1.49, 1.6, 1.75, 1.99, 2.001, 2.9)], [1, 1, .5, 0, 0, 1, 1])
        self.assertIsNone(hush({"effects": [{"at": 1, "span": [0, 1], "tracks": {}}]}, 30, 10))

    def test_the_air_still_rings_when_time_stops(self):
        from aov.scene.film_post import ringing
        from aov.scene.match_sound import RATE
        blow = np.zeros((int(.5 * RATE), 2), np.float32)
        blow[-RATE // 10:] = np.sin(np.arange(RATE // 10) * .05)[:, None]
        tail = ringing(blow, 1.2)
        loud = lambda a, b: np.abs(tail[int(a * RATE):int(b * RATE)]).mean()
        self.assertEqual(len(tail), int(1.2 * RATE))
        self.assertTrue(loud(0, .2) > 3 * loud(.8, 1) > 0)

    def test_a_shot_that_stands_still_has_no_hits_and_no_mark_on_its_cut(self):
        with tempfile.TemporaryDirectory() as folder:
            film, shots = {"root": Path(folder), "fps": 30, "size": [1920, 1080]}, []
            for name, span, more in (("raw-a", [10, 11], {}), ("raw-b", [11, 12], {"freeze": 11})):
                (film["root"] / name).mkdir()
                (film["root"] / name / "shot.json").write_text(json.dumps({"camera": [{"ahead": [0, .4, -.9]}] * 60}))
                (film["root"] / name / "people.json").write_text(json.dumps({"rows": [{"A": [.3, .5, .02], "B": [.7, .5, .02]}] * 60, "hidden": {}}))
                shots.append({"name": name, "of": name[4:], "span": span, "handles": [0, 0], "fps": 30, "over": 0, "camera": [{"at": span[0], **more}]})
            shots[1]["after"] = "a"
            clips, marks = film_raw.marks(film, shots, [(11.5, 0, 1)], NAMES)
        self.assertEqual((clips[1]["match"], clips[1]["frozen"]), ([11, 11], True))
        self.assertEqual([(m["kind"], m.get("use")) for m in marks], [("cut", "none")])

    def test_pictures_a_second_are_chosen_for_all_or_for_one(self):
        film = lambda: {"fps": 30, "raw": {"handles": .5}, "shots": [{"name": "1-duel"}, {"name": "2-kill", "raw": {"dense": 120}}, {"name": "3-slow", "speed": [[1, .4]]}, {"name": "4-kill", "raw": {"fps": 120}}]}
        rates = lambda f: [film_raw.rate(f, s) for s in f["shots"]]
        one = film()
        self.assertEqual(rates(one), [30, 120, 60, 120])
        film_raw.choose(one, 60)
        self.assertEqual((rates(one), one["raw"]), ([60] * 4, {"handles": .5, "fps": 60}))
        film_raw.choose(one, 30, ["2-kill"])
        self.assertEqual(rates(one), [60, 30, 60, 60])
        film_raw.choose(one, None, ["2-kill"])                       # by itself again: as its recipe wishes; the others keep what was chosen for all
        self.assertEqual((rates(one), one["raw"]), ([60, 120, 60, 60], {"handles": .5}))
        film_raw.choose(one, None)
        self.assertEqual(rates(one), [30, 120, 60, 120])             # as the recipes wish, also in films that were made before
        for wrong in ((5, ()), (60, ["9-nobody"])):
            with self.assertRaises(ValueError):
                film_raw.choose(film(), *wrong)

    def test_marks_know_cut_hit_place_direction_and_angle(self):
        with tempfile.TemporaryDirectory() as folder:
            film = {"root": Path(folder), "fps": 30, "size": [1920, 1080]}
            shots = []
            for name, ahead in (("raw-a", -.9), ("raw-b", -.1)):
                (film["root"] / name).mkdir()
                (film["root"] / name / "shot.json").write_text(json.dumps({"camera": [{"ahead": [0, .4, ahead]}] * 90}))
                (film["root"] / name / "people.json").write_text(json.dumps({"rows": [{"A": [.3, .5, .02], "B": [.7, .5, .02]}] * 90, "hidden": {}}))
                shots.append({"name": name, "of": name[4:], "span": [10, 13], "handles": [.5, .5], "fps": 30, "over": 0, "camera": [{}]})
            shots[1]["span"] = [20, 23]
            clips, marks = film_raw.marks(film, shots, [(11, 0, 1), (21.5, 0, 1), (99, 0, 1)], NAMES)
        self.assertEqual([c["view"] for c in clips], ["top", "side"])
        self.assertEqual([(m["at"], m["kind"]) for m in marks], [(.5, "hit"), (2.0, "cut"), (3.0, "hit")])
        self.assertEqual((marks[0]["direction"], marks[0]["focus"], marks[-1]["strength"]), (0, [.7, .5], 1.0))
        self.assertEqual(clips[0]["anchor"], [.5, 1.0])

    def test_marks_of_the_script_win(self):
        data = {"clips": [{"name": "a", "long": 2.0, "match": [10, 12]}, {"name": "b", "long": 1.0, "match": [20, 21]}],
                "marks": [{"at": 1.0, "kind": "hit", "strength": .5}, {"at": 2.0, "kind": "cut"}, {"at": 2.5, "kind": "hit", "strength": 1.0}]}
        got = film_post.with_wishes(data, [{"match": 20.45, "use": "speed_ramp"}, {"at": 1.7, "kind": "drop"}, {"cut": "b", "use": "none"}, {"match": 11.6}])["marks"]
        self.assertEqual([(m["at"], m["kind"], m.get("use")) for m in got],
                         [(1.0, "hit", None), (1.6, "hit", None), (1.7, "drop", None), (2.0, "cut", "none"), (2.5, "hit", "speed_ramp")])
        self.assertEqual(got[-1]["strength"], 1.0)
        self.assertEqual(len(data["marks"]), 3)
        for wrong in ({"match": 15}, {"cut": "c"}):
            with self.assertRaises(SystemExit):
                film_post.with_wishes(data, [wrong])

    def test_blows_come_from_the_health_that_is_lost(self):
        found = film_raw.strikes(track(), 1, 0, 200 * TICK)
        self.assertEqual([round(second / TICK) for second, _ in found], [60, 90])
        self.assertEqual(found[0][1], .7)
        self.assertEqual(film_raw.strikes(track(), 0, 0, 200 * TICK), [])


if __name__ == "__main__":
    unittest.main()

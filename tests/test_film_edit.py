"""The timeline from the command line: pieces, beats, wishes, layers of sound, a film from videos; fights and the shots made for them."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import types
import unittest

import numpy as np

from aov.replay import fights
from aov.scene import film_edit, film_post, film_shots
from aov.scene.match_sound import RATE

SKILL = Path(os.environ.get("AOV_SKILL", Path.home() / "skill-builder")) / "scripts/keyframes.py"
READY = importlib.util.find_spec("cv2") and shutil.which("ffmpeg") and SKILL.exists()


def clock():
    spec = importlib.util.spec_from_file_location("clip_clock", Path(__file__).parents[1] / "blender/clip_clock.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PiecesTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        root, clips = Path(self.folder.name), []
        for k, name in enumerate(("a", "b", "c")):
            (root / name).mkdir()
            for n in range(75):                          # half a second of handles on both sides
                (root / name / f"{n:05d}.png").touch()
            clips.append({"name": name, "src": str(root / name), "fps": 30, "from": .5, "long": 1.5, "view": "top", "match": [100 * k, 100 * k + 1.5]})
        self.data = {"fps": 30, "size": [320, 180], "seed": "t", "clips": clips, "marks": [{"at": .8, "kind": "hit", "strength": .8}, {"at": 1.5, "kind": "cut"}, {"at": 3.0, "kind": "cut"},
                                                                                          {"at": 3.9, "kind": "hit", "strength": 1.0}, {"at": 4.2, "kind": "hit", "strength": .4}]}
        self.film = {"title": "t"}

    def tearDown(self):
        self.folder.cleanup()

    def do(self, text):
        self.film, said = film_edit.change(self.film, self.data, *(lambda w: (w[0], w[1:]))(text.split()))
        return said

    def test_velocity_of_a_piece(self):
        self.film["beats"] = [.5, 1.0]
        self.do("velocity a slow=0.2")
        laid = self.laid()
        self.assertEqual([c.get("velocity") for c in laid["clips"]], [{"slow": .2}, None, None])
        self.do("velocity a zoom=0.05 slow=")            # one value more, one given back
        self.assertEqual(self.film["velocity"], {"a": {"zoom": .05}})
        self.data["clips"][1]["view"] = "close"
        self.do("velocity all")
        self.assertEqual(sorted(self.film["velocity"]), ["a", "c"])      # close-ups are left out
        self.assertEqual([film_edit.suited(v) for v in (["top", "side", ["top", "close"]], ["side", "close"], [None, None])], [[True, False, False], [True, False], [True, True]])
        self.do("split a 0.7")
        self.assertEqual(len(self.film["velocity"]), 3)
        self.do("velocity a none")
        self.do("velocity none")
        self.assertNotIn("a", self.film.get("velocity", {}))
        for wrong in ("velocity a slow=9", "velocity a speed=1", "velocity nobody"):
            with self.assertRaises((ValueError, SystemExit)):
                self.do(wrong)

    def test_a_jump_cut_leaves_time_out_and_nothing_else(self):
        long = sum(r["long"] for r in film_edit.pieces(self.film, self.data))
        self.do("jump a 0.5 0.3")
        rows = self.film["timeline"]
        self.assertEqual([(r["id"], r["from"], r["long"]) for r in rows[:2]], [("a", 0, .5), ("a#2", .8, round(rows[1]["long"], 4))])
        self.assertAlmostEqual(sum(r["long"] for r in rows), long - .3, 3)
        self.assertEqual(film_edit.skipped(rows, 1), .3)
        self.assertIsNone(film_edit.skipped(rows, 2))
        self.assertIn({"cut": "a#2", "use": "none"}, self.film["marks"])
        end = rows[1]["from"] + rows[1]["long"]
        self.do("skip a#2 0.1")
        self.assertEqual(film_edit.skipped(self.film["timeline"], 1), .1)
        self.assertAlmostEqual(self.film["timeline"][1]["from"] + self.film["timeline"][1]["long"], end, 3)
        self.do("skip a#2 0")
        self.assertAlmostEqual(sum(r["long"] for r in self.film["timeline"]), long, 3)

    def laid(self):
        return film_edit.timed(self.film, self.data)

    def test_without_a_timeline_nothing_changes(self):
        self.assertIs(self.laid(), self.data)
        whole = film_edit.arranged(self.data, film_edit.pieces(self.film, self.data))
        named = film_post.with_wishes(self.data, ())
        again = film_post.with_wishes(whole, ())
        self.assertEqual([(round(m["at"], 3), m["kind"], m["id"]) for m in named["marks"]], [(round(m["at"], 3), m["kind"], m["id"]) for m in again["marks"]])

    @unittest.skipUnless(SKILL.exists(), "needs the skill")
    def test_pieces_are_cut_moved_and_taken_out(self):
        self.do("split c 0.5")
        self.assertEqual([(r["id"], r["from"], r["long"]) for r in self.film["timeline"]][2:], [("c", 0, .5), ("c#2", .5, 1.0)])
        self.do("move c#2 1")
        laid = self.laid()
        self.assertEqual([c["name"] for c in laid["clips"]], ["c#2", "a", "b", "c"])
        self.assertEqual([round(m["at"], 3) for m in laid["marks"] if m["kind"] == "hit"], [.4, .7, 1.8])          # hits stay on their pictures
        self.assertEqual([round(m["at"], 3) for m in laid["marks"] if m["kind"] == "cut"], [1.0, 2.5, 4.0])
        self.assertEqual(laid["clips"][0]["anchor"], [.4, 1.4])
        self.do("drop a")
        self.do("add a 2")
        self.assertEqual([r["id"] for r in self.film["timeline"]], ["c#2", "a", "b", "c"])
        self.do("trim a -0.3 1.2")
        self.assertEqual(self.laid()["clips"][1]["from"], .2)
        for wrong in ("trim a -0.6 1", "trim a 0.5 2", "split a 0.05", "jump a 0.05", "jump a 0.5 5", "skip b 0.2", "move z 1", "add z", "slip a 5"):
            before = json.dumps(self.film)
            with self.assertRaises(ValueError, msg=wrong):
                self.do(wrong)
            self.assertEqual(json.dumps(self.film), before)

    @unittest.skipUnless(SKILL.exists(), "needs the skill")
    def test_a_trim_leaves_the_effects_as_chance_made_them(self):
        effects = lambda: [(e["technique"], e["variant"], e["params"]) for e in film_edit.planned(self.film, self.data)[1]["effects"] if e["mark"] == "hit"]
        before = effects()
        self.do("trim b 0.1 1.3")
        self.assertEqual(effects(), before)

    @unittest.skipUnless(SKILL.exists(), "needs the skill")
    def test_hits_are_brought_to_their_beats(self):
        song = Path(self.folder.name) / "song.mp3"
        song.touch()
        self.do(f"music {song} 10")
        self.do("beats 10.7 11.2 13.8")
        self.assertEqual(film_edit.beats(self.film), [.7, 1.2, 3.8])
        self.assertEqual([m["off"] for m in film_edit.meetings(self.film, self.data)], [3, 3, 12])
        self.assertEqual(self.do("fit all"), [])
        met = film_edit.meetings(self.film, self.laid())
        self.assertEqual([m["off"] for m in met], [0, 0, 9])
        self.assertAlmostEqual(self.film["timeline"][0]["from"], .1)
        self.do(f"music {song} 20")
        self.assertIn("beats", self.film)                                # the same song: its beats stay
        self.do("music none")
        self.assertNotIn("beats", self.film)

    @unittest.skipUnless(SKILL.exists(), "needs the skill")
    def test_wishes(self):
        self.do("mark cut:b use=slide ease=overshoot set.long=0.3")
        self.assertEqual(self.film["marks"], [{"cut": "b", "use": "slide", "ease": "overshoot", "set": {"long": .3}}])
        effect = next(e for e in film_edit.planned(self.film, self.data)[1]["effects"] if e["at"] == 1.5)
        self.assertEqual((effect["technique"], effect["ease"], effect["params"]["long"]), ("slide", "overshoot", .3))
        self.do("mark cut:b use=whip")
        self.assertEqual(self.film["marks"], [{"cut": "b", "use": "whip"}])
        self.do("mark hit:200.9 use=speed_ramp")
        with self.assertRaises(ValueError):
            self.do("mark hit:200.9 ease=bounce")
        self.do("mark at:2.0 kind=drop use=hit_shake")
        self.do("drop b")                                                 # its wish goes with it, the others stay
        self.assertEqual([list(m)[0] for m in self.film["marks"]], ["match", "at"])
        self.do("mark at:2.0 none")
        self.do("mark hit:200.9 use=")
        self.assertNotIn("marks", self.film)
        with self.assertRaises(ValueError):
            self.do("mark cut:c colour=red")

    def test_the_sound_of_a_cut_is_a_wish_of_its_own(self):
        marks = film_edit.wish([], {"cut": "b"}, {"sound": -.4})
        self.assertEqual(marks, [{"cut": "b", "sound": -.4}])
        self.assertEqual(film_edit.wish(marks, {"cut": "b"}, {"sound": None}), [])
        for key, value in (({"match": 3}, .2), ({"cut": "b"}, "late")):
            with self.assertRaises(ValueError):
                film_edit.wish([], key, {"sound": value})

    def test_loudness(self):
        self.assertEqual(film_post.loudness({}), {"game": 1, "voices": 1, "music": 1, "sfx": 1})
        self.assertEqual(film_post.loudness({"music": {"file": "x"}})["game"], .6)
        self.do("mix game=0.3 mute=music,sfx")
        self.assertEqual(film_post.loudness(self.film), {"game": .3, "voices": 1, "music": 0, "sfx": 0})
        self.do("mix mute=")
        self.assertEqual(film_post.loudness(self.film)["music"], 1)
        self.do("sfx boom 1.5")
        self.do("sfx rise 1.0 0.5")
        self.assertEqual([s["file"] for s in self.film["sfx"]], ["rise", "boom"])
        self.do("sfx none 1.5")
        self.assertEqual([s["at"] for s in self.film["sfx"]], [1.0])
        for wrong in ("mix drums=1", "mix game=9", "sfx no-such-file.wav 1"):
            with self.assertRaises(ValueError):
                self.do(wrong)


@unittest.skipUnless(READY, "needs OpenCV, ffmpeg and the skill highlight-montage")
class VideoTests(unittest.TestCase):
    def test_a_film_from_videos(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name, tone, size in (("one.mp4", 440, "400x180"), ("two.mp4", 880, "320x240")):
                subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s={size}:r=30:d=2", "-f", "lavfi", "-i", f"sine={tone}:d=2", "-pix_fmt", "yuv420p", "-shortest", str(root / name)], check=True)
            run = lambda module, *words: subprocess.run([sys.executable, "-m", f"aov.scene.{module}", *map(str, words)], capture_output=True, text=True, cwd=Path(__file__).parents[1])
            made = run("film_edit", "video", root / "film", root / "one.mp4", f"{root / 'two.mp4'}@0.5-1.5", "--size", "320x180")
            self.assertEqual(made.returncode, 0, made.stderr)
            raw = root / "film/raw/raw.json"
            self.assertNotEqual(run("film_edit", "video", root / "film", root / "one.mp4").returncode, 0)        # never over a film
            data = json.loads(raw.read_text())
            self.assertEqual([(c["long"], film_edit.count(c)) for c in data["clips"]], [(2.0, 60), (1.0, 30)])
            second = data["clips"][1]["name"]
            for words in (["mark", f"cut:{second}", "use=slide", "ease=out"], ["mark", "hit:0.9", "use=hit_shake"], ["sfx", "boom", "1"], ["mix", "sfx=0.5"]):
                done = run("film_edit", raw, *words)
                self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual([r["state"] for r in json.loads(run("film", root / "film/film.aovm", "status", "--json").stdout)], ["video", "video"])
            out = run("film_post", "all", raw, root / "out.mp4", "--size", "160x90", "--fps", "60", "--progress")
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertIn("PICTURE 180/180", out.stdout)
            told = film_edit.probe(root / "out.mp4")
            self.assertEqual((round(told["fps"]), told["sound"]), (60, True))
            self.assertAlmostEqual(told["seconds"], 3, delta=.1)
            self.assertEqual(run("film_post", "sound", root / "film/raw/edit.json", root / "layers").returncode, 0)
            self.assertEqual({f.name for f in (root / "layers").glob("*")}, {"game.flac", "sfx.flac"})
            game = film_post.read_sound(root / "layers/game.flac")
            part = game[int(2.2 * RATE):int(2.8 * RATE), 0]
            self.assertAlmostEqual(np.abs(np.fft.rfft(part)).argmax() / (len(part) / RATE), 880, delta=5)          # the second video is heard after the cut


class FightTests(unittest.TestCase):
    CAMPS = [{"bCamp": 1 + (n > 4)} for n in range(10)]

    def track(self, kills, spots, blows=()):
        """blows: (seconds, attacker, victim, share of the health)"""
        position, hp = np.full((6000, 10, 2), 500.0), np.full((6000, 10), 1000.0)
        for hero, spot in spots.items():
            position[:, hero] = spot
        casts = [[] for _ in range(10)]
        for when, a, b, share in blows:
            tick = round(when / fights.TICK)
            casts[a].append({"slot": 0, "frame": tick, "target": b})
            hp[tick + 2:tick + 40, b] -= 1000 * share
        return types.SimpleNamespace(kills=lambda: kills, last=5999, position=position, hp=hp, max_hp=np.full((6000, 10), 1000.0), casts=casts, index={n: n for n in range(10)})

    def test_fights_belong_together_by_time_and_place(self):
        kills, spots = [(100, 0, 5), (103, 1, 6), (104, 5, 1), (111, 0, 7), (300, 2, 8)], {5: (0, 0), 6: (60, 0), 1: (5, 0), 7: (60, 5), 8: (0, 0)}
        track = self.track(kills, spots)
        found = fights.fights(track, self.CAMPS)
        self.assertEqual([[k["at"] for k in f["kills"]] for f in found], [[100, 104], [103, 111], [300]])
        self.assertEqual([(f["kind"], f["people"]) for f in found], [("small", [2, 1]), ("small", [2, 2]), ("solo", [1, 1])])
        self.assertEqual(found[0]["score"], [1, 1])
        self.assertIsNone(found[0]["multi"])                             # 11 s between the two kills of hero 0: the game does not count on
        kills[3] = (109, 0, 7)
        found = fights.fights(track, self.CAMPS)
        self.assertEqual(found[0]["multi"], {"by": 0, "count": 2, "from": 100, "to": 109})
        self.assertEqual([len(f["kills"]) for f in found], [4, 1])       # a multi-kill holds a fight together across the map

    def test_who_took_part_is_who_hit_or_was_hit(self):
        near = {n: (n, 0) for n in range(10)}
        blows = [(98, 1, 5, .3), (99, 2, 5, .3), (99.5, 6, 0, .2), (99.7, 7, 0, .2)]
        fight, = fights.fights(self.track([(100, 0, 5)], near, blows), self.CAMPS)
        self.assertEqual((fight["kind"], fight["people"], fight["who"]), ("team", [3, 3], [0, 1, 2, 5, 6, 7]))        # one kill, but six in it
        fight, = fights.fights(self.track([(100, None, 5)], near, []), self.CAMPS)
        self.assertEqual((fight["main"], fight["people"]), (None, [0, 1]))

    def test_a_clash_counts_also_when_nobody_falls(self):
        near = {n: (n, 0) for n in range(10)}
        duel = [(200 + 3 * k, *((0, 5) if k % 2 else (5, 0)), .3) for k in range(4)]
        found = fights.fights(self.track([(100, 0, 5)], near, duel), self.CAMPS)
        self.assertEqual([(f["kind"], len(f["kills"]), f["score"]) for f in found], [("solo", 1, [1, 0]), ("solo", 0, [0, 0])])
        self.assertTrue(found[1]["start"] < 200 and found[1]["end"] > 209 and len(found[1]["blows"]) == 1)
        self.assertEqual(([h for h, _ in found[1]["low"]], found[0]["low"]), ([0, 5], []))                  # who was left with least, only where nobody fell
        self.assertTrue(all(0 < left < 1 for _, left in found[1]["low"]))
        self.assertEqual(len(fights.fights(self.track([], near, duel[:2]), self.CAMPS)), 0)                              # 0.6 of a health bar: a scuffle
        names = [f"H{n}" for n in range(10)]
        made = film_shots.shots(found[1], names, "clip")
        self.assertGreaterEqual(len(made), 3)
        self.assertFalse({"kill", "above"} & {s["name"] for s in made})
        self.assertFalse(any(s.get("hits") for s in made))               # nobody fell, so nothing is marked as a kill

    def test_shots_keep_to_the_fight(self):
        names = [f"H{n}" for n in range(10)]
        for kills in ([(100, 0, 5)], [(100, 0, 5), (104, 0, 6)], [(100, 0, 5), (101, 1, 6), (108, 0, 7)]):
            rows = [{"at": a, "by": b, "who": w} for a, b, w in kills]
            fight = {"start": 93, "end": rows[-1]["at"] + 3, "kind": "solo" if len(rows) == 1 else "team", "kills": rows}
            made = film_shots.shots(fight, names, "clip")
            self.assertGreaterEqual(len(made), 3)
            for one, after in zip(made, [*made[1:], None]):
                self.assertTrue(93.4 <= one["span"][0] < one["span"][1] <= fight["end"] - .4, one["span"])
                self.assertTrue(after is None or one["span"][1] <= after["span"][0])
                self.assertNotIn("HERO", json.dumps(one["camera"]))
                self.assertEqual([one["camera"][0]["at"], one["camera"][1]["at"]], one["span"])
            self.assertTrue(any(h[0] == rows[-1]["at"] for s in made for h in s.get("hits", ())))
        with self.assertRaises(ValueError):
            film_shots.shots(fight, names, "clip", hero="H9")

    def test_one_against_one_is_seen_from_above_as_long_as_they_fight(self):
        near = {n: (n, 0) for n in range(10)}
        long_ = [(94 + k, *((0, 5) if k % 2 else (5, 0)), .1) for k in range(7)]
        names = [f"H{n}" for n in range(10)]
        told = {"heroes": [{"name": n} for n in names], "folder": "/x", "clips": []}
        seconds = {}
        for word, blows in (("long", long_), ("short", long_[-2:])):
            fight, = fights.fights(self.track([(100, 0, 5)], near, blows), self.CAMPS)
            film = film_shots.film("1", {**told, "fights": [{**fight, "number": 1, "clip": "c"}]}, [1])
            high = [s for s in film["shots"] if s["camera"][0]["pitch"] >= film_shots.HIGH]
            seconds[word] = sum(s["span"][1] - s["span"][0] for s in high)
            self.assertEqual(film["bars"]["when"], [s["span"] for s in high])           # health bars where one looks from above, nowhere else
            self.assertEqual(film["plan"], {"pace": "usual", "variant": 0})
            self.assertGreater(film["shots"][-1]["span"][1] - film["shots"][-1]["span"][0], 2)
            self.assertTrue(all(s["aim"] == [] for s in film["shots"]))
        self.assertGreater(seconds["long"], 5)
        self.assertLess(seconds["short"], 4)
        held = film_shots.film("1", {**told, "clips": [{"name": "c", "start": 95, "end": 102}], "fights": [{**fight, "number": 1, "clip": "c"}]}, [1])
        self.assertTrue(all(95 < s["span"][0] and s["span"][1] < 102 for s in held["shots"]))        # a clip that was exported shorter before


    def test_who_did_what_in_a_fight_is_told(self):
        near = {n: (n, 0) for n in range(10)}
        fight, = fights.fights(self.track([(100, 0, 5)], near, [(97, 0, 5, .4), (98, 5, 0, .2)]), self.CAMPS)
        self.assertEqual([(round(a[0]), a[1], a[3]) for a in fight["acts"] if a[3] is not None], [(97, 0, 5), (98, 5, 0)])
        self.assertEqual(fight["acts"], sorted(fight["acts"], key=lambda a: a[:3]))
        track = self.track([(100, 0, 5)], near, [(97, 0, 5, .4)])
        track.casts[5] += [{"slot": 5, "frame": round(when / fights.TICK), "skill": 80115} for when in (99, 300)]
        spent, = fights.fights(track, self.CAMPS)
        self.assertEqual([(round(when), hero, skill) for when, hero, skill in spent["spells"]], [(99, 5, 80115)])       # not among the acts, which say how fierce it was
        self.assertEqual({a[2] for a in spent["acts"]}, {0})

    def test_a_fight_is_fiercer_with_every_kill_skill_and_blow(self):
        quiet = self.fight(acts=[[99, 0, 0, 5, .1]])
        grows = [quiet, self.fight(acts=[[99, 0, 1, 5, .1]]), self.fight(acts=[[99, 0, 3, 5, .1]]), self.fight(acts=[[99, 0, 3, 5, .5]]), self.fight(), self.fight(kills=((100, 0, 5), (101, 0, 6)))]
        told = [fights.heat(f) for f in grows]
        self.assertEqual(told, sorted(set(told)))
        self.assertEqual(fights.heat({"kills": [{}]}), 2)              # a list of an older version has no acts

    NAMES = [f"H{n}" for n in range(10)]
    ACTS = [[92, 5, 1, 0, .1], [93.5, 0, 1, 5, .2], [95, 0, 2, 5, .15], [96.4, 5, 3, 0, .5], [98.2, 0, 3, 5, .6], [99.9, 0, 1, 5, .3]]

    def fight(self, acts=None, kills=((100, 0, 5),), **more):
        rows = [{"at": a, "by": b, "who": w} for a, b, w in kills]
        return {"start": 85, "end": rows[-1]["at"] + 5, "kind": "solo", "kills": rows, "acts": acts or self.ACTS, **more}

    def test_shots_are_chosen_by_what_happens(self):
        ready = film_shots.recipes()
        first = {n: s["camera"][0] for n, s in ready["shots"].items()}
        for fight in (self.fight(), self.fight(kills=((100, 0, 5), (103, 0, 6)), kind="small", acts=[*self.ACTS, [102, 0, 2, 6, .5]])):
            for pace in film_shots.PACES:
                for variant in range(6):
                    made = film_shots.shots(fight, self.NAMES, "clip", pace=pace, variant=variant)
                    names = [s["name"] for s in made]
                    told = f"{pace} {variant}: {[(s['name'], s['span']) for s in made]}"
                    self.assertEqual(made, film_shots.shots(fight, self.NAMES, "clip", pace=pace, variant=variant), told)         # the same wish, the same film
                    for one, two in zip(made, made[1:]):
                        self.assertNotEqual(one["name"], two["name"], told)
                        a, b = first[one["name"]], first[two["name"]]
                        if min(a["pitch"], b["pitch"]) >= film_shots.HIGH:           # from above twice: nearer or farther
                            self.assertGreaterEqual(max(a["distance"], b["distance"]) / min(a["distance"], b["distance"]), 1.5, told)
                    for shot in made:
                        self.assertGreaterEqual(round(shot["span"][1] - shot["span"][0], 2), film_shots.LEAST, told)
                        self.assertFalse(any(k["at"] - .5 < shot["span"][side] < k["at"] + .6 for k in fight["kills"] for side in (0, 1)), told)      # nobody falls on a cut
                    for kill in fight["kills"]:
                        self.assertTrue(any(s["span"][0] < kill["at"] < s["span"][1] for s in made), told)
                    self.assertLessEqual(names.count(max(names, key=names.count)), 1 + len(names) // 3, told)

    def test_the_pace_and_another_choice_change_the_film(self):
        count = {pace: len(film_shots.shots(self.fight(), self.NAMES, "clip", pace=pace)) for pace in film_shots.PACES}
        self.assertTrue(count["calm"] <= count["usual"] <= count["quick"] and count["calm"] < count["quick"], count)
        self.assertGreater(len({json.dumps(film_shots.shots(self.fight(), self.NAMES, "clip", variant=v)) for v in range(6)}), 2)
        with self.assertRaises(ValueError):
            film_shots.shots(self.fight(), self.NAMES, "clip", pace="mad")

    def test_the_film_jumps_over_the_time_in_which_nothing_happens(self):
        made = film_shots.shots(self.fight([[82, 0, 1, 5, .3], [97, 0, 1, 5, .3], [99, 0, 2, 5, .4]], start=78), self.NAMES, "clip")
        self.assertGreater(made[0]["span"][0], 94)                       # more than nine seconds before the kill: not this kill
        acts = [[100.2, 0, 1, 6, .4], [110, 0, 1, 6, .3], [111, 0, 3, 6, .6]]
        made = film_shots.shots(self.fight([*self.ACTS, *acts], ((100, 0, 5), (112, 0, 6)), kind="small"), self.NAMES, "clip")
        gaps = [b["span"][0] - a["span"][1] for a, b in zip(made, made[1:])]
        self.assertGreater(max(gaps), 4)
        self.assertEqual(sum(g > .01 for g in gaps), 1)


class CameraTests(unittest.TestCase):
    def test_a_smooth_camera_passes_its_points_without_a_halt(self):
        along, course, ats, ys = clock().along, clock().course, [0, 1, 2.5], [0, 10, 14]
        way = []
        for k in range(251):
            points, now = course(ats, k / 100)
            way.append(along(points, ys, now))
        self.assertEqual((way[0], round(way[-1], 6)), (0, 14))
        self.assertAlmostEqual(way[100], 10, 6)
        steps = np.diff(way)
        self.assertGreater(steps.min(), -1e-9)
        self.assertGreater(steps[95:105].min(), .02)
        points, now = course([0, 2], .5)
        self.assertAlmostEqual(along(points, [0, 1], now), clock().ease(.25), 9)          # two points: the soft move as before


if __name__ == "__main__":
    unittest.main()

"""Measures a film with a story against the numbers of a montage rulebook, before hours of rendering and after them.

    python -m aov.scene.film_check film.json              rhythm, hits, cameras, walls (needs the bake)
    python -m aov.scene.film_check film.json film.mp4     the finished film too: length, flashes, loudness, cuts and hits
Prints one line per rule and writes <film>.check.json. The numbers are RULES; a film may set its own in "rules".
"""
import json
from pathlib import Path
import re
import subprocess
import sys

import numpy as np

from aov import paths
from aov.scene.export_match import blender
from aov.scene.film import load, pictures
from aov.scene.film_script import hit_beat

RULES = {"first_cut": 3.5, "peak": [.82, .92], "fight_mean": [1.8, 3.0], "short": 1.0, "shorts_in_a_row": 3, "ramps": 2, "breath": [.3, .8], "beat_off": 2, "flashes": 3, "tremble": 1.5, "alone": .08,
         "clearance": .3, "hidden": .15, "close": .10, "lens": [39, 92]}


def ramps(shot):
    """Does this shot change its speed by more than a quarter of the fastest?"""
    speeds = [s for _, s in shot.get("speed", [])]
    return bool(speeds) and min(speeds) < .75 * max(speeds)


def script(film, rules):
    fps, beat = film["fps"], 60 / film["bpm"]
    long = [pictures(film, s) / fps for s in film["shots"]]
    starts, total = np.concatenate([[0], np.cumsum(long)]), sum(long)
    out = {"N-03": (long[0] <= rules["first_cut"], f"first cut at {long[0]:.2f} s")}
    hits = [(starts[k] + hit_beat(s, film) * beat, s) for k, s in enumerate(film["shots"]) if s.get("hits")]
    last = [(at, s) for at, s in hits if s.get("hush") is not None]
    if last:
        at, shot = last[-1]
        still = at - starts[film["shots"].index(shot)] - shot["hush"] * beat
        out["N-07"] = (rules["peak"][0] <= at / total <= rules["peak"][1], f"peak at {at:.2f} s, {at / total:.1%} of the film")
        out["N-06"] = (rules["breath"][0] <= still <= rules["breath"][1], f"{still:.2f} s of silence before the peak")
    fight = [v for v, s in zip(long, film["shots"]) if s.get("music") in ("fight", "chase", "grow")]
    row, most = 0, 0
    for v in long:
        row = row + 1 if v < rules["short"] else 0
        most = max(most, row)
    mean = float(np.mean(fight)) if fight else 0
    out["N-08"] = (rules["fight_mean"][0] <= mean <= rules["fight_mean"][1] and most <= rules["shorts_in_a_row"], f"fight shots {mean:.2f} s on average, {most} in a row under {rules['short']} s")
    slow = [(starts[k], s["name"]) for k, s in enumerate(film["shots"]) if ramps(s)]
    crowd = max((sum(a <= b < a + 30 for b, _ in slow) for a, _ in slow), default=0)
    out["TR-04"] = (crowd <= rules["ramps"], f"{crowd} changes of speed within 30 s: {', '.join(n for _, n in slow)}")
    off = [abs(hit_beat(s, film) - round(hit_beat(s, film))) * beat * fps for _, s in hits]
    out["TR-15"] = (max(off, default=0) <= rules["beat_off"], f"{len(hits)} hits, at most {max(off, default=0):.2f} pictures off the beat")
    return out


def tremble(rows):
    """How far the picture jumps against the way of the pictures around it, in pixels of a 1920 wide picture: the most in one shot."""
    if len(rows) < 9:
        return 0.0
    ahead, place, right, up = (np.array([r[k] for r in rows]) for k in ("ahead", "place", "right", "up"))
    wide = 960 / np.tan(np.radians(np.array([r["fov"] for r in rows]) / 2))
    far = np.maximum([r["focus"] or 8 for r in rows], 1)
    mean = np.array([-3, 12, 17, 12, -3]) / 35                          # a parabola through five pictures
    off = lambda v: v[2:-2] - np.stack([np.convolve(c, mean, "valid") for c in v.T], 1)
    turn = off(ahead) * wide[2:-2, None] + off(place) * (wide / far)[2:-2, None]
    return float(np.hypot((turn * right[2:-2]).sum(1), (turn * up[2:-2]).sum(1)).max())


def cameras(film, rules):
    base = film["root"].with_suffix(".bake")
    names = [s["name"] for s in film["shots"] if (base / s["name"] / "shot.json").exists()]
    if not names:
        return {}
    file = base / "cameras.json"
    subprocess.run([blender(), "--background", "--factory-startup", "--python-exit-code", "1", "--python", str(paths.REPO / "blender/check_cameras.py"), "--", str(base), str(file), *names],
                   check=True, stdout=subprocess.DEVNULL)
    rows = json.loads(file.read_text())
    lenses = [c["fov"] for n in names for c in json.loads((base / n / "shot.json").read_text())["camera"]]
    out = {"C-01": (rules["lens"][0] <= min(lenses) and max(lenses) <= rules["lens"][1], f"lenses {min(lenses):.0f} to {max(lenses):.0f} degrees")}
    shaky = sorted((tremble(json.loads((base / n / "shot.json").read_text())["camera"]), n) for n in names)[::-1]
    out["steady"] = (shaky[0][0] <= rules["tremble"], "the camera trembles at most " + ", ".join(f"{v:.1f} px ({n})" for v, n in shaky[:3]))
    worst = lambda value: sorted(((value(r), f"{n} picture {k}") for n in names for k, r in enumerate(rows[n])), key=lambda v: v[0])
    near, close = worst(lambda r: r["clearance"])[0], worst(lambda r: r["close"])[-1]
    out["AC-OCC-01"] = (near[0] >= rules["clearance"], f"lens at least {near[0]:.2f} m from the map ({near[1]})")
    hidden = {}
    for n in names:
        for hero in {h for r in rows[n] for h in r["hidden"]}:
            share = [r["hidden"][hero] for r in rows[n] if hero in r["hidden"]]
            bad = sum(v > rules["hidden"] for v in share)
            if bad:
                hidden[f"{n} {hero}"] = f"{bad} of {len(share)} pictures"
    out["AC-OCC-02"] = (not hidden, "every named hero in sight" if not hidden else f"behind the map: {hidden}")
    missed = []
    for shot in film["shots"]:
        n = shot["name"]
        if n not in names:
            continue
        clock = json.loads((base / n / "times.json").read_text())
        times, seen = np.array(clock["times"]) + clock["window_start"], json.loads((base / n / "seen-0of1.json").read_text())
        for at, hero in shot.get("hits", ()):
            k = int(np.argmin(np.abs(times - at)))
            x, y, _ = seen[str(k)].get(hero, (.5, .5, 0))      # eyes of the one who falls: nobody to see
            own = any(r.get("eyes") == hero for r in shot["camera"])
            if not own and (not (.04 <= x <= .96 and .04 <= y <= .96) or rows[n][k]["hidden"].get(hero, 0) > .5):
                missed.append(f"{n} {hero} at {x:.2f}, {y:.2f}")
    out["N-04"] = (not missed, "everybody who falls is in the picture" if not missed else f"falls unseen: {missed}")
    out["AC-OCC-03"] = (close[0] <= rules["close"], f"at most {close[0]:.0%} of a picture is map closer than 2 m ({close[1]})")
    return out


def finished(film, movie, rules):
    ask = lambda *words: subprocess.run(words, capture_output=True, text=True)
    info = json.loads(ask("ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(movie)).stdout)
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    want = sum(pictures(film, s) for s in film["shots"]) / film["fps"]
    out = {"length": (abs(float(video["duration"]) - want) < .05, f"{float(video['duration']):.2f} s, wanted {want:.2f}")}
    out["CD-02"] = (video.get("color_space") == "bt709", f"{video['width']}x{video['height']} {video['pix_fmt']}, colours marked {video.get('color_space')}/{video.get('color_transfer')}/{video.get('color_primaries')}")
    size = 64, 27
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(movie), "-vf", f"scale={size[0]}:{size[1]}:flags=area", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    seen = np.frombuffer(raw, np.uint8).reshape(-1, size[1], size[0], 3)
    share, where = alone(seen)
    out["whole"] = (share <= rules["alone"], f"no picture stands alone: at most {share:.0%} of one is unlike both of its neighbours (at {where / film['fps']:.2f} s)" if share <= rules["alone"]
                    else f"picture {where} (at {where / film['fps']:.2f} s) is broken: {share:.0%} of it is unlike both of its neighbours")
    light = (seen / 255.0) ** 2.2 @ [.2126, .7152, .0722]
    most, where = flashes(light, film["fps"])
    out["N-11"] = (most <= rules["flashes"], f"at most {most} flashes within a second (at {where:.1f} s)")
    text = ask("ffmpeg", "-hide_banner", "-i", str(movie), "-af", "ebur128=peak=true", "-f", "null", "-").stderr
    loud, peak = float(re.findall(r"I:\s+(-?[\d.]+) LUFS", text)[-1]), float(re.findall(r"Peak:\s+(-?[\d.]+) dBFS", text)[-1])
    out["loudness"] = (peak <= -1, f"{loud:.1f} LUFS, highest peak {peak:.1f} dBFS")
    return out


def alone(seen):
    """(share, number) of the picture (n, h, w, 3) that is most unlike both neighbours while those agree: something at the lens, not a flash of the match."""
    far = lambda a, b: np.abs(a.astype(np.int16) - b).max(axis=-1)
    odd = np.minimum(far(seen[1:-1], seen[:-2]), far(seen[1:-1], seen[2:])) - far(seen[:-2], seen[2:])
    share = (odd > 25).mean(axis=(1, 2))
    return float(share.max()), int(share.argmax()) + 1


def flashes(light, fps):
    """Pairs of opposing changes of at least .1 where the darker side is under .8, over a quarter of the picture (WCAG 2.3.1)."""
    marks = []
    turn = np.zeros(light.shape[1:], int)
    base = light[0].copy()
    for n in range(1, len(light)):
        now = light[n]
        up, down = (now - base >= .1) & (base < .8), (base - now >= .1) & (now < .8)
        for sign, moved in ((1, up & (turn != 1)), (-1, down & (turn != -1))):
            if moved.mean() >= .25:
                marks.append(n)
            turn[moved] = sign
        base = np.where(up | down, now, np.where(turn == 1, np.maximum(base, now), np.where(turn == -1, np.minimum(base, now), base)))
    best = max(((sum(a <= b < a + fps for b in marks) // 2, a / fps) for a in marks), default=(0, 0))
    return best


def main():
    film = load(sys.argv[1])
    rules = {**RULES, **film.get("rules", {})}
    found = {**script(film, rules), **cameras(film, rules)}
    if len(sys.argv) > 2:
        found |= finished(film, sys.argv[2], rules)
    for name, (good, text) in found.items():
        print(f"{'ok ' if good else '!! '} {name:10s} {text}")
    film["root"].with_suffix(".check.json").write_text(json.dumps({k: {"ok": bool(g), "found": t} for k, (g, t) in found.items()}, indent=1))


if __name__ == "__main__":
    main()

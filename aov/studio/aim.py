"""Finds a place for a camera from which nothing hides its heroes, as near as it can to the angle that was asked for.

    python -m aov.studio.aim film.json                     the shots nobody has touched yet: those with "aim": [], as film_shots.py writes them
    python -m aov.studio.aim film.json 1-hero 5-kill       these, whatever was done to them
        [--json]                                           what was found, for programs

It walks round the heroes, higher and nearer or farther, and takes the first place where grass, stones and other heroes leave them free, both stay in the
picture and no rock pushes the camera nearer. When there is none it takes the best one and says what is left. "aim" then holds the camera that was
chosen, so that "back to the suggestion" knows it. It needs the 3D scene of the fight; no window and no 3D program.
"""
import argparse
import copy
import json
import math
from pathlib import Path

import numpy as np

from aov.studio.stage import LIMITS, VALUES, Stage

STEEP = 38                                # degrees from above: from here on it is a view from above, which may turn as it likes
MOST = 170                                # places that are looked at before the best one has to do
APART = 25                                # metres between two heroes that no picture holds in which one still knows them
SHARES = (0, .25, .5, .75, 1)
HEAD = .16                                # of the picture stays free over a hero seen from above: the health bar is there
BIG = 2.7                                 # metres from which on a body needs more room than the angle gives
LOW, OTHER = 33, .8                       # the highest a low camera may climb
FINE = .12                                # of a hero may be hidden, on the whole, without another place being looked for


def tries(high, many=False):
    """[(what it costs, degrees round, degrees up, times as far)], the least change first. many: more than one hero has to be in the picture."""
    out = []
    for round_ in (0, 12, -12, 25, -25, 40, -40, 60, -60, 85, -85, 115, -115, 150, -150, 180):
        for up in (0, 5, 11, 18, 26) if not high else (0, 6, -8, 12):
            for far in (1, .85, 1.18, 1.4, 1.7, 2.1) if high else ((1, 1.2, 1.45, 1.8, 2.2) if many else (1, .88, 1.15, 1.35, 1.6, 2)):
                # low: the side of the hero is what the angle is about; high: turning costs little, losing the bird's eye does
                cost = abs(round_) / (500 if high else 190) + abs(up) / (45 if high else 70) + abs(math.log(far)) * (.3 if high or many else .5)
                out.append((round(cost, 4), round_, up, far))
    return sorted(out)


def moved(rows, round_, up, far):
    out = copy.deepcopy(rows)
    for row in out:
        fit = lambda key, value: round(min(max(value, LIMITS[key][0]), LIMITS[key][1]), 1)
        yaw = row.get("yaw", VALUES["yaw"]) + round_
        row.update(yaw=round(yaw - 360 * round(yaw / 360) if abs(yaw) > 180 else yaw, 1), pitch=fit("pitch", row.get("pitch", VALUES["pitch"]) + up), distance=fit("distance", row.get("distance", VALUES["distance"]) * far))
    if len(out) > 1:                                      # the way from row to row goes on over the turn at 180 degrees
        for a, b, x, y in zip(out, out[1:], rows, rows[1:]):
            b["yaw"] = round(a["yaw"] + y.get("yaw", 0) - x.get("yaw", 0), 1)
    return out


def faults(stage, rows, span, aspect, enough=math.inf):
    """(how bad it is, {"near", "out", "hid", "front"}: 0 is a view without a fault). It stops counting above enough."""
    found, whole = {"near": 0.0, "out": 0.0, "hid": 0.0, "front": 0.0}, 0.0
    names, moments = [n for n in rows[0]["on"] if isinstance(n, str)], []
    head = HEAD if min(r.get("pitch", VALUES["pitch"]) for r in rows) >= STEEP else .1
    for share in SHARES:                                 # who leaves the picture costs nothing to know, so it is asked first
        time = span[0] + (span[1] - span[0]) * share
        pose = stage.pose(rows, time)
        moments.append((time, pose))
        for name in names:
            x, y, far = stage.seen(pose, stage.place(name, time) + (0, 1, 0), aspect)
            edge = 1 if x is None else max(0.0, .07 - x, x - .93, head - y, y - .9)
            if edge < 1 and (tall := stage.size(name, time)[0]) > BIG:       # who rides a dragon keeps the head on
                edge = max(edge, .02 - (stage.seen(pose, stage.place(name, time) + (0, tall, 0), aspect)[1] or 0))
            if edge:
                found["out"] = max(found["out"], min(1.0, .25 + edge * 4))
    whole_ = found["out"] * 2
    for time, pose in moments if whole_ <= enough else ():
        for name in names:
            hid, front = stage.hidden(pose, name, time), stage.fronted(pose, name, time)
            found["hid"], found["front"] = max(found["hid"], hid), max(found["front"], front)
            whole += (hid + front) / len(names) / len(SHARES)
        free = stage.free(pose["target"], pose["place"])
        if free < .9:
            found["near"] = max(found["near"], 1 - free)
        whole_ = 2 * whole + found["out"] * 2 + found["near"] * 1.5 + max(0, max(found["hid"], found["front"]) - .34) * 1.5
        if whole_ > enough:
            break
    if whole_ > enough:
        return whole_, found
    if whole <= FINE and not found["out"] and not found["near"] and max(found["hid"], found["front"]) <= .34:
        return 0.0, found
    return whole_, found


def aimed(stage, rows, span, aspect, name=None):
    """(rows, faults that are left): the camera of a shot, moved until its heroes are free. name: of the angle that was asked for; another one costs OTHER more."""
    bad, found = faults(stage, rows, span, aspect)
    best = bad, rows, found
    if not bad:
        return rows, found
    high, looked = min(r.get("pitch", VALUES["pitch"]) for r in rows) >= STEEP, 0
    for cost, *move in tries(high, len(rows[0]["on"]) > 1):
        if cost >= best[0]:
            break                                        # what follows costs more than the best one has faults
        if not cost:
            continue
        turned = moved(rows, *move)
        if not high and max(r["pitch"] for r in turned) > LOW:
            continue                                     # that would be another kind of picture
        if name and angle_of(turned, stage) != name:
            cost += OTHER
            if cost >= best[0]:
                continue
        looked += 1
        if looked > MOST:
            break                                        # there is grass everywhere
        bad, found = faults(stage, turned, span, aspect, best[0] - cost)
        if bad + cost < best[0]:
            best = bad + cost, turned, found
    return best[1], best[2]


def aim(film, names=(), stage_of=None):
    """Changes the shots of a film; [{"name", "moved", "left": {...}}]. stage_of: shot -> Stage or None."""
    stages, size, out = {}, film.get("size", [1920, 1080]), []

    def opened(shot):
        glb = Path(film["folder"]).expanduser() / f"{shot['clip']}.glb"
        if glb not in stages:
            stages[glb] = Stage(glb) if glb.exists() else None
        return stages[glb]
    for shot in film.get("shots", ()):
        rows = shot.get("camera")
        if (shot["name"] not in names if names else shot.get("aim") != []) or "clip" not in shot or not rows or any("eyes" in r or r.get("cut") for r in rows):
            continue
        stage = (stage_of or opened)(shot)
        if not stage or any(isinstance(n, str) and n not in stage.ways for n in [*rows[0]["on"], *([rows[0]["toward"]] if rows[0].get("toward") else [])]):
            continue
        was, aspect = rows, size[0] / size[1]
        if not names and (one := alone(stage, shot)):
            rows = one
        found, left = aimed(stage, rows, shot["span"], aspect)
        shot["camera"] = found
        if not names and any(v > bad(k) for k, v in left.items()):
            left = freed(film, shot, stage, aspect, left)
        out.append({"name": shot["name"], "moved": shot["camera"] != was, "left": {k: round(v, 2) for k, v in left.items() if v > bad(k)}})
        shot["aim"] = copy.deepcopy(shot["camera"])
    return [*out, *varied(film, {r["name"] for r in out}, stage_of or opened)] if not names else out


def bad(kind):
    """From where on a fault is worth a word."""
    return .34 if kind in ("hid", "front") else 0


def alone(stage, shot):
    """The rows of a shot of two who stand too far apart for one picture, on one of them; None when they fit. Who falls in it is not left out, else the first one stays."""
    rows, (a, b) = shot["camera"], shot["span"]
    two = [n for n in rows[0]["on"] if isinstance(n, str)]
    two += [rows[0]["toward"]] if len(two) == 1 and rows[0].get("toward") and "versus" in shot["name"] else []
    if len(two) < 2 or max(float(np.linalg.norm((stage.place(two[0], t) - stage.place(two[1], t))[[0, 2]])) for t in np.linspace(a, b, 7)) <= APART:
        return None
    hit = next((h[1] for h in shot.get("hits", ()) if h[1] in two), None)
    out = copy.deepcopy(rows)
    for row in out:
        row["on"] = [hit or two[0]]
        if row.get("toward") == row["on"][0]:
            del row["toward"]
        row["distance"] = min(row.get("distance", VALUES["distance"]), 14 if row.get("pitch", VALUES["pitch"]) >= STEEP else 8)
    return out


def freed(film, shot, stage, aspect, left):
    """Another ready-made angle for a shot in which no place frees its heroes, when one does better; what is left then."""
    from aov.studio import camera
    shots, score = film["shots"], faults(stage, shot["camera"], shot["span"], aspect)[0]
    new = camera.vary(shots, shot["name"], lambda s: stage, aspect, names=("versus", "top", "wide", "orbit") if shot.get("hits") else camera.OTHERS)[camera.place(shots, shot["name"])]
    then, found = faults(stage, new["camera"], shot["span"], aspect)
    if then > score - .3:
        return left
    shot.update(camera=new["camera"], unreal=new["unreal"])
    barred(film, shot)
    return found


def barred(film, shot):
    """Health bars belong to what is seen from above."""
    bars = film.get("bars", {}).get("when") if isinstance(film.get("bars"), dict) else None
    if isinstance(bars, list):
        high = min(r.get("pitch", VALUES["pitch"]) for r in shot["camera"]) >= STEEP
        film["bars"]["when"] = sorted([b for b in bars if b != shot["span"]] + ([shot["span"]] if high else []))


def varied(film, names, stage_of):
    """Of the shots that were just given a place, those that came to look like the one before them get another angle. The same rows as aim()."""
    from aov.studio import camera
    out, size = [], film.get("size", [1920, 1080])
    for before, name in zip([s["name"] for s in film["shots"]], [s["name"] for s in film["shots"]][1:]):
        shots = film["shots"]
        n = camera.place(shots, name)
        if name in names and camera.alike(shots[n - 1], shots[n], stage_of):
            shots = camera.vary(shots, name, stage_of, size[0] / size[1])
            shots[n]["aim"] = copy.deepcopy(shots[n]["camera"])
            film["shots"] = shots
            barred(film, shots[n])
            out.append({"name": name, "moved": True, "left": {}, "angle": angle_of(shots[n]["camera"], stage_of(shots[n]))})
    return out


def angle_of(rows, stage=None):
    """What a camera should be called, by where it really stands: the name of an angle in film_recipes.json."""
    value = lambda row, key: float(row.get(key, VALUES[key]))
    pitches, turned = [value(r, "pitch") for r in rows], abs(value(rows[-1], "yaw") - value(rows[0], "yaw"))
    if pitches[0] - pitches[-1] > 24:
        return "dive"
    if np.mean(pitches) >= 57:
        return "top"
    if np.mean(pitches) >= 36:
        return "wide" if np.mean([value(r, "distance") for r in rows]) > 14 else "top"
    if turned >= 45:
        return "orbit"
    if len(rows[0]["on"]) > 1:
        return "versus"
    name = next((n for n in rows[0]["on"] if isinstance(n, str)), None)
    yaw = np.mean([value(r, "yaw") for r in rows])
    if stage and name in stage.looks:
        yaw += stage.turn(rows) - stage.back(name, rows[0]["at"], rows[-1]["at"])
    elif not rows[0].get("facing") and not rows[0].get("toward"):
        return "side"
    side = abs((yaw + 180) % 360 - 180)
    if side > 100 and np.mean([value(r, "distance") for r in rows]) < 4.6:
        return "close"
    return "shoulder" if side < 50 else "face" if side > 130 else "side"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("film", type=Path)
    parser.add_argument("shots", nargs="*")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    from aov.scene.film_edit import save
    film = json.loads(args.film.read_text(encoding="utf-8"))
    if wrong := set(args.shots) - {s["name"] for s in film.get("shots", ())}:
        parser.exit(1, f"{parser.prog}: no shot {', '.join(sorted(wrong))}\n")
    found = aim(film, args.shots)
    if found:
        now = json.loads(args.film.read_text(encoding="utf-8"))          # only the cameras: the rest may have changed meanwhile
        new = {s["name"]: s for s in film["shots"] if s["name"] in {f["name"] for f in found}}
        for shot in now["shots"]:
            if shot["name"] in new:
                shot.update({k: new[shot["name"]][k] for k in ("camera", "aim", "unreal") if k in new[shot["name"]]})
        if any("angle" in f for f in found) and film.get("bars"):
            now["bars"] = film["bars"]
        save(args.film, now)
    if args.json:
        return print(json.dumps(found, ensure_ascii=False))
    says = {"near": "a rock is in its way", "out": "somebody leaves the picture", "hid": "grass or stones hide a part", "front": "another hero stands in front"}
    for row in found:
        print(f"{row['name']:14s} " + ("moved" if row["moved"] else "stays") + "".join(f"; {says[k]} ({v:.2f})" for k, v in row["left"].items()))


if __name__ == "__main__":
    main()

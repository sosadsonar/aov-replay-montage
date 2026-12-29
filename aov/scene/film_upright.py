"""The upright version of a film: the same shots, with cameras placed for a tall picture.

    python -m aov.scene.film_upright film.json [--size 1080 1920]        writes <film>-9x16 beside it, a film file like any other

Cutting the middle out of a wide picture leaves a third of it. This turns the cameras instead:
  two heroes from above    the camera looks along the line the two keep to during the shot, so they stand above each other
  two heroes from low      the camera goes behind one of them; a view from the side has no room
  the lens                 narrower across, because "fov" is measured across the picture; a hero gets wider in the picture, not smaller
The cameras are written out, so each can be changed by hand. "upright": [rows] in a shot of the wide film replaces its camera and is taken as it is.
"""
import argparse
import json
import math
from pathlib import Path
import shutil

HIGH = 30                                 # degrees of pitch from which on a view counts as one from above
NARROW = .62                              # tangent of half the lens, against the wide film
SIDE = 32                                 # degrees: how far a low camera may stand beside the line between the two


def turn(degrees):
    return (degrees + 180) % 360 - 180


def line_yaw(first, second, near):
    """The yaw that looks along the line between two paths ([n, 2], metres of the map); of the two ways the one closer to near."""
    import numpy as np
    d = np.asarray(second, float) - np.asarray(first, float)
    d = d[np.hypot(*d.T) > .3]                           # on top of each other they have no line
    if not len(d):
        return near
    x, y = np.linalg.eigh(d.T @ d)[1][:, -1]             # opposite directions count as the same line
    yaw = math.degrees(math.atan2(x, -y))
    return min((yaw, yaw + 180), key=lambda v: abs(turn(v - near)))


def lens(fov):
    return round(math.degrees(2 * math.atan(math.tan(math.radians(fov) / 2) * NARROW)), 2)


def upright(shot, path_of, before=None):
    """The camera of a shot for a tall picture. path_of(hero, start, end): [n, 2] metres. before: the yaw the last view from above ended with,
    so that the next one does not look from the other side."""
    if shot.get("upright"):
        return shot["upright"]
    rows, out = shot["camera"], []
    a, b = shot["span"]
    for row in rows:
        new = {**row, "fov": lens(row.get("fov", 75 if row.get("eyes") else 30))}
        both = [n for n in dict.fromkeys((*row.get("on", ()), row.get("toward"))) if isinstance(n, str)]
        if not row.get("eyes") and len(both) > 1 and row.get("pitch", 55) >= HIGH:
            first, second = path_of(both[0], a, b), path_of(both[1], a, b)
            yaw = row.get("yaw", 0)
            if row.get("toward"):
                x, y = (path_of(row["toward"], a, b) - path_of(row["on"][0], a, b)).mean(0)
                yaw += math.degrees(math.atan2(-x, y))
            base = out[0]["yaw"] if out and "yaw" in out[0] and not {"toward", "facing"} & set(out[0]) else None
            start = rows[0].get("yaw", 0)
            new.pop("toward", None)
            new["yaw"] = round(turn(line_yaw(first, second, yaw if before is None else before) if base is None else base + (row.get("yaw", 0) - start) / 2), 1)      # it keeps drifting, by half
        elif row.get("toward") and not row.get("eyes"):
            yaw = turn(row.get("yaw", 0))
            back = 0 if abs(yaw) <= 90 else 180
            off = turn(yaw - back)
            new["yaw"] = round(back + max(-SIDE, min(SIDE, off)), 1)
        out.append(new)
    return out


def film_of(wide, size, path_of):
    shots, before = [], None
    for s in wide["shots"]:
        one = {k: v for k, v in s.items() if k != "upright"}
        if s.get("camera"):
            one["camera"] = upright(s, path_of, before)
            last = one["camera"][-1]
            if not last.get("eyes") and last.get("pitch", 55) >= HIGH and not {"toward", "facing"} & set(last):
                before = last.get("yaw", 0)
        shots.append(one)
    return {**wide, "size": list(size), "shots": shots}


def carry(wide, tall):
    """The map and the materials that Unreal already knows, for the new film: bringing them in again takes minutes."""
    for ending, inside in ((".bake", "stock"), (".unreal", ".")):
        old, new = wide.with_suffix(ending) / inside, tall.with_suffix(ending) / inside
        if old.exists() and not new.exists():
            shutil.copytree(old, new, ignore=shutil.ignore_patterns("Shots", "*.log", "job.json", "report.json", "Autosaves", "Logs", "shots") if inside == "." else None)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("film", type=Path)
    parser.add_argument("--size", type=int, nargs=2, default=(1080, 1920))
    args = parser.parse_args()
    if args.size[0] >= args.size[1]:
        raise SystemExit("an upright picture is higher than wide")
    import numpy as np
    from aov.replay.replay_motion import TICK
    from aov.scene.film_script import expand
    from aov.scene.health_bars import hero_names
    from aov.scene.match_sound import open_match
    film = expand(json.loads(args.film.read_text(encoding="utf-8")))
    track, roster = open_match(film["match"])
    names = hero_names(roster)

    def path_of(hero, a, b):
        rows = track.position[max(int(a / TICK), 0):int(b / TICK) + 2, names.index(hero)]
        return np.stack([rows[:, 0], -rows[:, 1]], -1)
    out = film_of(film, args.size, path_of)
    for shot in out["shots"]:
        for key in ("use", "set"):                       # the cameras are written out: the ready-made ones must not come back
            shot.pop(key, None)
    target = args.film.with_name(f"{args.film.stem}-9x16{args.film.suffix}" if tuple(args.size) == (1080, 1920) else f"{args.film.stem}-{args.size[0]}x{args.size[1]}{args.film.suffix}")
    target.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    carry(args.film.resolve(), target.resolve())
    print(target)


if __name__ == "__main__":
    main()

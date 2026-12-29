"""Health bars as in the game: a transparent layer over a film's pictures, off unless the film asks for it.

    "bars": true                                                    in film.json, or in one shot (the shot wins)
    "bars": {"when": [[367.0, 371.5]], "who": "all", "level": true}       only then (match seconds), only for them
    python -m aov.scene.health_bars film.json folder [shots]        a .mov with transparency for every shot, for Premiere or After Effects

"who": "all", "ours" (the side of the film's hero), "theirs", or a list of names. No new render is needed: places come from people.json of the
baked shot (every hero) or, in older ones, from seen-*.json (only heroes the camera speaks of); health and level from the match itself.
Bars come and go within FADE seconds, vanish with the dead, with bodies that are hidden and behind the camera.
"""
from concurrent.futures import ProcessPoolExecutor
import functools
import json
import math
from pathlib import Path
import subprocess
import sys

import numpy as np

from aov.core import machine

LONG, THICK = .078, .0092                 # of the longer side of the picture
LIFT = 1.6                                # metres from the middle of a hero up to the bar
FADE = .2                                 # seconds
TOP = .06                                 # of the height: a bar stays this far from the upper edge as long as its hero is in the picture
CATCH_UP = .54                            # share of the bar per second at which the white part follows lost health
OURS, THEIRS = (70, 205, 90), (225, 60, 50)    # the hero of the film has the colour of the side, as on the screen of a phone
S = 4                                     # drawn larger, then made small: smooth edges


def wish(film, shot):
    """What the film says about bars in this shot: None, or {"when", "who", "level"}."""
    say = shot.get("bars", film.get("bars"))
    if not say:
        return None
    return {"when": None, "who": "all", "level": True, **(say if isinstance(say, dict) else {})}


def by_cut(say, span):
    """Bars that are on for a whole shot are on in its handles too, those of the shot beside it are not: they change at the cut and do not fade over it."""
    if not say or say["when"] is None or not span:
        return say
    shared = sum(max(0, min(b, span[1]) - max(a, span[0])) for a, b in say["when"])
    return None if shared < .05 else {**say, "when": None} if shared > span[1] - span[0] - .05 else say


def hero_names(roster):
    from aov import paths
    known = json.loads(paths.SKIN_CATALOG.read_bytes())["heroes"]
    return [known.get(str(p["heroId"]), {}).get("name") or f"Hero {p['heroId']}" for p in roster]


def own_hero(film):
    """The hero the film is about."""
    if film.get("cast", {}).get("hero"):
        return film["cast"]["hero"]
    return next((n for s in film["shots"] for r in s.get("camera", ()) for n in (r.get("eyes"), *r.get("on", ())) if isinstance(n, str)), None)


def crowd(folder):
    """([{name: [x, y, unit, ...]}] per picture, {name: [hidden per picture]}) of a rendered or baked shot."""
    file = Path(folder) / "people.json"
    if file.exists():
        found = json.loads(file.read_text())
        return found["rows"], found["hidden"]
    seen = {}
    for file in Path(folder).glob("seen-*.json"):
        seen.update(json.loads(file.read_text()))
    return [seen.get(str(n), {}) for n in range(max(map(int, seen), default=-1) + 1)], {}


def soften(values, reach):
    """A running mean, so that nothing switches from one picture to the next."""
    if reach < 1 or len(values) < 2:
        return np.asarray(values, float)
    padded = np.pad(np.asarray(values, float), reach, mode="edge")
    return np.convolve(padded, np.full(2 * reach + 1, 1 / (2 * reach + 1)), "valid")


def rows(people, hidden, times, track, roster, say, hero, fps=30):
    """[[{"name", "x", "y", "unit", "now", "late", "top", "level", "color", "alpha", "up"}]] for every picture. times: match seconds."""
    from aov.replay.replay_motion import TICK
    names, count = hero_names(roster), min(len(people), len(times))
    ours = roster[names.index(hero)]["bCamp"] if hero in names else 1
    who, out, reach = say["who"], [[] for _ in range(count)], max(1, round(FADE * fps / 2))
    for i, name in enumerate(names):
        mine = roster[i]["bCamp"] == ours
        if not (who == "all" or who == "ours" and mine or who == "theirs" and not mine or name in who and isinstance(who, list)):
            continue
        at = np.asarray(times[:count]) / TICK
        top = np.maximum(track.max_hp[np.clip(at.astype(int), 0, track.last), i], 1)
        now = np.clip(np.interp(at, np.arange(track.last + 1), track.hp[:, i]) / top, 0, 1)
        late, on = now.copy(), np.zeros(count)
        for n in range(1, count):
            late[n] = max(now[n], late[n - 1] - CATCH_UP / fps)
        for n in range(count):
            spot = people[n].get(name)
            on[n] = bool(spot and spot[0] is not None and late[n] > 0 and not (name in hidden and hidden[name][n])
                         and (say["when"] is None or any(a <= times[n] <= b for a, b in say["when"])))
        alpha = soften(on, reach)
        for n in range(count):
            spot = people[n].get(name)
            if alpha[n] < .01 or not spot or spot[0] is None or not (-.1 < spot[0] < 1.1 and -.1 < spot[1] < 1.3):
                continue
            out[n].append({"name": name, "x": spot[0], "y": spot[1], "unit": spot[2], "now": float(now[n]), "late": float(late[n]), "top": float(top[n]),
                           "level": int(track.level[min(int(at[n]), track.last), i]) if say["level"] else None,
                           "color": OURS if mine else THEIRS, "alpha": float(alpha[n]), "up": 0.0})
    return out


def part_ways(lines, size, fps=30):
    """Bars that would cover each other: the higher one goes up, softly over time."""
    w, h = size
    long, need = LONG * max(w, h) / w, 3.0 * THICK * max(w, h) / h
    lifts = {}
    for n, line in enumerate(lines):
        spots = sorted(((r["y"] - LIFT * r["unit"] * w / h, r) for r in line), key=lambda s: -s[0])
        placed = []
        for y, r in spots:                               # from the lowest up
            for other_y, other in placed:
                near = max(0.0, 1 - abs(r["x"] - other["x"]) / (long * 1.1))
                close = min(1.0, near * 3)
                y = min(y, y + ((other_y - need) - y) * close) if y > other_y - need else y
            y = max(y, TOP + min(0.0, r["y"]))
            placed.append((y, r))
            lifts.setdefault(r["name"], np.zeros(len(lines)))[n] = r["y"] - LIFT * r["unit"] * w / h - y
    lifts = {name: soften(v, max(1, round(.12 * fps))) for name, v in lifts.items()}
    for n, line in enumerate(lines):
        for r in line:
            r["up"] = float(lifts[r["name"]][n])
    return lines


@functools.lru_cache(maxsize=64)
def number(text, tall):
    """The level, as a mask."""
    from PIL import Image, ImageDraw, ImageFont
    side = tall * 2
    im = Image.new("L", (side * 2, side))
    ImageDraw.Draw(im).text((side, side / 2), text, font=ImageFont.truetype(machine.font("bold"), tall), fill=255, anchor="mm")
    return np.asarray(im, np.float32) / 255


def draw(layer, row, kick=0.0):
    """One bar onto layer, [h, w, 4] in 0..1: color (blue, green, red) times cover, and cover. kick: the push of the lens at a hit, film.py."""
    import cv2
    h, w = layer.shape[:2]
    long, thick = LONG * max(w, h), THICK * max(w, h)
    zoom = 1 + .055 * kick
    cx = (.5 + (row["x"] - .5) * zoom) * w
    cy = (.5 + (row["y"] - .5) * zoom) * h - LIFT * row["unit"] * w * zoom - row["up"] * h
    half_w, half_h = math.ceil(long * .5 + thick * 3), math.ceil(thick * 2.2)
    x0, y0 = math.floor(cx) - half_w, math.floor(cy) - half_h
    bw, bh = 2 * half_w + 1, 2 * half_h + 1
    if x0 >= w or y0 >= h or x0 + bw <= 0 or y0 + bh <= 0:
        return
    big = np.zeros((bh * S, bw * S, 4), np.float32)
    left, right = (cx - long / 2 - x0) * S, (cx + long / 2 - x0) * S
    upper, lower = (cy - thick / 2 - y0) * S, (cy + thick / 2 - y0) * S
    xs, ys = np.arange(bw * S) + .5, np.arange(bh * S) + .5
    span = lambda s: left + (right - left) * s
    inside = lambda v, a, b: np.clip(np.minimum(v - a, b - v) + .5, 0, 1)
    slab = lambda a, b, grow=0.0: inside(ys, upper - grow, lower + grow)[:, None] * inside(xs, a - grow, b + grow)[None]

    def lay(color, cover):
        cover = cover[..., None]
        big[..., :3] = big[..., :3] * (1 - cover) + np.asarray(color, np.float32) / 255 * cover
        big[..., 3:] = big[..., 3:] * (1 - cover) + cover
    turn = lambda rgb: rgb[::-1]
    lay(turn((8, 10, 12)), slab(left, right, 1.6 * S) * .95)
    lay(turn((235, 235, 235)), slab(left, span(row["late"])))
    shade = np.interp(ys, (upper, lower), (1.22, .72))[:, None, None]
    lay(np.clip(np.array(turn(row["color"]), np.float32) * shade, 0, 255), slab(left, span(row["now"])))
    step, k = 1000 / row["top"], 1
    while k * step < row["now"] and k < 60:              # one line per 1000 health, every fifth over the full height
        x = span(k * step)
        lay((14, 12, 10), inside(ys, upper, lower if k % 5 == 0 else (upper + lower) / 2)[:, None] * inside(xs, x - S * .5, x + S * .5)[None] * .8)
        k += 1
    if row["level"] is not None:
        mx, my, round_ = left - thick * S * 1.05, (upper + lower) / 2, thick * S * .95
        lay((18, 14, 12), np.clip(round_ - np.hypot(xs[None] - mx, ys[:, None] - my) + .5, 0, 1))
        mask = number(str(row["level"]), max(8, round(thick * S * 1.15)))
        a, b = round(my - mask.shape[0] / 2), round(mx - mask.shape[1] / 2)
        full = np.zeros(big.shape[:2], np.float32)
        y1, x1, y2, x2 = max(a, 0), max(b, 0), min(a + mask.shape[0], full.shape[0]), min(b + mask.shape[1], full.shape[1])
        full[y1:y2, x1:x2] = mask[y1 - a:y2 - a, x1 - b:x2 - b]
        lay((180, 225, 240), full)
    small = cv2.resize(big, (bw, bh), interpolation=cv2.INTER_AREA) * row["alpha"]
    a, b, c, d = max(y0, 0), max(x0, 0), min(y0 + bh, h), min(x0 + bw, w)
    small = small[a - y0:c - y0, b - x0:d - x0]
    layer[a:c, b:d] = layer[a:c, b:d] * (1 - small[..., 3:]) + small


def paint(line, size, kick=0.0):
    """The layer of one picture: [h, w, 4], color times cover (blue, green, red) and cover."""
    layer = np.zeros((size[1], size[0], 4), np.float32)
    for row in sorted(line, key=lambda r: r["unit"]):    # the nearest on top
        draw(layer, row, kick)
    return layer


def over(picture, layer, share=1.0):
    """The layer on a picture in 0..1. share: how much of it is there."""
    return picture * (1 - layer[..., 3:] * share) + layer[..., :3] * share


def at_change(film, shot, n, count):
    """0..1: how much of the bars is there in picture n of count. Where a shot comes out of light or black, or goes into it, they go with the picture."""
    long, share = film.get("change", .27) * film["fps"], 1.0
    for kind, age in ((shot.get("in"), n / long), (shot.get("out"), (count - 1 - n) / long)):
        if kind and age < 1:
            share = min(share, max(0.0, age * 2 - 1))    # white is thickest in the first half
    return share


def of_shot(film, shot, folder=None, times=None, match=None):
    """The rows of every picture of a shot, or None when it has no bars. folder: where people.json is."""
    say = by_cut(wish(film, shot), shot.get("span"))
    if not say or "clip" not in shot:
        return None
    from aov.scene.match_sound import open_match
    folder = Path(folder or film["root"] / shot["name"])
    if times is None:
        kept = json.loads((folder / "times.json").read_text())
        times = [kept["window_start"] + t for t in kept["times"]]
    track, roster = match or open_match(film["match"])
    fps = shot.get("fps", film["fps"])
    people, hidden = crowd(folder)
    return part_ways(rows(people, hidden, times, track, roster, say, own_hero(film), fps), film["size"], fps)


def _bytes(job):
    line, size = job
    layer = paint(line, size)
    color = np.where(layer[..., 3:] > 1e-4, layer[..., :3] / np.maximum(layer[..., 3:], 1e-4), 0)      # editors expect the plain color
    return (np.concatenate([color, layer[..., 3:]], -1).clip(0, 1) * 65535 + .5).astype("<u2").tobytes()


def movie(lines, size, fps, output):
    """ProRes 4444 with transparency."""
    work = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgra64le", "-s", f"{size[0]}x{size[1]}", "-r", str(fps), "-i", "-",
                             "-c:v", "prores_ks", "-profile:v", "4", "-pix_fmt", "yuva444p10le", "-vendor", "apl0", str(output)], stdin=subprocess.PIPE)
    with ProcessPoolExecutor(6) as pool:
        for first in range(0, len(lines), 48):           # a picture is 16 MB
            for data in pool.map(_bytes, [(line, size) for line in lines[first:first + 48]]):
                work.stdin.write(data)
    work.stdin.close()
    if work.wait():
        raise SystemExit(f"ffmpeg could not write {output}")
    return output


def main():
    from aov.scene.film import load
    film, folder, only = load(sys.argv[1]), Path(sys.argv[2]).expanduser(), sys.argv[3:]
    folder.mkdir(parents=True, exist_ok=True)
    for shot in film["shots"]:
        if only and shot["name"] not in only:
            continue
        lines = of_shot({**film, "bars": film.get("bars") or True}, shot)       # asked for by name: the flag is not needed
        if lines:
            print(movie(lines, film["size"], shot.get("fps", film["fps"]), folder / f"{shot['name']}.bars.mov"))


if __name__ == "__main__":
    main()

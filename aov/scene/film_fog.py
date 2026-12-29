"""Fog of war as an artistic layer, painted onto finished pictures: no new render in Unreal.

    "fog": true                       in film.json or in one shot
    "fog": {"kind": "map", "near": 9, "far": 14, "density": .85, "when": [[367.0, 371.5]], "color": [.05, .08, .13]}

"map": the ground clears around the heroes of one side ("side": "ours" or "theirs") up to near metres and is covered from far on.
"eyes": clear up to near metres from the camera, then smoke in which only vague figures are left. Without "kind" a shot through a hero's eyes
gets "eyes", every other one "map". Where a point of the picture lies comes from the depth pictures of a raw export (film_raw.py). Without them the
ground is taken as flat, which is good enough from above and refused for "eyes".
"""
import functools
import json
import math
from pathlib import Path

import numpy as np

STEP = 6000.0                             # how depth is packed into 16 bits: log2(1 + metres) * STEP
MAP = {"near": 9.0, "far": 14.0, "density": .85}
EYES = {"near": 9.0, "far": 24.0, "density": .97}
FADE = .4                                 # seconds in which it comes and goes


def pack(metres):
    return np.clip(np.log2(1 + np.maximum(metres, 0)) * STEP + .5, 0, 65535).astype(np.uint16)


def unpack(numbers):
    return np.exp2(numbers.astype(np.float32) / STEP) - 1


def wish(film, shot):
    say = shot.get("fog", film.get("fog"))
    if not say:
        return None
    say = say if isinstance(say, dict) else {}
    rows = shot.get("camera") or [{}]                    # over the map only where the map is seen from above; a low camera looks into smoke
    kind = say.get("kind") or ("eyes" if any(r.get("eyes") for r in rows) or max(r.get("pitch", 55) for r in rows) < 30 else "map")
    return {**(EYES if kind == "eyes" else MAP), "side": "ours", "when": None, "color": None, **say, "kind": kind}


@functools.lru_cache(maxsize=2)
def cloud(size=512, seed=5):
    """A soft pattern that repeats without a seam, mean 0, about -1..1."""
    rng = np.random.default_rng(seed)
    fy, fx = np.meshgrid(np.fft.fftfreq(size), np.fft.fftfreq(size), indexing="ij")
    far = np.hypot(fx, fy) * size
    out = np.real(np.fft.ifft2(np.fft.fft2(rng.standard_normal((size, size))) / np.maximum(far, 2) ** 1.7))
    return (out / np.abs(out).max()).astype(np.float32)


def look_up(x, y):
    """The pattern at any place; it repeats every 1."""
    import cv2
    wave = cloud()
    n = wave.shape[0]
    big = np.pad(wave, (0, 1), mode="wrap")
    return cv2.remap(big, np.mod(x, 1).astype(np.float32) * n, np.mod(y, 1).astype(np.float32) * n, cv2.INTER_LINEAR)


def rays(camera, size):
    """[h, w, 3]: the way from the camera through every point, one metre along its axis."""
    w, h = size
    half = math.tan(math.radians(camera["fov"]) / 2)
    x, y = np.meshgrid(((np.arange(w) + .5) / w * 2 - 1) * half, (1 - (np.arange(h) + .5) / h * 2) * half * h / w)
    right, up, ahead = (np.array(camera[k], np.float32) for k in ("right", "up", "ahead"))
    return (ahead + x[..., None].astype(np.float32) * right + y[..., None].astype(np.float32) * up).astype(np.float32)


def smooth(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def shown(say, second):
    """0..1: how much of the fog there is at this second."""
    if say["when"] is None:
        return 1.0
    return float(max((smooth(min((second - a) / FADE + 1, (b - second) / FADE + 1)) for a, b in say["when"]), default=0))


def cover(say, camera, size, depth, people, second, ground):
    """(how much fog, how far away) for every point; depth: metres along the camera's axis, or None; people: [(x, y)] around which it is clear."""
    way = rays(camera, size)
    eye = np.array(camera["place"], np.float32)
    if depth is None:
        if say["kind"] == "eyes":
            raise SystemExit("fog through a hero's eyes needs the depth pictures of a raw export")
        depth = np.where(way[..., 2] < -.02, (ground - eye[2]) / np.minimum(way[..., 2], -.02), 400).astype(np.float32)
    spot = eye + way * depth[..., None]
    away = depth * np.linalg.norm(way, axis=-1)
    drift = second * .012
    swirl = look_up(spot[..., 0] / 23 + drift, spot[..., 1] / 23 + spot[..., 2] / 31 - drift * .6) \
        + .5 * look_up(spot[..., 0] / 9 - drift * 1.7, spot[..., 1] / 9 + spot[..., 2] / 13 + drift)
    if say["kind"] == "eyes":
        thick = np.maximum(away * (1 + .10 * swirl) - say["near"], 0) / max(say["far"] - say["near"], .1)
        return 1 - np.exp(-3.2 * thick), away
    if not people:
        return np.ones(depth.shape, np.float32), away
    near = np.min([np.hypot(spot[..., 0] - x, spot[..., 1] - y) for x, y in people], 0)
    return smooth((near * (1 + .16 * swirl) - say["near"]) / max(say["far"] - say["near"], .1)), away


def paint(picture, say, camera, depth, people, second, ground):
    """picture: [h, w, 3] in 0..1, blue green red."""
    import cv2
    much = shown(say, second)
    if much <= 0:
        return picture
    h, w = picture.shape[:2]
    small = max(1, round(w / 960)) if say["kind"] == "map" else 1          # figures need sharp edges, the ground does not
    low = None if depth is None else cv2.resize(depth, (w // small, h // small), interpolation=cv2.INTER_NEAREST) if small > 1 else depth
    amount, _ = cover(say, camera, (w // small, h // small), low, people, second, ground)
    if small > 1:
        amount = cv2.resize(cv2.GaussianBlur(amount, (0, 0), 1.5), (w, h), interpolation=cv2.INTER_LINEAR)
    amount = (amount * say["density"] * much)[..., None]
    if say["color"]:
        color = np.array(say["color"][::-1], np.float32)
    else:                                                # the light of the scene, darker over the map, pale in smoke
        mean = picture.reshape(-1, 3).mean(0)
        level = float(mean.mean()) + 1e-3
        color = (mean * .4 + level * .6 * np.array([1.18, 1.0, .86], np.float32)) * (.42 if say["kind"] == "map" else 1.05)
    under = picture
    if say["kind"] == "eyes":                            # what is left of figures in smoke is their shape, not their color
        soft = cv2.GaussianBlur(picture, (0, 0), w * .0022)
        under = picture * (1 - amount) + soft * amount
    grey = (under @ np.array([.114, .587, .299], np.float32))[..., None]
    under = under + (grey - under) * amount * .7
    return under * (1 - amount) + color * amount


def of_shot(film, shot, folder, track=None, roster=None):
    """paint for every picture of a shot: a function (picture, number) or None when it has no fog. folder: pictures with shot data beside them."""
    import cv2
    say = wish(film, shot)
    if not say:
        return None
    from aov.scene.health_bars import crowd, hero_names, own_hero
    folder = Path(folder)
    baked = json.loads((folder / "shot.json").read_text())
    kept = json.loads((folder / "times.json").read_text())
    rows, _ = crowd(folder)
    names = hero_names(roster)
    ours = roster[names.index(own_hero(film))]["bCamp"]
    side = {n for n, p in zip(names, roster) if (p["bCamp"] == ours) == (say["side"] == "ours")}
    from aov.replay.replay_motion import TICK

    def one(picture, n):
        second = kept["window_start"] + kept["times"][n]
        tick = min(int(second / TICK), track.last)
        people = [spot[4:6] for name, spot in rows[n].items() if name in side and len(spot) > 5 and not track.dead[tick, names.index(name)]]
        file = folder / "depth" / f"{n:05d}.png"
        depth = unpack(cv2.imread(str(file), cv2.IMREAD_UNCHANGED)) if file.exists() else None
        return paint(picture, say, baked["camera"][n], depth, people, second, baked["ground"])

    def hides(name, n):
        """0..1: how much of a hero's bar the fog takes with it."""
        spot = rows[n].get(name)
        if not spot or len(spot) < 7:
            return 0.0
        second = kept["window_start"] + kept["times"][n]
        if say["kind"] == "eyes":
            thick = 1 - math.exp(-3.2 * max(spot[3] - say["near"], 0) / max(say["far"] - say["near"], .1))
        elif name in side:
            return 0.0
        else:
            tick = min(int(second / TICK), track.last)
            near = [math.hypot(spot[4] - s[4], spot[5] - s[5]) for other, s in rows[n].items() if other in side and not track.dead[tick, names.index(other)]]
            thick = float(smooth((min(near, default=99) - say["near"]) / max(say["far"] - say["near"], .1)))
        return min(thick * 1.6, 1) * shown(say, second)
    one.hides = hides
    return one

"""Painted scenes of a film: a camera that flies into a picture, and a light that travels through it.

A picture with a depth map (white near, black far) becomes a place: near things move faster than far ones and the light goes
behind what is nearer than itself. A second picture with the same outlines, "to", spreads from the light like a wave. Or the
place is a stage: a hero cut out of the match ("alone" in render_clip.py) stands in it with a reflection in the water.

    "painting": {"picture": "night.png", "depth": "depth.png", "to": "dawn.png", "crop": [left, top, right],   shares of the picture
                 "camera": [[part, x, y, push], ...],            part of the shot 0..1, shift and push in shares
                 "light": [[part, x, y, depth, size], ...],      place in the picture 0..1, depth 0..1, size in shares of the height
                 "wave": [from, until], "stand": {"x": .28, "feet": .74, "height": .5}}
"""
from pathlib import Path

import numpy as np

BLUE = np.array([1.0, .80, .42], np.float32)             # blue, green, red: pictures come from OpenCV
SPARKS, LIFE = 260, 1.7                                  # specks of the trail, seconds one of them glows


def ease(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def along(rows, part):
    """Values of a row list at a part of the shot, on a smooth curve through all rows."""
    rows = np.asarray(rows, float)
    if len(rows) == 1:
        return rows[0, 1:]
    from scipy.interpolate import PchipInterpolator
    return PchipInterpolator(rows[:, 0], rows[:, 1:], axis=0)(np.clip(part, rows[0, 0], rows[-1, 0]))


class Place:
    """A picture seen by a camera that moves."""

    def __init__(self, order, size, root="."):
        import cv2
        self.order, self.size, self.cv2 = order, size, cv2
        read = lambda name: cv2.imread(str(Path(root, name).expanduser())).astype(np.float32) / 255
        whole = read(order["picture"])
        h, w = whole.shape[:2]
        left, top, right = order.get("crop", [0, 0, 1])
        self.x0, self.y0, self.scale = left * w, top * h, (right - left) * w / size[0]
        self.pictures = [whole] + ([read(order["to"])] if order.get("to") else [])
        near = read(order["depth"])[..., 0] if order.get("depth") else np.full((h, w), .3, np.float32)
        self.near = near                                 # sharp, for what the light goes behind
        # for the camera: near things keep their outline because what is beside them moves along, and nothing folds
        self.rubber = cv2.GaussianBlur(cv2.dilate(near, np.ones((31, 31), np.uint8)), (0, 0), 26)

    def shift(self, near, x, y, part):
        """Where something at x, y (picture pixels) and that depth goes on the screen."""
        dx, dy, push = along(self.order.get("camera", [[0, 0, 0, 0]]), part)
        w, h = self.size
        u, v = (x - self.x0) / self.scale, (y - self.y0) / self.scale
        zoom = 1 + push * (.25 + 1.5 * near ** 1.5)
        return (u - w / 2) * zoom + w / 2 - dx * w * (.25 + near), (v - h * .45) * zoom + h * .45 - dy * h * (.25 + near)

    def view(self, part):
        """The pictures and the depth from where the camera is now."""
        cv2, (w, h) = self.cv2, self.size
        gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
        x, y = gx * self.scale + self.x0, gy * self.scale + self.y0
        for _ in range(7):                               # which point of the picture lands on this pixel?
            near = cv2.remap(self.rubber, x.astype(np.float32), y.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            u, v = self.shift(near, x, y, part)
            x, y = x + (gx - u) * self.scale * .85, y + (gy - v) * self.scale * .85
        maps = x.astype(np.float32), y.astype(np.float32)
        return ([cv2.remap(p, *maps, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT) for p in self.pictures],
                cv2.remap(self.near, *maps, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE))

    def point(self, x, y, near, part):
        h, w = self.near.shape                           # a place of the light: x and y in the whole picture
        return self.shift(np.asarray(near, float), np.asarray(x, float) * w, np.asarray(y, float) * h, part)


def add(p, layer):
    """Light on light never burns out at once."""
    return 1 - (1 - np.clip(p, 0, 1)) * (1 - np.clip(layer, 0, 1))


def halo(shape, x, y, size):
    gx, gy = np.arange(shape[1], dtype=np.float32) - x, np.arange(shape[0], dtype=np.float32)[:, None] - y
    return np.sqrt(gx * gx + gy * gy) / max(size, .5)


def paint(place, part, seconds, cutout=None):
    """One picture of the shot. seconds: how long the whole shot is; cutout: the hero's picture with alpha."""
    import cv2
    order = place.order
    pictures, near = place.view(part)
    h, w = near.shape
    p = pictures[0]
    light = along(order["light"], part) if order.get("light") else None
    if light is not None:
        x, y = map(float, place.point(light[0], light[1], light[2], part))
        size = float(light[3]) * h
        far = halo(near.shape, x, y, size)
        if len(pictures) > 1:                            # the day spreads from the light
            begin, end = order.get("wave", [.3, .8])
            wide = ease((part - begin) / (end - begin)) * 1.6 * w / max(size, .5)
            soft = .16 * w / max(size, .5)
            share = 1 / (1 + np.exp(np.clip((far - wide + soft * 2) / soft * 2.2, -40, 40)))[..., None] if part > begin else 0.0
            p = p * (1 - share) + pictures[1] * share
            if np.ndim(share):
                p = add(p, (share * (1 - share) * 4)[..., :1] * np.array([.30, .42, .55], np.float32) * .55 * (1 - ease((part - begin) / (end - begin)) * .6))
        # what is about as far away as the light is lit by it
        depth = np.exp(-((near - light[2]) / .30) ** 2)
        dark = 1 - np.clip(p.max(2, keepdims=True), 0, 1)                            # what is bright already does not burn out
        p = p * (1 + (2.4 * np.exp(-far / 5.5) * (.25 + .75 * depth))[..., None] * BLUE * dark ** 1.5)
    if cutout is not None:
        p = stand(p, cutout, order["stand"], light)
    if light is not None:
        glow = np.zeros_like(p)
        rng = np.random.default_rng(5)                   # the same specks in every picture of the shot
        born, drift, speck = rng.uniform(-.12, 1, SPARKS), rng.normal(0, 1, (SPARKS, 2)), rng.uniform(.4, 1, SPARKS)
        age = (part - born) * seconds / LIFE
        for k in np.flatnonzero((age > 0) & (age < 1)):
            at = along(order["light"], born[k])
            u, v = place.point(at[0] + drift[k, 0] * .010 * (.3 + age[k]), at[1] + (drift[k, 1] * .016 + .02 * age[k]) * (.3 + age[k]), at[2], part)
            hidden = near[int(np.clip(v, 0, h - 1)), int(np.clip(u, 0, w - 1))] > at[2] + .10
            r = max(at[3] * h * .16 * speck[k] * (1 - .6 * age[k]), .8)
            if not hidden and -20 < u < w + 20 and -20 < v < h + 20:
                shine = float((1 - age[k]) ** 1.5 * speck[k] * (.7 + .3 * np.sin(k + age[k] * 21)))
                cv2.circle(glow, (int(u * 8), int(v * 8)), int(r * 8), (BLUE * shine).tolist(), -1, cv2.LINE_AA, 3)
        glow = cv2.GaussianBlur(glow, (0, 0), 1.1) + cv2.GaussianBlur(glow, (0, 0), 7) * 1.4
        open_ = 1 / (1 + np.exp(np.clip((near - light[2] - .07) * 60, -40, 40)))     # behind a tree there is no light
        big = min(size / (.25 * h), 1.0)                 # close to the lens it is no hard ball but a wide shine
        core = np.exp(-(far * (1.15 + .5 * big)) ** (2 - .9 * big))[..., None] * np.array([1, .98, .92], np.float32) * 1.3
        air = (np.exp(-far * .9) * .75 + np.exp(-far * .28) * .22)[..., None] * BLUE
        streak = np.exp(-np.abs(np.arange(h, dtype=np.float32)[:, None] - y) / max(size * .10, .8)) * np.exp(-np.abs(np.arange(w, dtype=np.float32) - x) / max(size * 6, 1))
        glow += (core + air) * (.12 + .88 * open_)[..., None] + (streak * .35 * open_)[..., None] * BLUE
        water = order.get("water")
        if water:                                        # its reflection, longer and broken by small waves
            line = 2 * float(place.point(.5, water, light[2], part)[1]) - y
            gy = np.arange(h, dtype=np.float32)[:, None]
            waves = .72 + .28 * np.sin(gy * .55 + part * seconds * 5) * np.sin(gy * .21 - part * seconds * 3)
            below = 1 / (1 + np.exp(np.clip(-(gy - float(place.point(.5, water, light[2], part)[1])) / 3, -40, 40)))
            mirror = np.exp(-np.abs(np.arange(w, dtype=np.float32) - x) / (size * .9)) * np.exp(-np.abs(gy - line) / (size * 3.2)) * waves * below
            glow += mirror[..., None] * BLUE * .55
        p = add(p, glow)
    return p


def stand(p, cutout, order, light):
    """Puts a cut-out hero into the picture: cooler, darker than in the match, lit from above, mirrored in the water."""
    import cv2
    h, w = p.shape[:2]
    alpha = cutout[..., 3]
    ys, xs = np.flatnonzero(alpha.max(1) > .3), np.flatnonzero(alpha.max(0) > .3)
    if not len(ys):
        return p
    k = order["height"] * h / order.get("tall", len(ys))
    feet, middle = order.get("base", ys[-1]), order.get("middle", (xs[0] + xs[-1]) / 2)
    m = np.array([[k, 0, order["x"] * w - middle * k], [0, k, order["feet"] * h - feet * k]], np.float32)
    put = lambda m: cv2.warpAffine(cutout, m, (w, h), flags=cv2.INTER_AREA if k < 1 else cv2.INTER_LINEAR)
    plain = lambda v: np.minimum(v[..., :3] / np.maximum(v[..., 3:], 1e-3), 1)       # its colours are multiplied with alpha
    body = put(m)
    height = np.clip((order["feet"] * h - np.arange(h, dtype=np.float32)) / (order["height"] * h), 0, 1)[:, None, None]
    tint = np.array([1.02, .86, .66], np.float32) * (.42 + .62 * height)
    if light is not None:                                # the light that comes nearer shows her again
        close = np.exp(-abs(light[0] - order.get("at", order["x"])) * 5.0) * light[3] * 9
        tint = tint + BLUE * close * .5
    flip = m.copy()
    flip[1] = [0, -k, order["feet"] * h + feet * k]
    mirror = cv2.GaussianBlur(put(flip), (0, 0), sigmaX=1.6, sigmaY=5)
    down = np.clip((np.arange(h, dtype=np.float32) - order["feet"] * h) / (order["height"] * h), 0, 1)[:, None, None]
    share = mirror[..., 3:] * .42 * (1 - down) ** 1.6
    p = p * (1 - share) + plain(mirror) * tint * .8 * share
    share = body[..., 3:]
    return p * (1 - share) + plain(body) * tint * share

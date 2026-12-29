"""The way of a camera through a shot, seen from outside: camera A, camera B, the line between them, and where the heroes walk meanwhile.

Way holds the places, outside() finds a spot from which all of it is seen, paint() draws it flat over the 3D picture, so that lines stay sharp
and nothing hides them, and plan() on a small map. Only the drawing needs Qt.
"""
import math

import numpy as np

from aov.studio import colours
from aov.studio.stage import LIMITS, clock, unit

STEPS, FINE = 20, 60
INK = "#141414"                           # behind what lies on a picture; the picture does not change with the palette of the window, so this does not either
mark = lambda alpha="": colours.ink("mark", alpha)       # the accent of the window, as it can be seen on that
UP = np.array([0., 1, 0])


class Eye:
    """A camera for drawing: where it stands, its three directions, and half the height of its picture at one metre."""

    def __init__(self, place, target, high, aspect):
        self.place, self.high, self.aspect = np.asarray(place, float), high, aspect
        self.ahead = unit(np.asarray(target, float) - self.place)
        self.right = unit(np.cross(self.ahead, UP))
        self.up = np.cross(self.right, self.ahead)

    def on(self, spots, size):
        """[[x, y], ...] in points of a picture of this size."""
        v = np.atleast_2d(spots) - self.place
        far = np.maximum(v @ self.ahead, 1e-3) * self.high
        return np.stack([(v @ self.right / far / self.aspect / 2 + .5) * size[0], (.5 - v @ self.up / far / 2) * size[1]], 1)

    def ray(self, x, y, size):
        return unit(self.ahead + self.right * (x / size[0] * 2 - 1) * self.high * self.aspect + self.up * (1 - y / size[1] * 2) * self.high)


def length(line):
    return float(np.linalg.norm(np.diff(line, axis=0), axis=1).sum())


def put(line, w):
    """A place on a line of evenly timed points."""
    at = min(max(w, 0), 1) * (len(line) - 1)
    k = min(int(at), len(line) - 2)
    return line[k] + (line[k + 1] - line[k]) * (at - k)


class Way:
    def __init__(self, stage, rows, span, names, aspect, room=None):
        self.aspect, self.span, long = aspect, span, span[1] - span[0]
        on = [n for n in rows[0]["on"] if isinstance(n, str)]
        self.heroes = [{"name": n, "on": n in on, "line": np.array([stage.place(n, clock.scene_time(rows, span[0] + long * k / STEPS)) for k in range(STEPS + 1)])} for n in dict.fromkeys([*on, *names]) if n in stage.ways]
        poses = [stage.pose(rows, span[0] + long * k / FINE, room) for k in range(FINE + 1)]
        self.places, self.targets = np.array([p["place"] for p in poses]), np.array([p["target"] for p in poses])
        self.wide = np.array([math.tan(math.radians(p["fov"]) / 2) for p in poses])
        self.at = [min(max((r["at"] - span[0]) / long, 0), 1) for r in rows]
        self.between = [(a + b) / 2 for a, b in zip(self.at, self.at[1:])]
        self.gone = length(self.places)
        self.walked = {h["name"]: length(h["line"]) for h in self.heroes}
        self.ground = [stage.spot(rows[0]["on"], clock.scene_time(rows, span[0] + long * w)) for w in self.at]

    def eye(self, w):
        return Eye(put(self.places, w), put(self.targets, w), float(put(self.wide[:, None], w)[0]) / self.aspect, self.aspect)

    def points(self):
        return np.array([put(self.places, w) for w in self.at])

    def middles(self):
        return np.array([put(self.places, w) for w in self.between]) if self.between else np.zeros((0, 3))


def outside(way, size, unit_=1.0, turn=(0.0, 30.0, 1.0)):
    """(Eye, metres to the middle) from which the whole way is seen, at right angles to the camera's own look unless the hand turns it: turn is
    (degrees round, degrees up, how near). The signs need room round the points: faces above the heads, letters beside the ends; unit_ is their size."""
    aspect, high = size[0] / size[1], math.tan(math.radians(18))
    side, top, foot = min(.32, 52 * unit_ / size[0]), min(.42, 64 * unit_ / size[1]), min(.2, 26 * unit_ / size[1])
    reach, middle = max(9, way.gone * 1.5), way.places[FINE // 2]
    lines = [h["line"] for h in way.heroes if h["on"] or np.linalg.norm(h["line"][0] - middle) < reach * 1.6]      # a hero far off would shrink everything else
    spots = np.concatenate([way.places, *lines, *(line + (0, 2.2, 0) for line in lines)])
    look = next((h["line"][STEPS // 2] for h in way.heroes if h["on"]), way.targets[FINE // 2]) - middle
    yaw, pitch = math.atan2(look[0], look[2]) + math.pi / 2 + math.radians(turn[0]), math.radians(turn[1])
    away = np.array([math.sin(yaw) * math.cos(pitch), math.sin(pitch), math.cos(yaw) * math.cos(pitch)])
    aim, far = (spots.min(0) + spots.max(0)) / 2, 30.0
    for _ in range(6):
        eye = Eye(aim + away * far, aim, high, aspect)
        seen = eye.on(spots, (2, 2)) - 1                 # -1..1, y down
        (x0, y0), (x1, y1) = seen.min(0), seen.max(0)
        aim = aim + eye.right * (x0 + x1) / 2 * far * high * aspect + eye.up * (-(y0 + y1) / 2 + (y1 - y0) / 2 * (top - foot) / (1 - top - foot)) * far * high
        far = min(150, max(6, far * max((x1 - x0) / 2 / (1 - 2 * side), (y1 - y0) / 2 / (1 - top - foot))))
    far *= turn[2]
    return Eye(aim + away * far, aim, high, aspect), far


def pulled(eye, size, x, y, start, upright):
    """The point of a camera pulled to (x, y): over the ground at its own height, or straight up and down. None when it is pulled into the sky."""
    ray, flat = eye.ray(x, y, size), unit(eye.ahead * (1, 0, 1)) if upright else UP
    down = float(ray @ flat)
    if abs(down) < 1e-6 or (k := float((start - eye.place) @ flat) / down) <= 0 or k > 300:
        return None
    hit = eye.place + ray * k
    return np.array([start[0], hit[1], start[2]]) if upright else hit


def near(eye, size, spots, x, y, reach=15):
    if not len(spots):
        return None
    off = np.hypot(*(eye.on(spots, size) - (x, y)).T)
    return int(off.argmin()) if off.min() < reach else None


# --- drawing
class Pen:
    def __init__(self, painter):
        from PySide6.QtCore import QPointF, QRectF, Qt
        from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
        self.p, self.Point, self.Rect, self.Color, self.Make, self.Many, self.Font, self.Qt = painter, QPointF, QRectF, QColor, QPen, QPolygonF, QFont, Qt
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

    def line(self, points, colour, wide, dash=None):
        pen = self.Make(self.Color(colour), wide, c=self.Qt.PenCapStyle.RoundCap, j=self.Qt.PenJoinStyle.RoundJoin)
        if dash:
            pen.setDashPattern([v / wide for v in dash])
        self.p.setPen(pen)
        self.p.setBrush(self.Qt.BrushStyle.NoBrush)
        self.p.drawPolyline(self.Many([self.Point(*map(float, p)) for p in points]))

    def both(self, points, colour, wide, dash=None, u=1.0):
        self.line(points, "#a0000000", wide + 2.5 * u)
        self.line(points, colour, wide, dash)

    def fill(self, points, colour):
        self.p.setPen(self.Qt.PenStyle.NoPen)
        self.p.setBrush(self.Color(colour))
        self.p.drawPolygon(self.Many([self.Point(*map(float, p)) for p in points]))

    def disc(self, at, r, fill, edge=None, wide=1.5, text="", ink=INK, size=12):
        self.p.setPen(self.Make(self.Color(edge), wide) if edge else self.Qt.PenStyle.NoPen)
        self.p.setBrush(self.Color(fill))
        self.p.drawEllipse(self.Point(*map(float, at)), r, r)
        if text:
            font = self.Font(self.p.font())
            font.setPixelSize(max(6, round(size)))
            font.setWeight(self.Font.Weight.DemiBold)
            self.p.setFont(font)
            self.p.setPen(self.Color(ink))
            self.p.drawText(self.Rect(at[0] - r, at[1] - r, 2 * r, 2 * r), self.Qt.AlignmentFlag.AlignCenter, text)

    def label(self, at, text, size):
        """Words on a small amber plate round a place."""
        from PySide6.QtGui import QFontMetricsF
        font = self.Font(self.p.font())
        font.setPixelSize(max(6, round(size)))
        font.setWeight(self.Font.Weight.DemiBold)
        self.p.setFont(font)
        wide, high = QFontMetricsF(font).horizontalAdvance(text) + size, size * 1.6
        box = self.Rect(float(at[0]) - wide / 2, float(at[1]) - high / 2, wide, high)
        self.p.setPen(self.Qt.PenStyle.NoPen)
        self.p.setBrush(self.Color(mark()))
        self.p.drawRoundedRect(box, high / 2, high / 2)
        self.p.setPen(self.Color(INK))
        self.p.drawText(box, self.Qt.AlignmentFlag.AlignCenter, text)

    def face(self, image, x, y, side, edge=None, wide=1.0):
        self.p.drawImage(self.Rect(x, y, side, side), image)
        if edge:
            self.p.setPen(self.Make(self.Color(edge), wide))
            self.p.setBrush(self.Qt.BrushStyle.NoBrush)
            self.p.drawRoundedRect(self.Rect(x, y, side, side), 3, 3)


def paint(painter, size, eye, far, way, w, face, u=1.0, end=None, more=False, ends=("A", "B")):
    """All of it over a picture taken by eye. face: name -> QImage. end: the point in hand when points can be pulled; more: there may be new ones.
    ends: what the first and the last point are called."""
    pen, at, w = Pen(painter), lambda spots: eye.on(spots, size), min(max(w, 0), 1)
    painter.fillRect(pen.Rect(0, 0, *size), pen.Color("#66141414"))
    seen = []
    for h in way.heroes:                                 # their ways on the ground, with an arrow where they end
        points, colour, here = at(h["line"]), "#ffffff" if h["on"] else "#90ffffff", put(h["line"], w)
        if way.walked[h["name"]] > .6:
            pen.both(points, colour, 2 * u, [.1, 5 * u], u)
            last = points[-1]
            before = next((p for p in points[::-1] if np.hypot(*(p - last)) > 7 * u), points[0])
            g, n = math.atan2(last[1] - before[1], last[0] - before[0]), 8 * u
            if np.hypot(*(last - before)) > 5 * u:
                pen.both([last - n * np.array([math.cos(g + s), math.sin(g + s)]) if s else last for s in (-.6, 0, .6)], colour, 2 * u, None, u)
        seen.append([h, at(here)[0], at(here + (0, 2.1, 0))[0]])
    path, place = at(way.places), at(put(way.places, w))[0]
    k = min(int(w * FINE), FINE - 1)
    pen.both(path, mark("aa"), 1.5 * u, None, u)        # still to go is thin, done is thick
    pen.line([*path[:k + 1], place], mark(), 3 * u)

    def camera(one, deep, colour, wide, fill=None):      # four edges to the picture it takes
        q = at([one.place + (one.ahead + one.right * x * one.high * one.aspect + one.up * y * one.high) * deep for x, y in ((-1, 1), (1, 1), (1, -1), (-1, -1))])
        if fill:
            pen.fill(q, fill)
        for p in q:
            pen.line([at(one.place)[0], p], colour, wide)
        pen.line([*q, q[0]], colour, wide)
    spread = float(np.linalg.norm(eye.place - put(way.places, w))) * .085
    camera(way.eye(0), spread, mark("80"), u)
    camera(way.eye(1), spread, mark("80"), u)
    camera(way.eye(w), spread * 1.35, mark(), 2 * u, mark("30"))
    a, b = path[0], path[-1]                             # letters beside the way's ends, away from each other
    d = float(np.hypot(*(b - a)))
    side = (b - a) / d if d > 2 else np.array([1., 0])
    for p, sign, word in ((a, -1, ends[0]), (b, 1, ends[1])):
        pen.label(p + sign * side * (15 + 3.2 * len(word)) * u, word, 12 * u)
    if end is not None:
        points = way.points()
        if end < len(points):                            # the chosen one shows how high it stands over the ground
            foot = np.array([points[end][0], way.ground[end][1], points[end][2]])
            f = at(foot)[0]
            pen.line([at(points[end])[0], f], "#ffffff", 1.2 * u, [3 * u, 4 * u])
            painter.drawEllipse(pen.Point(*map(float, f)), 9 * u, 4 * u)
        for p in at(way.middles()) if more and way.between else ():
            pen.disc(p, 7 * u, INK, mark(), 1.5 * u, "+", mark(), 12 * u)
        for i, p in enumerate(at(points)):
            inner = 0 < i < len(points) - 1
            pen.disc(p, (8.5 if inner else 5.5) * u, "#ffffff" if i == end else mark(), INK, 1.5 * u, str(i) if inner else "", INK, 12 * u)
    else:
        for p in at(way.points())[1:-1]:
            pen.disc(p, 3.5 * u, mark(), INK, 1.5 * u)
    seen.sort(key=lambda s: s[2][0])                     # faces over the heads; two that would cover each other move apart
    for (_, _, p), (_, _, q) in zip(seen, seen[1:]):
        close = 34 * u - (q[0] - p[0])
        if close > 0 and abs(q[1] - p[1]) < 34 * u:
            p[0] -= close / 2
            q[0] += close / 2
    for h, here, head in seen:
        s = (30 if h["on"] else 24) * u
        pen.face(face(h["name"]), head[0] - s / 2, min(head[1] - s - 4 * u, here[1] - s - 6 * u), s, mark() if h["on"] else "#80ffffff", (2 if h["on"] else 1) * u)


def plan(painter, size, way, w, looks, face, ground=None, others=()):
    """Straight from above, the south below: the ways of the heroes, where they look, the way of the camera and what it sees now.
    others: (name, place now) of the heroes the camera does not follow. looks: name -> degrees of a hero's back, 0 in the south. ground: a picture of the whole map, 128 metres each way."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QPainterPath
    W, H = size
    pen, w = Pen(painter), min(max(w, 0), 1)
    on = [h for h in way.heroes if h["on"]] or way.heroes[:1]
    spots = np.concatenate([way.places, *(h["line"] for h in on)])[:, [0, 2]]
    middle = (spots.min(0) + spots.max(0)) / 2
    k = min(W, H) / 2 / max(7.0, float(np.abs(spots - middle).max()) + 3.2)          # points a metre
    at = lambda v: (np.atleast_2d(v)[:, [0, 2]] - middle) * k + (W / 2, H / 2)
    painter.save()
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(0, 0, W, H), 6, 6)
    painter.setClipPath(clip)
    painter.fillRect(QRectF(0, 0, W, H), pen.Color("#1c211d"))
    if ground is not None and not ground.isNull():
        one = ground.width() / 128
        x, y = (middle + 64) * one - np.array([W, H]) / k * one / 2
        painter.drawImage(QRectF(0, 0, W, H), ground, QRectF(float(x), float(y), W / k * one, H / k * one))
        painter.fillRect(QRectF(0, 0, W, H), pen.Color("#59141414"))
    eye, here = way.eye(w), at(put(way.places, w))[0]
    ahead, half = math.atan2(eye.ahead[0], eye.ahead[2]), math.atan(eye.high * eye.aspect)
    target = float(np.linalg.norm((put(way.targets, w) - eye.place)[[0, 2]]))
    far = max(target * 1.25 * k, 26)
    edge = [here + far / math.cos(half * s) * np.array([math.sin(ahead + half * s), math.cos(ahead + half * s)]) for s in (-1, 1)]
    pen.fill([here, *edge], mark("38"))
    pen.line([edge[0], here, edge[1]], mark("c0"), 1.2)
    path = at(way.places)
    if way.gone * k > 5:
        pen.both(path, mark(), 1.6)
        last = path[-1]
        before = next((p for p in path[::-1] if np.hypot(*(p - last)) > 5), path[0])
        g = math.atan2(last[1] - before[1], last[0] - before[0])
        pen.both([last - 6 * np.array([math.cos(g + s), math.sin(g + s)]) if s else last for s in (-.6, 0, .6)], mark(), 1.6)
    here_ = [{"name": n, "on": False, "line": np.array([v, v])} for n, v in others]
    for h in [*here_, *on]:
        spot, s = at(put(h["line"], w))[0], 24 if h["on"] else 16
        if h["on"] and way.walked[h["name"]] > 1:
            pen.line(at(h["line"]), "#b0ffffff", 1.4, [.1, 4])
        if h["name"] in looks:                           # a tip on the side the hero looks to
            back = math.radians(looks[h["name"]])
            to = -np.array([math.sin(back), math.cos(back)])
            side = np.array([-to[1], to[0]])
            pen.fill([spot + to * (s / 2 + 7), spot + to * (s / 2 - 1) + side * 5, spot + to * (s / 2 - 1) - side * 5], "#ffffff" if h["on"] else "#90ffffff")
        round_ = QPainterPath()
        round_.addEllipse(QRectF(spot[0] - s / 2, spot[1] - s / 2, s, s))
        painter.save()
        painter.setClipPath(clip.intersected(round_))
        painter.setOpacity(1 if h["on"] else .6)
        painter.drawImage(QRectF(spot[0] - s / 2, spot[1] - s / 2, s, s), face(h["name"]))
        painter.restore()
        painter.setPen(pen.Make(pen.Color("#ffffff" if h["on"] else "#80ffffff"), 1.4 if h["on"] else 1))
        painter.setBrush(pen.Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QRectF(spot[0] - s / 2, spot[1] - s / 2, s, s))
    pen.disc(here, 5, mark(), INK, 1.5)
    painter.restore()


class Standing:
    """Where the camera of a shot stands at every moment, counted from the hero it looks at and the way it looks first: what somebody needs to put up a real one."""

    def __init__(self, stage, rows, span, many=16):
        times = [span[0] + (span[1] - span[0]) * k / many for k in range(many + 1)]
        poses = [stage.pose(rows, t) for t in times]
        self.places, self.targets = np.array([p["place"] for p in poses]), np.array([p["target"] for p in poses])
        self.feet = np.array([stage.place(rows[0]["on"][0], clock.scene_time(rows, t)) for t in times])
        self.fov, self.roll = np.array([p["fov"] for p in poses]), np.array([p["roll"] for p in poses])
        self.sharp = np.array([p.get("focus", 0) for p in poses])
        first = unit((self.targets[0] - self.places[0]) * (1, 0, 1))
        self.ahead, self.right = first, np.cross(first, UP)
        self.floor = float(self.feet[len(times) // 2][1])

    def at(self, w):
        """{"far", "high": metres from and over the feet of the hero, "mm": lens of a full-frame camera, "down", "roll": degrees, "sharp"} at a part of the shot."""
        pick = lambda line: float(put(line[:, None], w)[0])
        place, foot = put(self.places, w), put(self.feet, w)
        look = unit(put(self.targets, w) - place)
        return {"far": float(np.linalg.norm((place - foot)[[0, 2]])), "high": float(place[1] - foot[1]), "mm": 18 / math.tan(math.radians(pick(self.fov)) / 2),
                "down": -math.degrees(math.asin(max(-1.0, min(1.0, float(look[1]))))), "roll": pick(self.roll), "sharp": pick(self.sharp)}

    def flat(self, spots, side):
        """Metres on the drawing: from above, or (side) from the right with the camera at the left."""
        v = np.atleast_2d(spots) - self.feet[len(self.feet) // 2]
        return np.stack([v @ self.ahead, -(np.atleast_2d(spots)[:, 1] - self.floor)], 1) if side else np.stack([v @ self.right, -(v @ self.ahead)], 1)


def standing(painter, size, stood, w, side=False, u=1.0, title=""):
    """The camera on a small drawing, from above or from the side: its way, where it began, where it is now and what it sees; the dot or the figure is the hero."""
    (W, H), pen, w = size, Pen(painter), min(max(w, 0), 1)
    painter.fillRect(pen.Rect(0, 0, W, H), pen.Color("#e6141414"))
    places, feet = stood.flat(stood.places, side), stood.flat(stood.feet, side)
    heads = stood.flat(stood.feet + (0, 2.2, 0), side)
    spots = np.concatenate([places, feet, heads])
    low, high = spots.min(0), spots.max(0)
    edge, top = 11 * u, 12 * u if title else 0
    k = min((W - 2 * edge) / max(high[0] - low[0], 5), (H - top - 2 * edge) / max(high[1] - low[1], 3.4))
    at = lambda v: (np.atleast_2d(v) - (low + high) / 2) * k + (W / 2, (H + top) / 2)
    if side:
        line = float(at([[0, 0]])[0][1])
        pen.line([(4 * u, line), (W - 4 * u, line)], "#50ffffff", u)

    def camera(share, colour, fill):
        place = put(stood.places, share)
        look = put(stood.targets, share) - place
        here, there = at(stood.flat(place, side))[0], at(stood.flat(place + look, side))[0]
        way_ = there - here
        long = float(np.hypot(*way_))
        g = math.atan2(way_[1], way_[0]) if long > .5 else 0
        half = math.radians(float(put(stood.fov[:, None], share)[0])) / 2
        half, far = math.atan(math.tan(half) * 9 / 16) if side else half, max(min(long * 1.15, 60 * u), 13 * u) if long > .5 else 9 * u
        q = [here + far * np.array([math.cos(g + s), math.sin(g + s)]) for s in (-half, half)]
        pen.fill([here, *q], fill)
        pen.line([q[0], here, q[1]], colour, u)
        return here
    if np.abs(feet - feet[0]).max() * k > 3:
        pen.line(at(feet), "#b0ffffff", 1.2 * u, [.1, 3 * u])
    foot, head = at(put(feet, w))[0], at(put(heads, w))[0]
    if side:
        pen.line([foot - (0, 1.5 * u), head + (0, 2 * u)], "#ffffff", 3 * u)
    else:
        pen.disc(foot, 3 * u, "#ffffff")
    start = camera(0, mark("70"), mark("14"))
    path = at(places)
    if np.abs(places - places[0]).max() * k > 3:
        pen.line(path, mark(), 1.3 * u, [2.5 * u, 2.5 * u])
        last = path[-1]
        before = next((p for p in path[::-1] if np.hypot(*(p - last)) > 4 * u), path[0])
        g = math.atan2(last[1] - before[1], last[0] - before[0])
        pen.line([last - 4.5 * u * np.array([math.cos(g + s), math.sin(g + s)]) if s else last for s in (-.6, 0, .6)], mark(), 1.3 * u)
    pen.disc(start, 2 * u, "#141414", mark(), u)
    pen.disc(camera(w, mark(), mark("48")), 3 * u, mark())
    if title:
        font = pen.Font(painter.font())
        font.setPixelSize(max(8, round(9.5 * u)))
        painter.setFont(font)
        painter.setPen(pen.Color("#b0b0b0"))
        painter.drawText(pen.Rect(6 * u, 3 * u, W, 13 * u), pen.Qt.AlignmentFlag.AlignLeft, title)


__all__ = ["Eye", "LIMITS", "Way", "near", "outside", "paint", "plan", "pulled", "put", "Standing", "standing"]

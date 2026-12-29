"""Where everybody stands in an exported clip and what a camera of film.json sees of it, worked out without any window or 3D program.

The rule is that of blender/render_clip.py: a camera looks at the middle of its heroes ("on", "lift" metres up), "yaw" 0 from the south, "pitch" from above,
"distance" metres away, "fov" across the width. "toward" counts the yaw from the line to that hero, taken once in the middle of the shot; "facing" counts it from
the way the first hero of "on" looks, once for the whole shot: 0 is behind the back, 180 in front of the face.
"side" and "ahead" move the point looked at so many metres to the east and to the north, "roll" turns the picture.
"freeze" stops the match at that second for the whole shot while the camera goes on; "eyes" puts the camera into the head of a hero, looking the way that hero looks,
or at the other heroes in "on"; "turn" and "nod" turn that head so many degrees to its right and up.
"focus" (metres, or a hero) and "fstop" say what is sharp.
Places are [x, y up, z towards the south], as in the .glb.
"""
import importlib.util
import json
import math
from pathlib import Path
import struct

import numpy as np

from aov import paths

KEYS, EXTRA = ("yaw", "pitch", "distance", "fov", "lift"), ("roll", "side", "ahead")      # what has a slider; what only moves of templates.py use
VALUES = {"yaw": 0.0, "pitch": 55.0, "distance": 20.0, "fov": 30.0, "lift": 1.0, "roll": 0.0, "side": 0.0, "ahead": 0.0}
ROOM, BODY, LEAST = .35, 1.6, .25         # film_look.Walls: metres kept from everything, metres round the hero that do not count, and never nearer than this share
HIDDEN = .34                              # of a hero behind grass, stones or another hero that is worth a word: more than four of the twelve places looked at
EYES = .45, 1.75                          # metres the eyes are in front of the neck and over the ground
MAN = 2.2, .55                            # metres high and to the side of a hero nobody has measured
LIMITS = {"fov": (20, 95), "distance": (3, 36), "pitch": (2, 85), "yaw": (-360, 360), "lift": (0, 4)}
LOOK = {"turn": (-120, 120), "nod": (-60, 60)}          # how far the head of a camera in somebody's eyes can be turned
MOST = 6                                  # points of a camera's path
CELL = 6                                  # metres: the map is looked through in squares of this size
SMOOTH, SHARE = .35 * np.linspace(-1.4, 1.4, 43), np.hanning(45)[1:-1] / np.hanning(45).sum()      # render_clip.WINDOW
_spec = importlib.util.spec_from_file_location("clip_clock", paths.REPO / "blender/clip_clock.py")
clock = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(clock)
unit = lambda v: v / max(float(np.linalg.norm(v)), 1e-9)


def frame_of(pose):
    """(ahead, right, up) of a pose: three directions of length 1."""
    ahead = unit(pose["target"] - pose["place"])
    right = unit(np.cross(ahead, (0, 1, 0)))
    up, roll = np.cross(right, ahead), math.radians(pose.get("roll", 0))
    return ahead, right * math.cos(roll) + up * math.sin(roll), up * math.cos(roll) - right * math.sin(roll)


def turned(ahead, turn, nod):
    """A look turned so many degrees to its right and up; render_clip.turned does the same."""
    flat = unit(np.array([ahead[0], 0, ahead[2]]))
    right, turn = np.cross(flat, (0, 1, 0)), math.radians(turn)
    flat, up = flat * math.cos(turn) + right * math.sin(turn), math.asin(min(max(float(unit(ahead)[1]), -1), 1)) + math.radians(nod)
    up = min(max(up, -1.5), 1.5)
    return flat * math.cos(up) + np.array([0, math.sin(up), 0])


def numbers_of(tree, body, n):
    row = tree["accessors"][n]
    view, wide = tree["bufferViews"][row["bufferView"]], {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[row["type"]]
    kind = {5120: np.int8, 5123: np.uint16, 5125: np.uint32, 5126: np.float32, 5122: np.int16, 5121: np.uint8}[row["componentType"]]
    start, step = view.get("byteOffset", 0) + row.get("byteOffset", 0), view.get("byteStride", wide * kind().nbytes)
    if step == wide * kind().nbytes:
        return np.frombuffer(body, kind, row["count"] * wide, start).reshape(-1, wide)
    whole = np.frombuffer(body, np.uint8, (row["count"] - 1) * step + wide * kind().nbytes, start)
    rows = np.lib.stride_tricks.as_strided(whole, (row["count"], wide * kind().nbytes), (step, 1))
    return np.ascontiguousarray(rows).view(kind).reshape(-1, wide)


def placed(place, turn, size):
    """The 4 × 4 matrix of a node."""
    x, y, z, w = np.asarray(turn, float) / max(float(np.linalg.norm(turn)), 1e-9)             # some are kept as whole numbers
    out = np.eye(4)
    out[:3, :3] = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)], [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]) * np.asarray(size)
    out[:3, 3] = place
    return out


def backs(turns):
    """[x, z] of the direction to somebody's back for every [x, y, z, w]: a body in the .glb looks along its own -z."""
    x, y, z, w = (turns / np.maximum(np.linalg.norm(turns, axis=1), 1e-9)[:, None]).T
    return np.stack([2 * (x * z + y * w), 1 - 2 * (x * x + y * y)], 1)


class Stage:
    def __init__(self, glb, start=None):
        """start: the match second at which the clip begins (default: from <clip>.report.json)."""
        glb = Path(glb)
        data = glb.read_bytes()
        size = struct.unpack_from("<I", data, 12)[0]
        tree, body = json.loads(data[20:20 + size]), memoryview(data)[28 + size:]
        report = glb.with_suffix(".report.json")
        found = json.loads(report.read_text()) if report.exists() else {}
        self.start, self.ways = found.get("window_start", 0.0) if start is None else start, {}
        self.looks = {}                                  # name: seconds, and [x, z] of the direction to a hero's back
        self.long = found.get("seconds")
        nodes = {n: node["name"].removesuffix(" tracking root") for n, node in enumerate(tree["nodes"]) if node.get("name", "").endswith(" tracking root")}
        beasts = {n: name for n, name in nodes.items() if name.startswith("Monster ")}
        nodes = {n: name for n, name in nodes.items() if not name.startswith(("Minion ", "Monster "))}
        moving = {**nodes, **beasts}
        for n, name in moving.items():
            self.ways[name] = np.zeros(1), np.array([tree["nodes"][n].get("translation", [0, 0, 0])], float)
        turned = {n: node["name"].removesuffix(" facing") for n, node in enumerate(tree["nodes"]) if node.get("name", "").removesuffix(" facing") in self.ways and node["name"].endswith(" facing")}
        for n, name in turned.items():
            self.looks[name] = np.zeros(1), backs(np.array([tree["nodes"][n].get("rotation", [0, 0, 0, 1])], float))
        for motion in tree.get("animations", ()):
            for row in motion["channels"]:
                if row["target"].get("node") in moving and row["target"]["path"] == "translation":
                    sampler = motion["samplers"][row["sampler"]]
                    self.ways[moving[row["target"]["node"]]] = numbers_of(tree, body, sampler["input"])[:, 0].astype(float), numbers_of(tree, body, sampler["output"]).astype(float)
                elif row["target"].get("node") in turned and row["target"]["path"] == "rotation":
                    sampler = motion["samplers"][row["sampler"]]
                    self.looks[turned[row["target"]["node"]]] = numbers_of(tree, body, sampler["input"])[:, 0].astype(float), backs(numbers_of(tree, body, sampler["output"]).astype(float))
        self.beasts = {name: self.ways.pop(name) for name in beasts.values()}
        self.tree, self.body, self.walls, self.boxes, self.lines = tree, body, None, None, {}
        self.roots, self.sizes = {name: n for n, name in moving.items()}, {}

    # --- places
    def place(self, name, time):
        times, spots = self.ways.get(name) or self.beasts[name]
        return np.array([np.interp(time - self.start, times, spots[:, k]) for k in range(3)])

    def size(self, name, time):
        """(metres high, metres to the side) of the body that is seen at that second: who rides a dragon is not as small as an archer. MAN when the clip has no body for this name."""
        key = name, round(time)
        if key not in self.sizes:
            if name not in self.roots or not self.tree.get("skins"):
                self.sizes[key] = MAN
            else:
                spots = self.skin(self.roots[name], key[1] - self.start)
                self.sizes[key] = MAN if len(spots) < 9 else (min(max(float(np.percentile(spots[:, 1], 93)), MAN[0]), 7.0), min(max(float(np.percentile(np.hypot(spots[:, 0], spots[:, 2]), 60)), MAN[1]), 2.5))
        return self.sizes[key]

    def skin(self, root, second):
        """Some hundred places on the skin of a body, counted from where it stands."""
        tree, body = self.tree, self.body
        if not hasattr(self, "moves"):
            self.moves = {}
            for motion in tree.get("animations", ()):
                for row in motion["channels"]:
                    self.moves.setdefault(row["target"].get("node"), {})[row["target"]["path"]] = motion["samplers"][row["sampler"]]
        worn, todo = {}, [(k, np.eye(4)) for k in tree["nodes"][root].get("children", ())]
        parts = []
        while todo:
            n, above = todo.pop()
            node, own = tree["nodes"][n], {}
            for path, usual in (("translation", (0, 0, 0)), ("rotation", (0, 0, 0, 1)), ("scale", (1, 1, 1))):
                own[path] = np.array(node.get(path, usual), float)
                if path in self.moves.get(n, {}):
                    sampler = self.moves[n][path]
                    times = numbers_of(tree, body, sampler["input"])[:, 0]
                    own[path] = numbers_of(tree, body, sampler["output"])[max(int(np.searchsorted(times, second, "right")) - 1, 0)].astype(float)
            here = above @ (np.array(node["matrix"]).reshape(4, 4).T if "matrix" in node else placed(own["translation"], own["rotation"], own["scale"]))
            worn[n] = here
            if "mesh" in node and "skin" in node:
                parts.append(node)
            todo += [(k, here) for k in node.get("children", ())]
        out = [np.zeros((0, 3))]
        for node in parts:
            skin = tree["skins"][node["skin"]]
            if any(j not in worn for j in skin["joints"]):
                continue
            joints = np.stack([worn[j] @ b.reshape(4, 4).T for j, b in zip(skin["joints"], numbers_of(tree, body, skin["inverseBindMatrices"]))])
            for part in tree["meshes"][node["mesh"]]["primitives"]:
                has = part["attributes"]
                if "JOINTS_0" not in has:
                    continue
                spots = numbers_of(tree, body, has["POSITION"])
                every = slice(None, None, max(len(spots) // 300, 1))
                strong = numbers_of(tree, body, has["WEIGHTS_0"])[every].astype(float)
                bones = numbers_of(tree, body, has["JOINTS_0"])[every]
                of = joints[bones[np.arange(len(bones)), strong.argmax(1)]]                       # the bone that holds a place most is enough here
                found = np.einsum("nij,nj->ni", of[:, :3, :3], spots[every].astype(float)) + of[:, :3, 3]
                out.append(found[np.abs(np.linalg.det(of[:, :3, :3])) > 1e-4])                    # a part that is put away has no size
        return np.concatenate(out)

    def calm(self, name, time):
        """As the camera takes it: evened out, so that a leap does not jerk the picture."""
        times, spots = self.ways[name]
        return np.array([np.interp(time - self.start + SMOOTH, times, spots[:, k]) @ SHARE for k in range(3)])

    def head(self, name, time):
        """(place, ahead) of the eyes of a hero, evened out; render_clip.Body does the same with the bones."""
        back = math.radians(self.back(name, time - .3, time + .3))
        ahead = np.array([-math.sin(back), 0., -math.cos(back)])
        return self.calm(name, time) + (0, EYES[1], 0) + ahead * EYES[0], ahead

    def spot(self, names, time):
        return np.mean([self.calm(n, time) if isinstance(n, str) else np.array([n[0], n[2], -n[1]], float) for n in names], axis=0)

    # --- the camera
    def turn(self, rows):
        """Degrees that "facing" or "toward" adds to the yaw of these rows."""
        still = rows[0].get("freeze")
        if rows[0].get("facing"):
            return self.back(rows[0]["on"][0], *((still, still) if still is not None else (rows[0]["at"], rows[-1]["at"])))
        if not rows[0].get("toward"):
            return 0.0
        key = json.dumps([rows[0]["on"], rows[0]["toward"], rows[0]["at"], rows[-1]["at"], still])
        if key not in self.lines:
            middle = (rows[0]["at"] + rows[-1]["at"]) / 2 if still is None else still
            line = self.calm(rows[0]["toward"], middle) - self.spot(rows[0]["on"], middle)
            self.lines[key] = math.degrees(math.atan2(-line[0], -line[2]))
        return self.lines[key]

    def back(self, name, a, b):
        """The yaw of a camera behind this hero, by the way it looks from a to b on the whole; 0 when the clip does not say."""
        if name not in self.looks:
            return 0.0
        times, ways = self.looks[name]
        x, z = np.mean([[np.interp(t - self.start, times, ways[:, k]) for k in (0, 1)] for t in clock.spread(a, b)], axis=0)
        return math.degrees(math.atan2(x, z))

    def pose(self, rows, time, room=None):
        """{"place", "target", "fov", "roll"}, with "focus" and "fstop" where something is out of focus, of the camera of a shot at a match second. All rows are one move; those of cuts and eyes are not for this.
        room: what room() gives for the shot; the camera then comes nearer where a rock would be in its way, as the real one does."""
        ats, moment = [r["at"] for r in rows], clock.scene_time(rows, time)
        if rows[0].get("eyes"):
            place, ahead = self.head(rows[0]["eyes"], moment)
            points, now = clock.course(ats, time) if len(rows) > 1 else (None, 0)
            value = lambda key, usual: float(clock.along(points, [r.get(key, usual) for r in rows], now)) if len(rows) > 1 else rows[0].get(key, usual)
            if others := [n for n in rows[0].get("on", ()) if n != rows[0]["eyes"]]:
                away = self.spot(others, moment) + (0, value("lift", 1.2), 0) - place
                ahead = unit(ahead + (unit(away) - ahead) * min(max(float(np.linalg.norm(away)) - .7, 0), 1))
            return {"place": place, "target": place + turned(ahead, value("turn", 0), value("nod", 0)) * 5, "fov": value("fov", 75), "roll": 0.0}
        if len(rows) == 1:
            value = lambda key: rows[0].get(key, VALUES[key])
            target = self.spot(rows[0]["on"], moment)
        else:
            points, now = clock.course(ats, time)
            value = lambda key: clock.along(points, [r.get(key, VALUES[key]) for r in rows], now)
            known = {str(r["on"]): r["on"] for r in rows}        # a hand that trembles has many rows, all round the same heroes
            known = {who: self.spot(on, moment) for who, on in known.items()}
            spots = [known[str(r["on"])] for r in rows]
            target = np.array([clock.along(points, [s[k] for s in spots], now) for k in range(3)])
        target = target + (value("side"), value("lift"), -value("ahead"))
        yaw, pitch = math.radians(value("yaw") + self.turn(rows)), math.radians(value("pitch"))
        away = np.array([math.sin(yaw) * math.cos(pitch), math.sin(pitch), math.cos(yaw) * math.cos(pitch)])
        place = target + away * value("distance") * (float(np.interp(time, *room)) if room else 1)
        out = {"place": self.lifted(place) if room else place, "target": target, "fov": value("fov"), "roll": value("roll")}
        if rows[0].get("fstop"):
            ahead = unit(out["target"] - out["place"])
            sharp = [max(float((self.calm(f, moment) + (0, 1.2, 0) - out["place"]) @ ahead), .5) if isinstance(f, str) else f for f in (r.get("focus", r.get("distance", 20)) for r in rows)]
            out.update(focus=clock.along(points, sharp, now) if len(rows) > 1 else sharp[0], fstop=rows[0]["fstop"])
        return out

    @staticmethod
    def seen(pose, spot, aspect):
        """[x, y, distance] of a place in the picture, shares from the left and the top; the first two are None behind the camera."""
        ahead, right, up = frame_of(pose)
        v = np.asarray(spot, float) - pose["place"]
        far, wide = float(v @ ahead), math.tan(math.radians(pose["fov"]) / 2)
        return [None, None, far] if far < .05 else [.5 + float(v @ right) / far / wide / 2, .5 - float(v @ up) / far / wide * aspect / 2, far]

    # --- what is wrong with a camera
    def stones(self):
        """Triangles of the map, three corners each."""
        if self.walls is None:
            tree, parts = self.tree, []
            art = next((n for n, node in enumerate(tree["nodes"]) if node.get("name", "").startswith("Map art")), None)
            todo = [(art, np.eye(4))] if art is not None else []
            while todo:
                n, above = todo.pop()
                node = tree["nodes"][n]
                here = above @ (np.array(node["matrix"]).reshape(4, 4).T if "matrix" in node else placed(node.get("translation", (0, 0, 0)), node.get("rotation", (0, 0, 0, 1)), node.get("scale", (1, 1, 1))))
                name = node.get("name", "")
                for part in tree["meshes"][node["mesh"]]["primitives"] if "mesh" in node and "River" not in name and "Fog" not in name else ():
                    spots = numbers_of(tree, self.body, part["attributes"]["POSITION"]) @ here[:3, :3].T + here[:3, 3]
                    order = numbers_of(tree, self.body, part["indices"])[:, 0] if "indices" in part else np.arange(len(spots))
                    parts.append(spots[order].reshape(-1, 3, 3))
                todo += [(k, here) for k in node.get("children", ())]
            self.walls = np.concatenate(parts) if parts else np.zeros((0, 3, 3))
        return self.walls

    def about(self, spot, reach):
        """The triangles that come within reach of a place; those of the last question are kept, because the next one is mostly close by."""
        kept = getattr(self, "near", None)
        if kept is None or np.linalg.norm(kept[0] - spot) + reach > kept[1]:
            stones, wide = self.stones(), reach + 6
            if self.boxes is None or len(self.boxes[0]) != len(stones):
                self.boxes = stones.min(1), stones.max(1)
                flat = np.floor((self.boxes[0] + self.boxes[1])[:, [0, 2]] / 2 / CELL).astype(int)
                large = (self.boxes[1] - self.boxes[0])[:, [0, 2]].max(1) > CELL
                order = np.lexsort((flat[:, 1], flat[:, 0]))
                order = order[~large[order]]
                cells, first = np.unique(flat[order], axis=0, return_index=True)
                self.cells = {tuple(c): part for c, part in zip(cells.tolist(), np.split(order, first[1:]))}, np.nonzero(large)[0]
            (x0, z0), (x1, z1) = (np.floor((np.array([spot[0], spot[2]]) + side * (wide + CELL / 2)) / CELL).astype(int) for side in (-1, 1))
            some = np.concatenate([self.cells[1], *(self.cells[0][c] for x in range(x0, x1 + 1) for z in range(z0, z1 + 1) if (c := (x, z)) in self.cells[0])])
            low, high = self.boxes[0][some], self.boxes[1][some]
            close = (np.maximum(np.maximum(low - spot, spot - high), 0) ** 2).sum(1) < wide ** 2
            low, high = low[close], high[close]
            self.near = kept = np.array(spot), wide, stones[some[close]], (low + high) / 2, np.linalg.norm(high - low, axis=1) / 2
        return kept[2]

    def strikes(self, start, way, far):
        """Metres from start along way (of length 1) to the first stone, or None within far."""
        a, b, c = self.about(start + way * far / 2, far / 2 + .1).transpose(1, 0, 2)
        ab, ac, s = b - a, c - a, start - a
        h, q = np.cross(way, ac), np.cross(s, ab)
        flat = (ab * h).sum(1)
        flat[np.abs(flat) < 1e-9] = np.nan
        u, v, t = (s * h).sum(1) / flat, (q @ way) / flat, (ac * q).sum(1) / flat
        with np.errstate(invalid="ignore"):
            hit = t[(u >= 0) & (v >= 0) & (u + v <= 1) & (t >= 0) & (t <= far)]
        return float(hit.min()) if len(hit) else None

    def free(self, target, place):
        """How much of the way from the target to the camera is free, 0..1."""
        way = place - target
        far, way = float(np.linalg.norm(way)), unit(way)
        skip = min(BODY, far * .5)
        hit = self.strikes(target + way * skip, way, far - skip + ROOM)
        return 1.0 if hit is None else max((skip + hit - ROOM) / far, LEAST)

    def lifted(self, place):
        """The camera, raised out of the ground."""
        hit = self.strikes(place + (0, 1.2, 0), np.array([0., -1, 0]), 1.2 + ROOM)
        return place if hit is None else np.array([place[0], place[1] + 1.2 - hit + ROOM, place[2]])

    def room(self, rows, span, step=1 / 15, fps=30):
        """(times, shares): how near the camera has to come, evened out over the time as Director.survey does it."""
        times = np.linspace(*span, max(2, round((span[1] - span[0]) / step) + 1))
        if rows[0].get("eyes"):
            return times, np.ones(len(times))
        poses = [self.pose(rows, t) for t in times]
        free, wide = [self.free(p["target"], p["place"]) for p in poses], (times[-1] - times[0]) / (len(times) - 1)
        if min(free) == 1:
            return times, np.ones(len(times))
        near = lambda rows, k, span: rows[max(0, k - span):k + span + 1]
        least = [min(near(free, k, round(12 / fps / wide))) for k in range(len(times))]
        return times, np.array([np.mean(near(least, k, round(10 / fps / wide))) for k in range(len(times))])

    def check(self, rows, span, aspect, room=None):
        """What is wrong first: ["near", share of the shot, how near the camera comes], ["out", share, name], ["hid", share, name] by grass or stones,
        or ["front", share, name] by another hero; None when all is well."""
        room = room or self.room(rows, span)
        if rows[0].get("eyes"):
            return None
        if room[1].min() < .75:
            k = int(room[1].argmin())
            return ["near", k / (len(room[1]) - 1), round(float(room[1][k]), 2)]
        for share in (0, .5, 1):
            time = span[0] + (span[1] - span[0]) * share
            pose, time = self.pose(rows, time, room), clock.scene_time(rows, time)
            for name in rows[0]["on"]:
                x, y, _ = self.seen(pose, self.place(name, time) + (0, 1, 0), aspect) if isinstance(name, str) else (.5, .5, 1)
                if x is None or not .03 < x < .97 or not .03 < y < .97:
                    return ["out", share, name]
        for share in (0, .25, .5, .75, 1):
            time = span[0] + (span[1] - span[0]) * share
            pose, time = self.pose(rows, time, room), clock.scene_time(rows, time)
            for name in rows[0]["on"]:
                if isinstance(name, str) and self.hidden(pose, name, time) >= HIDDEN:
                    return ["hid", share, name]
                if isinstance(name, str) and self.fronted(pose, name, time) >= HIDDEN:
                    return ["front", share, name]
        return None

    def hidden(self, pose, name, time):
        """How much of a hero grass and stones cover, 0..1: twelve places on the body, seen from the camera. room() leaves out what stands close to a hero."""
        return float(self.struck(pose["place"], self.marks(pose, name, time), .3).mean())

    def marks(self, pose, name, time):
        """Twelve places on a body, as the camera sees it."""
        foot, right, high = self.place(name, time), unit(np.cross(unit(pose["target"] - pose["place"]), (0, 1, 0))), self.size(name, time)[0] / MAN[0]
        return np.array([foot + (0, up * high, 0) + right * side for up in (.4, .8, 1.2, 1.6) for side in (-.3, 0, .3)])

    def struck(self, start, spots, short):
        """Whether a stone lies between a place and each of these spots, which are close together; what is nearer to a spot than short does not count."""
        ways = spots - start
        far = np.maximum(np.linalg.norm(ways, axis=1), short + .01)
        middle, long = spots.mean(0) - start, float(far.max())
        some = self.about(start + middle / 2, long / 2 + 1)
        line, centre, wide = unit(middle), self.near[3] - start, self.near[4] + 1.1                # only what comes near the bundle of looks
        along = np.clip(centre @ line, 0, long)
        some = some[((centre - along[:, None] * line) ** 2).sum(1) < wide ** 2]
        if not len(some):
            return np.zeros(len(spots), bool)
        a, ab, ac = some[:, 0], some[:, 1] - some[:, 0], some[:, 2] - some[:, 0]
        rays, s = ways / far[:, None], start - a
        h, q = np.cross(rays[:, None], ac[None]), np.cross(s, ab)
        flat = (ab[None] * h).sum(2)
        flat[np.abs(flat) < 1e-9] = np.nan
        with np.errstate(invalid="ignore"):
            u, v, t = (s[None] * h).sum(2) / flat, rays @ q.T / flat, (ac * q).sum(1)[None] / flat
            return ((u >= 0) & (v >= 0) & (u + v <= 1) & (t >= 0) & (t <= (far - short)[:, None])).any(1)

    def fronted(self, pose, name, time):
        """How much of a hero other heroes cover, 0..1: the same twelve places; a hero counts as a post as high and wide as its body, and so does a dragon."""
        far = np.linalg.norm(self.place(name, time) - pose["place"]) + 1
        others = [(v, *self.size(n, time)) for n in self.ways if n != name and np.linalg.norm((v := self.place(n, time)) - pose["place"]) < far]
        for n in self.beasts:
            v = self.place(n, time)
            away = np.linalg.norm(v - pose["place"])
            if away < far and (body := self.size(n, time))[0] > MAN[0]:
                if away < body[1] + 1.5 and pose["place"][1] < v[1] + body[0]:
                    return 1.0                           # the camera stands in the dragon
                others.append((v, *body))
        if not others:
            return 0.0
        spots, hit = self.marks(pose, name, time), 0
        for spot in spots:
            way = spot - pose["place"]
            flat = float(way[0] ** 2 + way[2] ** 2)
            for post, high, wide in others:              # where the look passes the post closest, seen from above
                v = post - pose["place"]
                k = (v[0] * way[0] + v[2] * way[2]) / max(flat, 1e-9)
                if 0 < k < 1 - .7 / max(flat ** .5, .8) and math.hypot(v[0] - way[0] * k, v[2] - way[2] * k) < min(wide, 1.2) and post[1] < pose["place"][1] + way[1] * k < post[1] + high:
                    hit += 1
                    break
        return hit / len(spots)

    # --- pulling a point of the path
    def numbers(self, rows, k, time, place):
        """{"yaw", "pitch", "distance"} for row k to stand at a place at that second, within what is allowed; the yaw stays on the side it was."""
        lift, old = rows[k].get("lift", VALUES["lift"]), rows[k].get("yaw", 0.0)
        v = np.asarray(place, float) - self.spot(rows[k]["on"], time) - (rows[k].get("side", 0), lift, -rows[k].get("ahead", 0))
        far = max(float(np.linalg.norm(v)), 1e-6)
        yaw = math.degrees(math.atan2(v[0], v[2])) - self.turn(rows)
        yaw += round((old - yaw) / 360) * 360
        within = lambda key, value: round(min(max(value, LIMITS[key][0]), LIMITS[key][1]), 1)
        return {"yaw": round(yaw, 1), "pitch": within("pitch", math.degrees(math.asin(min(max(v[1] / far, -1), 1)))), "distance": within("distance", far)}

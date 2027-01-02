"""The light 3D scene of a clip, and light pictures of every shot, so that a film can be cut before Unreal has rendered it.

    python -m aov.studio.light film.json [--fresh]      draws every shot that is not rendered yet and writes <film>.light/raw.json

raw.json is what film_raw.py writes, only that each clip points to the finished pictures where they are there and show what film.json says, and to light
ones otherwise: no effects, no real light, the same camera to the picture. film_edit.py, film_post.py and the window take it as it is.
Needs PySide6. "PICTURE 12/300" is printed while it draws.

Qt's loader takes the numbers of an animation for floats whatever the file says, and the export keeps rotations as 16 bits. It also finds the bones of a
body by their names, which all heroes share. So light() writes the numbers out and makes every name the only one of its kind, once per clip, in a copy
beside the .glb. The file itself stays as it is; Blender and Unreal read it well.
It also knows no steps: a body that is there and then gone (scale 1, then 0) would shrink all the while. So every step gets a second key just before it.
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import struct
import sys
import tempfile
import threading

import numpy as np

from aov.studio.stage import clock, numbers_of

KINDS = {5120: (np.int8, 127), 5121: (np.uint8, 255), 5122: (np.int16, 32767), 5123: (np.uint16, 65535)}
FPS, SMALL = 30, 960 * 540                # of light pictures; points in one
MADE, JUMP, NOTHING = "aov light 3", 1e-3, 1e-4      # written into every copy, so that older ones are made anew; seconds a step takes; metres nobody sees
SKIES = {None: ("#93a4b4", "#ffffff", 60, 210), "frost": ("#b9d3e6", "#b6d6f4", 26, 120), "ember": ("#b0602f", "#ffb283", 28, 130), "night": ("#182544", "#7f97d8", 24, 110),
         "bloom": ("#e2bcc6", "#f6c9d3", 30, 130), "gold": ("#c79a4c", "#ffe0a0", 30, 140)}                  # colour of the sky, of everything, where the haze begins and ends


def steps(times, rows):
    """The keys of a track that jumps, for a player that only goes evenly from key to key."""
    gaps = np.diff(times)
    at = np.stack([times[1:] - np.minimum(JUMP, gaps / 2), times[1:]], 1).reshape(-1)
    return np.concatenate([times[:1], at]).astype(np.float32), np.concatenate([rows[:1], np.stack([rows[:-1], rows[1:]], 1).reshape(-1, rows.shape[1])]).astype(np.float32)


def held(rows):
    """The values of a track, the last one of every rest moved by next to nothing: Qt's loader leaves out a key that equals the one before it, even when
    the next one differs, and what stood still and then moved would creep all the while."""
    rows = np.array(rows, np.float32)
    rest = (np.abs(np.diff(rows, axis=0)) <= NOTHING * np.maximum(np.abs(rows[1:]), 1) / 2).all(1)       # rest[k]: key k + 1 is like key k
    last = np.flatnonzero(rest[:-1] & ~rest[1:]) + 1
    rows[last] += (NOTHING * np.maximum(np.abs(rows[last]), 1)).astype(np.float32)
    return rows


def rewritten(data):
    """The bytes of a .glb whose animations hold floats only, no steps and no key Qt would leave out, and whose nodes have names of their own."""
    size = struct.unpack_from("<I", data, 12)[0]
    tree, body = json.loads(data[20:20 + size]), bytearray(data[28 + size:28 + size + struct.unpack_from("<I", data, 20 + size)[0]])
    whole, done = bytes(body), {}

    def added(rows, kind):
        body.extend(b"\0" * (-len(body) % 4))
        tree["bufferViews"].append({"buffer": 0, "byteOffset": len(body), "byteLength": rows.nbytes})
        body.extend(rows.tobytes())
        ends = {"min": [float(rows.min())], "max": [float(rows.max())]} if kind == "SCALAR" else {}
        tree["accessors"].append({"bufferView": len(tree["bufferViews"]) - 1, "componentType": 5126, "count": len(rows), "type": kind, **ends})
        return len(tree["accessors"]) - 1
    for sampler in [s for a in tree.get("animations", ()) for s in a["samplers"]]:
        jumps, key = sampler.get("interpolation") == "STEP", (sampler["input"], sampler["output"], sampler.get("interpolation"))
        if key not in done:
            row = tree["accessors"][sampler["output"]]
            times, rows = numbers_of(tree, whole, sampler["input"])[:, 0], numbers_of(tree, whole, sampler["output"]).astype(np.float32) / KINDS.get(row["componentType"], (0, 1))[1]
            if jumps:
                times, rows = steps(times.astype(float), rows)
            done[key] = added(times, "SCALAR") if jumps else sampler["input"], added(held(rows), row["type"])
        sampler.update(input=done[key][0], output=done[key][1], interpolation="LINEAR")
    known = set()
    for n, node in enumerate(tree["nodes"]):
        name = node.get("name", "")
        if not name or name in known:
            node["name"] = f"{name}~{n}"                 # the first of a name keeps it: "Errol tracking root" is looked for later
        known.add(node["name"])
    body.extend(b"\0" * (-len(body) % 4))
    tree["buffers"][0]["byteLength"] = len(body)
    tree = {"asset": {**tree["asset"], "generator": MADE}, **{k: v for k, v in tree.items() if k != "asset"}}      # in front, where light() looks for it
    text = json.dumps(tree, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    return struct.pack("<4sII", b"glTF", 2, 28 + len(text) + len(body)) + struct.pack("<I4s", len(text), b"JSON") + text + struct.pack("<I4s", len(body), b"BIN\0") + body


def start_of(file, size=300):
    with open(file, "rb") as f:
        return f.read(size)


def light(glb):
    """The path of the copy for the window; it is made when it is missing, older than the clip or made by an older light.py."""
    glb = Path(glb)
    copy = glb.with_suffix(".light.glb")
    if not copy.exists() or copy.stat().st_mtime < glb.stat().st_mtime or MADE.encode() not in start_of(copy):
        half = copy.with_suffix(f".{os.getpid()}-{threading.get_ident()}.part")          # the window and a command may both be at it
        try:
            half.write_bytes(rewritten(glb.read_bytes()))
            half.replace(copy)
        finally:
            half.unlink(missing_ok=True)
    return copy


def below(top):
    """Everything under a QObject but the keys of its movements: a clip has about a million of them, and Python would make an object for each."""
    out, todo = [], [top]
    while todo:
        for one in todo.pop().children():
            out.append(one)
            if one.metaObject().className() != "QQuickKeyframeGroup":
                todo.append(one)
    return out


class Theatre:
    """A Scene.qml and its World.qml with a clip in it: what time it is there, how it is tinted, where its camera stands."""

    def __init__(self, view, world):
        from PySide6.QtCore import QObject
        self.view, self.world = view, world               # kept, or PySide drops their children with them
        self.loader, self.eye = world.findChild(QObject, "loader"), view.findChild(QObject, "eye")
        self.clip = self.stage = self.line = self.made = None        # made: when the file of the clip was written

    def holds(self, glb):
        """Whether this clip is on the stage as its file is now; a clip that was exported again has the same name."""
        return self.clip == str(glb) and self.made == Path(glb).stat().st_mtime

    def open(self, glb):
        from PySide6.QtCore import QUrl
        from aov.studio.stage import Stage
        if self.holds(glb):
            return
        self.made, self.stage = Path(glb).stat().st_mtime, Stage(glb)
        self.loader.setProperty("source", QUrl())        # the loader does nothing when the name stays
        self.loader.setProperty("source", QUrl.fromLocalFile(str(light(glb))))
        self.clip, parts = None, below(self.loader)      # not before all of it is there
        of = lambda kind: [p for p in parts if p.metaObject().className() == kind]
        for motion in of("QQuickTimelineAnimation"):
            motion.setProperty("running", False)
        self.line = next(iter(of("QQuickTimeline")), None)
        if not self.line:
            raise ValueError(self.loader.property("errorString") or "nothing moves in this clip")
        self.paints = [(m, m.property("baseColor")) for m in of("QQuick3DPrincipledMaterial")]
        self.clip = str(glb)
        self.theme(None)

    def theme(self, name):
        from PySide6.QtGui import QColor
        sky, tint, near, far = SKIES.get(name, SKIES[None])
        for key, value in (("sky", QColor(sky)), ("near", near), ("far", far)):
            self.view.setProperty(key, value)
        tint = QColor(tint)
        for paint, own in self.paints:
            paint.setProperty("baseColor", QColor.fromRgbF(own.redF() * tint.redF(), own.greenF() * tint.greenF(), own.blueF() * tint.blueF(), own.alphaF()))

    def at(self, second):
        self.line.setProperty("currentFrame", max((second - self.stage.start) * 1000, 0))

    def focus(self, pose):
        """What is sharp in the big picture; nothing is blurred without "fstop"."""
        soft = pose.get("fstop")
        self.view.setProperty("sharp", float(pose["focus"]) if soft else 0.0)
        if soft:
            lens = .018 / math.tan(math.radians(pose["fov"]) / 2)
            self.view.setProperty("soft", min(lens ** 2 / soft / pose["focus"] / .036, .12))         # share of the picture a point far away is smeared over

    @staticmethod
    def aim(eye, pose):
        """Puts a PerspectiveCamera where a pose of stage.py says."""
        from PySide6.QtGui import QQuaternion, QVector3D
        from aov.studio.stage import frame_of
        ahead, _, up = (QVector3D(*(float(n) for n in v)) for v in frame_of(pose))
        eye.setProperty("position", QVector3D(*(float(v) for v in pose["place"])))
        eye.setProperty("rotation", QQuaternion.fromDirection(-ahead, up))
        eye.setProperty("fieldOfView", float(pose["fov"]))


# --- light pictures of a film
def home(film):
    return film["root"].with_suffix(".light")


def axes(pose):
    """The camera as bake_unreal.py writes it, in Blender's directions."""
    from aov.studio.stage import frame_of
    ahead, right, up = frame_of(pose)
    turned = lambda v: [round(float(n), 5) for n in (v[0], -v[2], v[1])]
    return {"place": turned(pose["place"]), "right": turned(right), "up": turned(up), "ahead": turned(ahead), "fov": pose["fov"]}


def crowd(stage, pose, time, size):
    """people.json of one picture: [x, y, width of a metre, distance, x, y, z] of every hero near the camera."""
    out, wide = {}, math.tan(math.radians(pose["fov"]) / 2)
    for name in stage.ways:
        spot = stage.calm(name, time)
        x, y, far = stage.seen(pose, spot + (0, 1.1, 0), size[0] / size[1])
        if abs(far) < 60:
            seen = [round(x, 4), round(y, 4), round(.5 / max(far, .5) / wide, 5)] if x is not None and far > .3 else [None] * 3
            out[name] = [*seen, round(far, 3), round(float(spot[0]), 3), round(float(-spot[2]), 3), round(float(spot[1]), 3)]
    return out


def theme_name(film, shot):
    own = shot.get("theme", film.get("theme"))
    return own if isinstance(own, str) else own.get("use") if isinstance(own, dict) else None


def seconds(shot, fps=FPS):
    a, b = shot["span"]
    return [a + n / fps for n in range(max(1, math.ceil((b - a) * fps - 1e-6)))]


def no_card(_, text):
    """Ends the command with Qt's words. Unheard, Qt shows them in a box of its own on Windows and the command waits for somebody to click it away."""
    print(text, file=sys.stderr, flush=True)
    os._exit(1)


def hall(size):
    """(app, view, Theatre) without a screen."""
    if sys.platform not in ("win32", "darwin"):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        os.environ.setdefault("QSG_RHI_BACKEND", "opengl")
    else:                                                # Qt's offscreen has no OpenGL there: a window nobody sees, drawn by Direct3D or Metal
        os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "0")          # a point is a pixel, whatever the screen is set to
    os.environ.setdefault("QT_QUICK_BACKEND", "rhi")
    from PySide6.QtCore import Qt, QUrl
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQuick import QQuickView
    app = QGuiApplication.instance() or QGuiApplication(["light"])
    view = QQuickView(QUrl.fromLocalFile(str(Path(__file__).with_name("ui") / "Alone.qml")))
    if view.errors():
        raise RuntimeError(view.errors()[0].toString())
    view.sceneGraphError.connect(no_card)
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.resize(*size)
    if app.platformName() != "offscreen":
        kind = Qt.WindowType
        view.setFlags(kind.Tool | kind.FramelessWindowHint | kind.WindowDoesNotAcceptFocus | kind.WindowTransparentForInput)
        view.setOpacity(0)
    view.show()
    from PySide6.QtCore import QObject
    root = view.rootObject()
    return app, view, Theatre(root.findChild(QObject, "scene"), root.findChild(QObject, "world"))


def untouched(data):
    """The bytes of a .glb with the map as it is before a match: every tower stands, and nobody walks on it."""
    size = struct.unpack_from("<I", data, 12)[0]
    tree, rest = json.loads(data[20:20 + size]), data[20 + size:]
    walkers = {c["target"].get("node") for a in tree.pop("animations", ()) for c in a["channels"] if c["target"]["path"] == "translation"}
    for scene in tree["scenes"]:
        scene["nodes"] = [n for n in scene["nodes"] if n not in walkers]
    for node in tree["nodes"]:
        if (node.get("extras") or {}).get("kind") in ("tower", "crystal") and not any(node.get("scale", [1])):
            node["scale"] = [1, 1, 1]                    # what fell before the clip was exported without a size; all of them have this one
    text = json.dumps(tree, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    return struct.pack("<4sII", b"glTF", 2, 20 + len(text) + len(rest)) + struct.pack("<I4s", len(text), b"JSON") + text + rest


def chart(glb, target, side=1400):
    """The map of a clip from straight above, as it is before a match: 128 metres each way, west on the left, north up."""
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QImage
    app, view, theatre = hall([side, side])
    with tempfile.TemporaryDirectory() as folder:
        empty = Path(folder) / "map.glb"
        empty.write_bytes(untouched(Path(glb).read_bytes()))
        theatre.loader.setProperty("source", QUrl.fromLocalFile(str(empty)))
        if not below(theatre.loader):                    # its errorString is "Success!" when all is well
            raise ValueError(theatre.loader.property("errorString"))
        theatre.paints = []
        theatre.theme(None)
        app.processEvents()
    root = view.rootObject()
    root.setProperty("flat", True)
    app.processEvents()
    Path(target).parent.mkdir(parents=True, exist_ok=True)
    view.grabWindow().convertToFormat(QImage.Format.Format_RGB888).save(str(target), quality=90)
    view.close()
    return target


def draw(film, shots, say=print):
    """Light pictures of these raw shots (film_raw.raw_shot), as fast as they can be drawn."""
    from PySide6.QtGui import QImage
    share = min(1.0, (SMALL / (film["size"][0] * film["size"][1])) ** .5)
    size = [2 * round(v * share / 2) for v in film["size"]]
    app, view, theatre = hall(size)
    done, whole = 0, sum(len(seconds(s)) for s in shots)
    for shot in shots:
        theatre.open(Path(film["folder"]).expanduser() / f"{shot['clip']}.glb")
        app.processEvents()
        theatre.theme(theme_name(film, shot))
        folder, stage, times = home(film) / shot["of"], theatre.stage, seconds(shot)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "stamp").unlink(missing_ok=True)
        for old in folder.glob("*.jpg"):
            old.unlink()
        room, rows, people = stage.room(shot["camera"], shot["span"]), [], []
        for n, time in enumerate(times):
            pose, time = stage.pose(shot["camera"], time, room), clock.scene_time(shot["camera"], time)
            theatre.at(time)
            theatre.aim(theatre.eye, pose)
            theatre.focus(pose)
            picture = view.grabWindow()
            if picture.width() != size[0]:
                picture = picture.scaled(*size)
            picture.convertToFormat(QImage.Format.Format_RGB888).save(str(folder / f"{n:05d}.jpg"), quality=90)
            rows.append(axes(pose))
            people.append(crowd(stage, pose, time, film["size"]))
            done += 1
            say(f"PICTURE {done}/{whole}")
        (folder / "shot.json").write_text(json.dumps({"fps": FPS, "count": len(times), "size": size, "camera": rows}))
        (folder / "people.json").write_text(json.dumps({"rows": people, "hidden": {}}))
        (folder / "times.json").write_text(json.dumps({"fps": FPS, "times": [round(clock.scene_time(shot["camera"], t) - stage.start, 5) for t in times], "window_start": stage.start}))
        (folder / "stamp").write_text(stamp(film, shot))
    view.close()


def stamp(film, shot):
    glb = Path(film["folder"]).expanduser() / f"{shot['clip']}.glb"
    return hashlib.sha1(json.dumps([shot["camera"], shot["span"], theme_name(film, shot), film["size"], glb.stat().st_mtime, MADE]).encode()).hexdigest()


def gather(path, fresh=False, say=print):
    """Writes <film>.light/raw.json and returns its path; draws what is missing."""
    from aov.replay.replay_motion import TICK  # noqa: F401 (a clear message early when the lab is not there)
    from aov.scene.film import load
    from aov.scene.film_hand import owned
    from aov.scene.film_raw import marks, raw_film
    from aov.scene.film_unreal import as_wished
    from aov.scene.health_bars import hero_names
    from aov.scene.match_sound import open_match
    film = load(path)
    raw, shots, todo, told = raw_film(film), [], [], {s["name"]: s for s in film["shots"]}
    for shot in raw["shots"]:
        if not fresh and (mine := owned(told[shot["of"]], shot)):
            shots.append(mine)
            continue
        glb = Path(film["folder"]).expanduser() / f"{shot['clip']}.glb"
        if not glb.exists():
            raise SystemExit(f"no 3D scene {glb.name}: export it first (python -m aov.scene.export_match ... --format glb)")
        if not fresh and as_wished(raw, shot):
            shots.append(shot)
            continue
        kept = home(film) / shot["of"] / "stamp"
        if not kept.exists() or kept.read_text() != stamp(film, shot):
            todo.append(shot)
        shots.append({**shot, "fps": FPS, "folder": str(home(film) / shot["of"])})
    if todo:
        draw(film, todo, say)
    track, roster = open_match(film["match"])
    clips, found = marks(raw, shots, track.kills(), hero_names(roster), track)
    for clip, shot in zip(clips, shots):
        if "folder" in shot and not shot.get("own"):
            clip["light"] = True
    keep, target = {k: film[k] for k in ("style", "match") if k in film}, home(film) / "raw.json"
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps({"film": str(film["file"]), "fps": film["fps"], "size": film["size"], "seed": film.get("title", "film"), **keep, "clips": clips, "marks": found}, ensure_ascii=False, indent=1))
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("film", type=Path, help="film.json; with --map a .glb")
    parser.add_argument("--map", type=Path, metavar="JPG", help="instead: the map of a clip from above")
    parser.add_argument("--fresh", action="store_true", help="light pictures also for shots that are rendered")
    args = parser.parse_args()
    print(chart(args.film, args.map) if args.map else gather(args.film, args.fresh, lambda line: print(line, flush=True)))
    sys.stdout.flush()
    os._exit(0)                                          # the graphics driver may take its time to leave


if __name__ == "__main__":
    main()

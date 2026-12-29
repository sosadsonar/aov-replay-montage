"""The shots of a film: which camera, from when to when, in which light. What is chosen goes into film.json at once and can be taken back.

The 3D views, the path drawn over them and the numbers all come from here; the window only says where the mouse is. stage.py does the maths.
"""
import copy
import hashlib
import json
from pathlib import Path
import threading
import time

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
from PySide6.QtGui import QPainter
from PySide6.QtQuick import QQuickPaintedItem

from aov.core.words import ready_made
from aov.studio.art import face
from aov.studio import camera as moves, templates, way as ways
from aov.studio.aim import aimed
from aov.studio.stage import EXTRA, KEYS, LIMITS, MOST, VALUES, Stage, clock

STILL = 6.0                               # seconds a moment can stand still
LEAST, STEP, BESIDE = .4, 1 / 30, 3.0     # seconds: the shortest shot, one picture, how far beside a shot one can look
TURN = 0.0, 30.0, 1.0
WORDS = {templates.NOBODY: "shots.move_alone", templates.SCENE: "shots.move_scene"}       # what the window says instead, from locales/


def tunable(shot):
    """Whether the camera of a shot is one move round heroes, which is what this screen can change."""
    rows = shot.get("camera") or []
    return "clip" in shot and "span" in shot and len(rows) > 1 and not any(r.get("eyes") and not shot.get("move") or r.get("cut") for r in rows) and all(r.get("on") and all(isinstance(n, str) for n in r["on"]) for r in rows)


class Takes(QObject):
    changed, looked, settled, loaded, tasted = (Signal() for _ in range(5))
    viewed = Signal(str)                                 # a ready-made angle has been found for the shot looked at
    found_ = Signal(int, str, object)

    def __init__(self, work, parent=None):
        super().__init__(parent)
        self.work, self.file, self.film, self.first = work, None, {"shots": []}, {}
        self.name, self.w, self.end, self.path, self.three, self.turn = "", 0.0, 0, False, False, TURN
        self.past, self.future, self.tag, self.at = [], [], None, 0.0
        self.theatre, self.small, self.others, self.stages, self.big_size, self.small_size = None, None, [], {}, (16, 9), (16, 9)
        self.way = self.seat = self.room = self.hand = self._bad = None
        self.standings = {}                              # where the camera stands in each of them
        self.tries = {}                                  # rows of the moves that were tried on a shot
        self.signs, self.skins, self.busy_, self.theme_, self.stamp = {}, {}, False, "?", 0.0
        self.beat = QTimer(self, interval=16, timeout=self.on_beat)
        self.rest = QTimer(self, interval=260, singleShot=True, timeout=self.settle)     # looked for only when the hand rests
        self.kick = QTimer(self, interval=40, singleShot=True, timeout=self.again_)
        self.late = QTimer(self, interval=500, singleShot=True, timeout=self.save)
        self.tick = 0.0
        self.angles_, self.book, self.asked, self.quiet, self.thread_ = {}, {}, 0, {}, None       # rows of the ready-made angles here, and of other shots; which question they answer; stages of the thread that looks for them
        self.halls = {}                                  # where rocks push the camera of a shot, by what it depends on
        self.found_.connect(self.on_found)
        self.chose.connect(self.on_chose)

    # --- the film
    def open(self, file):
        self.save()
        self.file, self.film = Path(file), json.loads(Path(file).read_text(encoding="utf-8"))
        if any("camera" not in s and "scene" in s for s in self.film["shots"]) or "scenes" in self.film:
            from aov.scene.film_script import expand
            self.film = expand(self.film)
        self.film["shots"] = [templates.healed(s) for s in self.film["shots"]]
        self.stamp = self.file.stat().st_mtime
        self.first = {s["name"]: copy.deepcopy(s) for s in self.film["shots"]}
        self.suggest()
        self.past, self.future, self.tag, self.stages, self.signs, self.halls, self.book = [], [], None, {}, {}, {}, {}
        self.name = next((s["name"] for s in self.film["shots"] if tunable(s)), self.film["shots"][0]["name"] if self.film["shots"] else "")
        self.w, self.end, self.seat, self.turn = 0.0, 0, None, TURN
        self.changed.emit()
        self.again()

    def suggest(self):
        """What the recipes propose for the shots of this film, to go back to; other shots go back to what they were when the film was opened."""
        told = self.work.told.get(str(self.film.get("match")))
        numbers = list(dict.fromkeys(s["fight"] for s in self.film["shots"] if "fight" in s))
        self.skins = {h["name"]: h["skin"] or 0 for h in told["heroes"]} if told else {}
        planned = self.film.get("plan")
        if told and numbers and planned:                 # a film from before the shots were chosen by what happens goes back to its own
            from aov.scene.film_shots import film
            now = {s["name"]: s for s in self.film["shots"]}
            for hero in (self.film.get("cast", {}).get("hero"), None):
                try:
                    told_ = [s for s in film(self.film["match"], told, numbers, hero=hero, **planned)["shots"] if s["name"] in self.first]
                    self.first.update({s["name"]: s for s in told_ if s["clip"] == now.get(s["name"], s).get("clip")})        # another clip holds other seconds
                    break
                except ValueError:
                    continue
        for shot in self.film["shots"]:
            name = shot["name"]
            if shot.get("aim") and "span" in self.first.get(name, {}):
                rows, (a, b) = copy.deepcopy(shot["aim"]), self.first[name]["span"]
                start, long = rows[0]["at"], max(rows[-1]["at"] - rows[0]["at"], 1e-6)
                for row in rows:
                    row["at"] = round(a + (row["at"] - start) / long * (b - a), 3)
                self.first[name] = {**self.first[name], "camera": rows, "aim": copy.deepcopy(shot["aim"])}

    def renew(self, key):
        """Reads one word of every shot again, which a command has written meanwhile; the next save must not undo it."""
        now = {s["name"]: s.get(key) for s in json.loads(self.file.read_text(encoding="utf-8")).get("shots", ())}
        for shot in self.film["shots"]:
            if now.get(shot["name"]) is None:
                shot.pop(key, None)
            else:
                shot[key] = now[shot["name"]]

    def save(self):
        """Only the shots and the size: the rest of the file belongs to others, who may have changed it meanwhile."""
        self.late.stop()
        if not self.file or not self.film.get("dirty"):
            return
        from aov.scene.film_edit import save
        del self.film["dirty"]
        now, rest = json.loads(self.file.read_text(encoding="utf-8")), self.film.pop("rest", None)
        if rest is None:
            moves.laid(now, now["shots"], self.film["shots"])
        else:
            for key, value in rest.items():
                now.pop(key, None)
                now.update({key: value} if value is not None else {})
        now.update(shots=self.film["shots"], size=self.film.get("size", [1920, 1080]))
        save(self.file, now)
        self.work.filmed.emit()
        self.work.reshaped()

    def shot(self, name=None):
        return next((s for s in self.film["shots"] if s["name"] == (name or self.name)), None)

    def change(self, tag, name=None):
        """Call before changing a shot. Changes with the same tag that follow one another quickly are one step back."""
        name, now = name or self.name, time.monotonic()
        if tag is None or tag != self.tag or now - self.at > .7:
            self.past.append((name, copy.deepcopy(self.film["shots"]), list(self.film.get("size", [1920, 1080])), None))
            self.future.clear()
        self.tag, self.at = tag, now

    def done(self, name=None):
        """Call after changing one."""
        self.taste("")
        self.film["dirty"] = True
        self.signs.pop(name or self.name, None)
        self.way = self.room = None
        self.late.start()
        self.changed.emit()
        self.again()

    @Slot(bool)
    def step(self, back):
        give, take = (self.past, self.future) if back else (self.future, self.past)
        if not give:
            return
        self.choosing_ = 0
        name, shots, size, rest = give.pop()
        take.append((self.name, copy.deepcopy(self.film["shots"]), list(self.film.get("size", [1920, 1080])), rest and self.others_of()))
        if rest:                                         # all shots were chosen anew: what was built on the old ones comes back with them
            self.film["rest"] = rest
            self.film.update({k: v for k, v in rest.items() if k == "plan"})
        rates = {s["name"]: s.get("raw") for s in self.film["shots"]}       # no step of this screen: pictures a second are chosen on another one
        for one in shots:
            if one["name"] in rates:
                one.pop("raw", None)
                one.update({"raw": copy.deepcopy(rates[one["name"]])} if rates[one["name"]] else {})
        self.film["shots"], self.film["size"], self.tag, self.seat = shots, size, None, None
        self.name = name if self.shot(name) else shots[0]["name"]
        for shot in shots:
            self.first.setdefault(shot["name"], copy.deepcopy(shot))
        self.signs.clear()
        self.range_ = None
        self.end = min(self.end, len(self.shot().get("camera") or [0]) - 1)
        name = self.name
        self.done(name)

    # --- the views
    @Slot(QObject, QObject, QObject, "QVariantList")
    def attach(self, view, world, small, others):
        """view: Scene.qml; world: World.qml; small and others: cameras of views that show the same world."""
        from aov.studio.light import Theatre
        self.theatre, self.small, self.others = Theatre(view, world), small, others
        self.again()

    @Slot(float, float, float, float)
    def sizes(self, wide, high, small_wide, small_high):
        self.big_size, self.small_size = (max(wide, 2), max(high, 2)), (max(small_wide, 2), max(small_high, 2))
        self.paint()

    def aspect(self):
        size = self.film.get("size", [1920, 1080])
        return size[0] / size[1]

    def glb(self, shot):
        return Path(self.film["folder"]).expanduser() / f"{shot['clip']}.glb" if shot and "clip" in shot and "folder" in self.film else None

    def stage_of(self, shot):
        """The places of a clip, read once; None while it is not exported yet."""
        glb = self.glb(shot)
        if not glb or not glb.exists():
            return None
        key = str(glb), glb.stat().st_mtime
        if key not in self.stages:
            self.stages[key] = Stage(glb)
        return self.stages[key]

    def again(self):
        """The 3D scene of the shot looked at; loading one takes a second, so what says so is drawn first."""
        shot = self.shot()
        stage, self.way, self.room = self.stage_of(shot) if shot and tunable(shot) else None, None, None
        self._bad = None
        if stage and self.theatre and not self.theatre.holds(self.glb(shot)):
            self.busy_ = True
            self.loaded.emit()
            QTimer.singleShot(40, self.raise_)
        else:
            self.loaded.emit()                           # or the scene of the film before stays on the screen while this one has none
            self.paint()
            self.rest.start()
        self.settled.emit()

    hush, held = False, False

    @Slot(bool)
    def wait(self, on):
        """While the window moves from one screen to another no scene is loaded: that takes a second, in which nothing else would move."""
        self.hush = on
        if self.held and not on:
            self.held = False
            self.raise_()

    def raise_(self):
        if self.hush:
            self.held = True
            return
        shot = self.shot()
        glb = self.glb(shot)
        if glb and glb.exists():
            try:
                self.theatre.open(glb)
                self.theatre.stage, self.theme_ = self.stage_of(shot), "?"
            except (ValueError, OSError) as problem:
                self.work.tell(str(problem))
        self.busy_ = False
        self.loaded.emit()
        self.paint()
        self.rest.start()

    def ready(self):
        shot = self.shot()
        return bool(shot and tunable(shot) and self.theatre and not self.busy_ and self.theatre.clip and self.theatre.clip == str(self.glb(shot)))

    def names(self, shot):
        return [*shot["camera"][0]["on"], shot["camera"][0].get("toward"), *self.film.get("cast", {}).values()]

    def second(self, w=None):
        a, b = self.shot()["span"]
        return a + (b - a) * (self.w if w is None else w)

    def paint(self):
        """Puts clip, cameras and path to where they belong now."""
        if not self.ready():
            return self.looked.emit()
        from aov.studio.light import theme_name
        shot, stage = self.shot(), self.theatre.stage
        theme = theme_name(self.film, shot)
        if theme != self.theme_:
            self.theatre.theme(theme)
            self.theme_ = theme
        if self.room is None:
            self.room = self.halls.get(self.hall(shot))
        if self.way is None:
            self.way = ways.Way(stage, shot["camera"], shot["span"], self.names(shot), self.aspect(), self.room)
        if self.seat is None:
            self.seat = self.way                         # the outside view keeps still while the path is worked on
        second = self.second()
        if self.trial:
            a, b = self.trial["span"]
            second = a + (b - a) * min(self.trial["w"], 1.0)
        self.theatre.at(clock.scene_time(self.trial["rows"] if self.trial else shot["camera"], second))
        pose = stage.pose(self.trial["rows"], second) if self.trial else stage.pose(shot["camera"], second, self.room)
        big, little = (self.small, self.theatre.eye) if self.path else (self.theatre.eye, self.small)
        self.theatre.aim(big, pose)
        if self.trial and len(self.others) > 3:          # the one of nine angles the mouse is over
            self.theatre.aim(self.others[3], pose)
        self.theatre.focus({} if self.path or self.three else pose)
        big.setProperty("clipNear", .1)
        self.outer, far = ways.outside(self.seat if self.path else self.way, self.big_size if self.path else self.small_size, 1.15 if self.path else .8, self.turn)
        self.theatre.aim(little, {"place": self.outer.place, "target": self.outer.place + self.outer.ahead, "fov": ways.math.degrees(2 * ways.math.atan(self.outer.high * self.outer.aspect))})
        little.setProperty("clipNear", max(.1, far * .45))                 # trees between us and the way are cut off
        if self.three:
            tan = lambda fov: ways.math.tan(ways.math.radians(fov) / 2)
            for eye, fov in zip(self.others, (30, pose["fov"], 75)):
                self.theatre.aim(eye, {"place": pose["target"] + (pose["place"] - pose["target"]) * tan(pose["fov"]) / tan(fov), "target": pose["target"], "fov": fov})
        self.far = far
        if self.others and not self.playing_ and not self.trial:
            self.kick.start()
        self.looked.emit()

    def again_(self):
        """Qt can miss the first place a camera is given after another view of the same world was drawn, and shows the picture from before. A hair's breadth later it takes it."""
        from PySide6.QtGui import QVector3D
        if self.ready():
            for eye in (self.theatre.eye, self.small):
                eye.setProperty("position", eye.property("position") + QVector3D(0, .002, 0))

    def settle(self):
        """What is wrong with this camera, and where a rock pushes it nearer."""
        if self.playing_ or not self.ready():
            return
        shot = self.shot()
        stage = self.theatre.stage
        key = self.hall(shot)
        if key not in self.halls:
            if len(self.halls) > 200:
                self.halls.clear()
            self.halls[key] = stage.room(shot["camera"], shot["span"])
        self.room = self.halls[key]
        self._bad = stage.check(shot["camera"], shot["span"], self.aspect(), self.room)
        self.way = None
        self.paint()
        self.settled.emit()

    # --- a move that is only tried: it plays in the big picture and changes nothing
    trial = None                                         # {"name", "rows", "w"}

    def tried(self, name, flip=False):
        """The rows of a move for the shot looked at, kept as long as the shot stays as it is; None when it cannot be made."""
        shot = self.shot()
        key = json.dumps([shot["camera"], shot["span"], shot.get("move"), name, flip])
        if key not in self.tries:
            if len(self.tries) > 200:
                self.tries.clear()
            copy_ = copy.deepcopy(shot)
            try:
                if name == "time_slice" and "freeze" not in shot["camera"][0]:           # a shot of its own, put in at the kill
                    parts = moves.slice_([copy_], self.name, self.moment(), self.stage_of(shot), flip=flip)
                    copy_ = parts[1]
                else:
                    moves.go(copy_, name, self.stage_of(shot), flip=flip)
                self.tries[key] = copy_["camera"], tuple(copy_["span"])
            except ValueError:
                self.tries[key] = None, tuple(shot["span"])
        return self.tries[key][0]

    def span_of(self, name):
        """From when to when a move that was tried goes."""
        shot = self.shot()
        return self.tries[json.dumps([shot["camera"], shot["span"], shot.get("move"), name, False])][1]

    def to_try(self, card):
        """(rows, span) of what a card stands for, "move:orbit" or "angle:close"; None while it is not known or cannot be made."""
        kind, _, name = card.partition(":")
        if kind == "angle":
            return (self.angles_[name][0], tuple(self.shot()["span"])) if self.angles_.get("key") == self.key_of(self.shot()) and name in self.angles_ else None
        rows = self.tried(name)
        return (rows, self.span_of(name)) if rows else None

    def moment(self):
        """The second at which time could stand still: the last kill of the shot, else where the needle is, else the middle."""
        shot = self.shot()
        a, b = shot["span"]
        kill, now = templates.landing(shot), self.second()
        return min(max(a + (b - a) * kill if kill is not None else now if a + LEAST < now < b else (a + b) / 2, a + LEAST), b)

    def stood(self, card=""):
        """ways.Standing of a card, else of what is tried, else of the shot as it is; None when there is none."""
        shot = self.shot()
        if not self.ready():
            return None
        rows, span = (self.to_try(card) or (None, None)) if card else (self.trial["rows"], self.trial["span"]) if self.trial else (shot["camera"], shot["span"])
        if not rows:
            return None
        key = json.dumps([rows, span])
        if key not in self.standings:
            if len(self.standings) > 300:
                self.standings.clear()
            self.standings[key] = ways.Standing(self.stage_of(shot), rows, span)
        return self.standings[key]

    @Slot(str)
    def taste(self, card):
        """Plays what a card stands for in the big picture for as long as the mouse is over it; "" ends it."""
        found = self.to_try(card) if card and self.ready() and not self.path and not self.three else None
        if found:
            self.stop()
            self.trial, self.tick = {"name": card, "rows": found[0], "w": 0.0, "span": found[1]}, time.perf_counter()
            self.beat.start()
        elif self.trial:
            self.trial = None
            self.beat.stop()
        else:
            return
        self.tasted.emit()
        self.paint()

    # --- playing: from the needle to the end of the film, or one shot again and again
    playing_ = loop_ = False

    @Slot()
    def toggle(self):
        self.taste("")
        self.playing_ = not self.playing_ and self.ready()
        self.tick = time.perf_counter()
        if self.playing_ and self.w >= 1 and (self.loop_ or not self.next_()):          # it stands at the end: from the start
            self.w = 0.0
            if not self.loop_:
                self.turn_to(next(s["name"] for s in self.film["shots"] if self.plays(s)))
        if self.playing_:
            self.beat.start()
            self.look_ahead()
        else:
            self.beat.stop()
            self.rest.start()
        self.looked.emit()

    def set_loop(self, on):
        self.loop_ = on
        self.looked.emit()

    def plays(self, shot):
        glb = tunable(shot) and self.glb(shot)
        return bool(glb and glb.exists())

    def next_(self):
        """The name of the next shot that can be played here, or None."""
        names = [s["name"] for s in self.film["shots"]]
        return next((s["name"] for s in self.film["shots"][names.index(self.name) + 1:] if self.plays(s)), None)

    def hall(self, shot):
        return json.dumps([str(self.glb(shot)), shot["camera"], shot["span"]])

    def look_ahead(self):
        """Where rocks push the cameras of the shots to come, in a thread: reckoned at a cut it would be seen."""
        wanted = [(self.hall(s), self.glb(s), copy.deepcopy(s)) for s in self.film["shots"] if self.plays(s) and self.hall(s) not in self.halls]

        def search():
            for key, glb, shot in wanted:
                if not glb.exists():                     # made anew meanwhile
                    continue
                self.halls[key] = self.quiet_stage(glb).room(shot["camera"], shot["span"])
        if wanted:
            self.behind(search)

    def quiet_stage(self, glb):
        """A Stage for threads: one of its own, for it keeps what it was asked last."""
        key = str(glb), glb.stat().st_mtime
        stage = self.quiet.get(key)
        if not stage:
            self.quiet.clear()
            stage = self.quiet[key] = Stage(glb)
        return stage

    def behind(self, work):
        """One thing after the other, beside the window."""
        before = self.thread_
        self.thread_ = threading.Thread(target=lambda: (before and before.join(), work()), daemon=True)
        self.thread_.start()

    @Slot()
    def stop(self):
        if self.playing_:
            self.toggle()

    def on_beat(self):
        now, (a, b) = time.perf_counter(), self.shot()["span"]
        if self.trial:
            a, b = self.trial["span"]
            self.trial["w"] += (now - self.tick) / (b - a)
            self.tick = now
            if self.trial["w"] > 1 and not self.loop_:                        # once, then it stands at its end
                self.trial["w"] = 1.0
                self.beat.stop()
            elif self.trial["w"] > 1.08:                                      # rests a moment before it begins again
                self.trial["w"] = 0.0
            return self.paint()
        if self.busy_:                                                        # the scene of the next fight is being loaded
            self.tick = now
            return
        if not self.ready():
            return self.stop()
        self.w += (now - self.tick) / (b - a)                                 # from before the shot it runs into it
        self.tick = now
        if self.w > 1:
            on = None if self.loop_ else self.next_()
            if self.loop_:
                self.w = 0.0
            elif on:
                return self.turn_to(on)
            else:
                self.w = 1.0
                self.stop()
        self.paint()

    @Slot(float)
    def seek(self, w):
        """0 and 1 are the ends of the shot. A little before and after can be looked at too, as far as the clip goes; the camera waits at its end there."""
        self.stop()
        shot = self.shot()
        if not shot or not tunable(shot):
            return
        (a, b), (low, high) = shot["span"], self.reach(shot)
        self.w = float(min(max(w, (low - a) / (b - a), -BESIDE / (b - a)), (high - a) / (b - a), 1 + BESIDE / (b - a)))
        self.paint()

    @Slot(int)
    def frame(self, n):
        """n pictures on or back. Over the end of a shot it goes on in the next one."""
        shot = self.shot()
        if not shot or not tunable(shot):
            return
        a, b = shot["span"]
        now = min(max(self.second(), a), b)
        if n and now == (b if n > 0 else a):
            k = [s["name"] for s in self.film["shots"]].index(self.name) + (1 if n > 0 else -1)
            if 0 <= k < len(self.film["shots"]):
                self.visit(self.film["shots"][k]["name"], 0.0 if n > 0 else 1.0)
            return
        at = a + round((now - a) / STEP + n) * STEP
        self.seek((min(max(at, a), b) - a) / (b - a))

    @Slot(str, float)
    def visit(self, name, w):
        """A moment of any shot."""
        self.stop()
        self.see(name)
        self.seek(min(max(w, 0.0), 1.0))

    # --- choosing
    @Slot(str)
    def see(self, name):
        if name == self.name:
            return
        self.stop()
        self.taste("")
        self.turn_to(name)

    def turn_to(self, name):
        if not self.shot(name):
            return
        self.name, self.w, self.end, self.turn, self.seat, self.three = name, 0.0, 0, TURN, None, False
        self.changed.emit()
        self.again()

    @Slot(int)
    def take_end(self, end):
        self.stop()
        self.end = min(max(end, 0), len(self.shot()["camera"]) - 1)
        self.w = self.part(self.end)
        self.paint()

    def part(self, k):
        shot = self.shot()
        a, b = shot["span"]
        return min(max((shot["camera"][k]["at"] - a) / (b - a), 0), 1)

    @Slot(bool)
    def show_path(self, on):
        if on and self.shot()["camera"][0].get("eyes"):  # nobody can see a way from within somebody's head: it begins where the camera stood before
            self.do(lambda shot, stage: moves.go(shot, "still", stage))
        self.path, self.three = on, False
        self.paint()

    @Slot(bool)
    def compare(self, on):
        self.three, self.path = on, False
        self.paint()
        if on:
            QTimer.singleShot(50, self.nudge)

    def nudge(self):
        """A camera of a view that was never seen before does not take the first place it is given."""
        from PySide6.QtGui import QVector3D
        for eye in self.others:
            eye.setProperty("position", eye.property("position") + QVector3D(0, .01, 0))
        self.paint()

    # --- changing the camera
    @Slot(str, float)
    def put(self, key, value):
        """One number of the point in hand."""
        self.stop()
        self.change(f"{self.name} {self.end} {key}")
        low, high = LIMITS[key]
        self.shot()["camera"][self.end][key] = round(min(max(value, low), high), 2)
        templates.by_hand(self.shot())                   # a way of its own from now on
        self.touched()
        self.follow()
        self.w = self.part(self.end)
        self.done()

    def people(self):
        cast = self.film.get("cast", {})
        return cast.get("foe"), cast.get("hero")

    def key_of(self, shot):
        """What the ready-made angles of a shot depend on: not the angle it has now."""
        row = shot["camera"][0]
        return str(self.glb(shot)), *moves.pair(shot, self.people()), row.get("freeze"), tuple(shot["span"]), self.aspect()

    def rows_for(self, name, shot):
        """(rows, light) of a ready-made angle: what the thread found, else it is looked for now."""
        if self.angles_.get("key") == self.key_of(shot) and name in self.angles_:
            return copy.deepcopy(self.angles_[name])
        return moves.posed(shot, name, self.stage_of(shot), self.aspect(), self.people())

    @Slot()
    def look_for_angles(self):
        """Finds all ready-made angles of the shot looked at, in a thread, for their small pictures. viewed tells of each."""
        shot = self.shot()
        if not self.ready() or self.angles_.get("key") == self.key_of(shot):
            return
        self.asked += 1
        key = self.key_of(shot)
        if len(self.book) > 40:
            self.book.clear()
        self.angles_ = self.book.setdefault(key, {"key": key})                # what was found for a shot before stays right
        asked, glb, shot, aspect, people = self.asked, self.glb(shot), copy.deepcopy(shot), self.aspect(), self.people()
        lacks = [one["name"] for one in self.angles() if one["name"] not in self.angles_]
        self.viewed.emit("")

        def search():
            for name in lacks:
                if asked != self.asked:
                    return
                self.found_.emit(asked, name, moves.posed(shot, name, self.quiet_stage(glb), aspect, people))
        if lacks:
            self.behind(search)

    def on_found(self, asked, name, found):
        if asked == self.asked:
            self.angles_[name] = found
            self.viewed.emit(name)

    @Slot(QObject, str)
    def frame_angle(self, eye, card):
        """Points a camera as the picture of a card wants it: "angle:close" at this moment, "move:orbit" where it is farthest from the framing it goes round."""
        found = self.to_try(card) if self.ready() else None
        if found:
            rows, (a, b) = found
            self.theatre.aim(eye, self.theatre.stage.pose(rows, a + (b - a) * self.farthest(card) if card.startswith("move:") or card == "angle:dive" else min(max(self.second(), a), b)))
            eye.setProperty("clipNear", .1)

    @staticmethod
    def farthest(card):
        return .02 if card.startswith("move:") and templates.catalog().get(card[5:], {}).get("keeps") == "end" else .98

    @Slot(str, result=str)
    def picture_of(self, card):
        """What the small picture of a card depends on: as long as this stays, so does the picture. "" while there is none to take."""
        found, shot = self.to_try(card) if self.ready() else None, self.shot()
        if not found:
            return ""
        what = self.key_of(shot) if card.startswith("angle:") else [found[0], found[1]]          # an angle keeps the moment at which it was looked at first
        return hashlib.md5(json.dumps([card, str(self.glb(shot)), self.themed(shot), self.aspect(), what]).encode()).hexdigest()

    def film_it(self, rows, tag=None, light=None):
        """Gives the shot looked at another camera, which is no ready-made move."""
        self.stop()
        self.change(tag)
        shot = self.shot()
        shot["camera"] = rows
        templates.by_hand(shot)
        if light:
            shot["unreal"] = {**shot.get("unreal", {}), **light}
        if len(rows) == 2:
            shot.pop("path", None)
        self.touched()                                   # somebody chose; aim.py leaves it alone
        self.follow()
        self.end, self.seat = min(self.end, len(rows) - 1), None
        self.done()

    def follow(self, name=None, held=False):
        """The shots that go on from the one that was changed, or were made to meet it, follow it."""
        self.film["shots"] = moves.linked(self.film["shots"], name or self.name, self.stage_of, held)
        self.signs.clear()

    def do(self, make, tag=None, held=False):
        """Lets camera.py change the shot looked at. held: where it begins is not meant, so it stays joined to the shot before it."""
        shot = copy.deepcopy(self.shot())
        try:
            make(shot, self.stage_of(shot))
        except ValueError as problem:
            return self.work.tell(WORDS.get(str(problem), str(problem)))
        self.stop()
        self.change(tag)
        self.film["shots"] = [shot if s["name"] == shot["name"] else s for s in self.film["shots"]]
        self.touched()
        self.follow(held=held)
        self.end, self.seat = min(self.end, len(self.shot()["camera"]) - 1), None
        self.done()

    @Slot(str)
    def style(self, name):
        """A ready-made angle for the whole shot, from where nothing hides the heroes."""
        rows, light = self.rows_for(name, self.shot())
        self.film_it(rows, None, light)

    @Slot(str)
    def move(self, name):
        """How the camera goes through the shot; its place and the size of the hero stay."""
        if name == "time_slice" and "freeze" not in self.shot()["camera"][0]:
            return self.stop_time(self.moment())
        self.do(lambda shot, stage: moves.go(shot, name, stage), held=True)

    @Slot(float)
    def much(self, amount):
        name = moves.told(self.shot())[0]
        if name not in ("own", "still", "tripod"):
            self.do(lambda shot, stage: moves.go(shot, name, stage, max(amount, .05)), f"{self.name} much", True)

    @Slot(str)
    def look_at(self, hero):
        """The same angle and move on somebody else."""
        shot = self.shot()
        if shot and tunable(shot) and self.stage_of(shot) and hero != shot["camera"][0]["on"][0]:
            def make(shot, stage):
                new = moves.look_at(shot, hero, stage, self.aspect(), self.people())
                shot.clear()
                shot.update(new)
            self.do(make)

    # --- the hand on the picture itself: it goes round, nearer and farther, or turns the head it looks out of
    @Slot(bool)
    def hold(self, on):
        self.held = {"tag": f"held {time.monotonic()}"} if on else None
        self.tag = None

    held = None

    @Slot(float, float, float)
    def swing(self, round_, up, near):
        """Degrees round and up, and how many times as far; one pull of the mouse is one step back."""
        shot = self.shot()
        if not shot or not tunable(shot) or self.path or not self.ready():
            return
        now, tag = templates.framed(shot), (self.held or {}).get("tag", f"{self.name} wheel")
        eyes = bool(shot["camera"][0].get("eyes"))

        def make(shot, stage):
            if eyes:
                look = shot["move"].get("look", {})
                templates.look(shot, turn=look.get("turn", 0) + round_, nod=look.get("nod", 0) + up)
                if near != 1:
                    moves.whole(shot, "fov", now["fov"] * near, stage)
                return
            for key, value in (("yaw", (now["yaw"] + round_ + 180) % 360 - 180), ("pitch", now["pitch"] + up), ("distance", now["distance"] * near)):
                if abs(value - now[key]) > 1e-6:
                    low, high = LIMITS.get(key, (-180, 180))
                    moves.whole(shot, key, min(max(value, low), high), stage)
        self.do(make, tag)
        if self.held:
            self.at = time.monotonic() + 3600

    @Slot(str, float)
    def head(self, key, value):
        """turn or nod: where the head looks through whose eyes one sees."""
        if self.shot() and self.shot()["camera"][0].get("eyes"):
            self.do(lambda shot, stage: templates.look(shot, **{key: value}), f"{self.name} head {key}", True)

    @Slot(bool)
    def flip(self, on):
        """The same move the other way round."""
        name = moves.told(self.shot())[0]
        self.do(lambda shot, stage: moves.go(shot, name, stage, flip=on), held=True)

    @Slot(str, float)
    def whole(self, key, value):
        """One number of the whole shot; the move stays as it is."""
        self.do(lambda shot, stage: moves.whole(shot, key, value, stage), f"{self.name} whole {key}")

    @Slot()
    def clear(self):
        """Moves the camera as little as it takes to see the heroes."""
        shot = self.shot()
        if self.ready():
            rows = aimed(self.theatre.stage, shot["camera"], shot["span"], self.aspect())[0]
            if shot.get("move"):
                self.do(lambda shot, stage: templates.again(shot, stage, pose=templates.carried(shot, rows)))
            else:
                self.film_it(rows)

    # --- the shots themselves
    def cast_(self, shots, name):
        """Takes the shots of a cut, a join, an addition; name: the one to look at then."""
        for shot in shots:
            self.first.setdefault(shot["name"], copy.deepcopy(shot))
        self.film["shots"], self.name, self.end, self.w, self.seat, self.turn = shots, name, 0, 0.0, None, TURN
        self.signs.clear()
        self.done()

    def cut_(self, make, name=None):
        self.stop()
        try:
            shots = make(self.film["shots"])
        except ValueError:
            return
        self.change(None)
        before, there = [s["name"] for s in self.film["shots"]], {s["name"] for s in shots}
        name = name or next((s["name"] for s in shots if s["name"] not in before), self.name)
        if name not in there:                            # a moment that stood still was looked at, and joining took it away
            k = before.index(self.name) if self.name in before else 0
            name = next((n for n in [*before[k + 1:], *before[:k][::-1]] if n in there), shots[0]["name"])
        self.cast_(shots, name)

    @Slot()
    def split_here(self):
        """Two shots that meet at the needle."""
        shot = self.shot()
        if shot and tunable(shot):
            self.cut_(lambda shots: moves.split(shots, self.name, self.second(), self.stage_of(shot)))

    @Slot()
    def stop_here(self):
        """Time stands still at the needle while the camera goes round."""
        self.stop_time(self.second())

    def stop_time(self, second):
        shot = self.shot()
        if shot and tunable(shot):
            self.taste("")
            self.cut_(lambda shots: moves.slice_(shots, self.name, second, self.stage_of(shot)))

    @Slot()
    def meet_last(self):
        """A match cut: the shot begins with its hero where the hero of the shot before was."""
        self.cut_(lambda shots: moves.match(shots, self.name, self.stage_of), self.name)

    @Slot()
    def join_next(self):
        self.cut_(lambda shots: moves.join(shots, self.name, self.stage_of(self.shot())), self.name)

    @Slot()
    def add_shot(self):
        shot = self.shot()
        if shot and tunable(shot):
            self.cut_(lambda shots: moves.add(shots, self.name, self.reach(shot), self.stage_of(shot), self.aspect(), self.people()))

    # --- shots of one's own choice, anywhere in the fight
    range_ = None                                        # [from, to] in match seconds that were marked, or None

    def get_range(self):
        return [min(self.range_), max(self.range_)] if self.range_ else []

    @Slot(float, float)
    def mark(self, a, b):
        """Marks a part of the fight; the same second twice takes the mark away."""
        shot = self.shot()
        if shot and tunable(shot):
            low, high = self.clip_of(shot)
            self.range_ = [min(max(a, low), high), min(max(b, low), high)] if a != b else None
            self.looked.emit()

    @Slot(int)
    def mark_here(self, side):
        """The beginning (0) or the end (1) of the mark goes to the needle."""
        now, shot = self.second(), self.shot()
        if not shot or not tunable(shot):
            return
        low, high = self.clip_of(shot)
        a, b = self.get_range() or (now, now)
        if side:
            a, b = (a if a < now - LEAST else max(low, now - moves.NEW)), now
        else:
            a, b = now, (b if b > now + LEAST else min(high, now + moves.NEW))
        self.mark(a, b)

    def clip_of(self, shot):
        """The seconds of the clip a shot is from, also when time stands still in it."""
        stage = self.stage_of(shot)
        return (stage.start, stage.start + stage.long) if stage and stage.long else tuple(shot["span"])

    def acting(self, a, b):
        """(who does most in these seconds, to whom): a kill before everything else."""
        told, shot = self.work.told.get(str(self.film.get("match"))), self.shot()
        number = shot.get("fight")
        fight = next((f for f in told["fights"] if f["number"] == number), None) if told else None
        stage, names = self.stage_of(shot), [h["name"] for h in told["heroes"]] if told else []
        rows = [(3.0, k["by"], k["who"]) for k in fight["kills"] if a <= k["at"] <= b and k["by"] is not None] if fight else []
        rows += [((1.0 if slot == 3 else .4 if slot else .1) + 2 * lost, by, whom) for when, by, slot, whom, lost in fight.get("acts", ()) if a <= when <= b] if fight else []
        for _, by, whom in sorted(rows, key=lambda r: -r[0]):
            if not stage or names[by] in stage.ways:
                return names[by], names[whom] if whom is not None and (not stage or names[whom] in stage.ways) else next((n for n in moves.pair(shot, self.people()) if n and n != names[by]), None)
        return moves.pair(shot, self.people())

    @Slot(result=str)
    def take(self):
        """The marked seconds become a shot of their own; returns its name, "" when they are too short."""
        shot, found = self.shot(), self.get_range()
        if not found or not shot or not tunable(shot) or found[1] - found[0] < LEAST:
            return ""
        made = []

        def make(shots):
            out, name = moves.take(shots, self.name, found, self.stage_of(shot), self.aspect(), self.acting(*found))
            made.append(name)
            return out
        self.range_ = None
        self.cut_(make)
        if made:
            self.name = made[0]
        return made[0] if made else ""

    @Slot(float)
    def go_to(self, moment):
        """Any second of the fight: in the shot that shows it, else past the end of the one looked at, whose camera waits there."""
        self.stop()
        shot = self.shot()
        if not shot or not tunable(shot):
            return
        low, high = self.clip_of(shot)
        moment = min(max(moment, low), high)
        inside = lambda s: tunable(s) and s["clip"] == shot["clip"] and "freeze" not in s["camera"][0] and s["span"][0] <= moment <= s["span"][1]
        there = shot if inside(shot) else next((s for s in self.film["shots"] if inside(s)), shot)
        if there is not shot:
            self.turn_to(there["name"])
        a, b = self.shot()["span"]
        self.w = float((moment - a) / (b - a))
        self.paint()

    # --- all shots chosen anew
    choosing_, chose = 0, Signal(int, object)
    REST = "plan", "bars", "timeline", "velocity"

    def others_of(self):
        """What else in the film hangs on its shots, as it is now."""
        now = json.loads(self.file.read_text(encoding="utf-8")) if self.file and self.file.exists() else {}
        return {**{k: copy.deepcopy(now.get(k)) for k in self.REST}, **self.film.get("rest", {}), "plan": self.film.get("plan")}

    @Slot(str, bool)
    def choose(self, pace, other):
        """Lets the program choose all shots of these fights again: how long they are, and with other the next choice that is nearly as good. In a thread; chose brings them."""
        told = self.work.told.get(str(self.film.get("match")))
        numbers, before = list(dict.fromkeys(s["fight"] for s in self.film["shots"] if "fight" in s)), self.film.get("plan") or {}
        if not told or not numbers or self.choosing_:
            return
        self.stop()
        self.taste("")
        plan = {"pace": pace or before.get("pace", "usual"), "variant": before.get("variant", 0) + 1 if other and self.film.get("plan") else before.get("variant", 0)}
        self.asked_ = getattr(self, "asked_", 0) + 1
        self.choosing_ = asked = self.asked_
        match, hero, size, folder = self.film["match"], self.film.get("cast", {}).get("hero"), self.film.get("size", [1920, 1080]), self.film["folder"]
        self.loaded.emit()

        def search():
            from aov.scene.film_shots import film
            from aov.studio.aim import aim
            made = None
            for whose in (hero, None):
                try:
                    made = film(match, told, numbers, hero=whose, **plan)
                    break
                except ValueError:
                    continue
            if made:
                made.update(size=size, folder=folder)

                def stage_of(shot):
                    glb = self.glb(shot)
                    return self.quiet_stage(glb) if glb and glb.exists() else None
                try:
                    aim(made, stage_of=stage_of)
                except (OSError, ValueError, KeyError):          # no scene yet: they are placed when it is there
                    pass
            self.chose.emit(asked, {**made, "plan": plan} if made else None)
        self.behind(search)

    def on_chose(self, asked, made):
        if asked != self.choosing_:
            return
        self.choosing_ = 0
        if made:
            rest = self.others_of()
            self.change(None)
            self.past[-1] = (*self.past[-1][:3], rest)
            self.film["plan"] = made["plan"]
            self.film["rest"] = {"plan": made["plan"], "bars": made.get("bars"), "timeline": None, "velocity": None}
            self.range_ = None
            for shot in made["shots"]:
                self.first[shot["name"]] = copy.deepcopy(shot)
            self.cast_(made["shots"], made["shots"][0]["name"])
        self.loaded.emit()

    @Slot()
    def other_angle(self):
        """Another ready-made angle for the shot looked at: when it looks like its neighbour."""
        shot = self.shot()
        if self.ready():
            self.cut_(lambda shots: moves.vary(shots, self.name, self.stage_of, self.aspect(), self.people()), self.name)

    @Slot()
    def drop_shot(self):
        names = [s["name"] for s in self.film["shots"]]
        k = names.index(self.name) if self.name in names else 0
        self.cut_(lambda shots: moves.drop(shots, self.name), names[k + 1] if k + 1 < len(names) else names[k - 1])

    def can(self):
        """What can be done to the shots now."""
        shots, shot = self.film["shots"], self.shot()
        if not shot or not tunable(shot):
            return {"split": False, "join": False, "add": False, "stop": False, "match": False, "drop": len(shots) > 1}
        k, now, (a, b) = shots.index(shot), self.second(), shot["span"]
        frozen, eyes = "freeze" in shot["camera"][0], lambda s: "eyes" in s["camera"][0]
        before = shots[k - 1] if k and tunable(shots[k - 1]) else None
        return {"split": not frozen and a + moves.LEAST <= now <= b - moves.LEAST, "stop": bool(templates.tool()) and not frozen and self.stage_of(shot) is not None and a + moves.LEAST <= now <= b,
                "match": bool(before) and self.stage_of(shot) is not None and not shot.get("joins") and not eyes(shot) and not eyes(before) and self.stage_of(before) is not None, "join": k + 1 < len(shots) and shots[k + 1].get("clip") == shot["clip"] and "span" in shots[k + 1], "add": True, "drop": len(shots) > 1}

    @Slot(str)
    def set_theme(self, name):
        self.change(None)
        shot = self.shot()
        shot.pop("theme", None)
        if name != "none":
            shot["theme"] = name
        elif self.film.get("theme"):
            shot["theme"] = False
        self.done()

    @Slot(bool)
    def set_upright(self, on):
        """16:9 or 9:16, for all shots."""
        size = sorted(self.film.get("size", [1920, 1080]), reverse=not on)
        if size != self.film.get("size", [1920, 1080]):
            self.change(None)
            self.film["size"], self.seat, self.three = size, None, 0
            self.signs.clear()
            self.done()

    @Slot()
    def reset(self):
        first = {k: v for k, v in copy.deepcopy(self.first[self.name]).items() if k != "raw"}
        first.update({k: copy.deepcopy(v) for k, v in self.shot().items() if k == "raw"})       # pictures a second belong to the render screen
        if first != self.shot():
            if first.get("aim") == [] and self.ready():  # nobody has looked for its place yet
                first["camera"] = aimed(self.theatre.stage, first["camera"], first["span"], self.aspect())[0]
                first["aim"] = copy.deepcopy(first["camera"])
                self.first[self.name] = copy.deepcopy(first)
            self.stop()
            self.change(None)
            self.film["shots"] = [first if s["name"] == self.name else s for s in self.film["shots"]]
            self.follow()
            self.end, self.seat = min(self.end, 1), None
            self.done()

    @Slot()
    def drop(self):
        """Takes the middle point in hand away."""
        shot = self.shot()
        if 0 < self.end < len(shot["camera"]) - 1:
            self.stop()
            self.change(None)
            shot["camera"].pop(self.end)
            templates.by_hand(shot)
            if len(shot["camera"]) == 2:
                shot.pop("path", None)
            self.end, self.w = 0, 0.0
            self.done()

    @Slot(int, float)
    def slide(self, k, w):
        """When the camera passes a middle point."""
        self.stop()
        shot = self.shot()
        a, b = shot["span"]
        self.change(f"{self.name} slide {k}")
        w = min(max(w, self.part(k - 1) + .06), self.part(k + 1) - .06)
        shot["camera"][k]["at"] = round(a + (b - a) * w, 3)
        templates.by_hand(shot)
        self.end, self.w = k, w
        self.done()

    # --- the time of a shot
    def reach(self, shot):
        """The seconds the clip of a shot holds."""
        stage, still = self.stage_of(shot), (shot.get("camera") or [{}])[0].get("freeze")
        if still is not None:                            # nothing goes on there: it can be as long as one likes, and begins where it stands
            return still, still + STILL
        return (stage.start, stage.start + stage.long) if stage and stage.long else tuple(shot["span"])

    @Slot(str, int, float, float, result=float)
    def pull(self, name, side, moment, catch_):
        """An end of a shot goes where it is pulled: within the clip, a picture at a time, caught by the ends of the other shots. Returns where it is."""
        self.stop()
        shot = self.shot(name)
        a, b = shot["span"]
        low, high = self.reach(shot)
        near = next((t for s in self.film["shots"] if s["name"] != name and s.get("clip") == shot.get("clip") and "span" in s for t in s["span"] if abs(t - moment) < catch_), None)
        moment = near if near is not None else shot["span"][side] + round((moment - shot["span"][side]) / STEP) * STEP
        span = [a, round(max(a + LEAST, min(high, moment)), 3)] if side else [round(min(b - LEAST, max(low, moment)), 3), b]
        if span != shot["span"] and (span[side] - shot["span"][side]) * (moment - shot["span"][side]) >= 0:      # behind the end of the clip it can only grow shorter
            self.change(f"{name} pull {side}", name)
            for row in shot["camera"]:                   # the camera's way is stretched along
                row["at"] = round(span[0] + (row["at"] - a) / (b - a) * (span[1] - span[0]), 3)
            shot["span"] = span
            if shot.get("move"):                         # who is followed and when it lands may have changed
                templates.again(shot, self.stage_of(shot))
            self.follow(name, held=bool(shot.get("fits")))
            self.name, self.end, self.w = name, len(self.shot(name)["camera"]) - 1 if side else 0, float(side)
            self.done(name)
        return span[side]

    @Slot(str, int)
    def pull_back(self, name, side):
        self.tag = None
        self.pull(name, side, self.first[name]["span"][side], 0)

    # --- the hand on the path
    @Slot(float, float, result=str)
    def under(self, x, y):
        """What the mouse is over: point:<n>, more:<n> or nothing."""
        if not self.path or not self.ready() or not self.way:
            return ""
        size, last = self.big_size, len(self.way.at) - 1
        k = ways.near(self.outer, size, self.way.points(), x, y)
        if k is not None:
            return f"point:{k}"
        k = ways.near(self.outer, size, self.way.middles(), x, y) if last < MOST - 1 else None
        return f"more:{k}" if k is not None else ""

    @Slot(float, float, bool)
    def press(self, x, y, up):
        found, self.hand = self.under(x, y), {"x": x, "y": y, "turn": self.turn, "on": False, "up": up}
        if not found:
            return
        self.stop()
        kind, k = found.split(":")
        k, shot = int(k), self.shot()
        self.hand.update(found=True, tag=f"hand {time.monotonic()}", eye=self.outer)
        if kind == "more":
            w, rows = self.way.between[k], shot["camera"]
            a, b = shot["span"]
            stage, second = self.theatre.stage, a + (b - a) * self.way.between[k]
            place = ways.put(self.way.places, w)
            self.change(self.hand["tag"])
            points, now = clock.course([r["at"] for r in rows], second)
            row = {**copy.deepcopy(rows[k]), "at": round(second, 3), **{key: round(float(clock.along(points, [r.get(key, VALUES[key]) for r in rows], now)), 2) for key in (*KEYS, *(k for k in EXTRA if any(k in r for r in rows)))}}
            rows.insert(k + 1, row)
            row.update(stage.numbers(rows, k + 1, second, place))
            shot["path"] = "smooth"
            templates.by_hand(shot)
            k += 1
            self.done()
        self.end, self.w = k, self.part(k)
        self.paint()
        self.hand.update(k=k, base=self.way.points()[k], place=self.way.points()[k])
        self.hand["foot"] = self.hand["eye"].on(self.hand["base"], self.big_size)[0]

    @Slot(float, float, bool)
    def drag(self, x, y, up):
        hand = self.hand
        if not hand or not hand["on"] and abs(x - hand["x"]) + abs(y - hand["y"]) < 3:
            return
        hand["on"] = True
        if not hand.get("found"):
            yaw, pitch, near = hand["turn"]
            self.turn = yaw - (x - hand["x"]) * .4, min(85.0, max(8.0, pitch + (y - hand["y"]) * .3)), near
            return self.paint()
        if up != hand["up"]:                             # Shift may come and go during one pull
            hand.update(up=up, base=hand["place"], x=x, y=y, foot=hand["eye"].on(hand["place"], self.big_size)[0])
        spot = ways.pulled(hand["eye"], self.big_size, hand["foot"][0] + x - hand["x"], hand["foot"][1] + y - hand["y"], hand["base"], up)
        if spot is None:
            return
        hand["place"], shot, k = spot, self.shot(), hand["k"]
        self.change(hand["tag"])
        self.at = time.monotonic() + 3600                # one pull is one step, however long it takes
        shot["camera"][k].update(self.theatre.stage.numbers(shot["camera"], k, self.second(self.part(k)), spot))
        templates.by_hand(shot)
        self.follow()
        self.done()

    @Slot()
    def release(self):
        self.hand, self.tag = None, None

    @Slot(float, float)
    def twice(self, x, y):
        """A double click: a middle point goes, elsewhere the outside view finds its place anew."""
        found = self.under(x, y)
        if found.startswith("point"):
            self.end = int(found[6:])
            self.drop()
        elif not found:
            self.turn, self.seat = TURN, None
            self.paint()

    @Slot(float)
    def wheel(self, delta):
        if self.path:
            self.turn = (*self.turn[:2], min(2.0, max(.35, self.turn[2] * (.91 if delta > 0 else 1.1))))
            self.paint()

    # --- a real picture
    def still(self):
        """(picture, whether it shows the shot as it is now) of the draft nearest to the needle, or None."""
        from aov.scene.film import load
        from aov.scene.film_unreal import stamp_of
        film = load(self.file)
        shot = next(s for s in film["shots"] if s["name"] == self.name)
        baked, files = film["root"].with_suffix(".bake") / self.name, [f for f in (film["root"].with_suffix(".draft") / self.name).glob("*.png") if "WorldDepth" not in f.name]
        now = stamp_of(film, shot)
        if not files or not now or not (baked / "stamp").exists() or (baked / "stamp").read_text() != now[2] or json.loads((baked / "shot.json").read_text())["look"] != now[1]:
            return None
        kept = json.loads((baked / "times.json").read_text())
        when = lambda f: kept["window_start"] + kept["times"][min(int(next(p for p in f.name.replace("_", ".").split(".") if p.isdigit())), len(kept["times"]) - 1)]
        return min(files, key=lambda f: abs(when(f) - self.second()))

    @Slot(result=str)
    def real(self):
        """The url of a real picture; empty when one has to be rendered first, which is then begun."""
        self.save()
        try:
            found = self.still()
        except (OSError, ValueError, KeyError, SystemExit) as problem:
            self.work.tell(str(problem))
            return ""
        if found:
            from aov.studio.work import url
            return url(found)
        self.work.draft(self.name)
        return ""

    def touched(self):
        if self.shot().get("aim") == []:
            del self.shot()["aim"]

    def title(self, name):
        """What a shot is called: by its angle, as it really is."""
        shot = self.shot(name)
        if shot and tunable(shot):
            return "move.pov" if shot["camera"][0].get("eyes") else "angle." + moves.called(shot, self.stage_of(shot))
        return ready_made(name)

    # --- what QML reads
    def get_shots(self):
        from aov.studio.work import url
        out = []
        light, told = self.file.with_suffix(".light") if self.file else None, self.work.told.get(str(self.film.get("match")))
        who = lambda n: told["heroes"][n]["name"] if n is not None else ""
        fallen = {f["number"]: [{"at": k["at"], "by": who(k["by"]), "who": who(k["who"])} for k in f["kills"]] for f in told["fights"]} if told else {}
        for n, shot in enumerate(self.film["shots"]):
            span, told = shot.get("span"), self.first.get(shot["name"], shot).get("span")
            pictures = sorted((light / shot["name"]).glob("*.jpg")) if light else []
            stamp = light / shot["name"] / "stamp" if pictures else None
            stamp = f"?{stamp.stat().st_mtime_ns}" if stamp and stamp.exists() else ""
            glb = self.glb(shot)
            out.append({"name": shot["name"], "n": n + 1, "says": self.title(shot["name"]), "was": ready_made(shot["name"]), "who": [{"name": h, "skin": str(self.skins.get(h, 0))} for h in shot["camera"][0]["on"]] if tunable(shot) else [], "span": span or [0, 0],
                        "long": span[1] - span[0] if span else 0, "more": (span[1] - span[0]) - (told[1] - told[0]) if span and told else 0, "fight": shot.get("fight", 0),
                        "pictures": [url(pictures[int(len(pictures) * k)]) + stamp for k in (.1, .5, .9)] if pictures else [], "tunable": tunable(shot), "there": bool(glb and glb.exists()), "clip": shot.get("clip", ""),
                        "kills": [{"w": (k["at"] - span[0]) / max(span[1] - span[0], .01), "by": k["by"], "who": k["who"]} for k in fallen.get(shot.get("fight"), ()) if span and span[0] <= k["at"] <= span[1] and "freeze" not in (shot.get("camera") or [{}])[0]]})
        return out

    def get_now(self):
        """The shot looked at, with everything the sliders need."""
        shot = self.shot()
        if not shot or not tunable(shot):
            return {"name": self.name, "tunable": False, "rows": [], "span": [0, 1], "reach": [0, 1], "on": [], "theme": "none", "angle": "", "says": "", "whole": {}, "move": "still", "amount": 0, "flip": None, "same": True, "kills": [], "twice": [], "lost": None, "eyes": None}
        rows, (a, b) = shot["camera"], shot["span"]
        first, (move, amount, flip) = self.first[self.name], moves.told(shot)
        told = self.work.told.get(str(self.film.get("match")))
        kills = [{"at": k["at"], "by": told["heroes"][k["by"]]["name"] if k["by"] is not None else "", "who": told["heroes"][k["who"]]["name"]} for k in told["kills"]] if told else []
        before = first.get("span", shot["span"])
        lost = next((k for k in kills if before[0] < k["at"] < before[1] and not a <= k["at"] <= b), None)
        both = [{"n": n + 1, "long": min(s["span"][1], b) - max(s["span"][0], a)} for n, s in enumerate(self.film["shots"]) if s is not shot and "span" in s and s.get("clip") == shot["clip"]]
        low, high = self.reach(shot)
        return {"name": self.name, "tunable": True, "rows": [{**{k: float(r.get(k, VALUES[k])) for k in KEYS}, "w": self.part(i)} for i, r in enumerate(rows)], "span": [a, b],
                "reach": [low, high], "on": rows[0]["on"], "theme": self.themed(shot), "angle": "" if rows[0].get("eyes") else moves.called(shot, self.stage_of(shot)), "says": self.title(self.name), "whole": templates.framed(shot), "eyes": shot["move"].get("look", {}) if rows[0].get("eyes") else None, "move": move, "amount": amount,
                "flip": flip if templates.catalog().get(move, {}).get("flip") else None,             # None: it has no other way round
                "same": {k: v for k, v in shot.items() if k not in ("aim", "raw")} == {k: v for k, v in first.items() if k not in ("aim", "raw")}, "lost": lost,
                "kills": [k for k in kills if low <= k["at"] <= high], "twice": [v for v in both if v["long"] > .05]}

    def get_lane(self):
        """The whole fight of the shot looked at: its seconds, what happens in it and which shots show it."""
        shot = self.shot()
        if not shot or not tunable(shot):
            return {"span": [0, 1], "shots": [], "acts": [], "kills": []}
        told, (low, high) = self.work.told.get(str(self.film.get("match"))), self.clip_of(shot)
        fight = next((f for f in told["fights"] if f["number"] == shot.get("fight")), None) if told else None
        who = lambda n: told["heroes"][n]["name"] if n is not None else ""
        camp = lambda n: told["heroes"][n].get("camp") if n is not None else None
        star = self.film.get("cast", {}).get("hero")
        ours = next((h.get("camp") for h in told["heroes"] if h["name"] == star), None) if told else None
        return {"span": [low, high], "hero": star or "",
                "shots": [{"name": s["name"], "n": n + 1, "a": s["span"][0], "b": s["span"][1]} for n, s in enumerate(self.film["shots"]) if tunable(s) and s["clip"] == shot["clip"] and "freeze" not in s["camera"][0]],
                "acts": [{"at": when, "by": who(by), "whom": who(whom), "slot": slot, "lost": lost, "ours": camp(by) == ours, "star": who(by) == star} for when, by, slot, whom, lost in (fight or {}).get("acts", ()) if low <= when <= high and (slot or lost >= .04)]
                + [{"at": when, "by": who(by), "whom": "", "slot": 5, "lost": 0, "ours": camp(by) == ours, "star": who(by) == star, "flash": skill == 80115} for when, by, skill in (fight or {}).get("spells", ()) if low <= when <= high],
                "kills": [{"at": k["at"], "by": who(k["by"]), "who": who(k["who"]), "ours": camp(k["who"]) != ours} for k in (fight or {}).get("kills", ()) if low <= k["at"] <= high]}

    def get_crowd(self):
        """Who can be looked at in this shot, those who stand in it first: {"name", "skin", "on", "near"}."""
        shot = self.shot()
        stage = self.stage_of(shot) if shot and tunable(shot) else None
        if not stage:
            return []
        hero, foe = moves.pair(shot, self.people())
        middle, base = sum(shot["span"]) / 2, stage.place(hero, sum(shot["span"]) / 2) if hero in stage.ways else None
        far = lambda n: 0 if n == hero else 1 if n == foe else 2 + float(((stage.place(n, middle) - base) ** 2).sum()) ** .5 if base is not None else 2
        return [{"name": n, "skin": str(self.skins.get(n, 0)), "on": n == hero, "near": far(n) < 27} for n in sorted(stage.ways, key=far)][:10]

    def get_alike(self):
        """The numbers of two shots one after the other that show the same from nearly the same place, the one looked at if it is one of them; [] when there are none."""
        shots, found = self.film["shots"], []
        for k in range(1, len(shots)):
            key = json.dumps([[s.get("camera"), s.get("span"), s.get("clip")] for s in shots[k - 1:k + 1]])
            if key not in self.pairs:
                if len(self.pairs) > 400:
                    self.pairs.clear()
                stages = all(tunable(s) and self.stage_of(s) for s in shots[k - 1:k + 1])
                if not stages:
                    continue
                self.pairs[key] = moves.alike(shots[k - 1], shots[k], self.stage_of)
            if self.pairs[key]:
                found.append([k, k + 1])
        names = [s["name"] for s in shots]
        now = names.index(self.name) + 1 if self.name in names else 0
        return next((f for f in found if now == f[1]), next((f for f in found if now in f), found[0] if found else []))

    pairs = {}                                           # whether two shots look alike, by what it depends on

    def get_setup(self):
        """How to put up the camera, first and last: {"far", "high", "mm", "down"}, of the move that is tried or of the shot; and where it is now in "now"."""
        stood = self.stood()
        w = min(self.trial["w"], 1.0) if self.trial else self.w
        return {"first": stood.at(0), "last": stood.at(1), "now": stood.at(min(max(w, 0), 1))} if stood else {}

    def themed(self, shot):
        from aov.studio.light import theme_name
        return theme_name(self.film, shot) or "none"

    @Slot(result="QVariantList")
    def angles(self):
        from aov.scene.film_shots import recipes
        return [{"name": k, "says": "angle." + k} for k in recipes()["angles"]]

    @Slot(result="QVariantList")
    def templates(self):
        """All moves for the shot looked at, those that suit it first: {"name", "why", "off"}; why: "" or what to know before: scene, alone, angle, short.
        off: it cannot be done now."""
        shot, ready = self.shot(), templates.catalog()
        if not shot or not tunable(shot):
            return []
        if not ready:                                    # without the skill only those camera.py makes itself
            return [{"name": n, "why": "", "off": False, "side": n in ("up", "down"), "group": "best"} for n in templates.PLAIN]
        view, long, stage = templates.view(templates.framed(shot)), shot["span"][1] - shot["span"][0], self.stage_of(shot)

        def off(name):
            """These cannot be reckoned without the scene; and a focus needs somebody to go to."""
            return "" if name not in (*templates.BOUND, "time_slice") else "scene" if not stage else "alone" if name == "rack_focus" and self.tried(name) is None else ""
        rows = [{"name": n, "off": bool(off(n)), "why": off(n) or ("angle" if view not in m["suits"] else "short" if long < m.get("least", 0) and n != "time_slice" else ""), "side": m.get("seen") == "side"} for n, m in ready.items()]
        now = moves.told(shot)[0]
        for row in rows:
            row["group"] = "best" if row["name"] in ("still", now) or row["name"] in templates.BEST[view] and not row["why"] else next((g for g, names in templates.GROUPS.items() if row["name"] in names), "special")
        order = {n: k for k, n in enumerate(("still", *templates.BEST[view]))}
        return sorted(rows, key=lambda r: (bool(r["why"]), order.get(r["name"], 99) if r["group"] == "best" else 0))

    def get_walk(self):
        """How far camera and heroes go, in metres."""
        return {"gone": self.way.gone, "walked": [{"name": h["name"], "far": self.way.walked[h["name"]]} for h in self.way.heroes if h["on"]]} if self.way else {"gone": 0, "walked": []}

    shots = Property("QVariantList", get_shots, notify=changed)
    now = Property("QVariantMap", get_now, notify=changed)
    current = Property(str, lambda self: self.name, notify=changed)
    point = Property(int, lambda self: self.end, notify=looked)
    when = Property(float, lambda self: self.w, notify=looked)
    lane = Property("QVariantMap", get_lane, notify=changed)
    crowd = Property("QVariantList", get_crowd, notify=changed)
    alike = Property("QVariantList", get_alike, notify=changed)
    range = Property("QVariantList", get_range, notify=looked)
    choosing = Property(bool, lambda self: bool(self.choosing_), notify=loaded)
    pace = Property(str, lambda self: (self.film.get("plan") or {}).get("pace", ""), notify=changed)
    playing = Property(bool, lambda self: self.playing_, notify=looked)
    loop = Property(bool, lambda self: self.loop_, set_loop, notify=looked)
    on_path = Property(bool, lambda self: self.path, notify=looked)
    comparing = Property(bool, lambda self: self.three, notify=looked)
    walk = Property("QVariantMap", get_walk, notify=looked)
    setup = Property("QVariantMap", get_setup, notify=looked)
    able = Property("QVariantMap", can, notify=looked)
    tasting = Property(str, lambda self: self.trial["name"] if self.trial else "", notify=tasted)
    is_ready = Property(bool, lambda self: self.ready(), notify=loaded)
    busy = Property(bool, lambda self: self.busy_, notify=loaded)
    loading = Property(bool, lambda self: self.busy_, notify=loaded)
    upright = Property(bool, lambda self: self.aspect() < 1, notify=changed)
    bad = Property("QVariantList", lambda self: self._bad or [], notify=settled)
    can_undo = Property(bool, lambda self: bool(self.past), notify=changed)
    can_redo = Property(bool, lambda self: bool(self.future), notify=changed)


class Path_(QQuickPaintedItem):
    """The path over one of the two views. big: the one that can be worked on."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._takes, self._big, self._ends = None, False, ["A", "B"]

    def set_takes(self, takes):
        self._takes = takes
        if takes:
            takes.looked.connect(self.update)

    def set_big(self, on):
        self._big = on

    def set_ends(self, words):
        self._ends = list(words)
        self.update()

    ends = Property("QStringList", lambda self: self._ends, set_ends)
    takes = Property(QObject, lambda self: self._takes, set_takes)
    big = Property(bool, lambda self: self._big, set_big)

    def paint(self, painter):
        t = self._takes
        if not t or not t.ready() or not t.way or t.path != self._big:
            return
        size = (self.width(), self.height())
        ways.paint(painter, size, t.outer, t.far, t.way, t.w, lambda n: face(n, t.skins.get(n, 0)), 1.15 if self._big else .8, t.end if self._big else None, len(t.way.at) < MOST, self._ends)


class Plan(QQuickPaintedItem):
    """A small map from straight above: where the heroes stand, which way they look, where the camera is and what it sees."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._takes, self.ground, self.frame = None, None, None

    def set_takes(self, takes):
        self._takes = takes
        if takes:
            takes.looked.connect(self.update)

    takes = Property(QObject, lambda self: self._takes, set_takes)

    def paint(self, painter):
        t = self._takes
        if not t or not t.ready() or not t.way:
            return
        if self.ground is None:
            from PySide6.QtGui import QImage
            from aov.studio.work import HOME
            self.ground = QImage(str(HOME / "map.jpg"))
        stage, second = t.theatre.stage, clock.scene_time(t.shot()["camera"], t.second())
        looks = {n: stage.back(n, second, second + .001) for n in stage.looks}
        followed = {h["name"] for h in t.way.heroes if h["on"]}
        others = [(n, stage.place(n, second)) for n in stage.ways if n not in followed]
        ways.plan(painter, (self.width(), self.height()), t.way, t.w, looks, lambda n: face(n, t.skins.get(n, 0)), self.ground, others)


class Setup(QQuickPaintedItem):
    """Where the camera stands and goes, drawn from above or (side) from the side: of a card, else of what the big picture shows."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._takes, self._card, self._side, self._title, self._scale = None, "", False, "", 1.0
        self.visibleChanged.connect(self.update)         # nothing was painted while it was hidden

    def set_takes(self, takes):
        self._takes = takes
        if takes:
            takes.looked.connect(self.moved)             # methods, not lambdas: Qt lets go of them when QML takes the item away
            takes.changed.connect(self.later)
            takes.loaded.connect(self.later)
            takes.settled.connect(self.caught_up)

    late = False

    def moved(self):
        if not self._card:
            self.update()

    def caught_up(self):
        if self.late:
            self.later()

    def later(self):
        """Two dozen cards drawn anew at a cut would hold the film up: they wait until it stands."""
        self.late = bool(self._card and self._takes.playing_)
        if not self.late:
            self.update()

    def put_(self, name, value):
        setattr(self, name, value)
        self.update()

    takes = Property(QObject, lambda self: self._takes, set_takes)
    card = Property(str, lambda self: self._card, lambda self, v: self.put_("_card", v))
    side = Property(bool, lambda self: self._side, lambda self, v: self.put_("_side", v))
    title = Property(str, lambda self: self._title, lambda self, v: self.put_("_title", v))
    unit = Property(float, lambda self: self._scale, lambda self, v: self.put_("_scale", v))

    def paint(self, painter):
        t = self._takes
        stood = t and self.isVisible() and t.stood(self._card)
        if stood:
            ways.standing(painter, (self.width(), self.height()), stood, 1 if self._card else t.trial["w"] if t.trial else t.w, self._side, self._scale, self._title)


__all__ = ["Setup", "Path_", "Plan", "Takes", "tunable"]

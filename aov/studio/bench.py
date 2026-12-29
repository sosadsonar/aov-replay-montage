"""The cutting table: what the timeline screen reads and does. The film itself is in desk.py, whose changes are the commands of film_edit.py.

Everything on the timeline has a key, a word that stays the same while the film changes: piece:<id>, cut:<piece>, hit:<match second>, at:<second>,
beat:<number>, sfx:<second>, cover:<layer>:<from>:<to>.
"""
import base64
import json
from pathlib import Path
import threading
import time

from PySide6.QtCore import Property, QObject, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QImage
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoFrame

from aov.core.words import ready_made
from aov.studio.desk import LAYERS, SHARES, Desk, Pictures, Taster

COVERS = "bars", "fog"
AROUND = .9                                              # seconds shown before and after a mark that is looked at


class Bench(QObject):
    opened, edited, beaten, moved, played, filled, said, chosen, sounded, dressed, tasted, stilled = (Signal() for _ in range(12))
    arrived, loaded, heard, served = Signal(int), Signal(object, str), Signal(str, str), Signal(str, int, int, object)

    def __init__(self, threads=4, parent=None):
        super().__init__(parent)
        self.desk = self.pictures = self.sink = None
        self._frame, self._playing, self._picked, self._text, self._rate, self._loop, self._snap = 0, False, [], "", 1.0, False, True
        self.begun, self.from_frame, self.shown, self.missed, self.until = 0.0, 0, -1, 0, None
        self.tapped, self.solo, self.busy_, self.waits = [], [], False, None
        self.times = []                                  # when every picture was handed over while playing, for measuring
        self.timer = QTimer(self, interval=4, timerType=Qt.TimerType.PreciseTimer, timeout=self.beat)
        self.slow = QTimer(self, interval=400, timeout=self.fill)
        self.full = None
        self.arrived.connect(self.on_arrived)
        self.loaded.connect(self.on_loaded)
        self.threads = threads
        self.player, self.speaker = QMediaPlayer(self), QAudioOutput(self)
        self.player.setAudioOutput(self.speaker)
        self.quiet = QTimer(self, interval=500, singleShot=True, timeout=self.listen)      # not after every step of a slider
        self.hearing, self.again, self.told = False, False, None      # told: (second, when the player said it)
        self.heard.connect(self.on_heard)
        self.player.positionChanged.connect(self.keep_time)
        self.taster, self.trial, self.stills, self._share = None, None, {}, None      # trial: the effect under the mouse; _share: how large the preview was chosen
        self.spin = QTimer(self, interval=8, timerType=Qt.TimerType.PreciseTimer, timeout=self.turn)
        self.served.connect(self.on_served)

    # --- the film
    def open(self, path):
        """raw.json or dressed.json. What is on the table stays until the new one is ready; the same film keeps what can be undone."""
        if self.busy_:
            self.waits = path
            return
        self.busy_, self.gone = True, False
        self.commit()
        self.opened.emit()
        before, share = self.desk, self._share

        def load():
            try:
                self.loaded.emit(Desk(path, self.tell_late, before, share), "")
            except (OSError, ValueError, KeyError, SystemExit) as problem:
                self.loaded.emit(None, str(problem))
        threading.Thread(target=load, daemon=True).start()

    def clear(self):
        """Another film is opened: nothing of the one before may be seen, or changed, until its pictures are there."""
        self.commit()
        self.stop()
        self.gone, self.waits, old = True, None, self.pictures       # gone: what is being read now is not wanted any more
        self.slow.stop()
        self.retaste()
        self.desk = self.pictures = None
        self._picked, self._frame, self.solo = [], 0, []
        self.shown, self.full = -1, None
        if self.sink:
            self.sink.setVideoFrame(QVideoFrame())
        if old:
            threading.Thread(target=old.close, daemon=True).start()
        for signal in (self.opened, self.edited, self.chosen, self.moved, self.beaten, self.sounded):
            signal.emit()

    gone = False

    def tell_late(self, name):
        self._loading = name

    _loading = ""

    def on_loaded(self, desk, problem):
        self.busy_ = False
        if self.gone:
            desk, problem, self.gone = None, "", False
        if desk:
            script = desk.edit_of(desk.script())         # changed while it was being read
            if script != desk.now:
                desk.build(script)
            same, old = self.desk is not None and self.desk.film_path == desk.film_path, self.pictures
            if same and self.desk.heard[0]:
                desk.heard = self.desk.heard
            self.desk, self.pictures = desk, Pictures(desk, self.threads, self.arrived.emit)
            self.retaste(desk)
            if old:
                threading.Thread(target=old.close, daemon=True).start()
            self.shown, self.full = -1, None
            self.slow.start()
            if not same:
                self._picked, self.solo = [], []
                self.stop()
            self.opened.emit()
            self.after("")
            if not same:
                self.seek(0)
        else:
            if problem:
                self.tell(problem)
            self.opened.emit()
        if self.waits:
            path, self.waits = self.waits, None
            self.open(path)

    def close(self):
        self.commit()
        self.stop()
        self.retaste()
        if self.pictures:
            self.pictures.close()

    def tell(self, text):
        self._text = text
        self.said.emit()

    # --- sound
    def listen(self):
        if not self.desk:
            return
        if self.hearing:
            self.again = True
            return
        self.hearing, self.again = True, False
        self.sounded.emit()
        desk, only = self.desk, list(self.solo)

        def make():
            try:
                self.heard.emit(str(desk.sound(only)), "")
            except (Exception, SystemExit) as problem:   # noqa: BLE001 (without sound the pictures can still be cut)
                self.heard.emit("", f"{type(problem).__name__}: {problem}")
        threading.Thread(target=make, daemon=True).start()

    def on_heard(self, file, problem):
        self.hearing = False
        if self.again:
            return self.listen()
        self.sounded.emit()
        if problem:
            return self.tell(problem)
        url = QUrl.fromLocalFile(file)
        if self.player.source() != url:
            self.player.setSource(url)
            if self._playing:
                self.follow()
            else:                                        # opened now, so that it does not come late when it is started
                self.player.setPosition(round(self._frame / self.desk.fps * 1000))
                self.player.pause()

    def keep_time(self, position):
        """The picture goes by the sound: it starts late, and its clock is the one that is heard."""
        self.told = position / 1000, time.perf_counter()
        if self._playing and self.player.isPlaying() and position > self.from_frame / self.desk.fps * 1000:
            ahead = (time.perf_counter() - self.begun) * self._rate + self.from_frame / self.desk.fps - position / 1000
            if abs(ahead) > .04:
                self.begun += (ahead if abs(ahead) > .15 else ahead * .3) / self._rate

    def heard_at(self):
        """The second of the film that is heard now. The player says it only about ten times a second, too seldom for a beat; between two times the clock goes on."""
        if not (self._playing and self.player.isPlaying()) or self.told is None:
            return self.now()
        return self.told[0] + min(time.perf_counter() - self.told[1], .25) * self._rate

    def follow(self):
        """The sound from where the picture is."""
        self.told = None                                 # what it said was of another place
        self.player.setPlaybackRate(self._rate)
        self.player.setPosition(round(self._frame / self.desk.fps * 1000))
        self.player.play()

    @Slot(str, int, result="QVariantList")
    def peaks(self, layer, count):
        return self.desk.peaks(layer, max(1, count)) if self.desk else []

    # --- pictures
    @Slot(QObject)
    def attach(self, screen):
        """screen: the VideoOutput. A property of the type QVideoSink cannot be made in PySide."""
        self.sink = screen.property("videoSink")
        self.shown = -1
        self.show(self._frame)

    def show(self, n):
        """Puts picture n on the screen; what is not made yet comes with on_arrived."""
        if not self.desk:
            return False
        self.pictures.look(n)
        data = self.pictures.get(n)
        if data and self.sink:
            self.sink.setVideoFrame(QVideoFrame(QImage.fromData(data)))
            self.shown = n
        return bool(data)

    def on_arrived(self, n):
        if self.desk and n == self._frame and not self.trial:
            self.show(n)

    def fill(self):
        ready = self.pictures.ready()
        now = (len(ready), sum(ready))
        if now != self.full:
            self.full = now
            self.filled.emit()

    def beat(self):
        """While playing: the picture that is due by the clock, not simply the next one."""
        n = self.from_frame + int((time.perf_counter() - self.begun) * self._rate * self.desk.fps)
        if self.until is not None and n >= self.until[1]:
            back = self.until[0]
            self.stop()
            return self.seek(back)
        if n >= self.desk.film.count:
            if self._loop:
                return self.seek(0)
            self.stop()
            return self.seek(self.desk.film.count - 1)
        if n > self._frame:                              # smaller for a moment when the sound held it back
            self.missed += max(n - self._frame - 1, 0)
            self._frame = n
            if self.show(n):
                self.times.append(time.perf_counter())
            else:
                self.missed += 1
            self.moved.emit()

    def seek(self, n):
        if self.desk:
            self._frame = min(max(int(n), 0), self.desk.film.count - 1)
            self.begun, self.from_frame = time.perf_counter(), self._frame
            self.show(self._frame)
            self.moved.emit()
            if self._playing:
                self.follow()

    @Slot(float)
    def go(self, second):
        self.until = None
        if self.desk:
            self.seek(round(second * self.desk.fps))

    @Slot(int)
    def nudge(self, pictures):
        if self._playing:
            self.stop()
        self.seek(self._frame + pictures)

    @Slot(int)
    def next_mark(self, way):
        """To the next mark, cut or beat, or with -1 to the one before."""
        if self.desk:
            now, half = self.now(), .5 / self.desk.fps
            spots = [0.0, *(m["at"] for m in self.desk.marks), *self.get_beats(), (self.desk.film.count - 1) / self.desk.fps]
            spots = [s for s in spots if (s - now) * way > half]
            if spots:
                self.go(min(spots, key=lambda s: abs(s - now)))

    def start(self):
        if self.desk and not self._playing:
            self.taste("", "")
            if self._frame >= self.desk.film.count - 1:
                self._frame = 0
            self._playing = True
            self.begun, self.from_frame, self.missed = time.perf_counter(), self._frame, 0
            self.times.clear()
            self.timer.start()
            self.follow()
            self.played.emit()

    @Slot()
    def stop(self):
        self.until = None
        if self._playing:
            self._playing = False
            self.timer.stop()
            self.player.pause()
            self.played.emit()
        self.commit()

    @Slot()
    def toggle(self):
        self.stop() if self._playing else self.start()

    @Slot(float)
    def around(self, second):
        """Plays the film around a second and comes back to it."""
        if self.desk:
            fps = self.desk.fps
            self.stop()
            self.seek((second - AROUND) * fps)
            self.start()
            self.until = round(second * fps), min(round((second + AROUND) * fps), self.desk.film.count - 1)

    # --- what is only tried
    def retaste(self, desk=None):
        """Another film, or the same one with other pictures: what was tried belongs to the one before."""
        self.taste("", "")
        if self.taster:
            threading.Thread(target=self.taster.close, daemon=True).start()
        self.taster, self.stills = Taster(desk, self.served.emit) if desk else None, {}
        if desk:
            self.pictures.rest = self.taster.busy

    def word_for(self, key, values):
        """A name for one effect in one state of the film: what was drawn for another state is not shown."""
        return json.dumps([str(self.desk.film_path), key, values, self.desk.built], sort_keys=True)

    @Slot(str, "QStringList")
    def want_stills(self, key, names):
        """A picture of every effect at a mark, for its card: of this film, light or rendered as it is now. stilled tells of each."""
        index = next((n for n, m in enumerate(self.desk.marks) if m["key"] == key), None) if self.desk else None
        if index is None or not self.taster:
            return
        self.taster.drop(stills=True)
        self.stills = {self.word_for(key, self.trying(index, {"use": name})): name for name in names}
        place = str(self.desk.film_path), key
        if self.pictures_for != place:                   # those of the same mark stay until the new ones are there
            self.pictures_of, self.pictures_for = {}, place
        self.taster.ask([(word, index, self.trying(index, {"use": name})) for word, name in self.stills.items()])
        self.stilled.emit()

    pictures_of, pictures_for = {}, None

    def trying(self, index, values):
        """Another effect comes without what was set for the one that is there; the same one as it is."""
        use, now = values.get("use"), [e["technique"] for e in self.desk.marks[index]["effects"]]
        return {**values, "variant": None, "ease": None, "set": None} if use and use not in now and "variant" not in values else values

    @Slot(str, str)
    def taste(self, key, values):
        """Plays a mark in the big picture with other values (JSON), as long as the mouse is over their card; an empty key ends it."""
        index = next((n for n, m in enumerate(self.desk.marks) if m["key"] == key), None) if self.desk and key else None
        if index is None or self._playing or not self.taster:
            if self.trial:
                self.trial = None
                self.spin.stop()
                self.taster.drop()
                self.show(self._frame)
                self.tasted.emit()
            return
        values = self.trying(index, json.loads(values))
        self.taster.drop()
        self.trial = {"word": self.word_for(key, values), "values": values, "rows": [], "of": 0, "from": 0.0, "at": -1, "step": max(1, round(self.desk.fps / 30))}
        self.taster.ask([(self.trial["word"], index, values)], first=True)
        self.tasted.emit()

    def on_served(self, word, n, of, data):
        if n < 0:                                        # a still
            if word in self.stills:
                self.pictures_of[self.stills[word]] = "data:image/jpeg;base64," + base64.b64encode(data).decode()
                self.stilled.emit()
        elif self.trial and word == self.trial["word"]:
            trial = self.trial
            trial["rows"] = trial["rows"] or [None] * of
            trial["rows"][n] = data
            if not self.spin.isActive() and all(trial["rows"][:min(of, 6)]):
                trial["from"] = time.perf_counter()
                self.spin.start()

    def turn(self):
        """The next picture of what is tried, over and over with a short rest at the end."""
        trial = self.trial
        if not trial or not trial["rows"]:
            return
        many = len(trial["rows"])
        n = min(int((time.perf_counter() - trial["from"]) * self.desk.fps / trial["step"]) % (many + 8), many - 1)
        data = trial["rows"][n]
        if n != trial["at"] and data and self.sink:
            trial["at"] = n
            self.sink.setVideoFrame(QVideoFrame(QImage.fromData(data)))

    # --- what is picked
    @Slot(str, bool)
    def pick(self, key, more):
        if not more:
            self._picked = [key] if key else []
        else:
            self._picked = [k for k in self._picked if k != key] if key in self._picked else [*self._picked, key]
        self.chosen.emit()

    def known(self):
        return {f"piece:{c['name']}" for c in self.desk.laid["clips"]} | {m["key"] for m in self.desk.marks} | {f"beat:{n}" for n in range(len(self.get_beats()))} \
            | {s["key"] for s in self.get_sounds()} | {c["key"] for c in self.get_covers()}

    # --- changes
    def after(self, problem):
        if problem or self._text:
            self.tell(problem)
        known = self.known()
        self._picked = [k for k in self._picked if k in known]
        self.edited.emit()
        self.beaten.emit()
        self.chosen.emit()
        self.pictures.look(self._frame) if self._playing else self.seek(self._frame)
        self.quiet.start()
        if self.cover_word() != self.desk.painted:
            self.dressed.emit()
        return not problem

    def cover_word(self):
        """What lies over the pictures by now; painted is what the pictures were made with."""
        return json.dumps([self.desk.now.get(k) or None for k in COVERS], sort_keys=True)

    @Slot("QVariantList", str, result=bool)
    def run(self, rows, tag=""):
        """Commands of film_edit.py as one step."""
        if not self.desk:
            return False
        self.commit()
        return self.after(self.desk.run([list(r) for r in rows], tag or None))

    @Slot("QStringList", str, str, result=bool)
    def put(self, keys, values, tag=""):
        """values: JSON, because QML has no difference between nothing and null."""
        where = [n for n, m in enumerate(self.desk.marks) if m["key"] in set(keys)]
        return bool(where) and self.after(self.desk.put(where, json.loads(values), tag or None))

    @Slot(str, float)
    def shift(self, key, second):
        """A mark set by hand goes to another second. One of the match cannot, so its picture slides inside the piece until it is there."""
        mark = self.mark_of(key)
        second = min(max(second, 0.0), self.desk.film.count / self.desk.fps)
        if mark is None or abs(second - mark["at"]) < .5 / self.desk.fps:
            return
        if mark.get("by") != "script":
            piece = self.piece_at(mark["at"])
            self.run([["slip", piece["name"], f"{mark['at'] - second:.4f}"]])
            return
        clip, start = self.piece_at(mark["at"]), self.start_of(self.piece_at(mark["at"])["name"])
        if mark.get("sticks"):                           # it belongs to its piece
            second = min(max(second, start), start + clip["long"] - 1 / self.desk.fps)
        old = next((w for w in self.desk.now.get("marks", ()) if self.word(w) == self.word_of(key)), {})
        new = self.desk.second_of(second) if mark.get("sticks") else f"at:{second:.3f}"
        from aov.scene.film_edit import wish, wish_key
        try:
            marks = [w for w in self.desk.now["marks"] if w is not old]
            marks = wish(marks, wish_key(new, self.desk.now), {"kind": mark["kind"], **{k: v for k, v in old.items() if k not in ("match", "at", "item")}})
        except ValueError as problem:
            return self.tell(str(problem))
        if self.after(self.desk.accept({**self.desk.now, "marks": marks})):
            self.pick(min((m["key"] for m in self.desk.marks), key=lambda k: abs(self.mark_of(k)["at"] - second)), False)

    @staticmethod
    def word(wish):
        return tuple(wish.get(k) for k in ("match", "at", "cut", "item"))

    def word_of(self, key):
        from aov.scene.film_edit import wish_key
        return self.word(wish_key(key, self.desk.now))

    def mark_of(self, key):
        return next((m for m in self.desk.marks if m["key"] == key), None)

    def piece_at(self, second):
        at = 0.0
        for clip in self.desk.laid["clips"]:
            at += clip["long"]
            if second < at - 1e-6:
                return clip
        return self.desk.laid["clips"][-1]

    def start_of(self, name):
        at = 0.0
        for clip in self.desk.laid["clips"]:
            if clip["name"] == name:
                return at
            at += clip["long"]
        return at

    @Slot()
    def split(self):
        """Cuts the piece under the needle in two."""
        if self.desk:
            now = self.now()
            clip = self.piece_at(now)
            if self.run([["split", clip["name"], f"{now - self.start_of(clip['name']):.4f}"]]):
                self.pick(f"cut:{self.piece_at(now + 1e-3)['name']}", False)

    @Slot()
    def jump(self):
        """A jump cut under the needle: a little of the shot is left out, the camera stays."""
        if self.desk:
            now = self.now()
            clip = self.piece_at(now)
            at = now - self.start_of(clip["name"])
            gap = min(.4, clip["long"] - at - .15)
            if self.run([["jump", clip["name"], f"{at:.4f}", f"{max(gap, .02):.4f}"]]):
                self.pick(f"cut:{self.piece_at(now + 1e-3)['name']}", False)

    @Slot(str, float)
    def skip(self, piece, gap):
        self.run([["skip", piece, f"{gap:.4f}"]], f"skip {piece}")

    @Slot()
    def mark(self):
        """A mark on the picture under the needle; where the match has one already, that one is picked."""
        if self.desk:
            now = self.now()
            near = next((m for m in self.desk.marks if m["kind"] != "cut" and abs(m["at"] - now) < .2), None)
            if near or self.run([["mark", self.desk.second_of(now), "kind=hit"]]):
                self.pick(near["key"] if near else min(self.desk.marks, key=lambda m: abs(m["at"] - now) + (m["kind"] == "cut"))["key"], False)

    @Slot()
    def tap(self):
        """A beat where the song is now. While it plays the beats are only collected, so that no picture is late because of them."""
        if self.desk:
            now = self.heard_at()
            if all(abs(now - b) > .06 for b in self.get_beats()):
                self.tapped.append(round(now, 3))
                self.beaten.emit()
            if not self._playing:
                self.commit()

    def commit(self):
        if self.tapped:
            rows, self.tapped = self.get_beats(), []
            self.put_beats(rows)

    def close_beats(self):
        """Before the film is written: nothing is only collected any more."""
        self.stop()

    def put_beats(self, rows, tag=""):
        begin = (self.desk.now.get("music") or {}).get("from", 0)
        early = [b for b in self.desk.now.get("beats", ()) if b < begin]           # of the song before the film begins
        return self.run([["beats", *early, *(round(b + begin, 3) for b in sorted(rows))]], tag)

    @Slot(int, float)
    def put_beat(self, n, second):
        rows = list(self.get_beats())
        rows[n] = max(0.0, second)
        self.put_beats(rows)

    @Slot()
    def no_beats(self):
        self.put_beats([])

    @Slot(int, float)
    def put_sound(self, n, second):
        one = self.desk.now["sfx"][n]
        self.run([["sfx", "none", one["at"]], ["sfx", one["file"], f"{max(0.0, second):.3f}", one.get("gain", 1.0)]])

    @Slot(str)
    def add_sound(self, file):
        """boom, rise, heart, or the url of a sound."""
        self.run([["sfx", QUrl(file).toLocalFile() if file.startswith("file:") else file, f"{self.now():.3f}"]])

    @Slot(QUrl)
    def song(self, file):
        self.run([["music", file.toLocalFile()]])

    @Slot(str, bool)
    def cover(self, layer, whole):
        """Health bars or fog: over the whole film, or a second and a half from the needle on."""
        clip = self.piece_at(self.now())
        first = clip["match"][0] + (0 if clip.get("frozen") else self.now() - self.start_of(clip["name"]))
        self.run([["cover", layer, "all"] if whole else ["cover", layer, f"{first:.3f}", f"{max(first + .2, min(first + 1.5, clip['match'][1])):.3f}"]])

    @Slot(str, float, float)
    def stretch(self, key, start, end):
        """Another span, in seconds of the film, for a cover."""
        old = next((c for c in self.get_covers() if c["key"] == key), None)
        if old and not old["whole"] and old["end"] > old["start"] and not next(c for c in self.desk.laid["clips"] if c["name"] == old["piece"]).get("frozen"):
            clip = next(c for c in self.desk.laid["clips"] if c["name"] == old["piece"])
            begin = clip["match"][0] - self.start_of(clip["name"])
            a, b = old["a"] if abs(start - old["start"]) < 1e-3 else start + begin, old["b"] if abs(end - old["end"]) < 1e-3 else end + begin
            if self.run([["cover", old["layer"], "none", (old["a"] + old["b"]) / 2], ["cover", old["layer"], f"{a:.3f}", f"{b:.3f}"]]):
                self.pick(next((c["key"] for c in self.get_covers() if c["layer"] == old["layer"] and abs(c["a"] - a) < .01), ""), False)

    @Slot("QStringList")
    def erase(self, keys):
        """Takes away what is picked. A hit of the match and a cut stay, without their effect."""
        rows, beats, plain = [], [b for n, b in enumerate(self.get_beats()) if f"beat:{n}" not in keys], []
        for key in keys:
            kind, _, rest = key.partition(":")
            if kind == "piece":
                rows.append(["drop", rest])
            elif kind == "sfx":
                rows.append(["sfx", "none", rest])
            elif kind == "cover":
                one = next(c for c in self.get_covers() if c["key"] == key)
                rows.append(["cover", one["layer"], "none", *([] if one["whole"] else [(one["a"] + one["b"]) / 2])])
            elif mark := self.mark_of(key):
                if mark.get("by") == "script":
                    rows.append(["mark", key, "none"])
                else:
                    plain.append(["mark", key, "use=none"])
        rows = plain + rows
        if len(beats) < len(self.get_beats()) and not rows:
            self.put_beats(beats)
        elif rows:
            self.run(rows)

    @Slot(str)
    def restyle(self, style):
        """The style Velocity also lets every shot from above run in leaps; leaving it takes away those nobody has tuned."""
        if self.desk and (style or None) != self.desk.now_style:
            was, tuned = self.desk.now_style, self.desk.now.get("velocity") or {}
            tag = f"style {time.monotonic()}"             # both are one step back
            self.after(self.desk.restyle(style, tag))
            if style == "velocity" and any(p["above"] for p in self.get_pieces()):
                self.run([["velocity", "all"]], tag)
            elif was == "velocity" and (plain := [name for name, own in tuned.items() if not own]):
                self.run([["velocity", name, "none"] for name in plain], tag)

    @Slot(str, str, str)
    def leap(self, piece, values, tag):
        """Velocity of a piece, or of "all": values as JSON, null gives one back to chance; "none" takes it off."""
        rows = ["none"] if values == "none" else [f"{k}={'' if v is None else v}" for k, v in json.loads(values).items()]
        self.run([["velocity", piece, *rows]], tag or None)

    def leaps_of(self, name):
        """What the velocity of a piece came to, and what can be set."""
        spec = self.desk.keyframes.velocities()
        effect = next((e for e in self.desk.edit["effects"] if e["technique"] == "velocity" and abs(e["at"] - self.start_of(name)) < .5 / self.desk.fps), None)
        rows = [{"name": k, "low": v[0], "high": v[1], "unit": v[2], "least": spec["limits"][k][0], "most": spec["limits"][k][1]} for k, v in spec["params"].items()]
        return {"on": bool(effect), "params": rows, "set": self.desk.now.get("velocity", {}).get(name, {}), "values": effect["params"] if effect else {}, "strength": effect["strength"] if effect else .6,
                "speed": [round(v, 3) for _, v, _ in effect["tracks"]["speed"][:-1:2]] if effect else [], "fastest": effect["fastest"] if effect else 1, "leaps": len(effect["beats"]) if effect else 0}

    @Slot(str, float)
    def loud(self, layer, value):
        self.run([["mix", f"{layer}={value:.2f}"]], f"loud {layer}")

    @Slot(str)
    def mute(self, layer):
        now = set(self.desk.now.get("mix", {}).get("mute", ())) ^ {layer}
        self.run([["mix", f"mute={','.join(sorted(now))}"]])

    @Slot(str)
    def alone(self, layer):
        """Only for the ear, not in the film."""
        self.solo = [k for k in self.solo if k != layer] if layer in self.solo else [*self.solo, layer]
        self.edited.emit()
        self.listen()

    @Slot(bool)
    def step(self, back):
        if self.desk:
            self.commit()
            if self.desk.step(back):
                self.after("")

    # --- what QML reads
    def now(self):
        return self._frame / self.desk.fps

    def get_pieces(self):
        from aov.scene.film_edit import suited
        out, clips = [], self.desk.laid["clips"] if self.desk else []
        for clip, folder, first, above in zip(clips, self.desk.shown, self.desk.film.starts, suited([c.get("view") for c in clips])) if clips else ():
            low, high = self.room(clip)
            shot = clip.get("shot", clip["name"])
            stamp = Path(folder) / "stamp"
            views = clip["view"] if isinstance(clip.get("view"), list) else [clip.get("view")]
            out.append({"id": clip["name"], "shot": shot, "says": self.says(shot), "at": first / self.desk.fps, "long": clip["long"], "from": self.from_of(clip), "low": low, "high": high,
                        "fps": clip["fps"], "light": bool(clip.get("light")), "views": views, "above": above, "close": bool({"close", "eyes"} & set(views)), "folder": QUrl.fromLocalFile(str(folder)).toString(),
                        "stamp": str(int(stamp.stat().st_mtime) if stamp.exists() else 0), "zero": self.zero(shot), "match": clip["match"], "velocity": self.leaps_of(clip["name"])})
        return out

    def raw_of(self, name):
        return next(c for c in self.desk.raw["clips"] if c["name"] == name)

    def room(self, clip):
        from aov.scene.film_edit import room
        return room(self.raw_of(clip.get("shot", clip["name"])))

    def from_of(self, clip):
        """The second of its shot a piece begins at; 0 is where the shot begins."""
        return round(clip.get("from", 0) - self.zero(clip.get("shot", clip["name"])), 4)

    def zero(self, shot):
        return self.raw_of(shot).get("from", 0)

    titles = None                                        # takes.title: shots are called by their angle

    def says(self, shot):
        """What the window looks up in locales/."""
        return self.titles(shot) if self.titles else ready_made(shot)

    def get_marks(self):
        if not self.desk:
            return []
        met, clips, out = {round(m["at"], 4): m for m in self.desk.meetings()}, self.desk.laid["clips"], []
        wishes = {self.word(w): w for w in self.desk.now.get("marks", ())}
        for m in self.desk.marks:
            effect, clip = (m["effects"] or [None])[0], self.piece_at(m["at"] + 1e-4)
            n, meet, wish = clips.index(clip), met.get(round(m["at"], 4), {}), wishes.get(self.word_of(m["key"]), {})
            before = clips[n - 1] if m["kind"] == "cut" and n else None
            ease = m.get("ease")
            out.append({"key": m["key"], "at": m["at"], "kind": m["kind"], "mine": m.get("by") == "script", "kill": " > " in m.get("what", ""), "what": m.get("what", ""), "strength": m.get("strength", .6),
                        "technique": effect["technique"] if effect else "", "variant": effect["variant"] if effect else "", "values": effect["params"] if effect else {}, "set": m.get("set") or {},
                        "ease": {"name": "", "bezier": []} if ease is None else {"name": ease, "bezier": []} if isinstance(ease, str) else {"name": "custom", "bezier": ease}, "wished": "use" in wish,
                        "names": [e["technique"] for e in m["effects"]], "piece": clip["name"], "n": n, "says": self.says(clip.get("shot", clip["name"])),
                        "before": self.says(before.get("shot", before["name"])) if before else "", "sound": wish.get("sound") or 0.0, "skips": self.skips(clip, before),
                        "runs_on": bool(before) and not clip.get("frozen") and not before.get("frozen") and "match" in clip and abs(before["match"][1] - clip["match"][0]) < .05,      # one stretch of the match: its sound cannot be told apart
                        "beat": meet.get("beat") if meet.get("beat") is not None else -1, "off": meet.get("off") if meet.get("off") is not None else -999})
        return out

    @staticmethod
    def skips(clip, before):
        """Seconds of the shot left out at a cut within it, and at most; empty at a cut to another shot."""
        gap = clip.get("from", 0) - before.get("from", 0) - before["long"] if before and before.get("shot", before["name"]) == clip.get("shot", clip["name"]) else -1
        return [round(max(gap, 0), 3), round(gap + clip["long"] - .1, 3)] if gap > -.02 else []

    def get_beats(self):
        from aov.scene.film_edit import beats
        return sorted([*beats(self.desk.now), *self.tapped]) if self.desk else []

    def get_sounds(self):
        return [{"key": f"sfx:{s['at']}", "at": s["at"], "name": Path(s["file"]).stem, "made": "/" not in s["file"], "gain": s.get("gain", 1.0)} for s in self.desk.now.get("sfx", ())] if self.desk else []

    def get_covers(self):
        out, at = [], 0.0
        for clip in self.desk.laid["clips"] if self.desk else ():
            (a, b), still = clip["match"], bool(clip.get("frozen"))
            for layer in COVERS:
                say = self.desk.now.get(layer)
                when = say.get("when") if isinstance(say, dict) else None
                for first, last in ([[a, b]] if say and when is None else when or ()):
                    if min(last, b) - max(first, a) > .01 or still and first <= a <= last:
                        out.append({"key": f"cover:{layer}:{first:g}:{last:g}:{clip['name']}" if when else f"cover:{layer}:{clip['name']}", "layer": layer, "a": first, "b": last, "whole": not when, "piece": clip["name"],
                                    "start": at + max(first, a) - a, "end": at + (clip["long"] if still else min(last, b) - a), "light": bool(clip.get("light"))})
            at += clip["long"]
        return out

    def get_layers(self):
        """The rows of sound: name, loudness, mute, solo."""
        if not self.desk:
            return []
        from aov.scene.film_post import loudness
        now, mute = {k: v for k, v in self.desk.now.items() if k != "mix"}, self.desk.now.get("mix", {}).get("mute", ())
        gains = {**loudness(now), **{k: v for k, v in self.desk.now.get("mix", {}).items() if k != "mute"}}
        return [{"name": k, "loud": gains[k], "mute": k in mute, "solo": k in self.solo} for k in ("music", "game", "voices", "sfx") if k in LAYERS and (k != "voices" or self.voices())]

    def voices(self):
        return bool(self.desk.script().get("voices"))

    @Slot(str, result="QVariantList")
    def choices(self, key):
        """What can be chosen for a mark, with everything a slider needs to know."""
        index = next((n for n, m in enumerate(self.desk.marks) if m["key"] == key), None) if self.desk else None
        if index is None:
            return []
        specs, tool = self.desk.keyframes.catalog(), self.desk.keyframes
        rows = []
        for row in self.desk.choices(index):
            spec = specs[row["name"]]
            why = "fps" if row["jerky"] and not row["why"] else row["why"]
            rows.append({**row, "why": why, "group": spec["kind"], "params": [{"name": k, "low": v[0], "high": v[1], "unit": v[2]} for k, v in spec["params"].items()],
                         "time": row["name"] in tool.TIME})
        return rows

    @Slot(result="QVariantMap")
    def eases(self):
        """{name: its height at 49 even steps}, as the skill makes it: the interface draws, but does not know the formulas."""
        from aov.scene.film_post import tool
        make = tool("keyframes")
        return {name: [round(make.easing(name)(k / 48), 4) for k in range(49)] for name in make.EASES}

    @Slot(result="QVariantList")
    def made(self):
        """[[first, last]] of the pictures that are ready."""
        out = []
        for n, ready in enumerate(self.pictures.ready() if self.pictures else ()):
            if ready and out and out[-1][1] == n - 1:
                out[-1][1] = n
            elif ready:
                out.append([n, n])
        return out

    def set_rate(self, rate):
        if rate != self._rate:
            self._rate = rate
            if self._playing:
                self.seek(self._frame)
            self.played.emit()

    def set_share(self, share):
        """How large the pictures of the preview are; the film itself is always written in full."""
        if share in SHARES and share != self.share_now():
            self._share = share
            self.played.emit()
            if self.desk:
                self.stop()
                self.open(self.desk.path)

    def share_now(self):
        return self._share or (self.desk.share if self.desk else SHARES[1])

    def set_loop(self, on):
        self._loop = on
        self.played.emit()

    def set_snap(self, on):
        self._snap = on
        self.played.emit()

    def song_name(self):
        return Path((self.desk.now.get("music") or {}).get("file", "")).stem if self.desk else ""

    def share(self):
        ready = self.pictures.ready() if self.pictures else []
        return sum(ready) / len(ready) if ready else 0.0

    ready = Property(bool, lambda self: self.desk is not None, notify=opened)
    loading = Property(bool, lambda self: self.busy_, notify=opened)
    text = Property(str, lambda self: self._text, notify=said)
    fps = Property(float, lambda self: self.desk.fps if self.desk else 30, notify=opened)
    ratio = Property(float, lambda self: self.desk.size[0] / self.desk.size[1] if self.desk else 16 / 9, notify=opened)
    long = Property(float, lambda self: self.desk.film.count / self.desk.fps if self.desk else 0.0, notify=edited)
    time = Property(float, lambda self: self.now() if self.desk else 0.0, notify=moved)
    playing = Property(bool, lambda self: self._playing, notify=played)
    rate = Property(float, lambda self: self._rate, set_rate, notify=played)
    share_ = Property(float, share_now, set_share, notify=played)
    small = Property("QVariantList", lambda self: [[s, *(2 * round(v * s / 2) for v in self.desk.size)] for s in SHARES] if self.desk else [], notify=opened)
    trying_ = Property("QVariantMap", lambda self: self.trial["values"] if self.trial else {}, notify=tasted)
    stills_ = Property("QVariantMap", lambda self: self.pictures_of, notify=stilled)
    loop = Property(bool, lambda self: self._loop, set_loop, notify=played)
    snap = Property(bool, lambda self: self._snap, set_snap, notify=played)
    picked = Property("QStringList", lambda self: self._picked, notify=chosen)
    pieces = Property("QVariantList", get_pieces, notify=edited)
    marks = Property("QVariantList", get_marks, notify=edited)
    beats = Property("QVariantList", get_beats, notify=beaten)
    sounds = Property("QVariantList", get_sounds, notify=edited)
    covers = Property("QVariantList", get_covers, notify=edited)
    layers = Property("QVariantList", get_layers, notify=edited)
    style = Property(str, lambda self: (self.desk.now_style or "") if self.desk else "", notify=edited)
    video = Property(bool, lambda self: bool(self.desk and self.desk.video()), notify=opened)
    song_ = Property(str, song_name, notify=edited)
    sound_busy = Property(bool, lambda self: self.hearing, notify=sounded)
    filled_ = Property(float, share, notify=filled)
    can_undo = Property(bool, lambda self: bool(self.desk and self.desk.past), notify=edited)
    can_redo = Property(bool, lambda self: bool(self.desk and self.desk.future), notify=edited)

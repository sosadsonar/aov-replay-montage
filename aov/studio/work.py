"""What the window knows besides the timeline: the recorded matches, the fights of one, the film that is being made, and the commands that run.

It holds no rules of its own. Every list comes from a command of this repository with --json, everything that takes long is such a command in a process
of its own, and what is chosen is written to the project (aov/scene/project.py). So the same film can be made without the window.
"""
from collections import deque
import json
import os
from pathlib import Path
import re
import shutil
import signal
import sys
import time

from PySide6.QtCore import Property, QObject, QProcess, QProcessEnvironment, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices

from aov import __version__, paths
from aov.core import machine, words
from aov.replay.fights import FORMAT, heat
from aov.scene.clip_rows import bodiless, outdated
from aov.scene.film_unreal import FULL, ROOM_DEPTH
from aov.scene.project import ENDING, problem
from aov.studio import art, colours
from aov.studio.keys import Keys

HOME = paths.OUT / "studio"                              # what the window keeps for itself
MANY = 100                                               # films in the list of the first screen
FILMS = paths.OUT / "films"                              # <name>/<name>.aovm of films begun here; older ones are called film.json
SHARE = re.compile(r"^(?:PICTURE|PART) (\d+)/(\d+)")
NUMBERED = re.compile(r"^(\d{5})(\..*)$")
PLAYED = re.compile(r"^game (\d+) s")
STEP = re.compile(r"^== (.+)$")                         # of aov.update
PLUGGED, SEVERAL = re.compile(r"^phone: (.+)$"), re.compile(r"^phones: (.+)$")
PHONE = {"device": "yes", "none": "no", "unauthorized": "ask", "authorizing": "look", "connecting": "look"}     # adb's words; any other: "blind"
VIDEOS = ".mp4", ".mov", ".mkv", ".webm"
LICENCE = "https://github.com/sosadsonar/aov-replay-montage/blob/main/LICENSE"
AGAIN, TRIES = 4000, 3                                   # ms between, and how often a phone is asked that has just started
SOON = 10000                                             # ms after which a phone that is still being looked for is not there, or waits to be allowed


def read(file, other):
    try:
        return json.loads(Path(file).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return other


def write(file, data):
    file = Path(file)
    file.parent.mkdir(parents=True, exist_ok=True)
    half = file.with_name(file.name + ".part")
    half.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    half.replace(file)


def url(file):
    return QUrl.fromLocalFile(str(file)).toString() if file else ""


def numbered(folder):
    """(how many pictures are in a folder, how a name goes on after its number); while Unreal renders, the names are longer."""
    found = [m for m in (NUMBERED.match(f.name) for f in Path(folder).glob("*.*g")) if m and "WorldDepth" not in m[2]] if folder else []
    return len(found), found[0][2] if found else ""


PATIENCE = 20                                            # seconds a stopped command has to close what it started


class Job(QObject):
    """One command. heavy: waits for the other heavy ones, because they need all of the computer."""
    ended = Signal(object)

    def __init__(self, parent, kind, name, words, heavy=True, line=None, done=None):
        super().__init__(parent)
        self.kind, self.name, self.words, self.heavy, self.line, self.done = kind, name, [str(w) for w in words], heavy, line, done
        self.state, self.share, self.said, self.out, self.rest, self.begun, self.stopped = "queue", 0.0, deque(maxlen=60), [], b"", 0.0, False
        self.group = self.told = 0
        self.names, self.first, self.least = [], None, None     # of a render: its shots; (pictures, when) of the first one drawn; the fewest seen before that
        self.process = QProcess(self, workingDirectory=str(paths.REPO))
        if os.name == "posix":                           # a group of its own: what it has started, such as Unreal, is stopped with it
            self.process.setUnixProcessParameters(QProcess.UnixProcessFlag.CreateNewSession)
        self.process.readyReadStandardOutput.connect(self.hear)
        self.process.readyReadStandardError.connect(lambda: self.said.extend(bytes(self.process.readAllStandardError()).decode(errors="replace").splitlines()))
        self.process.finished.connect(self.finish)
        self.process.errorOccurred.connect(lambda e: e == QProcess.ProcessError.FailedToStart and self.finish(-1))

    def start(self, phone=""):
        """phone: the one its adb commands go to, when there are several."""
        self.state, self.begun = "run", time.monotonic()
        if phone:
            world = QProcessEnvironment.systemEnvironment()
            world.insert("ANDROID_SERIAL", phone)
            self.process.setProcessEnvironment(world)
        program, *words = [sys.executable, "-u", "-m", *self.words]
        if self.heavy:                                   # when memory runs out, it falls alone: the window goes on
            program, *words = machine.apart([program, *words])
        self.process.start(program, words)

    def hear(self, last=False):
        *lines, self.rest = (self.rest + bytes(self.process.readAllStandardOutput())).split(b"\n")
        if last and self.rest:
            lines, self.rest = [*lines, self.rest], b""
        for text in lines:
            text = text.decode(errors="replace").rstrip("\r")           # Windows ends its lines with both
            if found := SHARE.match(text):
                self.share = int(found[1]) / max(int(found[2]), 1)
            else:
                self.out.append(text)
            if self.line:
                self.line(self, text)

    def finish(self, code, how=QProcess.ExitStatus.NormalExit):
        if self.state in ("done", "failed"):
            return
        if how == QProcess.ExitStatus.CrashExit and code == 9 and not self.stopped:
            self.said.append(FULL)                       # nobody else sends that signal
        if self.stopped and self.alive():                # Unreal takes seconds to close; until then nobody else may use its project
            if time.monotonic() - self.told > PATIENCE:
                self.kill(hard=True)
            QTimer.singleShot(200, self, lambda: self.finish(code, how))
            return
        self.hear(last=True)
        self.state = "done" if code == 0 else "failed"
        self.ended.emit(self)

    def problem(self):
        """The last line that says something."""
        return "" if self.state != "failed" or self.stopped else next((t.strip() for t in reversed([*self.out[-5:], *self.said]) if t.strip()), "it stopped without a word")

    def stop(self):
        if self.stopped:
            return
        self.stopped, self.told = True, time.monotonic()
        if self.state == "queue":
            self.state = "failed"
            self.ended.emit(self)
        else:
            self.group = self.process.processId()
            self.kill()

    def alive(self):
        """Something the command has started is still there after it."""
        if os.name != "posix" or not self.group:
            return False
        try:
            os.killpg(self.group, 0)
        except ProcessLookupError:
            return False
        return True

    def kill(self, hard=False):
        number = self.group or self.process.processId()
        if os.name == "posix" and number:
            try:
                os.killpg(number, signal.SIGKILL if hard else signal.SIGTERM)
            except ProcessLookupError:
                pass
        elif number:                                     # Windows: a program without a window does not hear a polite word
            machine.end_tree(number)
        else:
            self.process.kill()


class Work(QObject):
    steered, listed, opened, picked, worked, said, filmed, rendered, wrote, coloured = (Signal() for _ in range(10))

    def __init__(self, parent=None):
        super().__init__(parent)
        self.kept = {"lang": "vi", "films": [], **read(HOME / "state.json", {})}
        if self.kept["lang"] not in {one["code"] for one in words.languages()}:
            self.kept["lang"] = "vi"
        self._step, self._mode, self._text = "match", "match", ""
        self.worn = colours.wear(*self.look_kept())
        self.keys_, self.read_films = Keys(self), {}
        self.jobs, self.rows, self.phone, self.told, self._match, self._films = [], [], "look", {}, "", []
        self.vain = set()                                # scenes that were built since the film was opened
        self.kept_old, self.anew = set(), set()          # clips that stay as an older version made them, for what was rendered from them; those that shall be made again all the same
        self.tries, self.asked_phone, self.looks = 0, False, 0       # asked_phone: its list is known
        self.phones = []                                 # those that can be read; get_phone() is the one that is
        self.found, self.doing = [], ""                  # the programs that are needed (aov.core.tools); what aov.update is at
        self.lacks = {"files": [], "phone": False}       # files of the game without which no replay can be played (aov.replay.matches)
        self._chosen, self._fight, self.film, self.takes, self.bench = [], 0, None, None, None
        self.shots, self.laid, self.asked, self.output, self.told_of, self.begun = [], False, False, "", "", 0
        self.watch = QTimer(self, interval=1500, timeout=self.count)
        self.redraw = QTimer(self, interval=1200, singleShot=True, timeout=self.redrawn)
        self._size, self._clean = "1080", False
        self.scan()

    def start(self):
        """Looks for matches and waits for a phone; apart from __init__, so that tests can do without."""
        self.look()
        self.wait_for_phone()
        self.look_for_tools()

    def wait_for_phone(self):
        def ended(job):                                  # it never does by itself; if it does, "looking" would stand there for ever
            if not job.stopped:
                self.plug(job, "phone: none")
                QTimer.singleShot(AGAIN, self, self.wait_for_phone)
        self.run("watch", "phone", ["aov.core.device"], heavy=False, line=self.plug, done=ended)
        self.look_no_longer("no")

    def look_no_longer(self, then):
        self.looks += 1

        def end(turn=self.looks):
            if turn == self.looks and self.phone == "look":
                self.phone = then
                self.listed.emit()
        QTimer.singleShot(SOON, self, end)

    def keep(self):
        write(HOME / "state.json", self.kept)

    # --- how the window looks
    def look_kept(self):
        """(palette, accent) that was chosen; accent "": the one the palette brings."""
        look = self.kept.get("look")
        return (str(look.get("palette", colours.USUAL)), str(look.get("accent", ""))) if isinstance(look, dict) else (colours.USUAL, "")

    def put_on(self, name, accent):
        try:
            self.worn = colours.wear(name, accent)
        except (KeyError, ValueError) as problem:        # rules of one's own that cannot be read
            self.worn = colours.wear(colours.USUAL)
            self.tell(str(problem))
        self.coloured.emit()

    @Slot(str, str)
    def try_look(self, name, accent):
        """The whole window in other colours for as long as the mouse is over them; "" ends it."""
        self.put_on(*((name, accent) if name else self.look_kept()))

    @Slot(str, str)
    def wear_look(self, name, accent):
        self.kept["look"] = {"palette": name, "accent": accent}
        self.keep()
        self.put_on(name, accent)

    @Slot(result="QVariantList")
    def palettes(self):
        return colours.listing()

    LANE = {"attacks": True, "spells": False, "empty": True, "alone": False}      # what the lane of a fight shows besides the skills; alone: only of the hero of the film

    @Slot(str, bool)
    def show_in_lane(self, name, on):
        self.kept["lane"] = {**self.kept.get("lane", {}), name: on}
        self.keep()
        self.steered.emit()

    def set_hovering(self, on):
        if on != self.kept.get("hovering", True):
            self.kept["hovering"] = on
            self.keep()
            self.steered.emit()

    @Slot(str)
    def show_folder(self, which):
        folder = {"films": FILMS, "lab": paths.LAB}[which]
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder if folder.exists() else folder.parent)))

    @Slot()
    def show_licence(self):
        QDesktopServices.openUrl(QUrl(LICENCE))

    @Slot(str)
    def tell(self, text=""):
        self._text = text
        self.said.emit()

    # --- commands
    def run(self, kind, name, words, **how):
        job = Job(self, kind, name, words, **how)
        job.ended.connect(self.after)
        self.jobs.append(job)
        self.next()
        return job

    def next(self):
        free = not any(j.heavy and j.state == "run" for j in self.jobs)
        shot = self.takes.shot() if self.takes else None
        seen = f"{self.takes.film.get('match')} {shot.get('fight')}" if shot else None
        for job in sorted(self.jobs, key=lambda j: not (j.kind == "scene" and j.name == seen)):         # the scene one waits for goes before the others
            if job.state == "queue" and (free or not job.heavy):
                free = free and not job.heavy
                job.start(self.get_phone())
        self.worked.emit()

    def after(self, job):
        self.jobs.remove(job)
        if job.problem():
            self.tell("no-memory" if FULL in job.problem() else job.problem())
        if job.done:
            job.done(job)
        self.next()
        job.deleteLater()

    def busy(self, kind, name=None):
        return next((j for j in self.jobs if j.kind == kind and name in (None, j.name)), None)

    def close(self):
        for job in list(self.jobs):
            job.done = None
            job.process.finished.disconnect()
            job.kill()
        for job in self.jobs:
            job.process.waitForFinished(3000) or job.process.kill()
        self.jobs.clear()

    @Slot(str, str)
    def cancel(self, kind, name):
        job = self.busy(kind, name or None)
        if job:
            job.stop()

    # --- the matches
    def look(self):
        """The replays on this computer."""
        def got(job):
            if job.state == "done":
                data = json.loads("\n".join(job.out))
                self.lacks = data["lacks"]
                self.show(data["matches"])
        self.run("list", "here", ["aov.replay.matches", "--json"], heavy=False, done=got)

    def look_for_tools(self):
        def got(job):
            if job.state == "done":
                self.found = json.loads("\n".join(job.out))
                self.listed.emit()
        self.run("tools", "", ["aov.core.tools", "--json"], heavy=False, done=got)

    @Slot(str)
    def get_tool(self, name):
        """Fetches what may be fetched, else opens the page where it is."""
        row = next((r for r in self.found if r["name"] == name), None)
        if row and not row["get"]:
            QDesktopServices.openUrl(QUrl(row["page"]))
        elif row and not self.busy("get", name):
            self.run("get", name, ["aov.core.tools", "--get", name], heavy=False, line=lambda job, text: self.worked.emit(), done=lambda job: self.look_for_tools())

    @Slot()
    def fetch_game(self):
        """The files of the game: from the phone, or only prepared when they are here already."""
        if self.busy("game"):
            return
        words = ["aov.update", "--sound"] if self.lacks["phone"] else ["aov.update", "--no-phone"]

        def line(job, text):
            if found := STEP.match(text):
                self.doing = found[1]
                self.worked.emit()

        def done(job):
            self.doing = ""
            self.look()
        self.run("game", "", words, line=line, done=done)

    def show(self, rows, whole=False):
        """whole: the phone was read as well. Else what is known of it stays."""
        for row in rows:                                 # a match may have been played to its end while this list was made
            row["read"] = row["read"] or (paths.OUT / "native-battle" / f"{row['match']}.pkl.gz").exists()
        known = {r["match"] for r in rows}
        self.rows = rows if whole else sorted([*rows, *(r for r in self.rows if not r["here"] and r["match"] not in known)], key=lambda r: r["start"] or 0, reverse=True)
        gone = bool(self._match) and self._match not in {r["match"] for r in self.rows}
        if self.rows and (gone or not self._match):
            self._match = next((r["match"] for r in self.rows if r["read"]), self.rows[0]["match"])
        elif gone:
            self._match = ""
        self.listed.emit()
        if gone:
            self.opened.emit()
        for row in self.rows:
            if row["read"] and row["match"] not in self.told:
                self.ask(row["match"])

    def plug(self, _, text):
        """A phone was plugged in, allowed on its screen, or unplugged: a line of aov.core.device."""
        if found := SEVERAL.match(text):
            self.phones = json.loads(found[1])           # the line about the state comes right after it
        if not (found := PLUGGED.match(text)):
            return
        self.phone, self.tries, self.asked_phone = PHONE.get(found[1], "blind"), 0, False
        self.look_no_longer("ask")
        for job in [j for j in self.jobs if j.kind == "list" and j.name == "phone"]:
            job.stop()                                   # it asked the phone that was there before
        if self.phone == "yes":
            self.listed.emit()
            self.peek()
        else:
            self.show([r for r in self.rows if r["here"]], whole=True)

    def get_phone(self):
        """The serial of the phone that is read: the one that was chosen, as long as it is there."""
        serials = [p["serial"] for p in self.phones]
        return self.kept["phone"] if self.kept.get("phone") in serials else serials[0] if serials else ""

    @Slot(str)
    def use_phone(self, serial):
        if serial == self.get_phone() or self.busy("fetch") or self.busy("game"):
            return
        self.kept["phone"] = serial
        self.keep()
        self.show([r for r in self.rows if r["here"]], whole=True)               # the replays of the other one are not on this one
        self.plug(None, "phone: device")

    def peek(self):
        """The replays that are on the phone only."""
        if self.phone != "yes" or any(j.kind == "list" and j.name == "phone" and not j.stopped for j in self.jobs):
            return

        def got(job):
            if job.stopped:
                return
            data = json.loads("\n".join(job.out)) if job.state == "done" else {"phone": ""}
            if data["phone"] is True:
                self.asked_phone, self.lacks = True, data["lacks"]
                return self.show(data["matches"], whole=True)
            self.tries += 1                              # adb answers before a phone that starts has opened its storage
            if self.tries < TRIES:
                QTimer.singleShot(AGAIN, self, self.peek)
            else:
                self.phone = "blind"
                self.listed.emit()
        self.run("list", "phone", ["aov.replay.matches", "--phone", "--json"], heavy=False, done=got)

    @Slot()
    def again(self):
        """Looks on the phone once more: a match may have been played since."""
        if self.phone in ("yes", "blind"):
            self.phone, self.tries = "yes", 0
            self.listed.emit()
            self.peek()

    def ask(self, match, fresh=False):
        """The kills and fights of a match; kept, because the same record always says the same."""
        record, kept = paths.OUT / "native-battle" / f"{match}.pkl.gz", HOME / f"told-{match}.json"
        clips = paths.OUT / "montage" / match / "clips.json"
        newest = max((f.stat().st_mtime for f in (record, clips) if f.exists()), default=0)

        def take(data):
            self.told[match] = data
            if self.takes and str(self.takes.film.get("match")) == match:
                self.takes.suggest()
                self.takes.changed.emit()
            self.listed.emit()
            if match == self._match:
                self.opened.emit()
        if not fresh and kept.exists() and kept.stat().st_mtime > newest and (data := read(kept, {})).get("format") == FORMAT:
            return take(data)

        def got(job):
            if job.state == "done":
                data = json.loads("\n".join(job.out))
                write(kept, data)
                take(data)
        if not self.busy("told", match):
            self.run("told", match, ["aov.scene.export_match", match, "--list", "--json"], heavy=False, done=got)

    def state_of(self, row):
        if self.busy("read", row["match"]):
            return "work"
        return "phone" if not row["here"] else "ready" if row["read"] else "bare" if self.lacks["files"] else "new" if row["fits"] else "old"

    def bouts(self, match):
        """[[when, kills of the own side, of the other]] of the fights of a match."""
        ours = self.ours(match)
        return [[f["kills"][0]["at"], sum(self.side(k, ours) for k in f["kills"]), sum(not self.side(k, ours) for k in f["kills"])] for f in self.told[match]["fights"] if f["kills"]]

    def get_matches(self):
        out = []
        for row in self.rows:
            job, told = self.busy("read", row["match"]), self.told.get(row["match"])
            mine = next((h for h in row["heroes"] if h["name"] == row["hero"]), None)
            out.append({"match": row["match"], "hero": row["hero"] or "?", "skin": str((mine or {}).get("skin") or 0), "length": told["length"] if told else row["seconds"] or 0, "start": row["start"] or 0,
                        "state": self.state_of(row), "share": job.share if job else 0, "waits": bool(job and job.state == "queue"), "fights": sum(bool(f["kills"]) for f in told["fights"]) if told else -1,
                        "left": round((time.monotonic() - job.begun) * (1 / job.share - 1)) if job and job.share > .02 else -1,
                        "bouts": self.bouts(row["match"]) if told else []})
        return out

    @Slot(str)
    def select(self, match):
        self._match = match
        self.listed.emit()
        self.opened.emit()

    @Slot()
    def analyse(self):
        """Plays the match with the game's own code."""
        row = next((r for r in self.rows if r["match"] == self._match), None)
        if not row or self.state_of(row) != "new":
            return

        def line(job, text):
            if found := PLAYED.match(text):
                job.share = min(int(found[1]) / max(row["seconds"] or 1, 1), .99)
                self.listed.emit()

        def done(job):
            for one in self.rows:                        # not the row from before: the list may have been made anew meanwhile
                if one["match"] == row["match"]:
                    one["read"] = job.state == "done"
            self.listed.emit()
            if job.state == "done":
                self.ask(row["match"])
        self.run("read", row["match"], ["aov.native.battle", row["match"], "--quiet"], line=line, done=done)
        self.listed.emit()

    @Slot()
    def fetch(self):
        """Copies the replays that are on the phone only."""
        self.run("fetch", "", ["aov.update", "--matches"], heavy=False, done=lambda job: self.look())

    @Slot(QUrl)
    def take(self, file):
        """A replay from anywhere on this computer: .abc with the .abch beside it."""
        file = Path(file.toLocalFile())
        head = file.with_suffix(".abch")
        if not head.exists():
            return self.tell("no-abch")
        if not file.with_suffix(".abc").exists():
            return self.tell("no-abc")
        target = paths.INPUT / "opened"
        target.mkdir(parents=True, exist_ok=True)
        for one in (file.with_suffix(".abc"), head):
            if not (target / one.name).exists():
                shutil.copy(one, target)
        self._match = file.stem
        self.look()

    # --- the fights
    def now(self):
        return self.told.get(self._match)

    def ours(self, match):
        """Which heroes of a match are on the side of the one who recorded it (or of the first hero, when nobody knows who that was)."""
        people, name = self.told[match]["heroes"], next((r["hero"] for r in self.rows if r["match"] == match), None)
        camp = next((h.get("camp") for h in people if h["name"] == name), people[0].get("camp") if people else None)
        return [h.get("camp") == camp for h in people]

    @staticmethod
    def side(kill, ours):
        """A kill counts for the side that did not lose somebody, also when a tower did it."""
        return not ours[kill["who"]]

    def get_fights(self):
        told = self.now()
        if not told:
            return []
        people, ours, out = told["heroes"], self.ours(self._match), []
        who = lambda n: {"name": people[n]["name"], "skin": str(people[n]["skin"] or 0)} if n is not None else {"name": "", "skin": "0"}
        most = max([30, *map(heat, told["fights"])])      # a match in which little happened does not look like a storm
        for f in told["fights"]:
            multi, own, rows = f["multi"], [], f["kills"] or f["blows"]
            if multi:
                own = [k for k in f["kills"] if k["by"] == multi["by"] and multi["from"] - .01 <= k["at"] <= multi["to"] + .01]
            main = own[0] if own else next((k for k in rows if k["by"] == f["main"]), rows[0])
            fallen = own or [k for k in f["kills"] if k is main]
            kills = [{"at": k["at"], "by": who(k["by"]), "who": who(k["who"]), "ours": self.side(k, ours), "joined": k in own, "count": own.index(k) + 1 if k in own else 0} for k in f["kills"]]
            low = [(h, share) for h, share in f.get("low") or ()]                 # who lost most of their health, the lowest first
            foe = next((h for h, _ in low if ours[h] != ours[f["main"]]), None) if low and f["main"] is not None else None
            out.append({"n": f["number"], "start": f["start"], "end": f["end"], "kind": f["kind"], "people": f["people"], "count": min(multi["count"], 5) if multi else 0, "score": f["score"],
                        "place": main["place"] or [0, 0], "at": rows[0]["at"], "last": rows[-1]["at"], "ready": f["ready"], "killer": who(f["main"] if f["main"] is not None else main["by"]),
                        "fallen": [who(k["who"]) for k in fallen], "more": len(kills) - len(fallen), "kills": kills, "foe": who(foe),
                        "low": {**who(low[0][0]), "left": max(1, round(low[0][1] * 100))} if low else {}, "heroes": sorted({people[i]["name"] for i in f["who"]}), "heat": round(heat(f) / most, 3)})
        return sorted(out, key=lambda f: f["at"])

    @Slot("QVariantList", bool)
    def choose(self, numbers, on):
        self._chosen = sorted({*self._chosen, *map(int, numbers)} if on else {*self._chosen} - {*map(int, numbers)})
        self.picked.emit()

    @Slot(int)
    def see(self, number):
        self._fight = number
        self.picked.emit()

    @Slot()
    def enter(self):
        """From the match to its fights."""
        fights = self.get_fights()
        if fights:
            if self._fight not in [f["n"] for f in fights] or self._entered != self._match:
                self._fight, self._chosen, self._entered = next((f["n"] for f in fights if f["kills"]), fights[0]["n"]), [], self._match
            self._mode = "match"
            self.picked.emit()
            self.go("fight")

    _entered = ""

    # --- the films
    def scan(self):
        """The films begun here and those opened lately, the newest first."""
        files = {Path(f) for f in self.kept["films"]} | set(FILMS.glob("*/film.json")) | set(FILMS.glob(f"*/*{ENDING}"))
        self._films = []
        for when, file in sorted(((f.stat().st_mtime, f) for f in files if f.exists()), reverse=True)[:MANY]:
            if self.read_films.get(file, (0,))[0] == when:       # only what changed is read again: there may be many
                self._films.append(self.read_films[file][1])
                continue
            film = read(file, {})
            shots = film.get("shots") or []
            seconds = sum(s["span"][1] - s["span"][0] for s in shots if "span" in s)
            self._films.append({"file": str(file), "title": film.get("title", file.stem), "shots": len(shots), "seconds": seconds})
            self.read_films[file] = when, self._films[-1]

    def film_data(self):
        return read(self.film, {}) if self.film else {}

    @Slot(QUrl)
    def open(self, file):
        self.open_file(file.toLocalFile())

    @Slot(str)
    def open_file(self, file):
        """A project, a film.json, or the folder of a raw export, whose raw.json names its film."""
        file = Path(file).expanduser()
        if file.is_dir():
            file = Path(read(file / "raw.json", {}).get("film", file / "film.json"))
        film = read(file, {})
        if film.get("film"):                             # raw.json or dressed.json was chosen
            file = Path(film["film"])
            film = read(file, {})
        if wrong := problem(film):
            return self.tell(wrong)
        if self.bench and (self.bench.busy_ or self.bench.desk and Path(self.bench.desk.film_path).resolve() != file.resolve()):
            self.bench.clear()
        self.film, self._mode = file.resolve(), "match" if "match" in film else "video"
        self.tell("")                                    # it was about the film before
        self.vain.clear()
        self.kept_old, self.anew, self.wants_scene = set(), set(), False
        self.shots, self.laid, self.output = [], False, ""
        self.kept["films"] = [str(self.film), *(f for f in self.kept["films"] if f != str(self.film))][:MANY]
        self.keep()
        if film.get("match") and str(film["match"]) != self._match:
            self._match = str(film["match"])
        self.takes.open(self.film)
        self.scan()
        self.listed.emit()
        self.opened.emit()
        self.filmed.emit()                               # what it costs to render, and its pictures a second
        self.steered.emit()
        step = "shots" if self._mode == "match" else "edit"
        if step == "edit" == self._step:
            self.lay()                                   # go() does nothing where one already is
        self.go(step)
        self.prepare()
        self.status()

    @Slot()
    def begin(self):
        """A film of the chosen fights, with the shots that suit them."""
        told, numbers = self.now(), list(self._chosen)
        first = next(f for f in told["fights"] if f["number"] == numbers[0])
        base = f"{told['heroes'][first['main']]['name'] if first['main'] is not None else 'film'}-{'-'.join(map(str, numbers[:6]))}-{self._match[-4:]}"
        for film in self._films:                         # the same fights were begun before: go on with them
            data = read(film["file"], {})
            if str(data.get("match")) == self._match and list(dict.fromkeys(s.get("fight") for s in data.get("shots", []))) == numbers:
                return self.open_file(film["file"])
        folder = next(f for f in (FILMS / base, *(FILMS / f"{base}-{k}" for k in range(2, 1000))) if not f.exists())
        folder.mkdir(parents=True)
        self.run("begin", folder.name, ["aov.scene.film_shots", self._match, *numbers, "-o", folder / (folder.name + ENDING)], heavy=False,
                 done=lambda job: self.open_file(str(folder / (folder.name + ENDING))) if job.state == "done" else folder.rmdir())

    @Slot()
    def prepare_now(self):
        self.vain.clear()
        self.prepare()

    def prepare(self):
        """Exports the 3D scenes a film needs, then draws its light pictures."""
        film = self.film_data()
        if "match" not in film or "folder" not in film:
            return
        folder, match = Path(film["folder"]).expanduser(), str(film["match"])
        made = read(folder / "clips.json", {})
        shots, done = [s for s in film.get("shots", ()) if "fight" in s and "clip" in s], self.film.with_suffix(".pictures")
        old = {s["clip"] for s in shots if outdated(made.get(s["clip"], {}))}
        rendered = {s["name"]: s["clip"] for s in shots if s["clip"] in old for name in (s["name"], f"raw-{s['name']}") if any((done / name).glob("*.*"))}
        if rendered and not self.shots:                  # whether those pictures are still good is not known yet
            self.wants_scene = True
            return self.status()
        states = {r["name"]: r.get("state") for r in self.shots}
        self.kept_old = {clip for name, clip in rendered.items() if states.get(name) == "final"} - self.anew          # a new scene would make hours of rendering worthless: only when asked for
        again = lambda clip: bodiless(made.get(clip, {})) or clip in old and clip not in self.kept_old
        lacks = list(dict.fromkeys(s["fight"] for s in shots if not (folder / f"{s['clip']}.glb").exists() or again(s["clip"])))
        lost = [n for n in lacks if f"{match} {n}" in self.vain]
        if any(s["fight"] in lost and not (folder / f"{s['clip']}.glb").exists() for s in shots):
            return                                       # tried and failed; the job says why, and the button tries again
        lacks = [n for n in lacks if n not in lost]
        if self.rename(match, [s for s in shots if s["fight"] in lacks and not (folder / f"{s['clip']}.glb").exists()]):
            return self.prepare()
        for number in lacks:
            if not self.busy("scene", f"{match} {number}"):
                self.run("scene", f"{match} {number}", ["aov.scene.export_match", match, "--fights", number, "--format", "glb"], done=self.scened)
        if lacks:
            return
        if any(s.get("aim") == [] and (folder / f"{s['clip']}.glb").exists() for s in shots):
            if not self.busy("aim"):
                self.takes.save()
                self.run("aim", str(self.film), ["aov.studio.aim", self.film], heavy=False, done=self.aimed)
        else:
            self.sketch()

    wants_scene = False

    @Slot()
    def build_anew(self):
        """The 3D scene of the shot looked at once more, with the bodies as they are made today. What was rendered from the old one has to be rendered again."""
        shot = self.takes.shot()
        if shot and "clip" in shot:
            self.anew.add(shot["clip"])
            self.vain.clear()
            self.prepare()

    def rename(self, match, shots):
        """The clip of a fight is called otherwise than when the film was begun, because its window grew: the shots take the new name. Whether there were any."""
        names = {f["number"]: f["clip"] for f in self.told.get(match, {}).get("fights", ())}
        new = {s["name"]: names[s["fight"]] for s in shots if names.get(s["fight"], s["clip"]) != s["clip"]}
        if not new:
            return False
        from aov.scene.film_edit import save
        self.takes.save()
        film = self.film_data()
        for shot in film["shots"]:
            if shot["name"] in new:
                shot["clip"] = new[shot["name"]]
        save(self.film, film)
        self.takes.renew("clip")
        return True

    def aimed(self, job):
        """The cameras stand where nothing hides the heroes; aim.py has written them."""
        if job.name == str(self.film):
            for key in ("camera", "aim", "unreal") if job.state == "done" else ():
                self.takes.renew(key)
            self.takes.suggest()
            self.takes.changed.emit()
            self.takes.again()
            self.sketch()

    def scenes_cost(self, count):
        """Seconds that so many 3D scenes take, by how long they took here before."""
        return count * self.kept.get("per_scene", 45)

    def scened(self, job):
        if job.state == "done" and job.begun:
            took = time.monotonic() - job.begun
            self.kept["per_scene"] = round(.7 * self.kept["per_scene"] + .3 * took if "per_scene" in self.kept else took, 1)
            self.keep()
        self.vain.add(job.name)                          # once is enough: a scene that still lacks something would be built for ever
        if job.state == "done":
            film = self.film_data()
            glb = next((Path(film["folder"]).expanduser() / f"{s['clip']}.glb" for s in film.get("shots", ()) if "clip" in s), None)
            if not (HOME / "map.jpg").exists() and glb and glb.exists():
                self.run("map", "", ["aov.studio.light", glb, "--map", HOME / "map.jpg"], heavy=False, done=lambda job: self.opened.emit())
            self.ask(str(film.get("match")), fresh=True)
            self.takes.again()
            self.takes.changed.emit()
            if not self.busy("scene"):
                self.prepare()

    def reshaped(self):
        """A shot was changed: its small pictures are drawn again when the hands rest."""
        if self._step == "shots" and self._mode == "match":
            self.redraw.start()

    def redrawn(self):
        if self._step == "shots" and not self.busy("scene") and not self.busy("aim") and not self.lacking():
            self.sketch()

    def sketch(self, then=None):
        """Light pictures of all shots that changed; then: called with True when they are there. Where the timeline waits for them it is laid."""
        self.takes.save()
        if then is None and self._step == "edit":
            then = lambda good: good and self.dress()
        if self.busy("light"):                           # it read film.json before this change: once more after it
            self.busy("light").done = lambda job: self.sketch(then)
            return

        def done(job):
            self.scan()
            self.takes.changed.emit()
            self.filmed.emit()
            self.status()
            if then:
                then(job.state == "done")
        self.run("light", str(self.film), ["aov.studio.light", self.film], heavy=False, done=done)

    def price(self):
        """Seconds that all shots take to render, by what a picture took here before."""
        film = self.film_data()
        from aov.scene.film_raw import rate
        each = lambda s: rate(film, s) * (s["span"][1] - s["span"][0] + 2 * film.get("raw", {}).get("handles", .5))
        return sum(each(s) for s in film.get("shots", ()) if "span" in s) * self.pace() if film else 0.0

    @Slot(str)
    def draft(self, name):
        """Real pictures of one shot, a few of them, with the engine of the film."""
        if not self.busy("draft", name):
            self.run("draft", name, ["aov.scene.film", self.film, "draft", name], done=lambda job: job.state == "done" and self.filmed.emit())

    # --- the render
    def status(self):
        """Which shots are rendered; film.py knows."""
        if self._mode != "match" or not self.film:
            return
        self.takes.save()

        def got(job):
            if job.state == "done" and job.name == str(self.film):
                self.shots = json.loads("\n".join(job.out))
                self.count()
                if self.wants_scene:
                    self.wants_scene = False
                    self.prepare()
        if self.busy("status"):                          # it read the film before this change: once more after it
            self.busy("status").done = lambda job: self.status()
        else:
            self.run("status", str(self.film), ["aov.scene.film", self.film, "status", "--json"], heavy=False, done=got)

    def raw_folder(self, name):
        return self.film.with_suffix(".pictures") / f"raw-{name}"

    def count(self):
        """How far the shots are by now, from the pictures that lie there."""
        job = next((j for j in self.jobs if j.kind == "render" and j.state == "run"), None)
        for row in self.shots:
            if job and row["name"] in job.names and row["state"] != "final" and "count" in row:
                row["done"] = min(numbered(self.raw_folder(row["name"]))[0], row["count"])
        if job:
            made = sum(r.get("done", 0) for r in self.shots if r["name"] in job.names)       # finished shots too, or the next one would seem slow
            job.least = made if job.least is None else min(job.least, made)
            if job.first is None:
                if made > job.least:                     # Unreal has begun to draw; what lay there from a render that was stopped does not count
                    job.first = made, time.monotonic()
                    self.kept["until_first"] = round(job.first[1] - job.begun)
            elif made - job.first[0] > 20:               # what a picture of this size takes here
                self.kept.setdefault("per_picture", {})[self.size_word()] = round((time.monotonic() - job.first[1]) / (made - job.first[0]), 2)
        else:
            self.watch.stop()
        self.rendered.emit()

    @Slot("QStringList")
    def render(self, names):
        """Real pictures of these shots; several in one command, so that two editors can share them."""
        waiting = {n for j in self.jobs if j.kind == "render" for n in j.names}
        names = [r["name"] for r in self.shots if r["name"] in names and r["name"] not in waiting and r["state"] not in ("final", "no scene")]
        if not names:
            return
        self.takes.save()
        free = machine.free_memory()
        if free and free < ROOM_DEPTH - 2:               # it may still work, with what other programs have moved out of the way
            self.tell("little-memory")
        job = self.run("render", " ".join(names), ["aov.scene.film", self.film, "pictures", *names], done=self.shot_done, line=lambda job, text: text.startswith("done:") and self.lay_late())
        job.names, job.first = names, None
        self.watch.start()
        self.rendered.emit()

    def lay_late(self):
        """A shot is finished while others are still rendered: the timeline takes it."""
        self.status()
        if self.asked:
            self.lay()

    def shot_done(self, job):
        if job.stopped:
            self.tell("")
        self.keep()
        self.lay_late()

    @Slot()
    def stop_render(self):
        for job in [j for j in self.jobs if j.kind == "render"]:
            job.stop()

    def left(self, rows=None):
        """Seconds until these shots are rendered."""
        rows = [r for r in self.shots if r["state"] not in ("final", "video", "painting", "own")] if rows is None else rows
        left = sum(r.get("count", 0) - (r.get("done", 0) if self.busy_with(r["name"]) else 0) for r in rows)
        begun = any(j.kind == "render" and j.first for j in self.jobs)
        return left * self.pace() + (0 if begun or not left else self.kept.get("until_first", 120))

    def size_word(self):
        return "x".join(map(str, sorted(self.film_data().get("size", [1920, 1080]))))

    def pace(self):
        """Seconds a picture takes, as it was here before; else by its size, from 4.2 s at 1920 x 1080 on one computer.
        "paces" and "ready" in state.json were learnt wrongly by older versions and are not read any more."""
        wide, high = self.film_data().get("size", [1920, 1080])
        return self.kept.get("per_picture", {}).get(self.size_word(), max(.5, 4.2 * wide * high / 1920 / 1080))

    def busy_with(self, name):
        return next((j for j in self.jobs if j.kind == "render" and name in j.names), None)

    def drawn_at(self, name):
        """Pictures a second of what lies in the folder of a shot, which may not be what is wished now; 0 when nobody knows."""
        return read(self.film.with_suffix(".bake") / f"raw-{name}" / "shot.json", {}).get("fps", 0)

    def get_renders(self):
        """The shots for the render screen: how far each is, and where its pictures are."""
        if not self.film:
            return []
        from aov.scene.film_raw import rate
        out, light, film = [], self.film.with_suffix(".light"), self.film_data()
        ready, told = {s["name"]: s for s in self.takes.get_shots()}, {s["name"]: s for s in film.get("shots", ())}
        for n, row in enumerate(self.shots):
            shot, job = ready.get(row["name"]), self.busy_with(row["name"])
            if not shot or "count" not in row:
                continue
            own, hand = told.get(row["name"], {}).get("own"), self.film.with_suffix(".hand") / row["name"]
            state = row["state"] if row["state"] in ("final", "own") else ("queue" if job.state != "run" else "render" if row["done"] else "ready") if job else row["state"]
            much, ending = numbered(self.raw_folder(row["name"]))
            sketched, _ = numbered(light / row["name"])
            stamp = light / row["name"] / "stamp"
            out.append({"name": row["name"], "n": n + 1, "says": shot["says"], "long": row["seconds"], "state": state, "done": row["done"] if state in ("final", "render", "part", "own") else 0, "count": row["count"],
                        "fps": row["fps"], "folder": url(self.raw_folder(row["name"])), "ending": ending, "light": url(light / row["name"]) if sketched else "", "sketched": sketched,
                        "stamp": str(int(stamp.stat().st_mtime) if stamp.exists() else 0), "cost": self.left([row]), "there": shot["there"], "real": much, "hands": [k for k in ("unreal", "blender") if (hand / k).is_dir()], "mine": bool(own), "own_": bool(own and row["state"] == "own"),
                        "own_folder": url(own["folder"]) if own else "", "shift": own.get("shift", 0) if own else 0, "raw_fps": self.drawn_at(row["name"]) or (rate(film, told[row["name"]]) if row["name"] in told else row["fps"]),
                        "wants": rate(film, told[row["name"]]) if row["name"] in told else row["fps"], "chosen": told.get(row["name"], {}).get("raw", {}).get("fps") or film.get("raw", {}).get("fps") or 0})
        return out

    @Slot("QVariantList", int)
    def set_rate(self, names, fps):
        """Pictures a second that these shots are rendered with, []: all of them; 0 leaves it to the app."""
        from aov.scene.film_raw import choose
        if not self.film:
            return
        self.takes.save()
        film = read(self.film, {})
        choose(film, fps or None, list(names))
        write(self.film, film)
        self.takes.film.pop("raw", None)
        self.takes.film.update({k: film[k] for k in ("raw",) if k in film})
        self.takes.renew("raw")
        self.filmed.emit()
        self.status()

    # --- a shot by hand
    @Slot(str, str)
    def hand(self, name, app):
        """Opens a copy of the shot in Unreal or Blender; the first time it has to be made."""
        self.takes.save()
        if not self.busy("hand", name):
            there = (self.film.with_suffix(".hand") / name / app).is_dir()
            self.run("hand", name, ["aov.scene.film_hand", self.film, app, name], heavy=not there, done=lambda job: self.rendered.emit())
            self.rendered.emit()

    @Slot(str, QUrl)
    def take_back(self, name, file):
        self.takes.save()
        if not self.busy("hand", name):
            self.run("hand", name, ["aov.scene.film_hand", self.film, "take", name, file.toLocalFile()], heavy=False, done=lambda job: self.own_changed())

    @Slot(str, bool)
    def use_own(self, name, own):
        self.run("hand", name, ["aov.scene.film_hand", self.film, "use", name, "own" if own else "app"], heavy=False, done=lambda job: self.own_changed())

    def own_changed(self):
        self.takes.renew("own")
        self.lay_late()

    # --- the timeline and the finished film
    def raw(self):
        """raw.json that the timeline is laid from."""
        return self.film.parent / "raw" / "raw.json" if self._mode == "video" else self.film.with_suffix(".light") / "raw.json"

    def lay(self):
        """Puts the film on the cutting table, as its shots are now."""
        self.asked = True
        if self._mode == "video":
            if self.bench.desk is None or self.bench.desk.film_path != self.film:
                self.bench.open(self.raw())
            return
        if self.lacking():
            return self.prepare()                        # it ends in sketch(), which goes on from here
        self.sketch(lambda good: good and self.dress())

    def lacking(self):
        """Whether a shot has no 3D scene yet. Its light picture cannot be drawn before."""
        film = self.film_data()
        return any(not (Path(film["folder"]).expanduser() / f"{s['clip']}.glb").exists() for s in film.get("shots", ()) if "clip" in s) if "folder" in film else False

    @Slot()
    def relay(self):
        """The shots were changed elsewhere, such as the frame of the film."""
        self.takes.save()
        self.lay()

    def dress(self, then=None):
        """Health bars and fog are drawn over the pictures, if the film has any."""
        film = self.film_data()
        if self._mode == "video" or not (film.get("bars") or film.get("fog")):
            self.bench.open(self.raw())
            return then(True) if then else None
        if self.busy("dress"):
            self.busy("dress").done = lambda job: self.dress(then)
            return

        def done(job):
            if job.name != str(self.film):               # another film was opened meanwhile
                return self.dress(then) if self._step == "edit" else None
            if job.state == "done":
                self.bench.open(self.raw().with_name("dressed.json"))
            if then:
                then(job.state == "done")
        self.run("dress", str(self.film), ["aov.scene.film_post", "dress", self.raw(), "--progress"], heavy=False, done=done)

    @Slot("QVariantList")
    def dropped(self, files):
        """Whatever was let go over the first screen: a project, a replay, or videos."""
        files = [QUrl(f) for f in files]
        for file in files:
            ending = Path(file.toLocalFile()).suffix.lower()
            if ending in (ENDING, ".json"):
                return self.open(file)
            if ending in (".abc", ".abch"):
                return self.take(QUrl.fromLocalFile(str(Path(file.toLocalFile()).with_suffix(".abc"))))
        films = [f for f in files if Path(f.toLocalFile()).suffix.lower() in VIDEOS]
        self.videos(films) if films else self.tell("no-file")

    @Slot("QVariantList")
    def videos(self, files):
        """A film from videos, without a match."""
        files = [Path(QUrl(f).toLocalFile()) for f in files]
        if not files or self.busy("videos"):
            return
        base = re.sub(r"[^\w-]+", "-", files[0].stem).strip("-") or "video"
        folder = next(f for f in (FILMS / base, *(FILMS / f"{base}-{k}" for k in range(2, 1000))) if not f.exists())

        def done(job):
            if job.state == "done":
                self.open_file(str(folder / (folder.name + ENDING)))
            else:
                shutil.rmtree(folder, ignore_errors=True)
        self.run("videos", base, ["aov.scene.film_edit", "video", folder, *files], heavy=False, done=done)

    def drafts(self):
        """The shots of the timeline that are not rendered yet."""
        if self._mode == "video":
            return []
        used = {p["shot"] for p in self.bench.get_pieces()} if self.bench.desk else {r["name"] for r in self.shots}
        return [r for r in self.shots if r["name"] in used and r["state"] not in ("final", "own")]

    @Slot(QUrl)
    def export(self, target):
        """Renders what is missing, then the same commands somebody would type: light, dress, plan, cut."""
        if self.busy("export") or not self.film:
            return
        self.bench.close_beats()
        output = Path(target.toLocalFile())
        output = output if output.suffix in (".mp4", ".mov") else output.with_name(output.name + ".mp4")
        film, raw, todo = self.film_data(), self.raw(), []
        source = raw
        if self._mode == "match":
            if self.drafts():
                todo.append(["render", "aov.scene.film", self.film, "pictures", *[r["name"] for r in self.drafts()]])
            todo.append(["light", "aov.studio.light", self.film])
            if film.get("bars") or film.get("fog"):
                todo.append(["dress", "aov.scene.film_post", "dress", raw, "--progress"])
                source = raw.with_name("dressed.json")
        w, h = film.get("size", [1920, 1080])
        share = int(self._size) / min(w, h)
        todo.append(["plan", "aov.scene.film_post", "plan", source])
        todo.append(["cut", "aov.scene.film_post", "cut", raw.with_name("edit.json"), output, "--progress", *(["--size", f"{2 * round(w * share / 2)}x{2 * round(h * share / 2)}"] if share != 1 else [])])
        if self._clean and self._mode == "match":
            todo.append(["clean", "aov.scene.film", self.film, "raw", output.with_name(output.stem + "-clips")])
        self.output, self.steps_, self.begun = "", len(todo), 0

        def go(before=None):
            if before and before.state != "done":
                self.begun = 0
                self.lay_late()
                return self.wrote.emit()
            if self._mode == "match" and before and before.name == "render":
                self.keep()
            if not todo:
                self.output, self.begun = str(output), 0
                self.lay_late()
                return self.wrote.emit()
            name, *words = todo.pop(0)
            self.begun += 1
            job = self.run("render" if name == "render" else "export", name, words, done=go, line=lambda job, text: self.wrote.emit())
            job.names, job.first = words[3:] if name == "render" else [], None
            if name == "render":
                self.watch.start()
            self.wrote.emit()
        go()

    @Slot()
    def stop_export(self):
        for job in [j for j in self.jobs if j.kind == "export" or j.name == "render"]:
            job.stop()

    def get_export(self):
        """{step, share, of} while a film is written."""
        job = next((j for j in self.jobs if j.kind == "export" or j.name == "render"), None)
        if not job or not self.begun:
            return {}
        return {"name": job.name, "n": self.begun, "of": self.steps_, "share": job.share, "waits": job.state == "queue"}

    steps_ = 0

    @Slot()
    def show_output(self):
        if self.output:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(self.output).parent)))

    def suggested(self):
        return url(self.film.parent / f"{self.film_data().get('title') or self.film.parent.name}.mp4") if self.film else ""

    def set_size(self, size):
        self._size = size
        self.wrote.emit()

    def set_clean(self, on):
        self._clean = on
        self.wrote.emit()

    def set_fps(self, fps):
        """Pictures a second of the film: written into it, because the shots have to be rendered with as many."""
        if self.film and fps != self.film_data().get("fps", 30):
            self.takes.save()
            write(self.film, {**read(self.film, {}), "fps": fps})
            self.takes.film["fps"] = fps
            self.filmed.emit()
            self.lay()

    # --- steps and words
    @Slot(str)
    def go(self, step):
        if step != self._step and step in self.get_steps():
            before, self._step = self._step, step
            self.steered.emit()
            if before == "edit":
                self.bench.stop()
            if step == "build":
                self.status()
            if step == "edit":
                self.lay()

    def get_steps(self):
        """The steps that can be gone to now."""
        return ["match", *(["fight"] if self._mode == "match" and self.now() else []), *(["shots", "build"] if self.film and self._mode == "match" else []), *(["edit"] if self.film else [])]

    def set_lang(self, lang):
        if lang != self.kept["lang"]:
            self.kept["lang"] = lang
            self.keep()
            self.steered.emit()

    lang = Property(str, lambda self: self.kept["lang"], set_lang, notify=steered)
    words = Property("QVariantMap", lambda self: words.words(self.kept["lang"]), notify=steered)
    colours = Property("QVariantMap", lambda self: self.worn, notify=coloured)
    palette = Property(str, lambda self: self.look_kept()[0], notify=coloured)
    accent = Property(str, lambda self: self.look_kept()[1], notify=coloured)
    keys = Property(QObject, lambda self: self.keys_, constant=True)
    in_lane = Property("QVariantMap", lambda self: {**self.LANE, **self.kept.get("lane", {})}, notify=steered)
    hovering = Property(bool, lambda self: self.kept.get("hovering", True), set_hovering, notify=steered)      # the mouse over a card plays it
    version = Property(str, lambda self: __version__, constant=True)
    lab = Property(str, lambda self: str(paths.LAB).replace(str(Path.home()), "~"), constant=True)
    tongues = Property("QVariantList", lambda self: words.languages(), constant=True)
    step = Property(str, lambda self: self._step, notify=steered)
    steps = Property("QVariantList", lambda self: self.get_steps(), notify=opened)
    mode = Property(str, lambda self: self._mode, notify=opened)
    text = Property(str, lambda self: self._text, notify=said)
    matches = Property("QVariantList", get_matches, notify=listed)
    match = Property(str, lambda self: self._match, notify=listed)
    missing = Property("QStringList", lambda self: self.lacks["files"], notify=listed)
    tools = Property("QVariantList", lambda self: self.found, notify=listed)
    getting = Property("QVariantMap", lambda self: {j.name: j.share for j in self.jobs if j.kind == "get"}, notify=worked)
    preparing = Property(bool, lambda self: bool(self.busy("game")), notify=worked)
    preparing_step = Property(str, lambda self: self.doing, notify=worked)
    needs_phone = Property(bool, lambda self: self.lacks["phone"], notify=listed)
    pictured = Property(str, lambda self: art.stamp(), notify=listed)
    phone_state = Property(str, lambda self: self.phone, notify=listed)
    phone_list = Property("QVariantList", lambda self: self.phones, notify=listed)
    phone_used = Property(str, get_phone, notify=listed)
    phone_new = Property(int, lambda self: sum(not r["here"] for r in self.rows) if self.asked_phone else -1, notify=listed)      # -1: not known yet
    peeking = Property(bool, lambda self: any(j.kind == "list" and j.name == "phone" and not j.stopped for j in self.jobs), notify=worked)
    fetching = Property(bool, lambda self: bool(self.busy("fetch")), notify=worked)
    fights = Property("QVariantList", get_fights, notify=opened)
    heroes = Property("QVariantList", lambda self: [h["name"] for h in (self.now() or {}).get("heroes", [])], notify=opened)
    length = Property(float, lambda self: (self.now() or {}).get("length", 1.0), notify=opened)
    chosen = Property("QVariantList", lambda self: self._chosen, notify=picked)
    fight = Property(int, lambda self: self._fight, notify=picked)
    drafting = Property("QStringList", lambda self: [j.name for j in self.jobs if j.kind == "draft"], notify=worked)
    scenes_left = Property(int, lambda self: sum(j.kind == "scene" for j in self.jobs), notify=worked)
    scene_seconds = Property(float, lambda self: self.scenes_cost(1), notify=worked)
    beginning = Property(bool, lambda self: bool(self.busy("begin")), notify=worked)
    scenes = Property(bool, lambda self: bool(self.busy("scene") or self.busy("begin")), notify=worked)
    old_scene = Property(bool, lambda self: bool(self.takes and self.takes.shot() and self.takes.shot().get("clip") in self.kept_old), notify=filmed)
    cost = Property(float, lambda self: self.price(), notify=filmed)
    has_film = Property(bool, lambda self: self.film is not None, notify=opened)
    films = Property("QVariantList", lambda self: self._films, notify=listed)
    films_folder = Property(str, lambda self: url(FILMS if FILMS.exists() else Path.home()), notify=listed)
    title = Property(str, lambda self: self.film_data().get("title") or self.film.stem if self.film else "", notify=opened)
    map = Property(str, lambda self: url(HOME / "map.jpg") if (HOME / "map.jpg").exists() else "", notify=opened)
    renders = Property("QVariantList", get_renders, notify=rendered)
    render_left = Property(float, lambda self: self.left(), notify=rendered)
    handing = Property("QStringList", lambda self: [j.name for j in self.jobs if j.kind == "hand"], notify=worked)
    rendering = Property(bool, lambda self: bool(self.busy("render")), notify=worked)
    laying = Property(str, lambda self: next((j.kind for j in self.jobs if j.kind in ("scene", "light", "dress")), ""), notify=worked)
    drafts_ = Property(int, lambda self: len(self.drafts()), notify=rendered)
    drafts_left = Property(float, lambda self: self.left(self.drafts()), notify=rendered)
    exporting = Property("QVariantMap", get_export, notify=wrote)
    written = Property(str, lambda self: self.output, notify=wrote)
    suggestion = Property(str, suggested, notify=opened)
    size = Property(str, lambda self: self._size, set_size, notify=wrote)
    clean = Property(bool, lambda self: self._clean, set_clean, notify=wrote)
    rate = Property(int, lambda self: int(self.film_data().get("fps", 30)), set_fps, notify=filmed)
    adding = Property(bool, lambda self: bool(self.busy("videos")), notify=worked)

"""What the timeline works on, without any window: the pieces of a film, their marks, the keyframes, the sound, and every picture.

Every change is a command of film_edit.py and goes into film.json, so film_post.py makes the same film from it. The preview is drawn by the renderer that makes the film
(keyframe_render.py of the skill), only smaller; pictures an edit does not touch are kept.
"""
from collections import OrderedDict
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import threading

import numpy as np

from aov.scene.film_post import tool

SMALL = 960 * 540                         # points of a picture that is quick to make: what a preview has when nobody chose
SHARES = 1, .5, .25                       # of the film's width and height: full, half, quarter
SAMPLE = 640 * 360                        # points of the pictures an effect is tried with
KEEP = 700e6                              # bytes of finished pictures in memory
LAYERS = "game", "music", "sfx", "voices"
KEYS = "marks", "style", "timeline", "beats", "sfx", "mix", "music", "bars", "fog", "velocity"        # of film.json: what can be done and undone here


def share_of(size, wish=None):
    """How large the preview is, as a share of the film: what was chosen, else the largest that is quick."""
    return wish if wish in SHARES else next((s for s in SHARES if size[0] * size[1] * s * s <= SMALL * 1.02), SHARES[-1])


def small_size(size, share):
    return [2 * round(v * share / 2) for v in size]


def folder_of(path, clip, size):
    """Where the small pictures of a clip are: one folder for every size they were asked in."""
    return path.parent / "preview" / f"{path.stem}-{clip['name']}@{size[0]}"


def proxy(source, folder, size, over=0.0):
    """The pictures of a clip as small JPEG files; made once, and again when the clip was rendered again."""
    source, stamp = Path(source), folder / "stamp"
    files = next((f for f in (sorted(source.glob(f"?????.{kind}")) for kind in ("png", "jpg")) if f), [])
    if not files:
        raise ValueError(f"no pictures in {source}")
    now = f"{len(files)} {files[-1].stat().st_mtime} {size} {over}"
    if files[0].suffix == ".jpg" and (source / "stamp").exists():         # light pictures of light.py are small already
        import cv2
        if cv2.imread(str(files[0])).shape[1] <= size[0] * 1.05:
            return source
    if stamp.exists() and stamp.read_text() == now:
        return folder
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.jpg"):
        old.unlink()
    wide = 2 * round(size[0] * (1 + over) / 2)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-threads", "4", "-start_number", files[0].stem, "-i", str(source / f"%05d{files[0].suffix}"), "-vf", f"scale={wide}:-2:flags=area", "-q:v", "3", "-start_number", "0",
                    str(folder / "%05d.jpg")], check=True)
    stamp.write_text(now)
    return folder


class Desk:
    def __init__(self, path, say=lambda name: None, before=None, share=None):
        """say: told the name of every clip whose small pictures are made. before: the Desk of the same film until now; what can be undone stays. share: one of SHARES."""
        path = Path(path).expanduser()
        if path.is_dir():
            path = path / ("dressed.json" if (path / "dressed.json").exists() else "raw.json")
        self.path, self.raw = path, json.loads(path.read_text(encoding="utf-8"))
        self.film_path = Path(self.raw["film"])
        self.keyframes, self.renderer = tool("keyframes"), tool("keyframe_render")
        self.size, self.share = self.raw["size"], share_of(self.raw["size"], share)
        self.small = small_size(self.size, self.share)
        same = before is not None and before.film_path == self.film_path
        self.fps, self.past, self.future, self.lock = self.raw["fps"], before.past if same else [], before.future if same else [], threading.Lock()
        self.tag, self.heard = None, (None, None)
        self.proxies, self.crossings, self.built = [], {}, 0         # built: how often the film was planned, a name for its state
        for clip in self.raw["clips"]:
            say(clip["name"])
            self.proxies.append(str(proxy(clip["src"], folder_of(path, clip, self.small), self.small, clip.get("over", 0))))
        script = self.script()
        self.painted = json.dumps([self.raw.get("covers", script).get(k) or None if path.name == "dressed.json" else None for k in ("bars", "fog")], sort_keys=True)       # what lies over these pictures
        self.build(self.edit_of(script))

    # --- the script
    def script(self):
        return json.loads(self.film_path.read_text(encoding="utf-8"))

    @staticmethod
    def edit_of(script):
        return {k: copy.deepcopy(script[k]) for k in KEYS if k in script}

    def save(self):
        from aov.scene.film_edit import save
        script = self.script()                           # read again: somebody else may have changed other parts
        save(self.film_path, {**{k: v for k, v in script.items() if k not in KEYS}, **self.now})

    def video(self):
        return "match" not in self.raw

    # --- the edit
    def planned(self, now):
        """(style, clips and marks, edit) of a state of the script; raises ValueError when a wish cannot be."""
        from aov.scene.film_edit import timed
        from aov.scene.film_post import with_wishes
        style = now.get("style") or self.raw.get("style")
        try:
            data = with_wishes(timed(now, {**self.raw, **({"style": style} if style else {})}), now.get("marks", ()))
        except SystemExit as problem:
            raise ValueError(str(problem)) from None
        return style, data, self.keyframes.plan(data)

    def build(self, now):
        """Plans the film anew; changes nothing when a wish cannot be."""
        (style, data, edit), small = self.planned(now), dict(zip([c["name"] for c in self.raw["clips"]], self.proxies))
        shown = [small[c.get("shot", c["name"])] for c in edit["clips"]]
        film = self.renderer.Film({**edit, "clips": [{**c, "src": p} for c, p in zip(edit["clips"], shown)]}, self.small)
        marks = [{**m, "effects": [e for e in edit["effects"] if e["at"] == m["at"] and e["mark"] == m["kind"]]} for m in data["marks"]]
        signs = self.signatures(film)
        with self.lock:
            self.marks, self.edit, self.film, self.signs, self.now = marks, edit, film, signs, copy.deepcopy(now)
            self.now_style, self.laid, self.shown = style, data, shown
            self.built += 1
        for mark in marks:
            mark["key"] = self.key_of(mark)

    def pieces(self):
        from aov.scene.film_edit import pieces
        return pieces(self.now, self.raw)

    @staticmethod
    def signatures(film):
        """For every picture a word that changes when, and only when, the picture may change."""
        words = [hashlib.md5(json.dumps({k: v for k, v in e.items() if k not in ("at", "frame", "cut")}, sort_keys=True).encode()).hexdigest()[:10] for e in film.effects]
        out = []
        for n in range(film.count):
            k = max(i for i, s in enumerate(film.starts) if s <= n)
            live = [(w, n - e["frame"], None if e["cut"] is None else e["cut"] - k) for w, e in zip(words, film.effects) if e["span"][0] - 2 <= n - e["frame"] <= e["span"][1] + 2]
            seen = {k, *(j for _, _, cut in live if cut is not None for j in (k + cut - 1, k + cut) if 0 <= j < len(film.clips))}
            at = [(j, round(film.zoom[j], 5), *(round(float(film.seconds[j][1][min(max(n - film.seconds[j][0] + more, 0), len(film.seconds[j][1]) - 1)]), 4) for more in (0, 1)))
                  for j in sorted(seen)]
            out.append(hashlib.md5(repr((live, at)).encode()).hexdigest())
        return out

    def views(self, mark):
        before, after, _ = self.keyframes.around(self.keyframes.scenes(self.laid), mark["at"])
        return before, after

    def choices(self, index):
        """Every technique that can be made at a mark, none of them locked. why: what to know before, "" when there is nothing: layers, cut, view or velocity; jerky: too few pictures to slow down."""
        mark = self.marks[index]
        (before, after), crossing = self.views(mark), mark["kind"] == "cut" or bool(mark.get("cut"))
        after_it = self.marks[index + 1]["at"] - mark["at"] if index + 1 < len(self.marks) else None
        jerky = not self.keyframes.ramps_well(None, self.fps, after_it)       # pictures that are missing are made from their neighbours
        rows = []
        for name, spec in self.keyframes.catalog().items():
            why = ""
            if not crossing and self.needs_cut(name):
                continue
            if spec["kind"] == "layers":
                why = "layers"
            elif not self.keyframes.suits(name, before, after, crossing, bool(mark.get("burst"))):
                why = "cut" if crossing else "view"
            if not why and spec["kind"] == "time" and mark["kind"] != "cut" and self.keyframes.running_at(self.laid, mark["at"]).get("velocity") is not None:
                why = "velocity"
            rows.append({"name": name, "kind": spec["kind"], "jerky": name == "speed_ramp" and jerky, "variants": list(spec["variants"]), "why": why})
        return sorted(rows, key=lambda r: bool(r["why"]))

    def needs_cut(self, name):
        """Whether a technique moves two shots that meet, so that there is nothing to do for it inside of one."""
        if name not in self.crossings:
            tracks = self.keyframes.make(name)["tracks"]
            self.crossings[name] = any(k[:2] in ("a.", "b.") for k in tracks) or name in self.renderer.BOTH_SEEN or name == "fore_wipe"
        return self.crossings[name]

    # --- changes
    def key_of(self, mark):
        """How film_edit.py names this mark: cut:<piece>, hit:<match second>[:<piece>] or at:<second>."""
        if mark.get("by") == "script" and not mark.get("sticks"):
            return f"at:{mark['at']:g}"
        at = 0.0
        for clip in self.laid["clips"]:
            if mark["kind"] == "cut" and abs(at - mark["at"]) < .01:
                return f"cut:{clip['name']}"
            if mark["kind"] != "cut" and at - 1e-6 <= mark["at"] < at + clip["long"] - 1e-6 and not clip.get("frozen"):       # no second of the match belongs to a picture that stands
                shot = clip.get("shot", clip["name"])
                twice = sum(c.get("shot", c["name"]) == shot for c in self.laid["clips"]) > 1
                return f"hit:{round(clip['match'][0] + mark['at'] - at, 3):g}" + (f":{clip['name']}" if twice else "")
            at += clip["long"]
        return f"at:{mark['at']:g}"

    def second_of(self, at):
        """The key for a new mark that sticks to the picture at a second of the film."""
        return self.key_of({"at": at, "kind": "hit"})

    def run(self, rows, tag=None):
        """Commands of film_edit.py, [[what, *words], ...], as one step. Returns "" or what is wrong; then nothing was changed.
        tag: commands with the same tag one after the other are one step to undo, as when a slider is pulled."""
        from aov.scene.film_edit import change
        now, said = copy.deepcopy(self.now), []
        try:
            for what, *words in rows:
                now, more = change(now, self.raw, what, [str(w) for w in words])
                said += more
        except (ValueError, IndexError, OSError) as problem:
            return str(problem)
        return self.accept(self.edit_of(now), tag) or "; ".join(said)

    def put(self, indexes, values, tag=None):
        """Sets values of marks (None takes one away): {"use", "variant", "strength", "ease", "set": {...}, ...}"""
        try:
            marks = self.wished(indexes, values)
        except ValueError as problem:
            return str(problem)
        return self.accept({**{k: v for k, v in self.now.items() if k != "marks"}, **({"marks": marks} if marks else {})}, tag)

    def wished(self, indexes, values):
        """The wishes with these values changed. What is chosen by hand is made, also where it does not suit: who looks at it sees whether it does."""
        from aov.scene.film_edit import same, wish, wish_key
        marks = copy.deepcopy(self.now.get("marks", []))
        for index in indexes:
            key = wish_key(self.marks[index]["key"], self.now)
            marks = wish(marks, key, values)
            row = next((w for w in marks if same(w, key)), {})
            chosen = row.get("use") not in (None, "none")
            if row and chosen != bool(row.get("force")):
                marks = wish(marks, key, {"force": chosen or None})
        return marks

    def sample(self, index, values):
        """The film round a mark as it would be with other values, small: (Film, numbers of its pictures, the one that says most). Changes nothing."""
        mark, now, at, first, near = self.marks[index], self.now, self.marks[index]["at"], 0.0, []
        _, _, edit = self.planned({**now, "marks": self.wished([index], values)})
        for clip, shown in zip(edit["clips"], self.shown):   # only the shots round it: a long film would take long
            if first <= at + 1.6 and first + clip["long"] >= at - 1.1:
                near.append((first, {**clip, "src": shown}))
            first += clip["long"]
        begin, end = near[0][0], near[-1][0] + near[-1][1]["long"]
        clips = [{**c, "anchor": [c["anchor"][0] - begin, c["anchor"][1]]} if "anchor" in c else c for _, c in near]
        effects = [{**e, "at": e["at"] - begin} for e in edit["effects"] if begin - .01 <= e["at"] < end - .01 and (e.get("mark") != "cut" or e["at"] > begin + .01)]
        film = self.renderer.Film({**edit, "clips": clips, "effects": effects}, small_size(self.small, min(1.0, (SAMPLE / (self.small[0] * self.small[1])) ** .5)))
        mine = [e for e in film.effects if abs(e["at"] - (at - begin)) < 1e-6 and e.get("mark") == mark["kind"]]
        a, b = min([e["span"][0] for e in mine] or [0]), max([e["span"][1] for e in mine] or [0])
        hit, fps, names = round((at - begin) * self.fps), self.fps, {e["technique"] for e in mine}
        rows = range(max(0, hit + round(max(min(a - .15 * fps, -.35 * fps), -1.1 * fps))), min(film.count, hit + round(min(max(b + .2 * fps, .7 * fps), 1.6 * fps))), max(1, round(fps / 30)))
        tells = .55 * a if names & {"dip", "fore_wipe", "flash_cut"} else .45 * b if "mask_reveal" in names else .9 * b if "freeze" in names else 0 if names & {"slide", "wipe"} else 1 if names - {"drift", "parallax"} else .5 * fps
        return film, list(rows), min(max(hit + round(tells), 0), film.count - 1)

    def change(self, index, values):
        return self.put([index], values)

    def add(self, second, kind):
        if any(abs(m["at"] - second) < .02 for m in self.marks):
            return "taken"
        return self.run([["mark", f"at:{second:.3f}", f"kind={kind}"]])

    def remove(self, index):
        """A mark that was set by hand goes; one of the match only loses its effect."""
        mark = self.marks[index]
        if mark.get("by") != "script":
            return self.put([index], {"use": "none"})
        return self.run([["mark", mark["key"], "none"]])

    def restyle(self, style, tag=None):
        return self.accept({**{k: v for k, v in self.now.items() if k != "style"}, **({"style": style} if style else {})}, tag)

    def accept(self, now, tag=None):
        if now == self.now:
            return ""
        before = copy.deepcopy(self.now)
        try:
            self.build(now)
        except ValueError as problem:
            return str(problem)
        if tag is None or tag != self.tag:
            self.past.append(before)
        self.tag = tag
        self.future.clear()
        self.save()
        return ""

    def step(self, back):
        """Undo or redo."""
        give, take = (self.past, self.future) if back else (self.future, self.past)
        while give:
            before, now = copy.deepcopy(self.now), give.pop()
            try:
                self.build(now)
            except ValueError:                           # it spoke of a shot that is gone meanwhile
                continue
            take.append(before)
            self.tag = None
            self.save()
            return True
        return False

    def meetings(self):
        from aov.scene.film_edit import meetings
        return meetings(self.now, self.laid)

    # --- sound
    def layers(self):
        """{"game", "voices", "music", "sfx"} of the film as it is now; made again only when pictures, song or sounds change. Takes seconds."""
        from aov.scene.film import load
        from aov.scene.film_post import layers
        with self.lock:
            edit, clock, now = self.edit, {"fps": self.fps, "clips": self.film.shown()}, self.now
        film = {**load(self.film_path), **{k: now.get(k) for k in ("music", "sfx", "marks")}}
        film = {k: v for k, v in film.items() if v is not None}
        word = hashlib.md5(json.dumps([clock, film.get("music"), film.get("voices"), film.get("sfx"), [[m["cut"], m["sound"]] for m in film.get("marks", ()) if m.get("sound") and "cut" in m],
                                       *([e["at"], e["tracks"]["hush"]] for e in edit["effects"] if "hush" in e["tracks"])], sort_keys=True).encode()).hexdigest()[:12]
        if self.heard[0] != word:
            (self.path.parent / "preview").mkdir(exist_ok=True)
            self.heard = word, layers(edit, film, {s["name"]: s for s in film["shots"]}, clock, self.path.parent / "preview" / f"part-{word}.flac")
        return self.heard

    def sound(self, only=()):
        """The mix as a .flac, made once for every state of the layers and their loudness. only: these layers alone, for the ear."""
        from aov.scene.film_post import loudness
        from aov.scene.film_sound import limit
        from aov.scene.match_sound import save
        (word, found), gains = self.layers(), loudness(self.now)
        gains = {k: v if not only or k in only else 0.0 for k, v in gains.items()}
        target = self.path.parent / "preview" / f"{hashlib.md5(json.dumps([word, gains]).encode()).hexdigest()[:12]}.flac"
        if not target.exists():
            half = target.with_name(f"part-{target.name}")
            save(half, limit(sum(layer * gains[name] for name, layer in found.items())))
            half.replace(target)
            for old in sorted(target.parent.glob("????????????.flac"), key=lambda f: f.stat().st_mtime)[:-12]:
                old.unlink()
        return target

    def peaks(self, layer, count):
        """How loud a layer is, in count equal parts of the film, 0..1; what is not made yet is empty."""
        found = (self.heard[1] or {}).get(layer)
        if found is None or not len(found) or not found.any():
            return []
        loud = np.abs(found).max(1)
        cuts = np.linspace(0, len(loud), count + 1).astype(int)[:-1]
        rows = np.maximum.reduceat(loud, cuts)
        return [round(float(v), 3) for v in rows / max(float(np.quantile(loud, .999)), .05)]

    def curves(self, index):
        """[{"name", "low", "high", "rows": [[frame, value]]}] of what moves at a mark."""
        out = []
        for effect in self.marks[index]["effects"]:
            first, last = int(effect["span"][0]), int(effect["span"][1]) + 1
            for name in effect["tracks"]:
                rows = [[f / 2, round(float(self.keyframes.at(effect, name, f / 2)), 5)] for f in range(2 * first, 2 * last + 1)]
                values = [v for _, v in rows]
                if max(values) - min(values) > 1e-5:
                    much, unit = (100, "%") if name.split(".")[-1] in ("x", "y") else (1, "°") if name.split(".")[-1] == "rot" else (1, "")
                    out.append({"name": name, "low": min(values), "high": max(values), "rows": rows})
        return out


class Pictures:
    """Finished pictures of a desk's film as JPEG, made by a few threads: first the one that is looked at, then what comes after it."""

    def __init__(self, desk, threads=4, done=lambda n: None):
        import cv2
        cv2.setNumThreads(1)                             # one thread to a picture, several pictures at a time
        self.desk, self.done, self.kept, self.weight = desk, done, OrderedDict(), 0
        self.wanted, self.busy, self.open, self.problem, self.rest = 0, set(), True, "", lambda: False       # rest: whether somebody else needs the machine more
        self.wake = threading.Condition()
        self.crew = [threading.Thread(target=self.work, daemon=True) for _ in range(threads)]
        for thread in self.crew:
            thread.start()

    def look(self, n):
        with self.wake:
            self.wanted = n
            self.wake.notify_all()

    def get(self, n):
        """The JPEG of picture n, or None while it is made."""
        signs = self.desk.signs
        with self.wake:
            data = self.kept.get(signs[n]) if 0 <= n < len(signs) else None
            if data:
                self.kept.move_to_end(signs[n])
            return data

    def ready(self):
        """For every picture whether it is there."""
        signs = self.desk.signs
        with self.wake:
            return [s in self.kept for s in signs]

    def next(self):
        signs = self.desk.signs
        for k in range(len(signs)):
            n = (self.wanted + k) % len(signs)
            if signs[n] not in self.kept and signs[n] not in self.busy:
                return n
        return None

    def work(self):
        import cv2
        import numpy as np
        while self.open:
            with self.wake:
                n = None if self.rest() else self.next() if self.weight < KEEP or self.get_missing() else None
                if n is None:
                    self.wake.wait(.5 if not self.rest() else .05)
                    continue
                with self.desk.lock:
                    film, signs = self.desk.film, self.desk.signs
                if n >= len(signs):
                    continue
                sign = signs[n]
                self.busy.add(sign)
            data = None
            try:
                data = cv2.imencode(".jpg", (film.frame(n) * 255 + .5).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 92])[1].tobytes()
            except Exception as problem:                 # noqa: BLE001 (a broken picture must not stop the others)
                self.problem = f"{n}: {problem}"
            with self.wake:
                self.busy.discard(sign)
                self.kept[sign] = data or b""
                self.weight += len(data or b"")
                while self.weight > KEEP:
                    self.weight -= len(self.kept.popitem(last=False)[1])
            self.done(n)

    def get_missing(self):
        """Whether the picture looked at is missing: it is made even when memory is full."""
        signs = self.desk.signs
        return self.wanted < len(signs) and signs[self.wanted] not in self.kept

    def close(self):
        self.open = False
        with self.wake:
            self.wake.notify_all()
        for thread in self.crew:
            thread.join(2)


class Taster:
    """Pictures of effects nobody has chosen yet, on the film's own shots. first: one still for every card, then all pictures of the one the mouse is over."""

    def __init__(self, desk, told, threads=3):
        """told(word, n, of, jpeg): from a thread, as soon as a picture is there; n is -1 for a still."""
        self.desk, self.told, self.open, self.todo, self.wake, self.doing = desk, told, True, [], threading.Condition(), 0
        self.crew = [threading.Thread(target=self.work, daemon=True) for _ in range(threads)]
        for thread in self.crew:
            thread.start()

    def ask(self, jobs, first=False):
        """jobs: [(word, mark, values)]. first: before everything else, all pictures."""
        with self.wake:
            self.todo = [*[(j, None) for j in jobs], *self.todo] if first else [*self.todo, *[(j, "still") for j in jobs]]
            self.wake.notify_all()

    def busy(self):
        return bool(self.todo) or self.doing > 0

    def drop(self, stills=False):
        """What was asked is not wanted any more."""
        with self.wake:
            self.todo = [] if stills else [t for t in self.todo if t[1] == "still"]

    def work(self):
        import cv2
        while self.open:
            with self.wake:
                if not self.todo:
                    self.wake.wait(.5)
                    continue
                job, part = self.todo.pop(0)
                self.doing += 1
            word, mark, values = job
            try:
                if part is None:                         # the film is planned once; then everybody takes pictures from it
                    film, rows, _ = self.desk.sample(mark, values)
                    with self.wake:
                        self.todo = [*[(job, (film, n, rows[n], len(rows))) for n in range(len(rows))], *self.todo]
                        self.wake.notify_all()
                    continue
                if part == "still":
                    film, _, n = self.desk.sample(mark, values)
                    where, of = -1, 1
                else:
                    film, where, n, of = part
                data = cv2.imencode(".jpg", (film.frame(n) * 255 + .5).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes()
            except Exception:                            # noqa: BLE001 (a card without a picture is no reason to stop)
                continue
            finally:
                with self.wake:
                    self.doing -= 1
            if self.open:
                self.told(word, where, of, data)

    def close(self):
        self.open = False
        with self.wake:
            self.todo = []
            self.wake.notify_all()

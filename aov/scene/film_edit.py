"""The timeline of a film: which pieces of the shots, in which order, with which marks, beats and sounds. For people, agents and the window alike.

    python -m aov.scene.film_edit raw/raw.json show [--json]           the pieces, the marks, how far every hit is from its beat
    python -m aov.scene.film_edit raw/raw.json split 3-duel 1.2        cuts a piece in two, 1.2 s after its start
    ... jump 3-duel 1.2 [0.4]      a jump cut: 0.4 s from there on are left out, the camera stays        ... skip 3-duel#2 0.6        so much is left out before it
    ... trim 3-duel 0.2 1.5        shows it from second 0.2 of the shot, 1.5 s long (below 0 and past the end: the handles)
    ... move 5-kill 1              to the first place        ... drop 2-foe        ... add 2-foe [3]        takes a shot in (again)
    ... slip 5-kill 0.1            the picture slides inside its piece, both cuts stay        ... fit 6.45 | fit all     until the hit lies on its beat
    ... beats 0.31 0.77 1.23       beats as seconds of the song ("beats" alone takes them away)
    ... music song.mp3 [12.5]      the song, from its second 12.5        ... music none
    ... sfx boom 6.4 [0.8]         a sound at a second of the film: a file, or one of boom, rise, heart        ... sfx none [6.4]
    ... mix game=0.6 music=1 mute=sfx                                  loudness of game, music, sfx, voices; "mute=" lets all be heard
    ... cover bars 801.2 806.3     health bars (or fog) from one match second to another        ... cover bars all | none | none 801.2
    ... mark cut:4-chase use=slide ease=overshoot strength=0.8         a wish for a cut, for a hit of the match (hit:806.72, hit:806.72:5-kill#2)
    ... velocity 3-duel [slow=0.2 zoom=0.05]       the piece runs slowly and leaps on every beat; "name=" gives a value back to chance
    ... velocity all | 3-duel none | none          every piece from above | this one no more | none at all
    ... mark at:12.4 kind=drop     a place in the film        ... mark cut:4-chase none      takes the wish away
    python -m aov.scene.film_edit video folder a.mp4 b.mp4@12-20 [--view top] [--size 1920x1080] [--fps 30]        a film from videos, without a match

Everything is written into film.json, which raw.json names; "raw/raw.json" may also be raw/dressed.json. A wrong wish changes nothing and says why.
    "timeline": [{"id": "3-duel", "shot": "3-duel", "from": 0.2, "long": 1.5}, ...]       without it: all shots, whole, as they were filmed
    "velocity": {"3-duel": {"slow": 0.2, "wide", "soft", "zoom", "shake", "blur", "every", "strength"}}        by the pieces of the timeline
    "beats": [...], "music": {"file", "from"}, "sfx": [{"file", "at", "gain"}], "mix": {"game", "music", "sfx", "voices", "mute": [...]}
Values of a mark: use, variant, ease, strength, direction, burst, kind, at, force (true: also where it does not suit), and set.<name> for one value of a technique ("keyframes.py list").
"""
import argparse
import copy
import json
from pathlib import Path
import subprocess
import sys

from aov.scene.film_raw import plain
from aov.scene.project import ENDING, stamped

LEAST = .1                                # seconds a piece must have
JUMP = .4                                 # seconds a jump cut leaves out
LAYERS = ("game", "music", "sfx", "voices")
WISHES = {"use", "variant", "ease", "strength", "direction", "burst", "kind", "at", "set", "item", "long", "focus", "sound", "force"}
MADE = ("boom", "rise", "heart")          # sounds of film_sound.py
APART = 10000                             # videos have no match clock: each gets one of its own, this many seconds apart


# --- what the pieces are
def pieces(film, data):
    """The timeline, or all clips of raw.json as they are."""
    return copy.deepcopy(film.get("timeline")) or [{"id": c["name"], "shot": c["name"], "from": 0.0, "long": c["long"]} for c in data["clips"]]


def count(clip):
    """Pictures in the folder of a clip."""
    return sum(1 for f in Path(clip["src"]).iterdir() if f.suffix in (".png", ".jpg") and f.stem.isdigit())


def room(clip):
    """(first, last) second of the shot there are pictures for; 0 is where the shot begins."""
    return -clip.get("from", 0.0), count(clip) / clip["fps"] - clip.get("from", 0.0)


def arranged(data, rows):
    """raw.json as if it had been filmed like this timeline: clips, cuts, and the hits that are still to be seen."""
    clips, fps = {c["name"]: c for c in data["clips"]}, data["fps"]
    began, hits, at = {}, {}, 0.0
    for clip in data["clips"]:
        began[clip["name"]] = at
        hits[clip["name"]] = [{**m, "at": m["at"] - at} for m in data["marks"] if m["kind"] != "cut" and at - 1e-6 <= m["at"] < at + clip["long"] - 1e-6]
        at += clip["long"]
    out, marks, at = [], [], 0.0
    for n, row in enumerate(rows):
        if row["shot"] not in clips:
            raise SystemExit(f"timeline: no shot is called {row['shot']}; there are {', '.join(clips)}")
        clip, first, long = clips[row["shot"]], row.get("from", 0.0), max(1, round(row["long"] * fps)) / fps
        one = {**{k: v for k, v in clip.items() if k != "anchor"}, "name": row["id"], "shot": row["shot"], "from": round(clip.get("from", 0) + first, 4), "long": round(long, 5),
               "match": clip["match"] if clip.get("frozen") else [round(clip["match"][0] + first, 3), round(clip["match"][0] + first + long, 3)]}
        if n:
            marks.append({"at": round(at, 4), "kind": "cut", "strength": .6, "id": f"{row['id']} cut 0.00", **(plain(clip, rows[n - 1]["shot"]) if abs(first) < .02 else {})})
        seen = [m for m in hits[row["shot"]] if first - 1e-6 <= m["at"] < first + long - 1e-6]
        for m in seen:                                   # named by the picture, not by its place in the film: a trim does not change what chance gave it
            marks.append({**m, "at": round(at + m["at"] - first, 4), "id": f"{row['id']} {m['kind']} {m['at']:.2f}"})
        if seen:
            held = max(seen, key=lambda m: m.get("strength", 0))
            one["anchor"] = [round(at + held["at"] - first, 4), round(clip.get("from", 0) + held["at"], 4)]
        out.append(one)
        at += long
    return {**data, "clips": out, "marks": sorted(marks, key=lambda m: m["at"]), "arranged": True}


def timed(film, data):
    """raw.json along the film's timeline, without one as it is, and with the velocity of its pieces."""
    data, fast = arranged(data, film["timeline"]) if film.get("timeline") else data, film.get("velocity")
    return {**data, "beats": beats(film), "clips": [{**c, "velocity": fast[c["name"]]} if c["name"] in fast else c for c in data["clips"]]} if fast else data


# --- changes; each takes the pieces and returns the new ones, or raises ValueError
def find(rows, name):
    n = next((k for k, r in enumerate(rows) if r["id"] == name), None)
    if n is None:
        raise ValueError(f"no piece {name}; there are {', '.join(r['id'] for r in rows)}")
    return n


def new_id(rows, shot):
    """The shot's name, with a number when the film shows it already."""
    taken = {r["id"] for r in rows}
    return next(name for name in (shot, *(f"{shot}#{k}" for k in range(2, 1000))) if name not in taken)


def split(rows, name, second):
    n = find(rows, name)
    row = rows[n]
    if not LEAST <= second <= row["long"] - LEAST:
        raise ValueError(f"{name} is {row['long']:.2f} s long; both parts need {LEAST} s")
    rest = {**row, "id": new_id(rows, row["shot"]), "from": round(row.get("from", 0) + second, 4), "long": round(row["long"] - second, 4)}
    return [*rows[:n], {**row, "long": round(second, 4)}, rest, *rows[n + 1:]]


def skipped(rows, n):
    """Seconds of the shot left out between piece n and the one before it; None when they are not one shot that goes on."""
    a, b = rows[n - 1] if n else {}, rows[n]
    gap = b.get("from", 0) - a.get("from", 0) - a.get("long", 0)
    return round(max(gap, 0), 4) if a.get("shot") == b["shot"] and gap > -1e-3 else None


def jump(rows, name, second, gap, clip):
    """A jump cut: from a second of a piece on some of it is left out; the camera stays, whoever is in the picture jumps."""
    row = rows[find(rows, name)]
    if gap <= 0 or second < LEAST or second + gap > row["long"] - LEAST:
        raise ValueError(f"{name} is {row['long']:.2f} s long: too short to leave out {gap:.2f} s at {second:.2f}")
    rows = split(rows, name, second)
    rest = rows[find(rows, name) + 1]
    return trim(rows, rest["id"], rest["from"] + gap, rest["long"] - gap, clip)


def skip(rows, name, gap, clip):
    """More or less left out before a piece; where it ends stays."""
    n = find(rows, name)
    if skipped(rows, n) is None:
        raise ValueError(f"before {name} there is another shot: nothing to leave out")
    end = rows[n]["from"] + rows[n]["long"]
    first = min(rows[n - 1].get("from", 0) + rows[n - 1]["long"] + max(gap, 0), end - LEAST)
    return trim(rows, name, first, end - first, clip)


def trim(rows, name, first, long, clip):
    n, (low, high) = find(rows, name), room(clip)
    if long < LEAST:
        raise ValueError(f"a piece needs {LEAST} s")
    if first < low - 1e-3 or first + long > high + 1e-3:
        raise ValueError(f"{clip['name']} has pictures from {low:.2f} to {high:.2f} s, not from {first:.2f} to {first + long:.2f}")
    return [*rows[:n], {**rows[n], "from": round(first, 4), "long": round(long, 4)}, *rows[n + 1:]]


def move(rows, name, place):
    """place counts from 1."""
    row = rows[find(rows, name)]
    rest = [r for r in rows if r is not row]
    place = min(max(int(place), 1), len(rows)) - 1
    return [*rest[:place], row, *rest[place:]]


def drop(rows, name):
    n = find(rows, name)
    if len(rows) == 1:
        raise ValueError("the last piece of a film stays")
    return [*rows[:n], *rows[n + 1:]]


def retimed(rows, shot, start, end):
    """After the span of a shot moved by start and end seconds: its first piece grows or shrinks in front, its last behind, and every piece still
    begins at the picture it began at."""
    own = [k for k, r in enumerate(rows) if r["shot"] == shot]
    rows = [dict(r) for r in rows]
    for k in own:
        row, first = rows[k], k == min(own, key=lambda i: rows[i].get("from", 0))
        row["from"] = round(row.get("from", 0) - (0 if first else start), 4)
        row["long"] = round(max(LEAST, row["long"] - (start if first else 0) + (end if k == max(own, key=lambda i: rows[i].get("from", 0) + rows[i]["long"]) else 0)), 4)
    return rows


def add(rows, clip, place=None):
    place = len(rows) if place is None else min(max(int(place), 1), len(rows) + 1) - 1
    return [*rows[:place], {"id": new_id(rows, clip["name"]), "shot": clip["name"], "from": 0.0, "long": clip["long"]}, *rows[place:]]


def slip(rows, name, seconds, clip):
    row = rows[find(rows, name)]
    return trim(rows, name, row.get("from", 0) + seconds, row["long"], clip)


# --- beats
def beats(film):
    """Beats in seconds of the film: the song may start somewhere in its middle."""
    begin = (film.get("music") or {}).get("from", 0)
    return [round(b - begin, 4) for b in film.get("beats", ()) if b >= begin]


def meetings(film, data):
    """[{at, item, beat, off}] for every hit: the nearest beat and how many pictures the hit comes after it (below 0: before)."""
    known, starts, at = beats(film), [], 0.0
    for clip in data["clips"]:
        starts.append((at, clip["name"]))
        at += clip["long"]
    out = []
    for m in data["marks"]:
        if m["kind"] == "hit":
            beat = min(known, key=lambda b: abs(b - m["at"]), default=None)
            out.append({"at": m["at"], "item": [n for s, n in starts if s <= m["at"] + 1e-6][-1], "beat": beat, "off": None if beat is None else round((m["at"] - beat) * data["fps"])})
    return out


def fit(film, data, second=None):
    """The pieces with their pictures slid until hits lie on beats: the one nearest to a second, or the strongest of every piece. (pieces, [what could not be])"""
    from aov.scene.film_post import with_wishes
    rows, clips, left = pieces(film, data), {c["name"]: c for c in data["clips"]}, []
    now = with_wishes(timed({**film, "timeline": rows}, data), film.get("marks", ()))
    met = [m for m in meetings(film, now) if m["off"] is not None]
    if not met:
        raise ValueError("no hit and beat to bring together")
    force = {m["at"]: m.get("strength", .6) for m in now["marks"] if m["kind"] == "hit"}
    chosen = [min(met, key=lambda m: abs(m["at"] - second))] if second is not None else [max((m for m in met if m["item"] == r["id"]), key=lambda m: force[m["at"]]) for r in rows if any(m["item"] == r["id"] for m in met)]
    for m in chosen:
        if m["off"] == 0:                                # less than half a picture: nobody can see it
            continue
        row = rows[find(rows, m["item"])]
        try:
            rows = slip(rows, m["item"], m["at"] - m["beat"], clips[row["shot"]])
        except ValueError as problem:
            left.append(f"{m['item']}: {problem}")
    return rows, left


# --- wishes
def wish_key(words, film):
    """cut:<piece>, hit:<match second>[:<piece>] or at:<second of the film> as the row of "marks" it is about."""
    kind, _, rest = words.partition(":")
    if kind == "cut" and rest:
        return {"cut": rest}
    if kind in ("hit", "match") and rest:
        second, _, item = rest.partition(":")
        return {"match": float(second), **({"item": item} if item else {})}
    if kind == "at" and rest:
        return {"at": float(rest)}
    raise ValueError("a mark is cut:<piece>, hit:<match second> or at:<second>")


def same(wish, key):
    near = lambda k: k in wish and (wish[k] == key[k] if isinstance(key[k], str) else abs(wish[k] - key[k]) < .02)
    return all(near(k) for k in key) and all((k in wish) == (k in key) for k in ("match", "item", "cut"))


def wish(marks, key, values):
    """The wishes with this one changed: None takes a value away, "set" is merged. A new technique forgets the variant and the values of the old one."""
    late = values.get("sound")
    if late is not None and (isinstance(late, bool) or not isinstance(late, (int, float)) or "cut" not in key):
        raise ValueError("sound: seconds the sound is cut after the picture, below 0 before it; only for a cut")
    if wrong := set(values) - WISHES:
        raise ValueError(f"cannot change {', '.join(sorted(wrong))}; there are {', '.join(sorted(WISHES))}")
    marks = copy.deepcopy(list(marks))
    row = next((w for w in marks if same(w, key)), None)
    if row is None:
        row = dict(key)
        marks.append(row)
    if "use" in values and values["use"] != row.get("use"):
        for old in ("variant", "set", "ease"):
            if old not in values:
                row.pop(old, None)
    for name, value in values.items():
        if name == "set" and value:
            value = {k: v for k, v in {**row.get("set", {}), **value}.items() if v is not None}
        if value is None or value == {}:
            row.pop(name, None)
        else:
            row[name] = value
    if "at" not in key and set(row) == set(key):
        marks.remove(row)
    return marks


def suited(views):
    """Which of these views velocity suits, True or False each: those from above; where there are none, as in videos, all but close-ups."""
    sets = [set(v if isinstance(v, list) else [v]) for v in views]
    far = [not {"close", "eyes"} & s for s in sets]
    above = [f and "top" in s for f, s in zip(far, sets)]
    return above if any(above) else far


def leaping(old, rows, data, words):
    """The value of "velocity" after: all, none, <piece>, <piece> none, or <piece> name=value ..."""
    now, views = copy.deepcopy(old or {}), {c["name"]: c.get("view") for c in data["clips"]}
    if words == ["none"]:
        return {}
    values = pairs(words[1:]) if words[1:] != ["none"] else None
    if words[0] == "all" and values is not None:
        names = [r["id"] for r, good in zip(rows, suited([views.get(r["shot"]) for r in rows])) if good]
        if not names:
            raise ValueError("every piece is a close-up: velocity needs something that crosses the picture")
    else:
        names = [r["id"] for r in rows] if words[0] == "all" else [rows[find(rows, words[0])]["id"]]
    for name in names:
        if values is None:
            now.pop(name, None)
        else:
            now[name] = {k: v for k, v in {**now.get(name, {}), **values}.items() if v is not None}
    return now


def planned(film, data):
    """The edit as keyframes.py makes it from the timeline and the wishes; ValueError when a wish cannot be."""
    from aov.scene.film_post import tool, with_wishes
    try:
        whole = with_wishes(timed(film, data), film.get("marks", ()))
    except SystemExit as problem:
        raise ValueError(str(problem)) from None
    return whole, tool("keyframes").plan({**whole, **({"style": film["style"]} if film.get("style") else {})})


def covered(old, layer, words):
    """The value of "bars" or "fog" after: all, none, none <second>, or <from> <to>."""
    if layer not in ("bars", "fog"):
        raise ValueError("a cover is bars or fog")
    say = dict(old) if isinstance(old, dict) else {}
    when = [list(w) for w in say.get("when", ())]
    if words == ["all"]:
        say.pop("when", None)
        return say or True
    if words == ["none"]:
        return None
    if words[0] == "none":
        when = [w for w in when if not w[0] - .02 <= float(words[1]) <= w[1] + .02]
    else:
        a, b = float(words[0]), float(words[1])
        if b - a < LEAST:
            raise ValueError(f"a cover needs {LEAST} s")
        when = sorted([*when, [round(a, 3), round(b, 3)]])
    return {**say, "when": when} if when else None


# --- files
def read(path):
    """(raw.json, path of film.json, film.json)"""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return data, Path(data["film"]), json.loads(Path(data["film"]).read_text(encoding="utf-8"))


def save(path, film):
    """Never half a file, and only what was changed is new: the caller has just read it."""
    half = Path(path).with_suffix(".part")
    half.write_text(json.dumps(film, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    half.replace(path)


def show(film, data):
    whole, edit = planned(film, data)
    at, rows = 0.0, []
    for row, clip in zip(pieces(film, data), whole["clips"]):
        rows.append({**row, "at": round(at, 4), "long": clip["long"], "view": clip["view"], "match": clip["match"]})
        at += clip["long"]
    used = lambda m: [{k: e[k] for k in ("technique", "variant", "ease", "strength", "params") if k in e} for e in edit["effects"] if e["at"] == m["at"] and e["mark"] == m["kind"]]
    return {"seconds": round(at, 4), "fps": whole["fps"], "size": whole["size"], "style": film.get("style"), "pieces": rows, "marks": [{**m, "effects": used(m)} for m in whole["marks"]],
            "beats": beats(film), "meetings": meetings(film, whole), "music": film.get("music"), "sfx": film.get("sfx", []), "mix": film.get("mix", {}), "notes": edit["notes"]}


def table(told):
    out = [f"{told['seconds']:.2f} s, {told['size'][0]} x {told['size'][1]}, {told['fps']:g} fps"]
    off = {m["at"]: m["off"] for m in told["meetings"]}
    for n, p in enumerate(told["pieces"], 1):
        out.append(f"{n:2d}  {p['at']:6.2f}  {p['id']:16s} {p['long']:.2f} s, from {p.get('from', 0):+.2f} s of {p['shot']}")
        for m in told["marks"]:
            if p["at"] - .002 <= m["at"] < p["at"] + p["long"] - .002:
                beat = "" if off.get(m["at"]) is None else "  on the beat" if off[m["at"]] == 0 else f"  {abs(off[m['at']])} pictures {'after' if off[m['at']] > 0 else 'before'} the beat"
                out.append(f"      {m['at']:6.2f}  {m['kind']:5s} " + (" + ".join(f"{e['technique']} {e['variant']}" + (f" ({e['ease']})" if e.get("ease") else "") for e in m["effects"]) or "plain") + beat)
    return "\n".join(out + [f"! {n}" for n in told["notes"]])


def number(text):
    """A value from the command line: a number, true, false, null, a list, else the word itself."""
    try:
        return json.loads(text)
    except ValueError:
        return text


def pairs(words):
    values = {}
    for word in words:
        name, sign, text = word.partition("=")
        if not sign:
            raise ValueError(f"{word}: write name=value")
        if name.startswith("set."):
            values.setdefault("set", {})[name[4:]] = number(text)
        else:
            values[name] = number(text) if text else None
    return values


def change(film, data, what, words):
    """film.json after one command. Returns (film, what to say)."""
    film, clips, said = copy.deepcopy(film), {c["name"]: c for c in data["clips"]}, []
    rows = pieces(film, data)
    clip = lambda name: clips[rows[find(rows, name)]["shot"]]
    if what in ("split", "jump"):
        film["timeline"] = split(rows, words[0], float(words[1])) if what == "split" else jump(rows, words[0], float(words[1]), float((*words, JUMP)[2]), clip(words[0]))
        if what == "jump":                               # nothing but the jump
            film["marks"] = wish(film.get("marks", ()), {"cut": film["timeline"][find(rows, words[0]) + 1]["id"]}, {"use": "none"})
        if words[0] in film.get("velocity", {}):
            film["velocity"][film["timeline"][find(rows, words[0]) + 1]["id"]] = copy.deepcopy(film["velocity"][words[0]])
    elif what == "skip":
        film["timeline"] = skip(rows, words[0], float(words[1]), clip(words[0]))
    elif what == "trim":
        film["timeline"] = trim(rows, words[0], float(words[1]), float(words[2]), clip(words[0]))
    elif what == "move":
        film["timeline"] = move(rows, words[0], words[1])
    elif what == "drop":
        film["timeline"] = drop(rows, words[0])
        film["marks"] = [m for m in film.get("marks", ()) if words[0] not in (m.get("cut"), m.get("item"))]
        film.get("velocity", {}).pop(words[0], None)
    elif what == "add":
        if words[0] not in clips:
            raise ValueError(f"no shot {words[0]}; there are {', '.join(clips)}")
        film["timeline"] = add(rows, clips[words[0]], *words[1:2])
    elif what == "slip":
        film["timeline"] = slip(rows, words[0], float(words[1]), clip(words[0]))
    elif what == "fit":
        film["timeline"], said = fit(film, data, None if words[0] == "all" else float(words[0]))
        if said and words[0] != "all":
            raise ValueError(said[0])
    elif what == "beats":
        film["beats"] = sorted({round(float(w), 3) for w in words})
    elif what == "music":
        if words[0] == "none":
            film.pop("music", None)
            film.pop("beats", None)
        else:
            file = Path(words[0]).expanduser().resolve()
            if not file.is_file():
                raise ValueError(f"no file {file}")
            if (film.get("music") or {}).get("file") != str(file):
                film.pop("beats", None)                  # they belonged to the other song
            film["music"] = {**(film.get("music") or {}), "file": str(file), "from": float(words[1]) if len(words) > 1 else 0.0}
    elif what == "sfx":
        if words[0] == "none":
            film["sfx"] = [s for s in film.get("sfx", ()) if len(words) > 1 and abs(s["at"] - float(words[1])) > .02]
        else:
            file = words[0] if words[0] in MADE else str(Path(words[0]).expanduser().resolve())
            if file not in MADE and not Path(file).is_file():
                raise ValueError(f"no file {file}; ready-made: {', '.join(MADE)}")
            film["sfx"] = sorted([*film.get("sfx", ()), {"file": file, "at": round(float(words[1]), 3), "gain": float(words[2]) if len(words) > 2 else 1.0}], key=lambda s: s["at"])
    elif what == "mix":
        mix = dict(film.get("mix", {}))
        for name, value in pairs(words).items():
            if name == "mute":
                mix["mute"] = str(value).split(",") if value else []
                if wrong := set(mix["mute"]) - set(LAYERS):
                    raise ValueError(f"no layer {', '.join(wrong)}; there are {', '.join(LAYERS)}")
            elif name not in LAYERS or not isinstance(value, (int, float)) or not 0 <= value <= 2:
                raise ValueError(f"{name}: a layer is one of {', '.join(LAYERS)}, its loudness 0 to 2")
            else:
                mix[name] = value
        film["mix"] = mix
    elif what == "cover":
        film[words[0]] = covered(film.get(words[0]), words[0], words[1:])
        if not film[words[0]]:
            del film[words[0]]
    elif what == "velocity":
        film["velocity"] = leaping(film.get("velocity"), rows, data, list(words))
    elif what == "mark":
        key = wish_key(words[0], film)
        if words[1:] == ["none"]:
            film["marks"] = [m for m in film.get("marks", ()) if not same(m, key)]
        else:
            film["marks"] = wish(film.get("marks", ()), key, pairs(words[1:]))
    else:
        raise ValueError(f"no command {what}")
    for name in ("marks", "sfx", "beats", "velocity"):
        if name in film and not film[name]:
            del film[name]
    if what in ("split", "jump", "skip", "trim", "move", "drop", "add", "slip", "fit", "mark", "velocity"):
        planned(film, data)                              # refuses what cannot be made before anything is written
    return film, said


# --- a film from videos
def probe(file):
    head = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=avg_frame_rate,width,height:format=duration", "-of", "json", str(file)],
                                     capture_output=True, check=True, text=True).stdout)
    a, _, b = head["streams"][0]["avg_frame_rate"].partition("/")
    sound = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=index", "-of", "csv=p=0", str(file)], capture_output=True, text=True).stdout
    return {"fps": float(a) / float(b or 1), "seconds": float(head["format"]["duration"]), "sound": bool(sound.strip())}


def video(folder, files, view, size, fps):
    """Takes the videos apart into pictures of the film's size and writes the project <folder>.aovm and raw/raw.json beside them."""
    folder = Path(folder).expanduser().resolve()
    target = folder / f"{folder.name}{ENDING}"
    if old := next((f for f in (target, folder / "film.json") if f.exists()), None):
        raise ValueError(f"{old} exists already")
    todo = []
    for n, words in enumerate(files, 1):
        name, at, span = words.rpartition("@") if not Path(words).expanduser().exists() else (words, "", "")
        file = Path(name).expanduser().resolve()
        if not file.is_file():
            raise ValueError(f"no file {file}")
        told = probe(file)
        a, _, b = span.partition("-")
        a, b = float(a or 0), min(float(b or told["seconds"]), told["seconds"])
        if b - a < LEAST:
            raise ValueError(f"{file.name}: nothing between {a} and {b} s")
        todo.append((f"{n}-{file.stem}".replace(" ", "-").replace("#", "-").replace(":", "-"), file, a, b, told))
    clips, shots, marks, at, (w, h) = [], [], [], 0.0, size
    for n, (name, file, a, b, told) in enumerate(todo):
        out, rate = folder / "raw" / name, 60 if told["fps"] > 45 else 30                    # phones film at no steady rate
        out.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(a), "-t", str(b - a), "-i", str(file), "-vf",
                        f"fps={rate},scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h}", "-q:v", "2", "-start_number", "0", str(out / "%05d.jpg")], check=True)
        clip = {"name": name, "src": str(out), "fps": rate, "from": 0.0, "view": view, "match": [n * APART + a, n * APART + b], **({"sound": [str(file), a]} if told["sound"] else {})}
        long = int(count(clip) / rate * fps + 1e-6) / fps
        if n:
            marks.append({"at": round(at, 4), "kind": "cut", "strength": .6})
        clips.append({**clip, "long": round(long, 5)})
        shots.append({"name": name, "video": str(file), "span": [a, b]})
        at += long
        print(f"{name}: {long:.2f} s", flush=True)
    save(target, stamped({"title": folder.name, "size": list(size), "fps": fps, "shots": shots}))
    save(folder / "raw" / "raw.json", {"film": str(target), "fps": fps, "size": list(size), "seed": folder.name, "clips": clips, "marks": marks})
    return folder / "raw" / "raw.json"


def main():
    if sys.argv[1:2] == ["video"]:
        parser = argparse.ArgumentParser(prog="film_edit video")
        parser.add_argument("folder")
        parser.add_argument("files", nargs="+", metavar="FILE[@FROM-TO]")
        parser.add_argument("--view", default="top", choices=("top", "side", "close", "eyes"), help="the camera of the videos (top: as the game is played)")
        parser.add_argument("--size", default="1920x1080")
        parser.add_argument("--fps", type=int, default=30)
        args = parser.parse_args(sys.argv[2:])
        try:
            print(video(args.folder, args.files, args.view, [int(v) for v in args.size.split("x")], args.fps))
        except (ValueError, OSError, subprocess.CalledProcessError) as problem:
            parser.exit(1, f"{problem}\n")
        return
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    path, what, *words = sys.argv[1:]
    try:
        data, file, film = read(path)
        if what == "show":
            told = show(film, data)
            return print(json.dumps(told, ensure_ascii=False) if "--json" in words else table(told))
        film, said = change(film, data, what, words)
        save(file, film)
        for line in said:
            print("!", line)
    except IndexError:
        raise SystemExit(f"{what} needs more words, see --help") from None
    except (ValueError, OSError, KeyError) as problem:
        raise SystemExit(f"{what}: {problem}") from None


if __name__ == "__main__":
    main()

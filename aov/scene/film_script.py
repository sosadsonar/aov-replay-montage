"""A film as a script: acts, scenes with a purpose, lengths in beats, cameras by name.

    python -m aov.scene.film_script story.json            the script as a table to read (Markdown), with warnings
    python -m aov.scene.film_script --new story.json      a 42-second script to fill in (film_story.json)
    python -m aov.scene.film_script --cameras             the ready-made cameras (film_cameras.json)
    python -m aov.scene.film story.json draft|render|finish out.mp4       makes the film

story.json is a film.json (film.py) with "bpm" and "cast", whose shots may name a camera instead of describing one:
    {"name": "05-panic", "act": "II", "purpose": "what the audience must feel or learn", "use": "prey_eyes", "beats": 3,
     "clip": "06m01_clip", "span": [367.0, 367.6], "foe": "Tamyn", "set": {"fov": [54, 92], "yaw": 120}}
"cast" {"hero": ..., "foe": ..., "friend": ...} holds for all shots, a shot may change it. "set" changes camera values: one
number for all rows, a list for one per row. "hit_beat": 2 moves the start of the shot so that its first hit falls on that beat. "hush": 2
stops music and match on that beat until the hit. Everything else a shot says goes before what the ready-made camera says.
"""
import copy
import importlib.util
import json
from pathlib import Path
import sys

from aov import paths

CAMERAS = Path(__file__).with_name("film_cameras.json")


def moments(*args):
    """The timing of render_clip.py."""
    spec = importlib.util.spec_from_file_location("clip_clock", paths.REPO / "blender/clip_clock.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.moments(*args)


def cameras():
    return {k: v for k, v in json.loads(CAMERAS.read_text(encoding="utf-8")).items() if k != "_"}


def cast(value, roles):
    """Puts the heroes' names where the ready-made camera says HERO, FOE or FRIEND."""
    if isinstance(value, dict):
        return {k: cast(v, roles) for k, v in value.items()}
    if isinstance(value, list):
        return [cast(v, roles) for v in value]
    if value in ("HERO", "FOE", "FRIEND"):
        if value.lower() not in roles:
            raise SystemExit(f"this camera needs a {value.lower()}: name one in the shot or in \"cast\"")
        return roles[value.lower()]
    return value


def fill(shot, film, ready):
    """A shot with its camera and speeds written out in match seconds."""
    if "use" not in shot:
        return shot
    if shot["use"] not in ready:
        raise SystemExit(f"{shot['name']}: no camera called {shot['use']}; there are {', '.join(ready)}")
    roles = {**film.get("cast", {}), **{k: shot[k] for k in ("hero", "foe", "friend") if k in shot}}
    out = {**{k: v for k, v in cast(copy.deepcopy(ready[shot["use"]]), roles).items() if k != "for"}, **shot}
    a, b = shot["span"]
    at = lambda part: round(a + (b - a) * part, 4)
    if "camera" not in shot:
        for key, values in shot.get("set", {}).items():
            for k, row in enumerate(out["camera"]):
                row[key] = values[min(k, len(values) - 1)] if isinstance(values, list) and key != "on" else values
        out["camera"] = [{**row, "at": at(row["at"])} for row in out["camera"]]
    if "speed" not in shot:
        out["speed"] = [[at(part), speed] for part, speed in out["speed"]]
    if out.get("alone") is True:
        out["alone"] = [roles["hero"]]
    return out


def hit_beat(shot, film):
    """On which beat of the shot its first hit falls."""
    per_beat = 60 / film["bpm"] * film.get("fps", 30)
    times = moments(shot["span"], shot.get("speed", []), film.get("fps", 30), round(shot["beats"] * per_beat))
    hit = shot["hits"][0][0]
    k = max(sum(1 for t in times if t <= hit) - 1, 0)
    step = times[min(k + 1, len(times) - 1)] - times[k]
    return (k + ((hit - times[k]) / step if step > 0 else 0)) / per_beat


def land(shot, film, ready):
    """The shot with its start moved until the hit falls on the beat it names: later start, earlier hit."""
    if not shot.get("hit_beat"):
        return fill(shot, film, ready)
    hit, end = shot["hits"][0][0], shot["span"][1]
    starts = [round(hit - .05 - .005 * k, 3) for k in range(500)]
    tries = [fill({**shot, "span": [start, end]}, film, ready) for start in starts if start > shot["span"][0] - .6]
    return min(tries, key=lambda s: abs(hit_beat(s, film) - shot["hit_beat"]))


def expand(film):
    if any("use" in s for s in film["shots"]):
        ready = {**cameras(), **film.get("cameras", {})}
        film = {**film, "shots": [land(s, film, ready) for s in film["shots"]]}
    return film


def problems(film):
    """What would spoil the film: scenes without a purpose, hits outside their shot, a length that is not the one wanted."""
    found = []
    for shot in film["shots"]:
        name = shot["name"]
        if not shot.get("purpose"):
            found.append(f"{name}: no purpose; if nobody can say why it is there, leave it out")
        for at, hero in shot.get("hits", ()):
            if not shot["span"][0] <= at <= shot["span"][1]:
                found.append(f"{name}: the hit on {hero} at {at} is outside of the shot")
        if shot.get("hit_beat") and abs(hit_beat(shot, film) - shot["hit_beat"]) > .1:
            found.append(f"{name}: the hit falls on beat {hit_beat(shot, film):.2f}, not {shot['hit_beat']}")
        if "clip" not in shot and "painting" not in shot:
            found.append(f"{name}: neither a clip nor a painting")
    if film.get("seconds") and film.get("bpm"):
        long = sum(s.get("beats", 0) for s in film["shots"]) * 60 / film["bpm"]
        if abs(long - film["seconds"]) > .05:
            found.append(f"the film is {long:.2f} s long, not {film['seconds']}")
    return found


def lens(shot):
    """Angle, lens and focus of a shot in a few words."""
    if "camera" not in shot:
        moves = shot["painting"].get("camera", [[0, 0, 0, 0]])
        return "painting", f"push {moves[0][3]:g} → {moves[-1][3]:g}", "all sharp"
    first, last = shot["camera"][0], shot["camera"][-1]
    turn = lambda key: f"{first.get(key, 0):g}" + (f" → {last[key]:g}" if last.get(key, 0) != first.get(key, 0) else "")
    if first.get("eyes"):
        angle = f"eyes of {first['eyes']}" + (f", roll {turn('roll')}°" if last.get("roll") else "")
    else:
        angle = f"yaw {turn('yaw')}°, pitch {turn('pitch')}°, {turn('distance')} m"
    focus = [r["focus"] for r in shot["camera"] if isinstance(r.get("focus"), str)]
    blur = f"f/{turn('fstop')}" if first.get("fstop") else "all sharp"
    return angle, f"{turn('fov')}°", blur + (f", {focus[0]} → {focus[-1]}" if focus and focus[0] != focus[-1] else "")


def table(film):
    """The script for people."""
    beat, at, act, out = 60 / film["bpm"], 0, None, [f"# {film.get('title', 'Film')}", "", film.get("logline", ""), ""]
    for shot in film["shots"]:
        if shot.get("act") != act:
            act = shot.get("act")
            out += ["", f"## {act}", "", "| Time | Scene | Purpose | Camera | FOV | Depth of field | Match | Opens / closes | Sound |", "|---|---|---|---|---|---|---|---|---|"]
        long = shot["beats"] * beat
        angle, fov, blur = lens(shot)
        match = "–" if "span" not in shot else f"{shot['span'][0]:g}–{shot['span'][1]:g} s, ×{(shot['span'][1] - shot['span'][0]) / long:.2f}"
        out.append(f"| {at:.1f}–{at + long:.1f} | {shot['name']} | {shot.get('purpose', '')} | {angle} | {fov} | {blur} | {match} | "
                   f"{shot.get('in', 'cut')} / {shot.get('out', 'cut')} | {shot.get('sound', '')} |")
        at += long
    return "\n".join(out + ["", f"{at:.1f} s, {film['bpm']} beats a minute"])


def main():
    if sys.argv[1:] == ["--cameras"]:
        for name, camera in cameras().items():
            print(f"{name:15s} {camera['for']}")
        return
    if sys.argv[1] == "--new":
        with Path(sys.argv[2]).open("x", encoding="utf-8") as file:              # never writes over somebody's story
            file.write(CAMERAS.with_name("film_story.json").read_text(encoding="utf-8"))
        return
    film = expand(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")))
    print(table(film))
    for problem in problems(film):
        print("!", problem, file=sys.stderr)


if __name__ == "__main__":
    main()

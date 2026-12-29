"""Raw pictures for the edit: constant speed and nothing on top. All moves, bars and fog are left to post.

    python -m aov.scene.film film.json raw folder [shots]          renders with Unreal, goes on where it stopped, then writes into folder:
        <shot>.mov        ProRes 422 HQ, constant speed, no blur, shake, zoom, split, vignette or grade
        <shot>.wav        the game's sound of the same seconds
        raw.json          clips, camera angles and marks (cuts, kills with their place and direction): ready for keyframes.py plan

"raw" in film.json or in a shot:
    "handles": .5     seconds more on both ends, for transitions
    "fps": 60         pictures a second, chosen by hand: in a shot for this one, in the film for all others
    "dense": 120      in a shot, as film_recipes.json writes it: what suits it when nobody chose, so that a kill can be played slowly
                      without either the film's, twice as many for shots the script plays slower
                      python -m aov.scene.film film.json fps 60|auto [shots] writes "fps"; without shots for all of them
    "over": 0         rendered this much wider and higher (.1: 2112 x 1188 for 1920 x 1080), for moves that need more than a tenth
    "depth": true     also how far every point is: fog in post needs it
    "fstop": false    true keeps the blurred background of the script
The pictures stay in <film>.pictures/raw-<shot>/ as numbered PNG, with people.json (every hero's place), times.json and depth/.
"""
from concurrent.futures import ProcessPoolExecutor
import json
import math
from pathlib import Path
import subprocess

import numpy as np

DEFAULT = {"handles": .5, "fps": None, "over": 0.0, "depth": True, "fstop": False}
CLEAN = {"blur": 0.0, "vignette": 0.0, "shift": 0.0, "grain": 0.0}
LEFT_OUT = "beats", "speed", "in", "out", "colour", "tally", "caption", "title", "keep", "dying", "hush", "hit_beat", "bars", "fog", "use", "own", "move", "joins", "fits"
CLOSE = .6                                # a hero this high in the picture is a close-up
HIGH = 30                                 # degrees the camera looks down from which on it is a view from above
MARGIN = .03                              # seconds kept from the ends of a clip


def rate(film, shot):
    """Pictures a second a shot is rendered with."""
    mine = shot.get("raw", {})
    slowest = min([s for _, s in shot.get("speed", ())] or [1])
    return mine.get("fps") or film.get("raw", {}).get("fps") or mine.get("dense") or film.get("fps", 30) * (2 if slowest < .8 else 1)


def choose(film, fps, names=()):
    """Pictures a second for these shots, or for all; None leaves it to the recipes again. The film is changed.
    Where all have one choice and some of them shall go without it, the others keep it as their own."""
    if fps is not None and not 10 <= fps <= 240:
        raise ValueError(f"{fps} pictures a second: 10 to 240 can be rendered")
    if wrong := set(names) - {s["name"] for s in film["shots"]}:
        raise ValueError(f"no shot {', '.join(sorted(wrong))}")

    def put(one, value):
        raw = {k: v for k, v in one.get("raw", {}).items() if k != "fps"}
        if value is not None:
            raw["fps"] = value
        one.pop("raw", None)
        if raw:
            one["raw"] = raw
    if names and fps is None and (all_ := film.get("raw", {}).get("fps")):
        for shot in film["shots"]:
            if shot["name"] not in names and not shot.get("raw", {}).get("fps"):
                put(shot, all_)
        put(film, None)
    for shot in film["shots"]:
        if shot["name"] in names:
            put(shot, fps)
        elif not names:                                  # the choice for all counts for all
            if shot.get("raw", {}).get("fps") == 120 and "kill" in shot["name"]:       # films made before "dense": there this was the wish of the recipe
                shot["raw"] = {"dense": shot["raw"]["fps"], **shot["raw"]}
            put(shot, None)
    if not names:
        put(film, fps)


def frozen(shot):
    """The match second at which a shot stands still, or None."""
    return (shot.get("camera") or [{}])[0].get("freeze")


def window(film, shot):
    """(first, last) match second of the clip a shot is cut from."""
    report = Path(film["folder"]).expanduser() / f"{shot['clip']}.report.json"
    if not report.exists():
        return shot["span"]
    found = json.loads(report.read_text())
    return found["window_start"], found["window_start"] + found["seconds"]


def raw_shot(film, shot):
    say = {**DEFAULT, **film.get("raw", {}), **shot.get("raw", {})}
    a, b = shot["span"]
    first, last = window(film, shot)
    if frozen(shot) is not None:                         # nothing goes on there: there is always more of it
        first, last = -math.inf, math.inf
    start, end = max(a - say["handles"], min(a, first + MARGIN)), min(b + say["handles"], max(b, last - MARGIN))
    fps, rows = rate(film, shot), []
    for row in shot["camera"]:
        row = {k: v for k, v in row.items() if k != "shake" and (say["fstop"] or row.get("rack") or k not in ("fstop", "focus"))}
        if say["over"]:
            wide = math.radians(row.get("fov", 75 if row.get("eyes") else 30))
            row["fov"] = math.degrees(2 * math.atan(math.tan(wide / 2) * (1 + say["over"])))
        rows.append(row)
    out = {k: v for k, v in shot.items() if k not in LEFT_OUT}
    out.update(name=f"raw-{shot['name']}", span=[round(start, 4), round(end, 4)], speed=[], camera=rows, fps=fps, depth=bool(say["depth"]),
               unreal={**shot.get("unreal", {}), **CLEAN}, **({"after": link} if (link := shot.get("joins") or shot.get("fits")) else {}), handles=[round(a - start, 4), round(end - b, 4)], over=say["over"], of=shot["name"])
    return out


def raw_film(film, only=()):
    shots = [raw_shot(film, s) for s in film["shots"] if "clip" in s and (not only or s["name"] in only)]
    if not shots:
        raise SystemExit("no shot with a clip to render")
    over = {s["over"] for s in shots}
    if len(over) > 1:
        raise SystemExit("\"over\" has to be the same for all shots of a film")
    wider = 1 + over.pop()
    size = [2 * round(v * wider / 2) for v in film["size"]]
    from aov.scene.film_theme import lengths, of_film
    looks = {}
    if film.get("theme") or any(isinstance(s.get("theme"), str) for s in shots):          # the arc belongs to the film; a raw shot has handles on both sides
        spans = {n: (a, b) for n, (a, b) in lengths(film).items()} if film.get("theme") else {s["of"]: tuple(s["span"]) for s in shots}
        for shot in shots:
            a, b = spans[shot["of"]]
            spans[shot["of"]] = a - shot["handles"][0], b + shot["handles"][1]
        looks = {f"raw-{name}": look for name, look in of_film(film, spans, arc_spans=lengths(film) if film.get("theme") else None).items()}
    return {**{k: v for k, v in film.items() if k not in ("bars", "fog", "theme")}, "shots": shots, "size": size, "theme_looks": looks}


def one_depth(job):
    """An EXR of Unreal into a 16-bit PNG of a tenth of the size."""
    import cv2
    from aov.scene.film_fog import pack
    source, target = job
    head = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height,pix_fmt", "-of", "json", str(source)], capture_output=True, check=True, text=True).stdout
    head = json.loads(head)["streams"][0]
    w, h, kind = head["width"], head["height"], head["pix_fmt"]
    if not kind.startswith("gbr"):
        raise SystemExit(f"{source}: {kind} is no depth picture")
    # in the format of the file: ffmpeg holds every number at 1 when it changes one float format into another
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(source), "-f", "rawvideo", "-pix_fmt", kind, "-"], capture_output=True, check=True).stdout
    red = np.frombuffer(raw, "<f4" if "32" in kind else "<f2").reshape(-1, h, w)[2].astype(np.float32)
    cv2.imwrite(str(target), pack(np.nan_to_num(red / 100, nan=400, posinf=400)))


def tidy(folder, count):
    """What Unreal writes with depth switched on, into our names: 00000.png and depth/00000.png."""
    folder = Path(folder)
    far = sorted(f for f in folder.rglob("*.exr") if "WorldDepth" in f.name)
    if far:
        (folder / "depth").mkdir(exist_ok=True)
        with ProcessPoolExecutor(8) as pool:
            list(pool.map(one_depth, [(f, folder / "depth" / f"{number(f):05d}.png") for f in far]))
    elif list(folder.glob("*.exr")):
        raise SystemExit(f"{folder}: Unreal wrote no depth among {[f.name for f in list(folder.glob('*.exr'))[:4]]}")
    for file in folder.glob("*.exr"):
        file.unlink()
    for file in list(folder.glob("*.png")):
        if "WorldDepth" in file.name:
            file.unlink()
        elif not file.stem.isdigit():
            file.rename(folder / f"{number(file):05d}.png")
    have = len(list(folder.glob("?????.png")))
    if have != count:
        raise SystemExit(f"{folder}: {have} pictures instead of {count}")


def number(file):
    """The picture's number in a name like 00012.FinalImage.png or FinalImageMovieRenderQueue_WorldDepth.00012.exr"""
    return int(next(p for p in file.name.replace("_", ".").split(".") if p.isdigit()))


# --- what the edit is told
def view_of(shot, camera, people, size):
    """top, side, close or eyes: the names keyframes.py uses."""
    if any(r.get("eyes") for r in shot["camera"]):
        return "eyes"
    if math.degrees(math.asin(max(-1.0, min(1.0, -camera["ahead"][2])))) >= HIGH:
        return "top"
    seen = [p[2] * 2.2 * size[0] / size[1] for p in people.values() if p[0] is not None and 0 < p[0] < 1 and -.1 < p[1] < 1.1]
    return "close" if max(seen, default=0) >= CLOSE else "side"


def strikes(track, i, a, b, least=.10, apart=.35):
    """[(second, strength)]: when a hero loses much health at once between a and b. least: share of the bar within a fifth of a second."""
    from aov.replay.replay_motion import TICK
    first, last = max(int(a / TICK), 0), min(int(b / TICK) + 1, track.last)
    wide = max(1, round(.2 / TICK))
    hp, top = track.hp[:, i].astype(float), np.maximum(track.max_hp[:, i].astype(float), 1)
    rows = [((hp[max(t - wide, 0)] - hp[t]) / top[t], t) for t in range(first, last + 1)]
    out = []
    for lost, t in sorted(rows, reverse=True):
        if lost < least:
            break
        start = next((k for k in range(max(t - wide, 1), t + 1) if hp[k] < hp[k - 1]), t)            # when it began to fall, not when it had fallen
        second = start * TICK
        if a <= second <= b and all(abs(second - other) >= apart for other, _ in out):
            out.append((round(float(second), 3), round(float(min(.3 + lost, .7)), 2)))
    return sorted(out)


def plain(clip, before):
    """{"use": "none"} for the cut into a clip that belongs to the one before it, unless somebody wishes something else."""
    return {"use": "none"} if clip.get("after") == before else {}


def marks(film, shots, kills, names, track=None):
    """(clips, marks) of the raw shots one after the other. kills: [(second, killer, victim)] as roster indices. A shot with "strikes": true also gets
    a mark whenever one of the heroes it looks at loses much health, or name them: "strikes": [[second, hero, strength]]."""
    clips, found, at = [], [], 0.0
    for shot in shots:
        folder = Path(shot.get("folder") or film["root"] / shot["name"])          # "folder": light pictures of aov/studio/light.py
        baked, people = json.loads((folder / "shot.json").read_text()), json.loads((folder / "people.json").read_text())["rows"]
        before, after = shot["handles"]
        a, b = shot["span"][0] + before, shot["span"][1] - after
        long, fps = round((b - a) * film["fps"]) / film["fps"], shot["fps"]
        pick = lambda second: min(max(round((second - shot["span"][0]) * fps), 0), len(people) - 1)
        views = [view_of(shot, baked["camera"][k], {n: people[k][n] for n in names if n in people[k]}, film["size"]) for k in (pick(a + .1), pick(b - .1))]
        clip = {"name": shot["of"], "src": str(folder), "fps": fps, "from": round(before, 4), "long": round(long, 5), "view": views[0] if views[0] == views[1] else views,
                "match": [round(a, 3), round(b, 3)], **({"over": shot["over"]} if shot["over"] else {}), **({"flat": True} if shot.get("own") else {})}         # flat: no depth
        still = frozen(shot)
        if still is not None:
            clip.update(match=[round(still, 3)] * 2, frozen=True)
        if shot.get("after"):                            # the camera goes on, or was made to meet the picture before: nothing on that cut
            clip["after"] = shot["after"]
        if at:
            found.append({"at": round(at, 4), "kind": "cut", "strength": .6, **plain(clip, clips[-1]["name"])})
        dead = [(second, killer, victim, .8) for second, killer, victim in kills if a <= second <= b and still is None]
        blows, wanted = [], shot.get("strikes") if still is None else None
        if wanted is True and track is not None:
            seen = dict.fromkeys(n for r in shot["camera"] for n in (*r.get("on", ()), r.get("toward")) if isinstance(n, str))
            blows = [(second, None, names.index(n), much) for n in seen for second, much in strikes(track, names.index(n), a, b)]
        elif wanted and wanted is not True:
            blows = [(second, None, names.index(n), much) for second, n, much in wanted if a <= second <= b]
        for second, killer, victim, much in sorted(blows, key=lambda r: -r[3]):          # strongest first, a kill before all
            if all(abs(second - other[0]) >= .35 for other in dead):
                dead.append((second, killer, victim, much))
        for second, killer, victim, much in sorted(dead, key=lambda r: r[0]):
            n = pick(second)
            spot, source = people[n].get(names[victim]), people[n].get(names[killer]) if killer is not None else None
            mark = {"at": round(at + second - a, 4), "kind": "hit", "strength": much, "what": f"{names[killer]} > {names[victim]}" if killer is not None else f"{names[victim]} is hit"}
            if spot and spot[0] is not None:
                mark["focus"] = [round(min(max(spot[0], 0), 1), 3), round(min(max(spot[1], 0), 1), 3)]
                if source and source[0] is not None:
                    wide, tall = film["size"]
                    mark["direction"] = round(math.degrees(math.atan2((spot[1] - source[1]) * tall, (spot[0] - source[0]) * wide)))
            if much >= .8 or "anchor" not in clip:
                clip["anchor"] = [mark["at"], round(before + second - a, 4)]             # a change of speed must not move the hit
            found.append(mark)
        clips.append(clip)
        at += long
    hits = [m for m in found if m["kind"] == "hit" and m["strength"] >= .8]
    if hits:
        hits[-1]["strength"] = 1.0                       # the last one is what the film was for
    return clips, sorted(found, key=lambda m: m["at"])


def export(film, raw, folder):
    from aov.scene.health_bars import hero_names, own_hero
    from aov.scene.match_sound import open_match, render as sound
    folder.mkdir(parents=True, exist_ok=True)
    track, roster = open_match(film["match"])
    names = hero_names(roster)
    ear = names.index(own_hero(film))

    def write(shot):
        source, target = Path(shot.get("folder") or raw["root"] / shot["name"]), folder / shot["of"]
        a, b = shot["span"]
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", str(shot["fps"]), "-i", str(source / "%05d.png"), "-c:v", "prores_ks", "-profile:v", "3",
                        "-pix_fmt", "yuv422p10le", "-vendor", "apl0", "-vf", "scale=out_color_matrix=bt709:out_range=tv", "-colorspace", "bt709",
                        "-color_primaries", "bt709", "-color_trc", "bt709", f"{target}.mov"], check=True)
        if frozen(shot) is None:
            sound(track, roster, ear, a, b - a, Path(f"{target}.wav"), stems=False)
        print(f"{target}.mov")
    for shot in raw["shots"]:
        write(shot)
    clips, found = marks(raw, raw["shots"], track.kills(), names, track)
    keep = {k: film[k] for k in ("style", "match") if k in film}
    (folder / "raw.json").write_text(json.dumps({"film": str(film["file"]), "fps": film["fps"], "size": film["size"], "seed": film.get("title", "film"), **keep,
                                                 "clips": clips, "marks": found}, ensure_ascii=False, indent=1))
    print(folder / "raw.json")


def main(film, folder, only):
    """folder: None for the pictures alone, which lie beside film.json."""
    from aov.scene.film_hand import owned
    from aov.scene.film_unreal import render
    if film.get("engine") != "unreal":
        raise SystemExit("the raw export renders with Unreal: \"engine\": \"unreal\" in film.json")
    raw = raw_film(film, only)
    own = {s["name"]: one for s in film["shots"] if (one := owned(s))}
    todo = [s for s in raw["shots"] if s["of"] not in own]
    if todo:
        render({**raw, "shots": todo}, [], False)
    if folder is None:
        return
    export(film, {**raw, "shots": [{**s, **own.get(s["of"], {})} for s in raw["shots"]]}, folder)


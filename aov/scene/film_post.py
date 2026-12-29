"""Post for a raw export (film_raw.py): layers, keyframes, sound. The raw files stay as they are.

    python -m aov.scene.film_post dress raw/raw.json               paints fog, grade and health bars onto copies -> raw/dressed.json
    python -m aov.scene.film_post plan raw/dressed.json [style] [--fps 60]     chooses keyframes for cuts and hits -> raw/edit.json; change marks and run again
    python -m aov.scene.film_post cut raw/edit.json out.mp4 [--size 1280x720]     moves the pictures, adds the sound (.mov: ProRes)
    python -m aov.scene.film_post all raw/raw.json out.mp4 [style] [--fps] [--size]     the three after each other
    python -m aov.scene.film_post sound raw/edit.json folder       every layer of the sound as a file of its own: game, voices, music, sfx
--progress prints "PICTURE 12/300" while pictures are made, for an interface. Order, length and repetition of the shots, beats, sound effects and
loudness: "timeline", "beats", "sfx" and "mix" of film.json, see film_edit.py, which also makes a film from videos.

What is painted stands in film.json, in the film or in one shot, and can be changed without a new render: "fog" (film_fog.py), "bars"
(health_bars.py) and "post": {"grade": .3, "glow": .25, "vignette": .3}. A raw.json without any of them passes unchanged.
Also in film.json: "marks": [{"at": 12.4, "kind": "drop"}, {"match": 806.7, "use": "speed_ramp"}, {"cut": "4-chase", "use": "none"}] for places in the
song and for what a hit or a cut should get; "style": hype, velocity, cinematic or theme; "music": {"file": "song.flac", "from": 12.0, "gain": 1, "game": .6} (your song, from its second 12, the game's sound softer) and
"voices": a hero's line at a kill, chosen in the voice page (voice_page.py).
The keyframes come from the skill highlight-montage: AOV_SKILL names its folder, else skill/ of a packaged copy, else ~/skill-builder.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np

from aov import paths

JOBS = 8
RISE = 1.2                                # seconds the ready-made sound "rise" takes to its peak


def skill(name):
    own = paths.REPO / "skill"
    folder = Path(os.environ.get("AOV_SKILL") or (own if own.is_dir() else Path.home() / "skill-builder"))
    script = folder / "scripts" / name
    if not script.exists():
        raise SystemExit(f"{script} not found: AOV_SKILL has to name the folder of the skill (github.com/sosadsonar/skill-builder)")
    return script


def tool(name):
    """A script of the skill as a module."""
    import importlib.util
    path = skill(f"{name}.py")
    if str(path.parent) not in sys.path:
        sys.path.insert(0, str(path.parent))
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, path)
        sys.modules[name] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sys.modules[name])
    return sys.modules[name]


def open_edit(path):
    """(the .json, the film it belongs to, {name: shot of the film})"""
    from aov.scene.film import load
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    film = load(data["film"])
    return data, film, {s["name"]: s for s in film["shots"]}


# --- layers
def finish(picture, say, n):
    """The film's color, as far as "post" asks for it."""
    import cv2
    from aov.scene.film import glow, grade
    p = picture
    if say.get("glow"):
        p = p + glow(p) * say["glow"]
    if say.get("grade"):
        p = p + (grade(p) - p) * say["grade"]
    if say.get("vignette"):
        h, w = p.shape[:2]
        x, y = np.linspace(-1, 1, w, dtype=np.float32)[None, :, None], np.linspace(-1, 1, h, dtype=np.float32)[:, None, None]
        p = p * (1 - say["vignette"] * np.clip(x * x * .8 + y * y * .45 - .15, 0, 1))
    if say.get("grain"):
        h, w = p.shape[:2]
        p = p + cv2.GaussianBlur(np.random.default_rng(n).standard_normal((h, w), dtype=np.float32), (0, 0), .7)[..., None] * say["grain"]
    return p


def dress_part(job):
    import cv2
    from aov.scene import film_fog, health_bars
    from aov.scene.match_sound import open_match
    cv2.setNumThreads(1)
    film, shot, folder, out, part, of = job
    files, bars, fog = sorted(f for f in folder.glob("?????.*") if f.suffix in (".png", ".jpg")), None, None
    if "video" not in shot:                              # nobody knows where the heroes of a video stand
        match = open_match(film["match"])
        bars = health_bars.of_shot({**film, "size": [1, 1], **size_of(files[0])}, shot, folder, match=match)
        fog = film_fog.of_shot(film, shot, folder, *match)
    say = shot.get("post", film.get("post")) or {}
    for n in range(part, len(files), of):
        p = cv2.imread(str(files[n])).astype(np.float32) / 255
        if fog:
            p = fog(p, n).astype(np.float32)
        p = finish(p, say, n).astype(np.float32)
        if bars:
            hide = fog.hides if fog else None
            line = [{**r, "alpha": r["alpha"] * (1 - hide(r["name"], n))} for r in bars[n]] if hide else bars[n]
            p = health_bars.over(p, health_bars.paint(line, (p.shape[1], p.shape[0])))
        spread = np.random.default_rng(n).random(p.shape, np.float32) - .5          # half a step of noise: no bands in smooth fog
        cv2.imwrite(str(out / f"{n:05d}.png"), np.clip(p * 255 + spread + .5, 0, 255).astype(np.uint8), [cv2.IMWRITE_PNG_COMPRESSION, 1])
    return len(files)


def size_of(file):
    import cv2
    h, w = cv2.imread(str(file)).shape[:2]
    return {"size": [w, h]}


def dress(path, say=lambda done, of: None):
    from aov.scene import film_fog, health_bars
    data, film, shots = open_edit(path)
    data["covers"] = {k: film.get(k) or None for k in ("bars", "fog")}         # what is painted here; film.json may say something else by the time it is done
    jobs = []
    for clip in data["clips"]:
        shot = {**shots[clip["name"]], "fps": clip["fps"]}
        if clip.get("light") or clip.get("flat"):        # no depth: the fog comes with the finished pictures
            shot["fog"] = False
        layers = health_bars.wish(film, shot) or film_fog.wish(film, shot)
        if layers and "video" in shot:
            print(f"! {clip['name']} is a video: health bars and fog need a match")
        if not (layers and "video" not in shot or shot.get("post", film.get("post"))):
            continue
        folder = Path(clip["src"])
        out = Path(path).parent / "dressed" / clip["name"]
        out.mkdir(parents=True, exist_ok=True)
        for old in out.glob("?????.png"):
            old.unlink()
        jobs += [(film, shot, folder, out, k, JOBS) for k in range(JOBS)]
        clip.update(raw=clip["src"], src=str(out))
    with ProcessPoolExecutor(JOBS) as pool:
        for done, _ in enumerate(pool.map(dress_part, jobs), 1):
            say(done, len(jobs))
    target = Path(path).with_name("dressed.json")
    target.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    print(f"{target}: {len(jobs) // JOBS} of {len(data['clips'])} shots painted")
    return target


# --- keyframes and sound
def with_wishes(data, wishes):
    """The marks of raw.json with those of film.json. {"match": 806.7, "use": "speed_ramp"} changes the hit at that match second, or adds one;
    {"at": 12.4, "kind": "drop"} is a second of the film, such as a place in the song; {"cut": "4-chase", "use": "none"} is the cut into that shot."""
    marks, starts, at = [dict(m) for m in data["marks"]], {}, 0.0
    loose = data.get("arranged")                         # a wish for a piece that the timeline does not show now is kept for later
    for clip in data["clips"]:
        starts[clip["name"]] = at, clip
        for mark in marks:                               # a name of its own: a mark more or less must not change what the others get
            if at - 1e-6 <= mark["at"] < at + clip["long"] - 1e-6:
                mark.setdefault("id", f"{clip['name']} {mark['kind']} {mark['at'] - at:.2f}")
        at += clip["long"]
    own = list(marks)                                    # those of the match; what a wish adds is not changed by the next wish
    for wish in wishes:
        more = {k: v for k, v in wish.items() if k not in ("match", "item") and not (k == "cut" and isinstance(v, str))}
        if "match" in wish:
            spot = next((begin + wish["match"] - clip["match"][0] for name, (begin, clip) in starts.items()
                         if clip["match"][0] <= wish["match"] <= clip["match"][1] and wish.get("item", name) == name), None)
            if spot is None:
                if loose:
                    continue
                raise SystemExit(f"marks: match second {wish['match']} is in no shot")
            old = min((m for m in own if m["kind"] == "hit" and abs(m["at"] - spot) < .2), key=lambda m: abs(m["at"] - spot), default=None)
        elif isinstance(wish.get("cut"), str):
            if wish["cut"] not in starts:
                if loose:
                    continue
                raise SystemExit(f"marks: no shot is called {wish['cut']}")
            spot = starts[wish["cut"]][0]
            old = next((m for m in own if m["kind"] == "cut" and abs(m["at"] - spot) < .01), None)
        else:
            spot, old = wish["at"], None
        if old:
            old.update(more)
        else:
            marks.append({"kind": "hit", "strength": .7, "id": f"script {spot:.2f}", "by": "script", **({"sticks": True} if "match" in wish else {}), **more, "at": round(spot, 4)})
    return {**data, "marks": sorted(marks, key=lambda m: m["at"])}


def plan(path, style=None, fps=None):
    from aov.scene.film_edit import timed
    target, marked = Path(path).with_name("edit.json"), Path(path).with_name("marks.json")
    film = json.loads(Path(json.loads(Path(path).read_text(encoding="utf-8"))["film"]).read_text(encoding="utf-8"))
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    data = with_wishes(timed(film, {**data, **({"fps": fps} if fps else {})}), film.get("marks", ()))
    marked.write_text(json.dumps({**data, **({"style": film["style"]} if "style" in film else {})}, ensure_ascii=False, indent=1))
    subprocess.run([sys.executable, str(skill("keyframes.py")), "plan", str(marked), "-o", str(target), *(["--style", style] if style else [])], check=True)
    data = json.loads(target.read_text(encoding="utf-8"))
    for e in data["effects"]:
        print(f"  {e['at']:6.2f} s  {e['mark']:5s} {e.get('view', ''):10s} {e['technique']} {e['variant']}")
    return target


def read_sound(file, *more):
    from aov.scene.match_sound import RATE
    return np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", *more, "-i", str(file), "-f", "f32le", "-ac", "2", "-ar", str(RATE), "-"],
                                        capture_output=True, check=True).stdout, np.float32).reshape(-1, 2).copy()


def along_clock(clip, seconds, rate):
    """The sound of a video, played as fast as its pictures."""
    from aov.scene.match_sound import RATE
    file, begin = clip["sound"]
    first, last = max(min(seconds), 0), max(seconds) + 1 / rate
    heard = read_sound(file, "-ss", str(begin + first), "-t", str(last - first))
    if not len(heard):
        return np.zeros((round(len(seconds) / rate * RATE), 2), np.float32)
    spots = (np.interp(np.arange(round(len(seconds) / rate * RATE)) / RATE * rate, np.arange(len(seconds) + 1), [*seconds, last]) - first) * RATE
    return np.stack([np.interp(spots, np.arange(len(heard)), heard[:, k], 0, 0) for k in (0, 1)], 1).astype(np.float32)


def runs(moments):
    """[(from picture, to picture, backwards)]: where a clip plays on and where it is rewound. A picture that stands still belongs to what goes on."""
    ways, out = np.sign(np.diff(moments)), []
    for n, way in enumerate(ways):
        back = way < 0
        if out and out[-1][2] == back:
            out[-1][1] = n + 2
        else:
            out.append([n if not out else n + 1, n + 2, back])
    return [tuple(r) for r in out] or [(0, len(moments), False)]


SPLIT, SOFT = 1.5, .12                    # seconds a sound may be cut before or after its picture; how gently it comes and goes then


def splits(film, clock):
    """[(earlier, later)] in pictures for every clip: how much sooner its sound begins than its pictures, and how much longer it goes on. {"cut": "4-chase",
    "sound": -0.4} is a J-cut, the sound of 4-chase comes first; above 0 is an L-cut, the sound before it stays over its pictures."""
    said, long = {w["cut"]: w["sound"] for w in film.get("marks", ()) if isinstance(w.get("cut"), str) and w.get("sound")}, [len(c["seconds"]) for c in clock["clips"]]
    shift = [0] * (len(long) + 1)
    for n in range(1, len(long)):
        late = round(min(max(said.get(clock["clips"][n].get("name"), 0), -SPLIT), SPLIT) * clock["fps"])
        low, high = shift[n - 1] + 3 - long[n - 1], long[n] - 3                      # every clip keeps a little of its own sound
        shift[n] = min(max(late, low), high) if low < high else 0
    return [(-shift[n], shift[n + 1]) for n in range(len(long))]


def heard(seconds, earlier, later, rate):
    """The moments whose sound belongs to a clip; what goes beyond its pictures runs as fast as life."""
    seconds = [float(v) for v in seconds]
    seconds = [seconds[0] - k / rate for k in range(earlier, 0, -1)] + seconds[max(-earlier, 0):]
    return seconds + [seconds[-1] + k / rate for k in range(1, later + 1)] if later >= 0 else seconds[:later]


def hush(edit, rate, count):
    """How much of the sound is left at every sample, 0..1: a smash cut comes out of silence (track "hush" of an effect). None when nothing is quiet."""
    from aov.scene.match_sound import RATE
    quiet = [e for e in edit["effects"] if "hush" in e["tracks"]]
    if not quiet:
        return None
    left, value = np.ones(count, np.float32), tool("keyframes").at
    for e in quiet:
        times = np.arange(e["span"][0], .01, .25)
        gone = [value(e, "hush", f - 1e-6) for f in times]
        a, b = max(round((e["at"] + times[0] / rate) * RATE), 0), min(round(e["at"] * RATE), count)
        left[a:b] *= 1 - np.interp(np.arange(a, b) / RATE, e["at"] + times / rate, gone).astype(np.float32)
    return left


def softened(piece, first, last):
    """A sound that comes and goes within so many seconds."""
    from aov.scene.match_sound import RATE
    for long, way in ((first, slice(None)), (last, slice(None, None, -1))):
        edge = min(int(long * RATE), len(piece) // 2)
        piece[way][:edge] *= np.linspace(0, 1, edge)[:, None]
    return piece


def ringing(piece, seconds):
    """What is left in the air of a sound when time stops: it dies away in a large, empty room."""
    from aov.scene.match_sound import RATE
    long = int(seconds * RATE)
    time = np.arange(long) / RATE
    room = np.random.default_rng(7).normal(size=(long, 2)) * np.exp(-3.2 * time)[:, None]
    size = 1 << int(len(piece) + long).bit_length()
    out = np.fft.irfft(np.fft.rfft(piece, size, 0) * np.fft.rfft(room, size, 0) / (1 + (np.fft.rfftfreq(size, 1 / RATE) / 2500)[:, None] ** 2), size, 0)[len(piece):len(piece) + long]
    loud = lambda x: float(np.sqrt(np.mean(np.square(x)))) if len(x) else 0
    return (out * (.8 * loud(piece) / max(loud(out[:RATE // 5]), 1e-9))).astype(np.float32)


def layers(edit, film, shots, clock, output):
    """{"game", "voices", "music", "sfx"} along the clock of the edit, each as long as the film and not yet as loud as "mix" says."""
    from aov.scene import film_sound
    from aov.scene.film_sound import put
    from aov.scene.match_sound import RATE, open_match, render
    rate = clock["fps"]
    total = sum(len(c["seconds"]) for c in clock["clips"]) / rate
    empty, read = lambda: np.zeros((int((total + .5) * RATE), 2), np.float32), read_sound
    game, voices, effects, song = empty(), empty(), empty(), empty()
    if any("sound" not in c and "video" not in shots[c.get("shot", c["name"])] for c in edit["clips"]):
        from aov.scene.health_bars import hero_names, own_hero
        track, roster = open_match(film["match"])
        names = hero_names(roster)
    lines = film.get("voices", ())
    clock = {**clock, "clips": [{**row, "name": clip["name"]} for clip, row in zip(edit["clips"], clock["clips"])]}
    for clip, row, (earlier, later) in zip(edit["clips"], clock["clips"], splits(film, clock)):
        edges = (SOFT if earlier else .02), (SOFT if later else .02)
        shot = shots[clip.get("shot", clip["name"])]
        if "video" in shot:
            if "sound" in clip:
                piece = along_clock(clip, heard(row["seconds"], earlier, later, rate), rate)
                put(game, softened(piece, *edges) if earlier or later else piece, (row["first"] - earlier) / rate)
            continue
        begin = json.loads((Path(clip.get("raw", clip["src"])) / "times.json").read_text())
        begin = begin["window_start"] + begin["times"][0]
        moments = np.round(begin + np.array(row["seconds"]), 4)
        ear = names.index(shot.get("ear") or next((r["eyes"] for r in shot["camera"] if r.get("eyes")), None) or own_hero(film))
        file = Path(output).with_suffix(f".{clip['name']}.flac")
        quiet = {round(v["at"], 2) for v in lines}
        said = set()
        if clip.get("frozen"):
            render(track, roster, ear, begin - .7, .7, file, stems=False)
            piece = ringing(read(file), (len(moments) + earlier + later) / rate)
            file.unlink()
            put(game, softened(piece, SOFT if earlier > 0 else .004, .15), (row["first"] - earlier) / rate)
            continue
        shown, moments = moments, np.round(heard(moments, earlier, later, rate), 4)
        for a, b, back in runs(moments):                 # what is rewound sounds backwards
            part = np.maximum.accumulate(moments[a:b][::-1] if back else moments[a:b])
            render(track, roster, ear, float(part[0]), float(part[-1] - part[0]) + 1 / rate, file, stems=False,
                   times={"fps": rate, "times": [float(v) for v in part], "window_start": 0}, **({"without": quiet} if quiet else {}))
            piece = read(file)[:int(len(part) / rate * RATE)]
            file.unlink()
            piece = piece[::-1].copy() if back else piece
            softened(piece, edges[0] if a == 0 else .02, edges[1] if b == len(moments) else .02)
            put(game, piece, (row["first"] - earlier + a) / rate)
        for a, b, back in runs(shown):
            part = np.maximum.accumulate(shown[a:b])
            for n, line in enumerate(lines):             # a chosen line keeps its own speed, whatever the picture does, and is said once
                if not back and n not in said and part[0] <= line["at"] <= part[-1]:
                    from aov.scene.voice_page import audio
                    said.add(n)
                    put(voices, audio(line) * line.get("gain", 1.0), (row["first"] + a + float(np.interp(line["at"], part, np.arange(len(part))))) / rate + line.get("late", .15))
    music = film.get("music")
    if music:
        piece = read(Path(music["file"]).expanduser(), "-ss", str(music.get("from", 0)))[:len(song)]
        song[:len(piece)] = piece
    for one in film.get("sfx", ()):
        made = {"boom": film_sound.boom, "heart": film_sound.heart, "rise": lambda: film_sound.rise(RISE)}.get(one["file"])
        put(effects, made() if made else read(Path(one["file"]).expanduser()), one["at"] - (RISE if one["file"] == "rise" else 0), one.get("gain", 1.0))       # a rise ends at its second
    left = hush(edit, rate, len(game))
    if left is not None:
        for layer in (game, song, effects):              # a line somebody says goes on
            layer *= left[:, None]
    return {name: layer[:int(total * RATE)] for name, layer in (("game", game), ("voices", voices), ("music", song), ("sfx", effects))}


def loudness(film):
    """How loud every layer is, 0 for those that are muted. "music": {"gain", "game"} are the older way to say it."""
    music, mix = film.get("music") or {}, film.get("mix", {})
    gains = {"game": music.get("game", .6) if music else 1.0, "voices": music.get("game", .6) if music else 1.0, "music": music.get("gain", 1.0), "sfx": 1.0}
    return {k: 0.0 if k in mix.get("mute", ()) else mix.get(k, v) for k, v in gains.items()}


def sound(edit, film, shots, clock, output):
    """All layers together, as loud as "mix" says."""
    from aov.scene.film_sound import limit
    from aov.scene.match_sound import save
    gains, found = loudness(film), layers(edit, film, shots, clock, output)
    return save(output, limit(sum(layer * gains[name] for name, layer in found.items())))


def stems(path, folder):
    """The layers as files, for a preview that changes their loudness while it plays."""
    from aov.scene.match_sound import save
    data, film, shots = open_edit(path)
    folder = Path(folder).expanduser()
    folder.mkdir(parents=True, exist_ok=True)
    clock = {"fps": data["fps"], "clips": tool("keyframe_render").Film(data, [64, 36]).shown()}
    for name, layer in layers(data, film, shots, clock, folder / "game.flac").items():
        if layer.any():
            print(save(folder / f"{name}.flac", layer))
        else:
            (folder / f"{name}.flac").unlink(missing_ok=True)


def cut(path, output, size=None, progress=False):
    output = Path(output).expanduser()
    output.parent.mkdir(parents=True, exist_ok=True)
    data, film, shots = open_edit(path)
    clock, silent = output.with_suffix(".clock.json"), output.with_suffix(".silent" + output.suffix)
    subprocess.run([sys.executable, str(skill("keyframe_render.py")), str(path), str(silent), "--clock", str(clock), "--jobs", str(JOBS - 2),
                    *(["--size", size] if size else []), *(["--progress"] if progress else [])], check=True)
    track = sound(data, film, shots, json.loads(clock.read_text()), output.with_suffix(".flac"))
    kind = ["-c:a", "pcm_s24le"] if output.suffix == ".mov" else ["-c:a", "aac", "-b:a", "320k", "-movflags", "+faststart"]
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(silent), "-i", str(track), "-c:v", "copy", *kind, "-shortest", str(output)], check=True)
    silent.unlink()
    print(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=("dress", "plan", "cut", "all", "sound"))
    parser.add_argument("path")
    parser.add_argument("rest", nargs="*", metavar="out or style")
    parser.add_argument("--size", help="of the finished film, such as 1280x720; the pictures are only made smaller or larger")
    parser.add_argument("--fps", type=int, help="of the finished film (default: what film.json says)")
    parser.add_argument("--progress", action="store_true")
    args = parser.parse_args()
    what, path, rest = args.what, args.path, args.rest
    if what in ("cut", "all", "sound") and not rest:
        parser.error(f"{what} needs a name for what it makes")
    say = (lambda done, of: print(f"PART {done}/{of}", flush=True)) if args.progress else lambda done, of: None
    if what == "dress":
        dress(path, say)
    elif what == "plan":
        plan(path, *rest[:1], fps=args.fps)
    elif what == "cut":
        cut(path, rest[0], args.size, args.progress)
    elif what == "sound":
        stems(path, rest[0])
    else:
        cut(plan(dress(path, say), *rest[1:2], fps=args.fps), rest[0], args.size, args.progress)


if __name__ == "__main__":
    main()

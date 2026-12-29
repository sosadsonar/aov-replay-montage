"""A shot by hand: opened in Unreal or Blender, changed there, rendered there, and taken back into the film.

    python -m aov.scene.film_hand film.json unreal 3-duel          a project of its own with this shot, and the editor on it (--no-open: only made)
    python -m aov.scene.film_hand film.json blender 3-duel         a .blend with this shot's camera and length
    python -m aov.scene.film_hand film.json take 3-duel FILE       a video, or a folder of numbered pictures, becomes the shot
    python -m aov.scene.film_hand film.json use 3-duel own|app     which of the two versions the film shows; the other is kept

What is opened are copies in <film>.hand/<shot>/: the app never writes into them again, however often it renders, and a second "unreal" opens the
same copy with everything that was changed. --fresh makes a new copy and moves the old one aside.
What is taken back has to be as long as the shot, or as the shot with its handles (the seconds in front and behind that transitions need); another number of
pictures a second is brought to the film's. Heroes' places for health bars come from the app's version, so they are right as long as the camera was not
moved. Fog needs to know how far everything is and is left out.
In film.json: "own": {"folder", "span", "handles", "fps", "shift", "on"} in the shot; shift: seconds of the app's version before the first picture.
"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time

from aov.scene.film import load

KINDS = ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".exr"
OPEN_LEVEL = """import unreal
def look(delta):
    unreal.unregister_slate_post_tick_callback(handle)
    unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).load_level("{home}/Level")
    unreal.LevelSequenceEditorBlueprintLibrary.open_level_sequence(unreal.load_asset("{home}/Sequence"))
handle = unreal.register_slate_post_tick_callback(look)
"""


def shot_of(film, name):
    shot = next((s for s in film["shots"] if s["name"] == name), None)
    if shot is None:
        raise SystemExit(f"no shot {name}; there are {', '.join(s['name'] for s in film['shots'])}")
    if "clip" not in shot:
        raise SystemExit(f"{name} is not filmed in the match")
    return shot


def home(film, name):
    return film["root"].with_suffix(".hand") / name


def aside(folder):
    """An old copy is moved away, never deleted."""
    if folder.exists():
        folder.rename(folder.with_name(f"{folder.name}-{time.strftime('%Y%m%d-%H%M%S')}"))


# --- opened
def unreal(film, name, fresh=False, show=True):
    from aov.scene import film_unreal
    from aov.scene.film_raw import raw_film
    folder, whole = home(film, name) / "unreal", raw_film(film, [name])
    shot, project = whole["shots"][0], folder / "AovFilm.uproject"
    if fresh:
        aside(folder)
    if not project.exists():
        base = film["root"].with_suffix(".unreal")
        inside = Path("Content/AoV/Shots") / shot["name"].replace("-", "_") / "Level.umap"
        baked = film_unreal.bake(whole, [shot])
        # what lies in the project may show an older version of the shot
        mark = film["root"].with_suffix(".bake") / shot["name"] / "stamp"
        if not (base / inside).exists() or (base / inside).stat().st_mtime < mark.stat().st_mtime:
            film_unreal.make_project(whole)
            film_unreal.run(whole, film_unreal.job(whole, [shot], baked, False, render=False))
        half = folder.with_name("unreal.part")
        shutil.rmtree(half, ignore_errors=True)
        shutil.copytree(base, half, ignore=shutil.ignore_patterns("*.log", "job.json", "report.json", "Autosaves", "Logs", "Intermediate"))
        for other in (half / "Content/AoV/Shots").iterdir():
            if other.name != shot["name"].replace("-", "_"):
                shutil.rmtree(other)
        for file in (*half.glob("Saved/Config/*/EditorPerProjectUserSettings.ini"), *half.glob(".mcp.json")):      # a render must not take this editor for the app's own
            file.write_text(file.read_text().replace(str(film_unreal.PORT), str(film_unreal.PORT + 20)))
        half.rename(folder)
    if show:
        start = folder / "open_shot.py"
        start.write_text(OPEN_LEVEL.format(home=f"/Game/AoV/Shots/{shot['name'].replace('-', '_')}"))
        go([str(film_unreal.editor(film)).replace("-Cmd", ""), str(project), f"-ExecCmds=py {start}", f"-ModelContextProtocolPort={film_unreal.PORT + 20}"], folder / "editor.log")
    return project


def blend(film, name, fresh=False, show=True):
    from aov.scene.export_match import blender, make_blend
    from aov.scene.film_raw import raw_film
    folder = home(film, name) / "blender"
    if fresh:
        aside(folder)
    target = folder / f"{name}.blend"
    if not target.exists():
        shot, source = raw_film(film, [name])["shots"][0], Path(film["folder"]).expanduser() / shot_of(film, name)["clip"]
        folder.mkdir(parents=True, exist_ok=True)
        glb = folder / f"{name}.glb"
        shutil.copy2(source.with_suffix(".glb"), glb)
        for ending in (".vfx", ".report.json", ".flac"):
            if (one := source.with_suffix(ending)).exists():
                shutil.copytree(one, glb.with_suffix(ending), dirs_exist_ok=True) if one.is_dir() else shutil.copy2(one, glb.with_suffix(ending))
        glb.with_suffix(".plan.json").write_text(json.dumps({"clock": "match", "camera": shot["camera"], **({"path": shot["path"]} if "path" in shot else {})}))
        make_blend(glb)
        report = json.loads(glb.with_suffix(".report.json").read_text()) if glb.with_suffix(".report.json").exists() else {}
        begin, (w, h) = report.get("window_start", 0), film["size"]
        first, last = shot["span"][0] - begin, shot["span"][1] - begin
        words = f"import bpy; s=bpy.context.scene; f=s.render.fps/s.render.fps_base; s.frame_start=round({first}*f); s.frame_end=max(s.frame_start,round({last}*f)-1); s.frame_set(s.frame_start); " \
                f"s.render.resolution_x={w}; s.render.resolution_y={h}; s.render.filepath='//render/'; bpy.ops.wm.save_mainfile()"
        done = subprocess.run([blender(), "--background", str(target), "--python-exit-code", "1", "--python-expr", words], capture_output=True, text=True)
        if done.returncode:
            aside(folder)
            raise SystemExit("Blender: " + (done.stdout + done.stderr)[-600:])
    if show:
        go([blender(), str(target)], folder / "blender.log")
    return target


def go(words, log):
    """A program that stays open after this one has ended."""
    with Path(log).open("w") as text:
        subprocess.Popen(words, stdout=text, stderr=subprocess.STDOUT, start_new_session=True)


# --- taken back
def measured(source, fps):
    """(what ffmpeg reads, seconds) of a video or a folder of numbered pictures, which are taken for the shot's own number a second."""
    source = Path(source).expanduser().resolve()
    if source.is_dir():
        files = sorted(f for f in source.iterdir() if f.suffix.lower() in KINDS and any(c.isdigit() for c in f.stem) and "WorldDepth" not in f.name)
        if not files:
            raise SystemExit(f"no numbered pictures in {source}")
        return files, len(files) / fps
    if not source.is_file():
        raise SystemExit(f"no file {source}")
    from aov.scene.film_edit import probe
    try:
        return source, probe(source)["seconds"]
    except (subprocess.CalledProcessError, IndexError, KeyError, ValueError):
        raise SystemExit(f"{source.name} is no video") from None


def take(film, name, source):
    """Puts the pictures into <film>.own/<shot>/ and says so in film.json. Returns the folder."""
    from aov.scene.film_raw import raw_film
    shot_of(film, name)
    whole = raw_film(film, [name])
    shot, (before, after) = whole["shots"][0], whole["shots"][0]["handles"]
    found, long = measured(source, shot["fps"])
    full, bare, near = shot["span"][1] - shot["span"][0], shot["span"][1] - shot["span"][0] - before - after, 1.6 / min(30, shot["fps"])
    if abs(long - full) <= near:
        handles, start, seconds = [before, after], shot["span"][0], full
    elif abs(long - bare) <= near:
        handles, start, seconds = [0.0, 0.0], shot["span"][0] + before, bare
    else:
        raise SystemExit(f"{Path(source).name} is {long:.2f} s long, the shot needs {bare:.2f} s, or {full:.2f} s with its handles")
    made = next((f for f in (film["root"] / shot["name"], film["root"].with_suffix(".light") / name) if (f / "people.json").exists() and (f / "shot.json").exists()), None)
    if made is None:
        raise SystemExit(f"{name}: draw its light pictures first (python -m aov.studio.light)")
    target = film["root"].with_suffix(".own") / name
    half = target.with_name(f"{name}.part")
    shutil.rmtree(half, ignore_errors=True)
    half.mkdir(parents=True)
    fps, (w, h), count = shot["fps"], whole["size"], max(1, round(seconds * shot["fps"]))
    fit = f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h}"
    if isinstance(found, list):
        lines = half / "list.txt"
        lines.write_text("".join(f"file '{str(f).replace(chr(39), chr(39) + chr(92) + chr(39) + chr(39))}'\nduration {1 / fps}\n" for f in found))
        words = ["-f", "concat", "-safe", "0", "-r", str(fps), "-i", str(lines), "-vf", fit]
    else:
        words = ["-i", str(found), "-vf", f"fps={fps},{fit}"]
    subprocess.run(["ffmpeg", "-v", "error", "-y", *words, "-frames:v", str(count), "-start_number", "0", str(half / "%05d.png")], check=True)
    (half / "list.txt").unlink(missing_ok=True)
    files = sorted(half.glob("?????.png"))
    if not files:
        raise SystemExit(f"nothing could be read from {source}")
    for n in range(len(files), count):                   # a picture less at the end is not seen
        shutil.copy2(files[-1], half / f"{n:05d}.png")
    # where the heroes and the camera were, at the same moments of the match
    kept, crowd = json.loads((made / "shot.json").read_text()), json.loads((made / "people.json").read_text())
    clock = json.loads((made / "times.json").read_text())
    at = lambda n: min(range(len(clock["times"])), key=lambda k: abs(clock["window_start"] + clock["times"][k] - start - n / fps))
    picks = [at(n) for n in range(count)]
    (half / "shot.json").write_text(json.dumps({"fps": fps, "count": count, "size": [w, h], "camera": [kept["camera"][k] for k in picks]}))
    (half / "people.json").write_text(json.dumps({"rows": [crowd["rows"][k] for k in picks], "hidden": {}}))
    (half / "times.json").write_text(json.dumps({"fps": fps, "times": [round(start + n / fps - clock["window_start"], 5) for n in range(count)], "window_start": clock["window_start"]}))
    aside(target)
    half.rename(target)
    write(film, name, {"folder": str(target), "handles": handles, "span": [round(start, 4), round(start + seconds, 4)], "fps": fps, "shift": round(start - shot["span"][0], 4), "on": True})
    return target


def write(film, name, own):
    from aov.scene.film_edit import save
    data = json.loads(film["file"].read_text(encoding="utf-8"))
    shot = next(s for s in data.get("shots", ()) if s["name"] == name)
    shot["own"] = own
    save(film["file"], data)


def use(film, name, which):
    own = shot_of(film, name).get("own")
    if not own:
        raise SystemExit(f"{name} has no version of your own yet: take one first")
    write(film, name, {**own, "on": which == "own"})


def owned(shot, raw=None):
    """The raw shot of film_raw.py as somebody rendered it, or None when the app's version is used. A shot that was cut to other seconds since then
    has pictures only for the old ones."""
    own = shot.get("own")
    if not own or not own.get("on") or not (Path(own["folder"]) / "people.json").exists():
        return None
    a, b = shot["span"]
    before, after = a - own["span"][0], own["span"][1] - b
    if before < -.02 or after < -.02:
        return None
    return {**(raw or {}), "of": shot["name"], "folder": own["folder"], "fps": own["fps"], "span": own["span"], "handles": [max(0.0, round(before, 4)), max(0.0, round(after, 4))], "own": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("film", type=Path)
    parser.add_argument("what", choices=("unreal", "blender", "take", "use"))
    parser.add_argument("shot")
    parser.add_argument("rest", nargs="?")
    parser.add_argument("--no-open", action="store_true")
    parser.add_argument("--fresh", action="store_true")
    args = parser.parse_args()
    film = load(args.film)
    shot_of(film, args.shot)
    if args.what in ("unreal", "blender"):
        print({"unreal": unreal, "blender": blend}[args.what](film, args.shot, args.fresh, not args.no_open))
    elif args.what == "take":
        if not args.rest:
            parser.error("take needs a video or a folder")
        print(take(film, args.shot, args.rest))
    else:
        if args.rest not in ("own", "app"):
            parser.error("use own, or use app")
        use(film, args.shot, args.rest)


if __name__ == "__main__":
    sys.exit(main())

"""Export any moments of a match: GLB, the game's own effects, sound and a first camera plan for each.

    python -m aov.scene.export_match <match> --list                       who killed whom and when; exports nothing
    python -m aov.scene.export_match <match> --list --json                the same for a program: heroes, kills, fights (aov/replay/fights.py)
    python -m aov.scene.export_match <match> --fights 12 14               fights by their number in that list; without numbers all of them
    python -m aov.scene.export_match <match> --at 3:20-3:35 --at 500      stretches, or single moments
    python -m aov.scene.export_match <match> --deaths --before 7 --after 3        every death of a hero
    python -m aov.scene.export_match <match> --deaths Raz team1 --kills Murad       some heroes, or a whole team
    python -m aov.scene.export_match <match> --streaks 2                  fights in which one hero kills at least two
    python -m aov.scene.export_match <match> --full --part 60             the whole match in pieces of a minute
    python -m aov.scene.export_match <match> --full --one-file            ... as a single file (large)
    python -m aov.scene.export_match <match> --at 3:20-3:35 --format blend glb --audio wav --lod show

Choices add up. The first export of a match plays it with the game's own code, which takes a little longer than the
match itself; the record is kept, so later exports start at once. Each clip <name> gets
    <name>.blend     a Blender project that plays bodies, effects and sound (--format blend, the default)
    <name>.glb       bodies, map and cameras for any program; GLB cannot hold the effects (--format glb)
    <name>.vfx/      the effects' data and pictures: keep it beside the .blend
    <name>.flac      all sound in one file; other kinds or none with --audio
    <name>.plan.json camera and slow motion for blender/render_clip.py
and clips.json lists them all.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import math
from pathlib import Path
import os
import re
import shutil
import subprocess
import time

from aov import paths
from aov.scene.clip_rows import BODIES, outdated
from aov.replay import multi_kill
from aov.replay.fights import FORMAT, fights

FORMATS, SOUNDS = ("blend", "glb"), ("flac", "wav", "ogg", "m4a", "mp3", "none")
EYES_BEFORE = 2.5                         # seconds of a hero's own view before a kill


def seconds(text):
    """"3:20.5" or "200.5" -> seconds."""
    parts = text.strip().split(":")
    if len(parts) > 3 or not all(re.fullmatch(r"\d+(\.\d+)?", p) for p in parts):
        raise ValueError(f"not a time: {text!r} (use 200.5 or 3:20.5)")
    return sum(float(p) * 60 ** k for k, p in enumerate(reversed(parts)))


def clock(value):
    value = round(value, 1)
    return f"{int(value // 60)}:{value % 60:04.1f}"


def pick_heroes(words, roster):
    """Roster indices named by hero names, hero ids, team1 or team2; none named: all."""
    if not words:
        return set(range(len(roster)))
    found = set()
    for word in words:
        key = word.lower()
        hits = {i for i, p in enumerate(roster)
                if key in (p["hero_name"].lower(), str(p["heroId"]), f"team{p['bCamp']}")}
        if not hits:
            raise ValueError(f"nobody called {word!r}; playing: {', '.join(p['hero_name'] for p in roster)}")
        found |= hits
    return found


def streaks(kills, least):
    """[(times, killer, victims)] of runs of kills by one hero, counted as the game does (multi_kill)."""
    runs, last = [], {}
    for when, killer, victim in kills:
        if killer is None:
            continue
        run = last.get(killer)
        if run is None or not multi_kill.goes_on(len(run[0]), when - run[0][-1]):
            run = last[killer] = ([], killer, [])
            runs.append(run)
        run[0].append(when)
        run[2].append(victim)
    return [r for r in runs if len(r[0]) >= least]


def busiest(kills):
    """The hero with the most of these kills, or None."""
    killers = [k for _, k, _ in kills if k is not None]
    return max(killers, key=killers.count) if killers else None


def windows(args, kills, roster, length, found=()):
    """[dict(name, start, end, focus, moments)] in order; focus: roster index or None, moments: [(s, killer, victim)].
    found: what fights() says."""
    names = [p["hero_name"] for p in roster]
    out = []

    def add(name, start, end, focus, moments=()):
        start, end = max(0.0, start), min(length, end)
        if end - start < .2:
            raise ValueError(f"{name}: nothing of the match between {clock(start)} and {clock(end)} (it lasts {clock(length)})")
        out.append(dict(name=name, start=start, end=end, focus=focus, moments=list(moments)))
    inside = [k for k in kills if (args.since or 0) <= k[0] <= (args.until or math.inf)]
    for text in args.at or ():
        first, dash, last = text.partition("-")
        first = seconds(first)
        start, end = (first, seconds(last)) if dash else (first - args.before, first + args.after)
        within = [k for k in kills if start <= k[0] <= end]
        add("clip", start, end, busiest(within), within)
    if args.deaths is not None:
        who = pick_heroes(args.deaths, roster)
        for kill in inside:
            if kill[2] in who:
                by = "" if kill[1] is None else f"-by-{names[kill[1]]}"
                add(f"{names[kill[2]]}-dies{by}", kill[0] - args.before, kill[0] + args.after, kill[2], [kill])
    if args.kills is not None:
        who = pick_heroes(args.kills, roster)
        for kill in inside:
            if kill[1] in who and kill[1] is not None:
                add(f"{names[kill[1]]}-kills-{names[kill[2]]}", kill[0] - args.before, kill[0] + args.after, kill[1], [kill])
    if args.streaks:
        for times, killer, victims in streaks(inside, args.streaks):
            add(f"{names[killer]}-{len(times)}-kills", times[0] - args.before, times[-1] + args.after, killer,
                [(t, killer, v) for t, v in zip(times, victims)])
    if args.fights is not None:
        if wrong := [n for n in args.fights if not 1 <= n <= len(found)]:
            raise ValueError(f"no fight {wrong[0]}; there are 1 to {len(found)}")
        for n in args.fights or range(1, len(found) + 1):
            out.append(fight_window(found[n - 1], names))
    if args.merge:
        out = merge(out)
    if args.full:
        start, end = args.since or 0.0, min(args.until or length, length)
        step = end - start if args.one_file else args.part
        for k in range(math.ceil((end - start) / step - 1e-6)):
            a, b = start + k * step, min(end, start + (k + 1) * step)
            within = [q for q in kills if a <= q[0] <= b]
            add("full" if args.one_file else "part", a, b, busiest(within), within)
    if args.focus:
        focus, = pick_heroes([args.focus], roster) if not args.focus.lower().startswith("team") else (None,)
        for row in out:
            row["focus"] = focus
    return named(out)


def named(out):
    """In order, every name with its time in front and none twice."""
    out.sort(key=lambda r: (r["start"], r["name"]))
    for row in out:
        whole, rest = divmod(int(round(row["start"])), 60)
        row["name"] = f"{whole:02d}m{rest:02d}_{re.sub(r'[^A-Za-z0-9-]+', '', row['name'])}"
    seen = {}
    for row in out:
        seen[row["name"]] = seen.get(row["name"], 0) + 1
        if seen[row["name"]] > 1:
            row["name"] += f"-{seen[row['name']]}"
    return out


def fight_window(fight, names):
    """The clip of a fight."""
    kills, main = fight["kills"], fight["main"]
    alone = len(kills) == 1 and main is not None
    return dict(name=f"{names[main]}-kills-{names[kills[0]['who']]}" if alone else f"fight-{len(kills)}-kills" if kills else f"fight-{names[main]}", start=fight["start"], end=fight["end"], focus=main,
                moments=[(k["at"], k["by"], k["who"]) for k in kills])


def tell(match, roster, kills, length, found, rows, out):
    """What --list --json prints; heroes are numbers in "heroes", clip: the name its export has or would have."""
    known = json.loads((out / "clips.json").read_text(encoding="utf-8")) if (out / "clips.json").exists() else {}
    names, clips = [p["hero_name"] for p in roster], {}
    for n, fight in enumerate(found):
        clips.update({f"{r['start']} {r['end']}": r["name"] for r in named([fight_window(fight, names)])})
    return {"format": FORMAT, "match": str(match), "length": round(length, 2), "heroes": [{"name": p["hero_name"], "id": p["heroId"], "camp": p["bCamp"], "skin": p.get("skinId")} for p in roster],
            "kills": [{"at": round(t, 2), "by": k, "who": v} for t, k, v in kills],
            "fights": [{"number": n + 1, **f, "clip": (name := clips[f"{f['start']} {f['end']}"]), "ready": name in known} for n, f in enumerate(found)],
            "clips": [{"name": n, **{k: v.get(k) for k in ("start", "end")}} for n, v in known.items()], "folder": str(out),
            "chosen": [{"name": r["name"], "start": round(r["start"], 2), "end": round(r["end"], 2)} for r in rows]}


def heroes(match, run=True):
    """(track, roster with the heroes' names)"""
    from aov.scene.match_sound import open_match
    track, roster = open_match(match, run=run)
    catalog = json.loads(paths.SKIN_CATALOG.read_bytes())["heroes"]
    for p in roster:
        p["hero_name"] = catalog.get(str(p["heroId"]), {}).get("name") or f"Hero {p['heroId']}"
    return track, roster


def listing(match):
    """What --list --json prints, for other modules."""
    track, roster = heroes(match)
    return tell(match, roster, track.kills(), track.last * .066, fights(track, roster), (), paths.OUT / "montage" / str(match))


def merge(rows):
    """Windows that overlap become one."""
    out = []
    for row in sorted(rows, key=lambda r: r["start"]):
        if out and row["start"] <= out[-1]["end"]:
            last = out[-1]
            last["end"] = max(last["end"], row["end"])
            last["moments"] = sorted(set(last["moments"]) | set(row["moments"]), key=lambda k: k[0])
            last["name"] = f"fight-{len(last['moments'])}-kills" if len(last["moments"]) > 1 else last["name"]
        else:
            out.append(row)
    return out


def plan(row, roster, slow, fps, size, eyes=False):
    """A camera to start from: the game's own angle, close to killer and victim and slowed down around every kill.

    With eyes the followed hero's own view leads up to the kills (and deaths) they take part in, or fills a clip without any."""
    names = [p["hero_name"] for p in roster]
    lead = names[row["focus"] if row["focus"] is not None else 0]
    wide = lambda at: {"at": round(at, 2), "on": [lead], "yaw": 0, "pitch": 48, "distance": 17, "fov": 33}
    camera, speed, free = [wide(row["start"])], [[round(row["start"], 2), 1.0]], row["start"]
    view = lambda at, **more: {"at": round(at, 2), "eyes": lead, "fov": 75, **more}
    if eyes and not row["moments"]:
        camera, last = [view(row["start"])], view(row["end"])
    else:
        last = wide(row["end"])
    for k, (when, killer, victim) in enumerate(row["moments"]):
        if when - free < 1.2:                            # still busy with the one before
            continue
        both = [names[i] for i in dict.fromkeys((victim, killer)) if i is not None]
        turn = 25 if k % 2 == 0 else -25
        other = [names[i] for i in (killer, victim) if i is not None and names[i] != lead]
        if eyes and len(both) == 2 and len(other) == 1:
            start = max(when - EYES_BEFORE, free, row["start"])
            camera += [view(start, on=other, cut=True), view(when + .25, on=other), {**wide(when + .3), "on": both, "yaw": turn,
                       "pitch": 28, "distance": 9, "cut": True}, wide(when + 1.6)]
        else:
            camera += [wide(when - 1.1), {**wide(when - .35), "on": both, "yaw": turn, "pitch": 32, "distance": 10},
                       {**wide(when + .4), "on": both, "yaw": turn * 1.7, "pitch": 28, "distance": 9}, wide(when + 1.6)]
        speed += [[round(when - .7, 2), 1.0], [round(when - .3, 2), slow], [round(when + .25, 2), slow], [round(when + .7, 2), 1.0]]
        free = when + 1.6
    inside = lambda at: round(row["start"], 2) <= at <= round(row["end"], 2)
    camera = [c for c in camera if inside(c["at"])] + [last]
    return {"size": size, "fps": fps, "samples": 16, "clock": "match", "span": [round(row["start"], 2), round(row["end"], 2)],
            "speed": [s for s in speed if inside(s[0])], "camera": camera}


def blender():
    """The Blender program: AOV_BLENDER, else the one on the PATH."""
    found = os.environ.get("AOV_BLENDER") or shutil.which("blender")
    if not found:
        raise ValueError("--format blend needs Blender: put it on the PATH, name it in AOV_BLENDER, or use --format glb")
    return found


def make_blend(glb):
    """<name>.blend from the GLB and what lies beside it."""
    run = subprocess.run([blender(), "--background", "--factory-startup", "--python-exit-code", "1", "--python",
                          str(paths.REPO / "blender" / "make_blend.py"), "--", str(glb)], capture_output=True, text=True)
    output = glb.with_suffix(".blend")
    if run.returncode or not output.exists():
        raise RuntimeError("Blender: " + (run.stdout + run.stderr)[-600:])
    return output


def export(row, args, replay, plan_data):
    """Builds one clip; runs in a process of its own."""
    from aov.scene import build_montage
    began, output = time.time(), Path(args.out) / f"{row['name']}.glb"
    words = [str(replay), str(output), "--game-files-only", "--start", str(row["start"]), "--seconds", str(row["end"] - row["start"]),
             "--fps", str(args.fps), "--art-level", str(args.art_level), "--max-units", str(args.max_units), "--lod", args.lod, "--audio-format", args.audio if args.audio != "none" else "flac"]
    words += ["--focus-hero", str(row["focus_hero"])] if row["focus_hero"] else []
    words += [flag for flag, on in (("--clean", not args.markers), ("--no-vfx", not args.effects), ("--no-audio", args.audio == "none"),
                                    ("--no-units", not args.units), ("--stems", args.stems), ("--no-fetch", not args.fetch)) if on]
    built = build_montage.options().parse_args(words)
    from aov.scene.replay_montage import build_game_files
    payload, report = build_game_files(built)
    output.write_bytes(payload)
    output.with_suffix(".report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    camera = output.with_suffix(".plan.json")
    if not camera.exists():                              # it may have been edited by hand
        camera.write_text(json.dumps(plan_data, indent=1))
    effects, sizes = output.with_suffix(".vfx"), {"glb": round(len(payload) / 1e6, 1)}
    del payload
    if "blend" in args.format:
        sizes["blend"] = round(make_blend(output).stat().st_size / 1e6, 1)
    if "glb" not in args.format:
        output.unlink()
        del sizes["glb"]
    return {"seconds_to_build": round(time.time() - began, 1), "mb": sizes,
            "models": {a["hero_name"]: a.get("prefab") or a.get("reason") for a in report["actors"]},
            "bodies": BODIES,
            "bodiless": sorted(a["hero_name"] for a in report["actors"] if a.get("mode") == "marker"),
            "stand_ins": {a["hero_name"]: a["stand_in"] for a in report["actors"] if a.get("stand_in")},
            "effects_mb": round(sum(f.stat().st_size for f in effects.rglob("*") if f.is_file()) / 1e6, 1) if effects.exists() else 0,
            "audio": (report.get("audio") or {}).get("files") or (report.get("audio") or {}).get("error"),
            "effects": {k: v for k, v in (report.get("effects") or {}).items() if isinstance(v, int)}}


def options():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("match", help="match id; <match>.abc and .abch lie under the lab's input folder")
    what = parser.add_argument_group("what to export (choices add up)")
    what.add_argument("--at", action="append", metavar="TIME[-TIME]", help="3:20-3:35, 312-327, or one moment with --before/--after")
    what.add_argument("--deaths", nargs="*", metavar="HERO", help="every death, or those of these heroes / team1 / team2")
    what.add_argument("--kills", nargs="*", metavar="HERO", help="every kill, or those by these heroes / team1 / team2")
    what.add_argument("--streaks", type=int, metavar="N", help=f"N or more kills by one hero, each less than {multi_kill.SECONDS:g} s after the last ({multi_kill.SECONDS_FROM_FOUR:g} s from the fifth on), as the game counts")
    what.add_argument("--fights", nargs="*", type=int, metavar="N", help="every fight, or those with these numbers in --list")
    what.add_argument("--full", action="store_true", help="the whole match, or --from/--to of it")
    what.add_argument("--list", action="store_true", help="only print the kills and the chosen clips")
    what.add_argument("--json", action="store_true", help="--list: as JSON")
    how = parser.add_argument_group("length")
    how.add_argument("--before", type=float, default=7, help="seconds before a kill, death or single moment (7)")
    how.add_argument("--after", type=float, default=3, help="seconds after it (3)")
    how.add_argument("--from", dest="since", type=seconds, metavar="TIME", help="ignore what comes earlier")
    how.add_argument("--to", dest="until", type=seconds, metavar="TIME", help="ignore what comes later")
    how.add_argument("--merge", action="store_true", help="make one clip of those that overlap")
    how.add_argument("--part", type=float, default=60, help="--full: seconds per file (60)")
    how.add_argument("--one-file", action="store_true", help="--full: one GLB")
    look = parser.add_argument_group("contents")
    look.add_argument("--focus", metavar="HERO", help="hero followed and heard as the player (default: who kills or dies)")
    look.add_argument("--fps", type=float, default=60, help="samples a second of the motion (60; 30 makes smaller files)")
    look.add_argument("--art-level", type=int, default=2, choices=range(6), help="map quality (2); 0 leaves the map art out")
    look.add_argument("--max-units", type=int, default=120, help="most minions and monsters per file (120)")
    look.add_argument("--no-units", dest="units", action="store_false")
    look.add_argument("--no-effects", dest="effects", action="store_false")
    look.add_argument("--lod", default="show", choices=("show", "1", "2", "3"),
                      help="hero models: show = hero screen, the finest (default), 1 = best of a match ... 3 = coarsest; "
                           "a hero without that model here gets the next best one")
    look.add_argument("--stems", action="store_true", help="also the followed hero, the others, voices and announcer as files")
    look.add_argument("--markers", action="store_true", help="add our own team disks and HP bars")
    look.add_argument("--eyes", action="store_true", help="camera plan: through the followed hero's eyes before each kill")
    look.add_argument("--slow", type=float, default=.3, help="speed around a kill in the camera plan (0.3; 1 = none)")
    look.add_argument("--size", default="1920x1080", help="picture size in the camera plan")
    run = parser.add_argument_group("running")
    files = parser.add_argument_group("files")
    files.add_argument("--format", nargs="+", default=["blend"], choices=FORMATS,
                       help="blend: opens with effects and sound (default); glb: for other programs, no effects inside")
    files.add_argument("--audio", default="flac", choices=SOUNDS, help="kind of sound file (flac), or none")
    run.add_argument("--out", type=Path, help="folder (default: <lab>/out/montage/<match>)")
    run.add_argument("--jobs", type=int, default=3, help="clips built at a time (3)")
    run.add_argument("--overwrite", action="store_true", help="build clips again that are already there")
    run.add_argument("--fetch", action="store_true", help="copy missing game files from the phone's game folder")
    return parser


def main():
    parser = options()
    args = parser.parse_args()
    if not (args.at or args.deaths is not None or args.kills is not None or args.streaks or args.fights is not None or args.full or args.list):
        parser.error("choose something: --at, --deaths, --kills, --streaks, --fights, --full or --list")
    if min(args.before, args.after) < 0 or args.fps <= 0 or args.part <= 0 or not 0 < args.slow <= 1:
        parser.error("--before and --after cannot be negative, --fps and --part must be positive, --slow between 0 and 1")
    try:
        "blend" in args.format and not args.list and blender()
    except ValueError as exc:
        parser.error(str(exc))
    began = time.time()
    try:
        size = [int(v) for v in args.size.lower().split("x")]
        track, roster = heroes(args.match)
        kills, length = track.kills(), track.last * .066
        found = fights(track, roster)
        rows = windows(args, kills, roster, length, found)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")
    args.out = args.out or paths.OUT / "montage" / args.match
    if args.list and args.json:
        return print(json.dumps(tell(args.match, roster, kills, length, found, rows, args.out), ensure_ascii=False))
    print(f"match {args.match}, {clock(length)}, ready after {time.time() - began:.0f} s")
    if args.list:
        for when, killer, victim in kills:
            name = lambda i: f"{roster[i]['hero_name']} (team {roster[i]['bCamp']})" if i is not None else "no hero"
            print(f"  {clock(when):>7}  {name(killer)} > {name(victim)}")
        print("fights:")
        for n, f in enumerate(found, 1):
            who = roster[f["main"]]["hero_name"] if f["main"] is not None else "no hero"
            print(f"  {n:3d}  {clock(f['start']):>7} - {clock(f['end']):>7}  {f['kind']:5s} {who}, {f['people'][0]}v{f['people'][1]}, {f['score'][0]}:{f['score'][1]}" + (f", {f['multi']['count']} in a row" if f["multi"] else ""))
    for row in rows:
        row["focus_hero"] = roster[row["focus"]]["heroId"] if row["focus"] is not None else None
        print(f"{row['name']}: {clock(row['start'])} - {clock(row['end'])}")
    if args.list or not rows:
        return
    args.out.mkdir(parents=True, exist_ok=True)
    index = args.out / "clips.json"
    known = json.loads(index.read_text(encoding="utf-8")) if index.exists() else {}
    todo = [r for r in rows if args.overwrite or outdated(known.get(r["name"], {})) or not all((args.out / f"{r['name']}.{kind}").exists() for kind in args.format)]
    for name in {r["name"] for r in rows} - {r["name"] for r in todo}:
        print(f"{name}: already there")
    failed, models = 0, {}
    with ProcessPoolExecutor(max(1, min(args.jobs, len(todo) or 1))) as pool:
        jobs = {pool.submit(export, r, args, paths.replay(args.match), plan(r, roster, args.slow, args.fps, size, args.eyes)): r for r in todo}
        for job in as_completed(jobs):
            row = jobs[job]
            try:
                result = job.result()
            except Exception as exc:                     # one bad clip must not stop the others
                failed += 1
                print(f"{row['name']}: FAILED, {type(exc).__name__}: {exc}", flush=True)
                continue
            known[row["name"]] = {"start": round(row["start"], 3), "end": round(row["end"], 3), "focus_hero": row["focus_hero"],
                                  "kills": [[round(t, 2), k is not None and roster[k]["hero_name"] or None, roster[v]["hero_name"]]
                                            for t, k, v in row["moments"]], **result}
            index.write_text(json.dumps(dict(sorted(known.items())), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            print(f"{row['name']}: {result['seconds_to_build']} s, {', '.join(f'{k} {v} MB' for k, v in result['mb'].items())}, effects {result['effects_mb']} MB", flush=True)
            models.update(result["models"])
            for hero in result["bodiless"]:
                print(f"NO BODY: {hero}: {result['models'][hero]}", flush=True)
            for hero, reason in result["stand_ins"].items():
                print(f"first look worn: {hero}: {reason}", flush=True)
    if models:
        print("models: " + ", ".join(f"{hero} {prefab}" for hero, prefab in sorted(models.items())))
    print(f"{len(todo) - failed} of {len(todo)} clips in {time.time() - began:.0f} s -> {args.out}")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

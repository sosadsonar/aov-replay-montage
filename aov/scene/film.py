"""Cut a film from exported clips: shots with their own cameras, motion blur, grade, hits, a dying hero's closing eyes.

    python -m aov.scene.film film.json draft            small and quick, one contact sheet per shot
    python -m aov.scene.film film.json render           all pictures (several Blenders at a time); goes on where it stopped
    python -m aov.scene.film film.json finish out.mp4   grade (all shots, or those named), cut, titles and sound
    python -m aov.scene.film film.json status [--json]  which shots have a draft and raw pictures, and which were changed since
    python -m aov.scene.film film.json raw folder       pictures without any effect for an editor, see film_raw.py
    python -m aov.scene.film film.json pictures [shots] the same pictures without the folder: rendered, not yet written for an editor
    python -m aov.scene.film film.json cut out.mp4      the last step alone, from graded pictures

A film with a story is written as scenes with a purpose, lengths in beats and ready-made cameras: see film_script.py.
film.json: "folder" with the clips (.glb and .vfx), "size", "fps", "samples", "subframes", "shutter", "look", and "shots":
    {"name": "duel", "clip": "03m20_clip", "span": [from, to], "speed": [[at, speed], ...], "camera": [rows of render_clip.py],
     "hits": [[at, hero]], "dying": [from, to], "title": "text", "keep": [first, last picture]} match seconds everywhere
"path": "smooth" in a shot lets the camera run through all its rows without halting at each.
"bars": health bars (health_bars.py), "fog" (film_fog.py) and "sight": who may be seen (film_sight.py); all three are off unless named.
A shot may also have "beats" (its length, at the film's "bpm"), "painting" (film_paint.py instead of, or around, the match),
"in" and "out" ("light", "whip", "fade": how it opens and closes), "colour" [from, to] (0 grey .. 1), "caption", "tally" [out, all].
"engine": "unreal" renders in Unreal Engine 5 instead of Blender (film_unreal.py), with real light, shadows and fog.
"flash" and "dust" name flipbooks of 4 x 4 pictures on black, drawn where a hit lands. Pictures go to <film>.pictures/<shot>/.
"""
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

from aov import paths
from aov.core import machine
from aov.scene.export_match import blender

WORKERS = 4                               # Blenders at a time
MEMORY = 3.5                              # GB one of them may need


def workers(most):
    """No more Blenders than fit into the memory that is free now."""
    free = machine.free_memory()
    return most if free is None else max(1, min(most, int(free / MEMORY)))


def load(path):
    from aov.scene.film_script import expand
    film = expand(json.loads(Path(path).read_text(encoding="utf-8")))
    film.setdefault("fps", 30)
    film.setdefault("size", [1920, 1080])
    film["file"] = Path(path).resolve()
    film["root"] = Path(path).resolve().with_suffix(".pictures")
    return film


def pictures(film, shot):
    """How many pictures a shot with "beats" gets: cuts fall on the beat nearest to a picture, without adding up errors."""
    if not shot.get("beats"):
        return None
    names = [s["name"] for s in film["shots"]]
    first = sum(s.get("beats", 0) for s in film["shots"][:names.index(shot["name"])])
    at = lambda beat: round(beat * 60 / film["bpm"] * film["fps"])
    return at(first + shot["beats"]) - at(first)


def painted(shot):
    """A shot that needs no Blender."""
    return "clip" not in shot


def plan(film, shot, draft):
    out = {"clock": "match", "span": shot["span"], "speed": shot.get("speed", []), "camera": shot["camera"], "reach": shot.get("reach", film.get("reach", 40)),
           "look": {**film.get("look", {}), **shot.get("look", {})}, "size": film["size"], "fps": shot.get("fps", film["fps"]), "samples": shot.get("samples", film.get("samples", 5)),
           "subframes": film.get("subframes", 4), "shutter": film.get("shutter", .5)}
    if (light := shot.get("effect_light", film.get("effect_light"))) is not None:        # only when it is set: the plan is part of the stamp of what Unreal has rendered
        out["effect_light"] = light
    if shot.get("beats"):
        out["pictures"] = pictures(film, shot)
    out.update({k: shot[k] for k in ("alone", "path") if shot.get(k)})
    if draft:
        out.update(size=[v // 3 for v in film["size"]], fps=6, samples=3, subframes=1)
        if out.get("pictures"):
            out["pictures"] = max(2, round(out["pictures"] * 6 / film["fps"]))
    return out


def run(film, shot, folder, part, draft):
    folder.mkdir(parents=True, exist_ok=True)
    order = folder.with_suffix(".plan.json")
    order.write_text(json.dumps(plan(film, shot, draft)))
    words = [blender(), "--background", "--factory-startup", "--python-exit-code", "1", "--python", str(paths.REPO / "blender/render_clip.py"),
             "--", str(Path(film["folder"]).expanduser() / f"{shot['clip']}.glb"), str(order), str(folder), "--part", part]
    log = folder.parent / f"{folder.name}.{part.replace('/', 'of')}.log"
    with log.open("w") as text:
        code = subprocess.run(words, stdout=text, stderr=subprocess.STDOUT).returncode
    return "" if code == 0 else f"{shot['name']} {part}: failed, see {log}"


def contact(folder, target):
    """One picture with the pictures of a draft side by side. They are handed over one after the other: ffmpeg knows no "*.png" on Windows."""
    files = sorted(folder.glob("*.png"))
    if files:
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "image2pipe", "-c:v", "png", "-i", "-", "-vf", "scale=640:-2,tile=3x5", "-frames:v", "1", str(target)],
                       input=b"".join(f.read_bytes() for f in files))


def render(film, only, draft):
    if film.get("engine") == "unreal":
        from aov.scene.film_unreal import render as elsewhere
        return elsewhere(film, only, draft)
    base = film["root"].with_suffix(".draft") if draft else film["root"]
    jobs = [(film, s, base / s["name"], f"{k}/{n}", draft) for s in film["shots"] if (not only or s["name"] in only) and not painted(s)
            for n in [1 if draft else max(1, round(pictures(film, s) / 40 if s.get("beats") else (s["span"][1] - s["span"][0]) / .8))] for k in range(n)]
    with ThreadPoolExecutor(workers(6 if draft else WORKERS)) as pool:
        for problem in pool.map(lambda job: run(*job), jobs):
            if problem:
                print(problem, flush=True)
    if draft:
        for shot in film["shots"]:
            if (not only or shot["name"] in only) and not painted(shot):
                contact(base / shot["name"], base / f"{shot['name']}.jpg")


# --- finishing
def ease(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def grade(p, warm=.0):
    """Gamma numbers in, gamma numbers out: teal in the shade, amber in the light, a soft shoulder."""
    light = (p @ np.array([.114, .587, .299], np.float32))[..., None]
    p = light + (p - light) * 1.1
    p = np.where(p < .5, .5 * np.power(np.maximum(p, 0) * 2, 1.16), p)
    dark = np.square(1 - np.clip(light, 0, 1))
    p = p + dark * np.array([.020, .008, -.012], np.float32) + (1 - dark) * light * np.array([-.045, .004, .05 + warm], np.float32)
    return np.where(p > .82, .82 + .18 * np.tanh((p - .82) / .18), p)


def glow(p):
    import cv2
    h, w = p.shape[:2]
    small = cv2.resize(np.maximum(p - .74, 0) * 1.25, (w // 4, h // 4), interpolation=cv2.INTER_AREA)
    halo = sum(cv2.GaussianBlur(small, (0, 0), s) * k for s, k in ((3, .42), (10, .30), (28, .22)))
    streak = cv2.GaussianBlur(np.maximum(small - .28, 0), (0, 0), sigmaX=46, sigmaY=.8) * np.array([1.0, .62, .38], np.float32)
    return cv2.resize(halo + streak * .8, (w, h), interpolation=cv2.INTER_LINEAR)


def cell(sheet, k):
    """Picture k (0..15) of a 4 x 4 flipbook, blended between neighbours."""
    side = sheet.shape[0] // 4
    at = lambda n: sheet[(n // 4) * side:(n // 4 + 1) * side, (n % 4) * side:(n % 4 + 1) * side]
    low = int(np.clip(np.floor(k), 0, 13))
    share = float(np.clip(k - low, 0, 1))
    out = at(low) * (1 - share) + at(low + 1) * share
    edge = np.minimum(np.linspace(0, 12, side), np.linspace(12, 0, side)).clip(0, 1)
    return np.maximum(out - .03, 0) * edge[:, None, None] * edge[None, :, None]


def stamp(p, picture, x, y, size, strength, tint=(1, 1, 1)):
    """Adds a picture centred at x, y (pixels)."""
    import cv2
    size = int(size)
    if size < 4:
        return
    picture = cv2.resize(picture, (size, size), interpolation=cv2.INTER_LINEAR)
    a, b = int(x - size / 2), int(y - size / 2)
    h, w = p.shape[:2]
    x0, y0, x1, y1 = max(a, 0), max(b, 0), min(a + size, w), min(b + size, h)
    if x0 < x1 and y0 < y1:
        piece = picture[y0 - b:y1 - b, x0 - a:x1 - a] * strength * np.array(tint, np.float32)
        p[y0:y1, x0:x1] = 1 - (1 - np.minimum(p[y0:y1, x0:x1], 1)) * (1 - np.clip(piece, 0, 1))


def lids(p, shut, blur):
    """Eyes that close: soft dark lids from above and below, the rest greyer and out of focus."""
    import cv2
    h, w = p.shape[:2]
    if blur > .3:
        p = cv2.GaussianBlur(p, (0, 0), blur)
    x, y = np.linspace(-1, 1, w, dtype=np.float32)[None], np.linspace(-1, 1, h, dtype=np.float32)[:, None]
    gap = (1 - shut) * 1.75 * np.sqrt(np.maximum(1 - (x * .72) ** 2, 0.05)) - .12
    return p * (1 / (1 + np.exp(np.clip((np.abs(y) - gap) * 9, -40, 40))))[..., None]


def closing(x):
    """How far the lids are shut while somebody dies (x 0..1): two weak blinks, then for good."""
    return float(max(.75 * np.exp(-((x - .30) / .055) ** 2), .92 * np.exp(-((x - .56) / .06) ** 2), ease((x - .70) / .26), .30 * ease(x / .6)))


def opening(p, kind, age):
    """How a shot begins (age 0..1 of the change); played backwards it is how one ends."""
    import cv2
    h, w = p.shape[:2]
    if kind == "light":                                  # out of, or into, the light
        x, y = np.linspace(-1, 1, w, dtype=np.float32)[None], np.linspace(-1, 1, h, dtype=np.float32)[:, None] * h / w
        near = np.exp(-(x * x + y * y) / (.05 + 1.6 * (1 - age) ** 2))[..., None]
        cover = np.clip(near * 1.5 * (1 - ease(age)) + max(1 - age * 1.8, 0) ** 2, 0, 1)
        return p * (1 - cover) + np.array([1.0, .965, .88], np.float32) * cover
    if kind == "whip":
        wide = int(w * .16 * (1 - age) ** 2) * 2 + 1
        return cv2.blur(p, (wide, 1)) if wide > 3 else p
    return p * ease(age)


def dots(p, out, of, age):
    """One small light per opponent, low on the right; the one of this shot goes out."""
    import cv2
    h, w = p.shape[:2]
    layer = np.zeros_like(p)
    for k in range(of):
        x, y = w * .945 - (of - 1 - k) * w * .021, h * .905
        on = 1.0 if k >= out else float(np.exp(-max(age, 0) * 5)) if k == out - 1 else 0.0
        burst = float(np.exp(-abs(age) * 7)) if k == out - 1 and age >= 0 else 0.0
        cv2.circle(layer, (int(x * 8), int(y * 8)), int(w * .0036 * 8), (.62, .72, .80), 1, cv2.LINE_AA, 3)
        if on > .02:
            cv2.circle(layer, (int(x * 8), int(y * 8)), int(w * (.0030 + .006 * burst) * 8), [.35 * on, .45 * on, 1.0 * on], -1, cv2.LINE_AA, 3)
    layer += cv2.GaussianBlur(layer, (0, 0), w * .004) * 1.1
    return 1 - (1 - np.clip(p, 0, 1)) * (1 - np.clip(layer, 0, 1))


def sheet(film, key):
    import cv2
    if not film.get(key):
        return None
    return cv2.imread(str(Path(film[key]).expanduser())).astype(np.float32) / 255


def clock(film, shot):
    """times.json of a shot: the match second of every picture that is kept."""
    if painted(shot) and "painting" in shot:
        count = pictures(film, shot)
        return {"fps": film["fps"], "times": [k / film["fps"] for k in range(count)], "window_start": 0}
    out = json.loads((film["root"] / shot["name"] / "times.json").read_text())
    out["times"] = out["times"][slice(*shot.get("keep", [None]))]
    return out


def struck(n, hits, fps):
    """0..1: how hard the lens is struck in picture n; hits: picture numbers."""
    return max([float(np.exp(-(n - first) / fps * 9)) for first in hits if 0 <= (n - first) / fps < .5], default=0.0)


def finish_shot(args):
    """Grades every picture of a shot into <root>/<name>.graded/."""
    import cv2
    cv2.setNumThreads(1)
    film, shot, part, of = args
    folder, out = film["root"] / shot["name"], film["root"] / f"{shot['name']}.graded"
    out.mkdir(exist_ok=True)
    whole = clock(film, {k: v for k, v in shot.items() if k != "keep"})          # all of them: what is kept may change without a new grade
    times = np.array(whole["times"]) + whole["window_start"]
    seen = {}
    for file in folder.glob("seen-*.json"):
        seen.update(json.loads(file.read_text()))
    flash, dust, fps = sheet(film, "flash"), sheet(film, "dust"), film["fps"]
    hits = [(int(np.argmin(np.abs(times - at))), hero) for at, hero in shot.get("hits", ())]
    solid = film.get("engine") == "unreal"               # Unreal has already added samples, blur, glow and a film curve
    share_grade, share_glow = film.get("grade", .3 if solid else 1), film.get("glow", .25 if solid else 1)
    place = None
    if shot.get("painting"):
        from aov.scene.film_paint import Place, paint
        place = Place(shot["painting"], film["size"], film.get("art", "."))
    for n in range(part, len(times), of):
        parts = [] if painted(shot) else [cv2.imread(str(folder / f"{n:05d}.png"))] if solid else [cv2.imread(str(folder / f"{n:05d}_{k}.{'png' if shot.get('alone') else 'jpg'}"), cv2.IMREAD_UNCHANGED)
                                          for k in range(film.get("subframes", 4))]
        parts = [v.astype(np.float32) / 255 for v in parts]
        for v in parts if shot.get("alone") and not solid else ():
            v[..., :3] *= v[..., 3:]
        p = np.mean(parts, 0) if parts else None
        if place:
            p = paint(place, n / max(len(times) - 1, 1), len(times) / film["fps"], p).astype(np.float32)
        h, w = p.shape[:2]
        kick, p = struck(n, [first for first, _ in hits], fps), p.astype(np.float32)
        for first, hero in hits:
            age = (n - first) / fps                      # seconds of the film, not of the match
            if 0 <= age < 1.1 and str(n) in seen and hero in seen[str(n)]:
                x, y, unit = seen[str(n)][hero]
                tall = 2.6 * unit * w                    # a hero, in pixels
                if dust is not None:
                    # the ground's own colour, soft, at the feet: a photo's grey smoke does not belong in this world
                    feet = min(int(y * h + tall * .5), h - 1)
                    ground = p[max(feet - 12, 0):feet + 12, max(int(x * w - tall), 0):max(int(x * w + tall), 1)].reshape(-1, 3)
                    tint = np.median(ground, 0) if len(ground) else np.full(3, .4)
                    tint = .45 + .55 * tint / max(float(tint.max()), .05)
                    size = tall * (1.7 + .7 * age)
                    cloud = cv2.GaussianBlur(cell(dust, age / 1.1 * 13), (0, 0), 7)
                    stamp(p, cloud, x * w, y * h + tall * .5 - size * .12, size, .34, tint)
                if flash is not None and age < .44:
                    near = p[max(int(y * h - tall / 2), 0):max(int(y * h + tall / 2), 1), max(int(x * w - tall / 2), 0):max(int(x * w + tall / 2), 1)]
                    lit = float(near.mean()) if near.size else 0.0       # the game's own blast is often there already
                    stamp(p, cell(flash, age / .62 * 13), x * w, y * h, tall * 1.7, float(np.clip(1.25 - 1.3 * lit, .35, 1) * (1 - ease((age - .28) / .16))))
        p = p + glow(p) * (.45 if place else share_glow)
        p = p + (grade(p) - p) * share_grade
        if shot.get("colour"):
            a, b = shot["colour"]
            share = a + (b - a) * float(ease(n / max(len(times) - 1, 1)))
            grey = (p @ np.array([.114, .587, .299], np.float32))[..., None] * np.array([1.05, 1.0, .93], np.float32)
            p = grey + (p - grey) * share
        if kick > .02:                                   # the lens is struck: a push in, split colours, a bright frame
            zoom, spread = 1 + .055 * kick, .010 * kick
            layers = []
            for c, more in enumerate((spread, 0, -spread)):
                m = np.array([[zoom + more, 0, w / 2 * (1 - zoom - more)], [0, zoom + more, h / 2 * (1 - zoom - more)]], np.float32)
                layers.append(cv2.warpAffine(p[..., c], m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT))
            p = np.stack(layers, -1) * (1 + .5 * kick ** 2)
        if shot.get("dying"):
            a, b = shot["dying"]
            x = float(np.clip((times[n] - a) / (b - a), 0, 1))
            grey = (p @ np.array([.114, .587, .299], np.float32))[..., None]
            p = (p + (grey * np.array([1.06, 1.0, .92], np.float32) - p) * .85 * ease(x * 1.6)) * (1 - .35 * ease(x))
            p = lids(p, closing(x), 5.0 * ease(x * 1.2))
        if shot.get("tally"):
            p = dots(p, *shot["tally"], (n - hits[0][0]) / fps if hits else n / fps)
        change = film.get("change", .27) * fps
        if shot.get("in") and n < change:
            p = opening(p, shot["in"], n / change)
        if shot.get("out") and len(times) - 1 - n < change:
            p = opening(p, shot["out"], (len(times) - 1 - n) / change)
        x, y = np.linspace(-1, 1, w, dtype=np.float32)[None, :, None], np.linspace(-1, 1, h, dtype=np.float32)[:, None, None]
        p = p * (1 - .30 * np.clip(x * x * .8 + y * y * .45 - .15, 0, 1))
        noise = cv2.GaussianBlur(np.random.default_rng(n).standard_normal((h, w), dtype=np.float32), (0, 0), .7)[..., None]
        p = p + noise * .020 * (1 - np.abs(np.clip(p, 0, 1) * 2 - 1) * .6)
        cv2.imwrite(str(out / f"{n:05d}.png"), (np.clip(p, 0, 1) * 65535 + .5).astype(np.uint16), [cv2.IMWRITE_PNG_COMPRESSION, 1])
    return len(times)


def status(film):
    """[{name, state, done, count, draft, seconds}] of the raw way. state: none, part (goes on where it stopped), old (the shot was changed since),
    final, own (somebody rendered it by hand, film_hand.py); no scene: its 3D clip is not exported; video: nothing to render."""
    from aov.scene.film_hand import owned
    from aov.scene.film_raw import raw_film
    from aov.scene.film_script import moments
    from aov.scene.film_unreal import as_wished, stamp_of
    many = lambda folder: sum(1 for f in folder.glob("*.png") if "WorldDepth" not in f.name) if folder.exists() else 0
    whole = raw_film(film) if any(not painted(s) for s in film["shots"]) else {"shots": []}
    raw, rows = {s["of"]: s for s in whole["shots"]}, []
    for shot in film["shots"]:
        row = {"name": shot["name"], "seconds": round(shot["span"][1] - shot["span"][0], 3) if "span" in shot else None}
        if painted(shot):
            rows.append({**row, "state": "video" if "video" in shot else "painting"})
            continue
        one = raw[shot["name"]]
        baked = film["root"].with_suffix(".bake") / one["name"] / "shot.json"        # says it exactly; without it a picture more or less
        count, done = json.loads(baked.read_text())["count"] if baked.exists() else len(moments(one["span"], [], one["fps"])), many(film["root"] / one["name"])
        state = "none" if not done else "part" if done < count else "final" if as_wished(whole, one) else "old"
        if mine := owned(shot):
            rows.append({**row, "state": "own", "done": many(Path(mine["folder"])), "count": many(Path(mine["folder"])), "fps": mine["fps"], "draft": 0})
            continue
        rows.append({**row, "state": "no scene" if not stamp_of(whole, one) else state, "done": done, "count": count, "fps": one["fps"], "draft": many(film["root"].with_suffix(".draft") / shot["name"])})
    return rows


def main():
    film, what, rest = load(sys.argv[1]), sys.argv[2], sys.argv[3:]
    if what == "status":
        rows = status(film)
        if "--json" in rest:
            return print(json.dumps(rows, ensure_ascii=False))
        for r in rows:
            print(f"{r['name']:16s} {r['state']:9s}" + (f" {r['done']}/{r['count']} pictures, draft {r['draft']}" if "count" in r else ""))
        return
    if what == "fps":
        from aov.scene.film_edit import save
        from aov.scene.film_raw import choose, rate
        plain = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
        try:
            choose(plain, None if rest[0] == "auto" else int(rest[0]), rest[1:])
        except (IndexError, ValueError) as problem:
            raise SystemExit(f"fps <10 to 240> or fps auto, then the shots: {problem}")
        save(sys.argv[1], plain)
        return print("\n".join(f"{s['name']:16s} {rate(plain, s)}" for s in plain["shots"] if "clip" in s))
    if what in ("draft", "render"):
        return render(film, rest, what == "draft")
    if what == "raw":
        from aov.scene.film_raw import main as raw
        return raw(film, Path(rest[0]).expanduser(), rest[1:])
    if what == "pictures":
        from aov.scene.film_raw import main as raw
        return raw(film, None, rest)
    if what == "finish":
        jobs = 10
        with ProcessPoolExecutor(jobs) as pool:
            list(pool.map(finish_shot, [(film, s, k, jobs) for s in film["shots"] if not rest[1:] or s["name"] in rest[1:] for k in range(jobs)]))
    from aov.scene.film_sound import assemble            # .mp4 to share, .mov (ProRes) to keep; "cut film.mov" makes the other one
    assemble(film, Path(rest[0]).expanduser())


if __name__ == "__main__":
    main()

"""The last step of film.py: shots one after the other, titles, the game's sound and the film's own.

The game's sound follows every shot's slow motion (match_sound.py). A low drone, hits on kills and a heart that stops are
made here from sines and noise: no recording of anybody is used.
"""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess

import numpy as np

from aov.core import machine
from aov.scene.match_sound import RATE, master, open_match, render, save

FRAME = 1920, 1080                                       # at least; a larger or an upright film keeps its own size
MASTER = ["-c:v", "prores_ks", "-profile:v", "3", "-pix_fmt", "yuv422p10le", "-vendor", "apl0", "-c:a", "pcm_s24le"]      # .mov: to keep and to edit
SHARE = ["-c:v", "libx264", "-preset", "slow", "-crf", "16", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "320k"]        # .mp4: plays everywhere


def seconds(n):
    return np.arange(int(n * RATE), dtype=np.float32) / RATE


def noise(n, seed):
    return np.random.default_rng(seed).standard_normal(int(n * RATE)).astype(np.float32)


def low(x, hertz):
    """One-pole low pass, twice; hertz may change along the way."""
    from scipy.signal import butter, sosfilt
    return sosfilt(butter(2, hertz, fs=RATE, output="sos"), x, axis=0).astype(np.float32)


def boom(size=1.0):
    t = seconds(2.6)
    drop = np.sin(2 * np.pi * np.cumsum(38 + 74 * np.exp(-t * 16)) / RATE) * np.exp(-t * 2.4)
    crack = low(noise(2.6, 1), 2600) * np.exp(-t * 26) * .9
    tail = low(noise(2.6, 2), 420) * np.exp(-t * 3.2) * .55
    return (drop + crack + tail) * size


def rise(length):
    t = seconds(length)
    return (noise(length, 3) - low(noise(length, 3), 900)) * (t / length) ** 3 * .16


def heart():
    t = seconds(.5)
    beat = lambda at, k: k * np.sin(2 * np.pi * 47 * np.maximum(t - at, 0)) * np.exp(-np.maximum(t - at, 0) * 17) * (t >= at)
    return beat(0, 1.0) + beat(.19, .7)


def drone(length, swell):
    """swell: loudness per second of the film."""
    t = seconds(length)
    out = np.zeros((len(t), 2), np.float32)
    for k, (tone, level) in enumerate(((36.71, .5), (55.0, .30), (73.42, .28), (87.31, .14), (110.0, .12), (174.61, .04))):
        for side in (0, 1):
            wander = 1 + .0016 * np.sin(2 * np.pi * (.07 + .013 * k) * t + k + side * 1.4)
            out[:, side] += level * np.sin(2 * np.pi * tone * t * wander + side) * (.75 + .25 * np.sin(2 * np.pi * (.05 + .017 * k) * t + 2 * side))
    air = low(noise(length, 7), 300) * .5
    return (out + air[:, None]) * np.interp(t, np.arange(len(swell)), swell)[:, None]


def limit(audio, ceiling=.82, loud=-17.5):
    """Brings a mix to a loudness and turns peaks down before they come, instead of cutting them off."""
    from scipy.ndimage import maximum_filter1d, uniform_filter1d
    audio = audio * min(6.0, 10 ** (loud / 20) / (float(np.sqrt(np.mean(audio ** 2))) or 1.0))
    peak = np.abs(audio).max(1)
    wide = int(.012 * RATE)
    gain = np.minimum(ceiling / np.maximum(maximum_filter1d(peak, 2 * wide + 1), 1e-6), 1)
    gain = np.minimum(uniform_filter1d(gain, wide), gain)          # soft going down, never above what the peak allows
    return (audio * uniform_filter1d(gain, wide)[:, None]).clip(-ceiling, ceiling).astype(np.float32)


def shimmer(length):
    """The travelling light: a high band of noise that breathes."""
    from scipy.signal import butter, sosfilt
    t = seconds(length)
    band = sosfilt(butter(2, (3200, 7200), "band", fs=RATE, output="sos"), noise(length, 11)).astype(np.float32)
    return band * (.6 + .4 * np.sin(2 * np.pi * 1.5 * t)) * np.sin(np.pi * t / length) ** .7


def put(track, sound, at, gain=1.0):
    first = max(int(at * RATE), 0)
    sound = sound if sound.ndim == 2 else np.stack([sound, sound], 1)
    piece = sound[:max(len(track) - first, 0)]
    track[first:first + len(piece)] += piece * gain


def sound(film, output):
    track, roster = open_match(film["match"])
    names = {p["heroId"]: k for k, p in enumerate(roster)}
    from aov import paths
    catalog = json.loads(paths.SKIN_CATALOG.read_bytes())["heroes"]
    column = {catalog[str(h)]["name"]: k for h, k in names.items()}
    from aov.scene.film import clock as kept
    clocks = [kept(film, s) for s in film["shots"]]
    lengths = [len(c["times"]) / film["fps"] for c in clocks]
    total = sum(lengths)
    game, own = np.zeros((int((total + .5) * RATE), 2), np.float32), np.zeros((int((total + .5) * RATE), 2), np.float32)
    at, swell = 0.0, np.interp(np.arange(int(total) + 2), [0, 2, total * .45, total * .6, total - 2, total], [.0, .5, .6, .9, .9, .2])
    for shot, clock, length in zip(film["shots"], clocks, lengths):
        if shot.get("painting") or shot.get("spark"):
            put(own, shimmer(length), at, .05)
        if shot.get("in") in ("light", "whip") and at:
            put(own, rise(.4)[::-1] if shot["in"] == "whip" else rise(.5), at - (.05 if shot["in"] == "whip" else .5), 1.2)
        if "clip" not in shot or shot.get("alone") or shot.get("bodies") is False:      # no match to see, none to hear
            at += length
            continue
        a, b = shot["span"]
        file = film["root"] / f"{shot['name']}.flac"
        ear = shot.get("ear") or next((r["eyes"] for r in shot["camera"] if r.get("eyes")), None) \
            or next(n for r in shot["camera"] for n in r["on"] if isinstance(n, str))
        render(track, roster, column[ear], a, b - a, file, stems=False, times=clock)
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(file), "-f", "f32le", "-ac", "2", "-ar", str(RATE), "-"], capture_output=True, check=True).stdout
        piece = np.frombuffer(raw, np.float32).reshape(-1, 2)[:int(length * RATE)].copy()
        times = np.array(clock["times"]) + clock["window_start"]
        film_time = lambda moment: float(np.interp(moment, times, np.arange(len(times)) / film["fps"]))
        if shot.get("dying"):                            # the world goes dull, the heart slows and stops
            first = int(film_time(shot["dying"][0]) * RATE)
            share = np.clip((np.arange(len(piece)) - first) / (.8 * RATE), 0, 1)[:, None]
            fade = np.interp(np.arange(len(piece)), [first + RATE, len(piece)], [1, .1])[:, None]
            piece = (piece * (1 - share) + low(piece, 380) * share * 1.5) * fade
            beat = at + first / RATE + .35
            for gap in (.62, .74, .92, 1.2):
                if beat < at + length - .2:
                    put(own, heart(), beat, .75)
                beat += gap
            ring = seconds(length - first / RATE)
            put(own, np.sin(2 * np.pi * 5200 * ring) * np.exp(-ring * 1.1) * .02, at + first / RATE)
        edge = int(.03 * RATE)
        piece[:edge] *= np.linspace(0, 1, edge)[:, None]
        piece[-edge:] *= np.linspace(1, 0, edge)[:, None]
        if shot.get("hush") is not None and shot.get("hits"):
            still, hit = shot["hush"] * 60 / film["bpm"], film_time(shot["hits"][0][0])
            piece *= np.interp(np.arange(len(piece)) / RATE, [still, still + .08, hit - .02, hit], [1, .12, .12, 1]).astype(np.float32)[:, None]
        put(game, piece, at)
        for moment, _ in shot.get("hits", ()):
            when = at + film_time(moment)
            if shot.get("hush") is None:                 # nothing announces the hit after a held breath
                put(own, rise(.55), when - .55)
            put(own, boom(), when, .6)
        if at and not film.get("score"):
            put(own, boom(.22), at)
        at += length
    if film.get("score"):
        from aov.scene.film_score import score
        beat = 60 / film["bpm"]
        music = score(film["shots"], [sum(s["beats"] for s in film["shots"][:k]) for k in range(len(film["shots"]))], beat, len(game) / RATE)
        level = np.concatenate([np.full(int(n * RATE), s.get("game", 1.0), np.float32) for n, s in zip(lengths, film["shots"])])
        level = low(np.pad(level, (0, max(len(game) - len(level), 0)), "edge")[:len(game)], 6)[:, None]
        mixed = limit(game * level * .6 + own * .9 + music)
    else:
        mixed = master({"game": game * .85, "own": own, "drone": drone(len(game) / RATE, swell) * .16})
    fade = int(1.2 * RATE)
    mixed = mixed[:int(total * RATE)]
    mixed[-fade:] *= np.linspace(1, 0, fade)[:, None]
    return save(output, mixed)


def title(text, age, length, size):
    """An RGBA layer: the name, wide apart, with a thin line that draws itself."""
    from PIL import Image, ImageDraw, ImageFont
    show = np.clip(age / .45, 0, 1) * np.clip((length - age) / .4, 0, 1)
    show = show * show * (3 - 2 * show)
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    if show <= 0:
        return np.asarray(layer)
    pen, font = ImageDraw.Draw(layer), ImageFont.truetype(machine.font("title"), 92)
    font.set_variation_by_axes([75, 800])
    x, y, gap = 110, size[1] - 210, 16 + 10 * (1 - show)
    for letter in text:
        pen.text((x, y), letter, font=font, fill=(255, 246, 230, int(245 * show)))
        x += pen.textlength(letter, font=font) + gap
    pen.rectangle((112, y + 118, 112 + (x - 112 - gap) * show, y + 121), fill=(255, 186, 96, int(235 * show)))
    return np.asarray(layer)


def caption(text, age, length, size):
    """A quiet line in the middle, low."""
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    show = np.clip((age - .3) / .6, 0, 1) * np.clip((length - age - .15) / .4, 0, 1)
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    if show > 0:
        pen, font = ImageDraw.Draw(layer), ImageFont.truetype(machine.font("title"), 38)
        font.set_variation_by_axes([95, 400])
        gap = 3
        x, y = (size[0] - sum(pen.textlength(c, font=font) + gap for c in text)) / 2, size[1] - 104
        places = []
        for letter in text:
            places.append((x, letter))
            x += pen.textlength(letter, font=font) + gap
        for place, letter in places:                     # a soft shadow first: the ground may be bright
            pen.text((place, y), letter, font=font, fill=(0, 0, 0, int(255 * show)), stroke_width=5, stroke_fill=(0, 0, 0, int(255 * show)))
        layer = layer.filter(ImageFilter.GaussianBlur(7))
        pen = ImageDraw.Draw(layer)
        for place, letter in places:
            pen.text((place, y), letter, font=font, fill=(236, 243, 248, int(245 * show)))
    return np.asarray(layer)


def assemble(film, output):
    import cv2
    rate, own = film["fps"], film["size"]
    w, h = own if own[1] > own[0] or own[0] > FRAME[0] or own[1] > FRAME[1] else FRAME
    track = sound(film, film["root"] / "film.flac")
    half = output.with_suffix(".part" + output.suffix)   # an older film stays until this one is finished
    kind = MASTER if output.suffix.lower() == ".mov" else SHARE
    words = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr48le", "-s", f"{w}x{h}", "-r", str(rate), "-i", "-", "-i", str(track),
             *kind, "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
             "-vf", "scale=out_color_matrix=bt709:out_range=tv:sws_dither=ed,setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709", "-movflags", "+faststart", "-shortest", str(half)]
    work = subprocess.Popen(words, stdin=subprocess.PIPE)
    from aov.scene.film import clock, struck
    from aov.scene.health_bars import at_change, of_shot, over, paint
    total = sum(len(clock(film, s)["times"]) for s in film["shots"])

    def page_of(job):
        shot, n, long, file, count, dark = job
        picture = cv2.imread(str(file), cv2.IMREAD_UNCHANGED)
        picture = picture.astype(np.float32) / (257 if picture.dtype == np.uint16 else 1)        # 0..255, in fine steps
        if bars.get(shot["name"]):                       # over the finished picture: grain, grade and blur never touch them
            m, (rows, hits) = n + first_kept[shot["name"]], bars[shot["name"]]
            picture = over(picture / 255, paint(rows[m], (picture.shape[1], picture.shape[0]), struck(m, hits, rate)), at_change(film, shot, m, len(rows))) * 255
        if shot.get("title"):
            layer = title(shot["title"], n / rate - .25, long / rate - .3, (picture.shape[1], picture.shape[0]))
            share = layer[..., 3:].astype(np.float32) / 255
            picture = picture * (1 - share) + layer[..., 2::-1] * share
        if shot.get("caption"):
            layer = caption(shot["caption"], n / rate, long / rate, (picture.shape[1], picture.shape[0]))
            share = layer[..., 3:].astype(np.float32) / 255
            picture = picture * (1 - share) + layer[..., 2::-1] * share
        if dark:                                     # out of the black: at the start and after a death
            picture = picture * min(1.0, (n + 1) / (.5 * rate))
        picture = picture * min(1.0, (total - count) / (1.0 * rate))
        page = np.zeros((h, w, 3), np.uint16)
        top = (h - picture.shape[0]) // 2
        page[top:top + picture.shape[0]] = (picture * 257 + .5).clip(0, 65535)
        return page.tobytes()

    jobs, count, dark, bars, first_kept = [], 0, True, {}, {}
    for shot in film["shots"]:
        every = sorted((film["root"] / f"{shot['name']}.graded").glob("*.png"))
        files = every[slice(*shot.get("keep", [None]))]
        rows = of_shot(film, shot)
        if rows:
            whole = clock(film, {k: v for k, v in shot.items() if k != "keep"})
            times = np.array(whole["times"]) + whole["window_start"]
            bars[shot["name"]] = rows, [int(np.argmin(np.abs(times - at))) for at, _ in shot.get("hits", ())]
            first_kept[shot["name"]] = every.index(files[0]) if files else 0
        jobs += [(shot, n, len(files), file, count + n, dark) for n, file in enumerate(files)]
        count, dark = count + len(files), bool(shot.get("dying"))
    with ThreadPoolExecutor(8) as pool:                  # reading is slower than encoding; a few at a time, a page is 12 MB
        for first in range(0, len(jobs), 24):
            for page in pool.map(page_of, jobs[first:first + 24]):
                work.stdin.write(page)
    work.stdin.close()
    if work.wait():
        raise SystemExit("ffmpeg could not write the film")
    half.replace(output)
    print(f"{output}: {count} pictures, {count / rate:.1f} s")

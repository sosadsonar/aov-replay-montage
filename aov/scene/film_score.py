"""Music for a film with a story: made here from sines and noise, in three beats to the bar, following the acts.

Every shot says what it needs with "music": calm (a music box), grow (the theme with a pulse under it, more
with every bar), chase (low pulse and drums), alone (single notes), fight (all
of it, growing), silence, home (the theme with everything). Drums and changes lie on the same beats as the cuts.
"hush": 2 stops the music on that beat of the shot: a held breath before the hit that counts most.
"""
import numpy as np

from aov.scene.match_sound import RATE

CHORDS = ((50, 57, 62, 65), (46, 53, 58, 65), (41, 53, 57, 60), (48, 55, 60, 64))              # Dm, B flat, F, C: a bar each
HOME = ((53, 57, 60, 65), (48, 55, 60, 64), (46, 53, 58, 62), (53, 57, 60, 65))                # F, C, B flat, F
THEME = ((0, 74), (1, 77), (2, 81), (3, 79), (5, 77), (6, 76), (7, 77), (8, 72), (9, 74))      # beat, tone; twelve beats
THEME_HOME = ((0, 77), (1, 81), (2, 84), (3, 82), (5, 81), (6, 79), (7, 81), (8, 77), (9, 77))


def hertz(tone):
    return 440 * 2 ** ((tone - 69) / 12)


def bell(tone, long=2.6):
    t = np.arange(int(long * RATE), dtype=np.float32) / RATE
    f = hertz(tone)
    out = sum(k * np.sin(2 * np.pi * f * m * t) * np.exp(-t * d) for m, k, d in ((1, 1, 1.9), (2.0, .32, 3.4), (3.01, .16, 5.5), (5.4, .07, 11)))
    return out * np.minimum(t / .003, 1)


def strings(tones, long, bright=900):
    from scipy.signal import butter, sosfilt
    t = np.arange(int(long * RATE), dtype=np.float32) / RATE
    out = np.zeros((len(t), 2), np.float32)
    for n, tone in enumerate(tones):
        for side, off in ((0, .9972), (1, 1.0028), (0, 1.0011), (1, .9991)):
            phase = hertz(tone) * off * t + .13 * n + .4 * side + .002 * np.sin(2 * np.pi * 4.7 * t + n)
            out[:, side] += (2 * (phase % 1) - 1) / len(tones)
    out = sosfilt(butter(2, bright, fs=RATE, output="sos"), out, axis=0)
    shape = np.minimum(np.minimum(t / .35, (long - t) / .45), 1).clip(0, 1)
    return (out * (shape * shape * (3 - 2 * shape))[:, None]).astype(np.float32)


def drum(low=58, long=.9, hard=1.0):
    t = np.arange(int(long * RATE), dtype=np.float32) / RATE
    skin = np.sin(2 * np.pi * np.cumsum(low + low * 1.3 * np.exp(-t * 28)) / RATE) * np.exp(-t * 5.5)
    slap = np.random.default_rng(4).standard_normal(len(t)).astype(np.float32) * np.exp(-t * 60) * .25
    return (skin + slap) * hard


def room(dry, seconds=1.9, wet=.28):
    """A hall: noise that dies away, different on both sides."""
    from scipy.signal import fftconvolve
    t = np.arange(int(seconds * RATE), dtype=np.float32) / RATE
    tail = np.random.default_rng(9).standard_normal((len(t), 2)).astype(np.float32) * np.exp(-t * 3.4)[:, None]
    tail /= np.sqrt((tail ** 2).sum(0))
    return dry + np.stack([fftconvolve(dry[:, k], tail[:, k])[:len(dry)] for k in (0, 1)], 1).astype(np.float32) * wet


def score(shots, starts, beat, total):
    """shots: the film's; starts: the beat each of them begins at; beat: its seconds. Two channels, total seconds long."""
    out = np.zeros((int(total * RATE), 2), np.float32)

    def put(sound, at, gain, pan=0.0):
        first = int(at * RATE)
        sound = sound if sound.ndim == 2 else np.stack([sound * (1 - max(pan, 0)), sound * (1 + min(pan, 0))], 1)
        piece = sound[:max(len(out) - first, 0)]
        out[first:first + len(piece)] += piece * gain

    count = int(round(total / beat))
    mood = [next(s.get("music", "calm") for s, a in reversed(list(zip(shots, starts))) if a <= b) for b in range(count)]
    since = [b - max(a for a in starts if a <= b) for b in range(count)]
    hushed = [(a + s["hush"], next((e for e in starts if e > a), count)) for s, a in zip(shots, starts) if s.get("hush") is not None]
    for first, end in hushed:
        mood[first:end] = ["silence"] * (end - first)
    since_mood = [b - next((a + 1 for a in range(b, -1, -1) if mood[a] != mood[b]), 0) for b in range(count)]
    fights = max(mood.count("fight"), 1)
    fought = 0
    for b, now in enumerate(mood):
        at, bar, third = b * beat, b // 3, b % 3
        chord = (HOME if now == "home" else CHORDS)[bar % 4]
        level = fought / fights                          # 0..1 through the fight
        grown = min(since_mood[b] / 24, 1)               # 0..1 through the growing part
        if now in ("calm", "home", "grow"):
            for when, tone in THEME_HOME if now == "home" else THEME:
                if when == b % 12:
                    put(bell(tone), at, .20, .25 if when % 2 else -.25)
                    if now == "home":
                        put(bell(tone + 12, 1.6), at + beat / 2, .05)
            put(bell(chord[1 + third] + 12, 1.8), at + beat / 2, .06, -.4)
        if now == "alone" and since[b] % 2 == 0:
            put(bell((81, 77, 74, 86)[since[b] // 2 % 4], 3.4), at, .17)
        if now == "grow":
            put(strings([chord[0] - 12], beat * .95 + .3, 380 + 500 * grown), at, .10 + .10 * grown)
            put(drum(62 if third else 50, hard=1.0 if third == 0 else .45), at, .10 + .20 * grown)
        if now in ("chase", "fight"):
            for half in (0, 1) if now == "chase" else (0, 1, 2, 3):
                step = beat / (2 if now == "chase" else 4)
                put(strings([chord[0] - 12 + (12 if half % 2 else 0)], step * .95 + .3, 420 + 900 * level), at + half * step, .20 + .08 * level)
            put(drum(62 if third else 50, hard=1.0 if third == 0 else .55), at, .34 + .16 * level)
            if now == "fight" and level > .35:
                put(drum(92, .4), at + beat / 2, .16)
            if now == "fight" and level > .5:
                put(bell(chord[1 + third] + 24, 1.2), at + beat / 2, .07, .3)
            fought += now == "fight"
        if third == 0 or since[b] == 0:                  # chords change with the bar and with the shot
            left = next((k for k in range(b + 1, count) if k % 3 == 0 or since[k] == 0), count) - b
            wide = {"calm": (.10, 620), "home": (.24, 1500), "grow": (.12 + .08 * grown, 700 + 700 * grown), "chase": (.13, 500), "fight": (.15 + .13 * level, 800 + 1100 * level), "alone": (.05, 380)}.get(now)
            if wide:
                put(strings(chord, left * beat + .5, wide[1]), at, wide[0])
                if now in ("home", "fight"):
                    put(strings([v + 12 for v in chord[1:]], left * beat + .5, wide[1] * 1.4), at, wide[0] * .5)
    for first, end in hushed:                            # what still sounds stops too; only the hall goes on
        a, b, edge = int(first * beat * RATE), int(end * beat * RATE), int(.05 * RATE)
        out[a:b] *= np.interp(np.arange(len(out[a:b])), [0, edge], [1, 0]).astype(np.float32)[:, None]
    return room(out)

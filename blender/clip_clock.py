"""When every picture of a clip is, and where a camera with several points stands: used inside Blender (render_clip.py) and outside of it (film_script.py)."""
import math

LOOKS = 25                                # moments over which a camera takes the way a hero looks


def scene_time(rows, time):
    """The moment of the match a camera sees: its own, or with "freeze" in its rows the second at which everything stands still while it goes on."""
    return rows[0].get("freeze", time) if rows else time


def shifted(rows, by):
    """The rows, counted from another second."""
    return [{**row, **{k: row[k] - by for k in ("at", "freeze") if k in row}} for row in rows]


def spread(a, b, n=LOOKS):
    """n moments from a to b."""
    return [a + (b - a) * k / (n - 1) for k in range(n)]


def ease(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def along(xs, ys, x):
    """A value on its way through points: never past a point it only passes, and without halting at any (monotone cubic)."""
    last = len(xs) - 1
    k = next((i for i in range(last - 1) if x <= xs[i + 1]), last - 1)
    wide = max(xs[k + 1] - xs[k], 1e-6)
    t = (x - xs[k]) / wide
    if last == 1:
        return ys[0] + (ys[1] - ys[0]) * t
    rise = [(ys[i + 1] - ys[i]) / max(xs[i + 1] - xs[i], 1e-6) for i in range(last)]

    def slope(i):
        if i in (0, last):
            return rise[0 if i == 0 else -1]
        p, q = rise[i - 1], rise[i]
        return 0.0 if p * q <= 0 else 2 * p * q / (p + q)
    return (2 * t ** 3 - 3 * t * t + 1) * ys[k] + (t ** 3 - 2 * t * t + t) * wide * slope(k) + (3 * t * t - 2 * t ** 3) * ys[k + 1] + (t ** 3 - t * t) * wide * slope(k + 1)


def course(ats, time):
    """(place of every point 0..1, place of the camera now) for a move that starts and ends softly, once, over all of its points."""
    long = max(ats[-1] - ats[0], 1e-6)
    return [ease((at - ats[0]) / long) for at in ats], ease((time - ats[0]) / long)


def moments(span, speeds, fps, pictures=None):
    """The match time of every picture; with pictures, exactly that many, the speeds multiplied to fit."""
    if pictures:
        rows, low, high = speeds or [[span[0], 1.0]], .02, 50.0
        for _ in range(40):
            middle = math.sqrt(low * high)
            count = len(moments(span, [[at, speed * middle] for at, speed in rows], fps))
            if count == pictures:
                break
            low, high = (middle, high) if count > pictures else (low, middle)
        out = moments(span, [[at, speed * middle] for at, speed in rows], fps)[:pictures]
        return out + [out[-1]] * (pictures - len(out))
    clock, out = span[0], []
    rows = speeds or [[span[0], 1.0]]
    while clock < span[1]:
        out.append(clock)
        k = sum(1 for row in rows if row[0] <= clock) - 1
        speed = rows[max(k, 0)][1]
        if 0 <= k < len(rows) - 1:
            speed += (rows[k + 1][1] - speed) * ease((clock - rows[k][0]) / max(rows[k + 1][0] - rows[k][0], 1e-6))
        clock += max(speed, .01) / fps
    return out

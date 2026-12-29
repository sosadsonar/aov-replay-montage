"""Changes the camera of a shot in plain words, and cuts, joins, adds and drops shots.

    python -m aov.studio.camera film.json 3-duel                          what it is now: angle, move, how much, distance, ...
    python -m aov.studio.camera film.json 3-duel angle=top                a ready-made angle, moved to where nothing hides the heroes
    python -m aov.studio.camera film.json 3-duel move=in amount=0.4       how it moves: still, in, out, left, right, up, down; amount 0 to 1
    python -m aov.studio.camera film.json 3-duel move=dolly_zoom flip=yes one of the moves of the skill, see  python -m aov.studio.camera moves
    python -m aov.studio.camera film.json 3-duel distance=9 pitch=20 yaw=-30 fov=45 lift=1.4        for the whole shot; its move stays
    python -m aov.studio.camera film.json 3-duel move=pov turn=30 nod=-10 through the eyes of its hero, the head turned 30 degrees to the right and 10 down
    python -m aov.studio.camera film.json split 3-duel 801.2              two shots that meet at a match second
    python -m aov.studio.camera film.json slice 3-duel 801.2 [amount=0.5] [flip=yes] [long=1.2]        everything stands still at that second while the camera
                                                                          goes round (amount 1: half a circle); then the match goes on from there
    python -m aov.studio.camera film.json match 5-kill                    a match cut: the shot begins with its hero as large, in the same place and seen
                                                                          from the same side as the hero at the end of the shot before
    ... join 3-duel      with the shot behind it, if both show the same fight        ... add 3-duel     a new one behind it        ... drop 2-foe

A shot with "joins": <shot before> goes on where that one ends, one with "fits": <shot before> was made to meet its last picture. Both follow when that one
changes, and lose the word when their own beginning is changed.
A film.json that has a timeline gets its pieces changed along. The rows of a camera stay what film_script.py says they are.
"""
import argparse
import copy
import json
import math
from pathlib import Path

import numpy as np

from aov.studio.aim import aimed, angle_of
from aov.studio import templates
from aov.studio.stage import EXTRA, KEYS, LIMITS, LOOK, VALUES, Stage, clock

WHOLE = {"distance": 1.0, "yaw": 90.0, "pitch": 40.0}            # what amount 1 is, from the first row to the last; distance as a logarithm
MOVES = {"still": None, "in": ("distance", -1), "out": ("distance", 1), "left": ("yaw", -1), "right": ("yaw", 1), "up": ("pitch", 1), "down": ("pitch", -1)}
USUAL, SMALL = .35, .03                   # the amount a new move gets; below this it is none
LEAST, NEW, SLICE = .4, 2.0, 1.2          # seconds: the shortest shot, a new one, how long time stands still
WAY = (*KEYS, *EXTRA)


def value(row, key):
    return float(row.get(key, VALUES[key]))


def middle(rows):
    """What the sliders of a whole shot show."""
    a, b = rows[0], rows[-1]
    return {k: round(math.sqrt(value(a, k) * value(b, k)) if k == "distance" else (value(a, k) + value(b, k)) / 2, 2) for k in KEYS}


def move_of(rows):
    """(name, amount 0..1) of how a camera goes; "own" when its way was drawn by hand."""
    if len(rows) > 2:
        return "own", 1.0
    a, b = rows[0], rows[-1]
    gone = {"distance": math.log(value(b, "distance") / value(a, "distance")), "yaw": value(b, "yaw") - value(a, "yaw"), "pitch": value(b, "pitch") - value(a, "pitch")}
    shares = {k: v / WHOLE[k] for k, v in gone.items()}
    key = max(shares, key=lambda k: abs(shares[k]))
    if abs(shares[key]) < SMALL:
        return "still", 0.0
    return next(n for n, m in MOVES.items() if m and m[0] == key and m[1] * shares[key] > 0), round(min(1.0, abs(shares[key])), 3)


def told(shot):
    """(name, amount 0..1, flip) of how the camera of a shot goes, ready-made moves included."""
    move = shot.get("move")
    return (move["name"], move["amount"], move["flip"]) if move else (*move_of(shot["camera"]), False)


def called(shot, stage=None):
    """The angle a shot is called by: where its move goes round, when it has one."""
    return angle_of(templates.still(shot) if shot.get("move") else shot["camera"], stage)


def spread(rows, gone):
    """Two rows round the middle of these, gone: how far each number goes from the first to the last."""
    now, a, b = middle(rows), copy.deepcopy(rows[0]), copy.deepcopy(rows[-1])
    for key in KEYS:
        far = gone.get(key, 0.0)
        low, high = LIMITS[key]
        if key == "distance":
            ends = [now[key] * math.exp(-far / 2), now[key] * math.exp(far / 2)]
        else:
            ends = [now[key] - far / 2, now[key] + far / 2]
            if key != "yaw":                             # both ends move, so that the way keeps its length
                ends = [e + max(0, low - min(ends)) - max(0, max(ends) - high) for e in ends]
        a[key], b[key] = (round(min(max(e, low), high), 2) for e in ends)
    return [a, b]


def moving(rows, name, amount=None):
    """The same place and size, another move."""
    if name not in MOVES:
        raise ValueError(f"no move {name}; there are {', '.join(MOVES)}")
    amount = USUAL if amount is None else min(max(float(amount), 0.0), 1.0)
    if name == "still":
        return spread(rows, {})
    key, sign = MOVES[name]
    if name == move_of(rows)[0]:                          # the same move, more or less of it: what goes along with it goes along
        k = amount / max(move_of(rows)[1], SMALL)
        a, b = rows[0], rows[-1]
        gone = {q: (math.log(value(b, q) / value(a, q)) if q == "distance" else value(b, q) - value(a, q)) * k for q in KEYS}
        gone = {q: min(max(v, -WHOLE.get(q, 99)), WHOLE.get(q, 99)) for q, v in gone.items()}
        return spread(rows, gone)
    return spread(rows, {key: sign * WHOLE[key] * amount})


def shifted(rows, key, wish):
    """One number for the whole shot: its middle goes to wish, the move stays as it is."""
    now, (low, high) = middle(rows)[key], LIMITS[key]
    out = copy.deepcopy(rows)
    if key == "distance":
        k = min(max(wish / now, low / min(value(r, key) for r in rows)), high / max(value(r, key) for r in rows))
        for row in out:
            row[key] = round(value(row, key) * k, 2)
        return out
    by = wish - now
    if key != "yaw":
        by = min(max(by, low - min(value(r, key) for r in rows)), high - max(value(r, key) for r in rows))
    for row in out:
        row[key] = round(value(row, key) + by, 2)
    return out


def whole(shot, key, wish, stage=None):
    """One number for the whole shot, whichever way its camera goes."""
    if key in LOOK:
        if not shot["camera"][0].get("eyes"):
            raise ValueError(f"{key} turns the head of a camera in somebody's eyes: choose move=pov first")
        return templates.look(shot, **{key: wish})
    if shot.get("move"):
        low, high = LIMITS[key]
        was = shot["move"].get("was", {}).get("pose")
        if was and key in ("distance", "fov", "lift"):  # said by the user now, not by the move: it stays for the one that comes next
            was[key] = round(min(max(wish, low), high), 2)
        templates.again(shot, stage, pose={**shot["move"]["pose"], key: round(min(max(wish, low), high), 2)})
    else:
        shot["camera"] = shifted(shot["camera"], key, wish)


def go(shot, name, stage=None, amount=None, flip=None):
    """Another move for a shot, or more or less of the one it has; its framing stays. Returns what there is to say about it."""
    now, much, turned_ = told(shot)
    if name in MOVES:
        if shot.get("move"):
            templates.off(shot)
        shot["camera"] = moving(shot["camera"], name, amount)
        shot.pop("path", None)
        return []
    if name == "own":
        raise ValueError("this way was drawn by hand; choose a move first")
    ready = templates.catalog()
    if ready and name not in ready:
        raise ValueError(f"no move {name}; there are {', '.join(dict.fromkeys([*MOVES, *ready]))}")
    return templates.put(shot, name, stage, much if amount is None and name == now else amount, (turned_ and name == now) if flip is None else flip)


def pair(shot, people=()):
    """(the hero looked at, the other one or None)"""
    row = shot["camera"][0]
    hero = row["on"][0]
    return hero, row.get("toward") or next((n for n in [*row["on"][1:], *people] if n and n != hero), None)


def posed(shot, name, stage, aspect, people=()):
    """The rows and the light of a ready-made angle for a shot. people: whom to take as the other one when the shot does not say."""
    from aov.scene.film_shots import angle
    rows, (a, b) = shot["camera"], shot["span"]
    hero, foe = pair(shot, people)
    first, last, light = angle(name, hero, foe if foe and stage and foe in stage.ways else None)
    still = {"freeze": rows[0]["freeze"]} if "freeze" in rows[0] else {}
    rows = [{"at": a, **still, **first}, {"at": b, **still, **last}]
    return (aimed(stage, rows, shot["span"], aspect, name)[0] if stage else rows), light


# --- shots
def new_name(shots, name):
    base = name.split("+")[0]
    return next(n for k in range(2, 1000) if (n := f"{base}+{k}") not in {s["name"] for s in shots})


def place(shots, name):
    n = next((k for k, s in enumerate(shots) if s["name"] == name), None)
    if n is None:
        raise ValueError(f"no shot {name}; there are {', '.join(s['name'] for s in shots)}")
    return n


def turned(rows, was, stage):
    """Rows of a part of a shot: "toward" and "facing" count from another line there, so the yaw makes up for it. was: what they counted from before."""
    if stage and (rows[0].get("toward") or rows[0].get("facing")):
        by = was - stage.turn(rows)
        for row in rows:
            row["yaw"] = round(value(row, "yaw") + by, 2)
        by = 360 * round(sum(r["yaw"] for r in rows) / len(rows) / 360)
        for row in rows:
            row["yaw"] = round(row["yaw"] - by, 2)
    return rows


def split(shots, name, second, stage=None):
    """[shots]: this one ends at a match second, a new one goes on from there with the same camera."""
    n = place(shots, name)
    shot, (a, b) = shots[n], shots[n]["span"]
    if not a + LEAST <= second <= b - LEAST:
        raise ValueError(f"{name} goes from {a:.2f} to {b:.2f}; both parts need {LEAST} s")
    rows, second = shot["camera"], round(second, 3)
    points, now = clock.course([r["at"] for r in rows], second)
    here = {**copy.deepcopy([r for r in rows if r["at"] <= second][-1]), "at": second, **{k: round(float(clock.along(points, [value(r, k) for r in rows], now)), 2) for k in (*KEYS, *(k for k in EXTRA if any(k in r for r in rows)))}}
    was, first, rest = stage.turn(rows) if stage else 0.0, copy.deepcopy(shot), copy.deepcopy(shot)
    first.update(span=[a, second], camera=turned([*[copy.deepcopy(r) for r in rows if r["at"] < second - .02], dict(here)], was, stage))
    rest.update(name=new_name(shots, name), span=[second, b], camera=turned([dict(here), *[copy.deepcopy(r) for r in rows if r["at"] > second + .02]], was, stage))
    for key in ("joins", "fits"):                        # what follows them follows the second part now
        rest.pop(key, None)
        for other in shots[n + 1:n + 2]:
            if other.get(key) == name:
                shots = [*shots[:n + 1], {**other, key: rest["name"]}, *shots[n + 2:]]
    for part in (first, rest):
        part.pop("aim", None)
        if not part["camera"][0].get("eyes"):            # half of a move is a way of its own; half of a look through somebody's eyes is one
            templates.by_hand(part)
        if "hits" in part:
            part["hits"] = [h for h in part["hits"] if part["span"][0] <= h[0] <= part["span"][1]]
        if len(part["camera"]) == 2:
            part.pop("path", None)
    return [*shots[:n], first, rest, *shots[n + 1:]]


def join(shots, name, stage=None):
    """One shot as long as this and the next one together, filmed by the camera of this one."""
    n = place(shots, name)
    if n + 1 == len(shots) or shots[n + 1].get("clip") != shots[n].get("clip") or "span" not in shots[n + 1]:
        raise ValueError(f"the shot behind {name} shows another fight")
    if still := [k for k in (n, n + 1) if "freeze" in shots[k].get("camera", [{}])[0]]:        # to join with a moment that stands is to take it away
        gone = shots[still[-1]]["name"]
        return [{k: v for k, v in s.items() if v != gone or k not in ("joins", "fits")} for s in shots if s["name"] != gone]
    one, two = copy.deepcopy(shots[n]), shots[n + 1]
    a, b = one["span"]
    span = [min(a, two["span"][0]), max(b, two["span"][1])]
    for row in one["camera"]:
        row["at"] = round(span[0] + (row["at"] - a) / (b - a) * (span[1] - span[0]), 3)
    one["span"] = span
    if one.get("hits") or two.get("hits"):
        one["hits"] = sorted([*one.get("hits", []), *(h for h in two.get("hits", []) if h not in one.get("hits", []))])
    one.pop("aim", None)
    if one.get("move"):
        templates.again(one, stage)
    return [*shots[:n], one, *shots[n + 2:]]


def add(shots, name, reach, stage=None, aspect=16 / 9, people=()):
    """A new shot behind this one: it goes on where this one ends, or shows its last seconds again when the clip is over. From above after a low one, and the other way round."""
    n = place(shots, name)
    shot, (a, b) = copy.deepcopy(shots[n]), shots[n]["span"]
    still = shot["camera"][0].get("freeze")
    if still is not None:                                # the match goes on from where it stood still
        reach, b, a = stage and stage.long and (stage.start, stage.start + stage.long) or (still - NEW, still + NEW), still, still - (b - a)
        for row, at in zip(shot["camera"], (a, b) if len(shot["camera"]) == 2 else np.linspace(a, b, len(shot["camera"]))):
            row["at"] = float(at)
    end = min(reach[1], b + NEW)
    following = next((s["span"][0] for s in shots[n + 1:n + 2] if s.get("clip") == shot.get("clip") and s["span"][0] >= b), None)
    if following is not None and following - b >= LEAST:
        end = min(end, following)
    span = [b, round(end, 3)] if end - b >= LEAST else [round(max(reach[0], b - NEW), 3), b]
    rows = shot["camera"]
    ats = [r["at"] for r in rows]
    shot.update(name=new_name(shots, name), span=span)
    for key in ("aim", "hits", "path", "own", "move", "joins", "fits"):
        shot.pop(key, None)
    for row, at in zip(rows, ats):
        row.pop("freeze", None)
        row["at"] = round(span[0] + (at - a) / (b - a) * (span[1] - span[0]), 3)
    high = middle(rows)["pitch"] >= 38
    shot["camera"], light = posed(shot, "shoulder" if high else "top", stage, aspect, people)
    shot["unreal"] = {**shot.get("unreal", {}), **light}
    return [*shots[:n + 1], shot, *shots[n + 1:]]


def take(shots, name, span, stage, aspect=16 / 9, people=(), angle=None):
    """(shots, the name of the new one): these seconds of the clip of a shot as a shot of their own, put where they belong in time. people: (whom to look at, the other one).
    angle: a ready-made one; None: the first that shows them well and looks unlike the shots beside it."""
    like = shots[place(shots, name)]
    a, b = (round(float(v), 3) for v in span)
    if b - a < LEAST:
        raise ValueError(f"a shot needs {LEAST} s")
    behind = [k for k, s in enumerate(shots) if s.get("clip") == like.get("clip") and "span" in s and s["span"][0] <= a]
    first = next(k for k, s in enumerate(shots) if s.get("clip") == like.get("clip"))
    n = behind[-1] + 1 if behind else first
    hero, foe = (*people, None, None)[:2]
    hero = hero or like["camera"][0]["on"][0]
    shot = {k: copy.deepcopy(v) for k, v in like.items() if k not in ("aim", "hits", "path", "own", "move", "joins", "fits", "strikes", "raw", "speed", "purpose", "theme")}
    shot.update(name=new_name(shots, name), span=[a, b], camera=[{"at": at, "on": [hero, *([foe] if foe else [])]} for at in (a, b)])
    if like.get("theme") is not None:
        shot["theme"] = like["theme"]
    out = [*shots[:n], shot, *shots[n:]]
    if angle:
        shot["camera"], light = posed(shot, angle, stage, aspect, people)
        shot["unreal"] = {**shot.get("unreal", {}), **light}
        return out, shot["name"]
    return vary(out, shot["name"], lambda s: stage, aspect, people), shot["name"]


def look_at(shot, hero, stage, aspect, people=()):
    """The same angle on another hero; the one looked at before becomes the other one. A move goes on with the new one."""
    if stage and hero not in stage.ways:
        raise ValueError(f"{hero} is not in this fight")
    was, foe = pair(shot, people)
    if hero == was:
        return shot
    name, now, shot = called(shot, stage), shot.get("move"), copy.deepcopy(shot)
    templates.by_hand(shot)
    for key in ("path", "joins", "fits", "aim"):
        shot.pop(key, None)
    freeze = {k: shot["camera"][0][k] for k in ("freeze",) if k in shot["camera"][0]}
    shot["camera"] = [{"at": at, **freeze, "on": [hero, was]} for at in shot["span"]]
    shot["camera"], light = posed(shot, name, stage, aspect, (hero, was))
    shot["unreal"] = {**shot.get("unreal", {}), **light}
    if now and now["name"] != "still" and templates.tool():
        go(shot, now["name"], stage, now["amount"], now["flip"])
    return shot


SAME, LARGER = 28, 1.5                    # degrees between two cameras, how much larger or smaller: less of both is no other angle
OTHERS = "versus", "side", "top", "shoulder", "face", "wide", "orbit"


def alike(one, two, stage_of):
    """Whether the cut between two shots shows the same from nearly the same place: a jump that looks like a mistake. A shot that goes on where the other one ends is none."""
    if one.get("clip") != two.get("clip") or not all("span" in s and (s.get("camera") or [{}])[0].get("on") and "eyes" not in s["camera"][0] and "freeze" not in s["camera"][0] for s in (one, two)):
        return False
    stage = stage_of(two)
    a, b = begins(one, stage, end=True), begins(two, stage)
    if not apart(a, b) or one["camera"][0]["on"][0] != two["camera"][0]["on"][0] and max(a["pitch"], b["pitch"]) < 40:
        return False

    def way(v):
        yaw, pitch = math.radians(v["yaw"]), math.radians(v["pitch"])
        return np.array([math.cos(pitch) * math.cos(yaw), math.cos(pitch) * math.sin(yaw), math.sin(pitch)])
    size = lambda v: v["distance"] * math.tan(math.radians(v["fov"]) / 2)
    turn = math.degrees(math.acos(min(1.0, max(-1.0, float(way(a) @ way(b))))))
    return turn < SAME and max(size(a), size(b)) / min(size(a), size(b)) < LARGER


def vary(shots, name, stage_of, aspect=16 / 9, people=(), names=OTHERS):
    """The shot in another ready-made angle: the first that hides nobody and looks unlike the shots before and behind it."""
    from aov.studio.aim import faults
    n = place(shots, name)
    shot, best, stage = shots[n], None, stage_of(shots[n])
    beside = [k for k in (n - 1, n + 1) if 0 <= k < len(shots)]
    for k, angle in enumerate(names):
        rows, light = posed(shot, angle, stage, aspect, people)
        new = {**shot, "camera": rows, "unreal": {**shot.get("unreal", {}), **light}}
        new.pop("move", None)
        same = sum(alike(*((shots[q], new) if q < n else (new, shots[q])), stage_of) for q in beside)
        bad = 2 * same + .15 * k + (faults(stage, rows, shot["span"], aspect)[0] if stage else 0)
        if best is None or bad < best[0]:
            best = bad, new
        if bad <= .15 * (k + 1):
            break                                        # nothing that follows can be much better
    return [*shots[:n], best[1], *shots[n + 1:]]


# --- shots that belong together
def begins(shot, stage, end=False):
    """{yaw, pitch, ... as the map counts, "at"} of the first or the last picture of a shot."""
    rows = shot["camera"]
    row = rows[-1 if end else 0]
    return {**{k: value(row, k) for k in WAY}, "yaw": value(row, "yaw") + (stage.turn(rows) if stage else 0), "at": clock.scene_time(rows, row["at"])}


def apart(one, two):
    """Whether two such pictures are not the same."""
    turn = abs((one["yaw"] - two["yaw"] + 180) % 360 - 180)
    return turn > 1 or any(abs(one[k] - two[k]) > w for k, w in {"pitch": 1, "distance": .15, "fov": 1, "lift": .08, "roll": 1, "side": .1, "ahead": .1, "at": .02}.items())


def begun(shot, goal, stage):
    """The shot moved as a whole so that its first picture is this one."""
    now = begins(shot, stage)
    by = {k: goal[k] - now[k] for k in WAY}
    by["yaw"] = (by["yaw"] + 180) % 360 - 180
    grown = goal["distance"] / now["distance"]
    rows = [shot["move"]["pose"]] if shot.get("move") else shot["camera"]
    for row in rows:
        for key in WAY:
            low, high = LIMITS.get(key, (-1e9, 1e9))
            new = value(row, key) * grown if key == "distance" else value(row, key) + by[key]
            if key in KEYS or abs(new) > .005 or key in row:
                row[key] = round(min(max(new, low), high) if key != "yaw" else new, 2)
    if shot.get("move"):
        templates.again(shot, stage)
    return shot


def retold(shot, start, end=None):
    """The shot at other seconds; without an end as long as it was. What stands still stands at the new second."""
    a, b = shot["span"]
    end = start + b - a if end is None else end
    for row in shot["camera"]:
        row["at"] = round(start + (row["at"] - a) / (b - a) * (end - start), 3)
        if "freeze" in row:
            row["freeze"] = round(start, 3)
    shot["span"] = [round(start, 3), round(end, 3)]
    return shot


def linked(shots, name, stage_of, held=False):
    """The shots after one of them was changed: its own link goes when it does not begin any more where the one before ends (held: it is brought back there
    instead), and those that follow it follow."""
    n, shots = place(shots, name), copy.deepcopy(shots)
    eyes = lambda shot: shot.get("camera", [{}])[0].get("eyes")
    for one, two in zip([{}, *shots], shots):            # what somebody sees goes on from no camera, and meets none
        for key in [k for k in ("joins", "fits") if two.get(k) and (eyes(two) or k == "fits" and eyes(one))]:
            two.pop(key)

    def meet(k):
        one, two = shots[k - 1], copy.deepcopy(shots[k])
        if two.get("fits") and not (stage_of(one) and stage_of(two)):
            return two                                   # not built yet: it cannot be told where they stand
        if two.get("fits"):
            return fitted(one, two, stage_of(one), stage_of(two))
        goal = begins(one, stage_of(one), True)
        if abs(two["span"][0] - goal["at"]) > .002:
            two = retold(two, goal["at"], None if "freeze" in two["camera"][0] or two["span"][1] - goal["at"] < LEAST else two["span"][1])
        return begun(two, goal, stage_of(two))
    link = lambda k: k > 0 and (shots[k].get("joins") or shots[k].get("fits")) == shots[k - 1]["name"]
    if link(n):
        met = meet(n)
        if held:
            shots[n] = met
        elif apart(begins(shots[n], stage_of(shots[n])), begins(met, stage_of(met))):
            shots[n] = {k: v for k, v in shots[n].items() if k not in ("joins", "fits")}
    for k in range(n + 1, len(shots)):
        if not link(k):
            break
        shots[k] = meet(k)
    return shots


def slice_(shots, name, second, stage, amount=None, flip=False, long=SLICE):
    """[shots]: the shot runs to that second, there everything stands while the camera goes round, then the match goes on where the camera has come to."""
    n = place(shots, name)
    a, b = shots[n]["span"]
    if "freeze" in shots[n]["camera"][0]:
        raise ValueError(f"{name} stands still already")
    if not a + LEAST <= second <= b:
        raise ValueError(f"{name} goes from {a:.2f} to {b:.2f}; time can stand still from {a + LEAST:.2f} on")
    if b - second < LEAST:                               # nothing worth a shot would be left behind it
        second, parts = b, [copy.deepcopy(shots[n])]
    else:
        shots = split(shots, name, second, stage)
        parts = shots[n:n + 2]
    first, end = parts[0], begins(parts[0], stage, True)
    still = copy.deepcopy(first)
    for key in ("aim", "hits", "path", "own", "move", "fits", "strikes", "speed"):
        still.pop(key, None)
    turn = {k: v for k, v in first["camera"][-1].items() if k not in (*WAY, "at", "rack", "focus", "fstop")}
    still.update(name=new_name(shots, name), joins=name, span=[end["at"], round(end["at"] + max(long, LEAST), 3)])
    still["camera"] = [{**turn, "at": at, "freeze": end["at"], **{k: round(end[k], 2) for k in WAY if k in KEYS or abs(end[k]) > .005}} for at in still["span"]]
    for row in still["camera"]:
        row["yaw"] = round(end["yaw"] - (stage.turn(still["camera"]) if stage else 0), 2)
    if not templates.tool():
        raise ValueError("camera_moves.py not found: this move needs the skill (github.com/sosadsonar/skill-builder), 2026-12 or newer")
    templates.put(still, "time_slice", stage, amount, flip)
    rest = parts[1:]
    for one in rest:
        one["joins"] = still["name"]
    shots = [*shots[:n], first, still, *rest, *shots[n + len(parts):]]
    for one in shots[n + 2 + len(rest):n + 3 + len(rest)]:
        if not rest and one.get("joins") == name:
            one["joins"] = still["name"]
    return linked(shots, still["name"], lambda shot: stage, True)


def fitted(one, two, before, stage):
    """The second shot so that its hero begins as large, in the same place of the picture and seen from the same side as the hero at the end of the first."""
    if not before or not stage:
        raise ValueError("a match cut needs the 3D scenes of both shots")
    end, start = one["camera"][-1], clock.scene_time(two["camera"], two["span"][0])
    last = clock.scene_time(one["camera"], one["span"][1])
    pose, hero, new = before.pose(one["camera"], one["span"][1]), one["camera"][0]["on"][0], two["camera"][0]["on"][0]
    turn = stage.back(new, start, start) - before.back(hero, last, last)
    x, up, z = pose["target"] - before.calm(hero, last)                          # what is looked at, from the hero, in the way he stands
    c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    x, z = x * c + z * s, z * c - x * s
    two = copy.deepcopy(two)
    middle_ = stage.spot(two["camera"][0]["on"], start) - stage.calm(new, start)
    goal = {**{k: value(end, k) for k in WAY}, "yaw": value(end, "yaw") + before.turn(one["camera"]) + turn, "side": float(x - middle_[0]), "ahead": float(middle_[2] - z), "lift": float(up - middle_[1])}
    if two.get("move"):                                  # its place in the picture is not one a ready-made move could go round
        templates.by_hand(two)
    begun(two, goal, stage)
    two.update(fits=one["name"])
    two.pop("joins", None)
    return two


def match(shots, name, stage_of):
    n = place(shots, name)
    if not n or not all(k in shots[n - 1] for k in ("camera", "span")):
        raise ValueError(f"no shot before {name} to match")
    if shots[n]["camera"][0].get("eyes") or shots[n - 1]["camera"][0].get("eyes"):
        raise ValueError("a camera in somebody's eyes shows nobody to match")
    return linked([*shots[:n], fitted(shots[n - 1], shots[n], stage_of(shots[n - 1]), stage_of(shots[n])), *shots[n + 1:]], name, stage_of, True)


def drop(shots, name):
    n = place(shots, name)
    if len(shots) == 1:
        raise ValueError("a film needs one shot")
    return [*shots[:n], *shots[n + 1:]]


def laid(film, old, new):
    """The timeline and the speeds of its pieces after the shots changed from old to new; pieces nobody touched stay as they are."""
    from aov.scene.film_edit import new_id, retimed
    rows, was, now = film.get("timeline"), {s["name"]: s for s in old}, {s["name"]: s for s in new}
    if not rows:
        return film
    for name, shot in now.items():
        if name in was and "span" in shot and was[name].get("span") not in (None, shot["span"]):
            rows = retimed(rows, name, shot["span"][0] - was[name]["span"][0], shot["span"][1] - was[name]["span"][1])
    rows = [r for r in rows if r["shot"] in now]
    for n, shot in enumerate(new):
        if shot["name"] not in was and "span" in shot:
            behind = [k for k, r in enumerate(rows) if n and r["shot"] == new[n - 1]["name"]]
            k = behind[-1] + 1 if behind else 0 if not n else len(rows)
            rows = [*rows[:k], {"id": new_id(rows, shot["name"]), "shot": shot["name"], "from": 0.0, "long": round(shot["span"][1] - shot["span"][0], 4)}, *rows[k:]]
    film["timeline"] = rows
    if film.get("velocity"):
        film["velocity"] = {k: v for k, v in film["velocity"].items() if k in {r["id"] for r in rows}}
    for key in [k for k in ("timeline", "velocity") if not film.get(k)]:
        film.pop(key, None)
    return film


def change(film, words, stage_of):
    """The shots after the words of the command line, and what to say; stage_of: shot -> Stage or None."""
    shots, size = film["shots"], film.get("size", [1920, 1080])
    aspect, people, what = size[0] / size[1], film.get("cast", {}).values(), words[0]
    if what == "match" and len(words) == 2:
        return match(shots, words[1], stage_of), "matched"
    if what == "slice" and len(words) > 2:
        more = dict(w.split("=", 1) for w in words[3:])
        if wrong := set(more) - {"amount", "flip", "long"}:
            raise ValueError(f"no {', '.join(sorted(wrong))}; there are amount, flip, long")
        return slice_(shots, words[1], float(words[2]), stage_of(shots[place(shots, words[1])]), float(more["amount"]) if "amount" in more else None, more.get("flip") in ("yes", "1", "true"), float(more.get("long", SLICE))), "sliced"
    if what in ("split", "join", "add", "drop") and len(words) == (3 if what == "split" else 2):
        shot = shots[place(shots, words[1])]
        stage = stage_of(shot)
        if what == "split":
            return split(shots, words[1], float(words[2]), stage), "split"
        if what == "add":
            return add(shots, words[1], (stage.start, stage.start + stage.long) if stage and stage.long else shot["span"], stage, aspect, people), "added"
        return join(shots, words[1], stage) if what == "join" else drop(shots, words[1]), what
    n = place(shots, what)
    shot, stage, wishes = copy.deepcopy(shots[n]), stage_of(shots[n]), dict(w.split("=", 1) for w in words[1:])
    if wrong := set(wishes) - {"angle", "move", "amount", "flip", *KEYS, *LOOK}:
        raise ValueError(f"no {', '.join(sorted(wrong))}; there are angle, move, amount, flip, {', '.join((*KEYS, *LOOK))}")
    if "angle" in wishes:
        shot["camera"], light = posed(shot, wishes["angle"], stage, aspect, people)
        shot["unreal"] = {**shot.get("unreal", {}), **light}
        shot.pop("path", None)
        shot.pop("move", None)
    notes = []
    if {"move", "amount", "flip"} & set(wishes):
        notes = go(shot, wishes.get("move", told(shot)[0]), stage, float(wishes["amount"]) if "amount" in wishes else None, wishes["flip"] in ("yes", "1", "true") if "flip" in wishes else None)
    for key in (*KEYS, *LOOK):
        if key in wishes:
            whole(shot, key, float(wishes[key]), stage)
    if wishes and shot.get("aim") == []:
        del shot["aim"]                                  # it has been chosen
    (name, amount, flip), now = told(shot), templates.framed(shot)
    shots = linked([*shots[:n], shot, *shots[n + 1:]], what, stage_of, "move" in wishes)
    shot = shots[n]
    return shots, f"{shot['name']}: {called(shot, stage)}, {name} {amount:.2f}{' flipped' if flip else ''}, " + ", ".join(f"{k} {v:g}" for k, v in now.items()) + "".join(f"\n{n}" for n in notes)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("film", type=Path)
    parser.add_argument("words", nargs="*")
    args = parser.parse_args()
    if str(args.film) == "moves":
        ready = templates.catalog()
        return print("\n".join(f"{n:11s} {m['formula']}" for n, m in ready.items()) if ready else "\n".join(MOVES))
    if not args.words:
        parser.error("which shot?")
    from aov.scene.film_edit import save
    film, stages = json.loads(args.film.read_text(encoding="utf-8")), {}

    def stage_of(shot):
        glb = Path(film.get("folder", ".")).expanduser() / f"{shot.get('clip')}.glb"
        if glb not in stages:
            stages[glb] = Stage(glb) if glb.exists() else None
        return stages[glb]
    try:
        shots, said = change(film, args.words, stage_of)
    except (ValueError, KeyError) as problem:
        parser.exit(1, f"{parser.prog}: {problem}\n")
    if shots != film["shots"]:
        old, film["shots"] = film["shots"], shots
        save(args.film, laid(film, old, shots))
    print(said)


__all__ = ["add", "angle_of", "called", "drop", "go", "join", "laid", "linked", "match", "middle", "move_of", "moving", "posed", "shifted", "slice_", "split", "told", "whole"]
if __name__ == "__main__":
    main()

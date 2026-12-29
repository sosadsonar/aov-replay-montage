"""Ready-made camera moves for a shot: orbit, crane, dolly zoom, tripod ... Their formulas belong to the skill (camera-movements/moves.json, camera_moves.py).

A shot keeps {"move": {"name", "amount", "flip", "pose"}} beside its rows: the framing the move goes round, so that it can be made again when the framing, the
amount or the length of the shot changes. The rows stay what the camera does; who changes one of them by hand has a way of his own, and "move" goes.
Some moves bring an angle of their own along (beside the hero, before him, straight above, through his eyes): "was" keeps the framing and the line it was counted from
before that, for the move that is chosen next.
"""
import copy

import numpy as np

from aov.studio.stage import EXTRA, KEYS, LIMITS, LOOK, VALUES, clock

PLAIN = "still", "in", "out", "left", "right", "up", "down"      # camera.py makes these itself, also without the skill


BEST = {"top": ("in", "up", "overhead", "truck", "crash_zoom"), "side": ("orbit", "in", "crane", "tracking", "dolly_zoom"), "close": ("in", "orbit", "handheld", "leading", "rack_focus")}
GROUPS = {"near": ("in", "out", "zoom", "crash_zoom", "dolly_zoom"), "round": ("left", "right", "orbit", "helix", "up", "down", "crane", "pedestal", "swoop", "aerial", "overhead"),
          "follow": ("tripod", "tracking", "leading", "truck", "pan", "tilt", "pov")}      # all others are special


def tool():
    """camera_moves.py of the skill, or None when the skill is not there or is an older one."""
    from aov.scene.film_post import tool as script
    try:
        return script("camera_moves")
    except SystemExit:
        return None


def catalog():
    """{name: what moves.json says of it}; empty without the skill."""
    found = tool()
    return found.catalog()["moves"] if found else {}


def view(pose):
    """How the skill calls a framing: top, side or close."""
    return "top" if pose["pitch"] >= 30 else "close" if pose["distance"] < 4.6 else "side"


def landing(shot):
    """When a crash zoom lands, 0..1 of the shot: at its last kill or hit; None when nobody noted one."""
    a, b = shot["span"]
    inside = [h[0] for h in shot.get("hits", ()) if a < h[0] < b]
    return (inside[-1] - a) / (b - a) if inside else None


LINE = "facing", "toward"                 # what the yaw of a row may count from
EYES = "eyes", *LOOK                      # what makes a camera one in somebody's eyes
OWN = *EYES, "rack", "focus", "fstop"     # what a move puts into the rows, besides numbers, and takes away again


def framed(shot):
    """The framing the camera goes round now: what was kept, else the middle of its way."""
    if shot.get("move"):
        return dict(shot["move"]["pose"])
    from aov.studio.camera import middle
    return middle(shot["camera"])


def before(shot):
    """(framing, line its yaw is counted from) a new move starts from: that of before, when the one there is brought its own."""
    was = shot.get("move", {}).get("was")
    return (dict(was["pose"]), dict(was["line"])) if was else (framed(shot), {k: shot["camera"][0][k] for k in LINE if k in shot["camera"][0]})


def head_of(shot, line=None):
    """What every row of the shot says besides its numbers."""
    row = {k: copy.deepcopy(v) for k, v in shot["camera"][0].items() if k not in (*KEYS, *EXTRA, *OWN, "at", *(LINE if line is not None else ()))}
    return {**row, **(line or {})}


def other(shot, stage, pose):
    """The hero a focus can go to from the one who is looked at: the opponent, else whoever in the picture is most nearer or farther. None: nobody."""
    row, (a, b) = shot["camera"][0], shot["span"]
    time, far = clock.scene_time(shot["camera"], (a + b) / 2), lambda spot: float(np.linalg.norm(spot - pose["place"]))
    own, seen = far(stage.place(row["on"][0], time)), {}
    for name in stage.ways:
        x, y, deep = stage.seen(pose, stage.place(name, time) + (0, 1.2, 0), 16 / 9)
        if name != row["on"][0] and x is not None and .04 < x < .96 and .02 < y < .98 and 1 < deep < 40:
            seen[name] = abs(1 / own - 1 / far(stage.place(name, time)))
    best = max(seen, key=seen.get, default=None)
    return row["toward"] if row.get("toward") in seen and seen[row["toward"]] > .02 else best if best and seen[best] > .02 else None


def made(shot, name, stage=None, amount=None, flip=False, pose=None, line=None):
    """(rows, what the skill says about it) of a move for this shot; pose: with the angle the move brings along already in it."""
    skill = tool()
    if not skill:
        raise ValueError("camera_moves.py not found: this move needs the skill (github.com/sosadsonar/skill-builder), 2026-12 or newer")
    (a, b), head, pose = shot["span"], head_of(shot, line), pose or framed(shot)
    say = skill.catalog()["moves"].get(name, {})
    turn = stage.turn([{**head, "at": a}, {**head, "at": b}]) if stage else 0.0
    more, names = {}, None

    def subject(w):
        x, y, z = stage.spot(head["on"], clock.scene_time(shot["camera"], a + (b - a) * w))
        return [float(x), float(-z), float(y)]
    if name == "rack_focus":
        if not stage:
            raise ValueError(SCENE)
        view_, time = stage.pose([{**head, "at": a, **pose}], (a + b) / 2), clock.scene_time(shot["camera"], (a + b) / 2)
        kept = next((r["focus"] for r in shot["camera"] if r.get("rack") and r["focus"] != head["on"][0]), None)     # the same two, however the framing changes
        names = [head["on"][0], kept or other(shot, stage, view_)]
        if names[1] is None:
            raise ValueError(NOBODY)
        more["focus"] = [float(np.linalg.norm(stage.place(n, time) + (0, 1.2, 0) - view_["place"])) for n in names]
    out = skill.make(name, pose, amount, flip, b - a, landing(shot), turn, subject if stage else None, {k: LIMITS[k] for k in ("fov", "distance", "pitch", "lift")}, framed=True, **more)
    used, rows = [k for k in EXTRA if any(abs(r[k]) > .005 for r in out["rows"])], []
    for k, r in enumerate(out["rows"]):
        row = {**copy.deepcopy(head), "at": round(a + (b - a) * r["w"], 3), **{q: round(float(r[q]), 2) for q in (*KEYS, *used)}}
        if names:                                        # by name: the focus follows whoever walks
            row.update(focus=names[(k > 1) != bool(flip)], fstop=r["fstop"], rack=True)
        if say.get("eyes"):
            row["eyes"] = head["on"][0]
        rows.append(row)
    return rows, out["notes"]


NOBODY = "nobody else is in the picture nearer or farther away: a change of focus needs two"
SCENE = "a change of focus needs the 3D scene of the fight: it has to know how far away both are"
BOUND = "tripod", "rack_focus"            # cannot be reckoned without the scene


def put(shot, name, stage=None, amount=None, flip=False, pose=None):
    """Gives a shot a move; returns what the skill says about it. pose: the framing to go round, when it is the same move again."""
    skill, now, say = tool(), shot.get("move", {}), catalog().get(name, {})
    amount = round(say.get("usual", .35) if amount is None else min(max(float(amount), 0.0), 1.0), 3)
    was, line = now.get("was"), None
    if pose is None and now.get("name") == name:         # only more or less of it, or the other way round
        pose = framed(shot)
        if "facing" in say and "flip" in say and bool(flip) != now["flip"]:
            pose["yaw"] = -pose["yaw"]
    elif pose is None:
        pose, line = before(shot)
        own = skill.framing(name, {**{k: 0.0 for k in EXTRA}, **pose}, flip) if skill else pose
        was = {"pose": pose, "line": line} if say.get("eyes") or "facing" in say or any(abs(own[k] - pose[k]) > .01 for k in KEYS) else None
        pose, line = own, {"facing": True} if "facing" in say else line
    shot["camera"], notes = made(shot, name, stage, amount, flip, pose, line)
    kept = {k: round(float(pose.get(k, VALUES[k])), 2) for k in (*KEYS, *(k for k in EXTRA if abs(pose.get(k, 0)) > .005))}
    shot["move"] = {"name": name, "amount": amount, "flip": bool(flip), "pose": kept, **({"was": was} if was else {})}
    if say.get("eyes"):
        look(shot, **(now.get("look", {}) if now.get("name") == name else {}))
    if len(shot["camera"]) > 2:
        shot["path"] = "smooth"
    else:
        shot.pop("path", None)
    return notes


def again(shot, stage=None, pose=None):
    """The move of a shot once more, after its framing or its length has changed. Without the skill its rows stay as they are."""
    now = shot["move"]
    if tool() and (stage or now["name"] not in BOUND):
        put(shot, now["name"], stage, now["amount"], now["flip"], pose or now["pose"])


def still(shot):
    """Two rows that stand on the framing of the move."""
    return [{**head_of(shot), "at": at, **framed(shot)} for at in shot["span"]]


def look(shot, **say):
    """Turns the head of a camera in somebody's eyes: turn degrees to its right, nod degrees up; for the whole shot."""
    now = {**{k: 0.0 for k in LOOK}, **shot["move"].get("look", {}), **say}
    now = {k: round(min(max(float(now[k]), low), high), 1) for k, (low, high) in LOOK.items()}
    shot["move"]["look"] = now
    for row in shot["camera"]:
        row.update(now)


def by_hand(shot):
    """The way of a camera was changed by hand: it belongs to no ready-made move any more, and it cannot stay in anybody's eyes, where its numbers say nothing."""
    shot.pop("move", None)
    for row in shot["camera"]:
        for key in EYES:
            row.pop(key, None)


def healed(shot):
    """A shot through somebody's eyes that has lost its move, as older versions left it when its path was drawn or it was cut, gets it back."""
    rows = shot.get("camera") or []
    eyes = {r.get("eyes") for r in rows}
    if shot.get("move") or len(rows) < 2 or "span" not in shot or len(eyes) != 1 or not isinstance(rows[0].get("eyes"), str) or any(r.get("cut") for r in rows):
        return shot
    from aov.studio.camera import middle
    hero, first, last = rows[0]["eyes"], rows[0], rows[-1]
    pose, line = middle(rows), {k: first[k] for k in LINE if k in first}
    for row in rows:
        row["on"] = [hero, *(n for n in row.get("on", ()) if n != hero)]
    shot["camera"] = [first, last]
    shot["move"] = {"name": "pov", "amount": 0, "flip": False, "pose": pose, "was": {"pose": {**pose, "fov": min(pose["fov"], 50.0)}, "line": line}}
    shot.pop("path", None)
    look(shot, **{k: first[k] for k in LOOK if k in first})
    return shot


def off(shot):
    """Takes the move away; the camera stands where it stood before, or where the move went round."""
    pose, line = before(shot)
    shot["camera"] = [{**head_of(shot, line), "at": at, **pose} for at in shot["span"]]
    for key in ("move", "path"):
        shot.pop(key, None)


def carried(shot, rows):
    """The same move from another place: what aim.py did to its rows is done to its framing."""
    first, now, pose = shot["camera"][-1], rows[-1], shot["move"]["pose"]
    pose = {**pose, "yaw": pose["yaw"] + now["yaw"] - first["yaw"], "pitch": pose["pitch"] + now["pitch"] - first["pitch"], "distance": pose["distance"] * now["distance"] / first["distance"]}
    pose["yaw"] -= 360 * round(pose["yaw"] / 360)
    return {k: min(max(v, LIMITS[k][0]), LIMITS[k][1]) if k in LIMITS else v for k, v in pose.items()}

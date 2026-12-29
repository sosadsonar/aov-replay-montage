"""Who may be seen: bodies and effects of heroes that a side cannot see are left out, by the game's own answer.

    "sight": "all"                                         in film.json or in one shot: everybody is shown (the default)
    "sight": "ours"                                        only what the side of the film's hero sees; "theirs": the other side
    "sight": {"see": "ours", "but": [[367.0, 368.5, "all"]]}       match seconds in which something else holds

The record of the match holds HorizonMarker.IsVisibleFor for every hero five times a second (aov/native/battle.py). A change needs a new bake and
a new render, because a body that is missing cannot be painted in later. Fog, which only covers, is film_fog.py.
"""
import numpy as np

from aov.replay.replay_motion import TICK

SHORT = .3                                # seconds: nobody appears or vanishes for less
BODY_STAYS = 3.0                          # seconds a fallen hero is still shown


def see_at(say, second):
    if isinstance(say, dict):
        return next((what for a, b, what in say.get("but", ()) if a <= second < b), say.get("see", "all"))
    return say or "all"


def spans(on, times):
    """[[from, to]] of the seconds in which on holds; gaps and pieces shorter than SHORT go."""
    out = []
    for k, now in enumerate(on):
        if now:
            end = times[k + 1] if k + 1 < len(times) else times[k] + times[-1] - times[-2]
            if out and times[k] - out[-1][1] < SHORT:
                out[-1][1] = end
            else:
                out.append([times[k], end])
    return [[round(float(a), 3), round(float(b), 3)] for a, b in out if b - a >= SHORT]


def unseen(film, shot, track, roster):
    """{name: {"id": object id, "when": [[from, to]]}} of the heroes that are to be left out during a shot."""
    from aov.scene.health_bars import hero_names, own_hero
    say = shot.get("sight", film.get("sight", "all"))
    if say == "all" or "span" not in shot:
        return {}
    record = track.record
    if not record.get("sight"):
        raise SystemExit(f"the record of this match does not say who sees whom: play it again with python -m aov.native.battle {film['match']}")
    names, hero = hero_names(roster), own_hero(film)
    ours, (a, b) = roster[names.index(hero)]["bCamp"], shot["span"]
    frames = np.array(sorted(record["sight"]))
    frames = frames[(frames * TICK >= a - 1) & (frames * TICK <= b + 1)]
    times, back, out = frames * TICK, {column: key for key, column in track.index.items()}, {}
    fallen = [(d["frame"] * TICK, d["victim"]) for d in record["deaths"]]
    for i, name in enumerate(names):
        mine, on = roster[i]["bCamp"] == ours, []
        for frame, second in zip(frames, times):
            eyes = see_at(say, second)
            seen = record["sight"][int(frame)][track.order[i]] & 1
            dead = any(0 <= second - t < BODY_STAYS and who == back[i] for t, who in fallen)
            on.append(not seen and not dead and (eyes == "ours" and not mine or eyes == "theirs" and mine))
        found = spans(on, times)
        if found:
            out[name] = {"id": int(back[i]), "when": found}
    return out

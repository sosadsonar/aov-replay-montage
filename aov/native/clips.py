"""Which animation clip a body shows at every moment, from the events the game sent to its view.

The rules are those of AnimPlayComponent (decompiled): an actor keeps a list of running animations sorted by layer; the
top one shows. A new one replaces any of the same layer. When the top one is stopped by its event, or a clip that does
not loop has ended, it is dropped and the one below starts again. At the bottom stand Run and Idle, which follow whether
the actor walks; ChangeAnimDuration swaps their names while it runs, and the walking clip plays as fast as the actor
walks. segments() returns the timeline HeroRig.pose_tracks plays.
"""
import bisect

import numpy as np

from aov.replay.replay_motion import TICK

KINDS = ("PlayAnimDuration", "PlayAnimationTick", "ChangeAnimDuration", "PlayAnimation")
BASE_FADE = 0.15                          # between Run and Idle when the actor's own tables name no time
SMOOTH = 3                                # frames either side: steps of 66 ms make a noisy speed


class _Playing:
    def __init__(self, name, layer, fade, loop, speed, row=None, out=None):
        self.name, self.layer, self.fade, self.loop, self.speed, self.row, self.out = name, layer, fade, loop, speed, row, out
        self.stopped = False


def pace(position, dead=None):
    """Walking speed per frame (map units a second), teleports left out."""
    step = np.r_[0, np.linalg.norm(np.diff(position, axis=0), axis=1)] / TICK
    step[step > 30] = 0
    kernel = np.ones(2 * SMOOTH + 1)
    weight = np.convolve(np.ones(len(step)), kernel, "same")
    return np.convolve(step, kernel, "same") / weight


def segments(rows, statics, clips, moving, speed, facing, heading, window, *, base_speed=3.6, run_factor=1.0, info=None,
             first_tick=0, alias=None, dead=None):
    """[{clip, start, end, fade, loop, speed, offset, warp, source}] inside the window (seconds of the match).

    rows: the actor's events of KINDS; clips: {name: Clip} of its rig; moving, speed, facing, heading: per match frame
    from first_tick on (degrees for the last two), dead likewise: coming back to life ends whatever played; alias: animator state name -> clip name.
    """
    info, alias = info or {}, alias or {}
    fade_all = float(info.get("GlobalFadeTime") or 0)
    special = {(r.get("PreAnim"), r.get("NextAnim")): float(r.get("BlendTime", 0)) for r in info.get("SpecialFadeTimes") or [] if r}
    known = lambda name: alias.get(name, name) if alias.get(name, name) in clips else None
    last = first_tick + len(moving) - 1
    starts, ends = {}, {}
    for row in rows:
        begin = max(row["frame"], first_tick)
        if row["frame"] > last or row["end"] is not None and row["end"] < first_tick:
            continue
        starts.setdefault(begin, []).append(row)
        if row["end"] is not None:
            ends.setdefault(row["end"], []).append(row)
    playing, changes, out = [], [], []

    def base_name():
        name, change = "Run" if moving[tick - first_tick] else "Idle", None
        for row in changes:                              # the last one that fits wins
            data = statics[row["data"]]
            if data.get("originalAnimName") != name:
                continue
            new = data.get("changedAnimName")
            if data.get("bChangeRunAnimation"):
                angle = (facing[tick - first_tick] - heading[tick - first_tick]) % 360
                new = next((data[f"runAnimName{k}"] for k in range(1, 5) if data.get(f"runAnimName{k}")
                            and within(angle, data.get(f"startDegree{k}", 0), data.get(f"endDegree{k}", 0))), None)
            if new and known(new):
                change = row, known(new)
        return name, change

    def show(item, start_fade):
        """Put a clip on screen from now on."""
        now = tick * TICK
        if item is None:
            name, change = base_name()
            clip = change[1] if change else known(name) or known("Idle")
            factor, walks = run_factor, name == "Run"
            fade = start_fade
            if change:
                data = statics[change[0]["data"]]
                if data.get("bChangeRunAnimBaseSpeed"):
                    factor = data.get("runAnimBaseSpeed", 1.0)
                elif walks:
                    factor = None                        # plays at its own speed
                fade = data.get("fadeInBlendTime", fade) if fade is None else fade
            item = _Playing(clip, 0, BASE_FADE if fade is None else fade, True, 1.0)
            item.rate = factor if walks else None
            source = name
        else:
            source = item.row["action"].rsplit("/", 1)[-1]
            item.rate = None
        if item.name is None:
            return
        fade = item.fade if start_fade is None else start_fade
        if out:
            same = out[-1]["clip"] == item.name and out[-1]["loop"] and item.loop
            if same and out[-1]["source"] == source and out[-1]["rate"] == item.rate:
                return
            out[-1]["end"] = now
            fade = fade_all or special.get((out[-1]["clip"], item.name), fade)
        out.append({"clip": item.name, "start": now, "end": None, "fade": fade, "offset": 0.0, "speed": item.speed,
                    "loop": item.loop, "rate": item.rate, "source": source})
    tick = first_tick
    show(None, 0.0)
    shown = None
    for tick in range(first_tick, last + 1):
        now, back = tick * TICK, None
        if dead is not None and tick > first_tick and dead[tick - 1 - first_tick] and not dead[tick - first_tick]:
            playing = []
        for row in ends.get(tick, ()):
            if row in changes:
                changes.remove(row)
                back = statics[row["data"]].get("fadeOutBlendTime", back)
            for item in playing:
                if item.row is row:
                    item.stopped = True
        for row in starts.get(tick, ()):
            data = statics[row["data"]]
            if row["kind"] == "ChangeAnimDuration":
                changes.append(row)
                continue
            if row["kind"] == "PlayAnimation":           # asked by the battle logic itself: Born, Dead, Rest, Run, Idle
                for item in playing:
                    item.stopped |= item.row["kind"] == "PlayAnimation"
                if data["clipName"] in ("Run", "Idle"):
                    continue                             # the base follows the motion
            name = known(data.get("clipName"))
            if name is None or row["end"] is not None and row["end"] <= tick:
                continue
            layer = data.get("layer", 0) * 10 + data.get("subLayer", 0)
            top = playing[-1] if playing else None
            if data.get("bDontReplaceSameAnim") and top and top.name == name and top.layer == layer:
                top.row, top.stopped = row, False
                continue
            fade = data.get("crossFadeTime", 0.0)
            if row["kind"] == "PlayAnimDuration":
                loop, speed_now = bool(data.get("bLoop")), 1.0
                if not loop:
                    length = min(data.get("endTime", 1e9), clips[name].duration) - data.get("startTime", 0)
                    speed_now = length / max(data["Length"] / 1000, 1e-3)
                if data.get("applyActionSpeed"):
                    speed_now *= row["speed"]
                speed_now *= data.get("animSpeedRate", 1.0)
                leave = data.get("fadeOutTime", 0.0) if data.get("bUseFadeOutTime") else None
            else:
                loop, speed_now, leave = bool(data.get("loop") or data.get("bLoop")), data.get("playSpeed", 1.0), None
            item = _Playing(name, layer, fade, loop, speed_now, row, leave)
            item.ends = now + clips[name].duration / max(abs(speed_now), 1e-3) if not loop else float("inf")
            playing = [p for p in playing if p.layer != layer] + [item]
            playing.sort(key=lambda p: p.layer)
            if playing[-1] is item:
                show(item, None)
                shown = item
        while playing and (playing[-1].stopped or playing[-1].ends <= now and playing[-1].name not in HOLD):
            gone = playing.pop()
            back = gone.out if gone.out is not None else gone.fade
        top = playing[-1] if playing else None
        if top is not shown or top is None:
            show(top, back)
            shown = top
    # Walking clips run as fast as the feet must: speed / the hero's base speed x the skin's own factor.
    clock = np.arange(first_tick, last + 2) * TICK
    run = np.r_[speed, speed[-1:]] / base_speed
    t0, t1 = window
    found = []
    for seg in out:
        seg["end"] = seg["end"] if seg["end"] is not None else max(t1, seg["start"]) + 1
        if seg["end"] <= t0 or seg["start"] >= t1 or seg["end"] <= seg["start"]:
            continue
        factor = seg.pop("rate")
        if factor is not None:
            walked = np.r_[0, np.cumsum((run[1:] + run[:-1]) / 2 * TICK)] * factor
            k = bisect.bisect_left(clock, seg["start"] - 1e-6)
            seg["warp"] = (clock - t0, walked - walked[min(k, len(walked) - 1)])
        if seg["start"] < t0:
            seg["offset"] += (t0 - seg["start"]) * seg["speed"]
            seg["start"], seg["fade"] = t0, 0.0
        seg["end"] = min(seg["end"], t1) - t0
        seg["start"] -= t0
        found.append(seg)
    return found


HOLD = ("Dead", "Death", "Die")           # the pose of the dead stays


def within(angle, start, end):
    return start <= angle <= end if start <= end else angle >= start or angle <= end


def node_states(rows, statics, names, ticks):
    """{node path: per frame 1 switched on, -1 switched off, 0 not spoken of}; names: the transform paths of the rig."""
    found = {}
    for row in rows:
        data = statics[row["data"]]
        if row["kind"] not in ("SetActorVisibilityTick", "SetActorNodeActiveDuration", "SetActorNodeActiveTick") or not data.get("node"):
            continue
        shown = bool(data.get("visible") or data.get("enabled"))
        node = data["node"]
        paths = [p for p in names if p == node or p.endswith("/" + node) or data.get("fuzzyMatching") and node in p.rsplit("/", 1)[-1]]
        for path in paths:
            state = found.setdefault(path, np.zeros(ticks, np.int8))
            stop = ticks if row["end"] is None else row["end"]
            state[row["frame"]:stop] = 1 if shown else -1
            if row["kind"].endswith("Duration") and stop < ticks:
                state[stop:] = -1 if shown else 1
    return found


def hidden_nodes(rows, statics, names, ticks):
    """{node path: mask over the frames} of parts the game hides."""
    return {path: state < 0 for path, state in node_states(rows, statics, names, ticks).items() if (state < 0).any()}


def model_hidden(rows, statics, ticks):
    """Mask of the frames in which the whole body is hidden."""
    mask = np.zeros(ticks, bool)
    for row in rows:
        if row["kind"] == "HideActorModelDuration":
            mask[row["frame"]:row["end"] if row["end"] is not None else ticks] = True
        elif row["kind"] == "SetActorVisibilityTick" and not statics[row["data"]].get("node"):
            mask[row["frame"]:] = not statics[row["data"]].get("visible")
    return mask


def bodies(rows, statics, ticks):
    """[(first frame, end frame, resource path or None)]: the models an actor wears, None being its own."""
    worn = [None] * ticks
    for row in rows:                                     # for good, until the next one
        if row["kind"] == "ChangeActorMeshTick":
            worn[row["frame"]:] = [statics[row["data"]].get("prefabName")] * (ticks - row["frame"])
    for row in rows:
        if row["kind"] == "ChangeActorMeshDuration":
            stop = min(ticks, row["end"] if row["end"] is not None else ticks)
            worn[row["frame"]:stop] = [statics[row["data"]].get("prefabName")] * (stop - row["frame"])
    out, first = [], 0
    for k in range(1, ticks + 1):
        if k == ticks or worn[k] != worn[first]:
            out.append((first, k, worn[first]))
            first = k
    return out

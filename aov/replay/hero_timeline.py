"""Turn one hero's replay commands into an animation clip timeline and facing track.

Inputs are the decoded replay commands (replay_decode), the hero's action table
(hero_model.action_clips) and its decoded clips. The rules are an explicit
approximation of the game's behaviour, because the replay stores inputs only:

* move_direction starts or steers movement; stop_move / invoke_stop_move end it.
  Movement plays Run, standing plays Idle.
* Hero skills: skill_id = hero * 100 + slot * 10 + variant, with slot 1, 2, 3
  mapped to the S1, S2 and U1 actions (cross-checked against ids inside Elsu's
  action XML: A1 switches to 19601, S1 spawns bullet 19610, S2 uses 1962xx).
  Summoner, item and recall skills (other ids) do not change the body clip.
* Basic attack presses (start_code 1 or 2) form a streak while presses arrive
  within ATTACK_STREAK seconds. A standing hero fires one attack every
  attack_interval seconds of the streak, alternating A1 and A2 (A1's action
  switches the basic attack to 19601, A2's back to 19600).
* An action holds its clip until its first projectile/hit event ("commit");
  after that, movement cancels it. A recorded skill always starts and replaces
  the current clip.
* Cross-fade times come from each action's PlayAnimDuration event and the
  actor's SpecialFadeTimes; other transitions use the actor's CrossFadeTime or
  0.1 s.
"""
import math

ATTACK_STREAK = 0.5
SKILL_ACTIONS = {1: "S1", 2: "S2", 3: "U1"}


def actor_commands(replay_data, start, actor_id, alignment):
    from aov.replay.replay_decode import frames
    rows = []
    period = alignment["frame_period_ms"]
    zero = alignment["video_zero_frame_clock_ms"]
    for frame in frames(replay_data, start, typed=True):
        time = (frame["frame"] * period - zero) / 1000
        for command in frame["commands"]:
            if command.get("actor_id") != actor_id:
                continue
            decoded = command.get("decoded") or {}
            if "name" in decoded:
                rows.append((time, decoded["name"], decoded.get("fields", {})))
    return rows, period / 1000


def skill_action(hero_id, skill_id, actions):
    if skill_id // 100 != hero_id:
        return None
    action = SKILL_ACTIONS.get((skill_id // 10) % 10)
    return action if action in actions else None


def build(commands, step, hero_id, actions, clips, info, window, attack_interval=1.0):
    """Return (segments, facing) in seconds relative to window[0].

    segments: [{clip, start, end, fade, offset, speed, source}] covering window.
    facing:   [(time, degrees)] in the replay's movement-angle convention.
    """
    t0, t1 = window
    default_fade = float(info.get("CrossFadeTime") or info.get("GlobalFadeTime") or 0.1)
    special = {(row.get("PreAnim"), row.get("NextAnim")): float(row.get("BlendTime", default_fade))
               for row in info.get("SpecialFadeTimes") or [] if row}

    by_time = {}
    for time, name, fields in commands:
        by_time.setdefault(round(time / step), []).append((name, fields))
    first = min(by_time) if by_time else round(t0 / step)
    last = round(t1 / step) + 1

    moving, heading = False, None
    last_press = -math.inf
    next_attack = "A1"
    action = None  # dict(name, clip, start, commit, end, fade)
    segments, facing = [], []

    def clip_for(name):
        row = actions.get(name)
        return row["clip"] if row and row["clip"] in clips else None

    def emit(clip, time, fade, source):
        if segments and segments[-1]["clip"] == clip and source in ("Idle", "Run") \
                and segments[-1]["source"] == source:
            return
        if segments:
            segments[-1]["end"] = time
            fade = special.get((segments[-1]["clip"], clip), fade)
        segments.append({"clip": clip, "start": time, "end": None, "fade": fade,
                         "offset": 0.0, "speed": 1.0, "source": source})

    for tick in range(first, last + 1):
        now = tick * step
        skill_started = False
        for name, fields in by_time.get(tick, []):
            if name == "move_direction":
                moving, heading = True, fields["degrees"]
            elif name in ("stop_move", "invoke_stop_move"):
                moving = False
            elif name == "basic_attack" and fields.get("start_code") in (1, 2):
                last_press = now
            elif name in ("directional_skill", "targeted_skill", "position_skill"):
                act = skill_action(hero_id, fields["skill_id"], actions)
                # A recorded skill command was accepted by the game, so it
                # always starts, replacing whatever the body was playing.
                if act and clip_for(act):
                    row = actions[act]
                    action = {"name": act, "clip": row["clip"], "start": now, "skill": True,
                              "commit": now + row["commit"], "end": now + row["length"]}
                    if name == "directional_skill":
                        heading = fields["degrees"]
                    emit(row["clip"], now, row["cross_fade"], act)
                    skill_started = True
            elif name == "skill_indicator_direction" and not moving:
                heading = fields["degrees"]
        if heading is not None:
            facing.append((now, heading))
        if skill_started:
            continue
        if action and (now >= action["end"] or (moving and now >= action["commit"])):
            action = None
        streak = now - last_press <= ATTACK_STREAK
        if not moving and streak and clip_for(next_attack) and (
                action is None or (not action["skill"] and now >= action["start"] + attack_interval)):
            row = actions[next_attack]
            action = {"name": next_attack, "clip": row["clip"], "start": now, "skill": False,
                      "commit": now + min(row["commit"], attack_interval), "end": now + row["length"]}
            emit(row["clip"], now, row["cross_fade"], next_attack)
            next_attack = "A2" if next_attack == "A1" and clip_for("A2") else "A1"
            continue
        if action is None:
            emit("Run" if moving else "Idle", now, default_fade, "Run" if moving else "Idle")

    if not segments:
        segments.append({"clip": "Idle", "start": t0, "end": None, "fade": 0.0,
                         "offset": 0.0, "speed": 1.0, "source": "Idle"})
    segments[-1]["end"] = max(t1, segments[-1]["start"]) + 1
    # Clip to the window and rebase times.
    window_segments = []
    for seg in segments:
        if seg["end"] <= t0 or seg["start"] >= t1:
            continue
        row = dict(seg)
        if row["start"] < t0:
            row["offset"] += (t0 - row["start"]) * row["speed"]
            row["start"], row["fade"] = t0, 0.0
        row["end"] = min(row["end"], t1)
        row["start"] -= t0
        row["end"] -= t0
        window_segments.append(row)
    facing = [(time - t0, deg) for time, deg in facing if t0 - 1 <= time <= t1 + 1]
    return window_segments, facing


def facing_track(facing, times, turn_rate=720.0):
    """Sample heading degrees at times with a turn-rate limit (degrees per second)."""
    if not facing:
        return [None] * len(times)
    out, index, current, previous = [], 0, facing[0][1], times[0]
    for time in times:
        while index + 1 < len(facing) and facing[index + 1][0] <= time:
            index += 1
        target = facing[index][1] if facing[index][0] <= time else facing[0][1]
        delta = (target - current + 180) % 360 - 180
        limit = turn_rate * max(time - previous, 0)
        current += max(-limit, min(limit, delta))
        previous = time
        out.append(current)
    return out


def summarize(segments):
    usage = {}
    for seg in segments:
        usage.setdefault(seg["source"], [0, 0.0])
        usage[seg["source"]][0] += 1
        usage[seg["source"]][1] += seg["end"] - seg["start"]
    return {k: {"count": n, "seconds": round(s, 3)} for k, (n, s) in sorted(usage.items())}


DEATH_CLIPS = ("Dead", "Death", "Die", "Dead1")
RECALL_CLIPS = ("Home", "Back")


def segments_from_states(states, step, actions, clips, info, window):
    """Clip timeline from simulator states (game_sim.Simulation.state per tick).

    States: idle, run, attack:<n>, skill:<action>:<start tick>[:<playing speed>], surf, recall,
    dead. Attacks alternate A1/A2; a skill plays the clip of the action named by
    the skill table; recall plays Home and death plays the rig's death clip when
    the rig has them (otherwise Idle).
    """
    t0, t1 = window
    default_fade = float(info.get("CrossFadeTime") or info.get("GlobalFadeTime") or 0.1)
    special = {(row.get("PreAnim"), row.get("NextAnim")): float(row.get("BlendTime", default_fade))
               for row in info.get("SpecialFadeTimes") or [] if row}

    lower = {k.lower(): k for k in actions}

    def find_action(name):
        """Action row for name, tolerating variants: exact, case-insensitive,
        ex<name>, then the shortest action that starts with name (S1 -> S1B0)."""
        for key in (name, lower.get(name.lower()), lower.get("ex" + name.lower())):
            if key in actions and actions[key]["clip"] in clips:
                return actions[key]
        near = sorted((k for k in actions if k.lower().startswith(name.lower())
                       and actions[k]["clip"] in clips), key=len)
        return actions[near[0]] if near else None

    def action_clip(name):
        row = find_action(name)
        return (row["clip"], row["cross_fade"]) if row else (None, default_fade)

    def first(names):
        return next((n for n in names if n in clips), "Idle")

    def guess(name):
        """Clip for an action with no usable XML (the unresolved 22 4A 67 00
        members, or variants such as S11, S21_test, U11): A<n> -> Atk<n>,
        S<n>* -> Spell<n>*, U* -> Spell3*."""
        prefix = {"A": "Atk", "S": "Spell", "U": "Spell"}.get(name[:1])
        digit = name[1:2]
        if prefix is None or not digit.isdigit():
            return None
        number = "3" if name[0] == "U" else digit
        stem = f"{prefix}{number}"
        candidates = sorted(c for c in clips if c == stem or c.startswith(stem + "_"))
        return candidates[0] if candidates else None

    # Basic attacks cycle through every combo step the rig has (A1..A3; later A<n> are special attacks).
    combo = [f"A{n}" for n in range(1, 4) if action_clip(f"A{n}")[0] or guess(f"A{n}")]
    combo = combo or ["A1"]

    segments, previous, next_attack = [], None, combo[0]
    for k, state in enumerate(states):
        if state == previous:
            continue
        previous = state
        now = k * step
        kind, _, rest = state.partition(":")
        clip, fade, source, speed = None, default_fade, kind, 1.0
        if kind == "attack":
            clip, fade = action_clip(next_attack)
            clip = clip or guess(next_attack) or action_clip("A1")[0] or guess("A1")
            source = next_attack
            next_attack = combo[(combo.index(next_attack) + 1) % len(combo)] if next_attack in combo else combo[0]
        elif kind == "skill":
            source, *more = rest.split(":")
            speed = float(more[1]) if len(more) > 1 else 1.0
            clip, fade = action_clip(source)
            clip = clip or guess(source)
        elif kind == "run":
            clip = "Run" if "Run" in clips else "Idle"
            source = "Run"
        elif kind == "recall":
            clip = first(RECALL_CLIPS)
        elif kind == "dead":
            clip = first(DEATH_CLIPS)
        clip = clip or "Idle"
        if source in ("idle", "surf"):
            source = "Idle"
        if segments and segments[-1]["clip"] == clip and source in ("Idle", "Run", "recall", "dead") \
                and segments[-1]["source"] == source:
            continue
        if segments:
            segments[-1]["end"] = now
            fade = special.get((segments[-1]["clip"], clip), fade)
        segments.append({"clip": clip, "start": now, "end": None, "fade": fade,
                         "offset": 0.0, "speed": speed, "source": source})
    if not segments:
        segments.append({"clip": "Idle", "start": t0, "end": None, "fade": 0.0,
                         "offset": 0.0, "speed": 1.0, "source": "Idle"})
    segments[-1]["end"] = max(t1, segments[-1]["start"]) + 1
    out = []
    for seg in segments:
        if seg["end"] <= t0 or seg["start"] >= t1:
            continue
        row = dict(seg)
        if row["start"] < t0:
            row["offset"] += (t0 - row["start"]) * row["speed"]
            row["start"], row["fade"] = t0, 0.0
        row["end"] = min(row["end"], t1)
        row["start"] -= t0
        row["end"] -= t0
        out.append(row)
    return out

"""The match's own sounds for a clip: every sound event the game's battle code raised, resolved and mixed as Wwise would.

    sounds = collect(record, index, start, seconds, focus, skins, seed)     what plays when, from whom and where
    mix(sounds, index, seconds, listener, clock) -> {stem: [n, 2] floats}   "focus", "others", "voices", "announcer"
    python -m aov.scene.match_sound <match> <sound file> --start 297 --seconds 12 --focus 132 [--times pictures/times.json]

Names follow the game (PlayHeroSoundUtility.PlayBattleSound): the watched player's own hero plays the event itself, all
others its "_Down" version; an event with the skin switch plays "<name>_Skin<skin id>" where a bank has it.
Containers, delays, volumes, pitch and the fall-off with distance come from the sound banks. Left out: volumes the game
changes at run time (RTPC, mixer buses) and the random spread of volume and pitch. Which take a random container plays
is drawn here, not taken from the match.
"""
import argparse
import functools
import json
from pathlib import Path
import random
import subprocess
import wave

import numpy as np

from aov import paths
from aov.replay import multi_kill
from aov.replay.replay_motion import TICK
from aov.scene import wem
from aov.scene.wwise_index import PITCH, VOLUME, Index, fnv1

RATE = wem.RATE
KINDS = ("PlayHeroSoundTick", "PlayHeroSoundDuration", "PlaySoundTick")
HERO_FOLDER, SHARED_FOLDER = "Prefab_Characters/Prefab_Hero/", "Prefab_Characters/Prefab_Hero/commonresource"
MULTI_KILL = {2: "DoubleKill", 3: "TripleKill", 4: "QuadraKill", 5: "PentaKill"}
LANGUAGE = "Vietnamese"                   # folder of the spoken sounds, before any other language


@functools.lru_cache(maxsize=1)
def load_index(folder=paths.SOUND / "phone"):
    index = Index()
    foreign = lambda path: path.parent.name != "Android" and path.parent.name != LANGUAGE
    for bank in sorted(Path(folder).rglob("*.bnk"), key=lambda p: (foreign(p), str(p))):      # the first of a number stays
        index.add_bank(bank)
    index.loose = {int(p.stem): p for p in sorted(Path(folder).rglob("*.wem"), key=foreign, reverse=True) if p.stem.isdigit()}
    return index


def names(name, own, skin, switch):
    """The event names the game would try, best first."""
    tail = "" if own else "_Down"
    if switch:
        yield f"{name}_Skin{skin}{tail}"
    yield f"{name}{tail}"
    if not own:                                          # the game stays silent here; a clip rather hears it
        yield name


def collect(record, index, start, seconds, focus, skins, seed=0):
    """[dict(time, stem, sound, media, gain, pitch, actor, at, name)] sorted by time; skins: {object id: skin id}."""
    draw = random.Random(seed)
    last = {}

    def pick(node, count, weights):
        if weights is None:                              # in sequence
            last[node] = (last.get(node, -1) + 1) % count
            return last[node]
        options = [k for k in range(count) if count == 1 or k != last.get(node)]
        chosen = draw.choices(options, [weights[k] or 1 for k in options])[0]
        last[node] = chosen
        return chosen

    out, missing = [], {}
    statics = record["events"]["statics"]

    def add(event, time, stem, actor, at, name):
        for delay, sound, media in index.start(event, pick) or ():
            bank = index.bank_of.get(sound, "").lower()
            voice = "voice" in bank or "_vo" in bank or "_vo_" in name.lower() or "voice" in name.lower()
            out.append({"time": time + delay, "stem": "voices" if voice and stem != "announcer" else stem, "sound": sound,
                        "media": media, "gain": 10 ** (index.setting(sound, VOLUME) / 20), "pitch": index.setting(sound, PITCH),
                        "actor": actor, "at": at, "name": name})

    for row in record["events"]["rows"]:
        time = row["frame"] * TICK - start
        if row["kind"] not in KINDS or not -4 <= time <= seconds:
            continue
        data = statics[row["data"]]
        name, actor = data.get("eventName"), row["actors"].get("targetId", row["actors"].get("self"))
        source = row["actors"].get("sourceId", row["actors"].get("self", actor))
        own = source == focus if data.get("use1P3PSwitch") else True
        event = row["dynamic"].get("eventId")
        if row["kind"] == "PlaySoundTick" and event and event != 1:
            tries = [(event, name or str(event))]
        elif not name:
            continue
        else:
            switch = data.get("useSkinSwitch") and row["action"].startswith(HERO_FOLDER) and not row["action"].startswith(SHARED_FOLDER)
            tries = [(fnv1(n), n) for n in names(name, own, skins.get(source, 0), switch)]
        event, name = next(((e, n) for e, n in tries if index.objs.get(e, (0,))[0] == 4), (None, name))
        if event is None:
            missing[name] = missing.get(name, 0) + 1
            continue
        add(event, time, "focus" if source == focus else "others", actor, np.array(row["at"][:3]) / 1000, name)
    for time, name in announcements(record, focus):
        if -1 <= time - start <= seconds:
            add(fnv1(name), time - start, "announcer", None, None, name)
    return sorted(out, key=lambda s: s["time"]), missing


def announcements(record, focus):
    """[(match s, event name)] of the kill calls as the watched player hears them."""
    heroes, camps = set(record["objects"]), dict(zip(record["objects"], record["camps"]))
    streak, first, rows = {}, True, []
    for death in record["deaths"]:
        killer = death["owner"] or death["killer"]
        if death["victim"] not in heroes or killer not in heroes:
            continue
        time, side = death["frame"] * TICK, "Self" if camps[killer] == camps[focus] else "Enemy"
        count, before = streak.get(killer, (0, -99))
        count = count + 1 if multi_kill.goes_on(count, time - before) else 1
        streak[killer] = count, time
        if first:
            rows.append((time, "First_Blood"))
        elif count >= 2:
            rows.append((time, f"{side}_{MULTI_KILL[min(count, 5)]}"))
        elif killer == focus:
            rows.append((time, "Self_YouKill"))
        elif death["victim"] == focus:
            rows.append((time, "Self_OneDie"))
        else:
            rows.append((time, "Self_OneKill" if side == "Self" else "Self_TeamDie"))
        first = False
    return rows


def samples(index, media, cache={}):
    if media not in cache:
        data = index.wem_bytes(media)
        if data is None or data[:4] != b"RIFF" or media in index.loose:       # banks keep only the first part of streamed ones
            data = index.loose[media].read_bytes() if media in index.loose else data
        try:
            cache[media] = wem.decode(data) if data else None
        except ValueError:
            cache[media] = None
    return cache[media]


def mix(sounds, index, seconds, listener=None, clock=None, places=None):
    """{stem: samples}. listener(clip s) -> (position, right) in Unity space; places(actor, clip s) -> position or None.

    clock: (match clip seconds, video seconds) rows of a clip played at other speeds; sounds that begin in slow motion
    are played lower and longer, by the square root of the speed.
    """
    length = seconds if clock is None else clock[1][-1]
    stems = {k: np.zeros((int((length + 1) * RATE), 2), np.float32) for k in ("focus", "others", "voices", "announcer")}
    skipped = 0
    for s in sounds:
        audio = samples(index, s["media"])
        if audio is None:
            skipped += 1
            continue
        time, speed = s["time"], 2 ** (s["pitch"] / 1200)
        if clock is not None:
            moment, time = time, float(np.interp(time, *clock)) if time > clock[0][0] else time - clock[0][0]
            pace = np.interp(moment + .02, *clock) - np.interp(moment - .02, *clock)
            if pace > 1e-6 and s["stem"] != "announcer":
                speed *= float(np.clip(.04 / pace, .2, 1)) ** .5
        gain = np.array([1.0, 1.0]) * s["gain"]
        if listener is not None and s["stem"] != "announcer":
            here, right = listener(s["time"])
            spot = places(s["actor"], s["time"]) if places else None
            offset = (spot if spot is not None else s["at"]) - here
            distance = float(np.linalg.norm(offset))
            curve = index.attenuation(s["sound"])
            if curve:
                gain = gain * np.interp(distance, [p[0] for p in curve], [p[1] for p in curve])
            side = float(np.clip(offset @ right / max(distance, 4.0), -1, 1)) * .6
            gain = gain * np.sqrt([1 - side, 1 + side])
        if gain.max() < 1e-3:
            continue
        if abs(speed - 1) > 1e-3:
            at = np.arange(0, len(audio) - 1, speed)
            audio = np.stack([np.interp(at, np.arange(len(audio)), audio[:, k]) for k in (0, 1)], axis=1)
        first = int(round(time * RATE))
        skip = max(-first, 0)
        stem = stems[s["stem"]]
        piece = audio[skip:skip + len(stem) - max(first, 0)]
        if len(piece):
            stem[max(first, 0):max(first, 0) + len(piece)] += piece * gain
    size, fade = int(length * RATE), min(int(.25 * RATE), int(length * RATE) // 2)     # a piece may be a single picture long
    for key, stem in stems.items():
        stems[key] = stem[:size].copy()
        stems[key][-fade:] *= np.linspace(1, 0, fade)[:, None]
    return stems, skipped


def master(stems):
    """One track: everything together, brought to a common loudness and held under full scale by a soft knee."""
    total = sum(stems.values())
    loud = np.sqrt(np.mean(total ** 2)) or 1.0
    total = total * min(4.0, 10 ** (-17 / 20) / loud)
    knee = .7
    size = np.abs(total)
    over = size > knee
    total[over] = np.sign(total[over]) * (knee + (1 - knee) * np.tanh((size[over] - knee) / (1 - knee))) * .98
    return total


def save(path, audio):
    path = Path(path)
    raw = path.with_suffix(".tmp.wav")
    with wave.open(str(raw), "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
    if path.suffix == ".wav":
        raw.replace(path)
    else:
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), str(path)], check=True)
        raw.unlink()
    return path


def open_match(match, run=False):
    """(track, roster in the order of the game's columns); run: play the match first when there is no record yet."""
    from aov.native.track import load
    from aov.replay.replay_decode import stream_start, summarize
    replay = paths.replay(match)
    data = replay.read_bytes()
    players = summarize(data, stream_start(data), json.loads(replay.with_suffix(".abch").read_text()))["players"]
    roster = sorted(players, key=lambda p: (p["bCamp"], p["bPosOfCamp"]))
    return load(match, roster, run=run), roster


def render(track, roster, focus, start, seconds, output, *, stems=True, times=None, yaw=0.0, index=None, without=()):
    """Writes the sound of a clip: output (.flac, .ogg, .wav: all of it) and, with stems, one FLAC per stem beside it.

    focus: roster index of the hero heard as the player; without: match seconds after which nobody of the game speaks; times: contents of times.json of render_clip.py.
    """
    output, index, clock = Path(output), index or load_index(), None
    if times:
        moments = np.array(times["times"]) + times["window_start"] - start
        clock = moments, np.arange(len(moments)) / times["fps"]
        seconds = float(moments[-1])
    back = {column: key for key, column in track.index.items()}
    sounds, missing = collect(track.record, index, start, seconds, back[focus], {back[i]: p["skinId"] for i, p in enumerate(roster)})
    for moment in without:                               # a voice chosen for this second is put there later: no spoken words of the game around it
        sounds = [s for s in sounds if s["stem"] not in ("voices", "announcer") or not -.3 <= s["time"] + start - moment <= 2.0]
    ticks = np.arange(track.last + 1) * TICK - start

    def place(actor, time):
        if actor not in track.index:
            return None
        i = track.index[actor]
        spot = track.position[:, i]
        return np.array([np.interp(time, ticks, spot[:, 0]), np.interp(time, ticks, track.height[:, i]), -np.interp(time, ticks, spot[:, 1])])

    yaw = np.radians(yaw)
    right = np.array([np.cos(yaw), 0, np.sin(yaw)])
    parts, skipped = mix(sounds, index, seconds, lambda t: (place(back[focus], t), right), clock, place)
    output.parent.mkdir(parents=True, exist_ok=True)
    save(output, master(dict(parts)))
    files = [output.name]
    for name, audio in parts.items() if stems else ():
        if np.abs(audio).max() > 0:
            path = output.with_name(f"{output.stem}.{name}.flac")
            save(path, audio / max(1.0, float(np.abs(audio).max())))
            files.append(path.name)
    return {"files": files, "sounds": {k: sum(s["stem"] == k for s in sounds) for k in parts}, "undecodable": skipped,
            "no_such_event": dict(sorted(missing.items(), key=lambda r: -r[1])[:12]),
            "announcer": [(round(s["time"], 2), s["name"]) for s in sounds if s["stem"] == "announcer"],
            "seconds": round(len(parts["focus"]) / RATE, 2)}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("match")
    parser.add_argument("output", type=Path, help="sound file to write (.flac, .ogg or .wav); the stems go beside it")
    parser.add_argument("--start", type=float, required=True)
    parser.add_argument("--seconds", type=float, required=True)
    parser.add_argument("--focus", type=int, required=True, help="hero id that is heard as the player")
    parser.add_argument("--times", type=Path, help="times.json of render_clip.py, for clips with slow motion")
    parser.add_argument("--yaw", type=float, default=0, help="camera yaw of the clip in degrees, for left and right")
    parser.add_argument("--no-stems", dest="stems", action="store_false")
    args = parser.parse_args()
    track, roster = open_match(args.match)
    focus = next(i for i, p in enumerate(roster) if p["heroId"] == args.focus)
    times = json.loads(args.times.read_text()) if args.times else None
    print(json.dumps(render(track, roster, focus, args.start, args.seconds, args.output, stems=args.stems, times=times,
                            yaw=args.yaw), indent=1))


if __name__ == "__main__":
    main()

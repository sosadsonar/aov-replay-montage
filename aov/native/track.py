"""The match as the game's own code played it (battle.py), in the form the montage, the event list and the checks use.

    track = load("1234567890")          reads out/native-battle/<match>.pkl.gz, playing the match first if it is absent
    paths, commands, motion, sim = estimate(...)      drop-in for sim.coupled.estimate, plus HP, kills, units, bullets

Nothing is inferred here except the clip state between two actions: positions, facing, HP, levels, casts, targets, kills,
minions, monsters, buildings and projectiles are what the game had in memory on every 66 ms frame.
Scene coordinates: x and -z of the game, in map units.
"""
from collections import Counter
from dataclasses import dataclass, field
import gzip
import pickle

import numpy as np

from aov import paths
from aov.replay.replay_motion import TICK

RECORDS = paths.OUT / "native-battle"
VERSION = 4                               # battle.VERSION, without importing the emulator
DEAD, DIRECTION_MOVE, OUT_OF_CONTROL, DYING = 1, 2, 22, 27          # ObjBehaviMode
POSITION_TARGET, ACTOR_TARGET = 2, 1      # SkillRangeAppointType: the cast's vector is a point / the target's place
MONSTER, BUILDING = 1, 2                  # ActorTypeDef
HOLD = 0.6                                # a hero standing still keeps the pose of an action that has just ended
TELEPORT = 5                              # map units in one frame
BODY_KINDS = {"PlayAnimDuration", "PlayAnimationTick", "ChangeAnimDuration", "SetActorVisibilityTick",
              "SetActorNodeActiveDuration", "SetActorNodeActiveTick", "HideActorModelDuration", "ChangeActorMeshDuration",
              "ChangeActorMeshTick", "PlayAnimation"}
MOVED = 30                                # raw units in one frame: slower is a push, not a walk


@dataclass
class Unit:
    """A minion, monster or building; ticks[k] is the match tick of row k."""
    id: int
    config: int
    kind: int
    camp: int
    ticks: np.ndarray
    position: np.ndarray                  # (k, 2) scene x, z
    facing: np.ndarray                    # degrees
    hp: np.ndarray
    behaviour: np.ndarray
    height: np.ndarray                    # above the map's zero; the ground lies at 0.2
    casts: list = field(default_factory=list)         # (tick, action name, target object id)
    dead: int | None = None               # tick of death

    @property
    def max_hp(self):
        return max(1, int(self.hp.max()))


@dataclass
class Bullet:
    owner: int | None                     # roster index
    action: str
    ticks: np.ndarray
    position: np.ndarray                  # (k, 3) scene x, height, z


def scene_xz(x, z):
    return np.stack([np.asarray(x) / 1000, np.asarray(z) / -1000], axis=-1)


def degrees(fx, fz):
    """Heading in the scene plane (0 = +x, 90 = +z) of a forward vector of the game."""
    return np.degrees(np.arctan2(-np.asarray(fz, float), np.asarray(fx, float)))


class Track:
    def __init__(self, record, roster):
        self.record, self.roster = record, roster
        found = {(c, h): i for i, (h, c) in enumerate(zip(record["ids"], record["camps"]))}
        self.order = [found[p["bCamp"], p["heroId"]] for p in roster]
        self.index = {record["objects"][o]: i for i, o in enumerate(self.order)}       # object id -> roster index
        frames = record["frames"]
        self.last = int(frames[-1])
        row = (np.searchsorted(frames, np.arange(self.last + 1), side="right") - 1).clip(0)     # tick -> row
        x, z, fx, fz, hp, level, gold, behaviour, skill, y = np.moveaxis(record["heroes"][row][:, self.order], 2, 0)
        self.position, self.raw, self.facing = scene_xz(x, z), np.stack([x, z], axis=-1), degrees(fx, fz)
        self.height = y / 1000                        # Aya on a teammate's head: 2.4
        self.hp, self.level, self.gold, self.behaviour, self.skill = hp, level, gold, behaviour, skill
        keys = np.array(sorted(record["max_hp"]))
        top = np.array([record["max_hp"][k] for k in keys])[:, self.order]
        self.max_hp = np.maximum(top[(np.searchsorted(keys, np.arange(self.last + 1), side="right") - 1).clip(0)], hp)
        self.dead = (hp <= 0) | np.isin(behaviour, (DEAD, DYING))
        self.statics = record["events"]["statics"]
        self._rows = None
        self.casts = [[] for _ in roster]
        for cast in record["casts"]:
            if cast["actor"] in self.index:
                self.casts[self.index[cast["actor"]]].append(cast)

    def body_rows(self, object_id):
        """The events that change how an actor's body looks, in order."""
        if self._rows is None:
            self._rows = {}
            for row in self.record["events"]["rows"]:
                if row["kind"] in BODY_KINDS and "targetId" in row["actors"]:
                    self._rows.setdefault(row["actors"]["targetId"], []).append(row)
        return self._rows.get(object_id, [])

    # --- heroes
    def cast_rows(self, i):
        """[(seconds, skill id, position, facing, aimed point or None, roster index of a hero target or None)]"""
        rows = []
        for c in self.casts[i]:
            tick = min(c["frame"], self.last)
            position, (vx, _, vz) = scene_xz(c["position"][0], c["position"][2]), c["vector"]
            aim, target = None, self.index.get(c["target"])
            if c["appoint"] in (ACTOR_TARGET, POSITION_TARGET):
                aim = scene_xz(vx, vz)
                facing = degrees(vx - c["position"][0], vz - c["position"][2]) if np.hypot(*(aim - position)) > .05 else None
            else:
                facing = degrees(vx, vz) if vx or vz else None
            rows.append((tick * TICK, c["skill"], position, float(self.facing[tick, i] if facing is None else facing),
                         aim, None if target == i else target))
        return rows

    def states(self, i):
        """Per tick: idle, run, surf, recall, dead or skill:<action>:<start tick>:<playing speed>."""
        step = np.r_[0, np.abs(np.diff(self.raw[:, i], axis=0)).max(axis=1)]
        out, casts, k, held, until = [], self.casts[i], -1, None, -1
        for tick in range(self.last + 1):
            while k + 1 < len(casts) and casts[k + 1]["frame"] <= tick:
                k += 1
                c = casts[k]
                if c["skill"] != self.skill[tick, i] and c["slot"] > 3:
                    continue                              # Heal, Punish...: used without interrupting the hero
                held, until = c, tick + round(HOLD / TICK)
            walking = step[tick] >= MOVED and self.behaviour[tick, i] != OUT_OF_CONTROL
            active = held is not None and self.skill[tick, i] == held["skill"]
            if active:
                until = tick + round(HOLD / TICK)
            if self.dead[tick, i]:
                out.append("dead")
                held = None
            elif held is not None and active and held["action"].endswith("/Surf/U1"):
                out.append("surf")
            elif held is not None and active and held["action"].endswith("commonresource/Back"):
                out.append("recall")
            elif self.behaviour[tick, i] == DIRECTION_MOVE and walking or held is None or not active and (
                    walking or tick > until or not 0 <= held["slot"] <= 3):
                out.append("run" if walking else "idle")
            else:
                out.append(f"skill:{held['action'].rsplit('/', 1)[-1]}:{held['frame']}:{held['speed']:.3f}")
        return out

    def kills(self):
        """[(seconds, roster index of the killer or None, victim)] of hero deaths, revivals by a passive left out."""
        return [(d["frame"] * TICK, self.index.get(d["owner"], self.index.get(d["killer"])), self.index[d["victim"]])
                for d in self.record["deaths"] if d["victim"] in self.index and not d["revives"]]

    def events(self, i, states):
        rows = [{"time": round(t, 3), "event": "death", "killer": None if k is None else self.roster[k]["actor_id"]}
                for t, k, v in self.kills() if v == i]
        home = False
        for tick in range(1, len(states)):
            before, now = states[tick - 1], states[tick]
            time = round(tick * TICK, 3)
            if before == "dead" != now:
                rows.append({"time": time, "event": "respawn"})
            if now == "surf" != before:
                rows.append({"time": time, "event": "surf"})
            if now == "recall" and np.hypot(*(self.position[tick, i] - self.position[tick - 1, i])) > TELEPORT:
                rows.append({"time": time, "event": "recall completed"})       # the action itself runs 2 s longer
                home = True
            if before == "recall" != now:
                if not home:
                    rows.append({"time": time, "event": "recall cancelled"})
                home = False
        rows += [{"time": round(c["frame"] * TICK, 3), "event": f"skill {c['skill']} {c['action'].rsplit('/', 1)[-1]}"}
                 for c in self.casts[i] if c["slot"]]                # slot 0: basic attacks
        return sorted(rows, key=lambda e: e["time"])

    # --- everything else on the map
    def units(self):
        casts, deaths, out = {}, {}, []
        for c in self.record["casts"]:
            casts.setdefault(c["actor"], []).append((c["frame"], c["action"].rsplit("/", 1)[-1], c["target"]))
        for d in self.record["deaths"]:
            deaths[d["victim"]] = d["frame"]
        for key, u in self.record["units"].items():
            tick, x, z, fx, fz, hp, behaviour, y = u["rows"].T
            gone = np.flatnonzero((hp <= 0) | (behaviour == DEAD))
            dead = int(tick[gone[0]]) if len(gone) else deaths.get(key)
            out.append(Unit(key, u["config"], u["kind"], u["camp"], tick, scene_xz(x, z), degrees(fx, fz), hp, behaviour, y / 1000,
                            casts.get(key, []), dead))
        return out

    def bullets(self):
        out = []
        for b in self.record["bullets"].values():
            tick, x, y, z = b["rows"].T
            xz = scene_xz(x, z)
            out.append(Bullet(self.index.get(b["owner"]), b["action"], tick, np.stack([xz[:, 0], y / 1000, xz[:, 1]], axis=1)))
        return out


def load(match, roster, run=True):
    path = RECORDS / f"{match}.pkl.gz"
    record = None
    if path.exists():
        with gzip.open(path, "rb") as f:
            record = pickle.load(f)
        if record.get("version") != VERSION or run and not record["complete"]:
            record = None
    if record is None:
        if not run:
            raise FileNotFoundError(f"{path}: run python -m aov.native.battle {match}")
        from aov.native.battle import Battle
        print(f"playing match {match} with the game's code (about as long as the match itself)", flush=True)
        battle = Battle(match, quiet=True)
        battle.load()
        battle.play()
        with gzip.open(path, "rb") as f:
            record = pickle.load(f)
    return Track(record, roster)


def estimate(match, roster, frame_limit):
    """(positions[tick, hero], None, summary per hero, sim) like sim.coupled.estimate, from the game's own run."""
    track = load(match, roster)
    if track.last < frame_limit - 1:
        raise ValueError(f"the recorded run stops at frame {track.last} of {frame_limit}")
    columns = [track.states(i) for i in range(len(roster))]
    kills, summary = track.kills(), []
    for i, player in enumerate(roster):
        seconds = Counter(s.split(":")[0] for s in columns[i])
        summary.append({
            "actor_id": player["actor_id"], "kills": sum(k == i for _, k, _ in kills),
            "deaths": sum(v == i for _, _, v in kills), "final_level": int(track.level[-1, i]),
            "attacks": sum(c["slot"] == 0 for c in track.casts[i]),
            "state_seconds": {k: round(n * TICK, 2) for k, n in seconds.items()},
            "events": track.events(i, columns[i])})
    sim = {"facing": track.facing, "states": list(zip(*columns)), "casts": [track.cast_rows(i) for i in range(len(roster))],
           "hero_objects": {hex(k): roster[v]["actor_id"] for k, v in track.index.items()},
           "kills": kills, "hp": track.hp / track.max_hp, "level": track.level, "track": track}
    return track.position, None, summary, sim

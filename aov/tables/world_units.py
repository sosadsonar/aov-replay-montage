"""Non-hero units of map 20011: minion waves and jungle monsters (schedule only).

Replays store player inputs, not server-side AI, so these units are *estimated*
from the game's own configuration:

* lane routes: ``soldierwaypoint<camp>_<lane>`` waypoint lists in the design export
  (camp 1 = blue, camp 2 = red);
* wave timing and composition: ``soldierwave.bytes`` (first wave 12 s, every 33 s;
  melee 7200 x1 + ranged 7216 x2, every third wave adds the bow soldier 7232);
* jungle camps: ``SpawnGroup`` objects of the design export (``StartUpDelay`` and
  ``SpawnInternval`` in ms, monster ``ConfigId`` -> ``normalMonster.bytes``).

Minions walk their route and fight the opposing wave where the two meet; they
stop at the first enemy tower. Jungle monsters stand at their camp from the first
spawn: camps are shown alive for the whole clip (hero clears are not simulated),
so this is a stand-in for "the jungle is populated", not a record of who cleared
what.
"""
import math
import re
import struct
import zipfile
from collections import defaultdict

import numpy as np

from aov import paths
from aov.tables.map_landmarks import POSITION, WORLD_TAG

SOLDIER_TABLE = f"{paths.RESOURCES}/Databin/Client/Actor/normalMonster.bytes"
LANES = ("up", "mid", "down")
FIRST_WAVE, WAVE_INTERVAL = 12.0, 33.0
MINION_SPEED = 3.6          # map units per second
MELEE_RANGE, RANGED_RANGE = 1.8, 5.0
KILL_SECONDS = 3.2          # time for one minion to kill the opposing minion in contact
SPACING = 1.4
# soldier config id -> (prefab base name, attack range)
SOLDIERS = {7200: ("New_MeleeSoldier", MELEE_RANGE), 7216: ("New_RangeSoldier", RANGED_RANGE),
            7232: ("Soldier_Bow", RANGED_RANGE)}
GROUP_NAME = re.compile(rb"ON([A-Za-z0-9_]{2,60})(?=[\x0d\x0e])")


def glb_xz(x, z):
    """Design world (x, z) -> the scene's ground plane (x, -z)."""
    return np.array([x, -z])


def _read_position(record):
    offset = record.find(WORLD_TAG, 0, 200)
    if offset < 0:
        return None
    x, _, z = POSITION.unpack_from(record, offset + len(WORLD_TAG))
    return x / 1000, z / 1000


def parse_design(data):
    """(lanes, camps) from the serialized design export bytes."""
    names = [(m.start(), m[1].decode()) for m in GROUP_NAME.finditer(data)]
    lanes, camps = defaultdict(list), []
    current = None
    for i, (offset, name) in enumerate(names):
        record = data[offset:names[i + 1][0] if i + 1 < len(names) else len(data)]
        match = re.fullmatch(r"soldierwaypoint([12])_(up|mid|down)", name)
        if match:
            current = (int(match[1]), match[2])
            continue
        if name == "SoldierWayPoint":
            current = None
        if current and re.fullmatch(r"Waypoint\d+", name):
            point = _read_position(record)
            if point:
                lanes[current].append(glb_xz(*point))
        elif current and not match:
            current = None  # first non-waypoint object ends the lane
        if b"TypeSpawnGroup" in record and name.lower().startswith(("jungle_", "juggle_")):
            point = _read_position(record)
            ids = [int(v) for v in re.findall(rb"ConfigId.{0,60}?V(\d+)", record, re.S) if int(v)]
            delay = re.search(rb"StartUpDelay.{0,120}?V(-?\d+)", record, re.S)
            interval = re.search(rb"SpawnInternval.{0,120}?V(-?\d+)", record, re.S)
            deactivate = re.search(rb"DeactiveDelay.{0,120}?V(\d+)", record, re.S)
            if point and ids and delay and interval:
                camps.append({"name": name, "position": glb_xz(*point), "config_id": ids[0],
                              "deactivate": int(deactivate[1]) / 1000 if deactivate else None,
                              "first_spawn": int(delay[1]) / 1000, "respawn": int(interval[1]) / 1000})
    return dict(lanes), camps


def monster_prefabs(archive):
    """normalMonster config id -> actor-info path (names the prefab folder)."""
    from aov.tables.action_rules import table_rows
    out = {}
    for row in table_rows(archive.read(SOLDIER_TABLE)):
        paths = re.findall(rb"Prefab_Characters/Prefab_(?:Monster|Soldier)/[A-Za-z0-9_]+/", row)
        if paths:
            out[struct.unpack_from("<i", row)[0]] = paths[0].decode().rstrip("/").split("/")[-1]
    return out


def wave_composition(index):
    """Soldier configs of the index-th wave (0 based)."""
    wave = [7200, 7216, 7216]
    if index % 3 == 2:
        wave.append(7232)
    return wave


def _tower_stops(landmarks):
    """(camp, lane) -> outermost tower position of that camp (on the scene plane)."""
    stops = {}
    for row in landmarks["landmarks"]:
        if row["kind"] != "tower":
            continue
        match = re.match(r"Tower_(?:Red|Blue)_(Mid|Down|Up)_0([123])", row["name"])
        if not match:
            continue
        x, _, z = (v / 1000 for v in row["position_xyz_raw"])
        key = (row["camp"], match[1].lower())
        stops.setdefault(key, []).append((int(match[2]), glb_xz(x, z)))
    # Tower_*_01 is the one nearest the enemy in the design export numbering used here:
    # pick the tower farthest from its own crystal.
    crystal = {r["camp"]: glb_xz(r["position_xyz_raw"][0] / 1000, r["position_xyz_raw"][2] / 1000)
               for r in landmarks["landmarks"] if r["kind"] == "crystal"}
    return {key: max((p for _, p in rows), key=lambda p: float(np.hypot(*(p - crystal[key[0]]))))
            for key, rows in stops.items()}


class Unit:
    def __init__(self, uid, camp, lane, config, born, route):
        self.uid, self.camp, self.lane, self.config, self.born = uid, camp, lane, config, born
        self.route = route
        self.range = SOLDIERS[config][1]
        self.progress = 0.0     # arc length along the route
        self.dead = None
        self.fight = None       # time the current fight began
        self.track = []         # (time, x, z, heading, state)


def _point_at(route, lengths, s):
    s = min(max(s, 0.0), lengths[-1])
    k = int(np.searchsorted(lengths, s, side="right") - 1)
    k = min(k, len(route) - 2)
    span = lengths[k + 1] - lengths[k]
    t = (s - lengths[k]) / span if span > 1e-9 else 0.0
    p = route[k] + (route[k + 1] - route[k]) * t
    d = route[k + 1] - route[k]
    return p, math.degrees(math.atan2(d[1], d[0]))


def simulate_minions(lanes, landmarks, seconds, tick=0.066):
    """Minion tracks for the first `seconds` of the match."""
    stops = _tower_stops(landmarks)
    units, uid = [], 0
    routes = {}
    for (camp, lane), points in lanes.items():
        if len(points) < 2:
            continue
        pts = [np.asarray(p, dtype=float) for p in points]
        lengths = np.concatenate([[0], np.cumsum([np.hypot(*(b - a)) for a, b in zip(pts, pts[1:])])])
        routes[camp, lane] = (pts, lengths)
    # Enemy tower stop: arc length where the route comes closest to it.
    stop_s = {}
    for (camp, lane), (pts, lengths) in routes.items():
        tower = stops.get((3 - camp, lane))
        if tower is None:
            stop_s[camp, lane] = lengths[-1]
            continue
        samples = np.linspace(0, lengths[-1], 400)
        close = [float(np.hypot(*(_point_at(pts, lengths, s)[0] - tower))) for s in samples]
        stop_s[camp, lane] = float(samples[int(np.argmin(close))]) - 6.0
    wave = 0
    next_wave = FIRST_WAVE
    steps = int(seconds / tick) + 1
    active = []
    for k in range(steps):
        now = k * tick
        while now >= next_wave - 1e-9:
            # Keep completed tracks in units, out of subsequent waves' per-tick scans.
            active = [u for u in active if u.dead is None]
            for (camp, lane), (pts, lengths) in routes.items():
                for n, config in enumerate(wave_composition(wave)):
                    unit = Unit(uid, camp, lane, config, next_wave + n * SPACING / MINION_SPEED, pts)
                    unit.lengths = lengths
                    units.append(unit)
                    active.append(unit)
                    uid += 1
            wave += 1
            next_wave += WAVE_INTERVAL
        for lane_key in routes:
            camp_a = [u for u in active if (u.camp, u.lane) == lane_key and u.born <= now and u.dead is None]
            camp_b = [u for u in active if (u.camp, u.lane) == (3 - lane_key[0], lane_key[1])
                      and u.born <= now and u.dead is None]
            if lane_key[0] != 1:
                continue
            _resolve_lane(camp_a, camp_b, stop_s, routes, now, tick)
    for unit in units:
        unit.track = [row for row in unit.track if row[0] >= unit.born]
    return units


def _resolve_lane(blue, red, stop_s, routes, now, tick):
    """Advance both camps' minions of one lane by one tick; resolve fights."""
    lane = blue[0].lane if blue else (red[0].lane if red else None)
    if lane is None:
        return
    # Positions on the shared lane axis: blue arc length s, red arc length of the same lane
    # runs in the opposite direction, so the same spot is total - s.
    total_b = routes[1, lane][1][-1]
    total_r = routes[2, lane][1][-1]
    scale = total_b / total_r if total_r else 1.0
    front_b = sorted(blue, key=lambda u: -u.progress)
    front_r = sorted(red, key=lambda u: -u.progress)
    # Contact: the two leaders' gap along the lane axis.
    for group, other, mine_total, other_total, camp in ((front_b, front_r, total_b, total_r, 1),
                                                        (front_r, front_b, total_r, total_b, 2)):
        for rank, unit in enumerate(group):
            ahead = group[rank - 1] if rank else None
            target = None
            if other:
                enemy = other[0]
                gap = (mine_total - unit.progress) - enemy.progress * (mine_total / other_total)
                if gap <= unit.range:
                    target = enemy
            blocked = ahead is not None and ahead.progress - unit.progress < SPACING and ahead.fight is None
            limit = stop_s[camp, lane]
            state = "run"
            if target is not None:
                state = "attack"
                if unit.fight is None:
                    unit.fight = now
            elif unit.progress >= limit:
                state = "attack" if (now - (unit.fight or now)) < 8 else "idle"
                unit.fight = unit.fight if unit.fight is not None else now
                if now - unit.fight >= 8:
                    unit.dead = now
            elif blocked:
                state = "idle"
            elif unit.fight is not None:
                unit.fight = None
            if state == "run":
                unit.progress = min(unit.progress + MINION_SPEED * tick, unit.lengths[-1])
            if target is not None and now - unit.fight >= KILL_SECONDS * (1 + rank):
                if target.dead is None:
                    target.dead = now
            point, heading = _point_at(unit.route, unit.lengths, unit.progress)
            if target is not None:
                diff = (target_position(target) - point)
                heading = math.degrees(math.atan2(diff[1], diff[0]))
            unit.track.append((now, float(point[0]), float(point[1]), heading, state))


def target_position(unit):
    row = unit.track[-1] if unit.track else None
    return np.array([row[1], row[2]]) if row else _point_at(unit.route, unit.lengths, unit.progress)[0]


def jungle_schedule(camps, seconds):
    """Camps that exist during the first `seconds`: [(camp, [spawn times])]."""
    out = []
    for camp in camps:
        times = [camp["first_spawn"]]
        while times[-1] + camp["respawn"] < seconds and camp["respawn"] > 0:
            times.append(times[-1] + camp["respawn"])
        if times[0] < seconds:
            out.append((camp, times))
    return out

"""Estimate replay motion from decoded input commands and game map geometry."""
from collections import Counter
import math
import struct
import zipfile

import numpy as np

from aov import paths
from aov.scene.montage_scene import navigation_mesh
from aov.replay.replay_decode import frames

HERO_TABLE = f"{paths.RESOURCES}/Databin/Client/Actor/hero.bytes"
MAP_HERO_TABLE = f"{paths.RESOURCES}/Databin/Client/Actor/MapHeroBaseCfg.bytes"
TICK = 0.066
SKILLS = {"directional_skill", "position_skill", "targeted_skill"}


def table_rows(data):
    if len(data) < 0x8C or not data.startswith(b"MSES"):
        raise ValueError("invalid actor configuration table")
    count, = struct.unpack_from("<I", data, 12)
    offset, = struct.unpack_from("<I", data, 0x84)
    for _ in range(count):
        size, = struct.unpack_from("<I", data, offset)
        end = offset + size + 4
        if size < 8 or end > len(data):
            raise ValueError("invalid actor configuration row")
        yield data[offset+4:end]
        offset = end
    if offset != len(data):
        raise ValueError("unused bytes at end of actor configuration table")


def movement_speeds(path, map_id, hero_ids):
    speeds = {}
    with zipfile.ZipFile(path) as archive:
        for row in table_rows(archive.read(HERO_TABLE)):
            hero_id, = struct.unpack_from("<I", row)
            if hero_id not in hero_ids:
                continue
            at = 8
            for i in range(5):
                at += i == 2  # train-use byte between the second and third string
                length, = struct.unpack_from("<I", row, at)
                at += 4 + length
                if length and (at > len(row) or row[at-1] != 0):
                    raise ValueError(f"invalid hero string for {hero_id}")
            # RecommendPosition, AttackDistanceType, SightR, HP, HPAdd,
            # HPAddLvlup, ATT, INT, DEF and RES precede BaseSpeed.
            speeds[hero_id] = struct.unpack_from("<i", row, at+37)[0]
        for row in table_rows(archive.read(MAP_HERO_TABLE)):
            hero, level, _, _, _, _, _, speed = struct.unpack_from("<II6i", row)
            if level == map_id and hero in speeds and speed > 0:
                speeds[hero] = speed
    if set(speeds) != set(hero_ids) or not all(1000 <= v <= 10000 for v in speeds.values()):
        raise ValueError("missing or invalid base movement speeds")
    return speeds


def navigation_grid(archive, landmark_data, cell=.20):
    """Rasterize navigable triangles at 0.2 world units for collision checks."""
    vertices, indices = navigation_mesh(archive, landmark_data["navigation_resource"])
    xz = np.asarray(vertices)[:, (0, 2)]
    origin = np.floor(xz.min(0)/cell) * cell - cell
    shape = np.ceil((xz.max(0)-origin)/cell).astype(int) + 2
    mask = np.zeros(tuple(shape), dtype=bool)
    for triangle in xz[np.asarray(indices).reshape(-1, 3)]:
        lo = np.floor((triangle.min(0)-origin)/cell).astype(int)
        hi = np.ceil((triangle.max(0)-origin)/cell).astype(int)
        grid = np.mgrid[lo[0]:hi[0]+1, lo[1]:hi[1]+1].transpose(1, 2, 0) * cell + origin
        x, z = grid.transpose(2, 0, 1)
        signs = []
        for a, b in zip(triangle, np.roll(triangle, -1, axis=0)):
            signs.append((b[0]-a[0])*(z-a[1]) - (b[1]-a[1])*(x-a[0]))
        mask[lo[0]:hi[0]+1, lo[1]:hi[1]+1] |= ((np.min(signs, axis=0) >= -1e-8) |
                                                 (np.max(signs, axis=0) <= 1e-8))
    return origin, mask, cell


def estimate(replay, offset, roster, archive, landmarks, frame_limit):
    origin, mask, cell = navigation_grid(archive, landmarks)
    nav_points = np.argwhere(mask)*cell + origin
    spawns = {(p["camp"], int(p["name"][-1])): p["position_xyz_raw"]
              for p in landmarks["landmarks"] if p["kind"] == "spawn"}
    actors = {p["actor_id"]: i for i, p in enumerate(roster)}
    if len(actors) != len(roster):
        raise ValueError("replay actor IDs must be unique")
    starts = np.asarray([spawns[p["bCamp"], p["bPosOfCamp"]] for p in roster])
    starts = starts[:, (0, 2)] * [0.001, -0.001]
    speeds = movement_speeds(archive, landmarks["map_id"], [p["heroId"] for p in roster])
    distances = np.array([speeds[p["heroId"]] * TICK / 1000 for p in roster])
    steps = np.zeros_like(starts)
    # Preserve the design spawn position. Some spawn centers fall just outside
    # the navigation mesh, so start collision checks only once the hero enters.
    position = starts.copy()
    paths = [position.copy()]
    constrained = np.zeros(len(actors), dtype=int)
    entered = np.zeros(len(actors), dtype=bool)
    commands = [[] for _ in roster]
    counters = [Counter() for _ in roster]

    def inside(points):
        ij = np.rint((points-origin)/cell).astype(int)
        bounds = ((ij >= 0) & (ij < mask.shape)).all(1)
        ix, iz = np.clip(ij, 0, np.array(mask.shape)-1).T
        return bounds & mask[ix, iz]

    for row in frames(replay, offset, typed=True):
        tick = row["frame"]
        if tick > frame_limit:
            break
        for command in row["commands"]:
            i = actors.get(command["actor_id"])
            data = command.get("decoded", {})
            kind = data.get("name")
            if i is None or kind is None:
                continue
            fields = data.get("fields", {})
            commands[i].append((tick*TICK, kind, fields))
            counters[i][kind] += 1
            if kind == "move_direction":
                angle = math.radians(fields["degrees"])
                steps[i] = distances[i] * np.array([math.cos(angle), math.sin(angle)])
            elif kind in ("stop_move", "invoke_stop_move"):
                steps[i] = 0
        proposed = position + steps
        hit = entered & ~inside(proposed)
        for i in np.flatnonzero(hit):
            # Project onto the nearby nav mesh only when the candidate keeps
            # making forward progress. The bound prevents crossing walls.
            delta = nav_points - position[i]
            reachable = ((delta**2).sum(1) <= (distances[i]+cell*.55)**2)
            nearby = nav_points[reachable]
            if len(nearby):
                closest = nearby[np.argmin(((nearby-proposed[i])**2).sum(1))]
                proposed[i] = closest if np.dot(closest-position[i], steps[i]) > 0 else position[i]
            else:
                proposed[i] = position[i]
        position = proposed
        entered |= inside(position)
        constrained += hit
        paths.append(position.copy())
    return np.asarray(paths), commands, [
        {"actor_id": p["actor_id"], "base_speed_raw": speeds[p["heroId"]],
         "movement_commands": counters[i]["move_direction"],
         "boundary_steps": int(constrained[i]), "entered_navmesh": bool(entered[i])}
        for i, p in enumerate(roster)]

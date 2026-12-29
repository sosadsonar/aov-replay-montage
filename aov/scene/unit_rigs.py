"""Minion and jungle-monster rigs for the montage (uses world_units schedules).

PrefabRig loads a legacy-Animation prefab (soldiers, jungle monsters) straight from
an asset bundle, without the hero tables HeroRig needs. Meshes and materials are
added to the glTF once per prefab and shared by every instance; each instance has
its own skeleton, skin and baked clip timeline.
"""
import math
import re

import numpy as np

from aov.scene import hero_model as hm
from aov.scene.game_bodies import Series, add_body
from aov.replay.hero_timeline import facing_track, segments_from_states
from aov.tables.world_units import SOLDIERS, jungle_schedule, monster_prefabs, simulate_minions

TICK = 0.066
SOLDIER_BUNDLE = "assetbundle/npc/charbattle_soldier.assetbundle"
MONSTER_BUNDLES = ("assetbundle/npc/charbattle_monster_1_low.assetbundle",
                   "assetbundle/npc/charbattle_monster_1.assetbundle")
MAX_UNITS = 120
CORPSE_SECONDS = 3.0
ATTACK_SECONDS = 0.9
# soldier folder of normalMonster -> prefab name; {} is "_Red" for camp 2
SOLDIER_FOLDERS = {"New_MeleeSoldier": "New_MeleeSoldier{}_LOD3", "New_RangeSoldier": "New_RangeSoldier{}_LOD3",
                   "Soldier_Bow": "Soldier_Bow{}_Lod3"}


class PrefabRig(hm.HeroRig):
    def __init__(self, store, relative, prefab, path_id=None, idle=True):
        self.hero_id = self.skin_id = None
        self.alias = hm.StateNames()
        self.prefab, self.bundle = prefab, relative
        self.actions, self.info = {}, {}
        self.index = hm.ObjectIndex(store, relative)
        env, _ = store.bundle(relative)
        roots = [o.read() for o in env.objects
                 if o.type.name == "GameObject" and (o.path_id == path_id if path_id else o.read().m_Name == prefab)]
        if len(roots) != 1:
            raise ValueError(f"{relative} has {len(roots)} prefabs named {prefab}")
        components = {pair.component.type.name: pair.component for pair in roots[0].m_Component}
        if "Animation" not in components:
            raise ValueError(f"{prefab} has no legacy Animation")
        self.root_object = roots[0]
        self.root_transform = self.skin_transform = components["Transform"].read()
        self.skeleton_source = "skin"
        self.paths = self._transform_paths()
        self.clips, self.clip_sources = {}, {}
        self._add_clips(self._legacy_clips(components["Animation"].read(), self.index), "skin")
        for obj in env.objects:
            if obj.type.name != "Animation":
                continue
            animation = obj.read()
            owner = animation.m_GameObject.read().m_Name
            self._add_clips(self._legacy_clips(animation, self.index, None if owner == prefab else owner), "carrier")
        if idle and "Idle" not in self.clips:
            raise ValueError(f"{prefab} has no decodable Idle clip")
        self._shared = {}

    def _add_skinned(self, scene, renderer, by_path_id, root_node, name):
        """Like HeroRig._add_skinned, but mesh data and materials are built once per scene."""
        key = (id(scene), renderer.object_reader.path_id)
        if key not in self._shared:
            mesh = hm.read_mesh(self.index.get(renderer.m_Mesh, "Mesh"))
            materials = [hm.add_material(scene, self.index, m) for m in hm.coats(self.index, renderer, len(mesh.m_SubMeshes))]
            primitives = hm.skinned_primitives(scene, renderer, mesh, materials)
            binds = np.asarray([[[getattr(m, f"e{i}{j}") for j in range(4)] for i in range(4)]
                                for m in mesh.m_BindPose])
            converted = hm.REFLECT_Z @ binds @ hm.REFLECT_Z
            ibm = scene.accessor([tuple(m.T.flatten()) for m in converted], "MAT4", "16f", 5126, bounds=False)
            mesh_id = scene.add("meshes", {"name": mesh.m_Name, "primitives": primitives})
            self._shared[key] = (mesh, mesh_id, ibm, binds, len(materials), primitives)
        mesh, mesh_id, ibm, binds, material_count, primitives = self._shared[key]
        if not renderer.m_Bones:
            raise ValueError(f"{name}: renderer has no bone list")
        joints = [by_path_id[bone.m_PathID] for bone in renderer.m_Bones if bone.m_PathID in by_path_id]
        if len(joints) != len(binds):
            raise ValueError(f"{name}: bind poses do not match the bone list")
        skin = scene.add("skins", {"name": f"{self.prefab} rig", "joints": joints,
                                   "inverseBindMatrices": ibm, "skeleton": root_node})
        node = scene.add("nodes", {"name": f"{name} mesh", "mesh": mesh_id, "skin": skin})
        scene.data["nodes"][root_node]["children"].append(node)
        self.meshes.append({"mesh": mesh.m_Name, "joints": len(joints), "vertices": hm.vertex_count(mesh)})


def soldier_prefab(config, camp):
    base = SOLDIERS[config][0]
    lod = "Lod3" if base == "Soldier_Bow" else "LOD3"
    return f"{base}_Red_{lod}" if camp == 2 else f"{base}_{lod}"


def monster_candidates(folder):
    rest = re.sub(r"^Mst_\d+_", "", folder)
    names = []
    for lod in ("LOD3", "LOD2", "LOD1"):
        names += [f"{folder}_{lod}", f"Mst_{rest}_{lod}"]
    return names


def find_monster(store, folder, cache={}):
    """(bundle, prefab) of the best LOD of a jungle monster, or None."""
    if folder in cache:
        return cache[folder]
    result = None
    wanted = monster_candidates(folder)
    for relative in MONSTER_BUNDLES:
        try:
            env, _ = store.bundle(relative)
        except (ValueError, OSError):
            continue
        present = {o.read().m_Name for o in env.objects if o.type.name == "GameObject"}
        for name in wanted:
            if name in present:
                result = (relative, name)
                break
        if result:
            break
    cache[folder] = result
    return result


def _states_and_positions(track, born, dead, end):
    """Per-tick (state, x, z, heading) for a unit from its simulator track."""
    ticks = int(end / TICK) + 2
    states, pos, face = ["idle"] * ticks, np.zeros((ticks, 2)), np.zeros(ticks)
    if not track:
        return states, pos, face
    arr = np.array([(t, x, z, h) for t, x, z, h, _ in track])
    clock = np.arange(ticks) * TICK
    pos[:, 0] = np.interp(clock, arr[:, 0], arr[:, 1])
    pos[:, 1] = np.interp(clock, arr[:, 0], arr[:, 2])
    face[:] = np.interp(clock, arr[:, 0], np.unwrap(np.radians(arr[:, 3]))) * 180 / math.pi
    for t, _, _, _, state in track:
        k = int(round(t / TICK))
        if 0 <= k < ticks:
            states[k] = state if state != "attack" else f"attack:{k // 18}"
    if dead is not None:
        for k in range(int(dead / TICK), ticks):
            states[k] = "dead"
    return states, pos, face


def _add_instance(scene, rig, name, camp_color, states, pos, face, times, start, born, gone, series=None, base_speed=3.0,
                  height=None):
    """Create the node tree for one unit and return (bone poses, extra channels)."""
    tracking = scene.node(f"{name} tracking root", translation=[float(pos[0][0]), 0.22, float(pos[0][1])])
    facing_node = scene.add("nodes", {"name": f"{name} facing", "children": []})
    scene.data["nodes"][tracking]["children"] = [facing_node]
    rig.add_to_scene(scene, facing_node)
    now = times + start
    visible = (now >= born) & (now < gone)
    # Only the samples in which it can be seen; outside them glTF holds the first and the last one.
    seen = np.flatnonzero(visible) if visible.any() else np.array([0])
    first = min(int(seen[0]), len(times) - 2)
    times = times[first:max(int(seen[-1]) + 1, first + 2)]
    clock = np.arange(len(pos)) * TICK
    height = np.full(len(pos), .22) if height is None else height
    translation = np.stack([np.interp(times + start, clock, row) for row in (pos[:, 0], height, pos[:, 1])], axis=1)
    channels = [(tracking, "translation", translation.astype(np.float32), "LINEAR", first)]
    if not visible.all():
        channels.append((tracking, "scale", np.repeat(visible[:, None], 3, axis=1), "STEP"))
    low, high = max(int((times[0] + start - 1) / TICK), 0), int((times[-1] + start + 1) / TICK) + 1
    heading = facing_track([(k * TICK - start, float(face[k])) for k in range(low, min(high, len(face)))], times)
    quats = np.array([hm.yaw_quaternion(math.cos(math.radians(a or 0)), math.sin(math.radians(a or 0))) for a in heading])
    scene.data["nodes"][facing_node]["rotation"] = quats[0].tolist()
    channels.append((facing_node, "rotation", quats, "LINEAR", first))
    spans = lambda rows: [(node, {k: np.asarray(v, np.float32) for k, v in tracks.items()}, first) for node, tracks in rows]
    if series is not None:
        bones, more, _, _ = add_body(scene, rig, facing_node, series, times, start, base_speed)
        return spans(bones), channels + [(*row, first) for row in more]
    window = (start, start + times[-1] + 1e-6)
    segments = segments_from_states(list(states), TICK, rig.actions, rig.clips, rig.info, window)
    for row in segments:
        if row["clip"] not in rig.clips:
            row["clip"] = "Idle"
    poses = rig.dress(scene, segments, times, rig.pose_tracks(segments, times))
    return spans((rig.nodes[path], values) for path, values in poses.items()), channels


def _recorded_states(unit, end):
    """Per match tick (state, position, heading) of a recorded unit, held before its first and after its last row."""
    ticks = np.arange(int(end / TICK) + 2)
    row = (np.searchsorted(unit.ticks, ticks, side="right") - 1).clip(0)
    position, facing = unit.position[row], unit.facing[row]
    moving = np.r_[False, np.abs(np.diff(position, axis=0)).max(axis=1) > .03]
    states, casts, k = [], unit.casts, -1
    for tick in ticks:
        while k + 1 < len(casts) and casts[k + 1][0] <= tick:
            k += 1
        if unit.dead is not None and tick >= unit.dead:
            states.append("dead")
        elif moving[tick]:
            states.append("run")
        elif k >= 0 and tick - casts[k][0] <= ATTACK_SECONDS / TICK:
            # M1A1 is attack 1 of a unit's first form; the clips are named after A1, S1...
            states.append(f"skill:{re.sub(r'^M[0-9]+', '', casts[k][1])}:{casts[k][0]}")
        else:
            states.append("idle")
    return states, position, facing, unit.height[row]


def _hide_fallen(scene, buildings, times, start):
    """Scale channels that take a map structure away when the game says it was destroyed."""
    nodes = [(k, n) for k, n in enumerate(scene.data["nodes"]) if n.get("extras", {}).get("kind") in ("tower", "crystal")]
    channels, fallen = [], []
    for unit in buildings:
        if unit.dead is None or unit.dead * TICK > start + times[-1]:
            continue
        for k, node in nodes:
            at = np.array([node["translation"][0], node["translation"][2]])
            if np.hypot(*(at - unit.position[0])) < 1.5:
                full = node.get("scale", [1, 1, 1])
                standing = times + start < unit.dead * TICK
                channels.append((k, "scale", [full if s else (0, 0, 0) for s in standing], "STEP"))
                if not standing[0]:
                    node["scale"] = [0, 0, 0]
                fallen.append({"building": node["name"], "match_time": round(unit.dead * TICK, 1)})
    return channels, fallen


def _series(track, unit):
    """The unit's own events and motion, or None when the game sent it no animation (a record without events)."""
    ticks = np.arange(unit.ticks[0], unit.ticks[-1] + 1)
    row = (np.searchsorted(unit.ticks, ticks, side="right") - 1).clip(0)
    raw = unit.position[row] * [1000, -1000]
    dead = np.zeros(len(ticks), bool) if unit.dead is None else ticks >= unit.dead
    return Series(track, unit.id, raw, unit.facing[row], unit.behaviour[row], dead, first_tick=int(ticks[0]))


def add_recorded_units(scene, store, archive, units, times, start, duration, focus_xz, max_units=MAX_UNITS, track=None):
    """Minions and monsters alive in the window, where the game's own code had them (native.track.Unit), and the
    buildings that fell. Returns (bone tracks, extra channels, report); the units nearest focus_xz are kept."""
    end, folders = start + duration, monster_prefabs(archive)
    report = {"source": "game", "minions": 0, "monsters": 0, "left_out": 0, "without_model": {}, "prefabs": {}}
    channels, report["fallen_buildings"] = _hide_fallen(scene, [u for u in units if u.kind == 2], times, start)
    jobs, bones, rigs = [], [], {}
    for unit in units:
        folder = folders.get(unit.config)
        born = unit.ticks[0] * TICK
        gone = (unit.ticks[-1] + 1) * TICK if unit.ticks[-1] * TICK < end else math.inf      # the game keeps a corpse 3.1 s
        if unit.kind != 1 or folder is None or born >= end or gone <= start:
            continue
        inside = (unit.ticks * TICK >= start) & (unit.ticks * TICK <= end)
        at = unit.position[inside] if inside.any() else unit.position[-1:]
        jobs.append((float(np.hypot(*(at - focus_xz).T).min()), unit, folder, born, gone))
    jobs.sort(key=lambda job: job[0])
    for _, unit, folder, born, gone in jobs:
        if report["minions"] + report["monsters"] >= max_units:
            report["left_out"] += 1
            continue
        minion = folder in SOLDIER_FOLDERS
        try:
            relative, prefab = ((SOLDIER_BUNDLE, SOLDIER_FOLDERS[folder].format("_Red" if unit.camp == 2 else ""))
                                if minion else find_monster(store, folder) or (None, None))
            if prefab is None:
                raise ValueError("no prefab")
            if prefab not in rigs:
                rigs[prefab] = PrefabRig(store, relative, prefab)
        except (ValueError, OSError, KeyError, IndexError, NotImplementedError) as exc:
            report["without_model"][folder] = str(exc)[:120]
            continue
        states, position, facing, height = _recorded_states(unit, end)
        name = f"{'Minion' if minion else 'Monster'} {unit.id - (1 << 30)} {prefab}"
        series = _series(track, unit) if track is not None else None
        walking = series.pace[series.moving] if series is not None else ()
        poses, extra = _add_instance(scene, rigs[prefab], name, None, states, position, facing, times, start, born, gone, series,
                                     float(np.median(walking)) if len(walking) else 3.0, height)
        bones.extend(poses)
        channels.extend(extra)
        report["minions" if minion else "monsters"] += 1
        report["prefabs"][prefab] = report["prefabs"].get(prefab, 0) + 1
    return bones, channels, report


def add_world_units(scene, store, archive, landmarks, lanes, camps, times, start, duration,
                    focus_xz=None, max_units=MAX_UNITS):
    """Add minions and jungle monsters visible in [start, start + duration].

    Returns (bone tracks, extra channels, report). Units nearest focus_xz are kept
    when the cap is exceeded.
    """
    end = start + duration
    units = [u for u in simulate_minions(lanes, landmarks, end)
             if u.track and u.born < end and (u.dead is None or u.dead + CORPSE_SECONDS > start)]
    prefabs = monster_prefabs(archive)
    jungle = []
    for camp, spawns in jungle_schedule(camps, end):
        folder = prefabs.get(camp["config_id"])
        found = find_monster(store, folder) if folder else None
        jungle.append((camp, spawns, folder, found))
    jobs = []
    for u in units:
        centre = np.array([u.track[len(u.track) // 2][1:3]])
        jobs.append(("minion", u, centre[0]))
    for camp, spawns, folder, found in jungle:
        if found:
            jobs.append(("monster", (camp, spawns, folder, found), camp["position"]))
    if focus_xz is not None and len(jobs) > max_units:
        jobs.sort(key=lambda j: float(np.hypot(*(np.asarray(j[2]) - focus_xz))))
    jobs = jobs[:max_units]
    rigs, bones, channels = {}, [], []
    report = {"minions": 0, "monsters": 0, "skipped_monsters": [], "prefabs": {}}
    for kind, data, _ in jobs:
        checkpoint = {key: len(items) for key, items in scene.data.items() if isinstance(items, list)}
        binary_length = len(scene.bin)
        root_count = len(scene.data["scenes"][0]["nodes"])
        try:
            if kind == "minion":
                u = data
                prefab = soldier_prefab(u.config, u.camp)
                key, relative = prefab, SOLDIER_BUNDLE
            else:
                camp, spawns, folder, (relative, prefab) = data
                key = prefab
            if key not in rigs:
                rigs[key] = PrefabRig(store, relative, prefab)
            rig = rigs[key]
            if kind == "minion":
                states, pos, face = _states_and_positions(u.track, u.born, u.dead, end)
                gone = (u.dead + CORPSE_SECONDS) if u.dead is not None else math.inf
                name = f"Minion {u.uid} {prefab}"
                poses, extra = _add_instance(scene, rig, name, None, states, pos, face, times, start,
                                             u.born, gone)
                report["minions"] += 1
            else:
                ticks = int(end / TICK) + 2
                states = ["idle"] * ticks
                pos = np.tile(camp["position"], (ticks, 1))
                face = np.zeros(ticks) + (45 if camp["position"][0] < 0 else 225)
                born = spawns[0]
                name = f"Jungle {camp['name']} {prefab}"
                poses, extra = _add_instance(scene, rig, name, None, states, pos, face, times, start,
                                             born, math.inf)
                report["monsters"] += 1
            bones.extend(poses)
            channels.extend(extra)
            report["prefabs"][key] = report["prefabs"].get(key, 0) + 1
        except (ValueError, OSError, KeyError, IndexError, NotImplementedError) as exc:
            for table, length in checkpoint.items():
                del scene.data[table][length:]
            del scene.bin[binary_length:]
            for rig in rigs.values():
                rig._shared.clear()
            del scene.data["scenes"][0]["nodes"][root_count:]
            if kind == "monster":
                report["skipped_monsters"].append({"camp": data[0]["name"], "reason": str(exc)[:120]})
    for camp, spawns, folder, found in jungle:
        if not found:
            report["skipped_monsters"].append({"camp": camp["name"], "reason": f"no prefab for {folder}"})
    return bones, channels, report

"""Write the effects of a time window into a folder that aov/scene/effect_runtime.py plays back (in Blender or outside it).

    export(folder, record, library, book, anchors, start, seconds, fps, camp)

One instance is one TriggerParticle / TriggerParticleTick event of the game's battle run: a prefab, when it lives and
where its root is at every moment (the placement rules are those of Kyrios.VAGE.TriggerParticle[Tick].LoadCallBack).
Materials carry the game's own shaders: the vertex stage as numpy source, the fragment stage as a list of operations.
Folder: effects.json, arrays.npz (curves, meshes, root tracks), textures/*.png. Space: Unity's (x, y up, z), map units;
time 0 is the start of the window.
"""
import json
from pathlib import Path

import numpy as np

from aov.replay.replay_motion import TICK
from aov.scene.glsl import Graph, Program, node_list, python_source

IDENTITY = [[float(r == c) for r in range(4)] for c in range(4)]
CAMERA = "_WorldSpaceCameraPos"
QUEUES = {"Background": 1000, "Geometry": 2000, "AlphaTest": 2450, "Transparent": 3000, "Overlay": 4000}
LEAD = 6.0                                # seconds before the window whose effects may still be seen
UNIFORMS = {"_ZBias": [0] * 4, "_DepthOffset": [0] * 4, "_FadeFactor": [1] * 4, "_GlobalMipBias": [0] * 4,
            "_ProjectionParams": [1, .3, 200, .005], "g_ExposureScale": [1] * 4, "_DitherAlpha": [1] * 4, "_DS_DitherAlpha": [1] * 4, "unity_OrthoParams": [0] * 4}


# --- where things are
class Anchor:
    """Root of an actor or bullet in Unity space at any time, and the bones of its rig inside the window."""

    def __init__(self, times, position, forward, bones=None, bone_times=None, actor=True):
        self.actor = actor                               # not a bullet
        self.times, self.position = np.asarray(times, float), np.asarray(position, float)
        self.yaw = np.unwrap(np.arctan2(forward[:, 0], forward[:, 1]))
        self.bones, self.bone_times = bones, bone_times

    def root(self, times):
        times = np.asarray(times, float)
        yaw = np.interp(times, self.times, self.yaw)
        out = np.tile(np.eye(4), (len(times), 1, 1))
        c, s = np.cos(yaw), np.sin(yaw)
        out[:, 0, 0], out[:, 0, 2], out[:, 2, 0], out[:, 2, 2] = c, s, -s, c
        for k in range(3):
            out[:, k, 3] = np.interp(times, self.times, self.position[:, k])
        return out

    def bone(self, name, times):
        """World matrices of the first transform with this name, or None. It keeps its pose outside the window."""
        relative = self.bones(name) if self.bones and name else None
        if relative is None:
            return None
        return self.root(times) @ sample_matrices(relative, self.bone_times[0], 1 / (self.bone_times[1] - self.bone_times[0]), times)


def sample_matrices(rows, begin, rate, times):
    k = np.clip((np.asarray(times) - begin) * rate, 0, len(rows) - 1)
    low = np.floor(k).astype(int)
    high = np.minimum(low + 1, len(rows) - 1)
    w = (k - low)[:, None, None]
    return rows[low] * (1 - w) + rows[high] * w


def matrix(position=(0, 0, 0), rotation=(0, 0, 0, 1), scale=1.0):
    x, y, z, w = np.asarray(rotation, float) / max(np.linalg.norm(rotation), 1e-9)
    out = np.eye(4)
    out[:3, :3] = np.array([[1 - 2 * (y*y + z*z), 2 * (x*y - z*w), 2 * (x*z + y*w)],
                            [2 * (x*y + z*w), 1 - 2 * (x*x + z*z), 2 * (y*z - x*w)],
                            [2 * (x*z - y*w), 2 * (y*z + x*w), 1 - 2 * (x*x + y*y)]]) * scale
    out[:3, 3] = position
    return out


def look(forward):
    """Rotation that turns +z to a direction (no roll)."""
    f = np.asarray(forward, float)
    if np.linalg.norm(f) < 1e-6:
        return np.eye(4)
    f = f / np.linalg.norm(f)
    side = np.cross([0, 1, 0], f)
    side = side / np.linalg.norm(side) if np.linalg.norm(side) > 1e-6 else np.array([1., 0, 0])
    out = np.eye(4)
    out[:3, 0], out[:3, 1], out[:3, 2] = side, np.cross(f, side), f
    return out


def place(row, data, anchors, times, ground):
    """Root matrices of an event's effect at the given times (the first one is its start), or None."""
    tick = row["kind"].endswith("Tick")
    dynamic, actors, at = row["dynamic"], row["actors"], row["at"]
    metres = lambda v: np.array([v[0] / 1000, v[1] / 1000 + ground, v[2] / 1000])
    offset = np.array(data.get("bindPosOffset") or (0, 0, 0), float)
    turn = matrix(rotation=data.get("bindRotOffset") or (0, 0, 0, 1))
    if data.get("bIsBindPosYRelateBeHitHeight"):
        offset[1] += .5
    bullet = data.get("bBulletDir") or data.get("bBullerPosDir")
    count = len(times)
    target, space = actors.get("targetId"), actors.get("objectSpaceId")
    if data.get("bBulletPos") and at:
        still = matrix(metres(at)) @ (look((at[3], at[4], at[5])) if bullet else np.eye(4)) @ matrix(offset) @ turn
        return np.tile(still, (count, 1, 1))
    if target is not None:
        anchor = anchors(target)
        if anchor is None:
            if not at:
                return None
            still = matrix(metres(at)) @ look(at[3:6]) @ matrix(offset) @ turn
            return np.tile(still, (count, 1, 1))
        root = anchor.root(times)
        name = data.get("bindPointName")
        parent = anchor.bone(name, times)
        if parent is None:
            if name and data.get("dontShowIfNoBindPoint"):
                return None
            parent = root
        parent = unscaled(parent)
        first = parent[0] @ matrix(offset)
        if data.get("bBindPosOffsetInWorldSpace"):
            first = parent[0].copy()
            first[:3, 3] += offset
        first = first @ turn
        only_position = data.get("bOnlyFollowPos") and not bullet
        if only_position:
            position = first[:3, 3].copy()
            first = unscaled((root[:1] if data.get("b1stTickParentRot") else turn[None]).copy())[0]
            first[:3, 3] = position
        if tick:
            if anchor.actor and not data.get("bDonotAttackToMesh"):
                return root @ np.linalg.inv(root[0]) @ first
            if anchor.actor or name or data.get("bAttachToParentWhenBindPointNameIsNull"):
                return parent @ np.linalg.inv(parent[0]) @ first
            return np.tile(first, (count, 1, 1))
        if only_position:
            out = np.tile(first, (count, 1, 1))
            out[:, :3, 3] = parent[:, :3, 3] + (first[:3, 3] - parent[0, :3, 3])
            limit = data.get("maxFollowTime") if data.get("enableMaxFollowTime") else None
            if limit:
                stop = min(count - 1, int(np.searchsorted(times, times[0] + limit)))
                out[stop:, :3, 3] = out[stop, :3, 3]
            return out
        return parent @ np.linalg.inv(parent[0]) @ first
    where = dynamic.get("location") or (at[:3] if at else None)
    if where is None:
        return None
    if space is not None and at:
        base = matrix(metres(where)) @ look(at[3:6])
        first = base @ matrix(offset) @ turn
    else:
        first = matrix(metres(where))
        first = first @ (look(dynamic["direction"]) if dynamic.get("direction") else np.eye(4)) @ turn
    if data.get("bOnlyFollowPos") and not bullet:
        first[:3, :3] = turn[:3, :3]
    return np.tile(first, (count, 1, 1))


def beam_ends(row, data, anchors, times):
    """Where a beam starts and ends (MoveBeamDuration.GetSrcPosition, GetTargetPosition), as matrices, or None."""
    ends = []
    for who, offset, bone, shifted in (
            ("self", "bindPosOffset", data.get("bindPointName"), True),
            ("targetId", "bindDestOffet", data.get("bTargetUseBindPoint") and (data.get("bindEndPointName") or data.get("bindPointName")),
             data.get("bOffsetTarget"))):
        anchor = anchors(row["actors"].get(who))
        if anchor is None:
            return None
        out = anchor.bone(bone, times) if bone else None
        if out is None:                                  # no such bone: beside the root, turned with it
            out = anchor.root(times)
            if shifted:
                out = out @ matrix(np.array(data.get(offset) or (0, 0, 0), float) / 1000)
        ends.append(unscaled(out))
    return ends


def unscaled(rows):
    rows = rows.copy()
    size = np.linalg.norm(rows[:, :3, :3], axis=1, keepdims=True)
    rows[:, :3, :3] /= np.maximum(size, 1e-9)
    rows[size[:, 0].min(axis=1) < 1e-6, :3, :3] = np.eye(3)      # a hidden bone has no direction
    return rows


# --- materials
class Materials:
    """Game materials compiled for the player, one per material and set of animated properties."""

    def __init__(self, library, book):
        self.library, self.book = library, book
        self.rows, self.known, self.problems, self.free = [], {}, {}, set()

    def get(self, key, animated=()):
        """Numbers of the compiled passes of a material."""
        animated = frozenset(animated)
        if (key, animated) not in self.known:
            passes = []
            material = self.library.materials[key]
            shader = self.book.get(material["shader"], self.library.material_index[key])
            if shader is None:
                self.problems[material["name"]] = "shader not in the game's files"
            else:
                for part in shader.passes:
                    mask = material["floats"].get(part.mask, 15) if isinstance(part.mask, str) else part.mask
                    if not int(mask) & 14:               # writes no colour: the game keeps its bloom in the alpha channel
                        continue
                    try:
                        passes.append(self._compile(material, shader, part, animated))
                    except (ValueError, KeyError, IndexError) as exc:
                        self.problems[f"{material['name']} ({shader.name})"] = str(exc)[:160]
            self.known[key, animated] = [self._add(p) for p in passes if p]
        return self.known[key, animated]

    def _add(self, row):
        self.rows.append(row)
        return len(self.rows) - 1

    def _compile(self, material, shader, part, animated):
        values = {k: list(v) for k, v in UNIFORMS.items()}
        values.update(shader.defaults)
        for name in shader.textures:
            values[f"{name}_ST"] = [1, 1, 0, 0]
        for name, number in material["floats"].items():
            values[name] = [number] * 4
        values.update(material["colors"])
        for name, slot in material["textures"].items():
            values[f"{name}_ST"] = slot["st"]

        def number(value):
            return float(values.get(value, [0])[0]) if isinstance(value, str) else value
        state = {k: number(v) for k, v in part.state.items()}
        resting = {f"{name}.{c}": float(v) for name in animated for c, v in zip("xyzw", values.pop(name, [0] * 4))}
        for name in ("unity_ObjectToWorld", "unity_WorldToObject", "unity_MatrixVP", "unity_MatrixV", "unity_MatrixMVP", "g_ColorMatrix"):
            for k in range(4):
                values[f"hlslcc_mtx4x4{name}[{k}]"] = values[f"{name}[{k}]"] = IDENTITY[k]
        vertex_source, fragment_source = part.program(material["keywords"])
        if "_GrabTexture" in fragment_source or "_CameraOpaqueTexture" in fragment_source:
            raise ValueError("reads the picture behind it")
        vertex = Program(vertex_source, values, {"VERTEX"})
        graph, inputs = Graph(), {}
        for name, nodes in vertex.outputs.items():
            inputs[name] = [graph.const(vertex.graph.value(n)) if vertex.graph.value(n) is not None
                            else graph.add("input", f"{name}.{'xyzw'[k]}") for k, n in enumerate(nodes)]
        fragment = Program(fragment_source, values, {"FRAGMENT"}, graph=graph, inputs=inputs)
        target = fragment.outputs.get("SV_Target0") or next(iter(fragment.outputs.values()))
        target = (list(target) + [graph.const(1)] * 4)[:4]
        rows, out = node_list(graph, target + [fragment.discard])
        # What the fragment stage reads: varyings (from the vertex stage) and values that change with time.
        varying, nodes = [], []
        for row in rows:
            if row[0] == "input":
                name, _, part_name = row[1].rpartition(".")
                if name in ("gl_FragCoord", "gl_FrontFacing") or row[1] == "gl_FrontFacing":
                    raise ValueError(f"uses {row[1]}")
                varying.append(row[1])
                if name in vertex.outputs:
                    nodes.append(vertex.outputs[name]["xyzw".index(part_name)])
                else:
                    nodes.append(vertex.graph.add("input", row[1]))
        place_of = {name: k for k, name in enumerate(varying)}
        rows = [["attribute", place_of[r[1]]] if r[0] == "input" else r for r in rows]
        position = vertex.outputs.get("gl_Position") or vertex.outputs["SV_POSITION"]
        samplers = {}
        for name in {r[1] for r in rows if r[0] == "tex"}:
            slot = material["textures"].get(name)
            samplers[name] = slot["texture"] if slot and slot["texture"] else shader.textures.get(name, "white")
        source = python_source(vertex.graph, list(position[:3]) + nodes)
        for line in source.splitlines():
            if "get('" in line:
                self.free.add(line.split("get('")[1].split("'")[0])
        queue = material["queue"]
        if queue is None or queue < 0:
            base, _, more = str(shader.queue or "Geometry").partition("+")
            queue = QUEUES.get(base.strip().title().replace("test", "Test"), 3000) + int(more or 0)
        return {"name": material["name"], "shader": shader.name, "state": state, "queue": queue, "vertex": source,
                "resting": resting, "varyings": len(varying), "fragment": rows, "outputs": out, "samplers": samplers}


# --- the folder
def animated_names(prefab):
    """{node: uniform names its clips and scripts change}."""
    found = {}
    for clip in prefab["clips"]:
        for row in clip["floats"]:
            if row["name"].startswith("material."):
                found.setdefault(row["node"], set()).add(row["name"].split(".")[1])
    for script in prefab["scripts"]:
        if "m_fScrollSpeedX" in script:
            found.setdefault(script["node"], set()).add("_MainTex_ST")
    for line in prefab["lines"]:                         # a beam repeats its picture by its length
        found.setdefault(line["node"], set()).add("_MainTex_ST")
    return found


def export(folder, record, library, book, anchors, start, seconds, fps, camp, ground=0.22, report=print):
    folder = Path(folder)
    (folder / "textures").mkdir(parents=True, exist_ok=True)
    materials = Materials(library, book)
    log = record["events"]
    prefabs, numbers, instances, tracks, missing, unplaced = [], {}, [], [], {}, 0
    last = record["frames"][-1]
    for number, row in enumerate(log["rows"]):
        beam = row["kind"] == "MoveBeamDuration"
        if not beam and not row["kind"].startswith("TriggerParticle"):
            continue
        data = log["statics"][row["data"]]
        begin = row["frame"] * TICK - start
        if begin > seconds or not data.get("resourceName"):
            continue
        tick = row["kind"].endswith("Tick")
        if tick:
            stop = vanish = begin + data.get("lifeTime", 0)
        else:
            stop = ((row["end"] if row["end"] is not None else last) * TICK) - start
            vanish = stop + data.get("iDelayDisappearTime", 0) / 1000
        if vanish < 0 or not (beam or visible(row, data, log["objects"], camp)):
            continue
        name = data["resourceName"]
        wearer = log["objects"].get(row["actors"].get("targetId" if data.get("bUseTargetSkinEffect") else "self")) or {}
        hero = wearer.get("kind") == 0                   # actor kinds: 0 hero, 1 monster or minion, 2 building
        prefab = library.prefab(name, wearer["config"] if hero else 0, wearer["skin"] if hero else 0)
        if prefab is None:
            missing[name] = missing.get(name, 0) + 1
            continue
        first = max(begin, -LEAD) if tick or begin > -LEAD else begin
        times = np.r_[np.arange(first, min(vanish, seconds) + 1 / fps, 1 / fps)] if begin > -LEAD else \
            np.arange(-LEAD, min(vanish, seconds) + 1 / fps, 1 / fps)
        ends = beam_ends(row, data, anchors, times) if beam else None
        matrices = ends and ends[0] if beam else place(row, data, anchors, times, ground)
        if matrices is None or not np.isfinite(matrices).all():
            unplaced += 1
            continue
        if np.abs(matrices - matrices[0]).max() < 1e-5:
            matrices = matrices[:1]
        if id(prefab) not in numbers:
            numbers[id(prefab)] = len(prefabs)
            prefabs.append(compiled(prefab, materials))
        scaling = data.get("scaling") or (1, 1, 1)
        if data.get("useScalingInt"):
            scaling = [v / 1000 for v in data.get("scalingInt", (1000, 1000, 1000))]
        real = bool(data.get("bUseRealScaling") or data.get("bOnlyScaleRoot"))
        instances.append({
            "prefab": numbers[id(prefab)], "event": number, "action": row["action"], "begin": round(begin, 4),
            "stop": round(stop, 4), "vanish": round(vanish, 4), "speed": row["speed"] if data.get("applyActionSpeedToParticle") else 1.0,
            "clip_speed": row["speed"] if data.get("applyActionSpeedToAnimation") else 1.0,
            "root_scale": (float(scaling[0]) if real else 1.0) * float(row["dynamic"].get("particleScale") or 1),
            "own_scale": bool(data.get("bindPointName")) or real,
            "scaling": [1, 1, 1] if real else [float(v) for v in scaling],
            "track": len(tracks), "track_begin": float(times[0]), "actor": row["actors"].get("self")})
        tracks.append(matrices[:, :3].astype(np.float32))
        if beam:
            instances[-1]["beam"] = {"track": len(tracks), "repeat": None if data.get("bIgnoreLength") else float(data.get("textureScale") or 0)}
            tracks.append(ends[1][:, :3].astype(np.float32))
    images = {}
    for row in materials.rows:
        for value in row["samplers"].values():
            if value in library.textures:
                images[value] = library.textures[value]
    for key, image in images.items():
        (folder / "textures" / f"{key}.png").write_bytes(image["png"])
    data = {"fps": fps, "seconds": seconds, "start": start, "prefabs": prefabs, "instances": instances, "materials": materials.rows,
            "meshes": library.meshes, "textures": {k: {"name": v["name"], "wrap": v["wrap"], "point": v["point"]} for k, v in images.items()}}
    (folder / "effects.json").write_text(json.dumps(data, default=plain))
    arrays = {f"a{k}": v for k, v in enumerate(library.arrays)}
    arrays.update({f"t{k}": v for k, v in enumerate(tracks)})
    np.savez_compressed(folder / "arrays.npz", **arrays)
    return {"instances": len(instances), "prefabs": len(prefabs), "materials": len(materials.rows), "textures": len(images),
            "not_in_game_files": missing, "unplaced": unplaced, "materials_skipped": materials.problems,
            "runtime_inputs": sorted(n for n in materials.free if not n.startswith("in_"))}


def plain(value):
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, np.ndarray):
        return value.tolist()
    raise TypeError(type(value).__name__)


def visible(row, data, objects, camp):
    """Whether the side the match is watched from is shown this effect."""
    caster = objects.get(row["actors"].get("self")) or {}
    side = caster.get("camp")
    if not row["kind"].endswith("Tick") and row["dynamic"].get("canShow") is None:
        return False
    if side in (1, 2):
        if data.get("bInvisibleEnemy") and side != camp:
            return False
        if data.get("bInvisibleTeamNotSelf") and data.get("bInvisibleEnemy"):
            return False                                 # only the player who casts sees it: aiming help
    return True


def compiled(prefab, materials):
    """A prefab with its materials replaced by numbers of compiled passes."""
    changed = animated_names(prefab)

    def numbers(row):
        return [materials.get(m, changed.get(row["node"], ())) if m else [] for m in row["materials"]]
    out = {k: prefab[k] for k in ("name", "nodes", "clips", "scripts")}
    out["meshes"] = [{**row, "materials": numbers(row)} for row in prefab["meshes"]]
    out["trails"] = [{**row, "materials": numbers(row)} for row in prefab["trails"]]
    out["lines"] = [{**row, "materials": numbers(row)} for row in prefab["lines"]]
    drawn = lambda row, part: row.get(part) and {**row[part], "materials": numbers({"node": row["node"], "materials": row[part]["materials"]})}
    out["systems"] = [{**row, "renderer": drawn(row, "renderer"), "trail": drawn(row, "trail")} for row in prefab["systems"]]
    return out

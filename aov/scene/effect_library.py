"""Effect prefabs of the game, found by the resource path an action names and read into plain data.

    library = EffectLibrary(store, [(hero id, skin slot), ...])
    prefab = library.prefab("prefab_skill_effects/hero_skill_effects/136_wuzetian/wuzetian_hurt01")

Bundles offer their assets under the Java hash of the lower-case path (unity_montage_models.path_hash). Full-quality
bundles are searched first, the low-detail ones (..._low) second. A prefab becomes:

    nodes      [{name, parent, position, rotation, scale, active}]     Unity space, parents before children
    clips      [{node, loop, length, tracks, floats}]                  legacy Animation / Animator motion of the nodes
    systems    [{node, settings, renderer}]                            Unity's own field names, disabled modules left out
    meshes     [{node, mesh, materials, bones}]    trails [{node, ...}]
Materials, meshes and textures are shared by key across prefabs (library.materials, library.meshes, library.textures);
sampled curves and animation tracks are numbers of library.arrays.
"""
import hashlib
from pathlib import PurePosixPath

import numpy as np

from aov.scene.hero_model import ObjectIndex, bone_weights, decode_texture, read_mesh
from aov.scene.unity_anim import decode_muscle_clip, decode_self_clip
from aov.scene.unity_montage_models import path_hash

CURVE_POINTS = 129                                      # samples kept of a curve or gradient over 0..1
SAMPLE_RATE = 60                                        # of node animation
COMMON = ("battleeffect_", "skill_", "battle_common_misc", "level_commoneffect")
DETAIL = ("_hd", "", "_mid", "_low", "_lowest")       # name endings of the versions of one effect, best first
HERO_EFFECTS = "prefab_skill_effects/hero_skill_effects"
SHADERS = "assetbundle/shaders.assetbundle"


def _plain(name):
    return name.endswith(".assetbundle") and "_raw" not in name


class EffectLibrary:
    def __init__(self, store, heroes):
        self.store = store
        self.bundles = []
        full, low, self.folders = [], [], {}
        for hero, skin in heroes:
            for folder, prefix in (("skin", f"{hero}{skin + 1}_"), ("hero", f"{hero}_")):
                for rel in store.find_resources(f"assetbundle/battle/{folder}",
                                                lambda n: n.startswith(prefix) and _plain(n)):
                    (low if "_low" in rel else full).append(rel)
                    if folder == "hero":                 # assetbundle/battle/hero/536_ninja_battle_base...
                        self.folders.setdefault(hero, rel.rsplit("/", 1)[-1].split("_battle")[0])
        common = store.find_resources("assetbundle", lambda n: n.startswith(COMMON) and _plain(n))
        common.sort(key=lambda rel: "_hd" not in rel)
        npc = store.find_resources("assetbundle/npc", lambda n: n.startswith("charbattle") and _plain(n)
                                   and "heroskin" not in n)
        self.assets, self.asked = {}, set()
        self.unreadable = []
        offers, bad = store.assets(dict.fromkeys(full + common + npc + low))
        self.unreadable += bad.items()
        for rel, assets in offers.items():
            for key, path_id in assets.items():
                self.assets.setdefault(key, (rel, path_id))
        self.indexes = {}
        self.materials, self.meshes, self.textures, self.prefabs = {}, {}, {}, {}
        self.material_index = {}
        self.arrays, self._array_ids = [], {}

    def index(self, rel):
        if rel not in self.indexes:
            self.indexes[rel] = ObjectIndex(self.store, rel)
        return self.indexes[rel]

    def find(self, resource, hero=0, skin=0):
        """(bundle, path id) of a resource path, or None; the look of the skin its hero wears comes first."""
        path = str(PurePosixPath(resource.replace("\\", "/")))
        if path.endswith(".prefab"):
            path = path[:-7]
        paths = [path]
        if skin and hero in self.folders:                # SkinResourceHelper.GetSkinResourceName
            paths.insert(0, f"{HERO_EFFECTS}/{self.folders[hero]}/{hero}{skin:02}/{path.rsplit('/', 1)[-1]}")
        for path in paths:
            for detail in DETAIL:
                found = self._offered(path_hash(path + detail))
                if found:
                    return found
        return None

    def _offered(self, key):
        """(bundle, path id): in the bundles of this match, else where the game's list says (a hero may use another's effect)."""
        if key not in self.assets:
            rel = self.store.where(key)
            if rel is None or rel in self.asked:
                return None
            self.asked.add(rel)
            offers, bad = self.store.assets([rel])
            self.unreadable += bad.items()
            for other, path_id in offers.get(rel, {}).items():
                self.assets.setdefault(other, (rel, path_id))
        return self.assets.get(key)

    # --- shared data
    def array(self, values):
        values = np.asarray(values, dtype=np.float32)
        key = hashlib.md5(values.tobytes() + str(values.shape).encode()).digest()
        if key not in self._array_ids:
            self._array_ids[key] = len(self.arrays)
            self.arrays.append(values)
        return self._array_ids[key]

    def _curve(self, value):
        """MinMaxCurve -> {"c": [low, high]}: arrays of CURVE_POINTS samples; a particle draws its place between them."""
        kind, top = value["minMaxState"], value["scalar"]
        if kind == 0:
            low = high = np.full(CURVE_POINTS, top)
        elif kind == 3:
            low, high = np.full(CURVE_POINTS, value["minScalar"]), np.full(CURVE_POINTS, top)
        else:
            high = top * sample_curve(value["maxCurve"]["m_Curve"])
            low = top * sample_curve(value["minCurve"]["m_Curve"]) if kind == 2 else high
        return {"c": [self.array(low), self.array(high)]}

    def _gradient(self, value):
        kind = value["minMaxState"]
        flat = lambda c: np.tile([c["r"], c["g"], c["b"], c["a"]], (CURVE_POINTS, 1))
        if kind == 0:
            low = high = flat(value["maxColor"])
        elif kind == 2:
            low, high = flat(value["minColor"]), flat(value["maxColor"])
        else:
            high = sample_gradient(value["maxGradient"])
            low = sample_gradient(value["minGradient"]) if kind == 3 else high
        return {"g": [self.array(low), self.array(high)], "random": kind == 4}

    def _settings(self, value):
        """A particle module with curves and gradients sampled and disabled parts dropped."""
        if isinstance(value, dict):
            if "minMaxState" in value:
                return self._gradient(value) if "maxGradient" in value else self._curve(value)
            if value.get("enabled") is False or value.get("enabled") == 0:
                return None
            if set(value) == {"m_FileID", "m_PathID"}:
                return value["m_PathID"]
            if set(value) <= {"x", "y", "z", "w"}:
                return [value[k] for k in "xyzw" if k in value]
            return {k: self._settings(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [self._settings(v) for v in value]
        return value

    def material(self, pointer, index):
        key = str(pointer["m_PathID"])
        found = index.objects.get((pointer["m_PathID"], "Material"))
        if not pointer["m_PathID"] or found is None:
            return None
        if key not in self.materials:
            tree = found[0].read_typetree()
            saved = tree["m_SavedProperties"]
            keywords = tree.get("m_ValidKeywords")
            if keywords is None:
                keywords = (tree.get("m_ShaderKeywords") or "").split()
            textures = {}
            for name, slot in saved["m_TexEnvs"]:
                textures[name] = {"texture": self.texture(slot["m_Texture"], index),
                                  "st": [slot["m_Scale"]["x"], slot["m_Scale"]["y"], slot["m_Offset"]["x"], slot["m_Offset"]["y"]]}
            self.materials[key] = {
                "name": tree["m_Name"], "shader": tree["m_Shader"]["m_PathID"], "keywords": sorted(keywords),
                "queue": tree.get("m_CustomRenderQueue", -1), "textures": textures,
                "floats": {**dict(saved["m_Floats"]), **dict(saved.get("m_Ints") or [])},
                "colors": {n: [c["r"], c["g"], c["b"], c["a"]] for n, c in saved["m_Colors"]}}
            self.material_index[key] = index
        return key

    def texture(self, pointer, index):
        key = str(pointer["m_PathID"])
        found = index.objects.get((pointer["m_PathID"], "Texture2D"))
        if not pointer["m_PathID"] or found is None:
            return None
        if key not in self.textures:
            texture = found[0].read()
            try:
                png = decode_texture(texture, found[1])
            except ValueError as exc:
                self.unreadable.append((texture.m_Name, str(exc)))
                return None
            settings = texture.m_TextureSettings
            self.textures[key] = {"name": texture.m_Name, "png": png, "point": int(settings.m_FilterMode) == 0,
                                  "wrap": [int(getattr(settings, "m_WrapU", 0) or 0), int(getattr(settings, "m_WrapV", 0) or 0)]}
        return key

    def mesh(self, pointer, index):
        key = str(pointer["m_PathID"])
        found = index.objects.get((pointer["m_PathID"], "Mesh"))
        if found is None:
            return BUILTIN_MESHES.get(pointer["m_PathID"]) if pointer["m_FileID"] else None
        if key not in self.meshes:
            from UnityPy.helpers.MeshHelper import MeshHandler
            mesh = read_mesh(found)
            handler = MeshHandler(mesh)
            handler.process()
            count = len(handler.m_Vertices)
            data = {"position": np.asarray(handler.m_Vertices, float)[:, :3]}
            for name, field, width in (("normal", "m_Normals", 3), ("tangent", "m_Tangents", 4), ("color", "m_Colors", 4),
                                       ("uv0", "m_UV0", 4), ("uv1", "m_UV1", 4), ("uv2", "m_UV2", 4)):
                rows = getattr(handler, field, None)
                if rows is not None and len(rows) == count:
                    rows = np.asarray(rows, float)
                    data[name] = np.pad(rows, ((0, 0), (0, max(0, width - rows.shape[1]))))[:, :width]
            if data.get("color") is not None and data["color"].max(initial=0) > 1.001:
                data["color"] = data["color"] / 255
            entry = {"name": mesh.m_Name, **{k: self.array(v) for k, v in data.items()},
                     "triangles": [np.asarray(t, int).reshape(-1, 3).tolist() for t in handler.get_triangles()]}
            if handler.m_BoneIndices is not None and len(mesh.m_BindPose):
                indices = np.zeros((count, 4), int)
                weights = np.zeros((count, 4))
                rows = np.asarray(handler.m_BoneIndices, int).reshape(count, -1)[:, :4]
                indices[:, :rows.shape[1]] = rows
                if handler.m_BoneWeights is not None:
                    values = bone_weights(handler).reshape(count, -1)[:, :4]
                    weights[:, :values.shape[1]] = values
                else:
                    weights[:, 0] = 1
                entry["bones"], entry["weights"] = self.array(indices), self.array(weights)
                entry["binds"] = self.array([[[getattr(m, f"e{i}{j}") for j in range(4)] for i in range(4)] for m in mesh.m_BindPose])
            self.meshes[key] = entry
        return key

    # --- prefabs
    def prefab(self, resource, hero=0, skin=0):
        """The prefab a resource path names (None if the game does not have it), read once."""
        found = self.find(resource, hero, skin)
        if found is None:
            return None
        if found not in self.prefabs:
            self.prefabs[found] = self._read(*found)
        return self.prefabs[found]

    def _read(self, rel, path_id):
        index = self.index(rel)
        root = index.objects.get((path_id, "GameObject"))
        if root is None:
            return None
        out = {"name": root[0].read_typetree()["m_Name"], "bundle": rel, "nodes": [], "clips": [], "systems": [],
               "meshes": [], "trails": [], "lines": [], "scripts": []}
        places, waiting = {}, []

        def walk(object_id, parent, path):
            tree = index.objects[object_id, "GameObject"][0].read_typetree()
            node, transform = len(out["nodes"]), None
            parts = []
            for pair in tree["m_Component"]:
                pointer = pair["component"] if isinstance(pair, dict) else pair[1]
                for kind in COMPONENTS:
                    if (pointer["m_PathID"], kind) in index.objects:
                        entry = index.objects[pointer["m_PathID"], kind][0]
                        if kind == "MonoBehaviour":
                            parts.append((kind, self._script(entry)))
                        else:
                            try:
                                parts.append((kind, entry.read_typetree()))
                            except ValueError as problem:        # one part that cannot be read does not cost the whole fight
                                if kind in ("Transform", "RectTransform"):
                                    raise
                                print(f"{path or tree['m_Name']}: {kind} cannot be read, {problem}")
                        if kind in ("Transform", "RectTransform"):
                            transform = parts.pop()[1]
                            places[pointer["m_PathID"]] = node
            xyz = lambda v: [v[k] for k in "xyzw" if k in v]
            out["nodes"].append({"name": tree["m_Name"], "parent": parent, "path": path, "active": bool(tree["m_IsActive"]),
                                 "position": xyz(transform["m_LocalPosition"]), "rotation": xyz(transform["m_LocalRotation"]),
                                 "scale": xyz(transform["m_LocalScale"])})
            waiting.append((node, parts))
            for child in transform["m_Children"]:
                kid = index.objects.get((child["m_PathID"], "Transform"))
                if kid:
                    owner = kid[0].read_typetree()["m_GameObject"]["m_PathID"]
                    name = index.objects[owner, "GameObject"][0].read_typetree()["m_Name"]
                    walk(owner, node, f"{path}/{name}" if path else name)
        walk(path_id, -1, "")
        for node, parts in waiting:
            self._components(out, node, parts, index, places)
        return out

    @staticmethod
    def _script(entry):
        try:
            return entry.read_typetree()
        except Exception:                                # no type tree: what the script does is not known
            return None

    def _components(self, out, node, parts, index, places):
        kinds = {}
        for kind, tree in parts:
            kinds.setdefault(kind, tree)
        for kind, tree in parts:
            if kind == "MonoBehaviour":
                if tree:
                    out["scripts"].append({"node": node, **{k: v for k, v in tree.items()
                                                            if not k.startswith("m_Game") and k not in ("m_Script", "m_Name")}})
                continue
            if tree.get("m_Enabled") in (0, False):
                continue
            if kind in ("Animation", "Animator"):
                out["clips"] += self._motion(out, node, kind, tree, index)
            elif kind == "ParticleSystem":
                renderer = kinds.get("ParticleSystemRenderer")
                if renderer:
                    out["systems"].append(self._system(node, tree, renderer, index, places))
            elif kind in ("MeshRenderer", "SkinnedMeshRenderer"):
                source = tree if kind == "SkinnedMeshRenderer" else kinds.get("MeshFilter")
                mesh = self.mesh(source["m_Mesh"], index) if source else None
                if mesh:
                    row = {"node": node, "mesh": mesh, "order": tree.get("m_SortingOrder", 0),
                           "materials": [self.material(m, index) for m in tree["m_Materials"]]}
                    if kind == "SkinnedMeshRenderer" and tree["m_Bones"]:
                        row["bones"] = [places.get(b["m_PathID"], node) for b in tree["m_Bones"]]
                    out["meshes"].append(row)
            elif kind in ("TrailRenderer", "LineRenderer"):
                shape = tree["m_Parameters"]
                own = {"time": tree["m_Time"], "step": tree["m_MinVertexDistance"]} if kind == "TrailRenderer" else {}
                out["trails" if own else "lines"].append({
                    "node": node, "order": tree.get("m_SortingOrder", 0), **own,
                    "materials": [self.material(m, index) for m in tree["m_Materials"]],
                    "width": self.array(shape["widthMultiplier"] * sample_curve(shape["widthCurve"]["m_Curve"])),
                    "color": self.array(sample_gradient(shape["colorGradient"])),
                    "alignment": shape["alignment"], "texture_mode": shape["textureMode"]})

    def _system(self, node, tree, renderer, index, places):
        shape = tree["ShapeModule"]
        shape_mesh = self.mesh(shape["m_Mesh"], index) if shape["enabled"] and shape["type"] in (6, 13, 14) else None
        children = [{"node": places.get(self._owner(row["emitter"], index), -1), "type": row["type"],
                     "properties": row["properties"], "chance": row.get("emitProbability", 1)}
                    for row in tree["SubModule"]["subEmitters"]] if tree["SubModule"]["enabled"] else []
        settings = self._settings({k: v for k, v in tree.items() if k not in ("m_GameObject", "SubModule", "CollisionModule",
                                                                           "TriggerModule", "LightsModule")})
        out = {"node": node, "settings": settings, "shape_mesh": shape_mesh, "children": children, "renderer": None}
        if renderer["m_Enabled"] and renderer["m_RenderMode"] != 5:
            keep = ("m_RenderMode", "m_SortMode", "m_MinParticleSize", "m_MaxParticleSize", "m_CameraVelocityScale",
                    "m_VelocityScale", "m_LengthScale", "m_SortingFudge", "m_SortingOrder", "m_NormalDirection", "m_RenderAlignment",
                    "m_Pivot", "m_Flip", "m_UseCustomVertexStreams", "m_VertexStreams", "m_ApplyActiveColorSpace")
            streams = renderer.get("m_VertexStreams")
            out["renderer"] = {**self._settings({k: renderer[k] for k in keep if k in renderer}),
                               "m_VertexStreams": list(streams) if streams is not None else None,
                               "materials": [self.material(m, index) for m in renderer["m_Materials"]],
                               "meshes": [m for m in (self.mesh(renderer[k], index) for k in ("m_Mesh", "m_Mesh1", "m_Mesh2", "m_Mesh3")
                                                      if k in renderer) if m] if renderer["m_RenderMode"] == 4 else []}
        if renderer["m_Enabled"] and tree.get("TrailModule", {}).get("enabled") and len(renderer["m_Materials"]) > 1:
            out["trail"] = {"materials": [self.material(renderer["m_Materials"][1], index)], "order": renderer["m_SortingOrder"]}
        return out

    @staticmethod
    def _owner(pointer, index):
        """Transform id of the object that carries a component."""
        found = index.objects.get((pointer["m_PathID"], "ParticleSystem"))
        if not found:
            return None
        tree = index.objects[found[0].read_typetree()["m_GameObject"]["m_PathID"], "GameObject"][0].read_typetree()
        first = tree["m_Component"][0]
        return (first["component"] if isinstance(first, dict) else first[1])["m_PathID"]

    def _motion(self, out, node, kind, tree, index):
        base = out["nodes"][node]["path"]
        names = {n["path"][len(base):].lstrip("/"): k for k, n in enumerate(out["nodes"])
                 if n["path"] == base or not base or n["path"].startswith(base + "/")}
        if kind == "Animation":
            pointer = tree["m_Animation"] if tree["m_PlayAutomatically"] else None
        else:
            pointer = self._default_clip(tree, index)
        found = index.objects.get((pointer["m_PathID"], "AnimationClip")) if pointer else None
        if found is None:
            return []
        data = found[0].read_typetree()
        try:
            if data.get("m_SelfClipSize", 0) > 0:
                clip = decode_self_clip(data)
            else:
                properties = {}
                for renderer in out["meshes"]:
                    path = out["nodes"][renderer["node"]]["path"][len(base):].lstrip("/")
                    properties[path] = [p for m in renderer["materials"] if m for part in ("floats", "colors")
                                        for p in self.materials[m][part]] + \
                                       [f"{t}_ST" for m in renderer["materials"] if m for t in self.materials[m]["textures"]]
                clip = decode_muscle_clip(data, names, properties)
        except ValueError as exc:
            self.unreadable.append((data["m_Name"], str(exc)[:100]))
            return []
        length = max(clip.duration, 1 / SAMPLE_RATE)
        times = np.linspace(0, length, max(2, round(length * SAMPLE_RATE) + 1))
        wrap = tree.get("m_WrapMode") or clip.wrap_mode
        muscle = data.get("m_MuscleClip") or {}
        loop = wrap == 2 or kind == "Animator" and bool(muscle.get("m_LoopTime"))
        row = {"node": node, "loop": loop, "length": length, "tracks": [], "floats": []}
        for path, tracks in clip.tracks.items():
            if path in names:
                row["tracks"].append({"node": names[path], **{p: self.array(f(times)) for p, f in tracks.items()}})
        for (path, name), values in clip.floats.items():
            if path in names:
                row["floats"].append({"node": names[path], "name": name, "values": self.array(values(times)[:, 0])})
        return [row]

    @staticmethod
    def _default_clip(tree, index):
        controller = index.objects.get((tree["m_Controller"]["m_PathID"], "AnimatorController"))
        if controller is None:
            return None
        data = controller[0].read_typetree()
        clips = data.get("m_AnimationClips") or []
        try:
            machine = data["m_Controller"]["m_StateMachineArray"][0]["data"]
            state = machine["m_StateConstantArray"][machine["m_DefaultState"]]["data"]
            return clips[state["m_BlendTreeConstantArray"][0]["data"]["m_NodeArray"][0]["data"]["m_ClipID"]]
        except (KeyError, IndexError):
            return clips[0] if clips else None


COMPONENTS = ("Transform", "RectTransform", "ParticleSystem", "ParticleSystemRenderer", "MeshFilter", "MeshRenderer",
              "SkinnedMeshRenderer", "TrailRenderer", "LineRenderer", "Animation", "Animator", "MonoBehaviour")
BUILTIN_MESHES = {10202: "cube", 10207: "sphere", 10209: "plane", 10210: "quad"}


def sample_curve(keys, points=CURVE_POINTS):
    """Values of a Unity AnimationCurve (Hermite keys; an infinite slope is a step) at evenly spaced times 0..1."""
    if not keys:
        return np.zeros(points)
    t = np.linspace(0, 1, points)
    time, value, slope_in, slope_out = (np.array([k[n] for k in keys], float) for n in ("time", "value", "inSlope", "outSlope"))
    k = np.clip(np.searchsorted(time, t, side="right") - 1, 0, max(0, len(keys) - 2))
    if len(keys) == 1:
        return np.full(points, value[0])
    span = np.maximum(time[k + 1] - time[k], 1e-9)
    u = np.clip((t - time[k]) / span, 0, 1)
    a, b = slope_out[k], slope_in[k + 1]
    step = ~(np.isfinite(a) & np.isfinite(b))
    a, b = np.where(step, 0, a), np.where(step, 0, b)
    smooth = ((2 * u**3 - 3 * u**2 + 1) * value[k] + (u**3 - 2 * u**2 + u) * span * a
              + (3 * u**2 - 2 * u**3) * value[k + 1] + (u**3 - u**2) * span * b)
    return np.where(step, np.where(u < 1, value[k], value[k + 1]), smooth)


def sample_gradient(gradient, points=CURVE_POINTS):
    """RGBA rows of a Unity Gradient at evenly spaced times 0..1."""
    t = np.linspace(0, 1, points)
    out = np.empty((points, 4))
    for channels, count, clock in (("rgb", gradient["m_NumColorKeys"], "ctime"), ("a", gradient["m_NumAlphaKeys"], "atime")):
        times = np.array([gradient[f"{clock}{k}"] for k in range(count)]) / 65535
        for channel in channels:
            values = np.array([gradient[f"key{k}"][channel] for k in range(count)])
            column = "rgba".index(channel)
            if gradient["m_Mode"] == 1:                  # fixed: the colour of the next key
                out[:, column] = values[np.minimum(np.searchsorted(times, t), count - 1)]
            else:
                out[:, column] = np.interp(t, times, values)
    return out

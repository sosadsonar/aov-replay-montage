"""Skill effects (VFX) for the montage, driven by the simulator's casts.

For every simulated skill or basic attack in the clip window, the cast's action
(action_rules) lists its TriggerParticle effects and SpawnBulletTick bullets.
Each effect prefab is looked up by name in the hero's battle bundles (skin,
base and battleskill, LOD3 names end in _low). Its particle renderers' main
texture becomes a glowing star of three quads (one on the ground, two upright)
sized from the particle system's start size; bullets with a MoveBulletDuration
travel their scripted distance at their velocity along the cast direction.

glTF has no particle systems, so this is a stand-in that keeps the game's own
textures, timing, placement and direction. Visibility is a STEP scale channel
per instance with its own three keyframes.
"""
import io
import math

import numpy as np
from PIL import Image

from aov.replay.replay_motion import TICK
from aov.scene.hero_model import decode_texture

MAX_INSTANCES = 700
EDGE_ALPHA = 40                       # of 255, mean along one edge of a particle picture
DEFAULT_SIZE = {"skill": 2.6, "attack": 1.1, "bullet": 1.2}
DEFAULT_BULLET = (8.0, 20.0)


class EffectAssets:
    """Effect prefab name -> (texture png, has alpha, size) for one hero."""

    def __init__(self, store, hero_id, skin_bundle):
        self.store = store
        self.objects = {}
        bundles = [skin_bundle] if skin_bundle else []
        for folder, test in (("assetbundle/battle/hero",
                              lambda n: n.startswith(f"{hero_id}_") and ("battle_base_low" in n or "battleskill_low" in n)
                              and "_raw" not in n),):
            bundles += store.find_resources(folder, test)
        self.bundles = []
        for relative in dict.fromkeys(bundles):
            try:
                env, tail = store.bundle(relative)
            except (ValueError, OSError):
                continue
            # Raw siblings hold the textures; register them for path lookups.
            self.bundles.append((relative, env, tail))
            for obj in env.objects:
                if obj.type.name == "GameObject":
                    name = obj.read().m_Name.lower()
                    self.objects.setdefault(name, (obj, relative))
        self.cache = {}
        self.index_cache = {}

    def _index(self, relative):
        if relative not in self.index_cache:
            from aov.scene.hero_model import ObjectIndex
            self.index_cache[relative] = ObjectIndex(self.store, relative)
        return self.index_cache[relative]

    def lookup(self, resource):
        base = resource.rsplit("/", 1)[-1].lower()
        if base in self.cache:
            return self.cache[base]
        found = self.objects.get(base + "_low") or self.objects.get(base)
        result = None
        if found is not None:
            try:
                result = self._extract(found[0].read(), self._index(found[1]))
            except (ValueError, KeyError, AttributeError, OSError):
                result = None
        self.cache[base] = result
        return result

    def _extract(self, game_object, index):
        best, size = None, 0.0
        stack = [game_object.m_Transform.read() if hasattr(game_object, "m_Transform") else None]
        if stack[0] is None:
            components = {p.component.type.name: p.component for p in game_object.m_Component}
            stack = [components["Transform"].read()]
        while stack:
            transform = stack.pop()
            go = transform.m_GameObject.read()
            parts = [pair.component for pair in go.m_Component]
            particle = next((part for part in parts if part.type.name == "ParticleSystem"), None)
            sheet = None
            if particle is not None:
                try:
                    system = particle.read()
                    size = max(size, float(system.InitialModule.startSize.scalar))
                    sheet = getattr(system, "UVModule", None)
                except Exception:  # noqa: BLE001 - optional detail of a complex type
                    pass
            for part in parts:
                kind = part.type.name
                if kind not in ("ParticleSystemRenderer", "MeshRenderer") or best is not None:
                    continue
                renderer = part.read()
                for pointer in renderer.m_Materials:
                    try:
                        material = index.get(pointer, "Material")[0].read()
                    except ValueError:
                        continue
                    envs = dict(material.m_SavedProperties.m_TexEnvs)
                    env = envs.get("_MainTex")
                    if env is None or not env.m_Texture.m_PathID:
                        continue
                    texture, tail = index.get(env.m_Texture, "Texture2D")
                    colors = dict(material.m_SavedProperties.m_Colors)
                    tint = colors.get("_TintColor") or colors.get("_Color")
                    best = _sprite(decode_texture(texture.read(), tail),
                                   None if tint is None else (tint.r, tint.g, tint.b),
                                   sheet if kind == "ParticleSystemRenderer" else None)
                    if best is not None:
                        break
            stack.extend(child.read() for child in transform.m_Children)
        return None if best is None else (best, min(max(size, .6), 6.0) if size else None)


def _sprite(png, tint, sheet):
    """PNG of one particle picture, or None for a texture that reaches its edges: the skin of a mesh or a tiling
    noise, which would show as a rectangle on the flat stand-in."""
    image = Image.open(io.BytesIO(png)).convert("RGBA")
    w, h = image.size
    if (sheet and sheet.enabled and sheet.mode == 0
            and 0 < sheet.tilesX <= w and 0 < sheet.tilesY <= h):
        # Render one frame of a Unity grid flipbook on the static stand-in.
        cols, rows = sheet.tilesX, sheet.tilesY
        first = sheet.startFrame.scalar if sheet.startFrame.minMaxState == 0 else 0
        if sheet.animationType == 1:
            x, y = int(first * cols) % cols, sheet.rowIndex % rows
        else:
            y, x = divmod(int(first * cols * rows) % (cols * rows), cols)
        image = image.crop((x*w//cols, y*h//rows, (x+1)*w//cols, (y+1)*h//rows))
    image.thumbnail((128, 128))
    pixels = np.asarray(image).astype(np.float32)
    if pixels[..., 3].min() > 250:
        # Additive particle textures have no alpha: use brightness instead.
        pixels[..., 3] = pixels[..., :3].max(axis=2)
    if tint is not None:
        pixels[..., :3] *= np.clip(np.array(tint) * 2, 0, 2)
    edges = pixels[[0, -1], :, 3], pixels[:, [0, -1], 3].T
    if max(edge.mean() for pair in edges for edge in pair) > EDGE_ALPHA:
        return None
    out = io.BytesIO()
    Image.fromarray(np.clip(pixels, 0, 255).astype(np.uint8), "RGBA").save(out, format="PNG")
    return out.getvalue()


def _star_mesh(scene, name, material):
    s = .5
    vertices = [(-s, .05, -s), (s, .05, -s), (s, .05, s), (-s, .05, s),
                (-s, 0, 0), (s, 0, 0), (s, 1, 0), (-s, 1, 0),
                (0, 0, -s), (0, 0, s), (0, 1, s), (0, 1, -s)]
    uvs = [(0, 0), (1, 0), (1, 1), (0, 1)] * 3
    faces = []
    for base in (0, 4, 8):
        faces += [(base,), (base + 1,), (base + 2,), (base,), (base + 2,), (base + 3,)]
    attributes = {"POSITION": scene.accessor(vertices, "VEC3", "3f", 5126),
                  "TEXCOORD_0": scene.accessor(uvs, "VEC2", "2f", 5126)}
    return scene.add("meshes", {"name": name, "primitives": [{
        "attributes": attributes, "indices": scene.accessor(faces, "SCALAR", "H", 5123),
        "material": material}]})


def add_effects(scene, animation, store, library, roster, rigs, casts, start, end, bullets=None):
    """Append effect nodes and their channels to `animation`. Returns stats.

    bullets (native.track.Bullet) are the projectiles the game had, with their real paths; without them each cast's
    scripted bullets fly their scripted distance."""
    meshes, assets = {}, {}
    instances = []
    for i, player in enumerate(roster):
        rig = rigs[i]
        assets[i] = EffectAssets(store, player["heroId"], getattr(rig, "bundle", None))
        for time, skill_id, position, facing, dest, _target_index in casts[i]:
            if not start - 2 <= time <= end:
                continue
            spec = library.skill(skill_id)
            if spec is None:
                continue
            kind = "attack" if skill_id // 100 == player["heroId"] and skill_id % 100 < 10 else "skill"
            direction = np.array([math.cos(math.radians(facing)), math.sin(math.radians(facing))])
            for t, length, resource in spec.particles[:2]:
                instances.append((kind == "skill", i, resource, time + t, max(length, .3), position,
                                  None, kind))
            for t, path in spec.bullets[:2] if bullets is None else ():
                bullet = library.action(path)
                if bullet is None or not bullet.particles:
                    continue
                distance, velocity = bullet.bullet_move or DEFAULT_BULLET
                if dest is not None and kind == "attack":
                    distance = float(np.hypot(*(dest - position))) or distance
                travel = distance / velocity
                target = position + direction * distance
                instances.append((kind == "skill", i, bullet.particles[0][2], time + t, travel,
                                  position, target, "bullet"))
    for b in bullets or ():
        t0, t1 = b.ticks[0] * TICK, (b.ticks[-1] + 1) * TICK
        if b.owner is None or t1 <= start or t0 >= end:
            continue
        spec = library.action(b.action)
        if spec is not None and spec.particles:
            instances.append((True, b.owner, spec.particles[0][2], t0, t1 - t0, b.position[0, [0, 2]], b, "bullet"))
    instances.sort(key=lambda row: (not row[0], row[3]))
    instances = instances[:MAX_INSTANCES]
    stats = {"instances": 0, "missing_effect_prefabs": 0, "textures": 0}
    root = scene.node("Skill effects", children=[])
    for priority, i, resource, t0, length, position, target, kind in instances:
        found = assets[i].lookup(resource)
        if found is None:
            stats["missing_effect_prefabs"] += 1
            continue
        png, size = found
        key = (i, resource.lower())
        if key not in meshes:
            view = scene.buffer_view(png)
            image = scene.add("images", {"name": resource.rsplit("/", 1)[-1], "bufferView": view,
                                         "mimeType": "image/png"})
            texture = scene.add("textures", {"source": image})
            material = scene.add("materials", {
                "name": f"VFX {resource.rsplit('/', 1)[-1]}", "doubleSided": True,
                "alphaMode": "BLEND", "extensions": {"KHR_materials_unlit": {}},
                "pbrMetallicRoughness": {"baseColorTexture": {"index": texture}, "metallicFactor": 0},
                "emissiveTexture": {"index": texture}, "emissiveFactor": [1, 1, 1]})
            meshes[key] = _star_mesh(scene, f"VFX {resource.rsplit('/', 1)[-1]}", material)
            stats["textures"] += 1
        scale = size or DEFAULT_SIZE[kind]
        local0, local1 = t0 - start, t0 - start + length
        if local1 <= 0 or local0 >= end - start:
            continue
        node = scene.add("nodes", {"name": f"VFX {kind} {resource.rsplit('/', 1)[-1]}",
                                   "mesh": meshes[key], "scale": [0, 0, 0],
                                   "translation": [float(position[0]), .2, float(position[1])]})
        scene.data["nodes"][root]["children"].append(node)
        times = [0.0, max(local0, 0.0), max(local1, 1e-3)]
        if times[1] <= times[0]:
            times = [max(local0, 0.0), max(local1, 1e-3)]
            scales = [(scale,) * 3, (0, 0, 0)]
        else:
            scales = [(0, 0, 0), (scale,) * 3, (0, 0, 0)]
        _channel(scene, animation, node, "scale", times, scales, "STEP")
        if hasattr(target, "ticks"):
            _follow(scene, animation, node, target, start, end)
        elif target is not None:
            path_times = [max(local0, 0.0), max(local1, max(local0, 0.0) + 1e-3)]
            _channel(scene, animation, node, "translation", path_times,
                     [(float(position[0]), .9, float(position[1])), (float(target[0]), .9, float(target[1]))],
                     "LINEAR")
        stats["instances"] += 1
    return stats


def _follow(scene, animation, node, bullet, start, end):
    """Translation keys along a recorded path; frames in the middle of a straight, even flight are left out."""
    times, points = bullet.ticks * TICK - start, bullet.position + [0, .5, 0]
    k = np.flatnonzero((times >= -TICK) & (times <= end - start + TICK))
    if len(k) < 2:
        scene.data["nodes"][node]["translation"] = points[0 if not len(k) else k[0]].tolist()
        return
    times, points = times[k].clip(0), points[k]
    keep = np.r_[True, (np.abs(np.diff(points, 2, axis=0)) > .02).any(axis=1), True] & np.r_[True, np.diff(times) > 0]
    scene.data["nodes"][node]["translation"] = points[0].tolist()
    if keep.sum() > 1:
        _channel(scene, animation, node, "translation", times[keep], points[keep], "LINEAR")


def _channel(scene, animation, node, path, times, values, interpolation):
    entry = scene.data["animations"][animation]
    inputs = scene.accessor([(float(t),) for t in times], "SCALAR", "f", 5126)
    outputs = scene.accessor([tuple(map(float, v)) for v in values], "VEC3", "3f", 5126)
    entry["channels"].append({"sampler": len(entry["samplers"]), "target": {"node": node, "path": path}})
    entry["samplers"].append({"input": inputs, "output": outputs, "interpolation": interpolation})

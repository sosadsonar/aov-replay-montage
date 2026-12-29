"""Load any hero skin's battle model, rig and animation clips, and add them to a glTF scene.

Resolution chain (all verified on Elsu 196, skin slot 14):

1. Prefab_Characters/Actor_<hero>_Infos.pkg.bytes -> <hero>_<Name>_actorinfo.bytes
   (reflective TLV, see actor_info.py). Skin slot 0 uses ArtPrefabLOD; slot
   k >= 1 uses SkinPrefab[k - 1]. LOD index 2 (LOD3) is the battle prefab.
2. The prefab basename (19615_Elsu_LOD3) names the root GameObject inside
   assetbundle/battle/skin/<prefix>_*_battle_low.assetbundle, or for base skins
   assetbundle/battle/hero/<hero>_*_battle_base_low.assetbundle. The root carries
   a legacy Animation component whose clips live in the bundle's dependencies.
3. Ages/Prefab_Characters/Prefab_Hero/Actor_<hero>_Actions.pkg.bytes holds the
   action timelines (A1, S1, U1, ...); their PlayAnimDuration events name clips.
"""
import io
import sys
import math
import re
import types
from pathlib import PurePosixPath
import xml.etree.ElementTree as ET
import zipfile

import numpy as np
from PIL import Image
import texture2ddecoder

from aov import paths
from aov.paths import SMALL_ZIP
from aov.tables.actor_info import load as load_actor_info
from aov.core.aov_static import resource_payload
from aov.scene.evolved import dressed
from aov.scene.unity_anim import (decode_muscle_clip, decode_self_clip, normalize_quaternions, slerp,
                        unity_to_gltf_rotation, unity_to_gltf_translation)

REFLECT_Z = np.diag([1.0, 1.0, -1.0, 1.0])
LOOPING_CLIPS = re.compile(r"^(Idle|Run|Home)\d*$")


# --------------------------------------------------------------------------
# Configuration packages

def _package_member(store, relative, suffix, dictionary):
    with zipfile.ZipFile(store.path(relative)) as archive:
        # The hero's own file is Prefab_Hero/<dir>/<dir><suffix>; packages can
        # also hold tutorial or trap variants (107_zhaoyun_Tutorail2_actorinfo).
        names = [n for n in archive.namelist()      # some are spelled _ActorInfo (Zuka)
                 if n.lower().endswith(suffix) and len(PurePosixPath(n).parts) >= 2
                 and PurePosixPath(n).name.lower() == PurePosixPath(n).parts[-2].lower() + suffix]
        # Paine's package also holds Prefab_Pet/137_SiMaYi_Pet; prefer heroes.
        names = [n for n in names if n.startswith("Prefab_Hero/")] or names
        if len(names) != 1:
            raise ValueError(f"expected one *{suffix} in {relative}, found {names}")
        return names[0], resource_payload(archive.read(names[0]), dictionary)


def actor_info(store, hero_id, dictionary):
    member, payload = _package_member(
        store, f"{paths.RESOURCES}/Prefab_Characters/Actor_{hero_id}_Infos.pkg.bytes",
        "_actorinfo.bytes", dictionary)
    return member, load_actor_info(payload)


def skin_prefab(info, hero_id, skin_id, known=None):
    """Battle (LOD3) prefab basename for a replay skin id.

    Replay skin ids are zero-based slots (hero-skins-vn.json). Prefab names
    carry the one-based slot: hero id followed by k + 1 (Elsu slot 14 -> 19615;
    the slot-14 match video shows the 19615 textures, not 19614). Slot 0 is the
    base ArtPrefabLOD. SkinPrefab is usually ordered by slot, but not always
    (Butterfly has repeated and "AW1" variant entries), so entries are matched
    by that id prefix. An entry with a SavedSkinId says itself whose it is: the
    slots 33 and up of Nakroth and Butterfly, and Roxie's slot 6.
    A list given as `known` gets the name if the skin has a model of its own.
    """
    wanted = f"{hero_id}{skin_id + 1}"

    def battle_lod(lods):
        lods = [p for p in lods or [] if p]
        return PurePosixPath(lods[-1]).name if lods else None

    candidates = [battle_lod(info.get("ArtPrefabLOD"))]
    candidates += [battle_lod(skin.get("ArtSkinPrefabLOD")) for skin in info.get("SkinPrefab") or [] if skin]
    saved = [battle_lod(skin.get("ArtSkinPrefabLOD")) for skin in info.get("SkinPrefab") or [] if skin and skin_id and skin.get("SavedSkinId") == skin_id]
    for name in saved + [name for name in candidates if name and name.split("_", 1)[0] == wanted]:
        if name:
            if known is not None:
                known.append(name)
            return name
    if skin_id and candidates[0]:       # e.g. Yorn slot 13: named in the tables, no model in the game
        print(f"hero {hero_id}: no model for skin slot {skin_id}, using the base skin", file=sys.stderr)
        return candidates[0]
    raise ValueError(f"hero {hero_id} has no battle prefab named {wanted}_* for skin slot {skin_id}")


def action_clips(store, hero_id, dictionary):
    """Map action names (A1, S1, U1, ...) to their animation and cancel timing."""
    packages = [
        f"{paths.RESOURCES}/Ages/Prefab_Characters/Prefab_Hero/Actor_{hero_id}_Actions.pkg.bytes",
        f"{paths.EXTRA}/Ages/Prefab_Characters/Prefab_Hero/Actor_{hero_id}_ExtendActions.pkg.bytes",
    ]
    actions = {}
    for relative in packages:
        try:
            path = store.path(relative)
        except FileNotFoundError:
            continue                                     # a chess piece has no actions
        with zipfile.ZipFile(path) as archive:
            for member in archive.namelist():
                if not member.lower().endswith(".xml"):
                    continue
                payload = resource_payload(archive.read(member), dictionary)
                if payload.startswith(b"\x22\x4a\x67\x00"):
                    payload = small_file(f"{relative}.contents/{member}") or b""
                if not payload.lstrip(b"\xef\xbb\xbf").startswith(b"<"):
                    continue  # an AES member that native/small_files.py has not decoded here
                root = ET.fromstring(payload)
                row = _action_row(root)
                if row:
                    actions.setdefault(PurePosixPath(member).stem, row)
    return actions


def small_file(name):
    """A small game file decoded by native/small_files.py, or None."""
    if not SMALL_ZIP.exists():
        return None
    with zipfile.ZipFile(SMALL_ZIP) as archive:
        return archive.read(name) if name in archive.NameToInfo else None


def _action_row(root):
    action = root.find("Action")
    if action is None:
        return None
    clip = None
    hits = []
    for track in action.findall("Track"):
        if track.get("enabled") == "false":
            continue
        kind = track.get("eventType")
        for event in track.findall("Event"):
            values = {node.get("name"): node.get("value") for node in event}
            time = float(event.get("time", 0))
            if kind in ("PlayAnimDuration", "PlayAnimationTick") and clip is None and values.get("clipName"):
                clip = {"clip": values["clipName"], "start": time,
                        "length": float(event.get("length") or action.get("length") or 0),
                        "cross_fade": float(values.get("crossFadeTime") or 0.1)}
            if kind in ("SpawnBulletTick", "HitTriggerTick", "HitTriggerDuration",
                        "BulletTriggerDuration", "MoveActorDuration", "OldMoveActorDuration"):
                hits.append(time)
    if clip is None:
        return None
    clip["action_length"] = float(action.get("length") or clip["length"])
    # The action is committed until its first damage/projectile event.
    clip["commit"] = min([h for h in hits if h > 0] or [clip["length"]])
    return clip


# --------------------------------------------------------------------------
# Bundles

def at_detail(store, hero_id, prefab, lod):
    """(bundle, prefab) of the best version this install has: 1 is the finest, 3 the one the names in the tables end in."""
    for level in range(lod, 4):
        name = re.sub(r"_LOD3$", f"_LOD{level}", prefab, flags=re.I)       # Evita's is spelled _Lod3
        try:
            return main_bundle(store, hero_id, name), name
        except ValueError:
            if level == 3:
                raise


def main_bundle(store, hero_id, prefab):
    low = "_low" if prefab.upper().endswith("_LOD3") else ""
    prefix = prefab.split("_", 1)[0]
    candidates = []
    if prefix != f"{hero_id}1":  # slot 0 lives in battle/hero
        slot = int(prefix[3:]) - 1 if prefix[3:].isdigit() else 0
        for start in (prefix, f"{hero_id}{slot:02}"):        # Roxie's 5147 lies in 51406
            candidates += store.find_resources(
                "assetbundle/battle/skin",
                lambda n: n.startswith(start + "_") and n.endswith(f"_battle{low}.assetbundle"))
    candidates += store.find_resources(
        "assetbundle/battle/hero",
        lambda n: n.startswith(f"{hero_id}_") and n.endswith(f"_battle_base{low}.assetbundle"))
    for relative in candidates:
        env, _ = store.bundle(relative)
        for obj in env.objects:
            if obj.type.name == "GameObject" and obj.read().m_Name.lower() == prefab.lower():
                return relative
    raise ValueError(f"no battle bundle contains prefab {prefab} (tried {candidates})")


def prefab_root(env, prefab):
    """The root GameObject of a prefab. Two of Keera's skins hold two of that name: the one with more bones is the finer."""
    roots = [o.read() for o in env.objects if o.type.name == "GameObject" and o.read().m_Name.lower() == prefab.lower()]
    if not roots:
        raise ValueError(f"no root is named {prefab}")

    def bones(game_object):
        total, waiting = 0, [game_object]
        while waiting:
            one = waiting.pop()
            for pair in one.m_Component:
                if pair.component.type.name == "SkinnedMeshRenderer":
                    total += len(pair.component.read().m_Bones)
                elif pair.component.type.name == "Transform":
                    waiting += [c.read().m_GameObject.read() for c in pair.component.read().m_Children]
        return total
    return roots[0] if len(roots) == 1 else max(roots, key=bones)


class ObjectIndex:
    """Path-id lookup across a bundle, its declared dependencies and, in turn, theirs."""

    def __init__(self, store, relative):
        self.store = store
        self.objects = {}
        env, _ = store.bundle(relative)
        bundle = next(o.read() for o in env.objects if o.type.name == "AssetBundle")
        self.dependencies = list(bundle.m_Dependencies)
        self.unreadable = []
        waiting, seen = [relative] + self.dependencies, set()
        while waiting:
            rel = waiting.pop(0)
            if rel in seen:
                continue
            seen.add(rel)
            try:
                dep_env, tail = store.bundle(rel)
            except FileNotFoundError:
                continue
            except (ValueError, OSError) as exc:
                if rel == relative:
                    raise
                self.unreadable.append((rel, str(exc)[:120]))
                continue
            for obj in dep_env.objects:
                self.objects.setdefault((obj.path_id, obj.type.name), (obj, tail))
                if obj.type.name == "AssetBundle":
                    waiting += obj.read().m_Dependencies
        self.loaded = seen

    def get(self, pointer, type_name):
        found = self.objects.get((pointer.m_PathID, type_name))
        if found is None:
            raise ValueError(f"{type_name} {pointer.m_PathID} is not in the bundle or its dependencies")
        return found


# --------------------------------------------------------------------------
# Textures and meshes

ASTC_BLOCKS = {48: 4, 49: 5, 50: 6, 51: 8, 52: 10, 53: 12, 54: 4, 55: 5, 56: 6, 57: 8, 58: 10, 59: 12}


PLAIN_FORMATS = {1: 1, 2: 2, 3: 3, 4: 4, 5: 4, 7: 2, 13: 2, 14: 4, 63: 1}      # Unity format: bytes per pixel


def plain_pixels(data, count, fmt):
    """RGBA bytes of the uncompressed formats."""
    out = np.full((count, 4), 255, np.uint8)
    size = PLAIN_FORMATS[fmt]
    if size == 2:
        value = np.frombuffer(data, "<u2", count).astype(np.uint32)
        # (shift, bits) of red, green, blue, alpha: ARGB4444, RGB565, RGBA4444
        fields = {2: ((8, 4), (4, 4), (0, 4), (12, 4)), 7: ((11, 5), (5, 6), (0, 5)), 13: ((12, 4), (8, 4), (4, 4), (0, 4))}[fmt]
        for channel, (shift, bits) in enumerate(fields):
            top = (1 << bits) - 1
            out[:, channel] = ((value >> shift & top) * 255 + top // 2) // top
        return out.tobytes()
    pixels = np.frombuffer(data, np.uint8, count * size).reshape(count, size)
    if fmt == 1:
        out[:, 3] = pixels[:, 0]
    elif fmt == 63:
        out[:, :3] = [1, 0, 0] * pixels
    else:
        order = {3: (0, 1, 2), 4: (0, 1, 2, 3), 5: (1, 2, 3, 0), 14: (2, 1, 0, 3)}[fmt]
        out[:, :len(order)] = pixels[:, order]
    return out.tobytes()


def decode_texture(texture, tail):
    """PNG file of a texture."""
    out = io.BytesIO()
    decode_image(texture, tail).save(out, format="PNG")
    return out.getvalue()


def decode_image(texture, tail):
    stream = texture.m_StreamData
    if stream and stream.path:
        if stream.offset + stream.size > len(tail):
            raise ValueError(f"texture {texture.m_Name} is outside its resource stream")
        data = bytes(tail[stream.offset:stream.offset + stream.size])
    else:
        data = bytes(texture.image_data)
    width, height, fmt = texture.m_Width, texture.m_Height, texture.m_TextureFormat
    fmt = int(fmt)
    if fmt == 45:
        raw, mode = texture2ddecoder.decode_etc2(data, width, height), "BGRA"
    elif fmt == 47:
        raw, mode = texture2ddecoder.decode_etc2a8(data, width, height), "BGRA"
    elif fmt in (32, 33):
        raw, mode = texture2ddecoder.decode_pvrtc(data, width, height, False), "BGRA"
    elif fmt == 34:
        raw, mode = texture2ddecoder.decode_etc1(data, width, height), "BGRA"
    elif fmt in ASTC_BLOCKS:
        block = ASTC_BLOCKS[fmt]
        raw, mode = texture2ddecoder.decode_astc(data, width, height, block, block), "BGRA"
    elif fmt in PLAIN_FORMATS:
        raw, mode = plain_pixels(data, width * height, fmt), "RGBA"
    else:
        raise ValueError(f"unsupported texture format {fmt} for {texture.m_Name}")
    image = Image.frombytes("RGBA", (width, height), raw, "raw", mode)
    return image.transpose(Image.Transpose.FLIP_TOP_BOTTOM)


PICTURES = "_MainTex", "_BaseMap", "_Albedo", "_AlbedoMap", "_MainTex1", "_DetailTex"      # where a material keeps its colours, the first that is there
OWN = PICTURES[:4]                                       # those that make a surface; the others also carry light that only scrolls over one


def add_material(scene, index, pointer, skin=None):
    """The number of the material in the scene; None for a part that has none. skin: the colour (red, green, blue) for bare skin, where a material says what is skin."""
    if pointer is None:
        return None
    material, _ = index.get(pointer, "Material")
    material = material.read()
    slots = {name: v for name, v in material.m_SavedProperties.m_TexEnvs if v.m_Texture.m_PathID}
    where = next((name for name in PICTURES if name in slots), None)
    slot = slots.get(where)
    entry = {"name": material.m_Name, "doubleSided": True,
             "extensions": {"KHR_materials_unlit": {}},
             "pbrMetallicRoughness": {"metallicFactor": 0}}
    png = None
    if slot is not None and slot.m_Texture.m_PathID:
        try:
            texture, tail = index.get(slot.m_Texture, "Texture2D")
            texture = texture.read()
            png = decode_texture(texture, tail)
            if where == "_AlbedoMap":
                png = tinted(png, dict(material.m_SavedProperties.m_Colors).get("_AlbedoColor"))
            if skin and "_SkinMaskTex" in slots and dict(material.m_SavedProperties.m_Floats).get("_SkinColorON"):
                mask, tail = index.get(slots["_SkinMaskTex"].m_Texture, "Texture2D")
                png = skinned(png, decode_image(mask.read(), tail), skin)
        except ValueError:
            # Texture in an unreadable sibling or a mismatched stream: keep
            # the mesh with a plain material instead of dropping the hero.
            entry["pbrMetallicRoughness"]["baseColorFactor"] = [.7, .7, .7, 1]
    def add_texture(name, data):
        image = scene.add("images", {"name": name, "bufferView": scene.buffer_view(data), "mimeType": "image/png"})
        return {"index": scene.add("textures", {"source": image})}
    if png is not None:
        entry["pbrMetallicRoughness"]["baseColorTexture"] = add_texture(texture.m_Name, png)
        if see_through(material, png):
            entry.update(alphaMode="MASK", alphaCutoff=.35)
        surface_maps(entry, slots, index, add_texture)
    return scene.add("materials", entry)


def see_through(material, png):
    """Is it drawn over what lies behind it (blend SrcAlpha, OneMinusSrcAlpha), with a picture that has holes? Many
    solid materials keep something else in their alpha, so the picture alone does not tell."""
    numbers = dict(material.m_SavedProperties.m_Floats)
    if numbers.get("_SrcBlend") != 5 or 10 not in (numbers.get("_DestBlend"), numbers.get("_DstBlend")):
        return False
    with Image.open(io.BytesIO(png)) as picture:
        return "A" in picture.getbands() and sum(picture.getchannel("A").histogram()[:90]) > .01 * picture.width * picture.height


def tinted(png, colour):
    """The picture times the colour the material gives it; both are as the screen shows them."""
    if colour is None or min(colour.r, colour.g, colour.b) > .995:
        return png
    out = io.BytesIO()
    with Image.open(io.BytesIO(png)) as picture:
        bands = picture.convert("RGBA").split()
        rows = [band.point([min(255, round(k * share)) for k in range(256)]) for band, share in zip(bands, (colour.r, colour.g, colour.b))]
        Image.merge("RGBA", (*rows, bands[3])).save(out, format="PNG")
    return out.getvalue()


def skinned(png, mask, colour):
    """The picture times the colour where the mask is white."""
    out = io.BytesIO()
    with Image.open(io.BytesIO(png)) as picture:
        pixels = np.asarray(picture.convert("RGBA"), dtype=np.float64)
        share = np.asarray(mask.convert("RGB").getchannel("R").resize(picture.size, Image.Resampling.BILINEAR), dtype=np.float64)[..., None] / 255
        factor = np.concatenate([1 + share * (np.asarray(colour) - 1), np.ones_like(share)], axis=2)
        Image.fromarray(np.round(pixels * factor).clip(0, 255).astype(np.uint8)).save(out, format="PNG")
    return out.getvalue()


def is_surface(index, pointer, pictures=OWN):
    """Does this material cover what is behind it? Not one that only carries light: it has two scrolling pictures and none of its own, or is added to
    the picture behind (blend One). Drawn as a surface it would be a white or black shell around the hero."""
    found = index.objects.get((pointer.m_PathID, "Material"))
    if not found:
        return False
    saved = found[0].read().m_SavedProperties
    numbers = dict(saved.m_Floats)
    if any(numbers.get(name) == 1 for name in ("_DestBlend", "_DstBlend", "_BlendDst", "_AlphaDestBlend")):
        return False
    return any(name in pictures and slot.m_Texture.m_PathID for name, slot in saved.m_TexEnvs)


def is_glow(index, renderer):
    """A mesh without any surface."""
    return not any(is_surface(index, pointer) for pointer in renderer.m_Materials)


def coats(index, renderer, count):
    """The material that covers each of the mesh's parts, None for a part the game does not draw as a surface. The game draws parts without a material
    not at all, and materials beyond the number of parts over the last one."""
    given = list(renderer.m_Materials)
    more = [p for p in given[count:] if is_surface(index, p)][:1]
    out = [given[k] if k < len(given) and is_surface(index, given[k], PICTURES) else more[0] if more and k == count - 1 else None for k in range(count)]
    return out if any(out) else (given + [None] * count)[:count]          # a body of light alone is better than none


def surface_maps(entry, slots, index, add_texture):
    """Hero-screen models are lit in the game: hand on their normal map and roughness/metal/occlusion mask."""
    def picture(*names):
        for name in names:
            if name in slots:
                try:
                    texture, tail = index.get(slots[name].m_Texture, "Texture2D")
                    texture = texture.read()
                    return texture.m_Name, decode_image(texture, tail).convert("RGB")
                except ValueError:
                    pass
        return None, None

    def png(image):
        out = io.BytesIO()
        image.save(out, "PNG")
        return out.getvalue()
    name, normal = picture("_NormalTex", "_BumpMap", "_NormalMap")
    if normal is None:
        return
    del entry["extensions"]
    entry["normalTexture"] = add_texture(name, png(normal))
    surface = entry["pbrMetallicRoughness"]
    surface["roughnessFactor"] = .8
    name, mask = picture("_MetalSmoothTex")
    if mask is not None:                                 # the game: rough, metal, occlusion; glTF: occlusion, rough, metal
        rough, metal, occlusion = mask.split()
        packed = add_texture(name, png(Image.merge("RGB", (occlusion, rough, metal))))
        surface.update(metallicRoughnessTexture=packed, roughnessFactor=1, metallicFactor=1)
        entry["occlusionTexture"] = packed


def vertex_count(mesh):
    return mesh.m_VertexData.m_VertexCount or mesh.m_CompressedMesh.m_Vertices.m_NumItems // 3


def read_mesh(found):
    """A Mesh object with its vertex data in place; found: (object, resource tail) from ObjectIndex.get."""
    mesh, stream = found[0].read(), None
    stream = mesh.m_StreamData
    if stream and stream.path:                           # vertices kept in the bundle's resource part
        mesh.m_VertexData.m_DataSize = bytes(found[1][stream.offset:stream.offset + stream.size])
        stream.path = ""
    return mesh


def skinned_primitives(scene, renderer, mesh, materials):
    """One for every part of the mesh with a material; materials: as add_material gives them for coats()."""
    from UnityPy.helpers.MeshHelper import MeshHandler
    handler = MeshHandler(mesh)
    handler.process()
    vertices = [(x, y, -z) for x, y, z in handler.m_Vertices]
    count = len(vertices)
    if not 0 < count <= 65535:
        raise ValueError(f"unsupported vertex count {count} in {mesh.m_Name}")
    attributes = {"POSITION": scene.accessor(vertices, "VEC3", "3f", 5126)}
    if handler.m_UV0 is not None and len(handler.m_UV0) == count:
        attributes["TEXCOORD_0"] = scene.accessor([(u, 1 - v) for u, v in handler.m_UV0], "VEC2", "2f", 5126)
    if handler.m_Normals is not None and len(handler.m_Normals) == count:
        normals = np.asarray(handler.m_Normals, dtype=np.float64) * [1, 1, -1]
        lengths = np.linalg.norm(normals, axis=1)
        lengths[lengths < 1e-6] = 1
        attributes["NORMAL"] = scene.accessor(normals / lengths[:, None], "VEC3", "3f", 5126)

    joints, weights = _skin_weights(handler, count, len(mesh.m_BindPose) or len(renderer.m_Bones))
    attributes["JOINTS_0"] = scene.accessor(joints, "VEC4", "4H", 5123)
    attributes["WEIGHTS_0"] = scene.accessor(weights, "VEC4", "4f", 5126)

    primitives = []
    for submesh, triangles in enumerate(handler.get_triangles()):
        if materials[submesh] is None and any(m is not None for m in materials):
            continue
        faces = [(i,) for a, b, c in triangles for i in (a, c, b)]
        if not faces or any(not 0 <= i < count for (i,) in faces):
            raise ValueError(f"invalid triangles in {mesh.m_Name}")
        primitive = {"attributes": attributes, "indices": scene.accessor(faces, "SCALAR", "H", 5123)}
        if materials[submesh] is not None:
            primitive["material"] = materials[submesh]
        primitives.append(primitive)
    return primitives


def bone_weights(handler):
    """Decode Unity's implicit fourth influence before any normalization (also used by effect meshes)."""
    values = np.asarray(handler.m_BoneWeights, dtype=float)
    packed = getattr(getattr(handler, "src", None), "m_CompressedMesh", None)
    if packed and packed.m_Weights.m_NumItems and values.ndim == 2 and values.shape[1] == 4:
        # UnityPy 1.25.4 subtracts the sum of three five-bit integers from 1.
        # Only repair that signature. A corrected decoder already returns (31 - sum) / 31.
        first = values[:, :3] * 31
        units = np.rint(first).sum(axis=1)
        quantized = (np.abs(first - np.rint(first)) < 1e-5).all(axis=1)
        wrong = quantized & (units > 0) & (units < 31) & (values[:, 3] == 1 - units)
        if wrong.any():
            values = values.copy()
            values[wrong, 3] = (31 - units[wrong]) / 31
    if not np.isfinite(values).all() or (values < 0).any():
        raise ValueError("invalid bone weight")
    return values


def _skin_weights(handler, count, bone_count):
    if handler.m_BoneWeights is not None:
        # UnityPy gives parallel lists of up-to-four indices and weights.
        if handler.m_BoneIndices is None or len(handler.m_BoneIndices) != len(handler.m_BoneWeights):
            raise ValueError("bone weights without matching bone indices")
        rows_j, rows_w = [], []
        for index, value in zip(handler.m_BoneIndices, bone_weights(handler)):
            index, value = list(index)[:4], value[:4].tolist()
            total = sum(value)
            if total <= 0:
                raise ValueError("vertex has no positive bone weight")
            rows_j.append(tuple(int(i) for i in index + [0] * (4 - len(index))))
            rows_w.append(tuple(v / total for v in value + [0.0] * (4 - len(value))))
        if len(rows_j) != count:
            raise ValueError("bone weight count does not match the vertex count")
    else:
        # Rigid skinning: the game's mesh stores one bone index per vertex.
        indices = handler.m_BoneIndices
        if not indices or len(indices) != count:
            raise ValueError("mesh has neither bone weights nor per-vertex bone indices")
        rows_j = [(row[0], 0, 0, 0) for row in indices]
        rows_w = [(1.0, 0.0, 0.0, 0.0)] * count
    # Unity may leave a sentinel index in an unused influence slot.
    # glTF requires valid joint indices even for zero-weight influences.
    rows_j = [tuple(j if w else 0 for j, w in zip(joints, weights))
              for joints, weights in zip(rows_j, rows_w)]
    if any(not 0 <= j < bone_count for row in rows_j for j in row):
        raise ValueError("bone index outside the renderer's bone list")
    return rows_j, rows_w


class StateNames(dict):
    """{CRC32 of an animator state's name: clip name}, asked by the name itself."""

    def get(self, name, default=None):
        import zlib
        return super().get(zlib.crc32((name or "").encode()), default)


def controller_states(tree, index):
    clips = []
    for pointer in tree.get("m_AnimationClips", []):
        found = index.objects.get((pointer["m_PathID"], "AnimationClip"))
        clips.append(found[0].read_typetree()["m_Name"] if found else None)
    names = StateNames()
    for machine in (tree.get("m_Controller") or {}).get("m_StateMachineArray", []):
        for state in machine["data"]["m_StateConstantArray"]:
            state = state["data"]
            for blend in state["m_BlendTreeConstantArray"][:1]:
                leaves = [n["data"]["m_ClipID"] for n in blend["data"]["m_NodeArray"] if n["data"]["m_ClipID"] < len(clips)]
                if leaves and clips[leaves[0]]:
                    names[state["m_NameID"]] = clips[leaves[0]]
    return names


def controller_clips(controller, index):
    """([(name it is asked by, AnimationClip object)], tree that holds the states). An override controller (Moren's skins)
    puts other clips in the place of those of the controller below it; the states go on naming the old ones."""
    tree = controller.read_typetree()
    clip = lambda pointer: index.objects.get((pointer["m_PathID"], "AnimationClip"), (None,))[0]
    if "m_Clips" not in tree:
        found = [clip(p) for p in tree.get("m_AnimationClips", [])]
        return [(c.peek_name(), c) for c in found if c], tree
    below = index.objects.get((tree["m_Controller"]["m_PathID"], "AnimatorController"))
    rows = []
    for pair in tree["m_Clips"]:
        old, new = clip(pair["m_OriginalClip"]), clip(pair["m_OverrideClip"])
        if old or new:
            rows.append(((old or new).peek_name(), new or old))
    if below is None:
        return rows, {}
    named = {name for name, _ in rows}
    return rows + [row for row in controller_clips(below[0], index)[0] if row[0] not in named], below[0].read_typetree()


class AvatarBone:
    """A transform of a skeleton that is kept in the Avatar alone (Tulen's optimised skins), read like one of a prefab."""

    def __init__(self, name, pose, number):
        self.m_Name, self.m_IsActive, self.m_Component, self.m_Children = name, True, [], []
        self.m_LocalPosition, self.m_LocalRotation, self.m_LocalScale = (types.SimpleNamespace(**pose[k]) for k in "tqs")
        self.m_GameObject, self.object_reader = self, types.SimpleNamespace(path_id=("avatar", number))

    def read(self):
        return self


def avatar_skeleton(tree):
    """(root, {hash of a bone's path}) of an Avatar's tree."""
    names, data = dict(tree["m_TOS"]), tree["m_Avatar"]
    skeleton, poses = data["m_AvatarSkeleton"]["data"], data["m_AvatarSkeletonPose"]["data"]["m_X"]
    bones = [AvatarBone(names.get(h, "").rpartition("/")[2], pose, n) for n, (h, pose) in enumerate(zip(skeleton["m_ID"], poses))]
    for bone, node in zip(bones, skeleton["m_Node"]):
        if node["m_ParentId"] >= 0:
            bones[node["m_ParentId"]].m_Children.append(bone)
    return bones[0], set(names)


def skeleton(path):
    """The skeleton a bone belongs to ("Bip001", "Bip002" of a pet), "" when it hangs in none."""
    return next((name for name in reversed(path.split("/")) if re.fullmatch(r"Bip\d+", name)), "")


# --------------------------------------------------------------------------
# Hero rig

def load(store, hero_id, skin_id, dictionary, lod=3, level=(0, ()), wear=None):
    """The body of a hero in a skin. A skin this install lacks or cannot read wears the hero's own look instead;
    rig.stand_in then says why, otherwise it is None. level: of a skin that evolves, as evolved.worn gives it.
    wear: sex, clothes and skin colour of a Flowborn, as flowborn.worn gives them."""
    from aov.scene.flowborn import HEROES, UNSAID, FlowbornRig
    if hero_id in HEROES:
        return FlowbornRig(store, hero_id, skin_id, dictionary, lod, wear or UNSAID)
    _, info = actor_info(store, hero_id, dictionary)
    first = next((PurePosixPath(p).name for p in info.get("ArtPrefabLOD") or [] if p), "")
    owner = re.match(r"\d{3}", first)
    if owner and int(owner[0]) != hero_id:               # the training dummies wear Arthur and Tel'Annas
        hero_id = int(owner[0])
    problem = None
    for skin in dict.fromkeys((skin_id, 0)):
        for detail in dict.fromkeys((lod, 3, 2, 1)):
            try:
                rig = HeroRig(store, hero_id, skin, dictionary, lod=detail, level=level)
            except (ValueError, OSError, KeyError, NotImplementedError, IndexError) as exc:
                problem = problem or str(exc)
                continue
            if skin != skin_id or not rig.listed:
                rig.stand_in = problem or f"no model for skin slot {skin_id} in this install"
            return rig
    raise ValueError(problem)


class HeroRig:
    """A hero prefab added to a glTF scene with TRS nodes for every transform."""

    stand_in = None                                      # why another look is worn than the one asked for
    skin_tint = None                                     # a colour for bare skin, which only Flowborn has

    def __init__(self, store, hero_id, skin_id, dictionary, lod=3, level=(0, ())):
        self.hero_id, self.skin_id = hero_id, skin_id
        self.actor_member, self.info = actor_info(store, hero_id, dictionary)
        self.listed = []
        prefab = dressed(skin_prefab(self.info, hero_id, skin_id, self.listed), hero_id, skin_id, *level)
        self.bundle, self.prefab = at_detail(store, hero_id, prefab, lod)
        self.index = ObjectIndex(store, self.bundle)
        env, _ = store.bundle(self.bundle)
        self.root_object = prefab_root(env, self.prefab)
        components = {pair.component.type.name: pair.component for pair in self.root_object.m_Component}
        self.root_transform = components["Transform"].read()
        self.skin_transform = self.root_transform
        self.skeleton_source = "skin"
        own = self._avatar(components)
        if self._needs_external_skeleton() and own:
            self.root_transform, self.skeleton_source = own, "avatar"
        elif self._needs_external_skeleton():
            # Modular skins (Tulen 19011) ship a body mesh whose renderer has no
            # bone list; the game binds it by bone-path hash (CRC32) to the
            # hero's base skeleton. Build the hierarchy from the base LOD3.
            base_prefab = skin_prefab(self.info, hero_id, 0)
            base_env, _ = store.bundle(main_bundle(store, hero_id, base_prefab))
            base_components = {pair.component.type.name: pair.component
                               for pair in prefab_root(base_env, base_prefab).m_Component}
            self.root_transform = base_components["Transform"].read()
            self.skeleton_source = base_prefab
        self.paths = self._transform_paths()
        known = store.__dict__.setdefault("action_clips", {})      # the same for every skin of the hero
        self.actions = known.get(hero_id) or known.setdefault(hero_id, action_clips(store, hero_id, dictionary))
        self.clip_sources = {}
        self.clips = {}
        self.alias = StateNames({})
        if "Animation" in components:
            self.animation_kind = "legacy Animation"
            self._add_clips(self._legacy_clips(components["Animation"].read(), self.index), "skin")
            # Skins override only some clips (19615 lists 8). The hero's base
            # bundle holds the full battle set: its LOD3 Animation lists the
            # locomotion clips and each action clip sits on a carrier GameObject
            # named after the clip (Atk1, Spell3, ...) with a one-clip Animation.
            base_prefab = skin_prefab(self.info, hero_id, 0)
            base_bundle = main_bundle(store, hero_id, base_prefab)
            base_index = ObjectIndex(store, base_bundle)
            base_env, _ = store.bundle(base_bundle)
            for obj in base_env.objects:
                if obj.type.name != "Animation":
                    continue
                animation = obj.read()
                owner = animation.m_GameObject.read().m_Name
                found = self._legacy_clips(animation, base_index)
                self._add_clips({n: c for n, c in found.items() if owner in (base_prefab, n)}, "base")
        elif "Animator" in components:
            self.animation_kind = "Animator controller"
            animator = components["Animator"].read()
            controller = None
            for kind in ("AnimatorController", "AnimatorOverrideController"):
                if (animator.m_Controller.m_PathID, kind) in self.index.objects:
                    controller = self.index.objects[(animator.m_Controller.m_PathID, kind)][0]
            if controller is None:
                raise ValueError(f"{self.prefab}: Animator controller is not in the bundle or its dependencies")
            rows, tree = controller_clips(controller, self.index)
            clips = {}
            for name, found in rows:
                try:
                    clips.setdefault(name, decode_muscle_clip(found.read_typetree(), self.paths))
                except ValueError:
                    continue
            self._add_clips(clips, "skin")
            self.alias = controller_states(tree, self.index)
        else:
            raise ValueError(f"{self.prefab} has neither Animation nor Animator ({sorted(components)})")
        for name in [n for n in self.clips if n.endswith("_girl")]:        # Dolia 5 is a girl or a fish, with clips for both
            self._add_clips({name[:-5]: self.clips[name]}, self.clip_sources[name])
        for name in ("Idle", "Run", "Dead"):             # a few skins of Kaine, Moren and Dolia write "idle" or "Idle_1"
            if name not in self.clips:
                like = sorted((n for n in self.clips if re.fullmatch(rf"{name}(_?\d+)?", n, re.I)), key=len)
                if like:
                    self.clips[name], self.clip_sources[name] = self.clips[like[0]], self.clip_sources[like[0]]
        if "Idle" not in self.clips:
            raise ValueError(f"{self.prefab} has no decodable Idle clip among {sorted(self.clips)[:12]}")

    def _skin_renderers(self):
        """(owner name, SkinnedMeshRenderer) for active renderers of the skin prefab."""
        out = []

        def walk(transform):
            game_object = transform.m_GameObject.read()
            if not game_object.m_IsActive and transform is not self.skin_transform:      # the game itself switches the root on
                return
            for pair in game_object.m_Component:
                if pair.component.type.name == "SkinnedMeshRenderer":
                    renderer = pair.component.read()
                    if renderer.m_Enabled and renderer.m_Mesh.m_PathID:
                        out.append((game_object.m_Name, renderer))
            for child in transform.m_Children:
                walk(child.read())
        walk(self.skin_transform)
        if getattr(self, "index", None) is None:
            return out
        return [row for row in out if not row[0].startswith("BG_") and not is_glow(self.index, row[1])] or out      # BG_: the rocks round the hero screen

    def _avatar(self, components):
        """The skeleton in the Avatar, if it knows every bone of the meshes; else None."""
        if "Animator" not in components:
            return None
        found = self.index.objects.get((components["Animator"].read().m_Avatar.m_PathID, "Avatar"))
        if found is None:
            return None
        root, known = avatar_skeleton(found[0].read_typetree())
        wanted = {h for _, r in self._skin_renderers() for h in self.index.get(r.m_Mesh, "Mesh")[0].read().m_BoneNameHashes}
        return root if wanted and wanted <= known else None

    def _needs_external_skeleton(self):
        for _, renderer in self._skin_renderers():
            if not renderer.m_Bones:
                mesh = self.index.get(renderer.m_Mesh, "Mesh")[0].read()
                if len(mesh.m_BoneNameHashes):
                    return True
        return False

    def _transform_paths(self):
        paths = []

        def walk(transform, prefix):
            for child in transform.m_Children:
                child = child.read()
                path = f"{prefix}/{child.m_GameObject.read().m_Name}" if prefix else child.m_GameObject.read().m_Name
                paths.append(path)
                walk(child, path)
        walk(self.root_transform, "")
        return paths

    def _add_clips(self, clips, source):
        for name, clip in clips.items():
            if name not in self.clips:
                self.clips[name] = clip
                self.clip_sources[name] = source

    @staticmethod
    def _legacy_clips(animation, index, only=None):
        """{name: Clip} of an Animation component; only: decode no other name. Decoded clips are kept with the store."""
        clips, known = {}, index.store.__dict__.setdefault("decoded_clips", {})
        for pointer in animation.m_Animations:
            if not pointer.m_PathID:
                continue  # empty slot in the clip list (Ngo Khong skins)
            try:
                obj, _ = index.get(pointer, "AnimationClip")
            except ValueError:
                continue
            if only is not None and obj.peek_name() != only:
                continue
            if id(obj) not in known:                     # the store keeps its bundles, so the id stays this object's
                try:
                    known[id(obj)] = decode_self_clip(obj.read_typetree())
                except ValueError:
                    known[id(obj)] = None
            clip = known[id(obj)]
            if clip is not None:
                clips.setdefault(clip.name, clip)
        return clips

    def add_to_scene(self, scene, parent):
        """Create the transform hierarchy, skinned meshes and return path -> node."""
        self.nodes, self.rest = {}, {}
        by_path_id = {}

        def build(transform, path, parent_node):
            name = transform.m_GameObject.read().m_Name
            p, r, s = transform.m_LocalPosition, transform.m_LocalRotation, transform.m_LocalScale
            # The game puts the root where the actor is; some prefabs keep a stray one (ballista x = 6.13).
            translation = unity_to_gltf_translation([p.x, p.y, p.z] if path else [0.0, 0.0, 0.0])
            rotation = normalize_quaternions(unity_to_gltf_rotation([[r.x, r.y, r.z, r.w]]))[0]
            scale = np.array([s.x, s.y, s.z])
            node = scene.add("nodes", {"name": name, "translation": translation.tolist(),
                                       "rotation": rotation.tolist(), "scale": scale.tolist(),
                                       "children": []})
            scene.data["nodes"][parent_node]["children"].append(node)
            self.nodes[path] = node
            self.rest[path] = {"translation": translation, "rotation": rotation, "scale": scale}
            by_path_id.update(dict.fromkeys([transform.object_reader.path_id, *getattr(transform, "same", ())], node))
            for child in transform.m_Children:
                child_transform = child.read()
                child_name = child_transform.m_GameObject.read().m_Name
                build(child_transform, f"{path}/{child_name}" if path else child_name, node)

        scene.data["nodes"][parent].setdefault("children", [])
        build(self.root_transform, "", parent)
        root_node = self.nodes[""]
        self.meshes, self.left_out = [], []
        self.bones, self.drawn = by_path_id, {}          # drawn: renderer -> node of its mesh
        for transform_owner, renderer in self._skin_renderers():
            self._draw(scene, renderer, transform_owner)
        if not self.meshes:
            raise ValueError(f"{self.prefab} has no skinned mesh that can be drawn {self.left_out or ''}".strip())
        if self.left_out and sum(m["vertices"] for m in self.left_out) > sum(m["vertices"] for m in self.meshes):
            raise ValueError(f"{self.prefab}: most of the body cannot be read: {self.left_out}")
        return root_node

    def _draw(self, scene, renderer, name):
        """Adds one mesh; returns its node, or None if it cannot be read."""
        before, size, root_node = {k: len(v) for k, v in scene.data.items() if isinstance(v, list)}, len(scene.bin), self.nodes[""]
        try:
            self._add_skinned(scene, renderer, self.bones, root_node, name)
        except (ValueError, IndexError) as exc:          # a glow or a trail must not cost the whole body
            for table, length in before.items():
                del scene.data[table][length:]
            del scene.bin[size:]
            found = self.index.objects.get((renderer.m_Mesh.m_PathID, "Mesh"))
            self.left_out.append({"mesh": name, "vertices": vertex_count(found[0].read()) if found else 0, "why": str(exc)})
            return None
        node = (scene.data["nodes"][root_node]["children"] or [None])[-1]
        self.drawn[getattr(getattr(renderer, "object_reader", None), "path_id", name)] = node
        return node

    # ----------------------------------------------------------------------
    # Parts that clips switch on and off: a box to hide in, a second weapon, the props of a dance

    def _switched(self):
        """What there is to switch: a row for every mesh of the prefab, switched off or not. Empty if no clip switches anything."""
        if "switched" in self.__dict__:
            return self.switched
        self.switched, clips, paths = [], {}, {}
        for name, clip in self.clips.items():
            rows = {key: curve for key, curve in clip.floats.items() if key[1] in ("m_IsActive", "m_Enabled")}
            if rows:
                clips[name] = rows

        def walk(transform, path, above):
            game_object = transform.m_GameObject.read()
            paths[transform.object_reader.path_id] = path
            if path:
                above = {**above, (path, "m_IsActive"): bool(game_object.m_IsActive)}
            for pair in game_object.m_Component:
                if pair.component.type.name == "SkinnedMeshRenderer":
                    renderer = pair.component.read()
                    if renderer.m_Mesh.m_PathID and not game_object.m_Name.startswith("BG_") and not is_glow(self.index, renderer):
                        switches = {**above, (path, "m_Enabled"): bool(renderer.m_Enabled)}
                        used = {name: found for name, rows in clips.items() if (found := {k: rows[k] for k in switches if k in rows})}
                        self.switched.append({"renderer": renderer, "name": game_object.m_Name, "path": path, "switches": switches, "clips": used})
            for child in transform.m_Children:
                child = child.read()
                name = child.m_GameObject.read().m_Name
                walk(child, f"{path}/{name}" if path else name, above)
        walk(self.skin_transform, "", {})
        for row in self.switched:                        # a pet or a disguise has a skeleton beside the body's
            found = {skeleton(paths.get(bone.m_PathID, "")) for bone in row["renderer"].m_Bones}
            row["beside"] = found.pop() if len(found) == 1 and not found & {"", "Bip001"} else None
        return self.switched

    def _shown(self, row, segments, times, events):
        """Whether a part is to be seen at each time. A clip that says nothing leaves a switch as the last one put it; what was
        before the first clip is taken from Idle, in which every actor begins. events: what skills say, {path: 1 on, -1 off, 0}."""
        state = dict(row["switches"])
        read = lambda curve, at: np.asarray(curve(np.atleast_1d(np.asarray(at, float)))).reshape(-1) > .5
        for key, curve in row["clips"].get("Idle", {}).items():
            state[key] = bool(read(curve, 0)[0])
        out = {key: np.full(len(times), value) for key, value in state.items()}
        for seg in segments:
            mask = (times >= seg["start"]) & (times < seg["end"])
            for key, curve in row["clips"].get(seg["clip"], {}).items():
                if mask.any():
                    out[key][mask] = read(curve, self._local_times(seg, times[mask]))
                out[key][times >= seg["end"]] = read(curve, self._local_times(seg, np.array([seg["end"]]) - 1e-4))[0]
        for path, said in events.items():
            if (path, "m_IsActive") in out:
                out[path, "m_IsActive"] = np.where(said == 0, out[path, "m_IsActive"], said > 0)
        return np.all(list(out.values()), axis=0)

    def dress(self, scene, segments, times, poses, events=None):
        """Shows the parts that clips and skills switch on and hides those they switch off. poses (of pose_tracks) gets the tracks this takes."""
        times, events = np.asarray(times, float), events or {}
        rows = self._switched()
        if not events and not any(row["clips"] for row in rows):
            return poses
        seen = [self._shown(row, segments, times, events) for row in rows]
        for number, row in enumerate(rows):
            shown, node = seen[number], self.drawn.get(row["renderer"].object_reader.path_id)
            if row["beside"] and "Idle" not in row["clips"]:      # the limbs of a disguise go with it, though no clip names them
                others = [seen[k] for k, other in enumerate(rows) if other["beside"] == row["beside"] and "Idle" in other["clips"]]
                shown = shown & np.any(others, axis=0) if others else shown
            if node is None and shown.any() and not all(row["switches"].values()):
                node = self._draw(scene, row["renderer"], row["name"])
            if node is None or shown.all():
                continue
            if not shown.any():
                for key in ("mesh", "skin"):
                    scene.data["nodes"][node].pop(key, None)
                scene.data["nodes"][node]["name"] += " (not used)"
                continue
            self._switch(scene, scene.data["nodes"][node], f"#{number}", shown, poses, len(times))
        return poses

    def _switch(self, scene, mesh_node, key, shown, poses, count):
        """Gives a mesh joints of its own below one node, whose size is the switch: it folds into one point, whatever its bones do."""
        from aov.scene.show_rig import matrices, parts
        nodes, root = scene.data["nodes"], self.nodes[""]
        above, waiting, paths = {}, [root], {node: path for path, node in self.nodes.items()}
        while waiting:
            k = waiting.pop()
            for child in nodes[k].get("children", []):
                above[child] = k
                waiting.append(child)
        world = {root: np.tile(np.eye(4), (count, 1, 1))}

        def place(node):
            if node not in world:
                rest = self.rest.get(paths.get(node)) or {k: nodes[node].get(k, d) for k, d in (("translation", [0, 0, 0]), ("rotation", [0, 0, 0, 1]), ("scale", [1, 1, 1]))}
                world[node] = place(above[node]) @ matrices(poses.get(paths.get(node), {}), rest, count)
            return world[node]
        skin = dict(scene.data["skins"][mesh_node["skin"]])
        own = []
        for number, joint in enumerate(skin["joints"]):
            tracks = parts(place(joint))
            own.append(self._extra(scene, f"{key}.{number}", {k: v[0] for k, v in tracks.items()}))
            poses[f"{key}.{number}"] = tracks
        switch = self._extra(scene, key, {"translation": np.zeros(3), "rotation": np.array([0., 0, 0, 1]), "scale": np.ones(3)})
        nodes[switch]["children"] = own
        nodes[root]["children"].append(switch)
        poses[key] = {"scale": np.where(shown[:, None], 1., 1e-4) * np.ones(3)}      # not 0: Blender's importer divides by it
        mesh_node["skin"] = scene.add("skins", {**skin, "joints": own})

    def _extra(self, scene, path, rest):
        """A node that no transform of the prefab stands for; its path starts with "#"."""
        self.nodes[path] = scene.add("nodes", {"name": f"{self.prefab} {path}", **{k: [float(x) for x in v] for k, v in rest.items()}})
        self.rest[path] = rest
        return self.nodes[path]

    def _game_object_at(self, path):
        transform = self.root_transform
        for part in [p for p in path.split("/") if p]:
            transform = next(c.read() for c in transform.m_Children
                             if c.read().m_GameObject.read().m_Name == part)
        return transform.m_GameObject.read()

    def _add_skinned(self, scene, renderer, by_path_id, root_node, name):
        mesh = read_mesh(self.index.get(renderer.m_Mesh, "Mesh"))
        materials = [add_material(scene, self.index, m, self.skin_tint) for m in coats(self.index, renderer, len(mesh.m_SubMeshes))]
        primitives = skinned_primitives(scene, renderer, mesh, materials)
        binds = np.asarray([[[getattr(m, f"e{i}{j}") for j in range(4)] for i in range(4)]
                            for m in mesh.m_BindPose])
        joints = []
        # A list of bones that does not fit the mesh, or is empty: the game then goes by the hashes of their names.
        fits = len(renderer.m_Bones) == len(binds) and all(b.m_PathID for b in renderer.m_Bones)
        if renderer.m_Bones and (fits or len(mesh.m_BoneNameHashes) != len(binds)):
            for bone in renderer.m_Bones:
                if bone.m_PathID not in by_path_id:
                    raise ValueError(f"{name}: bone {bone.m_PathID} is outside the prefab")
                joints.append(by_path_id[bone.m_PathID])
        else:
            joints = self._hash_bound_joints(scene, mesh, binds, name)
        if binds.shape != (len(joints), 4, 4) or not np.isfinite(binds).all():
            raise ValueError(f"{name}: bind poses do not match the bone list")
        converted = REFLECT_Z @ binds @ REFLECT_Z
        ibm = scene.accessor([tuple(m.T.flatten()) for m in converted], "MAT4", "16f", 5126, bounds=False)
        skin = scene.add("skins", {"name": f"{self.prefab} rig", "joints": joints,
                                   "inverseBindMatrices": ibm, "skeleton": root_node})
        mesh_id = scene.add("meshes", {"name": mesh.m_Name, "primitives": primitives})
        node = scene.add("nodes", {"name": f"{name} mesh", "mesh": mesh_id, "skin": skin})
        scene.data["nodes"][root_node]["children"].append(node)
        self.meshes.append({
            "mesh": mesh.m_Name,
            "vertices": scene.data["accessors"][primitives[0]["attributes"]["POSITION"]]["count"],
            "joints": len(joints), "materials": len(materials)})

    def _hash_bound_joints(self, scene, mesh, binds, name):
        """Resolve m_BoneNameHashes (CRC32 of the bone path) to skeleton nodes.

        Bones the skeleton lacks (cloth or accessory bones of a modular skin)
        get new nodes under the nearest resolved bone, placed at their bind
        pose, so they follow it rigidly.
        """
        import zlib
        by_hash = {zlib.crc32(path.encode()): path for path in self.nodes if path}
        hashes = list(mesh.m_BoneNameHashes)
        if len(hashes) != len(binds):
            raise ValueError(f"{name}: bone hashes do not match the bind poses")
        resolved = {i: self.nodes[by_hash[h]] for i, h in enumerate(hashes) if h in by_hash}
        if len(resolved) < max(1, len(hashes) // 2):
            raise ValueError(f"{name}: only {len(resolved)} of {len(hashes)} bones resolve on the skeleton")
        rest_world = np.linalg.inv(binds)  # bone -> mesh space at bind time
        joints = []
        self.synthesized_bones = getattr(self, "synthesized_bones", 0)
        for i, h in enumerate(hashes):
            if i in resolved:
                joints.append(resolved[i])
                continue
            here = rest_world[i][:3, 3]
            parent = min(resolved, key=lambda j: np.linalg.norm(rest_world[j][:3, 3] - here))
            local = binds[parent] @ rest_world[i]
            local = REFLECT_Z @ local @ REFLECT_Z
            translation = local[:3, 3]
            basis = local[:3, :3]
            scale = np.linalg.norm(basis, axis=0)
            rotation_matrix = basis / np.where(scale == 0, 1, scale)
            quat = _matrix_to_quaternion(rotation_matrix)
            node = scene.add("nodes", {"name": f"{name} bone {h:08x}", "translation": translation.tolist(),
                                       "rotation": quat.tolist(), "scale": scale.tolist()})
            scene.data["nodes"][resolved[parent]].setdefault("children", []).append(node)
            joints.append(node)
            self.synthesized_bones += 1
        return joints

    # ----------------------------------------------------------------------
    # Animation baking

    def pose_tracks(self, segments, times):
        """Evaluate a clip timeline (see hero_timeline) to per-node glTF TRS arrays."""
        times = np.asarray(times, dtype=np.float64)
        paths = [p for p in self.nodes if p and p[0] != "#"]
        out = {path: {prop: np.tile(rest, (len(times), 1)) for prop, rest in self.rest[path].items()}
               for path in paths}
        animated = set()
        for clip in {s["clip"] for s in segments}:
            animated.update(p for p in self.clips[clip].tracks if p in out)
        for i, seg in enumerate(segments):
            fade_out = segments[i + 1]["fade"] if i + 1 < len(segments) else 0
            end = seg["end"] + fade_out
            mask = (times >= seg["start"]) & (times < end)
            if not mask.any():
                continue
            local = self._local_times(seg, times[mask])
            weight = np.ones(mask.sum())
            if seg["fade"] > 0 and i > 0:
                weight = np.clip((times[mask] - seg["start"]) / seg["fade"], 0, 1)
            # During the next segment's fade-in this segment only contributes as
            # the blend source; it is written first and blended over later.
            clip = self.clips[seg["clip"]]
            for path in animated:
                tracks = clip.tracks.get(path, {})
                for prop in ("translation", "rotation", "scale"):
                    if prop in tracks:
                        values = clip.sample(path, prop, local)
                        values = (unity_to_gltf_rotation(values) if prop == "rotation"
                                  else unity_to_gltf_translation(values) if prop == "translation" else values)
                    else:
                        values = np.tile(self.rest[path][prop], (mask.sum(), 1))
                    current = out[path][prop][mask]
                    if prop == "rotation":
                        values = values / np.linalg.norm(values, axis=1, keepdims=True)
                        blended = slerp(current, values, weight)
                    else:
                        blended = current * (1 - weight[:, None]) + values * weight[:, None]
                    out[path][prop][mask] = blended
        for path in animated:
            out[path]["rotation"] = normalize_quaternions(out[path]["rotation"])
        return {path: out[path] for path in animated}

    def _local_times(self, seg, times):
        clip = self.clips[seg["clip"]]
        local = seg.get("offset", 0.0) + (times - seg["start"]) * seg.get("speed", 1.0)
        if "warp" in seg:                                # walking: as far as the feet have come
            local = np.interp(times, *seg["warp"])
        elif seg.get("speed", 1.0) < 0:                  # played backwards from the end
            local = local + clip.duration
        if seg.get("loop", LOOPING_CLIPS.match(seg["clip"])):
            return np.mod(local, clip.duration)
        return np.clip(local, 0, clip.duration)


TOLERANCE = {"rotation": 4e-4, "translation": 4e-4, "scale": 1e-3}      # quaternion part, map units, factor


def needed_keys(times, values, tolerance):
    """Indices of the samples a linear interpolation needs to stay within tolerance of all of them."""
    keep = np.zeros(len(times), bool)
    keep[[0, -1]] = True
    while True:
        at = np.flatnonzero(keep)
        span = np.clip(np.searchsorted(at, np.arange(len(times)), side="right") - 1, 0, len(at) - 2)
        a, b = at[span], at[span + 1]
        part = ((times - times[a]) / (times[b] - times[a]))[:, None]
        error = np.abs(values[a] * (1 - part) + values[b] * part - values).max(axis=1)
        if error.max() <= tolerance:
            return at
        # The worst sample of every interval that is still off.
        order = np.lexsort((-error, span))
        first = order[np.r_[True, np.diff(span[order]) > 0]]
        keep[first[error[first] > tolerance]] = True


def add_baked_animation(scene, name, times, node_tracks, extra_channels=()):
    """Write sampled TRS arrays as one glTF animation: only the keys that matter, rotations in 16 bits, no constant tracks.

    node_tracks: (node, {path: values}[, first sample]); extra_channels: (node, path, values, interpolation[, first sample]).
    """
    every = np.asarray(times, float)
    samplers, channels, clocks = [], [], {}

    def add(node, path, values, interpolation, first=0):
        times = every[first:first + len(values)]
        values = np.asarray(values, float).reshape(len(times), -1)
        if interpolation == "STEP":
            at = np.flatnonzero(np.r_[True, np.any(values[1:] != values[:-1], axis=1)])
            at = at if len(at) > 1 else np.array([0, len(times) - 1])
        else:
            at = needed_keys(times, values, TOLERANCE[path])
        key = (first + at).tobytes()
        if key not in clocks:
            clocks[key] = scene.array(times[at, None].astype("<f4"), "SCALAR", 5126, bounds=True)
        if path == "rotation":
            output = scene.array(np.rint(np.clip(values[at], -1, 1) * 32767).astype("<i2"), "VEC4", 5122, normalized=True)
        else:
            output = scene.array(values[at].astype("<f4"), "VEC3", 5126)
        channels.append({"sampler": len(samplers), "target": {"node": node, "path": path}})
        samplers.append({"input": clocks[key], "output": output, "interpolation": interpolation})
    for channel in extra_channels:
        add(*channel)
    for node, tracks, *first in node_tracks:
        for prop, values in tracks.items():
            if np.allclose(values, values[0], atol=1e-6):
                scene.data["nodes"][node][prop] = [float(v) for v in values[0]]
            else:
                add(node, prop, values, "LINEAR", *first)
    return scene.add("animations", {"name": name, "samplers": samplers, "channels": channels})


def yaw_quaternion(dx, dz):
    """glTF rotation about +Y that turns the model's forward (-Z in glTF) to (dx, dz)."""
    angle = math.atan2(-dx, -dz)
    return (0.0, math.sin(angle / 2), 0.0, math.cos(angle / 2))


def _matrix_to_quaternion(m):
    """Rotation matrix -> glTF quaternion (x, y, z, w)."""
    trace = m[0, 0] + m[1, 1] + m[2, 2]
    if trace > 0:
        s = math.sqrt(trace + 1.0) * 2
        q = [(m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s, s / 4]
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = math.sqrt(1.0 + m[0, 0] - m[1, 1] - m[2, 2]) * 2
        q = [s / 4, (m[0, 1] + m[1, 0]) / s, (m[0, 2] + m[2, 0]) / s, (m[2, 1] - m[1, 2]) / s]
    elif m[1, 1] > m[2, 2]:
        s = math.sqrt(1.0 + m[1, 1] - m[0, 0] - m[2, 2]) * 2
        q = [(m[0, 1] + m[1, 0]) / s, s / 4, (m[1, 2] + m[2, 1]) / s, (m[0, 2] - m[2, 0]) / s]
    else:
        s = math.sqrt(1.0 + m[2, 2] - m[0, 0] - m[1, 1]) * 2
        q = [(m[0, 2] + m[2, 0]) / s, (m[1, 2] + m[2, 1]) / s, s / 4, (m[1, 0] - m[0, 1]) / s]
    q = np.asarray(q)
    return q / np.linalg.norm(q)

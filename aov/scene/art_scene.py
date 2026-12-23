"""Export the 5v5 map's art scene (terrain, bases, props, plants) into a Scene.

Source: assetbundle/scene/scene_artist_5v5_v4_lv<N>.assetbundle with its _raw
texture siblings (lv1 = low, lv2 = medium in the base resources; lv3-lv5 are
optional DLC). The main payload is chunked LZ4 (bundle_payload.decompress_lz4_chunks).
lv2 is a complete scene: 16 terrain tiles whose 2048x2048 _MainTex already
contains the baked lighting (renderers carry no lightmap index), two bases,
props, side scenery, plants and interactive grass, plus particle and sky objects.

The game shaders sit in shaders.assetbundle, whose AssetBundle object does not
parse, so materials are rebuilt from their textures: _MainTex as an unlit base
colour (the bake already has the lighting), an alpha cut-out when the texture
format has alpha (ETC2 RGBA8 plants and grass), and _EmissiveTex as emission.
"""
import io

import numpy as np
from PIL import Image

from aov.scene.hero_model import ObjectIndex, decode_image

REFLECT_Z = np.diag([1.0, 1.0, -1.0, 1.0])
ALPHA_FORMATS = {47, 4, 54, 55, 56, 57, 58, 59}
SKIP_NAMES = ("SkyBox", "FX_", "light_")
# Camp-coloured duplicates: the game shows one set per viewer camp.
VARIANT_GROUPS = ("Grass", "Plant", "Props")
MOSS_FACE_Y = 0.55   # faces tilted less than ~57 degrees from up take the moss layer
MOSS_TILE = 0.18     # grass texture repeats per map unit


def local_matrix(transform):
    p, q, s = transform.m_LocalPosition, transform.m_LocalRotation, transform.m_LocalScale
    x, y, z, w = q.x, q.y, q.z, q.w
    norm = (x * x + y * y + z * z + w * w) ** .5 or 1
    x, y, z, w = x / norm, y / norm, z / norm, w / norm
    rotation = np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ])
    m = np.eye(4)
    m[:3, :3] = rotation * [s.x, s.y, s.z]
    m[:3, 3] = [p.x, p.y, p.z]
    return m


def world_matrix(transform):
    m = local_matrix(transform)
    names = [transform.m_GameObject.read().m_Name]
    active = transform.m_GameObject.read().m_IsActive
    while transform.m_Father.m_PathID:
        transform = transform.m_Father.read()
        game_object = transform.m_GameObject.read()
        names.append(game_object.m_Name)
        active &= game_object.m_IsActive
        m = local_matrix(transform) @ m
    return m, list(reversed(names)), active


class ArtScene:
    def __init__(self, store, level=2, max_texture=1024, camp=1):
        self.store = store
        self.relative = f"assetbundle/scene/scene_artist_5v5_v4_lv{level}.assetbundle"
        self.index = ObjectIndex(store, self.relative)
        self.env, _ = store.bundle(self.relative)
        self.max_texture = max_texture
        # Props_B / Props_R, Plant_B / Plant_R, Grass_B / Grass_R and the Custom_HD B / R
        # groups are the two halves of the map (blue side, red side), not camp-coloured
        # duplicates: hiding one leaves its half without walls, bushes and plants while the
        # terrain bake still shows their dark footprints.
        self.hidden = set()
        self.stats = {"renderers": 0, "skipped": 0, "meshes": 0, "materials": 0, "textures": 0,
                      "triangles": 0, "bundle": self.relative,
                      "unreadable_dependencies": [r for r, _ in self.index.unreadable]}

    def add_to(self, scene, parent=None):
        self.scene = scene
        self.mesh_cache, self.material_cache, self.texture_cache = {}, {}, {}
        self.clamp_sampler = None
        root = scene.node("Map art scene", children=[])
        if parent is not None:
            scene.data["nodes"][parent].setdefault("children", []).append(root)
        for obj in self.env.objects:
            if obj.type.name != "MeshRenderer":
                continue
            renderer = obj.read()
            game_object = renderer.m_GameObject.read()
            components = {pair.component.type.name: pair.component for pair in game_object.m_Component}
            if not renderer.m_Enabled or "MeshFilter" not in components or "Transform" not in components:
                self.stats["skipped"] += 1
                continue
            matrix, names, active = world_matrix(components["Transform"].read())
            if not active or any(any(token in n for token in SKIP_NAMES) for n in names) \
                    or any(n in self.hidden for n in names):
                self.stats["skipped"] += 1
                continue
            mesh_filter = components["MeshFilter"].read()
            if not mesh_filter.m_Mesh.m_PathID:
                self.stats["skipped"] += 1
                continue
            try:
                mesh = self._mesh(mesh_filter.m_Mesh, tuple(
                    (m.m_FileID, m.m_PathID) for m in renderer.m_Materials), renderer.m_Materials)
            except ValueError:
                self.stats["skipped"] += 1
                continue
            converted = REFLECT_Z @ matrix @ REFLECT_Z
            node = scene.add("nodes", {"name": "/".join(names[-2:]), "mesh": mesh,
                                       "matrix": [float(v) for v in converted.T.flatten()]})
            scene.data["nodes"][root]["children"].append(node)
            self.stats["renderers"] += 1
        return root

    def _mesh(self, pointer, key, materials):
        cache_key = (pointer.m_PathID, key)
        if cache_key in self.mesh_cache:
            return self.mesh_cache[cache_key]
        from UnityPy.helpers.MeshHelper import MeshHandler
        mesh = self.index.get(pointer, "Mesh")[0].read()
        handler = MeshHandler(mesh)
        handler.process()
        vertices = [(x, y, -z) for x, y, z in handler.m_Vertices]
        count = len(vertices)
        if not 0 < count <= 65535:
            raise ValueError(f"unsupported vertex count in {mesh.m_Name}")
        scene = self.scene
        attributes = {"POSITION": scene.accessor(vertices, "VEC3", "3f", 5126)}
        if handler.m_UV0 is not None and len(handler.m_UV0) == count:
            attributes["TEXCOORD_0"] = scene.accessor([(u, 1 - v) for u, v in handler.m_UV0], "VEC2", "2f", 5126)
        if handler.m_Normals is not None and len(handler.m_Normals) == count:
            normals = np.asarray(handler.m_Normals, dtype=np.float64) * [1, 1, -1]
            lengths = np.linalg.norm(normals, axis=1)
            lengths[lengths < 1e-6] = 1
            attributes["NORMAL"] = scene.accessor(normals / lengths[:, None], "VEC3", "3f", 5126)
        primitives = []
        moss_attributes = None
        for submesh, triangles in enumerate(handler.get_triangles()):
            moss_material = self._moss_material(materials[submesh]) if submesh < len(materials) else None
            moss = []
            if moss_material is not None:
                triangles, moss = self._split_moss(vertices, triangles)
            faces = [(i,) for a, b, c in triangles for i in (a, c, b)]
            if moss:
                if moss_attributes is None:
                    # The shader tiles its grass layer in world space; local x/z stands in for it.
                    moss_attributes = dict(attributes, TEXCOORD_0=scene.accessor(
                        [(x * MOSS_TILE, z * MOSS_TILE) for x, _, z in vertices], "VEC2", "2f", 5126))
                moss_faces = [(i,) for a, b, c in moss for i in (a, c, b)]
                primitives.append({"attributes": moss_attributes, "material": moss_material,
                                   "indices": scene.accessor(moss_faces, "SCALAR", "H", 5123)})
                self.stats["triangles"] += len(moss_faces) // 3
            if not faces:
                continue
            primitive = {"attributes": attributes, "indices": scene.accessor(faces, "SCALAR", "H", 5123)}
            if submesh < len(materials):
                material = self._material(materials[submesh])
                if material is not None:
                    primitive["material"] = material
            primitives.append(primitive)
            self.stats["triangles"] += len(faces) // 3
        if not primitives:
            raise ValueError(f"{mesh.m_Name} has no triangles")
        index = scene.add("meshes", {"name": mesh.m_Name, "primitives": primitives})
        self.mesh_cache[cache_key] = index
        self.stats["meshes"] += 1
        return index

    @staticmethod
    def _split_moss(vertices, triangles):
        """Split triangles into (rock, moss): faces pointing up get moss. The map's meshes ship
        without normals, so the face normal comes from the glTF winding (a, c, b)."""
        pts = np.asarray(vertices, dtype=np.float64)
        rock, moss = [], []
        for tri in triangles:
            a, b, c = pts[list(tri)]
            normal = np.cross(c - a, b - a)
            length = np.linalg.norm(normal)
            up = normal[1] / length if length > 1e-12 else 0.0
            (moss if up > MOSS_FACE_Y else rock).append(tuple(tri))
        return rock, moss

    def _moss_material(self, pointer):
        """Grass-layer material for shaders that blend moss onto up-facing rock
        (_Splat1 + _MossEnable): the splat texture tinted by _GrassColor2."""
        key = ("moss", pointer.m_FileID, pointer.m_PathID)
        if key in self.material_cache:
            return self.material_cache[key]
        self.material_cache[key] = None
        try:
            material = self.index.get(pointer, "Material")[0].read()
        except ValueError:
            return None
        saved = material.m_SavedProperties
        floats = dict(saved.m_Floats)
        splat = dict(saved.m_TexEnvs).get("_Splat1")
        if splat is None or not splat.m_Texture.m_PathID or not floats.get("_MossEnable"):
            return None
        texture, _ = self._texture(splat.m_Texture)
        if texture is None:
            return None
        tint = dict(saved.m_Colors).get("_GrassColor2")
        factor = [float(tint.r), float(tint.g), float(tint.b), 1.0] if tint is not None else [.4, .5, .3, 1.0]
        entry = {"name": f"{material.m_Name} moss", "doubleSided": True,
                 "extensions": {"KHR_materials_unlit": {}},
                 "pbrMetallicRoughness": {"metallicFactor": 0, "baseColorFactor": factor,
                                          "baseColorTexture": {"index": texture}}}
        self.material_cache[key] = self.scene.add("materials", entry)
        return self.material_cache[key]

    def _material(self, pointer):
        key = (pointer.m_FileID, pointer.m_PathID)
        if key in self.material_cache:
            return self.material_cache[key]
        try:
            material = self.index.get(pointer, "Material")[0].read()
        except ValueError:
            self.material_cache[key] = None
            return None
        textures = {name: env.m_Texture for name, env in material.m_SavedProperties.m_TexEnvs
                    if env.m_Texture.m_PathID}
        entry = {"name": material.m_Name, "doubleSided": True,
                 "extensions": {"KHR_materials_unlit": {}},
                 "pbrMetallicRoughness": {"metallicFactor": 0}}
        colors = dict(material.m_SavedProperties.m_Colors)
        tint = colors.get("_Color") or colors.get("_MainColor")
        if tint is not None:
            entry["pbrMetallicRoughness"]["baseColorFactor"] = [
                min(1.0, max(0.0, float(c))) for c in (tint.r, tint.g, tint.b, 1.0)]
        envs = {name: env for name, env in material.m_SavedProperties.m_TexEnvs if env.m_Texture.m_PathID}
        main = textures.get("_MainTex")
        if main is not None:
            texture, alpha = self._texture(main)
            if texture is not None:
                info = {"index": texture}
                transform = self._uv_transform(envs["_MainTex"])
                if transform:
                    info["extensions"] = {"KHR_texture_transform": transform}
                entry["pbrMetallicRoughness"]["baseColorTexture"] = info
                if alpha:
                    entry["alphaMode"] = "MASK"
                    entry["alphaCutoff"] = 0.5
        emissive = textures.get("_EmissiveTex")
        if emissive is not None:
            texture, _ = self._texture(emissive)
            if texture is not None:
                entry["emissiveTexture"] = {"index": texture}
                entry["emissiveFactor"] = [1.0, 1.0, 1.0]
        index = self.scene.add("materials", entry)
        self.material_cache[key] = index
        self.stats["materials"] += 1
        return index

    def _uv_transform(self, env):
        """Unity _ST (uv * scale + offset) in glTF's flipped-v texture space.

        The terrain tiles share map-wide UVs; each tile's material selects its
        quarter with scale 4 and an offset, so this matters for the ground.
        """
        sx, sy = float(env.m_Scale.x), float(env.m_Scale.y)
        ox, oy = float(env.m_Offset.x), float(env.m_Offset.y)
        if (sx, sy, ox, oy) == (1.0, 1.0, 0.0, 0.0):
            return None
        used = self.scene.data.setdefault("extensionsUsed", [])
        if "KHR_texture_transform" not in used:
            used.append("KHR_texture_transform")
        return {"scale": [sx, sy], "offset": [ox, 1.0 - sy - oy]}

    def _texture(self, pointer):
        key = pointer.m_PathID
        if key in self.texture_cache:
            return self.texture_cache[key]
        try:
            texture, tail = self.index.get(pointer, "Texture2D")
            texture = texture.read()
            image = decode_image(texture, tail)
        except ValueError:
            self.texture_cache[key] = (None, False)
            return None, False
        alpha = int(texture.m_TextureFormat) in ALPHA_FORMATS
        if max(image.size) > self.max_texture:
            ratio = self.max_texture / max(image.size)
            image = image.resize((max(1, int(image.width * ratio)), max(1, int(image.height * ratio))),
                                 Image.Resampling.LANCZOS)
        out = io.BytesIO()
        if alpha:
            image.save(out, format="PNG")
            mime = "image/png"
        else:
            image.convert("RGB").save(out, format="JPEG", quality=88)
            mime = "image/jpeg"
        view = self.scene.buffer_view(out.getvalue())
        source = self.scene.add("images", {"name": texture.m_Name, "bufferView": view, "mimeType": mime})
        entry = {"source": source}
        settings = texture.m_TextureSettings
        if (settings.m_WrapU, settings.m_WrapV) == (1, 1):
            # Repeat blends the opposite edge into Unity's baked terrain tiles.
            if self.clamp_sampler is None:
                self.scene.data.setdefault("samplers", [])
                self.clamp_sampler = self.scene.add("samplers", {"wrapS": 33071, "wrapT": 33071})
            entry["sampler"] = self.clamp_sampler
        index = self.scene.add("textures", entry)
        self.texture_cache[key] = (index, alpha)
        self.stats["textures"] += 1
        return index, alpha


def add_art_scene(scene, store, level=2, max_texture=1024, camp=1):
    art = ArtScene(store, level, max_texture, camp)
    art.add_to(scene)
    return art.stats

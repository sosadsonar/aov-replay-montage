"""Read the original low-detail Elsu and map structure models for an offline scene."""
import io
import math
import struct
from pathlib import Path

import numpy as np
from PIL import Image
import texture2ddecoder
import UnityPy
from UnityPy.helpers.MeshHelper import MeshHandler

from aov.core.bundle_payload import decode_candidate, decompress_lz4_chunks, payload_candidates, serialized_size


STEM = "19614_elsu_battle_low"
RENDERER = "19614_BaiLiShouYue_Lowlow"
REFLECT_Z = np.diag([1, 1, -1, 1])


class PlainAssetBundle:
    """The AssetBundle object of a file without a type tree, read by hand: the game replaced m_Container by a table
    keyed by the Java hash of the resource path, which UnityPy's own layout does not know."""

    def __init__(self, data):
        def number(kind="i"):
            nonlocal at
            value, = struct.unpack_from("<" + kind, data, at)
            at += struct.calcsize(kind)
            return value

        def text():
            nonlocal at
            size = number()
            value = data[at:at + size].decode()
            at += (size + 3) & ~3
            return value

        at = 0
        self.m_Container, self.m_PreloadTable = [], []
        self.m_Name = text()
        count = number()
        at += count * 12                                # preload table: (file, path id)
        if number():
            raise ValueError(f"{self.m_Name}: a plain container is not expected here")
        at += 20                                        # main asset
        self.path_ids = {}
        for _ in range(number()):
            key, _, _, _, path_id = struct.unpack_from("<Iiiiq", data, at)
            self.path_ids[key] = path_id
            at += 24
        number()
        text()
        self.m_Dependencies = [text() for _ in range(number())]


def path_hash(resource):
    """Key of a resource path in m_newPathContainer (JavaHashCodeIgnoreCase)."""
    value = 0
    for char in resource.lower():
        value = (value * 31 + ord(char)) & 0xffffffff
    return value


def bundle_assets(environment):
    """{path hash: path id} of the assets a bundle offers by name."""
    for entry in environment.objects:
        if entry.type.name == "AssetBundle":
            bundle = entry.read()
            if isinstance(bundle, PlainAssetBundle):
                return bundle.path_ids
            return {k & 0xffffffff: v.asset.m_PathID for k, v in getattr(bundle, "m_newPathContainer", None) or []}
    return {}


def _read_plain_bundles():
    from UnityPy.files.ObjectReader import ObjectReader
    original = ObjectReader.parse_as_object

    def parse_as_object(self, *args, **kwargs):
        if self.type.name == "AssetBundle" and not self.assets_file._enable_type_tree:
            return PlainAssetBundle(self.get_raw_data())
        return original(self, *args, **kwargs)
    ObjectReader.parse_as_object = ObjectReader.read = parse_as_object
    own_node = ObjectReader._get_typetree_node

    def node(self, given=None):
        # The game's engine adds fields (Yarp lightmaps) that the stock layouts of UnityPy lack; bundles that carry
        # their type trees tell the real layout to those that do not.
        if given is None and not (self.serialized_type and self.serialized_type.node):
            given = LAYOUTS.get(self.class_id) or _renderer(self.class_id, own_node(self, None))
        return own_node(self, given)
    ObjectReader._get_typetree_node = node


def _renderer(class_id, stock):
    """The layout of a kind of renderer no bundle has described yet: all renderers begin alike, so the beginning is that of one the game did describe."""
    known = next((LAYOUTS[k] for k in RENDERERS if k in LAYOUTS), None)
    if class_id not in RENDERERS or known is None:
        return None
    end = lambda node: next(k for k, part in enumerate(node.m_Children) if part.m_Name == "m_SortingOrder") + 1
    values = {k: getattr(stock, k) for k in ("m_Level", "m_Type", "m_Name", "m_ByteSize", "m_Version", "m_TypeFlags", "m_VariableCount", "m_Index", "m_MetaFlag") if getattr(stock, k, None) is not None}
    LAYOUTS[class_id] = type(stock)(**values, m_Children=[*known.m_Children[:end(known)], *stock.m_Children[end(stock):]])
    return LAYOUTS[class_id]


def _keep_type_trees():
    """The bundles repeat the same descriptions of their types; reading each only once halves the time a bundle takes."""
    from UnityPy.helpers import TypeTreeNode as module
    node, known = module.TypeTreeNode, {}
    original = node.parse_blob.__func__

    def parse_blob(cls, reader, version):
        start = reader.Position
        count, words = reader.read_int(), reader.read_int()
        size = module._get_blob_node_struct(reader.endian, version)[0].size * count + words
        key = version, reader.endian, count, reader.read_bytes(size)
        if key not in known:
            reader.Position = start
            known[key] = original(cls, reader, version)
        reader.Position = start + 8 + size
        return known[key]
    node.parse_blob = classmethod(lambda cls, reader, version: (original if version >= 23 else parse_blob)(cls, reader, version))


def _learn_layouts(environment):
    for entry in environment.objects:
        kind = entry.serialized_type
        if kind and kind.node and entry.type.name != "MonoBehaviour":
            LAYOUTS.setdefault(entry.class_id, kind.node)


RENDERERS = 23, 199, 137, 96, 120                       # MeshRenderer, ParticleSystemRenderer, SkinnedMeshRenderer, TrailRenderer, LineRenderer
LAYOUTS = {}                                            # class id -> type tree seen in the game's own bundles
_read_plain_bundles()
_keep_type_trees()


def unpack_bundle(path):
    data = path.read_bytes()
    offset, codec = next(payload_candidates(data))
    payload = None
    if codec == "lz4":
        # Unity splits LZ4 payloads into independent 128 KiB blocks.
        try:
            payload = decompress_lz4_chunks(data[offset:], 256 << 20)
            serialized_size(payload)
        except (ValueError, IndexError):
            payload = None
    if payload is None:
        payload = decode_candidate(data, offset, codec, 256 << 20)
    size = serialized_size(payload)
    environment = UnityPy.load(payload[:size])
    _learn_layouts(environment)
    return environment, payload[size + _stream_padding(environment, payload, size):]


def _stream_padding(environment, payload, size):
    """Zero bytes between the serialized file and its streamed resource (.resS).

    A few bundles (charbattle_5v5_all_raw) pad to 16 bytes, most do not, and a stream may itself begin with zeros.
    The resource ends with the last texture or mesh that uses it, so its length tells the two apart. A wrong start
    turns every texture of the bundle into coloured noise.
    """
    padding = -size % 16
    if not padding or size + padding > len(payload) or any(payload[size:size + padding]):
        return 0
    end = 0
    for entry in environment.objects:
        if entry.type.name in ("Texture2D", "Mesh"):
            try:
                stream = entry.read().m_StreamData
            except (ValueError, AttributeError, EOFError):
                continue
            if stream and stream.path:
                end = max(end, stream.offset + stream.size)
    return padding if len(payload) - size - padding == end else 0


def find_renderer(environment):
    for entry in environment.objects:
        if entry.type.name == "SkinnedMeshRenderer":
            renderer = entry.read()
            if renderer.m_GameObject.read().m_Name == RENDERER:
                return renderer
    raise ValueError(f"could not find {RENDERER} in the supplied Elsu bundle")


def resolve(pointer, environment, expected_type):
    matches = [o for o in environment.objects
               if o.path_id == pointer.m_PathID and o.type.name == expected_type]
    if len(matches) != 1:
        raise ValueError(f"could not resolve {expected_type} object {pointer.m_PathID}")
    return matches[0].read()


def transform_matrix(transform):
    q = transform.m_LocalRotation
    x, y, z, w = np.array([q.x, q.y, q.z, q.w]) / math.sqrt(q.x*q.x + q.y*q.y + q.z*q.z + q.w*q.w)
    rotation = np.array([
        [1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
        [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
        [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)],
    ])
    s, t = transform.m_LocalScale, transform.m_LocalPosition
    matrix = np.eye(4)
    matrix[:3, :3] = rotation @ np.diag([s.x, s.y, s.z])
    matrix[:3, 3] = [t.x, t.y, t.z]
    return matrix


def renderer_matrix(renderer):
    obj = renderer.m_GameObject.read()
    transform = next(pair.component.read() for pair in obj.m_Component
                     if pair.component.type.name == "Transform")
    combined = np.eye(4)
    visited = set()
    while transform:
        identifier = transform.object_reader.path_id
        if identifier in visited:
            raise ValueError("cycle in the renderer hierarchy")
        visited.add(identifier)
        combined = transform_matrix(transform) @ combined
        transform = transform.m_Father.read() if transform.m_Father.m_PathID else None
    return REFLECT_Z @ combined @ REFLECT_Z


def image_bytes(main_texture, tail):
    stream = main_texture.m_StreamData
    if not stream or not stream.path or stream.offset + stream.size > len(tail):
        raise ValueError("base texture is outside its recovered resource stream")
    image = tail[stream.offset:stream.offset+stream.size]
    width, height = main_texture.m_Width, main_texture.m_Height
    if main_texture.m_TextureFormat != 45 or len(image) < ((width + 3)//4)*((height + 3)//4)*8:
        raise ValueError("unsupported or truncated base texture")
    rgba = texture2ddecoder.decode_etc2(image, width, height)
    bitmap = Image.frombytes("RGBA", (width, height), rgba, "raw", "BGRA")
    bitmap = bitmap.transpose(Image.Transpose.FLIP_TOP_BOTTOM).convert("RGB")
    out = io.BytesIO()
    bitmap.save(out, format="PNG")
    return out.getvalue()


def asset_material(scene, material, textures, tail):
    texture_slot = next(v for name, v in material.m_SavedProperties.m_TexEnvs if name == "_MainTex")
    texture = resolve(texture_slot.m_Texture, textures, "Texture2D")
    data = image_bytes(texture, tail)
    buffer_view = scene.buffer_view(data)
    image = scene.add("images", {"name": texture.m_Name, "bufferView": buffer_view, "mimeType": "image/png"})
    tex = scene.add("textures", {"source": image})
    return scene.add("materials", {"name": material.m_Name, "doubleSided": True,
                                   "extensions": {"KHR_materials_unlit": {}},
                                   "pbrMetallicRoughness": {"baseColorTexture": {"index": tex},
                                                           "metallicFactor": 0}})


def add_skin(scene, renderer, mesh, root):
    bones = [p.read() for p in renderer.m_Bones]
    inverses = np.asarray([
        [[getattr(mat, f"e{i}{j}") for j in range(4)] for i in range(4)]
        for mat in mesh.m_BindPose
    ])
    if inverses.shape != (len(bones), 4, 4) or not np.isfinite(inverses).all():
        raise ValueError("mesh bind poses do not match the hero bones")
    converted = REFLECT_Z @ inverses @ REFLECT_Z
    poses = np.linalg.inv(converted)
    bone_indexes = {p.m_PathID: index for index, p in enumerate(renderer.m_Bones)}
    if len(bone_indexes) != len(bones):
        raise ValueError("duplicate Elsu joint reference")
    joints = [scene.add("nodes", {"name": bone.m_GameObject.read().m_Name, "children": []})
              for bone in bones]
    for index, bone in enumerate(bones):
        parent = bone.m_Father
        while parent.m_PathID and parent.m_PathID not in bone_indexes:
            parent = parent.read().m_Father
        parent_index = bone_indexes.get(parent.m_PathID)
        if parent_index is None:
            matrix = poses[index]
            parent_node = root
        else:
            matrix = converted[parent_index] @ poses[index]
            parent_node = joints[parent_index]
        scene.data["nodes"][joints[index]]["matrix"] = matrix.T.flatten().tolist()
        scene.data["nodes"][parent_node]["children"].append(joints[index])
    # glTF represents matrices in column-major order.
    accessor = scene.accessor([tuple(matrix.T.flatten()) for matrix in converted],
                              "MAT4", "16f", 5126, bounds=False)
    return scene.add("skins", {"name": "Elsu original bind rig", "joints": joints,
                               "inverseBindMatrices": accessor, "skeleton": root})


def mesh_primitive(scene, handler, material):
    vertices = [(x, y, -z) for x, y, z in handler.m_Vertices]
    uv = [(u, 1-v) for u, v in handler.m_UV0]
    triangles = handler.get_triangles()
    if len(triangles) != 1 or not (0 < len(vertices) <= 65535 and len(vertices) == len(uv)):
        raise ValueError("unexpected mesh layout")
    faces = [(i,) for a, b, c in triangles[0] for i in (a, c, b)]
    if not faces or any(not 0 <= i < len(vertices) for (i,) in faces):
        raise ValueError("missing triangles or face index out of range")
    attributes = {
        "POSITION": scene.accessor(vertices, "VEC3", "3f", 5126),
        "TEXCOORD_0": scene.accessor(uv, "VEC2", "2f", 5126),
    }
    if handler.m_Normals is not None:
        normals = np.array(handler.m_Normals) * [1, 1, -1]
        lengths = np.linalg.norm(normals, axis=1)
        if len(normals) != len(vertices) or np.any(lengths < 1e-6):
            raise ValueError("invalid mesh normals")
        attributes["NORMAL"] = scene.accessor(normals / lengths[:, None], "VEC3", "3f", 5126)
    return {
        "attributes": attributes,
        "indices": scene.accessor(faces, "SCALAR", "H", 5123),
        "material": material,
    }


def attach_elsu(scene, actor_node, directory):
    folder = Path(directory)
    main, _ = unpack_bundle(folder / f"{STEM}.assetbundle")
    geometry, tail = unpack_bundle(folder / f"{STEM}_raw_h.assetbundle")
    materials, _ = unpack_bundle(folder / f"{STEM}_raw_mat.assetbundle")
    renderer = find_renderer(main)
    mesh = resolve(renderer.m_Mesh, geometry, "Mesh")
    handler = MeshHandler(mesh)
    handler.process()
    channels = mesh.m_VertexData.m_Channels
    if (len(channels) < 14 or channels[12].dimension != 0 or
            (channels[13].dimension, channels[13].format) != (1, 10) or
            handler.m_BoneWeights is not None or len(renderer.m_Materials) != 1):
        raise ValueError("unexpected Elsu rigid skin layout")
    indices = handler.m_BoneIndices
    if (not indices or len(indices) != len(handler.m_Vertices) or
            any(len(row) != 1 or not 0 <= row[0] < len(renderer.m_Bones) for row in indices)):
        raise ValueError("invalid Elsu joint indices")
    material = resolve(renderer.m_Materials[0], materials, "Material")
    primitive = mesh_primitive(scene, handler, asset_material(scene, material, geometry, tail))
    primitive["attributes"].update(
        JOINTS_0=scene.accessor([(row[0], 0, 0, 0) for row in indices], "VEC4", "4H", 5123),
        WEIGHTS_0=scene.accessor([(1, 0, 0, 0)] * len(indices), "VEC4", "4f", 5126),
    )
    mesh_id = scene.add("meshes", {"name": mesh.m_Name, "primitives": [primitive]})
    space = scene.add("nodes", {"name": "Elsu renderer space",
                                "matrix": renderer_matrix(renderer).T.flatten().tolist(), "children": []})
    skin = add_skin(scene, renderer, mesh, space)
    mesh_node = scene.add("nodes", {"name": mesh.m_Name, "mesh": mesh_id, "skin": skin})
    scene.data["nodes"][space]["children"].append(mesh_node)
    scene.data["nodes"][actor_node]["children"] = [space]
    scene.data["nodes"][actor_node]["name"] = "Elsu skin 19614"


def structure_meshes(scene, directory):
    folder = Path(directory)
    models, _ = unpack_bundle(folder / "charbattle_5v5_all.assetbundle")
    textures, tail = unpack_bundle(folder / "charbattle_5v5_all_raw.assetbundle")
    expected = {f"M_5V5_06{team}{kind.title()}_01": (kind, camp)
                for camp, team in ((1, "Blue"), (2, "Red"))
                for kind in ("tower", "crystal")}
    meshes = {}
    for entry in models.objects:
        if entry.type.name != "MeshFilter":
            continue
        mesh_filter = entry.read()
        game_object = mesh_filter.m_GameObject.read()
        key = expected.get(game_object.m_Name)
        if key is None:
            continue
        transform = next(pair.component.read() for pair in game_object.m_Component
                         if pair.component.type.name == "Transform")
        root_name = transform.m_Father.read().m_GameObject.read().m_Name
        expected_root = f"P_{game_object.m_Name[2:]}_Idle_Low"
        if root_name != expected_root:
            continue
        renderer = next(pair.component.read() for pair in game_object.m_Component
                        if pair.component.type.name == "MeshRenderer")
        if key in meshes or len(renderer.m_Materials) != 1 or not np.allclose(renderer_matrix(renderer), np.eye(4), atol=1e-5):
            raise ValueError(f"unexpected structure renderer layout: {root_name}")
        mesh = mesh_filter.m_Mesh.read()
        handler = MeshHandler(mesh)
        handler.process()
        material = asset_material(scene, renderer.m_Materials[0].read(), textures, tail)
        primitive = mesh_primitive(scene, handler, material)
        meshes[key] = scene.add("meshes", {"name": mesh.m_Name, "primitives": [primitive],
                                          "extras": {"unity_prefab": root_name}})
    if set(meshes) != set(expected.values()):
        raise ValueError("missing blue or red idle tower or crystal model")
    return meshes

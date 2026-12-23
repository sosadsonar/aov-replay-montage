"""Render map 20011's design volumes as vegetation and water."""
import io
import math
import random
import re
import struct
import zipfile

import numpy as np
from PIL import Image, ImageDraw

from aov.tables.map_landmarks import POSITION, ROTATION, ROTATION_TAG, WORLD_TAG

NAMES = re.compile(rb"ON(Jungle_grass_[A-Za-z_0-9]+|Jungle_River_polygon_[A-Za-z]+)(?=\x0e)")
VERTICES = re.compile(rb"ONp[0-9]+(?=\x0e)")
DIMENSIONS = re.compile(rb"\x08\0\0\0Size.{20,50}?TypeVInt3", re.S)


def world_position(data, name_end):
    offset = data.index(WORLD_TAG, name_end, name_end + 120)
    values = POSITION.unpack_from(data, offset + len(WORLD_TAG))
    return (values[0] / 1000, values[1] / 1000, -values[2] / 1000)


def design_volumes(archive, landmarks):
    with zipfile.ZipFile(archive) as resources:
        data = resources.read(landmarks["design_resource"])
    rivers, grass = {}, {}
    for match in NAMES.finditer(data):
        name = match[1].decode("ascii")
        child_record = match.end() + 14
        tag, size, fields = struct.unpack_from("<III", data, child_record)
        if tag != 4 or fields not in (2, 3) or not 100 < size < 10000:
            raise ValueError(f"unrecognized map design object {name}")
        record = data[match.end():child_record+8+size]
        if name.startswith("Jungle_River_"):
            river = [world_position(record, vertex.end()) for vertex in VERTICES.finditer(record)]
            if len(river) < 3 or len(river) != len(set(river)):
                raise ValueError(f"invalid river polygon {name}")
            rivers[name] = river
            continue
        dimensions = DIMENSIONS.search(record)
        sizes = [int(v) / 1000 for v in re.findall(rb"V(\d+)", record[dimensions.end():dimensions.end()+240])] if dimensions else []
        if len(sizes) != 3 or min(sizes) <= 0:
            raise ValueError(f"missing grass dimensions for {name}")
        rotation = record.index(ROTATION_TAG, 0, 180) + len(ROTATION_TAG)
        qx, qy, qz, qw = ROTATION.unpack_from(record, rotation)
        if qx or qz or not 990 <= math.hypot(qy, qw) <= 1010:
            raise ValueError(f"unrecognized grass rotation for {name}")
        grass[name] = world_position(record, 0), sizes, -2 * math.atan2(qy, qw)
    if not rivers or not grass:
        raise ValueError("map design has no verified river polygons or grass volumes")
    return rivers, grass


def triangulate(points):
    """Ear clipping for the serialized ordered, concave river outlines."""
    def cross(a, b, c):
        ax, _, az = points[a]
        bx, _, bz = points[b]
        cx, _, cz = points[c]
        return (bx-ax)*(cz-az) - (bz-az)*(cx-ax)

    remaining = list(range(len(points)))
    area = sum(points[i-1][0] * p[2] - points[i-1][2] * p[0] for i, p in enumerate(points))
    if area < 0:
        remaining.reverse()
    faces = []
    while len(remaining) > 3:
        for i, b in enumerate(remaining):
            a, c = remaining[i-1], remaining[(i+1) % len(remaining)]
            if cross(a, b, c) <= 1e-8:
                continue
            if any(min(cross(a, b, j), cross(b, c, j), cross(c, a, j)) >= -1e-8
                   for j in remaining if j not in (a, b, c)):
                continue
            faces.extend((a, c, b))
            del remaining[i]
            break
        else:
            raise ValueError("river polygon could not be triangulated")
    a, b, c = remaining
    return faces + [a, c, b]


def _embed_texture(scene, name, image, sampler):
    png = io.BytesIO()
    image.save(png, format="PNG")
    view = scene.buffer_view(png.getvalue())
    source = scene.add("images", {"name": name, "bufferView": view, "mimeType": "image/png"})
    return scene.add("textures", {"source": source, "sampler": sampler})


def _water_textures():
    """Bake one tileable ripple phase into both color and tangent-space normals."""
    v, u = np.mgrid[:256, :256] * (math.tau / 256)
    swell = np.sin(u - 2*v)
    ripple = np.sin(4*u + 7*v + 1.7*swell + .8*np.sin(2*u + v))
    cross_ripple = np.sin(9*u - 4*v + 1.4*np.sin(u + 2*v))
    height = .55*ripple + .28*cross_ripple + .17*swell
    # Wrapped central differences preserve the slopes at the tile borders.
    du = np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)
    dv = np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)
    normals = np.stack((-du * 2.0, dv * 2.0, np.ones_like(height)), axis=-1)
    normals /= np.linalg.norm(normals, axis=-1, keepdims=True)
    normal_pixels = np.rint((normals * .5 + .5) * 255).astype(np.uint8)
    crests = np.maximum(height, 0)**3
    color_pixels = np.array([35, 103, 127]) + swell[..., None] * [4, 9, 11]
    color_pixels += crests[..., None] * [32, 45, 44]
    return Image.fromarray(np.rint(color_pixels).astype(np.uint8)), Image.fromarray(normal_pixels)


def _subtract_triangle(polygon, triangle):
    """Partition a convex X/Z polygon outside a clockwise clip triangle."""
    fragments = []
    inside = polygon
    for (ax, az), (bx, bz) in zip(triangle, triangle[1:] + triangle[:1]):
        distances = [(bx-ax)*(z-az) - (bz-az)*(x-ax) for x, z in inside]
        distances = [d if abs(d) > 1e-9 else 0 for d in distances]
        inner, outer = [], []
        for i, point in enumerate(inside):
            d0, d1 = distances[i-1], distances[i]
            if d0*d1 < 0:
                x, z = inside[i-1]
                t = d0 / (d0-d1)
                crossing = x + t*(point[0]-x), z + t*(point[1]-z)
                inner.append(crossing)
                outer.append(crossing)
            if d1 <= 0:
                inner.append(point)
            if d1 >= 0:
                outer.append(point)
        if len(inner) < 3:
            return [polygon]
        if len(outer) >= 3 and max(distances) > 0:
            fragments.append(outer)
        inside = inner
    if abs(sum(x*inside[i-1][1] - z*inside[i-1][0] for i, (x, z) in enumerate(inside))) < 1e-9:
        return [polygon]
    return fragments


def _river_mesh(polygon, covered):
    # Adjacent trigger volumes overlap. Keep one transparent surface at every point.
    indices = triangulate(polygon)
    points = [(x, z) for x, _, z in polygon]
    triangles = [[points[i] for i in indices[start:start+3]] for start in range(0, len(indices), 3)]
    vertices, faces = [], []
    for triangle in triangles:
        fragments = [triangle]
        for clip in covered:
            fragments = [rest for part in fragments for rest in _subtract_triangle(part, clip)]
        for part in fragments:
            start = len(vertices)
            vertices.extend((x, .204, z) for x, z in part)
            for i in range(1, len(part)-1):
                faces.extend((start, start+i, start+i+1))
    covered.extend(triangles)
    return vertices, faces


def _add_water(scene, rivers):
    color, normal = _water_textures()
    sampler = scene.add("samplers", {"wrapS": 10497, "wrapT": 10497})
    base = _embed_texture(scene, "River ripple color", color, sampler)
    bump = _embed_texture(scene, "River ripple normals", normal, sampler)
    water = scene.add("materials", {
        "name": "River", "doubleSided": True, "alphaMode": "BLEND",
        "pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, .78],
                                 "baseColorTexture": {"index": base},
                                 "metallicFactor": 0, "roughnessFactor": .22},
        "normalTexture": {"index": bump, "scale": .45},
    })
    covered = []
    for name, polygon in rivers.items():
        surface, faces = _river_mesh(polygon, covered)
        if not faces:
            continue
        mesh = scene.mesh(name, surface, faces, water)
        attributes = scene.data["meshes"][mesh]["primitives"][0]["attributes"]
        attributes["NORMAL"] = scene.accessor([(0, 1, 0)] * len(surface), "VEC3", "3f", 5126)
        attributes["TEXCOORD_0"] = scene.accessor(
            [(x / 9, z / 9) for x, _, z in surface], "VEC2", "2f", 5126)
        scene.node(name, mesh=mesh)


def _game_grass_texture(store):
    """Extract the upright three-blade sprite from the verified 512px grass atlas."""
    bundle = "assetbundle/scene/scene_artist_5v5_v4_lv2_raw.assetbundle"
    try:
        env, tail = store.bundle(bundle)
        from aov.scene.hero_model import decode_texture

        for obj in env.objects:
            if obj.type.name != "Texture2D":
                continue
            texture = obj.read()
            if (texture.m_Name, texture.m_Width, texture.m_Height) == ("T_5V5_06_Grass_01_D", 512, 512):
                atlas = Image.open(io.BytesIO(decode_texture(texture, tail))).convert("RGBA")
                sprite = np.array(atlas.crop((385, 12, 502, 257)))
                alpha = sprite[..., 3]
                if alpha.min() < 128 <= alpha.max():
                    # Lift the dark game atlas for the preview's linear PBR lighting.
                    sprite[..., :3] = np.minimum(sprite[..., :3] * [1.55, 1.55, 1.35], 255)
                    return Image.fromarray(sprite), texture.m_Name
    except (OSError, ValueError, ImportError, StopIteration, LookupError, EOFError, struct.error):
        # The fallback can also be built with only the decoded design archive.
        pass
    return None


def _procedural_grass_texture():
    mask = Image.new("L", (128, 256))
    brush = ImageDraw.Draw(mask)
    for tip_x, tip_y, width in [(14, 87, 11), (77, 7, 13), (116, 66, 10),
                                (38, 42, 9), (91, 120, 9)]:
        edges = ([], [])
        for t in np.linspace(0, 1, 21):
            x = 64 + (tip_x - 64) * t**1.6
            y = 255 + (tip_y - 255) * t
            half_width = width * (1 - t)**.8
            edges[0].append((x - half_width, y))
            edges[1].append((x + half_width, y))
        brush.polygon(edges[0] + edges[1][::-1], fill=255)
    image = Image.new("RGBA", mask.size, (91, 128, 65))
    image.putalpha(mask)
    return image


def _add_grass(scene, grass, image, name):
    sampler = scene.add("samplers", {"wrapS": 33071, "wrapT": 33071})
    texture = _embed_texture(scene, name, image, sampler)
    material = scene.add("materials", {
        "name": "Grass", "doubleSided": True, "alphaMode": "MASK", "alphaCutoff": .5,
        "pbrMetallicRoughness": {"baseColorTexture": {"index": texture},
                                 "metallicFactor": 0, "roughnessFactor": .9},
    })
    rng = random.Random(20011)
    for name, (position, size, yaw) in grass.items():
        sx, _, sz = size
        vertices, faces, uvs, colors = [], [], [], []
        for _ in range(max(8, round(sx*sz*7))):
            shade = rng.uniform(.74, 1)
            x, z = rng.uniform(-sx/2, sx/2), rng.uniform(-sz/2, sz/2)
            width, height = rng.uniform(.08, .20), rng.uniform(.35, .89)
            angle = rng.uniform(0, math.tau)
            dx, dz = width*math.cos(angle), width*math.sin(angle)
            # Both cards lean along the same axis and intersect along their centerlines.
            tip_x, tip_z = x-dz, z+dx
            root = (.38*shade, .44*shade, .32*shade)
            tip = (shade, shade, .86*shade)
            for a, b in ((dx, dz), (-dz, dx)):
                i = len(vertices)
                vertices.extend(((x-a, 0, z-b), (x+a, 0, z+b),
                                 (tip_x+a, height, tip_z+b), (tip_x-a, height, tip_z-b)))
                faces.extend((i, i+1, i+2, i, i+2, i+3))
                uvs.extend(((0, 1), (1, 1), (1, 0), (0, 0)))
                colors.extend((root, root, tip, tip))
        wide_indices = len(vertices) > 65535
        primitive = {
            "attributes": {
                "POSITION": scene.accessor(vertices, "VEC3", "3f", 5126),
                "TEXCOORD_0": scene.accessor(uvs, "VEC2", "2f", 5126),
                "COLOR_0": scene.accessor(colors, "VEC3", "3f", 5126),
            },
            "indices": scene.accessor([(i,) for i in faces], "SCALAR",
                                      "I" if wide_indices else "H", 5125 if wide_indices else 5123),
            "material": material,
        }
        mesh = scene.add("meshes", {"name": name, "primitives": [primitive]})
        x, _, z = position
        scene.node(name, mesh=mesh, translation=(x, .22, z),
                   rotation=(0, math.sin(yaw/2), 0, math.cos(yaw/2)))


def add_decor(scene, archive, landmarks, *, store=None):
    rivers, grass = design_volumes(archive, landmarks)
    scene.data.setdefault("samplers", [])
    _add_water(scene, rivers)
    found = _game_grass_texture(store) if store is not None else None
    image, name = found or (_procedural_grass_texture(), "Procedural grass")
    _add_grass(scene, grass, image, name)
    return {"river_polygons": len(rivers), "grass_volumes": len(grass), "grass_texture": name}

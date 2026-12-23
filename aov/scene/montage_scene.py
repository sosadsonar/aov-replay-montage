#!/usr/bin/env python3
"""Build the map 20011 navigation and video-tracked follow-shot preview as GLB."""
import argparse
import json
import math
from pathlib import Path
import struct
import zipfile


def navigation_mesh(archive_path, resource):
    with zipfile.ZipFile(archive_path) as archive:
        encoded = archive.read(resource)
    name = b"graph0_extra.binary"
    start = encoded.index(bytes([len(name)]) + name) + len(name) + 1
    length, = struct.unpack_from("<I", encoded, start)
    end = start + 4 + length
    if length % 4 or end > len(encoded):
        raise ValueError("invalid Recast tile section length")
    words = struct.unpack_from(f"<{length // 4}i", encoded, start + 4)
    if len(words) < 9 or words[:6] != (1, 1, 0, 0, 1, 1):
        raise ValueError("expected the verified single-tile map 20011 navigation layout")
    index_count = words[6]
    vertex_field = 7 + index_count
    if index_count <= 0 or index_count % 3 or vertex_field >= len(words):
        raise ValueError("invalid navmesh triangle count")
    indices = words[7:vertex_field]
    count = words[vertex_field]
    node_field = vertex_field + 1 + count * 3
    if not 0 < count <= 65535 or node_field >= len(words) or any(not 0 <= i < count for i in indices):
        raise ValueError("invalid navmesh vertex table")
    vertices = [
        (words[i] / 1000, words[i + 1] / 1000, -words[i + 2] / 1000)
        for i in range(vertex_field + 1, node_field, 3)
    ]
    triangle_count = index_count // 3
    if words[node_field] != triangle_count or len(words) - node_field != 1 + triangle_count * 5:
        raise ValueError("navmesh node table does not match its triangle table")
    for i in range(triangle_count):
        if words[node_field + 3 + i * 5:node_field + 6 + i * 5] != indices[i * 3:i * 3 + 3]:
            raise ValueError("navmesh node and triangle vertex indices disagree")
    # Reflect Unity Z into glTF space and reverse the triangle winding.
    faces = tuple(index for i in range(0, len(indices), 3)
                  for index in (indices[i], indices[i + 2], indices[i + 1]))
    return vertices, faces


class Scene:
    def __init__(self):
        self.data = {
            "asset": {"version": "2.0", "generator": "AoV montage preview"},
            "scene": 0, "scenes": [{"name": "Map 20011 follow-shot preview", "nodes": []}],
            "buffers": [], "bufferViews": [], "accessors": [],
            "images": [], "textures": [], "skins": [],
            "materials": [], "meshes": [], "nodes": [], "cameras": [], "animations": [],
            "extensionsUsed": ["KHR_materials_unlit"],
        }
        self.bin = bytearray()

    def add(self, table, item):
        index = len(self.data[table])
        self.data[table].append(item)
        return index

    def buffer_view(self, data):
        self.bin.extend(b"\0" * (-len(self.bin) % 4))
        start = len(self.bin)
        self.bin.extend(data)
        return self.add("bufferViews", {"buffer": 0, "byteOffset": start, "byteLength": len(data)})

    def array(self, values, shape, component, *, normalized=False, bounds=False):
        """An accessor straight from a (count, parts) array of the component's own type."""
        accessor = {"bufferView": self.buffer_view(values.tobytes()), "componentType": component, "count": len(values),
                    "type": shape}
        if normalized:
            accessor["normalized"] = True
        if bounds:
            accessor.update(min=values.min(axis=0).tolist(), max=values.max(axis=0).tolist())
        return self.add("accessors", accessor)

    def accessor(self, rows, shape, fmt, component, *, bounds=True):
        packer = struct.Struct("<" + fmt)
        packed = b"".join(packer.pack(*row) for row in rows)
        view = self.buffer_view(packed)
        accessor = {"bufferView": view, "componentType": component, "count": len(rows), "type": shape}
        if bounds:
            columns = list(zip(*packer.iter_unpack(packed)))
            accessor.update(min=list(map(min, columns)), max=list(map(max, columns)))
        return self.add("accessors", accessor)

    def material(self, name, color):
        return self.add("materials", {
            "name": name, "doubleSided": True,
            "extensions": {"KHR_materials_unlit": {}},
            "pbrMetallicRoughness": {"baseColorFactor": [*color, 1], "metallicFactor": 0},
        })

    def mesh(self, name, vertices, indices, material):
        position = self.accessor(vertices, "VEC3", "3f", 5126)
        index_buffer = self.accessor([(i,) for i in indices], "SCALAR", "H", 5123)
        return self.add("meshes", {"name": name, "primitives": [
            {"attributes": {"POSITION": position}, "indices": index_buffer, "material": material}
        ]})

    def node(self, name, **values):
        index = self.add("nodes", {"name": name, **values})
        self.data["scenes"][0]["nodes"].append(index)
        return index

    def file_bytes(self):
        self.bin.extend(b"\0" * (-len(self.bin) % 4))
        self.data["buffers"] = [{"byteLength": len(self.bin)}]
        meta = json.dumps({k: v for k, v in self.data.items() if v != []}, separators=(",", ":"), allow_nan=False).encode("utf-8")
        meta += b" " * (-len(meta) % 4)
        return (struct.pack("<4sII", b"glTF", 2, 28 + len(meta) + len(self.bin))
                + struct.pack("<I4s", len(meta), b"JSON") + meta
                + struct.pack("<I4s", len(self.bin), b"BIN\0") + self.bin)


def column(radius, height):
    rings = [
        (radius * math.cos(j * math.tau / 12), y, radius * math.sin(j * math.tau / 12))
        for y in (0, height) for j in range(12)
    ]
    vertices = rings + [(0, 0, 0), (0, height, 0)]
    faces = []
    for i in range(12):
        j = (i + 1) % 12
        faces.extend((i, j, j + 12, i, j + 12, i + 12, 24, j, i, 25, i + 12, j + 12))
    return vertices, faces


def playback_points(track):
    points = track["points"]
    if len(points) < 2 or any(a["video_ms"] >= b["video_ms"] for a, b in zip(points, points[1:])):
        raise ValueError("follow-shot needs increasing video samples")
    if any(b["video_ms"] - a["video_ms"] > 750 for a, b in zip(points, points[1:])):
        raise ValueError("follow-shot contains a gap longer than 750 ms")
    return points


def follow_camera(trajectory, times):
    positions = []
    for index, time in enumerate(times):
        nearby = [
            (p, 1 - abs(sample_time - time) / 750)
            for sample_time, p in zip(times[max(index - 5, 0):index + 6],
                                      trajectory[max(index - 5, 0):index + 6])
            if abs(sample_time - time) < 750
        ]
        total = sum(weight for _, weight in nearby)
        x, y, z = (
            sum(point[axis] * weight for point, weight in nearby) / total
            for axis in range(3)
        )
        positions.append((x, y + 18, z + 10))
    return positions


def build(archive, landmarks, track, hero_bundles=None, structure_bundles=None):
    if track["map_id"] != landmarks["map_id"] or track["map_id"] != 20011:
        raise ValueError("follow track and map must both refer to map 20011")
    points = playback_points(track)
    s = Scene()
    add_map(s, archive, landmarks, structure_bundles)
    trajectory = [(row["world_x"], 0.22, -row["world_z"]) for row in points]
    if hero_bundles:
        from aov.scene.unity_montage_models import attach_elsu
        if (track["hero_id"], track["skin_id"]) != (196, 14):
            raise ValueError("supplied model only matches hero 196 skin 14")
        actor = s.node(f"Hero {track['hero_id']} tracking root", translation=trajectory[0])
        attach_elsu(s, actor, hero_bundles)
    else:
        v, f = column(0.52, 1.8)
        marker = s.mesh("Tracked hero marker", v, f, s.material("Tracked hero", (1.0, 0.73, 0.16)))
        actor = s.node(f"Hero {track['hero_id']} position proxy", mesh=marker, translation=trajectory[0])
    animate_follow_shot(s, points, trajectory, actor)
    return s.file_bytes()


def add_map(s, archive, landmarks, structure_bundles=None, floor=True):
    """Add the map 20011 navigation mesh, towers, crystals and spawn markers."""
    if floor:
        vertices, faces = navigation_mesh(archive, landmarks["navigation_resource"])
        nav = s.mesh("Walkable surfaces", vertices, faces, s.material("Navigation ground", (0.13, 0.28, 0.25)))
        s.node("Map 20011 navigation mesh", mesh=nav)
    camp_colors = {1: (0.10, 0.53, 0.86), 2: (0.80, 0.17, 0.16)}
    meshes = {}
    structures = {}
    if structure_bundles:
        from aov.scene.unity_montage_models import structure_meshes
        structures = structure_meshes(s, structure_bundles)
    for row in landmarks["landmarks"]:
        kind, camp = row["kind"], row["camp"]
        key = (kind, camp)
        x, y, z = row["position_xyz_raw"]
        if key in structures:
            qx, qy, qz, qw = row["rotation_xyzw_raw"]
            length = math.hypot(qx, qy, qz, qw)
            if not 990 <= length <= 1010:
                raise ValueError(f"invalid map rotation for {row['name']}")
            s.node(row["name"], mesh=structures[key],
                   translation=[x / 1000, y / 1000, -z / 1000],
                   rotation=[-qx / length, -qy / length, qz / length, qw / length],
                   scale=[value / 1000 for value in row["scale_xyz_raw"]],
                   extras={"camp": camp, "kind": kind})
            continue
        if structure_bundles and kind == "spawn":
            continue
        if key not in meshes:
            radius, height = {"tower": (0.65, 2.8), "crystal": (1.35, 3.6), "spawn": (0.25, 0.15)}[kind]
            shape, tris = column(radius, height)
            meshes[key] = s.mesh(f"{kind.title()} camp {camp}", shape, tris, s.material(
                f"{kind.title()} camp {camp}", camp_colors[camp]))
        s.node(f"{row['name']} (camp {camp})", mesh=meshes[key],
               translation=[x / 1000, y / 1000 + 0.20, -z / 1000])


def animate_follow_shot(s, points, trajectory, actor):
    positions = follow_camera(trajectory, [row["video_ms"] for row in points])
    camera_id = s.add("cameras", {"name": "Follow shot", "type": "orthographic",
                                 "orthographic": {"xmag": 13, "ymag": 7.3, "znear": 0.1, "zfar": 160}})
    rotation = math.atan2(-18, 10) / 2
    camera = s.node("Follow camera", camera=camera_id, translation=positions[0],
                    rotation=[math.sin(rotation), 0, 0, math.cos(rotation)])
    first_ms = points[0]["video_ms"]
    time_keys = s.accessor([((p["video_ms"] - first_ms) / 1000,) for p in points], "SCALAR", "f", 5126)
    samplers, channels = [], []
    for node, path in ((actor, trajectory), (camera, positions)):
        target = s.accessor(path, "VEC3", "3f", 5126)
        channels.append({"sampler": len(samplers), "target": {"node": node, "path": "translation"}})
        samplers.append({"input": time_keys, "output": target, "interpolation": "LINEAR"})
    s.add("animations", {"name": "Video-derived follow track", "samplers": samplers, "channels": channels})
    s.data["scenes"][0]["extras"] = {
        "video_start_ms": first_ms, "video_end_ms": points[-1]["video_ms"],
        "timestamp_note": "Animation second zero starts at video_start_ms.",
        "positions": "Estimated from the recorded minimap. Short gaps are interpolated.",
        "camera_smoothing_ms": 750,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("decoded_zip", type=Path)
    parser.add_argument("landmarks", type=Path)
    parser.add_argument("track", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--hero-bundles", type=Path, help="directory with the exact Elsu skin low-detail siblings")
    parser.add_argument("--structure-bundles", type=Path, help="directory with the 5v5 structure bundle and raw textures")
    args = parser.parse_args()
    try:
        payload = build(args.decoded_zip, json.loads(args.landmarks.read_bytes()),
                        json.loads(args.track.read_bytes()), args.hero_bundles, args.structure_bundles)
        with args.output.open("xb") as file:
            file.write(payload)
    except (OSError, ValueError, KeyError, ImportError, StopIteration, struct.error, zipfile.BadZipFile) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")


if __name__ == "__main__":
    main()

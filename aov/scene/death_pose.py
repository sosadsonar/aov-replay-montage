"""Bake a forward collapse onto an existing hero rig's sampled animation."""
import numpy as np

from aov.scene.unity_anim import normalize_quaternions, slerp


CORPSE_SECONDS = 1.5
SETTLE_SECONDS = .74


def _trs(translation, rotation, scale):
    x, y, z, w = rotation
    basis = np.array([
        [1 - 2*(y*y + z*z), 2*(x*y - z*w), 2*(x*z + y*w)],
        [2*(x*y + z*w), 1 - 2*(x*x + z*z), 2*(y*z - x*w)],
        [2*(x*z - y*w), 2*(y*z + x*w), 1 - 2*(x*x + y*y)],
    ])
    matrix = np.eye(4)
    matrix[:3, :3] = basis * scale
    matrix[:3, 3] = translation
    return matrix


def _skin_surfaces(scene, root):
    """Read the tightly packed vertex and bind data emitted by HeroRig."""
    def rows(index, dtype, width):
        accessor = scene.data["accessors"][index]
        view = scene.data["bufferViews"][accessor["bufferView"]]
        # Read a copy so appending new animation data can resize scene.bin.
        return np.frombuffer(scene.bin, dtype, accessor["count"] * width,
                             view["byteOffset"]).reshape(-1, width).copy()

    for node_id in scene.data["nodes"][root]["children"]:
        node = scene.data["nodes"][node_id]
        if "skin" not in node:
            continue
        skin = scene.data["skins"][node["skin"]]
        # HeroRig shares the vertex array across the material primitives.
        attr = scene.data["meshes"][node["mesh"]]["primitives"][0]["attributes"]
        xyz = rows(attr["POSITION"], "<f4", 3)
        points = np.column_stack((xyz, np.ones(len(xyz))))
        joints = rows(attr["JOINTS_0"], "<u2", 4)
        weights = rows(attr["WEIGHTS_0"], "<f4", 4)
        inverse_bind = rows(skin["inverseBindMatrices"], "<f4", 16).reshape(-1, 4, 4)
        inverse_bind = inverse_bind.transpose(0, 2, 1)
        local = np.einsum("vjrc,vc,vj->vjr", inverse_bind[joints], points, weights)
        yield np.array(skin["joints"])[joints], local


def bake_collapse(scene, rig, facing_node, poses, age, ground_offset):
    """Blend out of the opening reaction, tip along local forward, and settle."""
    falling = (age >= 0) & (age <= CORPSE_SECONDS)
    if not falling.any():
        return []
    elapsed = age[falling]
    # Use a relaxed pose from the rig itself. Hold it once the limbs settle.
    idle = rig.pose_tracks([{"clip": "Idle", "start": 0, "end": 1, "fade": 0}], [.2])
    relax = np.clip((elapsed - .10) / .32, 0, 1)
    relax = relax**2 * (3 - 2*relax)
    changed = {path for path in set(poses) | set(idle) if path[:1] != "#"}      # "#": joints of a part that is switched
    for path in changed:
        tracks = poses.setdefault(path, {
            prop: np.tile(value, (len(age), 1)) for prop, value in rig.rest[path].items()
        })
        for prop, values in tracks.items():
            target = idle[path][prop][0] if path in idle else rig.rest[path][prop]
            if prop == "rotation":
                values[falling] = slerp(values[falling], np.broadcast_to(target, values[falling].shape), relax)
                values[:] = normalize_quaternions(values)
            else:
                values[falling] += (target - values[falling]) * relax[:, None]
            # A window can contain just the settled pose, so keep constant
            # overrides even when add_baked_animation omits their channels.
            if np.allclose(values, values[0], atol=1e-6):
                scene.data["nodes"][rig.nodes[path]][prop] = values[0].tolist()

    root = rig.nodes[""]
    nodes = scene.data["nodes"]
    surfaces = list(_skin_surfaces(scene, root))
    tracks_by_node = {rig.nodes[path]: tracks for path, tracks in poses.items()}
    rotation = np.tile([0., 0., 0., 1.], (len(age), 1))
    translation = np.zeros((len(age), 3))
    pitch = -np.deg2rad(np.interp(elapsed, [.08, .23, .36, .51, .60, SETTLE_SECONDS],
                                 [0, 10, 36, 90, 84, 90]))
    rotation[falling, 0] = np.sin(pitch / 2)
    rotation[falling, 3] = np.cos(pitch / 2)
    translation[falling, 2] = -.30 * np.clip((elapsed - .08) / .43, 0, 1)
    contact = np.clip((elapsed - .10) / .30, 0, 1)
    settled_height = None
    for frame, weight in zip(np.flatnonzero(falling), contact):
        if weight == 0:
            continue
        if age[frame] < SETTLE_SECONDS or settled_height is None:
            world = np.zeros((len(nodes), 4, 4))
            stack = [(root, _trs([0, 0, 0], rotation[frame], [1, 1, 1]))]
            while stack:
                node_id, parent = stack.pop()
                node = nodes[node_id]
                if "skin" in node:
                    continue
                channels = tracks_by_node.get(node_id, {})
                local = [channels[p][frame] if p in channels else node[p]
                         for p in ("translation", "rotation", "scale")]
                world[node_id] = parent @ _trs(*local)
                stack.extend((child, world[node_id]) for child in node.get("children", []))
            height = min(np.einsum("vji,vji->v", world[joints, 1, :], local).min()
                         for joints, local in surfaces)
            if age[frame] >= SETTLE_SECONDS:
                settled_height = height
        else:
            height = settled_height
        translation[frame, 1] = weight * (ground_offset - height)
    # Keep contact on the nominal ground plane, with a small rebound.
    translation[falling, 1] += np.interp(elapsed, [.51, .60, SETTLE_SECONDS], [0, .04, 0])

    collapse = scene.add("nodes", {"name": "Death collapse", "children": [root],
                                   "rotation": rotation[0].tolist(), "translation": translation[0].tolist()})
    nodes[facing_node]["children"] = [collapse]
    return [(collapse, "rotation", rotation, "LINEAR"), (collapse, "translation", translation, "LINEAR")]

"""The hero-screen model playing the battle's animation.

The game shows two families of models: LOD1..LOD3 in a match, "Show" on the hero screen, the finest there is. The Show
model has no battle clips but the same body bones, so those follow the battle skeleton. Hair, cloth and weapons carry
other names and numbers there: each follows the battle bone of its kind that stood nearest when the meshes were bound,
keeping the difference of that moment. What the battle model has no counterpart for stays with its parent; spare weapons
that only the hero screen uses are hidden.
"""
import re

import numpy as np

from aov.scene import hero_model as hm

DETAILS = ("show", "1", "2", "3")


def find_show(store, hero, skin):
    """(bundle, prefab name, path id) of the Show model on this install, or None."""
    prefix = f"{hero}{skin + 1}_"
    for folder, start in (("skin", prefix), ("hero", f"{hero}_")):
        for low in (False, True):
            for rel in store.find_resources(f"assetbundle/show/{folder}", lambda n: n.startswith(start) and "_raw" not in n
                                            and n.endswith(".assetbundle") and ("_low" in n) == low):
                for obj in store.bundle(rel)[0].objects:
                    if obj.type.name == "GameObject" and re.fullmatch(prefix + r"\w+_Show[13]", obj.peek_name() or ""):
                        return rel, obj.peek_name(), obj.path_id
    return None


def matrices(track, rest, count):
    """(count, 4, 4) local matrices from TRS samples in glTF space."""
    from aov.scene.effect_runtime import quaternion_matrix
    t, q, s = (np.broadcast_to(np.asarray(track.get(k, rest[k]), float), (count, len(rest[k]))) for k in ("translation", "rotation", "scale"))
    out = np.tile(np.eye(4), (count, 1, 1))
    out[:, :3, :3] = quaternion_matrix(q) * s[:, None, :]
    out[:, :3, 3] = t
    return out


def parts(m):
    """TRS samples of (n, 4, 4) matrices without shear; rotations keep to one side."""
    scale = np.linalg.norm(m[:, :3, :3], axis=1)
    turn = m[:, :3, :3] / np.maximum(scale[:, None, :], 1e-9)
    trace = np.stack([1 + turn[:, 0, 0] - turn[:, 1, 1] - turn[:, 2, 2], 1 - turn[:, 0, 0] + turn[:, 1, 1] - turn[:, 2, 2],
                      1 - turn[:, 0, 0] - turn[:, 1, 1] + turn[:, 2, 2], 1 + turn[:, 0, 0] + turn[:, 1, 1] + turn[:, 2, 2]], axis=1)
    pick = trace.argmax(axis=1)
    a, b, c = turn[:, 2, 1] - turn[:, 1, 2], turn[:, 0, 2] - turn[:, 2, 0], turn[:, 1, 0] - turn[:, 0, 1]
    d, e, f = turn[:, 0, 1] + turn[:, 1, 0], turn[:, 0, 2] + turn[:, 2, 0], turn[:, 1, 2] + turn[:, 2, 1]
    rows = np.stack([np.stack([trace[:, 0], d, e, a], 1), np.stack([d, trace[:, 1], f, b], 1),
                     np.stack([e, f, trace[:, 2], c], 1), np.stack([a, b, c, trace[:, 3]], 1)], axis=1)
    q = rows[np.arange(len(m)), pick]
    q /= np.linalg.norm(q, axis=1)[:, None]
    flips = np.cumprod(np.where((q[1:] * q[:-1]).sum(axis=1) < 0, -1, 1))
    q[1:] *= flips[:, None]
    return {"translation": m[:, :3, 3], "rotation": q, "scale": scale}


def bind_places(rig):
    """{bone path: 4x4 place of the bone, in glTF space, when the mesh was bound}."""
    paths, out = {}, {}

    def walk(transform, path):
        paths[transform.object_reader.path_id] = path
        for child in transform.m_Children:
            child = child.read()
            name = child.m_GameObject.read().m_Name
            walk(child, f"{path}/{name}" if path else name)
    walk(rig.root_transform, "")
    for _, renderer in rig._skin_renderers():
        mesh = hm.read_mesh(rig.index.get(renderer.m_Mesh, "Mesh"))
        for bone, bind in zip(renderer.m_Bones, mesh.m_BindPose):
            path = paths.get(bone.m_PathID)
            if path is not None and path not in out:
                m = np.array([[getattr(bind, f"e{i}{j}") for j in range(4)] for i in range(4)])
                out[path] = hm.REFLECT_Z @ np.linalg.inv(m) @ hm.REFLECT_Z
    return out


def kind(name):
    """"Bone_L_Cloak01" -> "cloak", "Bip001 Xtra05Opp" -> "xtra", "Bone052" -> ""."""
    words = re.findall(r"[a-z]+", re.sub(r"bip001|bone|opp", " ", name.lower()))
    return next((w for w in words if len(w) > 2 and w not in ("left", "right")), "")


def is_body(name):
    return name.startswith("Bip001") and "Xtra" not in name


class ShowRig:
    """Looks like a HeroRig to the builders: the clips and tables are the battle rig's, the body is the Show model's."""
    SAME, NEAR = .12, .35                     # how far apart (units) two bones may stand to count as the same, or as neighbours
    MOVED = .1                                # a bone this much nearer or further from its parent than in the mesh

    def __init__(self, battle, show):
        self.battle, self.show = battle, show
        self.prefab, self.bundle = show.prefab, show.bundle
        self.paths = show.paths
        for name in ("hero_id", "skin_id", "actor_member", "info", "actions", "clips", "clip_sources", "alias", "animation_kind"):
            setattr(self, name, getattr(battle, name))
        self.skeleton_source = battle.prefab
        last = lambda path: path.rsplit("/", 1)[-1]
        by_name = {}
        for path in battle.paths:
            by_name.setdefault(last(path), path)
        ours, theirs = bind_places(battle), bind_places(show)
        self.ornaments, self.resting = set(), {}
        self.follow, self.hidden, self.bound = {}, set(), theirs     # path -> (battle path, 4x4 difference)
        for path in show.paths:
            name = last(path)
            if is_body(name):
                if name in by_name:
                    self.follow[path] = by_name[name], np.eye(4)
                continue
            if path not in theirs:
                if name in by_name and by_name[name] not in ours:    # a mount nothing is skinned to
                    self.follow[path] = by_name[name], np.eye(4)
                continue
            place, what, parent = theirs[path], kind(name), path.rpartition("/")[0]
            if what != "weapon" and parent in theirs:    # ornaments of the head, or what the prefab moves or hides
                bound = np.linalg.inv(theirs[parent]) @ place
                at, size = self._resting(path)
                if np.linalg.norm(bound[:3, 3] - at) > self.MOVED or size < .5 or not what and last(parent) == "Bip001 Head":
                    self.ornaments.add(path)
                    continue
            away = lambda q: float(np.linalg.norm(ours[q][:3, 3] - place[:3, 3]))
            twin = by_name.get(name)
            if twin not in ours or away(twin) > self.SAME:
                near = [q for q in ours if not is_body(last(q)) and (what in ("", kind(last(q))))
                        and away(q) <= (self.SAME if what == "weapon" else self.NEAR)]
                twin = min(near, key=away) if near else None
            if twin is not None:
                self.follow[path] = twin, np.linalg.inv(ours[twin]) @ place
            elif what == "weapon":
                self.hidden.add(path)
        if sum(is_body(last(p)) for p in self.follow) < 10:
            raise ValueError(f"{show.prefab}: too few bones in common with {battle.prefab}")
        self.meshes = []

    def _resting(self, path):
        """Where the prefab puts a transform under its parent, in glTF space, and its scale (0: hidden)."""
        if not self.resting:
            def walk(transform, above):
                for child in transform.m_Children:
                    child = child.read()
                    name, at = child.m_GameObject.read().m_Name, child.m_LocalPosition
                    here = f"{above}/{name}" if above else name
                    self.resting[here] = hm.unity_to_gltf_translation([at.x, at.y, at.z]), child.m_LocalScale.x
                    walk(child, here)
            walk(self.show.root_transform, "")
        return self.resting[path]

    def add_to_scene(self, scene, parent):
        from aov.scene.montage_scene import Scene
        blank = Scene()                                  # the battle skeleton itself is only needed for its rest pose
        self.battle.add_to_scene(blank, blank.node("battle", children=[]))
        root = self.show.add_to_scene(scene, parent)
        self.nodes, self.rest, self.meshes = self.show.nodes, self.show.rest, self.show.meshes
        return root

    def pose_tracks(self, segments, times):
        self.battle_poses = poses = self.battle.pose_tracks(segments, times)
        count = len(times)
        same = lambda matrix: np.broadcast_to(matrix, (count, 4, 4))
        placed, world, out = {"": same(np.eye(4))}, {"": same(np.eye(4))}, {}

        def battle_place(path):
            if path not in placed:
                placed[path] = battle_place(path.rpartition("/")[0]) @ matrices(poses.get(path, {}), self.battle.rest[path], count)
            return placed[path]
        for path in self.paths:                          # parents come first
            above, parent = world[path.rpartition("/")[0]], path.rpartition("/")[0]
            if path in self.follow:
                twin, change = self.follow[path]
                world[path] = battle_place(twin) @ change
            elif path in self.bound and parent in self.bound and path not in self.ornaments:
                world[path] = above @ np.linalg.inv(self.bound[parent]) @ self.bound[path]
            else:
                world[path] = above @ matrices({}, self.rest[path], count)
                if path not in self.hidden:
                    continue
            out[path] = parts(np.linalg.inv(above) @ world[path])
            if path in self.hidden:
                out[path]["scale"] = np.full((count, 3), 1e-4)
        return out


def hero_rig(store, hero, skin, dictionary, detail="show"):
    """The hero's rig at the wanted detail, or the best below it that this install has."""
    if detail not in DETAILS:
        raise ValueError(f"unknown detail {detail!r}, choose from {', '.join(DETAILS)}")
    battle = hm.HeroRig(store, hero, skin, dictionary, lod=1 if detail == "show" else int(detail))
    found = find_show(store, hero, skin) if detail == "show" else None
    if found is None:
        return battle
    from aov.scene.unit_rigs import PrefabRig
    try:
        return ShowRig(battle, PrefabRig(store, found[0], found[1], path_id=found[2], idle=False))
    except (ValueError, KeyError, np.linalg.LinAlgError) as exc:
        print(f"{found[1]}: {exc}; using {battle.prefab}")
        return battle

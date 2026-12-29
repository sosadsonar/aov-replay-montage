"""The hero-screen model playing the battle's animation.

The game shows two families of models: LOD1..LOD3 in a match, "Show" on the hero screen, the finest there is. The Show
model has no battle clips but the same body bones, so those turn with the battle skeleton. They keep their own length: the
two bodies are not built alike, and an ankle put where the other body has it is bent and squashed. Hair, cloth and weapons
carry other names and numbers there: each follows the battle bone of its kind that stood nearest when the meshes were
bound, keeping the difference of that moment as seen from the body bone it hangs on (the two were bound in different poses).
Arms and legs may be skinned to twist bones the battle skeleton does not have. They share the roll between two joints evenly
(measured on the 15 models that have them), and are worked out from it. What else the battle model has no counterpart for
stays with its parent; spare weapons that only the hero screen uses are hidden.
"""
import os
import re

import numpy as np

from aov.scene import hero_model as hm
from aov.scene.clip_rows import UNFIT
from aov.scene.evolved import table

DETAILS = ("show", "1", "2", "3")
EVERY = bool(os.environ.get("AOV_EVERY_SHOW"))                 # also the models that were judged unfit: to judge them again


def find_show(store, hero, skin, battle=None):
    """(bundle, prefab name, path id) of the Show model on this install, or None. battle: the name of the battle model it must go with."""
    prefix = battle.split("_")[0] + "_" if battle else f"{hero}{skin + 1}_"
    title = re.escape(battle.rsplit("_", 1)[0]) if battle and (hero, skin) in table() else prefix + r"\w+"      # each level has its own
    for folder, start in (("skin", prefix), ("hero", f"{hero}_")):
        for low in (False, True):
            for rel in store.find_resources(f"assetbundle/show/{folder}", lambda n: n.startswith(start) and "_raw" not in n
                                            and n.endswith(".assetbundle") and ("_low" in n) == low):
                for obj in store.bundle(rel)[0].objects:
                    if obj.type.name == "GameObject" and re.fullmatch(title + r"_Show[13]", obj.peek_name() or ""):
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


def above(path):
    """A path and everything it hangs on, from the nearest."""
    while path:
        yield path
        path = path.rpartition("/")[0]


def kind(name):
    """"Bone_L_Cloak01" -> "cloak", "Bip001 Xtra05Opp" -> "xtra", "Bone052" -> ""."""
    words = re.findall(r"[a-z]+", re.sub(r"bip001|bone|opp", " ", name.lower()))
    return next((w for w in words if len(w) > 2 and w not in ("left", "right")), "")


TWIST = re.compile(r"(Bip0\d\d) ?([LR]) ?(UpArm|Fore|Thigh|Calf)Twist(\d*)$")
LIMB = {"UpArm": ("UpperArm", None, 0), "Thigh": ("Thigh", None, 0),       # its own bone; the joint at its end; how that is turned at ease, left (right: the
        "Fore": ("Forearm", "Hand", 90), "Calf": ("Calf", "Foot", 0)}      # other way), in degrees about its length
PROP = re.compile(r"Bip0\d\d Prop\d*$")


def arc(x, start=(1., 0., 0.)):
    """(n, 3, 3) shortest turns that carry one unit vector to these (n, 3)."""
    start = np.asarray(start, float)
    v, c = np.cross(np.broadcast_to(start, x.shape), x), x @ start
    no = np.zeros(len(x))
    k = np.stack([np.stack([no, -v[:, 2], v[:, 1]], 1), np.stack([v[:, 2], no, -v[:, 0]], 1), np.stack([-v[:, 1], v[:, 0], no], 1)], axis=1)
    return np.eye(3) + k + k @ k / np.maximum(1 + c, 1e-6)[:, None, None]


def squared(turn):
    """The turn by quarters that is nearest to this one: two modellers gave the same thing other axes."""
    out, left = np.zeros((3, 3)), np.abs(turn).copy()
    for _ in range(3):
        i, j = np.unravel_index(left.argmax(), (3, 3))
        out[i, j] = np.sign(turn[i, j])
        left[i], left[:, j] = -1, -1
    return out


def about_x(angle):
    """(n, 3, 3) turns about the length of a bone."""
    c, s, one, no = np.cos(angle), np.sin(angle), np.ones_like(angle), np.zeros_like(angle)
    return np.stack([np.stack([one, no, no], 1), np.stack([no, c, -s], 1), np.stack([no, s, c], 1)], axis=1)


def turns(m):
    """Matrices without their scale and place."""
    return m[:, :3, :3] / np.maximum(np.linalg.norm(m[:, :3, :3], axis=1), 1e-9)[:, None, :]


def roll(above, below):
    """(n,) angles by which a bone is turned about its own length against the one above, once it has been bent the shortest way."""
    turn = turns(above).transpose(0, 2, 1) @ turns(below)
    left = arc(turn[:, :, 0]).transpose(0, 2, 1) @ turn
    return np.arctan2(left[:, 2, 1], left[:, 1, 1])


def steady(angle):
    """Angles next to 0 at first and without a jump of a whole turn later."""
    return np.unwrap((angle + np.pi) % (2 * np.pi) - np.pi) if len(angle) else angle


def fingers(names):
    return {m[1] for m in (re.search(r"Finger(\d)", n) for n in names) if m}


def is_body(name):
    return re.match(r"Bip0\d\d", name) is not None and "Xtra" not in name


class ShowRig:
    """Looks like a HeroRig to the builders: the clips and tables are the battle rig's, the body is the Show model's."""
    SAME, NEAR = .12, .35                     # how far apart (units) two bones may stand to count as the same, or as neighbours
    stand_in = None
    TORN = .25                                # units a bone may come away from its parent, beyond what the mesh was made for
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
        self.body, self.twists, self.hangs = {}, {}, {}              # name -> path; path -> (name of its skeleton, side, limb, number); path -> body bone
        whole = fingers(battle.paths) == fingers(show.paths)         # one "finger" of a plain hand moves all four: it is not the thumb of a fine one
        for path in show.paths:
            name, twist = last(path), TWIST.match(last(path))
            if is_body(name) and name in by_name and (whole or "Finger" not in name):
                self.follow[path] = by_name[name], np.eye(4)
                self.body.setdefault(name, path)
            elif twist:
                self.twists[path] = *twist.groups()[:3], int(twist[4] or 0)
        shared = [n for n in self.body if by_name[n] in ours and self.body[n] in theirs]
        away = lambda q, n: float(np.linalg.norm(ours[q][:3, 3] - ours[by_name[n]][:3, 3]))

        def holder(q):
            """The body bone that says where a battle bone is on the other body: what it hangs on; for a weapon that hangs on the actor, the nearest hand."""
            hung = next((n for n in map(last, above(q)) if n in shared), None)
            hands = [n for n in shared if n.endswith(" Hand") and "Bip001" in n] if kind(last(q)) == "weapon" or PROP.match(last(q)) else []
            return hung or (min(hands, key=lambda n: away(q, n)) if hands else next((n for n in shared if n == "Bip001 Pelvis"), None))
        held = {q: holder(q) for q in ours}

        def stood(q, path):
            """Where the bone would have stood at bind time had its body been in the pose of the battle model."""
            return theirs[path] if held[q] is None else ours[by_name[held[q]]] @ np.linalg.inv(theirs[self.body[held[q]]]) @ theirs[path]
        for path in show.paths:
            name = last(path)
            prop = bool(PROP.match(name)) and path not in self.follow
            if is_body(name) and not prop:
                continue
            if path not in theirs:
                if name in by_name and by_name[name] not in ours:    # a mount nothing is skinned to
                    self.follow[path] = by_name[name], np.eye(4)
                continue
            what, parent = "weapon" if prop else kind(name), path.rpartition("/")[0]
            if what != "weapon" and parent in theirs:    # ornaments of the head, or what the prefab moves or hides
                bound = np.linalg.inv(theirs[parent]) @ theirs[path]
                at, size = self._resting(path)
                if np.linalg.norm(bound[:3, 3] - at) > self.MOVED or size < .5 or not what and last(parent) == "Bip001 Head":
                    self.ornaments.add(path)
                    continue
            apart = lambda q: float(np.linalg.norm(ours[q][:3, 3] - stood(q, path)[:3, 3]))
            twin = by_name.get(name)
            if twin not in ours or apart(twin) > self.SAME:
                near = [q for q in ours if not is_body(last(q)) and (what in ("", kind(last(q)))) and len({hm.skeleton(q), hm.skeleton(path)} - {""}) < 2
                        and apart(q) <= (self.SAME if what == "weapon" and not prop else self.NEAR)]
                twin = min(near, key=apart) if near else None
            if twin is not None:
                change = np.linalg.inv(ours[twin]) @ stood(twin, path)
                if prop:                                 # the shaft of the same weapon, which the hands hold a little differently
                    change[:3, :3] = squared(change[:3, :3])
                self.follow[path], self.hangs[path] = (twin, change), held[twin]
            elif what == "weapon":
                self.hidden.add(path)
        if sum(is_body(last(p)) for p in self.follow) < 10:
            raise ValueError(f"{show.prefab}: too few bones in common with {battle.prefab}")
        self.meshes, self.turned = [], np.eye(4)

    def _reach(self, path):
        """The bone's own way from its parent, in the parent's space: as the mesh was bound, or else as the prefab has it."""
        parent = path.rpartition("/")[0]
        return (np.linalg.inv(self.bound[parent]) @ self.bound[path])[:3, 3] if path in self.bound and parent in self.bound else self._resting(path)[0]

    def _meant(self, path):
        """The bone's turn against its parent as it was bound, or else in the prefab."""
        parent = path.rpartition("/")[0]
        held = np.linalg.inv(self.bound[parent]) @ self.bound[path] if path in self.bound and parent in self.bound else matrices({}, self.rest[path], 1)[0]
        return turns(held[None])[0]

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
        still = lambda rig: matrices({}, rig.rest[""], 1)[0, :3, :3]
        self.turned[:3, :3] = np.linalg.inv(still(self.show)) @ still(self.battle)         # a prefab may stand a quarter turn beside the other, or be larger
        self._mend()
        return root

    def dress(self, scene, segments, times, poses, events=None):
        return poses                                     # its meshes have other names than those the battle clips switch

    def _mend(self):
        """Ornaments that would be torn from their parent, for the battle bone they follow belongs to something else, stay with the parent."""
        clips = [name for name in ("Idle", "Run") if name in self.clips]
        while clips:
            torn = set()
            for clip in clips:
                times = np.linspace(0, self.clips[clip].duration, 6)
                world = self._places([{"clip": clip, "start": 0., "end": times[-1] + 1, "fade": 0., "source": clip}], times)[0]
                for path, (twin, _) in self.follow.items():
                    parent = path.rpartition("/")[0]
                    if path in self.bound and parent in self.bound and not is_body(path.rsplit("/", 1)[-1]) and kind(path.rsplit("/", 1)[-1]) != "weapon":
                        meant = np.linalg.norm(self.bound[path][:3, 3] - self.bound[parent][:3, 3])
                        if np.abs(np.linalg.norm(world[path][:, :3, 3] - world[parent][:, :3, 3], axis=1) - meant).max() > self.TORN:
                            torn.add(path)
            first = {path for path in torn if not any(path.startswith(f"{other}/") for other in torn)}
            if not first:
                return
            for path in first:                           # the bones below it may be right once it is
                del self.follow[path]

    def pose_tracks(self, segments, times):
        _, out, self.battle_poses = self._places(segments, times)
        return out

    def _places(self, segments, times):
        """({path: matrices in the actor's space}, {path: TRS tracks}, the battle skeleton's tracks)"""
        poses = self.battle.pose_tracks(segments, times)
        count, last = len(times), lambda path: path.rsplit("/", 1)[-1]
        same = lambda matrix: np.broadcast_to(matrix, (count, 4, 4))
        placed, own, world, out = {"": same(self.turned)}, {}, {"": same(np.eye(4))}, {}

        def battle_place(path):
            if path not in placed:
                own[path] = matrices(poses.get(path, {}), self.battle.rest[path], count)
                placed[path] = battle_place(path.rpartition("/")[0]) @ own[path]
            return placed[path]

        def body(path):
            """The battle bone's turn at the end of the own parent; what the clip moves the bone off its joint is kept."""
            twin, parent = self.follow[path][0], path.rpartition("/")[0]
            place = battle_place(twin)
            if last(parent) not in self.body or last(twin.rpartition("/")[0]) != last(parent) or re.search(r"Pelvis$|Prop\d*$|^Bip0\d\d$", last(path)):
                return place
            moved = own[twin][:, :3, 3] - np.asarray(self.battle.rest[twin]["translation"], float)
            place, above = place.copy(), place_of(parent)
            place[:, :3, 3] = above[:, :3, 3] + np.einsum("nij,nj->ni", above[:, :3, :3], self._reach(path) + moved)
            return place

        def twisted(path):
            """A twist bone, or None when its limb is not there."""
            who, side, limb, _ = self.twists[path]
            own_bone, end, ease = LIMB[limb]
            line = [p for p, t in sorted(self.twists.items(), key=lambda row: row[1][3]) if t[:3] == (who, side, limb)]
            k, parent, top = line.index(path), path.rpartition("/")[0], line[0].rpartition("/")[0]
            if any(f"{who} {side} {n}" not in self.body for n in (own_bone, end or own_bone)) or last(top) not in self.body:
                return None
            bone = place_of(self.body[f"{who} {side} {own_bone}"])
            if end:                                      # hand and forearm share it: 1/3, 2/3 with two bones, 1/2 with one
                share = steady(roll(bone, place_of(self.body[f"{who} {side} {end}"])) - np.radians(ease if side == "L" else -ease))
                turn = turns(bone) @ about_x(share * (k + 1) / (len(line) + 1))
            else:                                        # the first is bent with the limb but not rolled, the next has half of the roll
                ground, meant = turns(place_of(top)), self._meant(line[0])
                bent = ground @ arc((ground.transpose(0, 2, 1) @ turns(bone))[:, :, 0], meant[:, 0]) @ meant
                left = bent.transpose(0, 2, 1) @ turns(bone)
                turn = bent @ about_x(steady(np.arctan2(left[:, 2, 1], left[:, 1, 1])) * k / len(line))
            place = same(np.eye(4)).copy()
            place[:, :3, :3] = turn * np.linalg.norm(bone[:, :3, :3], axis=1)[:, None, :]
            before = place_of(parent) if parent in self.twists else None
            place[:, :3, 3] = bone[:, :3, 3] if before is None else before[:, :3, 3] + np.einsum("nij,j->ni", before[:, :3, :3], self._reach(path))
            return place

        def place_of(path):
            if path not in world:
                parent = path.rpartition("/")[0]
                above, place = place_of(parent), twisted(path) if path in self.twists else None
                if place is not None:
                    world[path] = place
                elif self.body.get(last(path)) == path:
                    world[path] = body(path)
                elif path in self.follow:
                    twin, change = self.follow[path]
                    world[path] = battle_place(twin) @ change
                    if held := self.hangs.get(path):     # this body's hand is not quite where the other's is
                        world[path] = place_of(self.body[held]) @ np.linalg.inv(battle_place(self.follow[self.body[held]][0])) @ world[path]
                elif path in self.bound and parent in self.bound and path not in self.ornaments:
                    world[path] = above @ np.linalg.inv(self.bound[parent]) @ self.bound[path]
                else:
                    world[path] = above @ matrices({}, self.rest[path], count)
                    if path not in self.hidden:
                        return world[path]
                out[path] = parts(np.linalg.inv(above) @ world[path])
                if path in self.hidden:
                    out[path]["scale"] = np.full((count, 3), 1e-4)
            return world[path]
        for path in self.paths:
            place_of(path)
        return world, out, poses


def hero_rig(store, hero, skin, dictionary, detail="show", level=(0, ()), wear=None):
    """The hero's rig at the wanted detail, or the best below it that this install has."""
    if detail not in DETAILS:
        raise ValueError(f"unknown detail {detail!r}, choose from {', '.join(DETAILS)}")
    battle = hm.load(store, hero, skin, dictionary, lod=1 if detail == "show" else int(detail), level=level, wear=wear)
    fit = detail == "show" and not battle.stand_in and (EVERY or not battle.prefab.startswith(UNFIT))
    found = find_show(store, hero, skin, battle.prefab) if fit else None
    if found is None:
        return battle
    from aov.scene.unit_rigs import PrefabRig
    try:
        return ShowRig(battle, PrefabRig(store, found[0], found[1], path_id=found[2], idle=False))
    except (ValueError, KeyError, np.linalg.LinAlgError) as exc:
        print(f"{found[1]}: {exc}; using {battle.prefab}")
        return battle

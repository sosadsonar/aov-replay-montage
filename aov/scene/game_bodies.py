"""Bodies moved by the game's own animation events (aov.native.clips): clips, hidden parts and changes of model.

    parts, channels, model = add_body(scene, rig, facing_node, ...)     bone tracks, extra glTF channels, what was built
    model.bones(name)                                                   matrices of a named bone, for effects to hang on
"""
import numpy as np

from aov.native import clips as game_clips
from aov.native.track import MOVED, OUT_OF_CONTROL, degrees
from aov.replay.replay_motion import TICK
from aov.scene.effect_runtime import quaternion_matrix
from aov.scene.unity_anim import unity_to_gltf_rotation, unity_to_gltf_translation

NOTHING = [1e-4] * 3                      # scale of what is not shown (Blender's importer divides by it)


class Series:
    """What one actor does per match frame."""

    def __init__(self, track, object_id, raw, facing, behaviour, dead, first_tick=0):
        self.track, self.rows = track, track.body_rows(object_id)
        step = np.r_[np.zeros((1, 2)), np.diff(raw, axis=0)]
        self.moving = (np.abs(step).max(axis=1) >= MOVED) & (behaviour != OUT_OF_CONTROL)
        self.pace = game_clips.pace(np.asarray(raw) / 1000)
        self.facing, self.heading = facing, degrees(step[:, 0], step[:, 1])
        self.dead, self.first_tick = dead, first_tick

    def segments(self, rig, window, base_speed):
        return game_clips.segments(self.rows, self.track.statics, rig.clips, self.moving, self.pace, self.facing, self.heading,
                                   window, base_speed=base_speed, run_factor=float(rig.info.get("runAnimationBaseSpeed") or 1),
                                   info=rig.info, first_tick=self.first_tick, alias=rig.alias, dead=self.dead)


class Model:
    """The rigs one actor wears during the window and their poses."""

    def __init__(self, times):
        self.times, self.parts = times, []               # (rig, poses, mask of the frames it is worn)

    def bones(self, name):
        out = None
        for rig, poses, worn in self.parts:
            if hasattr(rig, "battle"):                   # effects were made for the battle skeleton, whatever is worn over it
                rig, poses = rig.battle, rig.battle_poses
            found = bone_matrices(rig, poses, name, len(self.times))
            if found is not None:
                out = found if out is None else np.where(worn[:, None, None], found, out)
        return out


def bone_matrices(rig, poses, name, count):
    """[n, 4, 4] of the first transform called name relative to the actor, in Unity space."""
    paths = [p for p in rig.nodes if p.rsplit("/", 1)[-1] == name] or \
            [p for p in rig.nodes if p.rsplit("/", 1)[-1].lower() == name.lower()]
    if not paths:
        return None
    out = np.tile(np.eye(4), (count, 1, 1))
    chain, path = [], min(paths, key=lambda p: p.count("/"))
    while path:
        chain.append(path)
        path = path.rpartition("/")[0]
    for path in ["", *reversed(chain)]:
        rest = rig.rest[path]
        track = poses.get(path, {})
        t, q, s = (np.broadcast_to(track.get(k, rest[k]), (count, len(rest[k]))) for k in ("translation", "rotation", "scale"))
        local = np.tile(np.eye(4), (count, 1, 1))
        local[:, :3, :3] = quaternion_matrix(unity_to_gltf_rotation(q)) * s[:, None, :]       # the reflection undoes itself
        local[:, :3, 3] = unity_to_gltf_translation(t)
        out = out @ local
    return out


def add_body(scene, rig, facing_node, series, times, start, base_speed, other_rig=None):
    """Pose a rig that add_to_scene has built, and any other model the actor turns into.

    other_rig(resource path) -> a rig not yet in the scene, or None. Returns (bone tracks, channels, Model, report).
    """
    window = (start, start + times[-1] + 1e-6)
    ticks = np.clip(np.floor((times + start) / TICK + 1e-6).astype(int) - series.first_tick, 0, len(series.moving) - 1)
    count = len(series.moving) + series.first_tick
    model, bones, channels, report = Model(times), [], [], {"models": [], "clips": set()}
    gone = game_clips.model_hidden(series.rows, series.track.statics, count)[series.first_tick:][ticks]
    for resource in dict.fromkeys(r for _, _, r in game_clips.bodies(series.rows, series.track.statics, count)):
        worn = np.zeros(count, bool)
        for a, b, name in game_clips.bodies(series.rows, series.track.statics, count):
            if name == resource:
                worn[a:b] = True
        worn = worn[series.first_tick:][ticks]
        if not worn.any():
            continue
        shown = rig
        if resource is not None:
            shown = other_rig(resource) if other_rig else None
            if shown is None:                            # no such model here: keep the hero's own
                model.parts.append((rig, model.parts[0][1] if model.parts else {}, worn))
                report["models"].append(f"{resource}: missing")
                continue
            shown.add_to_scene(scene, facing_node)
        segments = series.segments(shown, window, base_speed)
        said = {path: state[series.first_tick:][ticks] for path, state in game_clips.node_states(series.rows, series.track.statics, shown.paths, count).items()}
        poses = shown.dress(scene, segments, times, shown.pose_tracks(segments, times), said)
        for path, state in said.items():                 # a bone takes with it what hangs on it
            mask = state < 0
            if mask.any() and path in shown.nodes:
                track = poses.setdefault(path, {k: np.tile(v, (len(times), 1)) for k, v in shown.rest[path].items()})
                track["scale"] = np.where(mask[:, None], NOTHING[0], track["scale"])
                if mask.all():
                    scene.data["nodes"][shown.nodes[path]]["scale"] = NOTHING
        model.parts.append((shown, poses, worn))
        report["models"].append(shown.prefab)
        report["clips"] |= {s["clip"] for s in segments}
        bones += [(shown.nodes[path], values) for path, values in poses.items()]
        visible, root = worn & ~gone, shown.nodes[""]
        if not visible.all():
            full = scene.data["nodes"][root]["scale"]
            if not visible.any():
                scene.data["nodes"][root]["scale"] = NOTHING
            else:
                channels.append((root, "scale", [full if v else NOTHING for v in visible], "STEP"))
    if not any(part[0] is rig for part in model.parts):
        scene.data["nodes"][rig.nodes[""]]["scale"] = NOTHING
    report["clips"] = sorted(report["clips"])
    return bones, channels, model, report

"""Render a montage GLB with the game's effects to numbered pictures, at any playing speed and from any camera.

blender --background --factory-startup --python-exit-code 1 --python render_clip.py -- clip.glb plan.json out_dir
        [--only 0,40,80] [--part 0/2] [--blend scene.blend]

clip.vfx beside the GLB holds the effects (build_montage writes both). plan.json:
    {"size": [1920, 1080], "fps": 30, "samples": 16, "bloom": 0.3,
     "speed":  [[match seconds, speed], ...]            speed of the match against the video, eased between the rows
     "span":   [from, to]                               match seconds
     "camera": [{"at": match seconds, "on": ["Murad", ...], "yaw": 0, "pitch": 55, "distance": 20, "fov": 30,
                 "lift": 1, "cut": false}, ...]}        eased from row to row; "cut" jumps
A row may add "fstop" (0.2 blurs much, 1 little) and "focus" (a distance; without it the point looked at is sharp). Blur
needs "samples" of 64 or more. A row with "eyes": "Murad" looks out of that hero's head: at the heroes in "on" if there are
any, else straight ahead ("fov" 75 without one). The view changes to and from such a row at once.
Match seconds count from the start of the GLB's window unless "clock": "match" is given. times.json in out_dir says
which moment every picture shows, for laying the sound.
"""
import json
import math
from pathlib import Path
import sys

import bpy
from mathutils import Matrix, Vector
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import effect_player
from blender_director_addon import set_clean_render
from open_follow_shot import clip_info

HEAD = "Bip001 Head"                      # every hero's skeleton has it
EYES = .45, .12                           # the eyes are this far in front of that bone and above it
EYES_FOV = 75
NO_BLUR = 16                              # f-stop of rows without one
SMOOTH = .35                              # seconds the camera averages a hero's place over


def ease(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def moments(span, speeds, fps):
    """The match time of every picture."""
    clock, out = span[0], []
    rows = speeds or [[span[0], 1.0]]
    while clock < span[1]:
        out.append(clock)
        k = sum(1 for row in rows if row[0] <= clock) - 1
        speed = rows[max(k, 0)][1]
        if 0 <= k < len(rows) - 1:
            speed += (rows[k + 1][1] - speed) * ease((clock - rows[k][0]) / max(rows[k + 1][0] - rows[k][0], 1e-6))
        clock += max(speed, .01) / fps
    return out


class Director:
    def __init__(self, scene, rows, fps):
        self.scene, self.rows, self.roots = scene, rows, {}
        data = bpy.data.cameras.new("Clip camera")
        self.camera = bpy.data.objects.new("Clip camera", data)
        data.clip_start, data.clip_end = .2, 400
        scene.collection.objects.link(self.camera)
        scene.camera = self.camera
        self.bodies = {name: Body(scene, name) for name in {row["eyes"] for row in rows if row.get("eyes")}}
        for name in {n for row in rows for n in row.get("on", ())}:
            thing = next((o for o in scene.objects if o.name.startswith(f"{name} tracking root")), None)
            if thing is None:
                raise SystemExit(f"nobody called {name} in the GLB")
            slot = thing.animation_data and thing.animation_data.action
            curves = [c for c in bone_curves(thing) if c.data_path == "location"] if slot else []
            self.roots[name] = [next((c for c in curves if c.array_index == k), None) for k in range(3)], thing
        self.fps = fps

    def place(self, name, time):
        curves, thing = self.roots[name]
        spots = [Vector([c.evaluate(t * self.fps) if c else thing.location[k] for k, c in enumerate(curves)])
                 for t in np.linspace(time - SMOOTH, time + SMOOTH, 9)]
        spot = sum(spots, Vector()) / len(spots)
        return thing.parent.matrix_world @ spot if thing.parent else spot

    def spot(self, row, time):
        return sum((self.place(n, time) for n in row["on"]), Vector()) / len(row["on"])

    def aim(self, time):
        """Eyes read the pose of the scene's current frame: set it first."""
        k = max(0, sum(1 for row in self.rows if row["at"] <= time) - 1)
        row, after = self.rows[k], self.rows[min(k + 1, len(self.rows) - 1)]
        w = 0 if after is row or after.get("cut") or row.get("eyes") != after.get("eyes") else ease((time - row["at"]) / max(after["at"] - row["at"], 1e-6))
        mix = lambda key, default: row.get(key, default) + (after.get(key, default) - row.get(key, default)) * w
        if row.get("eyes"):
            aims = [r.get("on") and self.spot(r, time) + Vector((0, 0, 1.2)) for r in (row, after if w else row)]
            place, ahead = self.bodies[row["eyes"]].look(aims[0].lerp(aims[1], w) if all(aims) else aims[0] or None)
            self.set(place, ahead, mix("fov", EYES_FOV), (row, after), w, mix)
            return
        target = self.spot(row, time).lerp(self.spot(after, time) if w else Vector(), w) + Vector((mix("side", 0), mix("ahead", 0), mix("lift", 1.0)))
        yaw, pitch = math.radians(mix("yaw", 0)), math.radians(mix("pitch", 55))
        away = Vector((math.sin(yaw) * math.cos(pitch), -math.cos(yaw) * math.cos(pitch), math.sin(pitch)))
        place = target + away * mix("distance", 20)
        self.set(place, -away, mix("fov", 30), (row, after), w, mix)

    def set(self, place, ahead, fov, rows, w, mix):
        """Puts the camera there, looking that way; its lens follows the rows."""
        row, after = rows
        self.camera.matrix_world = Matrix.Translation(place) @ ahead.to_track_quat("-Z", "Y").to_matrix().to_4x4()
        self.camera.data.angle = math.radians(fov)
        lens = self.camera.data.dof
        lens.use_dof = any("fstop" in r for r in self.rows)
        if lens.use_dof:
            sharp = lambda r: r.get("focus", r.get("distance", 20))
            lens.focus_distance = sharp(row) + (sharp(after) - sharp(row)) * w
            lens.aperture_fstop = mix("fstop", NO_BLUR)


class Body:
    """A hero's head: where it is and which way the body faces."""

    def __init__(self, scene, name):
        self.facing = next((o for o in scene.objects if o.name.startswith(f"{name} facing")), None)
        self.rigs = [o for o in self.facing.children_recursive if o.type == "ARMATURE" and HEAD in o.pose.bones] if self.facing else []
        if not self.rigs:
            raise SystemExit(f"nobody called {name} with a head in the GLB")

    def rig(self):
        """The body shown now: heroes that change shape have several, the others are scaled to nothing."""
        return max(self.rigs, key=lambda o: (o.matrix_world @ o.pose.bones[HEAD].matrix).to_scale().length)

    def look(self, target=None):
        rig = self.rig()
        ahead = self.facing.matrix_world.to_3x3().normalized() @ Vector((0, -1, 0))
        head = (rig.matrix_world @ rig.pose.bones[HEAD].matrix).translation + Vector((0, 0, EYES[1]))
        if target is not None:                           # somebody almost at the same spot says nothing about the direction
            away = target - head
            ahead = ahead.lerp(away.normalized(), min(max(away.length - .7, 0), 1)).normalized()
        return head + ahead * EYES[0], ahead             # in front of the face on the side it looks to, clear of hair and collar


def eye_cameras(scene):
    """A camera in the head of every hero, "<hero> eyes", that needs no keyframes."""
    for facing in [o for o in scene.objects if o.name.endswith(" facing")]:
        name = facing.name[:-len(" facing")]
        if name.startswith(("Minion ", "Monster ")):
            continue
        try:
            rig = Body(scene, name).rig()
        except SystemExit:                               # a body without that bone
            continue
        head = bpy.data.objects.new(f"{name} head", None)
        head.empty_display_size = .1
        head.parent = facing
        pin = head.constraints.new("COPY_LOCATION")
        pin.target, pin.subtarget = rig, HEAD
        data = bpy.data.cameras.new(f"{name} eyes")
        camera = bpy.data.objects.new(f"{name} eyes", data)
        camera.parent = head
        camera.location = 0, -EYES[0], EYES[1]
        camera.rotation_euler = math.pi / 2, 0, 0
        data.angle, data.clip_start, data.clip_end, data.display_size = math.radians(EYES_FOV), .2, 400, .3
        for thing in (head, camera):
            scene.collection.objects.link(thing)


def bone_curves(thing):
    data = thing.animation_data
    for layer in data.action.layers:
        for strip in layer.strips:
            bag = strip.channelbag(data.action_slot)
            if bag:
                yield from bag.fcurves


def setup(scene, plan):
    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = plan.get("samples", 16)
    scene.render.resolution_x, scene.render.resolution_y = plan.get("size", [1920, 1080])
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.compression = 30
    scene.render.use_motion_blur = False
    effect_player.use_game_colours(scene)
    effect_player.prepare_pictures(scene)


def main(argv):
    args = argv[argv.index("--") + 1:]
    options, rest = {}, []
    while args:
        word = args.pop(0)
        if word.startswith("--"):
            options[word[2:]] = args.pop(0)
        else:
            rest.append(word)
    glb, plan, out = Path(rest[0]), json.loads(Path(rest[1]).read_text()), Path(rest[2])
    out.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    info = clip_info(glb)
    fps = info.get("fps", 30)
    scene.render.fps = round(fps)
    scene.render.fps_base = scene.render.fps / fps
    bpy.ops.import_scene.gltf(filepath=str(glb))
    set_clean_render(scene, True)
    shift = info.get("window_start", 0) if plan.get("clock") == "match" else 0
    for row in plan["camera"]:
        row["at"] -= shift
    span = [t - shift for t in plan["span"]]
    times = moments(span, [[t - shift, s] for t, s in plan.get("speed", [])], plan.get("fps", 30))
    (out / "times.json").write_text(json.dumps({"fps": plan.get("fps", 30), "times": times, "window_start": info.get("window_start", 0)}))
    setup(scene, plan)
    director = Director(scene, plan["camera"], fps)
    folder = glb.with_suffix(".vfx")
    show = effect_player.EffectShow(scene, folder) if folder.exists() and not plan.get("no_effects") else None
    wanted = [int(k) for k in options["only"].split(",") if int(k) < len(times)] if "only" in options else range(len(times))
    if "part" in options:
        k, count = map(int, options["part"].split("/"))
        wanted = [n for n in wanted if n % count == k]
    for number in wanted:
        path = out / f"{number:05d}.png"
        if path.exists() and "only" not in options:
            continue
        time = times[number]
        whole = math.floor(time * fps)
        scene.frame_set(whole, subframe=time * fps - whole)
        director.aim(time)
        bpy.context.view_layer.update()
        draws = show.update(scene, time) if show else 0
        scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        print(f"PICTURE {number + 1}/{len(times)} at {time:.3f} s, {draws} effect draws", flush=True)
    if show:
        print("EFFECTS", json.dumps({"failed": show.failed, "unknown": sorted(show.player.unknown)}))
    if "blend" in options:
        bpy.ops.wm.save_as_mainfile(filepath=str(Path(options["blend"]).resolve()))


if __name__ == "__main__":
    main(sys.argv)

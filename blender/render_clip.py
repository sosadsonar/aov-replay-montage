"""Render a montage GLB with the game's effects to numbered pictures, at any playing speed and from any camera.

blender --background --factory-startup --python-exit-code 1 --python render_clip.py -- clip.glb plan.json out_dir
        [--only 0,40,80] [--part 0/2] [--blend scene.blend]

clip.vfx beside the GLB holds the effects (build_montage writes both). plan.json:
    {"size": [1920, 1080], "fps": 30, "samples": 16, "bloom": 0.3,
     "speed":  [[match seconds, speed], ...]            speed of the match against the video, eased between the rows
     "span":   [from, to]                               match seconds
     "camera": [{"at": match seconds, "on": ["Murad", ...], "yaw": 0, "pitch": 55, "distance": 20, "fov": 30,
                 "lift": 1, "cut": false}, ...]}        eased from row to row; "cut" jumps
A row may add "fstop" (0.2 blurs much, 1 little) and "focus" (a distance or a hero's name; without it the point looked at is sharp; from row to row the focus wanders). Blur
needs "samples" of 64 or more. "on" also takes fixed points of the map, [x, y, z]. A row with "eyes": "Murad" looks out of that hero's head: at the heroes in "on" if there are
any, else straight ahead ("fov" 75 without one); "turn" and "nod" turn that head so many degrees to its right and up. The view changes to and from such a row at once. Bodies closer than "clear"
(1.7) that are not in "on" are left out of the picture. "roll" tilts the camera (degrees), "shake" lets it drift slowly, as in a hand (units).
"pictures": 60 makes the shot exactly that long by playing its speeds faster or slower as a whole, to stay on a beat.
"alone": ["Murad"] shows nothing but these heroes on a transparent ground, to stand in a painting (film_paint.py).
"toward": "Raz" measures "yaw" from the line to that hero: 0 has them behind the one looked at, 180 looks from behind them.
"facing": true measures "yaw" from the way the first hero of "on" looks, taken once for the whole move: 0 is behind the back, 180 in front of the face.
"freeze": 801.2 in the first row stops the match at that second for the whole shot, bodies and effects, while the camera goes its way: a time-slice.
"effect_light": .5 in the plan halves the light that effects add to the picture: many skills on one spot burn a white hole without it.
"reach": 40 in the plan leaves out everything farther than that from the heroes it names, which renders much faster.
No camera goes through rocks, walls or the ground; "walls": false in the plan turns that off.
"shutter": 0.5 with "subframes": 4 renders four moments of every picture, <number>_<k>.jpg, whose average is motion blur
(aov/scene/film.py makes it). "look" adds haze, reflections and shadows that the game does not have: see film_look.py.
"path": "smooth" in the plan: from one cut to the next the camera runs through all rows in one go, softly at the ends only. Without it the camera
comes to rest at every row.
Match seconds count from the start of the GLB's window unless "clock": "match" is given. times.json in out_dir says
which moment every picture shows, for laying the sound.
"""
import json
import math
from pathlib import Path
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Quaternion, Vector
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import effect_player
import film_look
from clip_clock import along, course, ease, moments, scene_time, shifted, spread
from blender_director_addon import set_clean_render
from open_follow_shot import clip_info

HEAD = "Bip001 Head"                      # every hero's skeleton has it
EYES = .45, .12                           # the eyes are this far in front of that bone and above it
EYES_FOV = 75
NO_BLUR = 16                              # f-stop of rows without one
CLEAR = 1.7                               # nobody else's body this close to somebody's eyes
CALM = 4                                  # pictures over which the eyes of a hero even out the way of the head
WINDOW = np.linspace(-1.4, 1.4, 43), np.hanning(45)[1:-1] / np.hanning(45).sum()     # many places, the outer ones count little: with few, a dash goes in steps
SMOOTH = .35                              # seconds the camera averages a hero's place over


class Director:
    def __init__(self, scene, rows, fps, walls=None, path=None):
        self.smooth = path == "smooth"
        self.scene, self.rows, self.roots, self.walls, self.room, self.steady = scene, rows, {}, walls, None, None
        data = bpy.data.cameras.new("Clip camera")
        data.sensor_fit = "HORIZONTAL"                   # fov is the angle across the width, also upright; Unreal takes it so
        self.camera = bpy.data.objects.new("Clip camera", data)
        data.clip_start, data.clip_end = .2, 400
        scene.collection.objects.link(self.camera)
        scene.camera = self.camera
        for row in rows:                                 # nobody looks at himself: without another one to look at the eyes go straight ahead
            if row.get("eyes"):
                row["on"] = [n for n in row.get("on", ()) if n != row["eyes"]]
        self.bodies = {name: Body(scene, name) for name in {row["eyes"] for row in rows if row.get("eyes")}}
        for name in {n for row in rows for n in (*row.get("on", ()), *(row[k] for k in ("focus", "toward", "eyes") if isinstance(row.get(k), str))) if isinstance(n, str)}:
            self.roots[name] = self.root(name)
        self.fps = fps
        first = 0
        for k, row in enumerate(rows):                   # one line for all rows up to the next cut: the camera does not swing with them
            first = k if row.get("cut") or row.get("eyes") else first
            if row.get("facing"):
                last = next((n for n in range(first + 1, len(rows)) if rows[n].get("cut") or rows[n].get("eyes")), len(rows)) - 1
                row["yaw"] = row.get("yaw", 0) + self.back(row["on"][0], rows[first]["at"], rows[last]["at"])
            elif row.get("toward"):
                group = [r["at"] for r in rows[first:] if r.get("toward") == row["toward"]]
                line = self.place(row["toward"], (group[0] + group[-1]) / 2) - self.spot(rows[first], (group[0] + group[-1]) / 2)
                row["yaw"] = row.get("yaw", 0) + math.degrees(math.atan2(-line.x, line.y))

    def scene_time(self, time):
        """What the match shows while the camera is at this time."""
        return scene_time(self.rows, time)

    def root(self, name):
        thing = next((o for o in self.scene.objects if o.name.startswith(f"{name} tracking root")), None)
        if thing is None:
            raise SystemExit(f"nobody called {name} in the GLB")
        slot = thing.animation_data and thing.animation_data.action
        curves = [c for c in bone_curves(thing) if c.data_path == "location"] if slot else []
        return [next((c for c in curves if c.array_index == k), None) for k in range(3)], thing

    def back(self, name, a, b):
        """The yaw of a camera behind this hero, by the way it looks from a to b on the whole; aov/studio/stage.py does the same."""
        thing = next(o for o in self.scene.objects if o.name.startswith(f"{name} facing"))
        curves = {c.array_index: c for c in bone_curves(thing) if c.data_path == "rotation_quaternion"} if thing.animation_data and thing.animation_data.action else {}
        out = Vector()
        for time in spread(self.scene_time(a), self.scene_time(b)):
            turn = Quaternion([curves[k].evaluate(time * self.fps) if k in curves else thing.rotation_quaternion[k] for k in range(4)]).normalized()
            out += turn @ Vector((0, -1, 0))
        return math.degrees(math.atan2(out.x, -out.y))

    def everybody(self):
        """All heroes of the clip, also those no camera row speaks of; health bars and fog need them."""
        if not hasattr(self, "others"):
            names = [o.name.split(" tracking root")[0] for o in self.scene.objects if " tracking root" in o.name]
            self.others = {n: self.root(n) for n in names if not n.startswith(("Minion ", "Monster ")) and n not in self.roots}
        return [*self.roots, *self.others]

    def where(self, name):
        """[x, y, width of a map unit, distance, world x, y, z] of any hero; the first three are None behind the camera."""
        spot = self.place(name, self.now)
        far = world_to_camera_view(self.scene, self.camera, spot + Vector((0, 0, 1.1)))[2]
        return [*(self.on_screen(name) if far > .3 else (None, None, None)), round(far, 3), *(round(v, 3) for v in spot)]

    def place(self, name, time):
        if not isinstance(name, str):                    # a fixed point of the map
            return Vector(name)
        curves, thing = self.roots.get(name) or self.others[name]
        time = self.scene_time(time)
        spots = [Vector([c.evaluate(t * self.fps) if c else thing.location[k] for k, c in enumerate(curves)])
                 for t in time + SMOOTH * WINDOW[0]]
        spot = sum((s * w for s, w in zip(spots, WINDOW[1])), Vector())
        return thing.parent.matrix_world @ spot if thing.parent else spot

    def on_screen(self, name):
        """[x, y, width of a map unit] of a hero's middle, in shares of the picture from the left and from the top."""
        x, y, far = world_to_camera_view(self.scene, self.camera, self.place(name, self.now) + Vector((0, 0, 1.1)))
        return [round(x, 4), round(1 - y, 4), round(.5 / max(far, .5) / math.tan(self.camera.data.angle / 2), 5)]

    def spot(self, row, time):
        return sum((self.place(n, time) for n in row["on"]), Vector()) / len(row["on"])

    def stretch(self, k):
        """(number of the first, all) rows the camera runs through in one go around row k; no rows: it goes from row to row."""
        stops = [n for n, r in enumerate(self.rows) if n == 0 or r.get("cut") or r.get("eyes") != self.rows[n - 1].get("eyes")] + [len(self.rows)]
        first = max(n for n in stops if n <= k)
        rows = self.rows[first:next(n for n in stops if n > k)]
        return first, rows if self.smooth and len(rows) > 2 and not rows[0].get("eyes") else ()

    def aim(self, time):
        """Eyes read the pose of the scene's current frame: set it first."""
        self.now = time
        k = max(0, sum(1 for row in self.rows if row["at"] <= time) - 1)
        row, after = self.rows[k], self.rows[min(k + 1, len(self.rows) - 1)]
        w = 0 if after is row or after.get("cut") or row.get("eyes") != after.get("eyes") else ease((time - row["at"]) / max(after["at"] - row["at"], 1e-6))
        mix = lambda key, default: row.get(key, default) + (after.get(key, default) - row.get(key, default)) * w
        if row.get("eyes"):
            aims = [r.get("on") and self.spot(r, time) + Vector((0, 0, r.get("lift", 1.2))) for r in (row, after if w else row)]
            if self.steady:
                place, ahead = self.steady(time)
            else:
                place, ahead = self.bodies[row["eyes"]].look(aims[0].lerp(aims[1], w) if all(aims) else aims[0] or None, self.walls)
            self.seen = place, ahead
            ahead = turned(ahead, mix("turn", 0), mix("nod", 0))
            self.set(place, ahead, mix("fov", EYES_FOV), (row, after), w, mix)
            return
        first, rows = self.stretch(k)
        if rows:
            points, now = course([r["at"] for r in rows], time)
            j = min(k - first, len(rows) - 2)
            row, after, w = rows[j], rows[j + 1], min(max((now - points[j]) / max(points[j + 1] - points[j], 1e-6), 0), 1)
            mix = lambda key, default: along(points, [r.get(key, default) for r in rows], now)
            known = {str(r["on"]): r for r in rows}      # a hand that trembles has many rows, all round the same heroes
            known = {who: self.spot(r, time) for who, r in known.items()}
            spots = [known[str(r["on"])] for r in rows]
        target = (Vector([along(points, [s[n] for s in spots], now) for n in range(3)]) if rows else self.spot(row, time).lerp(self.spot(after, time) if w else Vector(), w)) + Vector((mix("side", 0), mix("ahead", 0), mix("lift", 1.0)))
        yaw, pitch = math.radians(mix("yaw", 0)), math.radians(mix("pitch", 55))
        away = Vector((math.sin(yaw) * math.cos(pitch), -math.cos(yaw) * math.cos(pitch), math.sin(pitch)))
        place = target + away * mix("distance", 20) * (self.room(time) if self.room else 1)
        if self.walls:
            place = self.walls.lift(place)
        self.set(place, target - place, mix("fov", 30), (row, after), w, mix)
        return target, place

    def survey(self, times):
        """Look for walls along the whole way first, so that the camera comes closer smoothly and not when it hits one."""
        self.calm(times)
        if not self.walls:
            return
        self.room, free = None, []
        shot = [sum(1 for r in self.rows if r["at"] <= t and (r.get("cut") or r.get("eyes"))) for t in times]
        for time in times:
            way = None if self.rows[max(0, sum(1 for r in self.rows if r["at"] <= time) - 1)].get("eyes") else self.aim(time)
            free.append(1.0 if way is None else self.walls.free(*way))
        near = lambda k, span: [j for j in range(max(0, k - span), min(len(times), k + span + 1)) if shot[j] == shot[k]]
        least = [min(free[j] for j in near(k, 12)) for k in range(len(times))]
        soft = [sum(least[j] for j in near(k, 10)) / len(near(k, 10)) for k in range(len(times))]
        self.room = lambda time: float(np.interp(time, times, soft)) if len(times) > 1 else soft[0]

    def calm(self, times):
        """A head nods and jumps with every blow. The eyes follow it softly: the way of the head is walked first and evened out."""
        self.steady = None
        if len(times) < 5 or not any(r.get("eyes") for r in self.rows):
            return
        shot, way = [max(0, sum(1 for r in self.rows if r["at"] <= t) - 1) for t in times], []
        for time, k in zip(times, shot):
            frame = self.scene_time(time) * self.fps
            self.scene.frame_set(math.floor(frame), subframe=frame - math.floor(frame))
            self.seen = Vector(), Vector()
            self.aim(time)
            way.append([*self.seen[0], *self.seen[1].normalized()] if self.rows[k].get("eyes") else [0] * 6)
        way, same = np.array(way), np.array([(r.get("eyes") or "", sum(1 for q in self.rows[:k + 1] if q.get("cut"))) for k in shot for r in [self.rows[k]]])
        soft = np.empty_like(way)
        for k in range(len(times)):
            near = np.exp(-.5 * ((np.arange(len(times)) - k) / CALM) ** 2) * (same == same[k]).all(axis=1)
            soft[k] = (way * near[:, None]).sum(axis=0) / near.sum()
        at = lambda time: [float(np.interp(time, times, soft[:, n])) for n in range(6)]
        self.steady = lambda time: (Vector(at(time)[:3]), Vector(at(time)[3:]).normalized())

    def set(self, place, ahead, fov, rows, w, mix):
        """Puts the camera there, looking that way; its lens follows the rows."""
        row, after = rows
        tremble = mix("shake", 0)
        if tremble:
            clock = self.now * math.tau                  # below one swing a second: a faster one looks like a trembling machine
            wave = lambda k: math.sin(clock * (.31 + .05 * k) + k * 2.1) * .7 + math.sin(clock * (.74 + .04 * k) + k) * .3
            place = place + Vector((wave(0), wave(1), wave(2))) * tremble
            ahead = ahead.normalized() + Vector((wave(3), wave(4), wave(5))) * tremble * .25
        turn = ahead.to_track_quat("-Z", "Y").to_matrix().to_4x4() @ Matrix.Rotation(math.radians(mix("roll", 0)), 4, "Z")
        self.camera.matrix_world = Matrix.Translation(place) @ turn
        self.camera.data.angle = math.radians(fov)
        lens = self.camera.data.dof
        lens.use_dof = any("fstop" in r for r in self.rows)
        if lens.use_dof:
            def sharp(r):
                far = r.get("focus", r.get("distance", 20))
                return max((self.place(far, self.now) + Vector((0, 0, 1.2)) - place).dot(ahead.normalized()), .5) if isinstance(far, str) else far
            lens.focus_distance = sharp(row) + (sharp(after) - sharp(row)) * w
            lens.aperture_fstop = mix("fstop", NO_BLUR)


def turned(ahead, turn, nod):
    """A look turned so many degrees to its right and up."""
    ahead, turn, nod = ahead.normalized(), math.radians(turn), math.radians(nod)
    if not turn and not nod:
        return ahead
    yaw, up = math.atan2(ahead.x, ahead.y) + turn, min(max(math.asin(min(max(ahead.z, -1), 1)) + nod, -1.5), 1.5)
    return Vector((math.sin(yaw) * math.cos(up), math.cos(yaw) * math.cos(up), math.sin(up)))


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

    def look(self, target=None, walls=None):
        rig = self.rig()
        ahead = self.facing.matrix_world.to_3x3().normalized() @ Vector((0, -1, 0))
        head = (rig.matrix_world @ rig.pose.bones[HEAD].matrix).translation + Vector((0, 0, EYES[1]))
        if target is not None:                           # somebody almost at the same spot says nothing about the direction
            away = target - head
            ahead = ahead.lerp(away.normalized(), min(max(away.length - .7, 0), 1)).normalized()
        eye = head + ahead * EYES[0]
        eye.z = max(eye.z, film_look.GROUND + .3)        # somebody lying on the ground
        return walls.outside(head, eye) if walls else eye, ahead             # in front of the face on the side it looks to, clear of hair and collar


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


class Crowd:
    """Everybody's bodies, to leave out those that would fill the view through somebody's eyes."""

    def __init__(self, scene):
        self.people = [(o.name.split(" tracking root")[0], o, [b for b in o.children_recursive if b.type == "MESH"])
                       for o in scene.objects if " tracking root" in o.name]
        self.gone = []

    def part(self, row, eye):
        for body in self.gone:
            body.hide_render = False
        self.gone = []
        if not row.get("eyes"):
            return
        for name, root, bodies in self.people:
            if name == row["eyes"] and not row.get("dying") or name in row.get("on", ()):
                continue
            if name == row["eyes"] or (root.matrix_world.translation - eye).to_2d().length < row.get("clear", CLEAR):
                self.gone += [b for b in bodies if not b.hide_render]
        for body in self.gone:
            body.hide_render = True


def bone_curves(thing):
    data = thing.animation_data
    for layer in data.action.layers:
        for strip in layer.strips:
            bag = strip.channelbag(data.action_slot)
            if bag:
                yield from bag.fcurves


def named(rows):
    """Every hero the camera rows speak of."""
    return {n for row in rows for n in (*row.get("on", ()), *(row[k] for k in ("eyes", "toward") if row.get(k))) if isinstance(n, str)}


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
    plan["camera"] = shifted(plan["camera"], shift)
    span = [t - shift for t in plan["span"]]
    times = moments(span, [[t - shift, s] for t, s in plan.get("speed", [])], plan.get("fps", 30), plan.get("pictures"))
    (out / "times.json").write_text(json.dumps({"fps": plan.get("fps", 30), "times": [scene_time(plan["camera"], t) for t in times], "window_start": info.get("window_start", 0)}))
    setup(scene, plan)
    if plan.get("reach"):
        names = named(plan["camera"])
        film_look.trim(scene, names, np.linspace(span[0], span[1], 9), fps, plan["reach"])
    if plan.get("alone"):
        film_look.leave_alone(scene, plan["alone"])
        plan.update(walls=False, look={}, no_effects=True)
    walls = film_look.Walls(scene) if plan.get("walls", True) else None
    film_look.dress(scene, plan.get("look", {}))
    director, crowd = Director(scene, plan["camera"], fps, walls, plan.get("path")), Crowd(scene)
    director.survey(times)
    folder = glb.with_suffix(".vfx")
    show = effect_player.EffectShow(scene, folder, light=plan.get("effect_light", 1.0)) if folder.exists() and not plan.get("no_effects") else None
    wanted = [int(k) for k in options["only"].split(",") if int(k) < len(times)] if "only" in options else range(len(times))
    if "part" in options:
        k, count = map(int, options["part"].split("/"))
        wanted = [n for n in wanted if n % count == k]
    kept = out / f"seen-{options.get('part', '0/1').replace('/', 'of')}.json"
    parts, seen = plan.get("subframes", 1), json.loads(kept.read_text()) if kept.exists() else {}        # pictures of a render that was stopped are not drawn again
    if plan.get("alone"):
        scene.render.image_settings.color_mode = "RGBA"
    elif parts > 1:
        scene.render.image_settings.file_format, scene.render.image_settings.quality = "JPEG", 97
    file_of = lambda number, k: out / (f"{number:05d}_{k}.{'png' if plan.get('alone') else 'jpg'}" if parts > 1 else f"{number:05d}.png")
    if "only" not in options:
        wanted = [n for n in wanted if str(n) not in seen or not all(file_of(n, k).exists() for k in range(parts))]
    for number, k in ((n, k) for n in wanted for k in range(parts)):
        path = file_of(number, k)
        step = times[min(number + 1, len(times) - 1)] - times[max(min(number, len(times) - 2), 0)]
        time = min(times[number] + step * plan.get("shutter", .5) * k / parts, times[-1])
        shown_at = director.scene_time(time)
        whole = math.floor(shown_at * fps)
        scene.frame_set(whole, subframe=shown_at * fps - whole)
        director.aim(time)
        crowd.part(plan["camera"][max(0, sum(1 for r in plan["camera"] if r["at"] <= time) - 1)], director.camera.matrix_world.translation)
        bpy.context.view_layer.update()
        draws = show.update(scene, shown_at) if show else 0
        scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        if k == 0:
            shown = {name: director.on_screen(name) for name in director.roots}
        if k == parts - 1:                                                       # only now it is whole
            seen[str(number)] = shown
            kept.write_text(json.dumps(seen))
        print(f"PICTURE {number + 1}/{len(times)} at {time:.3f} s, {draws} effect draws", flush=True)
    if show:
        print("EFFECTS", json.dumps({"failed": show.failed, "unknown": sorted(show.player.unknown)}))
    if "blend" in options:
        bpy.ops.wm.save_as_mainfile(filepath=str(Path(options["blend"]).resolve()))


if __name__ == "__main__":
    main(sys.argv)

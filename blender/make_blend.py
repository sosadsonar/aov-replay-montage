"""Turn an exported clip into one Blender project: bodies, the game's effects, sound and camera, ready to play.

blender --background --factory-startup --python-exit-code 1 --python make_blend.py -- clip.glb [clip.blend]

Takes clip.vfx/, clip.flac and clip.plan.json beside the GLB where they exist. The effects are drawn by a script kept
inside the project, so Blender asks once whether it may run ("Allow Execution"); without it the bodies still play. The
pictures of the effects stay in clip.vfx/: keep the folder beside the .blend. The timeline runs at the match's own
speed; the plan's slow motion is for render_clip.py.
"""
import json
from pathlib import Path
import shutil
import sys
import tempfile

import bpy

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import effect_player
from open_follow_shot import clip_info

STARTER = '''"""Draws the game's effects on every frame. Runs by itself when the project is opened with scripts allowed."""
import sys
import types

import bpy

FOLDER = bpy.path.abspath("//{folder}")


def load(name, text):
    for part in [name.rsplit(".", k)[0] for k in range(name.count("."), 0, -1)]:
        sys.modules.setdefault(part, types.ModuleType(part)).__path__ = []
    module = types.ModuleType(name)
    module.__file__ = FOLDER + "/scripts/blender/" + text
    sys.modules[name] = module
    exec(compile(bpy.data.texts[text].as_string(), text, "exec"), module.__dict__)
    return module


def viewer():
    """The 3D view somebody looks through; None when it looks through the scene's camera or while rendering."""
    if bpy.app.background or bpy.app.is_job_running("RENDER"):
        return None
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                view = area.spaces.active.region_3d
                if view.view_perspective != "CAMERA":
                    return view.view_matrix.inverted(), view.view_perspective == "ORTHO"
    return None


def start():
    load("aov.scene.effect_runtime", "effect_runtime.py")
    player = load("effect_player", "effect_player.py")
    old = bpy.data.collections.get("Game effects")
    if old:
        for thing in list(old.objects):
            bpy.data.objects.remove(thing)
        bpy.data.collections.remove(old)
    scene = bpy.context.scene
    show = player.EffectShow(scene, FOLDER, viewer)
    last = [None]

    def draw(changed, *_):
        if changed == scene:
            last[0] = str(viewer())
            show.update(scene)

    def watch():                                         # sprites face whoever looks, also while the time stands still
        if str(viewer()) != last[0]:
            draw(scene)
        return .25
    bpy.app.handlers.frame_change_post.append(draw)
    if not bpy.app.background:
        bpy.app.timers.register(watch, first_interval=1.0)
    draw(scene)
    return show


if __name__ == "__main__":                               # Run Script in the text editor
    start()
else:                                                    # while the project is still being opened
    bpy.app.handlers.load_post.append(lambda *_: start())
'''


def main(argv):
    rest = argv[argv.index("--") + 1:]
    glb = Path(rest[0]).resolve()
    output = Path(rest[1]).resolve() if len(rest) > 1 else glb.with_suffix(".blend")
    info = clip_info(glb)
    fps = info.get("fps", 30)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps, scene.render.fps_base = round(fps), round(fps) / fps
    bpy.ops.import_scene.gltf(filepath=str(glb))
    scene.render.use_lock_interface = True               # the effects' meshes change while an animation renders
    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = 16
    scene.render.resolution_x, scene.render.resolution_y = 1920, 1080
    effect_player.use_game_colours(scene)
    effect_player.prepare_pictures(scene)
    scene.frame_start, scene.frame_end = 0, max(1, info.get("frames", 2) - 1)
    plan = glb.with_suffix(".plan.json")
    if plan.exists():
        from render_clip import Director
        eyes = any("eyes" in row for row in json.loads(plan.read_text())["camera"])
        plan = json.loads(plan.read_text())
        shift = info.get("window_start", 0) if plan.get("clock") == "match" else 0
        rows = [{**row, "at": row["at"] - shift} for row in plan["camera"]]
        director = Director(scene, rows, fps)
        director.camera.rotation_mode = "QUATERNION"
        before = None
        for frame in range(scene.frame_start, scene.frame_end + 1, max(1, round(fps / 15))):
            if eyes:                                     # they need the pose of the moment
                scene.frame_set(frame)
            director.aim(frame / fps)
            place, turn, _ = director.camera.matrix_world.decompose()
            if before is not None and before.dot(turn) < 0:
                turn.negate()
            before = turn
            director.camera.location, director.camera.rotation_quaternion = place, turn
            director.camera.keyframe_insert("location", frame=frame)
            director.camera.keyframe_insert("rotation_quaternion", frame=frame)
            director.camera.data.keyframe_insert("lens", frame=frame)
            if director.camera.data.dof.use_dof:
                director.camera.data.dof.keyframe_insert("focus_distance", frame=frame)
                director.camera.data.dof.keyframe_insert("aperture_fstop", frame=frame)
    else:
        scene.camera = next((o for o in scene.objects if o.type == "CAMERA"), None)
    from render_clip import eye_cameras
    eye_cameras(scene)
    sound = next((p for p in (glb.with_suffix(s) for s in (".flac", ".wav", ".ogg", ".m4a", ".mp3")) if p.exists()), None)
    # A project remembers where it was saved. It is written in a folder without a telling name and moved from there.
    desk = Path(tempfile.mkdtemp(prefix="aov-"))
    if sound:
        sound = shutil.copy2(sound, desk)
        strips = scene.sequence_editor_create().strips
        strips.new_sound("Match sound", str(sound), 1, 0)
        scene.sync_mode = "FRAME_DROP"                   # pictures wait for the sound, not the sound for pictures
        scene.use_audio_scrub = False
        scene.render.use_sequencer = False
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                space = area.spaces.active
                space.region_3d.view_perspective = "CAMERA"
                space.shading.type = "RENDERED"
                space.overlay.show_overlays = False
                space.clip_end = 1000
            for space in area.spaces:                    # its open-file dialog knows your home folder
                if space.type == "FILE_BROWSER" and space.params:
                    space.params.directory = b"/" * 200  # a shorter text would leave the end of the old one behind
                    space.params.directory = b"//"
    folder, show = glb.with_suffix(".vfx"), None
    if folder.exists():
        for name, path in (("effect_runtime.py", HERE.parent / "aov/scene/effect_runtime.py"), ("effect_player.py", HERE / "effect_player.py")):
            bpy.data.texts.new(name).write(path.read_text(encoding="utf-8"))
        starter = bpy.data.texts.new("aov_effects.py")
        starter.write(STARTER.replace("{folder}", folder.name))
        starter.use_module = True
    scene.frame_set(scene.frame_start)
    bpy.ops.wm.save_as_mainfile(filepath=str(desk / output.name), relative_remap=True, compress=True)
    output.unlink(missing_ok=True)
    shutil.move(desk / output.name, output)
    shutil.rmtree(desk)
    print("BLEND", output, f"{output.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main(sys.argv)

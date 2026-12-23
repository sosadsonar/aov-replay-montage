"""Pictures of a model sheet (aov.scene.model_sheet): one per version, seen from the front and a little from the side.

blender --background --factory-startup --python-exit-code 1 --python render_sheet.py -- sheet.glb out_dir [yaw degrees]
"""
import json
import math
from pathlib import Path
import struct
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import effect_player


def main(argv):
    rest = argv[argv.index("--") + 1:]
    glb, out, yaw = Path(rest[0]), Path(rest[1]), math.radians(float(rest[2]) if len(rest) > 2 else 20)
    out.mkdir(parents=True, exist_ok=True)
    with glb.open("rb") as f:
        f.read(12)
        sheet = json.loads(f.read(struct.unpack("<II", f.read(8))[0]))["scenes"][0]["extras"]["sheet"]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    bpy.ops.import_scene.gltf(filepath=str(glb))
    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = 32
    scene.render.resolution_x, scene.render.resolution_y = 720, 900
    scene.world = bpy.data.worlds.new("World")
    scene.world.use_nodes = True
    scene.world.node_tree.nodes["Background"].inputs[0].default_value = (.32, .36, .42, 1)
    effect_player.use_game_colours(scene)
    camera = bpy.data.objects.new("Sheet camera", bpy.data.cameras.new("Sheet camera"))
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera.data.angle = math.radians(24)
    graph = bpy.context.evaluated_depsgraph_get()
    frames = {}
    for row in sheet:
        points = []
        for thing in scene.objects:                      # skinned bodies only; the importer adds shapes for its bones
            if thing.type == "MESH" and any(m.type == "ARMATURE" for m in thing.modifiers) and not thing.hide_render:
                shape = thing.evaluated_get(graph)
                mesh = shape.to_mesh()
                spots = [shape.matrix_world @ v.co for v in mesh.vertices]
                shape.to_mesh_clear()
                if spots and abs(sum(p.x for p in spots) / len(spots) - row["x"]) < 2:
                    points += spots
        heights = sorted(p.z for p in points)
        frames[row["title"]] = heights[len(heights) // 50], heights[-1 - len(heights) // 50]
    for row in sheet:
        # The versions of the battle model share one scale; the hero screen's is its own.
        same = [row["title"]] if row["title"].endswith("Show") else [t for t in frames if not t.endswith("Show")]
        low, high = min(frames[t][0] for t in same), max(frames[t][1] for t in same)
        middle = Vector((row["x"], 0, (low + high) / 2))
        far = max(high - low, 1.6) * 3.0
        away = Vector((math.sin(yaw), math.cos(yaw), .12)).normalized()
        camera.location = middle + away * far
        camera.rotation_euler = (-away).to_track_quat("-Z", "Y").to_euler()
        scene.render.filepath = str(out / f"{row['title'].replace(' ', '_')}.png")
        bpy.ops.render.render(write_still=True)


main(sys.argv)

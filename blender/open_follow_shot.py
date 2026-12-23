"""Open a generated follow shot in Blender and save a ready-to-preview project."""
import argparse
import math
from pathlib import Path
import struct
import sys
import json

import bpy


def clip_info(path):
    with path.open("rb") as file:
        magic, version, _ = struct.unpack("<4sII", file.read(12))
        size, name = struct.unpack("<I4s", file.read(8))
        if magic != b"glTF" or version != 2 or name != b"JSON":
            raise ValueError("expected a glTF 2.0 binary scene")
        return json.loads(file.read(size))["scenes"][0].get("extras", {})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("glb", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    if args.output.exists() or args.output.suffix.lower() != ".blend":
        parser.error("output must be a new .blend file")
    info = clip_info(args.glb)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = 24
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080
    bpy.ops.import_scene.gltf(filepath=str(args.glb.resolve()))
    cameras = [obj for obj in scene.objects if obj.type == "CAMERA"]
    if len(cameras) != 1:
        raise ValueError("expected one follow camera")
    scene.camera = cameras[0]
    scene.frame_start = 0
    duration = (info["video_end_ms"] - info["video_start_ms"]) / 1000
    scene.frame_end = math.floor(duration * scene.render.fps)
    scene["source_video_start_ms"] = info["video_start_ms"]
    scene["source_video_end_ms"] = info["video_end_ms"]
    scene.frame_set(scene.frame_start)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                area.spaces.active.region_3d.view_perspective = "CAMERA"
    bpy.ops.wm.save_as_mainfile(filepath=str(args.output.resolve()))


if __name__ == "__main__":
    main()

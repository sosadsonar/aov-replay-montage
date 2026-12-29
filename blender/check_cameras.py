"""Does anything of the map stand in the camera's way? Reads what bake_unreal.py wrote; aov/scene/film_check.py calls it.

    blender --background --python blender/check_cameras.py -- <film>.bake out.json shot ...
Every picture: how far the lens is from the nearest wall, whether the way to each hero named is free (a bundle of rays as thick
as a body), and which share of the picture lies closer than two metres.
"""
import json
import math
from pathlib import Path
import sys

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree
import numpy as np

WIDE = .25                                # metres, the sightline's radius
LEANS = 1.6                               # a wall this close to a hero is behind or beside them, as in film_look.Walls
CLOSE = 2.0
GRID = 16, 7


def tree(glb):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(glb))
    points, faces = [], []
    for thing in (o for o in bpy.context.scene.objects if o.type == "MESH"):
        first, matrix = len(points), thing.matrix_world
        points += [matrix @ v.co for v in thing.data.vertices]
        faces += [[first + v for v in p.vertices] for p in thing.data.polygons]
    return BVHTree.FromPolygons(points, faces)


def main():
    base, out, *names = sys.argv[sys.argv.index("--") + 1:]
    base, found = Path(base), {}
    walls = tree(base / "stock/map.glb")
    for name in names:
        shot, seen = (json.loads((base / name / f).read_text()) for f in ("shot.json", "seen-0of1.json"))
        ratio, rows = shot["size"][1] / shot["size"][0], []
        for k, camera in enumerate(shot["camera"]):
            place, right, up, ahead = (Vector(camera[key]) for key in ("place", "right", "up", "ahead"))
            half = math.tan(math.radians(camera["fov"]) / 2)
            nearest = walls.find_nearest(place, 10)
            heroes = {}
            for hero, (x, y, unit) in seen.get(str(k), {}).items():
                far = .5 / unit / half
                target = place + (ahead + right * (x - .5) * 2 * half + up * (.5 - y) * 2 * half * ratio) * far
                head = target + Vector((0, 0, .7)) - place           # a close picture shows the head and not the middle
                depth = head.dot(ahead)
                if far <= .6 or depth <= .6 or abs(head.dot(right)) > depth * half or abs(head.dot(up)) > depth * half * ratio:
                    continue
                blocked, rays = 0, 0
                for side, high in ((0, 0), (WIDE, 0), (-WIDE, 0), (0, .55), (0, -.55), (WIDE, .4), (-WIDE, .4)):
                    way = target + right * side + up * high - place
                    hit = walls.ray_cast(place, way.normalized(), max(way.length - LEANS, .1))
                    rays, blocked = rays + 1, blocked + (hit[0] is not None)
                heroes[hero] = blocked / rays
            near = 0
            for x in np.linspace(-1, 1, GRID[0]):
                for y in np.linspace(-1, 1, GRID[1]):
                    near += walls.ray_cast(place, (ahead + right * x * half + up * y * half * ratio).normalized(), CLOSE)[0] is not None
            rows.append({"clearance": round(nearest[3], 3) if nearest[0] else 10, "hidden": heroes, "close": near / GRID[0] / GRID[1]})
        found[name] = rows
    Path(out).write_text(json.dumps(found))


main()

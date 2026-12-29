"""Bake a shot of a film for Unreal Engine: what moves becomes one Alembic file per body, effects one mesh per picture.

blender --background --factory-startup --python-exit-code 1 --python bake_unreal.py -- clip.glb plan.json out_dir [--stock dir] [--map]

The plan is the one of render_clip.py (same cameras, same speeds), with these on top:
    "bodies": false            nobody, no effects: the empty map
    "alone": ["Murad"]         these bodies only, for a stage outside of the match
    "spark": [[part, [x, y, z] or ["Murad", [dx, dy, dz]], size], ...]      the light that travels through a film
out_dir gets shot.json (camera, lamps, who is hidden when), <body>.abc, effects.glb, props.glb and the times.json and seen-*.json of render_clip.py.
Pictures and materials go to the stock, which all shots share, named after their content. --map writes the map there too (map.glb), with grass.
Everything is in metres and Blender's axes; Unreal's importers turn both kinds of file the same way: x, -y, z, in centimetres.
"""
import hashlib
import json
import math
from pathlib import Path
import shutil
import struct
import sys

import bpy
from mathutils import Vector
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import film_look
import render_clip
from aov.scene import unreal_parts as parts
from aov.scene.effect_runtime import Camera, EffectPlayer
from clip_clock import moments, scene_time, shifted
from open_follow_shot import clip_info

PROPS = "Tower_", "Crystal_"
LAMPS = 3                                 # lamps a shot gets for its effects
OWN = 1.2                                 # metres; through somebody's eyes, effects closer than this are their own and hide everything
FAR = 34                                  # effects farther than this from everybody named are left out
TILE = 14                                 # metres; grass is cut into squares this large


class Stock:
    """Pictures and materials of all shots, one file each, named after what is in them."""

    def __init__(self, folder):
        self.folder = Path(folder)
        (self.folder / "pictures").mkdir(parents=True, exist_ok=True)
        (self.folder / "materials").mkdir(exist_ok=True)
        self.known, self.arrays = {}, {}

    def keep(self, data, use, wrap=(0, 0), point=False):
        name = f"t_{hashlib.sha1(data).hexdigest()[:12]}_{use}{wrap[0]}{wrap[1]}{'p' if point else ''}"
        path = self.folder / "pictures" / f"{name}.png"
        if not path.exists():
            path.write_bytes(data)
            path.with_suffix(".json").write_text(json.dumps({"use": use, "wrap": list(wrap), "point": point}))
        return name

    def image(self, image, use):
        """use: colour, normal, mask."""
        if (image.name, use) not in self.known:
            self.known[image.name, use] = self.keep(self.bytes(image), use)
        return self.known[image.name, use]

    @staticmethod
    def bytes(image):
        if image.packed_file:
            data = image.packed_file.data
            if data[:4] == b"\x89PNG":
                return bytes(data)
        path = Path(bpy.app.tempdir) / "picture.png"
        image.filepath_raw, image.file_format = str(path), "PNG"
        image.save()
        return path.read_bytes()

    def pixels(self, image):
        """(h, w, 4) of 0..255, the first row on top."""
        if image.name not in self.arrays:
            space, image.colorspace_settings.name = image.colorspace_settings.name, "Non-Color"
            w, h = image.size
            table = np.empty(w * h * 4, np.float32)
            image.pixels.foreach_get(table)
            image.colorspace_settings.name = space
            self.arrays[image.name] = (table.reshape(h, w, 4)[::-1] * 255).round()
        return self.arrays[image.name]

    def png(self, table, use):
        """Keeps an array (h, w, 3) of 0..255 as a picture."""
        import zlib
        h, w = table.shape[:2]
        raw = np.concatenate([np.zeros((h, 1), np.uint8), table[..., :3].astype(np.uint8).reshape(h, -1)], 1).tobytes()
        piece = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        return self.keep(b"\x89PNG\r\n\x1a\n" + piece(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + piece(b"IDAT", zlib.compress(raw, 6))
                         + piece(b"IEND", b""), use)

    def material(self, row):
        name = f"m_{hashlib.sha1(json.dumps(row, sort_keys=True).encode()).hexdigest()[:12]}"
        path = self.folder / "materials" / f"{name}.json"
        if not path.exists():
            path.write_text(json.dumps(row))
        return name

    def surface(self, material, ground=False):
        """The name of the stock material that stands for one of Blender's."""
        if material is None:
            return self.material({"kind": "body", "name": "none"})
        key = material.name, ground
        if key in self.known:
            return self.known[key]
        nodes = material.node_tree.nodes if material.node_tree else []
        base, tint, cut = None, [1, 1, 1], False
        surface = next((n for n in nodes if n.type == "BSDF_PRINCIPLED"), None)
        images = [n for n in nodes if n.type == "TEX_IMAGE" and n.image]
        normal = mask = None
        if surface is not None:
            base, normal, mask = (upstream(surface.inputs[k]) for k in ("Base Color", "Normal", "Roughness"))
            cut = surface.inputs["Alpha"].is_linked
        elif images:
            base = images[0]
            cut = any(link.from_socket.name == "Alpha" for link in material.node_tree.links if link.from_node == base)
        for node in nodes:
            if node.type == "MIX" and node.blend_type == "MULTIPLY":
                tint = next((list(s.default_value)[:3] for s in node.inputs if s.type == "RGBA" and not s.is_linked), tint)
        name = material.name.lower()
        kind = "river" if "river" in name else "ground" if "terrain" in name else "world" if ground else "body"
        if ground and any(word in name for word in ("grass", "plant", "tree", "shiye", "xuebao", "moss")) and kind == "world":
            kind = "leaf"
        row = {"kind": kind, "name": material.name, "tint": [round(v, 4) for v in tint], "cut": cut}
        if base is not None:
            row["base"] = self.image(base.image, "colour")
            row["normal"] = self.image(normal.image, "normal") if normal else self.png(parts.normal_map(self.pixels(base.image)), "bump")
        if mask is not None:
            row["mask"] = self.image(mask.image, "mask")
        self.known[key] = self.material(row)
        return self.known[key]


def upstream(socket):
    """The picture a socket's value comes from."""
    todo, seen = [link.from_node for link in socket.links], set()
    while todo:
        node = todo.pop(0)
        if node in seen:
            continue
        seen.add(node)
        if node.type == "TEX_IMAGE" and node.image:
            return node
        todo += [link.from_node for s in node.inputs for link in s.links]
    return None


# --- meshes
def table(collection, name, width, kind=np.float32):
    out = np.empty(len(collection) * width, kind)
    collection.foreach_get(name, out)
    return out.reshape(-1, width) if width > 1 else out


def spread(material):
    """(scale, shift) between a mesh's coordinates and its picture: the ground's materials shrink the picture to one of 4 x 4 tiles."""
    nodes = material.node_tree.nodes if material and material.node_tree else ()
    for node in nodes:
        if node.type == "TEX_IMAGE" and node.inputs["Vector"].links and node.inputs["Vector"].links[0].from_node.type == "MAPPING":
            move = node.inputs["Vector"].links[0].from_node.inputs
            return np.array(move["Scale"].default_value[:2]), np.array(move["Location"].default_value[:2])
    return np.ones(2), np.zeros(2)


def still(thing, stock, ground, graph=None):
    """The parts of a mesh object in world space, one per material."""
    body = thing.evaluated_get(graph) if graph else thing
    mesh = body.data
    mesh.calc_loop_triangles()
    if not len(mesh.loop_triangles):
        return []
    matrix = np.array(body.matrix_world)
    corner = table(mesh.loop_triangles, "loops", 3, np.int32)
    slot = table(mesh.loop_triangles, "material_index", 1, np.int32)
    where = table(mesh.vertices, "co", 3) @ matrix[:3, :3].T + matrix[:3, 3]
    vertex = table(mesh.loops, "vertex_index", 1, np.int32)
    straight = table(mesh.corner_normals, "vector", 3) @ np.linalg.pinv(matrix[:3, :3])
    straight /= np.maximum(np.linalg.norm(straight, axis=1, keepdims=True), 1e-9)
    uv = table(mesh.uv_layers.active.data, "uv", 2) if mesh.uv_layers.active else np.zeros((len(vertex), 2), np.float32)
    out = []
    for k in np.unique(slot):
        used, faces = np.unique(corner[slot == k], return_inverse=True)
        material = thing.material_slots[k].material if k < len(thing.material_slots) else None
        seat = parts.seated(uv[used], *spread(material))
        out.append({"position": where[vertex[used]], "normal": straight[used], "triangles": faces.reshape(-1, 3), "blender": material,
                    "coords": np.stack([seat[:, 0], 1 - seat[:, 1]], 1), "material": stock.surface(material, ground)})
    return out


def write_map(scene, stock):
    """The whole map, and the grass the game only paints."""
    top = scene.objects["Map art scene"]
    meshes, tufts = [], []
    for k, thing in enumerate(o for o in top.children_recursive if o.type == "MESH"):
        pieces = still(thing, stock, True)
        meshes.append((f"map_{k:03d}", pieces))
        for piece in pieces:
            source = piece["blender"]
            if source is None or "Terrain" not in source.name or "River" in source.name:
                continue
            picture = next((n.image for n in source.node_tree.nodes if n.type == "TEX_IMAGE" and n.image), None)
            if picture is None:
                continue
            coords = np.stack([piece["coords"][:, 0], 1 - piece["coords"][:, 1]], 1)
            blades = parts.grass(piece["position"][piece["triangles"]], coords[piece["triangles"]], stock.pixels(picture), 15, seed=k)
            if blades:
                row = json.loads((stock.folder / "materials" / f"{piece['material']}.json").read_text())
                blades["material"] = stock.material({**row, "kind": "grass", "cut": False})
                tufts.append(blades)
    tiles = {}
    for blades in tufts:
        first = blades["position"][blades["triangles"][:, 0]]
        for square in np.unique(np.floor(first[:, :2] / TILE), axis=0):
            faces = blades["triangles"][(np.floor(first[:, :2] / TILE) == square).all(1)]
            used, faces = np.unique(faces, return_inverse=True)
            tiles.setdefault(tuple(int(v) for v in square), []).append(
                {**{key: blades[key][used] for key in ("position", "normal", "coords")}, "material": blades["material"], "triangles": faces.reshape(-1, 3)})
    parts.write_glb(stock.folder / "map.glb", meshes)
    parts.write_glb(stock.folder / "grass.glb", [(f"grass_{x + 50:02d}_{y + 50:02d}", rows) for (x, y), rows in sorted(tiles.items())])
    print(f"MAP {len(meshes)} parts, grass in {len(tiles)} squares, {sum(len(b['triangles']) for b in tufts)} triangles", flush=True)


class Moving:
    """The bodies of one hero or unit, picture after picture."""

    def __init__(self, name, things, stock):
        self.name, self.things, self.rows = name, things, [[] for _ in things]
        self.materials = [[stock.surface(slot.material) for slot in t.material_slots] or [stock.surface(None)] for t in things]

    def record(self, graph):
        for thing, rows in zip(self.things, self.rows):
            body = thing.evaluated_get(graph)
            matrix = np.array(body.matrix_world)
            rows.append((table(body.data.vertices, "co", 3) @ matrix[:3, :3].T + matrix[:3, 3]).astype(np.float32))

    def seen(self):
        """Bodies that are more than a point at some time: heroes that change shape carry the others along."""
        return [k for k, rows in enumerate(self.rows) if len(rows[0]) and max(float(np.ptp(r, 0).max()) for r in rows) > .05]

    def write(self, path, fps, scratch):
        """Alembic, by way of Blender's own cache modifier."""
        chosen, count = self.seen(), len(self.rows[0])
        if not chosen:
            return None
        copies, used = [], set()
        for k in chosen:
            mesh = self.things[k].data.copy()
            rows = self.rows[k]
            cache = scratch / f"{len(list(scratch.iterdir())):04d}.pc2"
            with cache.open("wb") as file:
                file.write(struct.pack("<12siiffi", b"POINTCACHE2\0", 1, len(rows[0]), 0.0, 1.0, count))
                for row in rows:
                    file.write(row.tobytes())
            if mesh.shape_keys:
                mesh.shape_keys_clear() if hasattr(mesh, "shape_keys_clear") else None
            mesh.materials.clear()
            for name in self.materials[k]:
                mesh.materials.append(bpy.data.materials.get(name) or bpy.data.materials.new(name))
            slots = np.unique(table(mesh.polygons, "material_index", 1, np.int32))
            used |= {self.materials[k][min(s, len(self.materials[k]) - 1)] for s in slots}
            copy = bpy.data.objects.new(f"b{k:02d}", mesh)
            bpy.context.scene.collection.objects.link(copy)
            change = copy.modifiers.new("Cache", "MESH_CACHE")
            change.cache_format, change.filepath = "PC2", str(cache)
            change.frame_start, change.interpolation, change.play_mode, change.time_mode = 0, "LINEAR", "SCENE", "FRAME"
            copies.append(copy)
        bpy.ops.object.select_all(action="DESELECT")
        for copy in copies:
            copy.select_set(True)
        scene = bpy.context.scene
        before = scene.render.fps, scene.render.fps_base
        scene.render.fps, scene.render.fps_base = fps, 1
        bpy.ops.wm.alembic_export(filepath=str(path), start=0, end=count - 1, selected=True, uvs=True, normals=True,
                                  face_sets=True, export_hair=False, export_particles=False, export_custom_properties=False,
                                  as_background_job=False, evaluation_mode="RENDER")
        scene.render.fps, scene.render.fps_base = before
        for copy in copies:
            bpy.data.objects.remove(copy)
        return sorted(used)


# --- effects
FRAME = [1920, 1080]                      # when the plan names no size
CEILING = 0.8                             # metres; see Effects.at


class Effects:
    def __init__(self, folder, stock):
        self.player, self.stock, self.names, self.failed = EffectPlayer(folder), stock, {}, {}
        self.pictures, self.wraps = {}, {k: v["wrap"] for k, v in self.player.data["textures"].items()}
        self.folder, self.look_up = Path(folder), None

    def material(self, number):
        if number not in self.names:
            row = self.player.materials[number]
            try:
                shader = parts.hlsl(row)
            except ValueError as problem:
                self.failed[row["name"]] = str(problem)
                self.names[number] = None
                return None
            pictures = []
            for sampler in shader["samplers"]:
                key = row["samplers"][sampler]
                path, info = self.folder / "textures" / f"{key}.png", self.player.data["textures"].get(key, {"wrap": [0, 0], "point": False})
                pictures.append(self.stock.keep(path.read_bytes(), "effect", info["wrap"], info["point"]) if path.exists() else None)
            self.names[number] = self.stock.material({"kind": "effect", "name": row["name"], "shader": shader["key"], "code": shader["code"],
                                                      "constants": shader["constants"], "pictures": pictures, "over": shader["over"], "solid": shader["solid"]})
        return self.names[number]

    def light(self, draw):
        """Patches (n, 7) for lamps(): some triangles of a draw, with the light its shader gives in their middle."""
        row = self.player.materials[draw.material]
        for picture in row["samplers"].values():
            path = self.folder / "textures" / f"{picture}.png"
            if picture not in self.pictures and path.exists():
                image = bpy.data.images.load(str(path))
                self.pictures[picture] = self.stock.pixels(image)[::4, ::4] / 255
        faces = draw.triangles
        rate = max(1, len(faces) // 160)
        faces = faces[::rate]
        points = draw.position[faces][..., [0, 2, 1]]
        area = np.linalg.norm(np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0]), axis=1) / 2 * rate
        light, _ = parts.evaluate(row, draw.attributes[faces].mean(1), self.look_up or parts.picture_look_up(self.pictures, self.wraps))
        return np.concatenate([points.mean(1), light, np.minimum(area, 6)[:, None]], 1)

    def at(self, time, matrix, flat, people, near=0.0, gone=()):
        """(parts for write_glb, patches of light) of one moment."""
        turn = lambda v: np.array([v[0], v[2], v[1]], float)
        axes = matrix.to_3x3().normalized()
        camera = Camera(turn(matrix.translation), turn(axes.col[0]), turn(axes.col[1]), -turn(axes.col[2]))
        out, patches = [], []
        for draw in self.player.draws(time, camera, (lambda row: row.get("actor") not in gone) if gone else None):
            points = draw.position[:, [0, 2, 1]]
            middle = points.mean(0)
            if not np.isfinite(points).all() or min(np.linalg.norm((middle - p)[:2]) for p in people) > FAR:
                continue
            tall, wide = np.ptp(points[:, 2]), np.ptp(points[:, :2], 0).min()
            if wide > CEILING and tall < wide * .05 and middle[2] > matrix.translation.z - .3:
                continue                                 # a flat ring drawn for the game's camera, seen from below like a ceiling
            name = self.material(draw.material)
            faces = draw.triangles[parts.off_the_lens(points[draw.triangles], np.array(matrix.translation), -np.array(axes.col[2]), near)]
            if name is None or not len(faces):
                continue
            out.append({"position": points, "coords": draw.attributes[:, :2 * parts.COORDS], "triangles": faces[:, ::-1], "material": name})
            patches.append(self.light(draw))
        return out, np.concatenate(patches) if patches else np.zeros((0, 7))


def unseen(plan, name, second):
    """Whether "unseen" {name: {"id", "when": [[from, to]]}} (match seconds, film_sight.py) hides a body now."""
    return any(a <= second < b for a, b in plan.get("unseen", {}).get(name, {}).get("when", ()))


def spark_rows(rows, director, times):
    """Fixed points and places beside a hero, as numbers."""
    out = []
    for part, where, size in rows:
        if isinstance(where[0], str):
            where = director.place(where[0], times[round(part * (len(times) - 1))]) + Vector(where[1])
        out.append([part, list(where), size])
    return out


def main(argv):
    args = argv[argv.index("--") + 1:]
    options, rest = {"map": "--map" in args}, []
    args = [a for a in args if a != "--map"]
    while args:
        word = args.pop(0)
        if word.startswith("--"):
            options[word[2:]] = args.pop(0)
        else:
            rest.append(word)
    glb, plan, out = Path(rest[0]), json.loads(Path(rest[1]).read_text()), Path(rest[2])
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    stock = Stock(options.get("stock", out.parent / "stock"))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    info = clip_info(glb)
    fps, start = info.get("fps", 30), info.get("window_start", 0)
    scene.render.fps = round(fps)
    scene.render.fps_base = scene.render.fps / fps
    bpy.ops.import_scene.gltf(filepath=str(glb))
    if options["map"] and not (stock.folder / "map.glb").exists():
        write_map(scene, stock)
    if not plan:
        return
    shift, rate = start if plan.get("clock") == "match" else 0, plan.get("fps", 30)
    plan["camera"] = shifted(plan["camera"], shift)
    span = [t - shift for t in plan["span"]]
    times = moments(span, [[t - shift, s] for t, s in plan.get("speed", [])], rate, plan.get("pictures"))
    (out / "times.json").write_text(json.dumps({"fps": rate, "times": [scene_time(plan["camera"], t) for t in times], "window_start": start}))
    names, alone, people = render_clip.named(plan["camera"]), plan.get("alone"), plan.get("bodies", True)
    scene.render.resolution_x, scene.render.resolution_y = plan.get("size", FRAME)
    if names:
        film_look.trim(scene, names, np.linspace(span[0], span[1], 9), fps, plan.get("reach", 40))
    walls = film_look.Walls(scene) if plan.get("walls", True) and not alone else None
    director, crowd = render_clip.Director(scene, plan["camera"], fps, walls, plan.get("path")), render_clip.Crowd(scene)
    director.survey(times)
    folder = glb.with_suffix(".vfx")
    show = Effects(folder, stock) if people and not alone and not plan.get("no_effects") and folder.exists() else None
    units = []
    for name, root, things in crowd.people:
        things = [t for t in things if not t.hide_render and "marker" not in t.name.lower() and not any(
            s.material and s.material.name.startswith("Team ") for s in t.material_slots)]
        if things and people and (not alone or name in alone):
            units.append((Moving(name, things, stock), root))
    graph = bpy.context.evaluated_depsgraph_get()
    spark, camera_rows, lamp_rows, hidden, seen, frames, crowded = None, [], [], {}, {}, [], []
    lit = list(dict.fromkeys(n for row in plan["camera"] for n in (*row.get("on", ()), row.get("eyes"), row.get("toward")) if isinstance(n, str)))[:LAMPS]
    eyes = any(row.get("eyes") for row in plan["camera"])
    if plan.get("spark"):
        spark = parts.Spark(spark_rows(plan["spark"], director, times), len(times) / rate)
    for number, time in enumerate(times):
        shown_at = director.scene_time(time)
        whole = math.floor(shown_at * fps)
        scene.frame_set(whole, subframe=shown_at * fps - whole)
        director.aim(time)
        crowd.part(plan["camera"][max(0, sum(1 for r in plan["camera"] if r["at"] <= time) - 1)], director.camera.matrix_world.translation)
        gone = {body for body in crowd.gone}
        crowd.part({}, None)
        bpy.context.view_layer.update()
        graph = bpy.context.evaluated_depsgraph_get()
        for moving, _ in units:
            moving.record(graph)
            hidden.setdefault(moving.name, []).append(bool(gone & set(moving.things)) or unseen(plan, moving.name, start + shown_at))
        matrix, lens = director.camera.matrix_world.copy(), director.camera.data
        axes = matrix.to_3x3().normalized()
        camera_rows.append({"place": list(matrix.translation), "right": list(axes.col[0]), "up": list(axes.col[1]), "ahead": list(-axes.col[2]),
                            "fov": math.degrees(lens.angle), "focus": lens.dof.focus_distance if lens.dof.use_dof else None,
                            "fstop": lens.dof.aperture_fstop if lens.dof.use_dof else None})
        around = [np.array(director.place(n, time)) for n in names] or [np.array(matrix.translation)]
        missing = {row["id"] for name, row in plan.get("unseen", {}).items() if unseen(plan, name, start + shown_at)}
        pieces, patches = show.at(shown_at, matrix, False, around, OWN if eyes else 0, missing) if show else ([], np.zeros((0, 7)))
        lamp_rows.append(parts.lamps(patches, [np.array(director.place(n, time)) for n in lit]) if lit else np.zeros((0, 7)))
        if spark:
            pieces = pieces + spark.draws(number / rate, np.array(axes.col[0]), np.array(axes.col[1]))
        frames.append((f"fx_{number:04d}", pieces))
        seen[number] = {name: director.on_screen(name) for name in director.roots}
        crowded.append({name: director.where(name) for name in director.everybody()})
        if number % 20 == 0:
            print(f"BAKED {number + 1}/{len(times)}, {len(pieces)} effect draws", flush=True)
    parts.write_glb(out / "effects.glb", frames)
    near = [] if alone or not people else [o for o in scene.objects if o.type == "MESH" and o.name.startswith(PROPS)]
    props = [(f"prop_{k:02d}", still(o, stock, True, graph)) for k, o in enumerate(near)]
    props = [(n, rows) for n, rows in props if rows and max(np.ptp(r["position"], 0).max() for r in rows) > .05]
    if props:
        parts.write_glb(out / "props.glb", props)
    scratch, bodies = Path(bpy.app.tempdir) / "bodies", {}
    scratch.mkdir(exist_ok=True)
    for k, (moving, _) in enumerate(units):
        file = f"body_{k:02d}"
        used = moving.write(out / f"{file}.abc", rate, scratch)
        if used:
            bodies[file] = {"who": moving.name, "materials": used, "hidden": hidden[moving.name]}
        moving.rows.clear()
    (out / "shot.json").write_text(json.dumps({
        "fps": rate, "count": len(times), "size": plan.get("size", FRAME), "camera": camera_rows, "lamps": parts.smooth(np.array(lamp_rows), 5).tolist(),
        "spark": [[*spark.place([k / rate])[0], spark.size(k / rate)] for k in range(len(times))] if spark else None,
        "bodies": bodies, "stage": bool(alone), "look": plan.get("unreal", {}),
        "ground": film_look.GROUND, "middle": list(director.place(sorted(names)[0], times[len(times) // 2])) if names else camera_rows[0]["place"]}))
    (out / "seen-0of1.json").write_text(json.dumps(seen))
    gone = {body["who"]: body["hidden"] for body in bodies.values()}
    (out / "people.json").write_text(json.dumps({"rows": crowded, "hidden": {n: gone[n] for n in gone if any(gone[n])}}))
    print("EFFECTS", json.dumps({"failed": show.failed, "unknown": sorted(show.player.unknown)}) if show else "none")
    print(f"DONE {len(times)} pictures, {len(bodies)} bodies", flush=True)


if __name__ == "__main__":
    main(sys.argv)

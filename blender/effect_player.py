"""Show an effects folder (aov/scene/effect_export.py) in the open Blender scene, on every frame it is asked for.

    import effect_player
    show = effect_player.install(bpy.context.scene, "clip.vfx")        # adds a frame-change handler
    show.update(scene)                                                 # or by hand after moving the time

The game's fragment shaders become shader nodes and its blend states a mix of emission and coloured transparency.
Colours are the game's own (gamma) numbers: call use_game_colours(scene) so textures and picture are left as they are.
"""
from pathlib import Path
import sys

import bpy
from mathutils import Vector
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from aov.scene.effect_runtime import Camera, EffectPlayer
try:
    from body_light import light_bodies
except ImportError:                       # inside a saved project, whose surfaces are already built
    light_bodies = int

ONE = {"add": "ADD", "sub": "SUBTRACT", "mul": "MULTIPLY", "div": "DIVIDE", "min": "MINIMUM", "max": "MAXIMUM", "pow": "POWER",
       "mod": "FLOORED_MODULO", "abs": "ABSOLUTE", "floor": "FLOOR", "ceil": "CEIL", "fract": "FRACT", "sqrt": "SQRT",
       "exp": "EXPONENT", "sin": "SINE", "cos": "COSINE", "tan": "TANGENT", "asin": "ARCSINE", "acos": "ARCCOSINE",
       "atan": "ARCTANGENT", "atan2": "ARCTAN2", "sign": "SIGN", "round": "ROUND", "trunc": "TRUNC", "lt": "LESS_THAN",
       "and": "MULTIPLY", "or": "MAXIMUM"}
PLAIN = {"white": 1.0, "black": 0.0, "gray": .5, "grey": .5, "bump": .5}
FRONT = 0.2                               # share of its distance at which an effect that ignores depth is drawn
FRONT_LENS = 0.9                          # the same under depth of field, where being near would blur it
SKY = (.20, .30, .38, 1), (.04, .07, .15, 1)     # at the horizon and above
NEAR = 1.0                                # effects are sorted by an origin just in front of the camera, after the map


def use_game_colours(scene):
    """Textures and picture keep the numbers the game works with (it blends in gamma space)."""
    for image in bpy.data.images:
        if image.source == "FILE":
            image.colorspace_settings.name = "Non-Color"
    light_bodies()
    scene.view_settings.view_transform = "Raw"
    scene.view_settings.look = "None"


def add_sky(scene):
    """A dusk sky for low cameras. It is ours, the game has none; it is only seen and lights nothing."""
    world = scene.world = bpy.data.worlds.new("Sky")
    world.use_nodes = True
    tree = world.node_tree
    back = tree.nodes["Background"]
    place, height, ramp, seen = (tree.nodes.new(f"ShaderNode{k}") for k in ("TexCoord", "SeparateXYZ", "ValToRGB", "LightPath"))
    ramp.color_ramp.elements[0].color, ramp.color_ramp.elements[1].color = SKY
    ramp.color_ramp.elements[1].position = .5
    tree.links.new(place.outputs["Generated"], height.inputs[0])
    tree.links.new(height.outputs["Z"], ramp.inputs[0])
    tree.links.new(ramp.outputs[0], back.inputs[0])
    tree.links.new(seen.outputs["Is Camera Ray"], back.inputs[1])


def prepare_pictures(scene):
    """The sky, depth of field that also reaches the effects, and no trace of this computer in the pictures."""
    add_sky(scene)
    # Effects are see-through and leave no depth, so a blur made afterwards gives them the background's. Moving the
    # camera over the lens between samples blurs everything by its own distance.
    scene.eevee.use_bokeh_jittered = True
    scene.eevee.bokeh_max_size = 0
    scene.eevee.use_shadows = False                      # there is no lamp, yet preparing its shadows takes half the time
    scene.render.metadata_input = "SCENE"
    for name in dir(scene.render):
        if name.startswith("use_stamp_"):
            setattr(scene.render, name, False)


class Nodes:
    """Writes arithmetic into a node tree; values are numbers or sockets."""

    def __init__(self, tree):
        self.tree = tree

    def math(self, operation, *values):
        if operation in ("MULTIPLY", "ADD", "SUBTRACT") and all(isinstance(v, float) for v in values):
            a, b = values
            return a * b if operation == "MULTIPLY" else a + b if operation == "ADD" else a - b
        if operation == "MULTIPLY":
            if 0.0 in [v for v in values if isinstance(v, float)]:
                return 0.0
            for a, b in (values, values[::-1]):
                if isinstance(a, float) and a == 1.0:
                    return b
        if operation == "ADD":
            for a, b in (values, values[::-1]):
                if isinstance(a, float) and a == 0.0:
                    return b
        node = self.tree.nodes.new("ShaderNodeMath")
        node.operation = operation
        for socket, value in zip(node.inputs, values):
            self.set(socket, value)
        return node.outputs[0]

    def set(self, socket, value):
        if isinstance(value, float):
            socket.default_value = value
        else:
            self.tree.links.new(value, socket)

    def colour(self, values):
        node = self.tree.nodes.new("ShaderNodeCombineColor")
        for socket, value in zip(node.inputs, values):
            self.set(socket, value)
        return node.outputs[0]


def build_material(number, row, player, images, light_share=1.0):
    """light_share: how much of the light stays that effects add to what is behind them; many on one spot are a white hole otherwise."""
    material = bpy.data.materials.new(f"effect {number} {row['name']}")
    material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    n, values, textures, attributes = Nodes(tree), [], {}, {}

    def attribute(k):
        block = k // 4
        if block not in attributes:
            node = tree.nodes.new("ShaderNodeAttribute")
            node.attribute_name = f"v{block}"
            split = tree.nodes.new("ShaderNodeSeparateColor")
            tree.links.new(node.outputs["Color"], split.inputs[0])
            attributes[block] = (*split.outputs, node.outputs["Alpha"])
        return attributes[block][k % 4]

    def texture(sampler, u, v, channel):
        source = row["samplers"][sampler]
        if source not in images:
            return PLAIN.get(source, 1.0) if channel < 3 else 0.0 if source == "black" else 1.0
        key = sampler, str(u), str(v)
        if key not in textures:
            place = tree.nodes.new("ShaderNodeCombineXYZ")
            n.set(place.inputs[0], u)
            n.set(place.inputs[1], v)
            node = tree.nodes.new("ShaderNodeTexImage")
            node.image = images[source]
            info = player.data["textures"][source]
            node.extension = {0: "REPEAT", 1: "EXTEND", 2: "MIRROR"}.get(info["wrap"][0], "REPEAT")
            node.interpolation = "Closest" if info["point"] else "Linear"
            tree.links.new(place.outputs[0], node.inputs[0])
            split = tree.nodes.new("ShaderNodeSeparateColor")
            tree.links.new(node.outputs["Color"], split.inputs[0])
            textures[key] = (*split.outputs, node.outputs["Alpha"])
        return textures[key][channel]
    for op, *args in row["fragment"]:
        if op == "const":
            value = float(args[0])
        elif op == "attribute":
            value = attribute(args[0])
        elif op == "tex":
            value = texture(args[0], values[args[1]], values[args[2]], args[3])
        else:
            a = [values[k] for k in args]
            if op in ONE:
                value = n.math(ONE[op], *a)
            elif op == "neg":
                value = n.math("MULTIPLY", a[0], -1.0)
            elif op == "exp2":
                value = n.math("POWER", 2.0, a[0])
            elif op == "log2":
                value = n.math("LOGARITHM", a[0], 2.0)
            elif op == "log":
                value = n.math("LOGARITHM", a[0], 2.718281828)
            elif op == "le":
                value = n.math("SUBTRACT", 1.0, n.math("GREATER_THAN", a[0], a[1]))
            elif op in ("eq", "ne"):
                node = n.math("COMPARE", a[0], a[1])
                node.node.inputs[2].default_value = 1e-6
                value = node if op == "eq" else n.math("SUBTRACT", 1.0, node)
            elif op == "not":
                value = n.math("SUBTRACT", 1.0, a[0])
            elif op == "select":
                value = n.math("ADD", n.math("MULTIPLY", a[1], a[0]),
                               n.math("MULTIPLY", a[2], n.math("SUBTRACT", 1.0, a[0])))
            else:
                raise ValueError(f"no node for {op}")
        values.append(value)

    def clamp(value):
        return min(max(value, 0.0), 1.0) if isinstance(value, float) else n.math("MINIMUM", n.math("MAXIMUM", value, 0.0), 1.0)
    *rgba, discard = [values[k] for k in row["outputs"]]
    *colour, alpha = [clamp(v) for v in rgba]
    state = {k: int(round(v)) if not isinstance(v, str) else 0 for k, v in row["state"].items()}
    source, target = state["src"], state["dst"]

    def factor(kind, c):
        if kind in (3, 5):
            return c if kind == 3 else alpha
        if kind in (6, 10):
            return n.math("SUBTRACT", 1.0, c if kind == 6 else alpha)
        return {0: 0.0, 1: 1.0, 7: 1.0, 8: 0.0, 9: alpha}.get(kind, 0.0)
    light, through = [], []
    for c in colour:
        light.append(0.0 if source == 2 else c if source == 4 else n.math("MULTIPLY", c, factor(source, c)))
        passing = factor(target, c)
        if source == 2:
            passing = n.math("ADD", passing, c)
        elif source == 4:
            passing = n.math("SUBTRACT", passing, c)
        through.append(passing)
        if light_share != 1 and target in (1, 7):
            light[-1] = n.math("MULTIPLY", light[-1], float(light_share))
    if not (isinstance(discard, float) and discard == 0.0):
        keep = n.math("SUBTRACT", 1.0, discard) if not isinstance(discard, float) else 1.0 - discard
        light = [n.math("MULTIPLY", v, keep) for v in light]
        through = [n.math("SUBTRACT", 1.0, n.math("MULTIPLY", keep, n.math("SUBTRACT", 1.0, v))) for v in through]
    glow, clear, add, out = (tree.nodes.new(f"ShaderNode{k}") for k in ("Emission", "BsdfTransparent", "AddShader", "OutputMaterial"))
    tree.links.new(n.colour(light), glow.inputs[0])
    tree.links.new(n.colour(through), clear.inputs[0])
    tree.links.new(glow.outputs[0], add.inputs[0])
    tree.links.new(clear.outputs[0], add.inputs[1])
    tree.links.new(add.outputs[0], out.inputs[0])
    material.surface_render_method = "BLENDED"
    material.use_transparency_overlap = True
    material.use_backface_culling = state["cull"] == 2
    return material


class EffectShow:
    def __init__(self, scene, folder, eye=None, light=1.0):
        """eye() -> (world matrix, is it orthographic) of whoever looks, or None for the scene's camera."""
        self.eye = eye or (lambda: None)
        self.player, self.folder, self.light = EffectPlayer(folder), Path(folder), light
        self.images, self.materials, self.pool, self.failed = {}, {}, {}, {}
        for key in self.player.data["textures"]:
            image = bpy.data.images.load(str(self.folder / "textures" / f"{key}.png"))
            image.colorspace_settings.name = "Non-Color"
            image.alpha_mode = "CHANNEL_PACKED"
            self.images[key] = image
        self.collection = bpy.data.collections.new("Game effects")
        scene.collection.children.link(self.collection)

    def material(self, number):
        if number not in self.materials:
            row = self.player.materials[number]
            try:
                self.materials[number] = build_material(number, row, self.player, self.images, self.light)
            except (ValueError, KeyError) as exc:
                self.failed[row["name"]] = str(exc)
                self.materials[number] = None
        return self.materials[number]

    def camera(self, scene, graph=None):
        """While an animation renders only the render's own graph has the camera of this frame; the original stays behind."""
        seen = scene.camera.evaluated_get(graph) if graph else scene.camera
        matrix, self.flat = self.eye() or (seen.matrix_world, seen.data.type == "ORTHO")
        turn = lambda v: np.array([v[0], v[2], v[1]], float)
        axes = matrix.to_3x3().normalized()
        return Camera(turn(matrix.translation), turn(axes.col[0]), turn(axes.col[1]), -turn(axes.col[2]))

    def update(self, scene, time=None, graph=None):
        if time is None:
            time = scene.frame_current_final / (scene.render.fps / scene.render.fps_base)
        camera = self.camera(scene, graph)
        used = {}
        front = FRONT_LENS if scene.camera and scene.camera.data.dof.use_dof else FRONT
        draws = self.player.draws(time, camera)
        eye, ahead = camera.position[[0, 2, 1]], camera.forward[[0, 2, 1]]
        for rank, draw in enumerate(draws):
            material = self.material(draw.material)
            if material is None:
                continue
            slot = used[draw.material] = used.get(draw.material, -1) + 1
            thing = self.thing(draw.material, slot, material)
            origin = eye + ahead * (NEAR + .002 * (len(draws) - rank))
            thing.location = Vector(origin)
            points = draw.position[:, [0, 2, 1]]
            if self.player.materials[draw.material]["state"]["ztest"] == 8:       # drawn over whatever stands in front
                points = eye + (points - eye) * front if not self.flat else points - ahead * 12
            fill(thing.data, points - origin, draw.triangles[:, ::-1], draw.attributes)
            thing.hide_render = thing.hide_viewport = False
        for (number, slot), thing in self.pool.items():
            if slot > used.get(number, -1):
                thing.hide_render = thing.hide_viewport = True
        return len(draws)

    def thing(self, number, slot, material):
        if (number, slot) not in self.pool:
            mesh = bpy.data.meshes.new(material.name)
            mesh.materials.append(material)
            thing = bpy.data.objects.new(material.name, mesh)
            thing.visible_shadow = False
            self.collection.objects.link(thing)
            self.pool[number, slot] = thing
        return self.pool[number, slot]


def fill(mesh, points, triangles, attributes):
    mesh.clear_geometry()
    mesh.vertices.add(len(points))
    mesh.vertices.foreach_set("co", np.ascontiguousarray(points, np.float32).ravel())
    mesh.loops.add(triangles.size)
    mesh.loops.foreach_set("vertex_index", np.ascontiguousarray(triangles, np.int32).ravel())
    mesh.polygons.add(len(triangles))
    mesh.polygons.foreach_set("loop_start", np.arange(0, triangles.size, 3, dtype=np.int32))
    for block in range(0, attributes.shape[1], 4):
        table = np.zeros((len(points), 4), np.float32)
        part = attributes[:, block:block + 4]
        table[:, :part.shape[1]] = part
        mesh.attributes.new(f"v{block // 4}", "FLOAT_COLOR", "POINT").data.foreach_set("color", table.ravel())
    mesh.update()


def install(scene, folder):
    show = EffectShow(scene, folder)

    def on_frame(changed, graph=None):
        if changed == scene:
            show.update(scene, graph=graph)
    bpy.app.handlers.frame_change_post.append(on_frame)
    show.update(scene)
    return show

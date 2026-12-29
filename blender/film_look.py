"""What makes a clip look filmed instead of played: haze, a wet river, shadows on the ground, a camera that stays out of walls.

    look = plan["look"]      {"haze": .02, "haze_from": 9, "haze_color": [.10, .17, .25], "mist": .35, "shadows": .5, "river": .35, "sky": [.7, .8, .9]}
    film_look.dress(scene, look)            once, after the effects' colours are set
    walls = film_look.Walls(scene)          walls.free(target, camera), walls.lift(camera), walls.outside(head, eye)

All of it is ours. The game has no haze, no reflections and other shadows; leave "look" out of the plan for its own picture.
"""
import math

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

GROUND = .2                               # height of the ground on the whole map
LIGHT = Vector((.45, .55, -1.0))          # the way the shadows fall: away from body_light.KEY


def map_meshes(scene):
    top = scene.objects.get("Map art scene")
    parts = [o for o in top.children_recursive if o.type == "MESH"] if top else []
    return parts + [o for o in scene.objects if o.type == "MESH" and o.name.startswith(("Tower_", "Crystal_"))]


def way(root, seconds, fps):
    """Where a body's root is at these times (world, map units)."""
    curves = {}
    if root.animation_data and root.animation_data.action:
        for layer in root.animation_data.action.layers:
            for strip in layer.strips:
                bag = strip.channelbag(root.animation_data.action_slot)
                curves.update({c.array_index: c for c in (bag.fcurves if bag else ()) if c.data_path == "location"})
    return [Vector([curves[k].evaluate(t * fps) if k in curves else root.location[k] for k in range(3)]) for t in seconds]


def trim(scene, names, seconds, fps, reach):
    """Remove what stays farther than reach from everybody named: a picture then takes a fraction of the time."""
    roots = {o.name.split(" tracking root")[0]: o for o in scene.objects if " tracking root" in o.name}
    spots = [p.to_2d() for name in names for p in way(roots[name], seconds, fps)]
    near = lambda place, size: min((place.to_2d() - s).length for s in spots) - size < reach
    gone = {o for o in scene.objects if o.name.startswith("Icosphere") and o.parent is None}
    for name, root in roots.items():
        if name not in names and not any(near(p, 0) for p in way(root, seconds, fps)):
            gone |= {root, *root.children_recursive}
    for part in map_meshes(scene):
        corners = [part.matrix_world @ Vector(c) for c in part.bound_box]
        middle = sum(corners, Vector()) / 8
        if not near(middle, max((c - middle).to_2d().length for c in corners)):
            gone.add(part)
    bpy.data.batch_remove(gone)
    return len(gone)


def leave_alone(scene, names):
    """Nothing but these heroes, on a transparent ground."""
    keep = set()
    for root in [o for o in scene.objects if o.name.split(" tracking root")[0] in names and " tracking root" in o.name]:
        keep |= {root, *root.children_recursive}
        while root.parent:
            root = root.parent
            keep.add(root)
    for thing in scene.objects:
        if thing not in keep and thing.type != "CAMERA":
            thing.hide_render = True
    scene.render.film_transparent = True


def dress(scene, look):
    if look.get("sky"):
        for node in scene.world.node_tree.nodes if scene.world and scene.world.node_tree else ():
            if node.type == "BACKGROUND":
                for link in list(node.inputs["Color"].links):
                    scene.world.node_tree.links.remove(link)
                node.inputs["Color"].default_value = (*look["sky"], 1)
    if look.get("river"):
        wet_river(scene, look["river"])
    if look.get("haze") or look.get("mist"):
        haze(look)
    if look.get("shadows"):
        shadows(scene, look["shadows"])


# --- air
def haze(look):
    """Every surface fades into the colour of the air with its distance, and more so close to the ground."""
    group = bpy.data.node_groups.new("Haze", "ShaderNodeTree")
    for kind, name, way in (("NodeSocketColor", "Color", "INPUT"), ("NodeSocketColor", "Color", "OUTPUT")):
        group.interface.new_socket(name, in_out=way, socket_type=kind)
    nodes, links = group.nodes, group.links
    entry, leave = nodes.new("NodeGroupInput"), nodes.new("NodeGroupOutput")

    def math_node(kind, a, b=None, clamp=False):
        node = nodes.new("ShaderNodeMath")
        node.operation, node.use_clamp = kind, clamp
        for slot, value in zip(node.inputs, (a, b)):
            if isinstance(value, (int, float)):
                slot.default_value = value
            elif value is not None:
                links.new(value, slot)
        return node.outputs[0]
    far = math_node("MAXIMUM", math_node("SUBTRACT", nodes.new("ShaderNodeCameraData").outputs["View Distance"], look.get("haze_from", 8)), 0.0)
    split = nodes.new("ShaderNodeSeparateXYZ")
    links.new(nodes.new("ShaderNodeNewGeometry").outputs["Position"], split.inputs[0])
    low = math_node("EXPONENT", math_node("MULTIPLY", math_node("MAXIMUM", split.outputs["Z"], 0.0), -1.1))
    thick = math_node("ADD", look.get("haze", .02), math_node("MULTIPLY", low, look.get("mist", 0) * .06))
    clear = math_node("EXPONENT", math_node("MULTIPLY", math_node("MULTIPLY", far, thick), -1.0))
    mix = nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    links.new(clear, mix.inputs[0])
    mix.inputs[6].default_value = (*look.get("haze_color", (.10, .17, .25)), 1)
    links.new(entry.outputs[0], mix.inputs[7])
    links.new(mix.outputs[2], leave.inputs[0])
    for material in bpy.data.materials:
        tree = material.node_tree
        if tree is None or material.name.startswith("effect "):
            continue
        for glow in [n for n in tree.nodes if n.type == "EMISSION"]:
            air = tree.nodes.new("ShaderNodeGroup")
            air.node_tree = group
            slot = glow.inputs["Color"]
            if slot.is_linked:
                tree.links.new(slot.links[0].from_socket, air.inputs[0])
            else:
                air.inputs[0].default_value = slot.default_value
            tree.links.new(air.outputs[0], slot)


def wet_river(scene, share):
    """The river mirrors what stands in the picture (screen-space reflections), broken by small waves that drift."""
    scene.eevee.use_raytracing = True
    scene.eevee.ray_tracing_options.resolution_scale = "2"
    for material in bpy.data.materials:
        if "River" not in material.name or material.node_tree is None:
            continue
        tree = material.node_tree
        output = next(n for n in tree.nodes if n.type == "OUTPUT_MATERIAL")
        if not output.inputs["Surface"].is_linked:
            continue
        old = output.inputs["Surface"].links[0].from_socket
        place, wave, bump, gloss, rim, amount, mix = (tree.nodes.new(f"ShaderNode{k}") for k in (
            "NewGeometry", "TexNoise", "Bump", "BsdfGlossy", "Fresnel", "Math", "MixShader"))
        wave.noise_dimensions = "4D"
        wave.inputs["Scale"].default_value, wave.inputs["Detail"].default_value = 1.6, 3
        drive = wave.inputs["W"].driver_add("default_value").driver
        drive.expression = "frame / 90"
        bump.inputs["Strength"].default_value, bump.inputs["Distance"].default_value = .25, .12
        gloss.inputs["Roughness"].default_value = .12
        rim.inputs["IOR"].default_value = 1.33
        amount.operation, amount.use_clamp = "MULTIPLY_ADD", True
        amount.inputs[1].default_value, amount.inputs[2].default_value = 1.0, share * .35
        for a, b in ((place.outputs["Position"], wave.inputs["Vector"]), (wave.outputs[0], bump.inputs["Height"]),
                     (bump.outputs[0], gloss.inputs["Normal"]), (bump.outputs[0], rim.inputs["Normal"]), (rim.outputs[0], amount.inputs[0]),
                     (amount.outputs[0], mix.inputs[0]), (old, mix.inputs[1]), (gloss.outputs[0], mix.inputs[2]), (mix.outputs[0], output.inputs["Surface"])):
            tree.links.new(a, b)


# --- shadows
def shadows(scene, strength):
    """Under every moving body lies a copy of it, flattened along the light: what the game itself does on phones."""
    dark = bpy.data.materials.new("Ground shadow")
    dark.use_nodes = True
    tree = dark.node_tree
    tree.nodes.clear()
    clear, out = tree.nodes.new("ShaderNodeBsdfTransparent"), tree.nodes.new("ShaderNodeOutputMaterial")
    clear.inputs[0].default_value = (1 - strength, 1 - strength * .92, 1 - strength * .8, 1)
    tree.links.new(clear.outputs[0], out.inputs[0])
    dark.surface_render_method = "BLENDED"
    dark.use_transparency_overlap = False
    flat = flatten(dark)
    home = bpy.data.collections.new("Ground shadows")
    scene.collection.children.link(home)
    for root in [o for o in scene.objects if o.name.endswith("tracking root")]:
        for body in [o for o in root.children_recursive if o.type == "MESH" and any(m.type == "ARMATURE" for m in o.modifiers)]:
            copy = body.copy()                           # shares the mesh and the bones
            copy.name = f"{body.name} shadow"
            copy.modifiers.new("Flat", "NODES").node_group = flat
            home.objects.link(copy)


def flatten(material):
    group = bpy.data.node_groups.new("Flat shadow", "GeometryNodeTree")
    for way in ("INPUT", "OUTPUT"):
        group.interface.new_socket("Geometry", in_out=way, socket_type="NodeSocketGeometry")
    new, link = group.nodes.new, group.links.new
    entry, leave, me, where, place = (new(k) for k in ("NodeGroupInput", "NodeGroupOutput", "GeometryNodeSelfObject", "GeometryNodeObjectInfo", "GeometryNodeInputPosition"))
    link(me.outputs[0], where.inputs["Object"])
    world, back, undo = new("FunctionNodeTransformPoint"), new("FunctionNodeTransformPoint"), new("FunctionNodeInvertMatrix")
    link(place.outputs[0], world.inputs["Vector"])
    link(where.outputs["Transform"], world.inputs["Transform"])
    link(where.outputs["Transform"], undo.inputs[0])
    split, down, slide, add, put, paint = (new(k) for k in ("ShaderNodeSeparateXYZ", "ShaderNodeMath", "ShaderNodeVectorMath", "ShaderNodeVectorMath",
                                                            "GeometryNodeSetPosition", "GeometryNodeSetMaterial"))
    link(world.outputs[0], split.inputs[0])
    down.operation = "SUBTRACT"
    link(split.outputs["Z"], down.inputs[0])
    down.inputs[1].default_value = GROUND + .04
    slide.operation = "SCALE"
    slide.inputs[0].default_value = LIGHT / -LIGHT.z
    link(down.outputs[0], slide.inputs["Scale"])
    add.operation = "ADD"
    link(world.outputs[0], add.inputs[0])
    link(slide.outputs[0], add.inputs[1])
    link(add.outputs[0], back.inputs["Vector"])
    link(undo.outputs[0], back.inputs["Transform"])
    link(entry.outputs[0], put.inputs["Geometry"])
    link(back.outputs[0], put.inputs["Position"])
    link(put.outputs[0], paint.inputs["Geometry"])
    paint.inputs["Material"].default_value = material
    link(paint.outputs[0], leave.inputs[0])
    return group


# --- walls
class Walls:
    """The map as something a camera can bump into."""
    ROOM = .35                            # a camera keeps this far from everything
    BODY = 1.6                            # walls this close to the one looked at are not in the way

    def __init__(self, scene):
        points, faces = [], []
        for part in map_meshes(scene):
            if "River" in part.name or "Fog" in part.name:
                continue
            first, matrix = len(points), part.matrix_world
            points += [matrix @ v.co for v in part.data.vertices]
            faces += [[first + v for v in p.vertices] for p in part.data.polygons]
        self.tree = BVHTree.FromPolygons(points, faces) if faces else None

    def free(self, target, camera):
        """How much of the way from the target to the camera is free, 0..1."""
        way = camera - target
        skip = min(self.BODY, way.length * .5)           # somebody may lean on a tower or stand in its foot
        hit = self.tree and self.tree.ray_cast(target + way.normalized() * skip, way.normalized(), way.length - skip + self.ROOM)
        return 1.0 if not hit or hit[0] is None else max((skip + hit[3] - self.ROOM) / way.length, .25)

    def lift(self, camera):
        """The camera, raised out of the ground."""
        hit = self.tree and self.tree.ray_cast(camera + Vector((0, 0, 1.2)), Vector((0, 0, -1)), 1.2 + self.ROOM)
        return camera if not hit or hit[0] is None else Vector((camera.x, camera.y, hit[0].z + self.ROOM))

    def outside(self, head, eye):
        """Eyes that would look out of a rock are drawn back into the head and pushed off the nearest wall."""
        if not self.tree:
            return eye
        way = eye - head
        hit = self.tree.ray_cast(head, way.normalized(), way.length + .2) if way.length > 1e-4 else (None,) * 4
        if hit[0] is not None:
            eye = head + way.normalized() * max(hit[3] - .2, 0)
        near = self.tree.find_nearest(eye, self.ROOM)
        if near[0] is not None and near[3] > 1e-4:
            eye = near[0] + (eye - near[0]).normalized() * self.ROOM
        return eye

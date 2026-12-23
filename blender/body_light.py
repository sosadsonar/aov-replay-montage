"""Light for the hero-screen models, whose textures (unlike a match's) carry no painted light.

The game lights them with its own surface shader and a studio environment. This is a stand-in in the same gamma numbers
the rest of the picture uses: a warm key light, some light from the viewer and cool shade over the normal map, a highlight from the roughness and
metal map, and a thin rim. The key comes from the side the map's painted shadows suggest and does not move.
"""
import bpy
from mathutils import Vector

KEY = Vector((-.45, -.55, .75)).normalized()             # towards the light, Blender axes
SHADE, LIT = (.70, .67, .73), (1.12, 1.07, 1.01)
RIM = .16


def light_bodies():
    """Rebuild every imported surface that has a normal map; returns how many."""
    done = 0
    for material in bpy.data.materials:
        tree = material.node_tree
        if tree is None or material.get("aov_lit"):
            continue
        surface = next((n for n in tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if surface is None or not surface.inputs["Normal"].is_linked:
            continue
        rebuild(tree, surface)
        material["aov_lit"] = True
        done += 1
    return done


def rebuild(tree, surface):
    nodes, links = tree.nodes, tree.links

    def source(name, blank):
        link = surface.inputs[name].links
        if link:
            return link[0].from_socket
        value = nodes.new("ShaderNodeValue")
        value.outputs[0].default_value = blank
        return value.outputs[0]

    def math(kind, a, b=None, clamp=False):
        node = nodes.new("ShaderNodeMath")
        node.operation, node.use_clamp = kind, clamp
        for slot, value in zip(node.inputs, (a, b)):
            if value is None:
                continue
            if isinstance(value, (int, float)):
                slot.default_value = value
            else:
                links.new(value, slot)
        return node.outputs[0]

    def dot(a, b):
        node = nodes.new("ShaderNodeVectorMath")
        node.operation = "DOT_PRODUCT"
        for slot, value in zip(node.inputs, (a, b)):
            if isinstance(value, Vector):
                slot.default_value = value
            else:
                links.new(value, slot)
        return node.outputs["Value"]

    def mix(kind, share, a, b):
        node = nodes.new("ShaderNodeMix")
        node.data_type, node.blend_type, node.clamp_result = "RGBA", kind, False
        for slot, value in zip((node.inputs[0], node.inputs[6], node.inputs[7]), (share, a, b)):
            if isinstance(value, (int, float)):
                slot.default_value = value
            elif isinstance(value, tuple):
                slot.default_value = (*value, 1)
            else:
                links.new(value, slot)
        return node.outputs[2]
    colour = source("Base Color", .7)
    rough, metal = source("Roughness", .8), source("Metallic", 0)
    normal = surface.inputs["Normal"].links[0].from_socket
    view = nodes.new("ShaderNodeNewGeometry").outputs["Incoming"]
    facing = math("ADD", math("MULTIPLY", dot(normal, KEY), .27), math("ADD", math("MULTIPLY", dot(normal, view), .33), .34))
    ramp = nodes.new("ShaderNodeMapRange")
    ramp.interpolation_type = "SMOOTHSTEP"
    ramp.inputs["From Min"].default_value, ramp.inputs["From Max"].default_value = .18, .82
    links.new(facing, ramp.inputs["Value"])
    lit = mix("MULTIPLY", 1.0, colour, mix("MIX", ramp.outputs["Result"], SHADE, LIT))
    # highlight: the half way vector of view and key, sharper the smoother the surface
    half = nodes.new("ShaderNodeVectorMath")
    half.operation = "ADD"
    links.new(view, half.inputs[0])
    half.inputs[1].default_value = KEY
    unit = nodes.new("ShaderNodeVectorMath")
    unit.operation = "NORMALIZE"
    links.new(half.outputs[0], unit.inputs[0])
    smooth = math("SUBTRACT", 1.0, rough, True)
    power = math("ADD", math("MULTIPLY", math("MULTIPLY", smooth, smooth), 60), 6)
    shine = math("POWER", math("MAXIMUM", dot(normal, unit.outputs[0]), 0.0), power)
    shine = math("MULTIPLY", shine, math("MULTIPLY", smooth, math("ADD", math("MULTIPLY", metal, .9), .25)))
    lit = mix("ADD", shine, lit, mix("MIX", metal, (1, 1, 1), colour))
    edge = math("POWER", math("SUBTRACT", 1.0, math("ABSOLUTE", dot(normal, view)), True), 3.0)
    lit = mix("ADD", math("MULTIPLY", edge, RIM), lit, (.75, .85, 1.0))
    glow = nodes.new("ShaderNodeEmission")
    links.new(lit, glow.inputs["Color"])
    output = next(n for n in nodes if n.type == "OUTPUT_MATERIAL")
    links.new(glow.outputs[0], output.inputs["Surface"])
    nodes.remove(surface)

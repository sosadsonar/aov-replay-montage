"""Runs inside the Unreal editor: brings baked shots in, lights them, renders them. Started by aov/scene/film_unreal.py.

The environment variable AOV_UNREAL_JOB names a JSON file:
    {"stock": dir, "shots": [{"name", "folder", "out"}], "size": [w, h], "samples": 8, "step": 1, "render": true, "report": file}
Everything lands under /Game/AoV: Pictures, Parents (the materials' graphs), Materials (instances), Map, Shots/<name> with a Level and a
Sequence that open and play in the editor like any other. What is there already and has not changed is used again.
Only the stock Python plugins are needed. Written for 5.9; names that older 5.x versions lack are asked for with put().
"""
import hashlib
import inspect
import json
import math
import os
from pathlib import Path
import time
import traceback

import unreal

HOME = "/Game/AoV"
assets, library, build = unreal.AssetToolsHelpers.get_asset_tools(), unreal.EditorAssetLibrary, unreal.MaterialEditingLibrary
actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
levels = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
NOTES = []
OPEN = 1.8                                # the scripts' f-numbers were chosen for Blender's blur; the same number is softer here
EDGE = 10                                 # pictures that tracks reach beyond a shot: blur and warming up look there


def note(text):
    unreal.log(f"AOV {text}")
    NOTES.append(text)


def put(thing, **values):
    """Sets properties; one that this version does not know is noted, not fatal."""
    for name, value in values.items():
        try:
            thing.set_editor_property(name, value)
        except Exception as problem:                     # noqa: BLE001 (Unreal raises plain Exception)
            line = f"{type(thing).__name__}.{name}: {str(problem).splitlines()[0][:140]}"
            if line not in NOTES:
                note(line)
    return thing


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def place(v):
    """Blender's metres to Unreal's centimetres."""
    return unreal.Vector(v[0] * 100, -v[1] * 100, v[2] * 100)


def way(v):
    return unreal.Vector(v[0], -v[1], v[2])


def linear(c, a=1.0):
    return unreal.LinearColor(c[0], c[1], c[2], a)


# --- files into assets
def bring_pictures(stock, names):
    folder, todo = f"{HOME}/Pictures", [n for n in sorted(names) if not library.does_asset_exist(f"{HOME}/Pictures/{n}")]
    tasks = []
    for name in todo:
        tasks.append(put(unreal.AssetImportTask(), filename=str(stock / "pictures" / f"{name}.png"), destination_path=folder, destination_name=name,
                         automated=True, save=False, replace_existing=True))
    if tasks:
        assets.import_asset_tasks(tasks)
    wraps = {0: unreal.TextureAddress.TA_WRAP, 1: unreal.TextureAddress.TA_CLAMP, 2: unreal.TextureAddress.TA_MIRROR}
    kinds = unreal.TextureCompressionSettings
    for name in todo:
        picture, info = library.load_asset(f"{folder}/{name}"), read(stock / "pictures" / f"{name}.json")
        use = info["use"]
        put(picture, srgb=use == "colour", address_x=wraps[info["wrap"][0]], address_y=wraps[info["wrap"][1]], never_stream=True,
            compression_settings={"colour": kinds.TC_BC7, "mask": kinds.TC_MASKS, "normal": kinds.TC_NORMALMAP, "bump": kinds.TC_NORMALMAP,
                                  "effect": kinds.TC_EDITOR_ICON}.get(use, kinds.TC_DEFAULT))
        if use == "normal":
            put(picture, flip_green_channel=True)
        if info["point"]:
            put(picture, filter=unreal.TextureFilter.TF_NEAREST)
        library.save_loaded_asset(picture, False)
    note(f"pictures: {len(todo)} new of {len(names)}")


def bring_meshes(file, folder, precise=False, solid=True):
    """A GLB as static meshes, without its materials. precise: texture coordinates that are really numbers for a shader."""
    line = unreal.InterchangeGenericAssetsPipeline()
    put(line.get_editor_property("material_pipeline"), import_materials=False)
    put(line.get_editor_property("material_pipeline").get_editor_property("texture_pipeline"), import_textures=False)
    put(line.get_editor_property("mesh_pipeline"), import_skeletal_meshes=False, collision=False,
        generate_lightmap_u_vs=False, build_nanite=False, distance_field_resolution_scale=1.0 if solid else 0.0)
    put(line.get_editor_property("common_meshes_properties"), recompute_normals=False, recompute_tangents=not precise, use_mikk_t_space=False,
        remove_degenerates=False, use_full_precision_u_vs=precise, keep_sections_separate=precise)
    put(line, use_source_name_for_asset=False, asset_type_sub_folders=False, scene_name_sub_folder=False)
    options = unreal.ImportAssetParameters()
    put(options, is_automated=True, replace_existing=True, override_pipelines=[unreal.SoftObjectPath(line.get_path_name())])
    source = unreal.InterchangeManager.create_source_data(str(file))
    unreal.InterchangeManager.get_interchange_manager_scripted().import_asset(folder, source, options)
    found = {}
    for path in library.list_assets(folder, recursive=True):
        thing = library.load_asset(path)
        if isinstance(thing, unreal.StaticMesh):
            found[thing.get_name()] = thing
    return found


PAINTS = {}


def paints(mesh):
    """The stock's materials for the slots that carry their names. They go on the component: changing a mesh's own slots builds it again, a
    second each for an effect with a hundred of them."""
    out = []
    for slot in mesh.get_editor_property("static_materials"):
        name = str(slot.get_editor_property("imported_material_slot_name") or slot.get_editor_property("material_slot_name"))
        if name not in PAINTS:
            PAINTS[name] = library.load_asset(f"{HOME}/Materials/{name}")
            if not PAINTS[name]:
                note(f"no material {name} for {mesh.get_name()}")
        out.append(PAINTS[name])
    return out


def bring_bodies(source, folder, bodies, count):
    """Every body of a shot in one go: an import by itself takes four seconds before it even starts."""
    tasks = []
    for name in bodies:
        settings = unreal.AbcImportSettings()
        put(settings, import_type=unreal.AlembicImportType.GEOMETRY_CACHE)
        put(settings.get_editor_property("material_settings"), create_materials=False, find_materials=False)
        put(settings.get_editor_property("geometry_cache_settings"), flatten_tracks=True, apply_constant_topology_optimizations=True,
            motion_vectors=unreal.AbcGeometryCacheMotionVectorsImport.CALCULATE_MOTION_VECTORS_DURING_IMPORT, compressed_position_precision=.01)
        put(settings.get_editor_property("sampling_settings"), sampling_type=unreal.AlembicSamplingType.PER_FRAME, frame_start=0, frame_end=count - 1)
        put(settings.get_editor_property("normal_generation_settings"), recompute_normals=False)
        put(settings.get_editor_property("conversion_settings"), preset=unreal.AbcConversionPreset.CUSTOM, rotation=unreal.Vector(90, 0, 0),
            scale=unreal.Vector(100, -100, 100), flip_v=True)
        tasks.append(put(unreal.AssetImportTask(), filename=str(source / f"{name}.abc"), destination_path=folder, destination_name=name, automated=True,
                         save=False, replace_existing=True, options=settings))
    if tasks:
        assets.import_asset_tasks(tasks)
    for name, body in bodies.items():
        cache, used = library.load_asset(f"{folder}/{name}"), body["materials"]
        if not isinstance(cache, unreal.GeometryCache):
            raise RuntimeError(f"{name}.abc did not become a geometry cache")
        slots = [str(s) for s in cache.get_editor_property("material_slot_names")]
        wanted = [next((u for u in used if u in s), used[min(k, len(used) - 1)]) for k, s in enumerate(slots or used)]
        put(cache, materials=[library.load_asset(f"{HOME}/Materials/{w}") for w in wanted])


# --- materials
class Graph:
    """Writes a material's graph."""

    def __init__(self, name, **properties):
        path = f"{HOME}/Parents/{name}"
        if library.does_asset_exist(path):               # its instances stay
            self.material = library.load_asset(path)
            build.delete_all_material_expressions(self.material)
        else:
            self.material = assets.create_asset(name, f"{HOME}/Parents", unreal.Material, unreal.MaterialFactoryNew())
        put(self.material, **properties)
        self.row = 0

    def node(self, kind, **properties):
        self.row += 1
        node = build.create_material_expression(self.material, getattr(unreal, f"MaterialExpression{kind}"), -900 + 260 * (self.row % 3), 90 * self.row)
        return put(node, **properties)

    def join(self, source, target, entry="", leave=""):
        if not build.connect_material_expressions(source, leave, target, entry):
            note(f"{self.material.get_name()}: {type(source).__name__} does not fit {entry}")

    def number(self, name, value):
        return self.node("ScalarParameter", parameter_name=name, default_value=value)

    def vector(self, name, value=(0, 0, 0, 0)):
        return self.node("VectorParameter", parameter_name=name, default_value=unreal.LinearColor(*value))

    def mood(self, name):
        """A number all materials of a level share (the parameter collection)."""
        return self.node("CollectionParameter", collection=library.load_asset(f"{HOME}/Mood"), parameter_name=name)

    def picture(self, name, default, normal=False):
        kind = unreal.MaterialSamplerType
        node = self.node("TextureSampleParameter2D", parameter_name=name, texture=library.load_asset(default))
        return put(node, sampler_type=kind.SAMPLERTYPE_NORMAL if normal else kind.SAMPLERTYPE_COLOR)

    def code(self, text, width, **entries):
        """A Custom node; entries: name = expression, or (expression, output)."""
        kind = unreal.CustomMaterialOutputType
        rows = [put(unreal.CustomInput(), input_name=name) for name in entries]
        node = self.node("Custom", code=text, inputs=rows, output_type={1: kind.CMOT_FLOAT1, 2: kind.CMOT_FLOAT2, 3: kind.CMOT_FLOAT3, 4: kind.CMOT_FLOAT4}[width])
        for name, source in entries.items():
            source, leave = source if isinstance(source, tuple) else (source, "")
            self.join(source, node, name, leave)
        return node

    def mask(self, source, channels):
        node = self.node("ComponentMask", **{c: c in channels for c in "rgba"})
        self.join(source, node)
        return node

    def out(self, source, slot, leave=""):
        if not build.connect_material_property(source, leave, getattr(unreal.MaterialProperty, f"MP_{slot}")):
            note(f"{self.material.get_name()}: nothing arrives at {slot}")

    def done(self):
        build.recompile_material(self.material)
        library.save_loaded_asset(self.material, False)
        return self.material


GRAIN = "t_own_grain", "t_own_grain_n", "t_own_water_n"
MOOD = {"Wet": .35, "GlowAdd": 5.0, "GlowMix": 1.6, "Wind": 1.0, "Fill": .02,
        "ThemeOn": 0, "ThemeX": 0, "ThemeY": 0, "ThemeFar": 0, "ThemeEdge": 400, "ThemeR": 1, "ThemeG": 1, "ThemeB": 1, "ThemeCover": 0, "ThemeSmooth": .5}


def make_mood():
    path = f"{HOME}/Mood"
    if not library.does_asset_exist(path):
        table = assets.create_asset("Mood", HOME, unreal.MaterialParameterCollection, unreal.MaterialParameterCollectionFactoryNew())
    table = library.load_asset(path)
    rows = list(table.get_editor_property("scalar_parameters"))
    more = [k for k in MOOD if k not in {str(r.get_editor_property("parameter_name")) for r in rows}]
    if more:                                             # a project made before a value was thought of
        put(table, scalar_parameters=rows + [put(unreal.CollectionScalarParameter(), parameter_name=k, default_value=MOOD[k]) for k in more])
        library.save_loaded_asset(table, False)
    return table


THEME = """
float far = length(P.xy - float2(X, Y));
float on = On * saturate((Far - far + (Grain - .5) * Edge * 1.6) / max(Edge, 1.0));
return on * lerp(.35, 1.0, saturate(N.z * 1.3));"""


COLOUR = """
float3 c = Base.rgb * Tint.rgb;
float l = dot(c, float3(.3, .59, .11));
c = lerp(l.xxx, c, Sat);
c *= lerp(1.0, .62 + .76 * Grain, Rough);
return saturate(c * Gain);"""

GRAIN3 = """
float3 n = abs(N); n = pow(n, 4); n /= max(n.x + n.y + n.z, 1e-4);
float a = 0;
[unroll] for (int k = 0; k < 2; k++) {
  float s = k == 0 ? 1.0 / 210.0 : 1.0 / 47.0;
  a += .5 * (Texture2DSample(G, GSampler, P.yz * s).r * n.x + Texture2DSample(G, GSampler, P.xz * s).r * n.y + Texture2DSample(G, GSampler, P.xy * s).r * n.z);
}
return a;"""


def surface(kind, cut):
    """The parent of everything solid: painted colour and guessed bumps, plus grain, wetness and wind that the game does not have."""
    leafy = kind in ("leaf", "grass")
    models = unreal.MaterialShadingModel
    g = Graph(f"M_{kind}{'_cut' if cut else ''}", two_sided=True, blend_mode=unreal.BlendMode.BLEND_MASKED if cut else unreal.BlendMode.BLEND_OPAQUE,
              shading_model=models.MSM_TWO_SIDED_FOLIAGE if leafy else models.MSM_DEFAULT_LIT)
    base = g.picture("Base", "/Engine/EngineResources/WhiteSquareTexture")
    where, facing = g.node("WorldPosition"), g.node("VertexNormalWS")
    grain_picture = g.node("TextureObject", texture=library.load_asset(f"{HOME}/Pictures/t_own_grain"), sampler_type=unreal.MaterialSamplerType.SAMPLERTYPE_LINEAR_COLOR)
    grain = g.code(GRAIN3, 1, P=where, N=facing, G=grain_picture)
    colour = g.code(COLOUR, 3, Base=(base, "RGBA"), Tint=g.vector("Tint", (1, 1, 1, 1)), Sat=g.number("Saturation", 1.0 if kind == "body" else .92),
                    Gain=g.number("Gain", 1.0), Grain=grain, Rough=g.number("Grain", 0.0 if kind == "body" else .75))
    smooth = lambda rough: rough
    if kind != "body":                                   # the theme of a film lies on the map, never on the heroes
        on = g.code(THEME, 1, P=where, N=facing, Grain=grain, On=g.mood("ThemeOn"), X=g.mood("ThemeX"), Y=g.mood("ThemeY"), Far=g.mood("ThemeFar"), Edge=g.mood("ThemeEdge"))
        colour = g.code("""float light = dot(C, float3(.3, .59, .11));
return lerp(C, saturate(float3(R, G, B) * (.18 + 2.6 * light)), on * Cover * (%s) * lerp(.55, 1.2, Grain));""" % (".6" if leafy else "1.0"), 3, C=colour, on=on, Grain=grain, Cover=g.mood("ThemeCover"), R=g.mood("ThemeR"), G=g.mood("ThemeG"), B=g.mood("ThemeB"))
        smooth = lambda rough: g.code("return lerp(V, S, on * Cover);", 1, V=rough, S=g.mood("ThemeSmooth"), on=on, Cover=g.mood("ThemeCover"))
    if cut:
        g.out(base, "OPACITY_MASK", "A")
    if kind == "body":
        bump = g.picture("Normal", "/Engine/EngineMaterials/DefaultNormal", True)
        mask = g.node("TextureSampleParameter2D", parameter_name="Mask", texture=library.load_asset(f"{HOME}/Pictures/t_own_mask"),
                      sampler_type=unreal.MaterialSamplerType.SAMPLERTYPE_MASKS)
        g.out(g.code("return clamp(M.g, .16, .95);", 1, M=mask), "ROUGHNESS")
        g.out(g.code("return M.b * .85;", 1, M=mask), "METALLIC")
        g.out(g.code("return M.r;", 1, M=mask), "AMBIENT_OCCLUSION")
        g.out(bump, "NORMAL", "RGB")
        g.out(g.code("return C * Fill;", 3, C=colour, Fill=g.mood("Fill")), "EMISSIVE_COLOR")
        g.out(colour, "BASE_COLOR")
    elif kind == "grass":
        extra = g.node("TextureCoordinate", coordinate_index=1)
        colour = g.code("return saturate(C * lerp(.38, 1.35, H.x) * (.78 + .44 * H.y) * lerp(float3(1,1,1), float3(1.12, 1.06, .72), H.x * H.y));", 3, C=colour, H=extra)
        g.out(colour, "BASE_COLOR")
        g.out(g.code("return C * .9;", 3, C=colour), "SUBSURFACE_COLOR")
        g.out(smooth(g.code("return lerp(.72, .42, saturate(W));", 1, W=g.mood("Wet"))), "ROUGHNESS")
        g.out(g.number("Shine", .28), "SPECULAR")
        sway = g.code("""float a = T * 1.7 + P.x * .011 + P.y * .007, b = T * 4.3 + P.x * .05 + H.y * 6.0;
float s = H.x * H.x * W;
return float3((sin(a) * .7 + sin(b) * .25 + .5) * 3.2 * s, (cos(a * .8) * .5 + cos(b) * .2) * 2.4 * s, 0);""", 3, P=where, H=extra, T=g.node("Time"), W=g.mood("Wind"))
        g.out(sway, "WORLD_POSITION_OFFSET")
    elif kind == "river":
        water = g.node("TextureObject", texture=library.load_asset(f"{HOME}/Pictures/t_own_water_n"), sampler_type=unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL)
        waves = g.code("""float2 p = P.xy;
float3 a = Texture2DSample(W, WSampler, p / 640.0 + float2(T * .016, T * .011)).rgb;
float3 b = Texture2DSample(W, WSampler, p / 233.0 - float2(T * .024, -T * .015)).rgb;
float2 n = (a.xy * 2 - 1) * .6 + (b.xy * 2 - 1) * .4;
return normalize(float3(n * .34, 1));""", 3, P=where, T=g.node("Time"), W=water)
        g.out(waves, "NORMAL")
        g.out(g.code("return C * float3(.20, .34, .40);", 3, C=colour), "BASE_COLOR")
        g.out(g.number("Roughness", .05), "ROUGHNESS")
        g.out(g.number("Shine", .6), "SPECULAR")
    else:
        bump = g.picture("Normal", "/Engine/EngineMaterials/DefaultNormal", True)
        fine = g.node("TextureObject", texture=library.load_asset(f"{HOME}/Pictures/t_own_grain_n"), sampler_type=unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL)
        still = "1.0"
        if kind == "ground":                             # tiles: neither colour nor bumps may reach round to the picture's other side
            for node in (base, bump):
                put(node, sampler_source=unreal.SamplerSourceMode.SSM_CLAMP_WORLD_GROUP_SETTINGS)
            still = "smoothstep(.001, .008, min(min(UV.x, 1 - UV.x), min(UV.y, 1 - UV.y)))"
        # from three sides: the game's own coordinates are stretched on cliffs, and grain along them became long bright scratches
        g.out(g.code(f"""float3 n = abs(N); n = pow(n, 4); n /= max(n.x + n.y + n.z, 1e-4);
float2 f = (Texture2DSample(F, FSampler, P.yz / 85.0).rg * n.x + Texture2DSample(F, FSampler, P.xz / 85.0).rg * n.y + Texture2DSample(F, FSampler, P.xy / 85.0).rg * n.z) * 2 - 1;
return normalize(float3(B.xy * Bump * {still} + f * {0.1 if leafy else 0.45}, max(B.z, .2)));""", 3, B=(bump, "RGB"), P=where, N=facing, F=fine, UV=g.node("TextureCoordinate"), Bump=g.number("Bump", .4 if leafy else 1.0)), "NORMAL")
        g.out(smooth(g.code("""float puddle = smoothstep(.40, .62, 1.0 - Grain) * saturate(N.z * 1.6 - .5);
float wet = saturate(W * (.35 + 1.3 * puddle));
return lerp(.92 - .14 * Grain, .24, wet * %s);""" % (".25" if leafy else "1.0"), 1, Grain=grain, N=facing, W=g.mood("Wet"))), "ROUGHNESS")
        g.out(g.code("return C * lerp(1.0, .66, saturate(W) * saturate(N.z));", 3, C=colour, W=g.mood("Wet"), N=facing), "BASE_COLOR")
        g.out(g.number("Shine", .12 if leafy else .32), "SPECULAR")
        if leafy:
            g.out(g.code("return C * .55;", 3, C=colour), "SUBSURFACE_COLOR")
    build.set_material_usage(g.material, unreal.MaterialUsage.MATUSAGE_GEOMETRY_CACHE)
    return g.done()


def effect(row, behind):
    """The game's own fragment shader as an unlit, see-through material. behind: blurred like the background, for effects out of focus."""
    solid = row["solid"]
    passes = unreal.MaterialTranslucencyPass
    g = Graph(f"FX_{row['shader']}{'_b' if behind else ''}", two_sided=True, shading_model=unreal.MaterialShadingModel.MSM_UNLIT,
              blend_mode=unreal.BlendMode.BLEND_MASKED if solid else unreal.BlendMode.BLEND_ALPHA_COMPOSITE, disable_depth_test=row["over"] and not solid)
    if not solid:
        put(g.material, translucency_pass=passes.MTP_BEFORE_DOF if behind else passes.MTP_AFTER_DOF)
    entries = {}
    used = max([int(row["code"][k + 1]) for k in range(len(row["code"]) - 2) if row["code"][k] == "U" and row["code"][k + 1].isdigit()] + [0])
    for k in range(used + 1):
        entries[f"U{k}"] = g.node("TextureCoordinate", coordinate_index=k)
    for k in range(len(row["pictures"])):
        entries[f"T{k}"] = g.node("TextureObjectParameter", parameter_name=f"T{k}", texture=library.load_asset(f"{HOME}/Pictures/t_own_white"),
                                  sampler_type=unreal.MaterialSamplerType.SAMPLERTYPE_LINEAR_COLOR)
    for k in range((len(row["constants"]) + 3) // 4):
        node = g.vector(f"C{k}")
        entries[f"C{k}"] = (node, "RGBA")
    entries["GlowAdd"], entries["GlowMix"] = g.mood("GlowAdd"), g.mood("GlowMix")
    # the game mixes gamma numbers, Unreal mixes light: half of a colour over dark ground would cover far more here
    node = g.code("""float thin = C.a > .001 ? pow(C.a, .5) : 1.0;
return float4(lerp(C.rgb, dot(C.rgb, float3(.3, .59, .11)).xxx, .12) * thin, C.a * thin);""", 4, C=g.code(row["code"], 4, **entries)) if not solid else \
        g.code(row["code"], 4, **entries)
    g.out(g.mask(node, "rgb"), "EMISSIVE_COLOR")
    g.out(g.mask(node, "a"), "OPACITY_MASK" if solid else "OPACITY")
    return g.done()


def spark_material():
    g = Graph("M_spark", two_sided=True, shading_model=unreal.MaterialShadingModel.MSM_UNLIT, blend_mode=unreal.BlendMode.BLEND_ADDITIVE)
    put(g.material, translucency_pass=unreal.MaterialTranslucencyPass.MTP_AFTER_DOF)
    node = g.code("""float r = dot(P, P);
float s = saturate(1 - r);
float glow = s * s * exp(-r * 4.0) + .9 * exp(-r * 38.0) * s;
return lerp(Tint.rgb, float3(1, 1, 1), saturate(Q.y * .7 + exp(-r * 30.0) * .5)) * glow * Q.x * 14.0;""", 3,
                  P=g.node("TextureCoordinate", coordinate_index=0), Q=g.node("TextureCoordinate", coordinate_index=1), Tint=g.vector("Tint", (.25, .75, 1.0, 1)))
    g.out(node, "EMISSIVE_COLOR")
    return g.done()


def sky_material():
    g = Graph("M_sky", two_sided=True, shading_model=unreal.MaterialShadingModel.MSM_UNLIT, is_sky=True)
    node = g.code("""float3 d = normalize(P - Eye);
float up = saturate(d.z), low = pow(1 - up, 5.0);
float3 c = lerp(Zenith.rgb, Horizon.rgb, saturate(low + .25 * (1 - up)));
float s = saturate(dot(d, normalize(Sun.xyz)));
c += SunColour.rgb * (pow(s, 6.0) * .22 + pow(s, 60.0) * .8 + pow(s, 1800.0) * 14.0);
float2 q = d.xy / max(d.z + .12, .12);
float n = 0, w = .55; float2 z = q * .55 + T * .004;
[unroll] for (int k = 0; k < 5; k++) { n += w * Texture2DSampleLevel(G, GSampler, z * .13, 0).r; z = z * 2.03 + 3.1; w *= .5; }
float cloud = smoothstep(.46, .72, n) * smoothstep(.02, .30, d.z) * Clouds;
c = lerp(c, Horizon.rgb * .75 + SunColour.rgb * (.10 + .5 * pow(s, 5.0)), cloud * .8);
float2 cell = floor(d.xy / max(d.z, .05) * 90.0);
float h = frac(sin(dot(cell, float2(12.9898, 78.233))) * 43758.5453);
float2 f = frac(d.xy / max(d.z, .05) * 90.0) - .5;
c += Stars * step(.985, h) * exp(-dot(f, f) * 60.0) * (1 - cloud) * smoothstep(.08, .4, d.z);
return c;""", 3, P=g.node("WorldPosition"), Eye=g.node("CameraPositionWS"), T=g.node("Time"),
                  G=g.node("TextureObject", texture=library.load_asset(f"{HOME}/Pictures/t_own_grain"), sampler_type=unreal.MaterialSamplerType.SAMPLERTYPE_LINEAR_COLOR),
                  Zenith=g.vector("Zenith", (.01, .02, .05, 1)), Horizon=g.vector("Horizon", (.05, .1, .16, 1)), Sun=g.vector("Sun", (0, 0, 1, 0)),
                  SunColour=g.vector("SunColour", (1, 1, 1, 1)), Clouds=g.number("Clouds", .8), Stars=g.number("Stars", 0))
    g.out(node, "EMISSIVE_COLOR")
    return g.done()


def make_materials(stock, names, blurred):
    """Parents for every kind and shader that is new, then an instance for every material of the stock. blurred: names that also need a copy
    drawn before the depth of field."""
    make_mood()
    parents, made = {}, 0
    marks = Path(unreal.Paths.project_saved_dir()) / "aov/parents.json"
    known = read(marks) if marks.exists() else {}
    source = {k: hashlib.sha1("".join(inspect.getsource(f) for f in fs).encode()).hexdigest() for k, fs in
              (("FX", (effect,)), ("M_spark", (spark_material,)), ("M_sky", (sky_material,)), ("M", (surface,)))}
    source["M"] += hashlib.sha1((COLOUR + GRAIN3 + THEME).encode()).hexdigest()

    def parent(name, make):
        """Made once, and again when this file says something else about it."""
        path, stamp = f"{HOME}/Parents/{name}", source.get(name) or source[name.split("_")[0]]
        if path not in parents:
            fresh = known.get(name) == stamp and library.does_asset_exist(path)
            parents[path] = library.load_asset(path) if fresh else make()
            known[name] = stamp
        return parents[path]
    parent("M_sky", sky_material)
    parent("M_spark", spark_material)
    parent("M_river", lambda: surface("river", False))
    for name in sorted(names):
        row = read(stock / "materials" / f"{name}.json")
        for behind in (False, True) if name in blurred else (False,):
            asset = f"{name}{'_b' if behind else ''}"
            if row["kind"] == "effect":
                above = parent(f"FX_{row['shader']}{'_b' if behind else ''}", lambda: effect(row, behind))
            else:
                above = parent(f"M_{row['kind']}{'_cut' if row.get('cut') else ''}", lambda: surface(row["kind"], bool(row.get("cut"))))
            if library.does_asset_exist(f"{HOME}/Materials/{asset}"):
                continue
            one = assets.create_asset(asset, f"{HOME}/Materials", unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
            build.set_material_instance_parent(one, above)
            image = lambda key: library.load_asset(f"{HOME}/Pictures/{key}")
            if row["kind"] == "effect":
                for k, picture in enumerate(row["pictures"]):
                    build.set_material_instance_texture_parameter_value(one, f"T{k}", image(picture or "t_own_white"))
                for k in range((len(row["constants"]) + 3) // 4):
                    four = (row["constants"][4 * k:4 * k + 4] + [0.0] * 4)[:4]
                    build.set_material_instance_vector_parameter_value(one, f"C{k}", unreal.LinearColor(*four))
            else:
                for key, slot in (("base", "Base"), ("normal", "Normal"), ("mask", "Mask")):
                    if row.get(key):
                        build.set_material_instance_texture_parameter_value(one, slot, image(row[key]))
                build.set_material_instance_vector_parameter_value(one, "Tint", linear(row.get("tint", [1, 1, 1])))
            build.update_material_instance(one)
            library.save_loaded_asset(one, False)
            made += 1
    if not library.does_asset_exist(f"{HOME}/Materials/own_spark"):
        one = assets.create_asset("own_spark", f"{HOME}/Materials", unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
        build.set_material_instance_parent(one, library.load_asset(f"{HOME}/Parents/M_spark"))
        library.save_loaded_asset(one, False)
    marks.parent.mkdir(parents=True, exist_ok=True)
    marks.write_text(json.dumps(known))
    note(f"materials: {made} new of {len(names)}")


# --- a shot
LOOK = {
    "sun": 6.0, "sun_colour": [1.0, .86, .68], "sun_side": 155, "sun_height": 22, "sun_soft": .6, "zenith": [.012, .030, .075], "horizon": [.07, .14, .22],
    "stars": 0, "clouds": .8, "sky_light": 1.6, "fog": .035, "fog_colour": [.05, .10, .16], "fog_low": .25, "shafts": 1.6, "haze_glow": [.5, .42, .30],
    "exposure": 0.0, "key": 1.6, "key_colour": [1.0, .95, .90], "lamps": 1.0, "wet": .35, "glow_add": 5.0, "glow_mix": 1.6, "fill": .02, "wind": 1.0,
    "bloom": .7, "contrast": 1.06, "saturation": 1.0, "vignette": .35, "shift": .25, "spark_light": 6.0, "spark_colour": [.35, .78, 1.0], "grain": 0.0, "blur": .5,
    "hide": []}                           # parts of the map (map_012) that are not to be seen


def spawn(kind, spot=None, turn=None, label=""):
    thing = actors.spawn_actor_from_class(kind, spot or unreal.Vector(0, 0, 0), turn or unreal.Rotator(0, 0, 0))
    if label:
        thing.set_actor_label(label)
    return thing


def stand(mesh, label, **properties):
    thing = spawn(unreal.StaticMeshActor, label=label)
    piece = thing.static_mesh_component
    piece.set_mobility(unreal.ComponentMobility.MOVABLE if properties.pop("moves", False) else unreal.ComponentMobility.STATIC)
    piece.set_static_mesh(mesh)
    if mesh.get_path_name().startswith(HOME):
        put(piece, override_materials=paints(mesh))
    put(piece, **properties)
    return thing


def sun_turn(look, ahead):
    """The way the sunlight travels. sun_side: 0 the sun is behind the camera, 180 the camera looks at it."""
    yaw = math.degrees(math.atan2(-ahead[1], ahead[0])) if "sun_yaw" not in look else look["sun_yaw"]
    side = look["sun_side"] if "sun_yaw" not in look else 0
    return unreal.Rotator(0, -look["sun_height"], yaw + side)


def keys(section, rows):
    """rows: one list of values per channel, a value per picture."""
    straight = unreal.MovieSceneKeyInterpolation.LINEAR
    for channel, values in zip(section.get_all_channels(), rows):
        last = None
        for number, value in enumerate(values):
            if value is None or (last is not None and value == last and number + 1 < len(values) and values[number + 1] == value):
                continue                                 # nothing changes here
            channel.add_key(unreal.FrameNumber(number), value, interpolation=straight)
            last = value


def track(binding, kind, name, rows, count):
    line = binding.add_track(kind)
    if name:
        line.set_property_name_and_path(name.split(".")[-1], name)
    section = line.add_section()
    section.set_range(-EDGE, count + EDGE)
    keys(section, rows)
    return section


def shown(sequence, thing, visible, count):
    """visible: True or False per picture."""
    section = sequence.add_possessable(thing).add_track(unreal.MovieSceneVisibilityTrack)
    section.set_property_name_and_path("bHidden", "bHidden")
    section = section.add_section()
    section.set_range(-EDGE, count + EDGE)
    channel = section.get_all_channels()[0]
    channel.set_default(bool(visible[0]))
    for number, on in enumerate(visible):
        if number == 0 or on != visible[number - 1]:
            channel.add_key(unreal.FrameNumber(number), bool(on))


def lights(look, shot):
    first = shot["camera"][len(shot["camera"]) // 2]
    turn = sun_turn(look, first["ahead"])
    sun = spawn(unreal.DirectionalLight, turn=turn, label="Sun")
    lamp = sun.get_component_by_class(unreal.DirectionalLightComponent)
    lamp.set_mobility(unreal.ComponentMobility.MOVABLE)
    put(lamp, intensity=look["sun"], light_source_angle=look["sun_soft"] * 2, volumetric_scattering_intensity=look["shafts"], atmosphere_sun_light=False,
        cast_volumetric_shadow=True, dynamic_shadow_distance_movable_light=9000.0)
    lamp.set_light_color(linear(look["sun_colour"]))
    # a lamp for the heroes alone, from the camera's side: faces stay readable against the light
    key = spawn(unreal.DirectionalLight, turn=unreal.Rotator(0, -28, math.degrees(math.atan2(-first["ahead"][1], first["ahead"][0])) + 38), label="Key for heroes")
    soft = key.get_component_by_class(unreal.DirectionalLightComponent)
    soft.set_mobility(unreal.ComponentMobility.MOVABLE)
    channels = put(unreal.LightingChannels(), channel0=False, channel1=True, channel2=False)
    put(soft, intensity=look["key"], cast_shadows=False, volumetric_scattering_intensity=0.0, lighting_channels=channels, affect_global_illumination=False,
        atmosphere_sun_light=False, forward_shading_priority=-1)
    soft.set_light_color(linear(look["key_colour"]))
    dome = stand(library.load_asset("/Engine/BasicShapes/Sphere"), "Sky", moves=True, cast_shadow=False, affect_distance_field_lighting=False)
    dome.set_actor_scale3d(unreal.Vector(5000, 5000, 5000))
    paint = unreal.MaterialInstanceConstant.cast(assets.create_asset(f"Sky_{shot['name']}", shot["home"], unreal.MaterialInstanceConstant,
                                                                      unreal.MaterialInstanceConstantFactoryNew()))
    build.set_material_instance_parent(paint, library.load_asset(f"{HOME}/Parents/M_sky"))
    back = unreal.MathLibrary.get_forward_vector(turn)
    for name, value in (("Zenith", linear(look["zenith"])), ("Horizon", linear(look["horizon"])), ("Sun", unreal.LinearColor(-back.x, -back.y, -back.z, 0)),
                        ("SunColour", linear([c * look["sun"] * .12 for c in look["sun_colour"]]))):
        build.set_material_instance_vector_parameter_value(paint, name, value)
    build.set_material_instance_scalar_parameter_value(paint, "Stars", look["stars"])
    build.set_material_instance_scalar_parameter_value(paint, "Clouds", look["clouds"])
    dome.static_mesh_component.set_material(0, paint)
    sky = spawn(unreal.SkyLight, label="Sky light").get_component_by_class(unreal.SkyLightComponent)
    sky.set_mobility(unreal.ComponentMobility.MOVABLE)
    put(sky, real_time_capture=True, intensity=look["sky_light"], volumetric_scattering_intensity=.6, lower_hemisphere_is_black=False)
    air = spawn(unreal.ExponentialHeightFog, unreal.Vector(0, 0, 20), label="Air").get_component_by_class(unreal.ExponentialHeightFogComponent)
    put(air, fog_density=look["fog"], fog_height_falloff=look["fog_low"], fog_inscattering_luminance=linear(look["fog_colour"]), enable_volumetric_fog=True,
        volumetric_fog_scattering_distribution=.55, volumetric_fog_extinction_scale=1.0, volumetric_fog_distance=9000.0, volumetric_fog_albedo=unreal.Color(235, 240, 255, 255),
        directional_inscattering_luminance=linear(look["haze_glow"]), directional_inscattering_exponent=7.0, directional_inscattering_start_distance=1200.0)
    return sun, lamp


def lens(look, volume):
    s = unreal.PostProcessSettings()
    values = {"auto_exposure_method": unreal.AutoExposureMethod.AEM_MANUAL, "auto_exposure_apply_physical_camera_exposure": False, "auto_exposure_bias": look["exposure"],
              "bloom_intensity": look["bloom"], "bloom_threshold": -1.0, "vignette_intensity": look["vignette"], "scene_fringe_intensity": look["shift"],
              "color_contrast": unreal.Vector4(1, 1, 1, look["contrast"]), "color_saturation": unreal.Vector4(1, 1, 1, look["saturation"]),
              "dynamic_global_illumination_method": unreal.DynamicGlobalIlluminationMethod.LUMEN, "reflection_method": unreal.ReflectionMethod.LUMEN,
              "lumen_final_gather_quality": 1.0, "lumen_scene_detail": 1.0, "motion_blur_amount": look["blur"], "motion_blur_max": 4.0,
              "ambient_occlusion_intensity": .6, "film_grain_intensity": look["grain"]}
    for name, value in values.items():
        put(s, **{f"override_{name}": True, name: value})
    put(volume, unbound=True, settings=s)


def make_shot(row, stock, world):
    folder = Path(row["folder"])
    shot = read(folder / "shot.json")
    home, count = f"{HOME}/Shots/{row['name'].replace('-', '_')}", shot["count"]
    shot.update(name=row["name"].replace("-", "_"), home=home)
    look = {**LOOK, **shot["look"]}
    stamp = hashlib.sha1(json.dumps({k: v for k, v in shot.items() if k not in ("look", "name", "home")}, sort_keys=True).encode() + str((folder / "effects.glb").stat().st_mtime).encode()).hexdigest()
    mark, known = Path(unreal.Paths.project_saved_dir()) / "aov" / f"{shot['name']}.json", {}
    if mark.exists():
        known = read(mark)
    fresh = known.get("stamp") != stamp or not library.does_directory_exist(f"{home}/Bodies")
    levels.load_level("/Engine/Maps/Entry")              # a level that is open cannot be deleted
    if fresh and library.does_directory_exist(home):
        library.delete_directory(home)
    for old in ("Sequence", "Level", f"Sky_{shot['name']}", f"Water_{shot['name']}"):     # the sequence first: it holds the level
        if library.does_asset_exist(f"{home}/{old}"):
            library.delete_asset(f"{home}/{old}")
            if library.does_asset_exist(f"{home}/{old}"):
                raise RuntimeError(f"{home}/{old} of the last run could not be deleted")
    begin = time.time()
    if fresh:
        pieces = bring_meshes(folder / "effects.glb", f"{home}/Effects", precise=True, solid=False)
        props = bring_meshes(folder / "props.glb", f"{home}/Props") if (folder / "props.glb").exists() and not shot["stage"] else {}
        bring_bodies(folder, f"{home}/Bodies", shot["bodies"], count)
        library.save_directory(home, False)
    else:
        load = lambda sub: {t.get_name(): t for t in map(library.load_asset, library.list_assets(f"{home}/{sub}"))} if library.does_directory_exist(f"{home}/{sub}") else {}
        pieces, props = load("Effects"), load("Props")
    note(f"{shot['name']}: {len(pieces)} effect meshes, {len(shot['bodies'])} bodies {'brought in' if fresh else 'kept'}, {time.time() - begin:.0f} s")
    if not levels.new_level(f"{home}/Level"):
        raise RuntimeError(f"no new level {home}/Level")
    both = put(unreal.LightingChannels(), channel0=True, channel1=True, channel2=False)
    if not shot["stage"]:
        for name, mesh in {**world, **props}.items():
            if name in look["hide"]:
                continue
            blades = name.startswith("grass")
            stand(mesh, name, cast_shadow=not blades, affect_distance_field_lighting=not blades, affect_dynamic_indirect_lighting=not blades)
    else:
        floor = stand(library.load_asset("/Engine/BasicShapes/Plane"), "Water")
        floor.set_actor_location(place([*shot["middle"][:2], shot["ground"]]), False, False)
        floor.set_actor_scale3d(unreal.Vector(400, 400, 1))
        dark = unreal.MaterialInstanceConstant.cast(assets.create_asset(f"Water_{shot['name']}", home, unreal.MaterialInstanceConstant,
                                                                        unreal.MaterialInstanceConstantFactoryNew()))
        build.set_material_instance_parent(dark, library.load_asset(f"{HOME}/Parents/M_river"))
        build.set_material_instance_vector_parameter_value(dark, "Tint", linear([.02, .02, .025]))
        floor.static_mesh_component.set_material(0, dark)
    sun, _ = lights(look, shot)
    lens(look, spawn(unreal.PostProcessVolume, label="Lens"))
    table = library.load_asset(f"{HOME}/Mood")
    sequence = assets.create_asset("Sequence", home, unreal.LevelSequence, unreal.LevelSequenceFactoryNew())
    sequence.set_display_rate(unreal.FrameRate(shot["fps"], 1))
    sequence.set_playback_start(0)
    sequence.set_playback_end(count)
    # numbers all materials share
    line = sequence.add_track(unreal.MovieSceneMaterialParameterCollectionTrack)
    put(line, mpc=table)
    section = line.add_section()
    section.set_range(-EDGE, count + EDGE)
    for name, value in (("Wet", look["wet"]), ("GlowAdd", look["glow_add"]), ("GlowMix", look["glow_mix"]), ("Fill", look["fill"]), ("Wind", look["wind"])):
        section.add_scalar_parameter_key(name, unreal.FrameNumber(0), value)
    theme = look.get("theme")                            # film_theme.py: a color that spreads over the ground from one spot
    if theme:
        centre = place([*theme["at"], 0])
        fixed = {"ThemeX": centre.x, "ThemeY": centre.y, "ThemeEdge": theme.get("edge", 4) * 100, "ThemeCover": theme.get("cover", .7), "ThemeSmooth": theme.get("smooth", .5),
                 **dict(zip(("ThemeR", "ThemeG", "ThemeB"), theme["colour"]))}
        for name, value in fixed.items():
            section.add_scalar_parameter_key(name, unreal.FrameNumber(0), value)
        for part, much, far in theme["steps"]:
            frame = unreal.FrameNumber(round(part * (count - 1)))
            section.add_scalar_parameter_key("ThemeOn", frame, much)
            section.add_scalar_parameter_key("ThemeFar", frame, far * 100)
    else:
        section.add_scalar_parameter_key("ThemeOn", unreal.FrameNumber(0), 0)
    # the camera
    camera = spawn(unreal.CineCameraActor, label="Camera")
    eye = camera.get_cine_camera_component()
    put(eye, filmback=put(unreal.CameraFilmbackSettings(), sensor_width=36.0, sensor_height=36.0 * shot["size"][1] / shot["size"][0]),
        lens_settings=put(unreal.CameraLensSettings(), min_focal_length=2.0, max_focal_length=1000.0, min_f_stop=.05, max_f_stop=64.0, diaphragm_blade_count=7,
                          minimum_focus_distance=1.0))
    blur = any(r["fstop"] and r["fstop"] < 8 for r in shot["camera"])
    put(eye, focus_settings=put(unreal.CameraFocusSettings(), focus_method=unreal.CameraFocusMethod.MANUAL if blur else unreal.CameraFocusMethod.DISABLE))
    rows, turns = [], []
    for r in shot["camera"]:
        spot, turn = place(r["place"]), unreal.MathLibrary.make_rotation_from_axes(way(r["ahead"]), way(r["right"]), way(r["up"]))
        angles = [turn.roll, turn.pitch, turn.yaw]
        if turns:                                        # the short way round
            angles = [a + 360 * round((b - a) / 360) for a, b in zip(angles, turns[-1])]
        turns.append(angles)
        rows.append([spot.x, spot.y, spot.z, *angles, 1.0, 1.0, 1.0])
    held = sequence.add_possessable(camera)
    track(held, unreal.MovieScene3DTransformTrack, "", list(zip(*rows)), count)
    parts = sequence.add_possessable(eye)
    track(parts, unreal.MovieSceneFloatTrack, "CurrentFocalLength", [[18 / math.tan(math.radians(r["fov"]) / 2) for r in shot["camera"]]], count)
    if blur:
        track(parts, unreal.MovieSceneFloatTrack, "CurrentAperture", [[(r["fstop"] or 22.0) * OPEN for r in shot["camera"]]], count)
        track(parts, unreal.MovieSceneFloatTrack, "FocusSettings.ManualFocusDistance", [[(r["focus"] or 10) * 100 for r in shot["camera"]]], count)
    cut = sequence.add_track(unreal.MovieSceneCameraCutTrack).add_section()
    cut.set_range(0, count)
    cut.set_camera_binding_id(sequence.get_binding_id(held))
    # bodies
    for name, body in shot["bodies"].items():
        cache = library.load_asset(f"{home}/Bodies/{name}")
        thing = spawn(unreal.GeometryCacheActor, label=f"{body['who']} {name}")
        piece = thing.get_geometry_cache_component()
        piece.set_geometry_cache(cache)
        put(piece, lighting_channels=both)
        section = sequence.add_possessable(piece).add_track(unreal.MovieSceneGeometryCacheTrack).add_section()
        # a cache plays from the start of its section and begins again after its last picture: no margin here, it holds still at both ends
        section.set_range(0, max(count - 1, 1))
        section.set_completion_mode(unreal.MovieSceneCompletionMode.KEEP_STATE)
        put(section, params=put(section.get_editor_property("params"), geometry_cache_asset=cache))
        if any(body["hidden"]):
            shown(sequence, thing, [not h for h in body["hidden"]], count)
    # effects: one mesh per picture
    for number in range(count):
        mesh = pieces.get(f"fx_{number:04d}")
        if mesh:
            thing = stand(mesh, f"fx_{number:04d}", moves=True, cast_shadow=False, affect_distance_field_lighting=False, affect_dynamic_indirect_lighting=False)
            shown(sequence, thing, [k == number for k in range(count)], count)
    # lamps
    many = len(shot["lamps"][0]) if shot["lamps"] else 0
    rows = [("Effect light", [r[k] for r in shot["lamps"]], look["lamps"] * 5.0, 650.0) for k in range(many)]
    if shot["spark"]:
        rows.append(("Spark light", [[*s[:3], *look["spark_colour"], s[3] * 8] for s in shot["spark"]], look["spark_light"], 1600.0))
    for label, line, strength, reach in rows:
        bulb = spawn(unreal.PointLight, label=label)
        piece = bulb.get_component_by_class(unreal.PointLightComponent)
        piece.set_mobility(unreal.ComponentMobility.MOVABLE)
        put(piece, intensity_units=unreal.LightUnits.CANDELAS, attenuation_radius=reach, source_radius=18.0, soft_source_radius=30.0, cast_shadows=label == "Spark light",
            volumetric_scattering_intensity=1.5 if label == "Spark light" else .5, lighting_channels=both)
        spots = [place(r) for r in line]
        track(sequence.add_possessable(bulb), unreal.MovieScene3DTransformTrack, "", [[p.x for p in spots], [p.y for p in spots], [p.z for p in spots]], count)
        held = sequence.add_possessable(piece)
        track(held, unreal.MovieSceneFloatTrack, "Intensity", [[min(r[6] * strength, 60.0) for r in line]], count)
        track(held, unreal.MovieSceneColorTrack, "LightColor", [[r[3] for r in line], [r[4] for r in line], [r[5] for r in line], [1.0] * count], count)
    # a sun that moves: "sun_rise": [height at the start, at the end], with "exposure_to" and so on for the lens
    if look.get("sun_rise"):
        a, b = look["sun_rise"]
        turn = sun.get_actor_rotation()
        ease = [k / max(count - 1, 1) for k in range(count)]
        track(sequence.add_possessable(sun), unreal.MovieScene3DTransformTrack, "",
              [[0.0] * count] * 3 + [[0.0] * count, [-(a + (b - a) * x) for x in ease], [turn.yaw] * count], count)
    library.save_loaded_asset(sequence, False)
    levels.save_current_level()
    mark.parent.mkdir(parents=True, exist_ok=True)
    mark.write_text(json.dumps({"stamp": stamp}))
    return home


# --- pictures
def render(job, homes):
    queue = unreal.get_editor_subsystem(unreal.MoviePipelineQueueSubsystem)
    for old in list(queue.get_queue().get_jobs()):
        queue.get_queue().delete_job(old)
    for row in job["shots"]:
        home = homes[row["name"]]
        one = queue.get_queue().allocate_new_job(unreal.MoviePipelineExecutorJob)
        put(one, job_name=row["name"], map=unreal.SoftObjectPath(f"{home}/Level"), sequence=unreal.SoftObjectPath(f"{home}/Sequence"))
        order = one.get_configuration()
        page = order.find_or_add_setting_by_class(unreal.MoviePipelineOutputSetting)
        put(page, output_directory=unreal.DirectoryPath(row["out"]), file_name_format="{frame_number}.{render_pass}" if job.get("depth") else "{frame_number}", zero_pad_frame_numbers=5, override_existing_output=True,
            output_resolution=unreal.IntPoint(*job["size"]), output_frame_step=job.get("step", 1), flush_disk_writes_per_shot=True)
        passes = order.find_or_add_setting_by_class(unreal.MoviePipelineDeferredPassBase)
        if job.get("depth"):                             # how far every point is, for fog that is added later
            far = put(unreal.MoviePipelinePostProcessPass(), enabled=True, material=library.load_asset("/MovieRenderPipeline/Materials/MovieRenderQueue_WorldDepth"),
                      high_precision_output=True, use_lossless_compression=True)      # centimetres: without it everything is held at 1
            put(passes, additional_post_process_materials=[far])
            put(order.find_or_add_setting_by_class(unreal.MoviePipelineImageSequenceOutput_EXR), multilayer=False)
        order.find_or_add_setting_by_class(unreal.MoviePipelineImageSequenceOutput_PNG)
        smooth = order.find_or_add_setting_by_class(unreal.MoviePipelineAntiAliasingSetting)
        put(smooth, spatial_sample_count=1, temporal_sample_count=job["samples"], override_anti_aliasing=True, anti_aliasing_method=unreal.AntiAliasingMethod.AAM_TSR,
            engine_warm_up_count=job.get("warm_up", 24), render_warm_up_count=job.get("warm_up", 24), render_warm_up_frames=True)
        play = order.find_or_add_setting_by_class(unreal.MoviePipelineGameOverrideSetting)
        put(play, cinematic_quality_settings=False, use_lod_zero=True, use_high_quality_shadows=False)
        orders = order.find_or_add_setting_by_class(unreal.MoviePipelineConsoleVariableSetting)
        for name, value in job.get("console", {}).items():
            orders.add_or_update_console_variable(name, float(value))
    global KEEP
    KEEP = unreal.MoviePipelinePIEExecutor(queue)
    began = time.time()
    KEEP.on_individual_job_finished_delegate.add_callable_unique(lambda one, good: note(f"rendered {one.job_name}: {good}, {time.time() - began:.0f} s"))
    KEEP.on_executor_errored_delegate.add_callable_unique(lambda who, what, fatal, text: note(f"ERROR {text}"))
    KEEP.on_executor_finished_delegate.add_callable_unique(lambda who, good: finish(job, good))
    queue.render_queue_with_executor_instance(KEEP)


def finish(job, good):
    note(f"finished: {good}")
    Path(job["report"]).write_text(json.dumps({"good": bool(good), "notes": NOTES}, indent=1))
    if not job.get("stay"):
        unreal.SystemLibrary.quit_editor()


def main():
    job = read(os.environ["AOV_UNREAL_JOB"])
    stock = Path(job["stock"])
    shots = {r["name"]: read(Path(r["folder"]) / "shot.json") for r in job["shots"]}
    begin = time.time()
    names = set(job["materials"])
    pictures = {"t_own_grain", "t_own_grain_n", "t_own_water_n", "t_own_white", "t_own_mask"}
    for name in names:
        row = read(stock / "materials" / f"{name}.json")
        pictures |= {p for p in (*row.get("pictures", ()), row.get("base"), row.get("normal"), row.get("mask")) if p}
    bring_pictures(stock, pictures)
    make_materials(stock, names, set())
    note(f"pictures and materials: {time.time() - begin:.0f} s")
    begin, world = time.time(), {}
    if any(not s["stage"] for s in shots.values()):
        for part in ("map", "grass"):
            folder = f"{HOME}/Map/{part}"
            if library.does_directory_exist(folder) and len(library.list_assets(folder)) >= job["meshes"][part]:
                found = {t.get_name(): t for t in map(library.load_asset, library.list_assets(folder))}
            else:
                found = bring_meshes(stock / f"{part}.glb", folder, solid=part == "map")
                library.save_directory(folder, False)
            world.update(found)
        note(f"map: {len(world)} meshes, {time.time() - begin:.0f} s")
    homes = {row["name"]: make_shot(row, stock, world) for row in job["shots"]}
    if job.get("render", True):
        render(job, homes)
    else:
        finish(job, True)


try:
    main()
except Exception:                                        # noqa: BLE001
    note(traceback.format_exc())
    finish(read(os.environ["AOV_UNREAL_JOB"]), False)

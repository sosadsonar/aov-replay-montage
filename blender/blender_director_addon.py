"""AoV Director: a small Blender panel for montage .glb/.blend files.

Install: Edit > Preferences > Add-ons > Install... and pick this file, or run it
from the Text editor (Run Script). Open it in the 3D viewport sidebar (N) ->
"AoV Director".

* Load events.json (from event_timeline.py), filter by type or hero, and jump to
  a moment. Previous / next event buttons step through the filtered list.
* Original in-game camera (42 degree pitch, 30 degree FOV, zoom 15-19) that
  follows a chosen hero's tracking root; blue or red view.
* Hide viewport overlays and gizmos, or hide blocking markers in renders.

Match time -> frame: frame = (time - window_start) * fps + start frame. The
window start is the "window_start" value from the montage report (printed in
the report JSON; the build default is 0).
"""
bl_info = {"name": "AoV Director", "author": "aov-montage", "version": (1, 0, 0),
           "blender": (3, 0, 0), "location": "View3D > Sidebar > AoV Director",
           "description": "Jump to replay events, original AoV camera", "category": "Animation"}

import json
import math
from pathlib import Path

import bpy
from bpy.props import (BoolProperty, EnumProperty, FloatProperty, IntProperty, StringProperty)
from mathutils import Vector

EVENT_TYPES = [("ALL", "All", ""), ("death", "Deaths", ""), ("level_up", "Level ups", ""),
               ("purchase", "Purchases", ""), ("recall_complete", "Recalls", ""),
               ("surf", "Surf", ""), ("skill", "Skills", "")]
_events = []
_heroes = ["All"]


def _hero_items(self, context):
    return [(h, h, "") for h in _heroes]


def _filtered(scene):
    kind, hero = scene.aov_event_type, scene.aov_hero
    rows = [e for e in _events
            if (kind == "ALL" or e["type"] == kind) and (hero == "All" or e["hero"] == hero)]
    if kind == "ALL":  # skills and surfs drown out everything else
        rows = [e for e in rows if e["type"] not in ("skill", "surf", "surf_end")]
    return rows


def _frame(scene, time):
    fps = scene.render.fps / scene.render.fps_base
    return scene.frame_start + round((time - scene.aov_window_start) * fps)


def describe(e):
    t = e["time"]
    base = f"{int(t // 60)}:{t % 60:04.1f} {e['hero']}"
    kind = e["type"]
    if kind == "purchase":
        return f"{base} bought {e.get('item') or e.get('equip_id')}"
    if kind == "level_up":
        return f"{base} level {e['hero_level']}"
    if kind == "skill":
        return f"{base} {e.get('action', '')}"
    return f"{base} {kind.replace('_', ' ')}"


class AOV_OT_load_events(bpy.types.Operator):
    bl_idname = "aov.load_events"
    bl_label = "Load events.json"

    def execute(self, context):
        global _events, _heroes
        path = Path(bpy.path.abspath(context.scene.aov_events_path))
        if not path.is_file():
            self.report({"ERROR"}, f"{path} not found")
            return {"CANCELLED"}
        data = json.loads(path.read_text(encoding="utf-8"))
        _events = data["events"]
        _heroes = ["All"] + sorted({e["hero"] for e in _events})
        context.scene.aov_hero = "All"
        self.report({"INFO"}, f"{len(_events)} events")
        return {"FINISHED"}


class AOV_OT_jump(bpy.types.Operator):
    bl_idname = "aov.jump"
    bl_label = "Jump to event"
    time: FloatProperty()
    lead: FloatProperty(default=2.0)

    def execute(self, context):
        scene = context.scene
        frame = _frame(scene, self.time - scene.aov_lead)
        scene.frame_set(max(scene.frame_start, min(scene.frame_end, frame)))
        return {"FINISHED"}


class AOV_OT_step(bpy.types.Operator):
    bl_idname = "aov.step"
    bl_label = "Step event"
    direction: IntProperty(default=1)

    def execute(self, context):
        scene = context.scene
        rows = _filtered(scene)
        now = scene.frame_current
        lead = scene.aov_lead
        frames = [(_frame(scene, e["time"] - lead), e) for e in rows]
        pool = [f for f in frames if f[0] > now] if self.direction > 0 else [f for f in frames if f[0] < now]
        if not pool:
            return {"CANCELLED"}
        frame, _ = (pool[0] if self.direction > 0 else pool[-1])
        scene.frame_set(max(scene.frame_start, min(scene.frame_end, frame)))
        return {"FINISHED"}


def original_camera_pose(camp, zoom, target):
    """(location, rotation quaternion) of the in-game camera looking at target."""
    pitch = math.radians(42)
    # Blender world is Z-up. Blue looks along +Y and down 42 degrees; red mirrors it.
    sign = -1.0 if camp == "red" else 1.0
    forward = Vector((0.0, sign * math.cos(pitch), -math.sin(pitch)))
    return target - zoom * forward, forward.to_track_quat("-Z", "Y")


class AOV_OT_camera(bpy.types.Operator):
    bl_idname = "aov.original_camera"
    bl_label = "Add original camera"

    def execute(self, context):
        scene = context.scene
        target = next((o for o in bpy.data.objects
                       if o.name.startswith(scene.aov_follow) and "tracking root" in o.name), None)
        camera = bpy.data.cameras.new("AoV original camera")
        camera.sensor_fit = "VERTICAL"
        camera.angle_y = math.radians(30)
        camera.clip_start, camera.clip_end = 0.3, 1000
        obj = bpy.data.objects.new("AoV original camera", camera)
        scene.collection.objects.link(obj)
        location, rotation = original_camera_pose(scene.aov_camp, scene.aov_zoom, Vector((0, 0, 0)))
        obj.rotation_mode = "QUATERNION"
        obj.rotation_quaternion = rotation
        if target is not None:
            # An empty copies the hero's position; the camera hangs off it.
            pivot = bpy.data.objects.new("AoV camera pivot", None)
            scene.collection.objects.link(pivot)
            constraint = pivot.constraints.new("COPY_LOCATION")
            constraint.target = target
            obj.parent = pivot
            obj.location = location
        else:
            obj.location = location
            self.report({"WARNING"}, "no tracking root found; camera is static at the origin")
        scene.camera = obj
        return {"FINISHED"}


class AOV_OT_clean_view(bpy.types.Operator):
    bl_idname = "aov.clean_view"
    bl_label = "Hide overlays and gizmos"

    def execute(self, context):
        for area in context.screen.areas:
            if area.type == "VIEW_3D":
                space = area.spaces.active
                hide = space.overlay.show_overlays
                space.overlay.show_overlays = not hide
                space.show_gizmo = not hide
        return {"FINISHED"}


def director_helpers(scene):
    """Find the blocking markers, including those in earlier montage exports."""
    helpers = []
    for obj in scene.objects:
        if obj.type != "MESH":
            continue
        if obj.get("aov_director_helper"):
            helpers.append(obj)
        elif obj.parent and " tracking root" in obj.parent.name:
            # Blender can append .001, etc. when importing another montage.
            base, _, suffix = obj.name.rpartition(".")
            name = base if base and suffix.isdigit() else obj.name
            if name.endswith(" position disk") or (name.endswith(" facing") and " marker" in obj.data.name):
                helpers.append(obj)
    return helpers


def set_clean_render(scene, clean):
    helpers = director_helpers(scene)
    if clean is None:
        clean = not all(obj.hide_render for obj in helpers)
    for obj in helpers:
        obj.hide_render = clean
    return len(helpers)


class AOV_OT_clean_render(bpy.types.Operator):
    bl_idname = "aov.clean_render"
    bl_label = "Toggle director markers in renders"
    bl_options = {"UNDO"}

    def execute(self, context):
        set_clean_render(context.scene, None)
        return {"FINISHED"}


class AOV_PT_panel(bpy.types.Panel):
    bl_label = "AoV Director"
    bl_idname = "AOV_PT_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "AoV Director"

    def draw(self, context):
        layout, scene = self.layout, context.scene
        box = layout.box()
        box.prop(scene, "aov_events_path")
        box.prop(scene, "aov_window_start")
        box.operator("aov.load_events", icon="IMPORT")
        box = layout.box()
        box.prop(scene, "aov_event_type")
        box.prop(scene, "aov_hero")
        box.prop(scene, "aov_lead")
        row = box.row(align=True)
        step = row.operator("aov.step", text="Previous", icon="TRIA_LEFT")
        step.direction = -1
        step = row.operator("aov.step", text="Next", icon="TRIA_RIGHT")
        step.direction = 1
        rows = _filtered(scene)
        box.label(text=f"{len(rows)} events")
        now = scene.frame_current
        shown = [e for e in rows if _frame(scene, e["time"] - scene.aov_lead) >= now - 1][:scene.aov_rows]
        for e in shown:
            op = box.operator("aov.jump", text=describe(e))
            op.time = e["time"]
        box = layout.box()
        box.label(text="In-game camera")
        box.prop(scene, "aov_camp")
        box.prop(scene, "aov_zoom")
        box.prop(scene, "aov_follow")
        box.operator("aov.original_camera", icon="CAMERA_DATA")
        layout.operator("aov.clean_view", icon="HIDE_ON")
        helpers = director_helpers(scene)
        if helpers:
            hidden = all(obj.hide_render for obj in helpers)
            layout.operator("aov.clean_render", text="Show markers in renders" if hidden else "Clean render",
                            icon="RESTRICT_RENDER_ON" if hidden else "RESTRICT_RENDER_OFF")


CLASSES = (AOV_OT_load_events, AOV_OT_jump, AOV_OT_step, AOV_OT_camera, AOV_OT_clean_view,
           AOV_OT_clean_render, AOV_PT_panel)


def register():
    S = bpy.types.Scene
    S.aov_events_path = StringProperty(name="events.json", subtype="FILE_PATH")
    S.aov_window_start = FloatProperty(name="Window start (s)", default=0.0, min=0.0,
                                       description="window_start of the montage report")
    S.aov_event_type = EnumProperty(name="Type", items=EVENT_TYPES)
    S.aov_hero = EnumProperty(name="Hero", items=_hero_items)
    S.aov_lead = FloatProperty(name="Lead-in (s)", default=2.0, min=0.0)
    S.aov_rows = IntProperty(name="Rows", default=12, min=1, max=60)
    S.aov_camp = EnumProperty(name="View", items=[("blue", "Blue", ""), ("red", "Red", "")])
    S.aov_zoom = FloatProperty(name="Zoom", default=18.0, min=15.0, max=19.0)
    S.aov_follow = StringProperty(name="Follow hero", default="", description="Hero name prefix, e.g. Murad")
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
    for name in ("aov_events_path", "aov_window_start", "aov_event_type", "aov_hero", "aov_lead",
                 "aov_rows", "aov_camp", "aov_zoom", "aov_follow"):
        delattr(bpy.types.Scene, name)


if __name__ == "__main__":
    register()

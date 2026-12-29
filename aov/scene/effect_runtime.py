"""Play an effects folder (effect_export.py) back at any moment, however fine: numpy only, so it runs inside Blender.

    player = EffectPlayer(folder)
    for draw in player.draws(time, camera):      camera: Camera(position, right, up, forward) in Unity space
        draw.material, draw.position (n, 3), draw.attributes (n, k), draw.triangles (m, 3)

Particles are worked out from their birth, not stepped frame by frame: the same time always gives the same picture, so
slow motion, scrubbing and rendering frames out of order are all safe. The game seeds its particles at random; here the
seed is the number of the effect, so counts, sizes, colours and motion follow the game but single sparks do not.
Unity space throughout: x, y up, z; left-handed.
"""
from dataclasses import dataclass
import json
import math
from pathlib import Path

import numpy as np

STEPS = 48                                # points of a particle's path over its life
GRAVITY = 9.81
U = np.linspace(0, 1, STEPS + 1)
QUAD = np.array([[-.5, -.5], [-.5, .5], [.5, .5], [.5, -.5]])
QUAD_UV = np.array([[0., 0], [0, 1], [1, 1], [1, 0]])
QUAD_FACES = np.array([[0, 1, 2], [0, 2, 3]])
BUILT_IN = {"quad": (np.c_[QUAD, np.zeros(4)], QUAD_UV, QUAD_FACES)}
CHANNEL = {"r": "x", "g": "y", "b": "z", "a": "w"}
TRAIL_POINTS = 24
BEAM_POINTS = 17                          # enough for its width to follow the perspective
CURVE = 65                                # points of a width or colour along a trail


@dataclass
class Camera:
    position: np.ndarray
    right: np.ndarray
    up: np.ndarray
    forward: np.ndarray


@dataclass
class Draw:
    material: int
    order: tuple                          # what the game sorts by before distance
    position: np.ndarray
    attributes: np.ndarray
    triangles: np.ndarray


# --- small maths, all row-wise
def quaternion_matrix(q):
    q = q / np.maximum(np.linalg.norm(q, axis=-1, keepdims=True), 1e-9)
    x, y, z, w = np.moveaxis(q, -1, 0)
    return np.stack([np.stack([1 - 2 * (y*y + z*z), 2 * (x*y - z*w), 2 * (x*z + y*w)], -1),
                     np.stack([2 * (x*y + z*w), 1 - 2 * (x*x + z*z), 2 * (y*z - x*w)], -1),
                     np.stack([2 * (x*z - y*w), 2 * (y*z + x*w), 1 - 2 * (x*x + y*y)], -1)], -2)


def euler_matrix(angles):
    """Rotation matrices of Unity Euler angles in radians (z first, then x, then y)."""
    x, y, z = np.moveaxis(np.asarray(angles, float), -1, 0)
    cx, sx, cy, sy, cz, sz = np.cos(x), np.sin(x), np.cos(y), np.sin(y), np.cos(z), np.sin(z)
    return np.stack([np.stack([cy*cz + sy*sx*sz, -cy*sz + sy*sx*cz, sy*cx], -1),
                     np.stack([cx*sz, cx*cz, -sx], -1),
                     np.stack([-sy*cz + cy*sx*sz, sy*sz + cy*sx*cz, cy*cx], -1)], -2)


def axis_matrix(axis, angle):
    x, y, z = np.moveaxis(axis, -1, 0)
    c, s = np.cos(angle), np.sin(angle)
    t = 1 - c
    return np.stack([np.stack([t*x*x + c, t*x*y - s*z, t*x*z + s*y], -1),
                     np.stack([t*x*y + s*z, t*y*y + c, t*y*z - s*x], -1),
                     np.stack([t*x*z - s*y, t*y*z + s*x, t*z*z + c], -1)], -2)


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def look_matrix(forward, up=(0., 1., 0.)):
    f = unit(np.asarray(forward, float))
    side = np.cross(np.broadcast_to(up, f.shape), f)
    flat = np.linalg.norm(side, axis=-1) < 1e-6
    side = unit(np.where(flat[..., None], [1., 0, 0], side))
    return np.stack([side, np.cross(f, side), f], -1)


def compose(position, rotation, scale):
    out = np.zeros((len(position), 4, 4))
    out[:, :3, :3] = quaternion_matrix(rotation) * scale[:, None, :]
    out[:, :3, 3] = position
    out[:, 3, 3] = 1
    return out


def at_unit(table, u):
    """A sampled curve or gradient at u in 0..1."""
    k = np.clip(u, 0, 1) * (len(table) - 1)
    low = np.floor(k).astype(int)
    high = np.minimum(low + 1, len(table) - 1)
    w = k - low
    return table[low] * (1 - w[..., None] if table.ndim > 1 else 1 - w) + table[high] * (w[..., None] if table.ndim > 1 else w)


def divide(a, b):
    b = np.asarray(b, float)
    return np.where(b == 0, 0.0, a / np.where(b == 0, 1.0, b))


class System:
    """One particle system of a prefab with its curves looked up."""

    def __init__(self, player, row):
        self.player, self.node, self.children = player, row["node"], row["children"]
        self.renderer, self.shape_mesh, self.trail = row["renderer"], row["shape_mesh"], row.get("trail")
        s = self.settings = row["settings"]
        self.main, self.emission, self.shape = s["InitialModule"], s.get("EmissionModule"), s.get("ShapeModule")
        self.duration = max(s["lengthInSec"], 1e-3)
        self.looping, self.speed = bool(s["looping"]), s.get("simulationSpeed", 1.0)
        self.world = s["moveWithTransform"] == 1
        self.scaling = s.get("scalingMode", 1)
        top = self.main["startLifetime"]["c"]
        self.longest = max(float(player.arrays[k].max()) for k in top)
        module = s.get("TrailModule")
        if not (module and module["mode"] == 0):         # 1: a ribbon through all particles; no effect of a match had it
            self.trail = None
        self.linger = self.longest * (1 + max(float(player.arrays[k].max()) for k in module["lifetime"]["c"])) \
            if self.trail and not module["dieWithParticles"] else self.longest      # how long after a birth something is left

    def curve(self, value, u, r):
        low, high = (self.player.arrays[k] for k in value["c"])
        a = at_unit(low, u)
        return a if value["c"][0] == value["c"][1] else a + (at_unit(high, u) - a) * r

    def over_life(self, value, r):
        """(STEPS + 1, n) values of a curve over every particle's life."""
        low, high = (at_unit(self.player.arrays[k], U)[:, None] for k in value["c"])
        return low + (high - low) * r[None]

    def gradient(self, value, u, r):
        low, high = (self.player.arrays[k] for k in value["g"])
        if value["random"]:
            return at_unit(high, r)
        a = at_unit(low, u)
        return a if value["g"][0] == value["g"][1] else a + (at_unit(high, u) - a) * r[..., None]


class Particles:
    """Every particle one system of one effect emits, with its whole path."""

    def __init__(self, instance, system, births, places=None):
        rng = instance.rng(system.node + 1)
        n = self.count = len(births)
        self.birth = births
        main = system.main
        r = self.random = rng.random((n, 24))
        phase = births / system.duration
        u0 = phase - np.floor(phase) if system.looping else np.clip(phase, 0, 1)
        x, y, z = instance.scaling                       # ParticleHelper.Init: size, lifetime, speed
        self.life = np.maximum(system.curve(main["startLifetime"], u0, r[:, 0]) * y, 1e-3)
        speed = system.curve(main["startSpeed"], u0, r[:, 1]) * z
        size = system.curve(main["startSize"], u0, r[:, 2])
        three = main.get("size3D")
        self.size = np.stack([size, system.curve(main["startSizeY"], u0, r[:, 2]) if three else size,
                              system.curve(main["startSizeZ"], u0, r[:, 2]) if three else size], 1) * x
        turn = system.curve(main["startRotation"], u0, r[:, 3])
        flip = np.where(r[:, 4] < main.get("randomizeRotationDirection", 0), -1.0, 1.0)
        if main.get("rotation3D"):
            self.rotation = np.stack([system.curve(main["startRotationX"], u0, r[:, 3]),
                                      system.curve(main["startRotationY"], u0, r[:, 5]), turn], 1) * flip[:, None]
        else:
            self.rotation = np.stack([0 * turn, 0 * turn, turn * flip], 1)
        self.color = system.gradient(main["startColor"], u0, r[:, 6])
        local, direction = shape_points(system, rng, n, u0)
        self.shape_position = local
        # Emitter at birth. Scale: 0 and 1 scale the whole system, 2 only where particles are born.
        matrices = instance.node_matrices(system.node, instance.age_of(births, system))
        rotation, scale = split(matrices)
        own = instance.own_scale(system)
        s = {0: scale, 1: np.broadcast_to(own, (n, 3)), 2: scale}[system.scaling]
        self.birth_rotation, whole = rotation, np.ones((n, 3)) if system.scaling == 2 else s
        start = local * s
        velocity = direction * speed[:, None] * whole
        gravity = np.zeros((n, 3))
        gravity[:, 1] = -GRAVITY * system.curve(main["gravityModifier"], u0, r[:, 7])
        self.whole = whole
        if system.world:
            start = np.einsum("nij,nj->ni", rotation, start) + matrices[:, :3, 3]
            velocity = np.einsum("nij,nj->ni", rotation, velocity)
        else:
            gravity = np.einsum("nji,nj->ni", rotation, gravity)
        if places is not None:                           # born where a parent particle is
            start = start + places if system.world else start
        self.path, self.velocity = self.travel(system, start, velocity, gravity, rotation, whole, matrices[:, :3, 3])
        spin = system.settings.get("RotationModule")
        self.turned = np.zeros((STEPS + 1, n, 3))
        if spin:
            axes = (("x", 0), ("y", 1), ("curve", 2)) if spin["separateAxes"] else (("curve", 2),)
            for name, k in axes:
                rate = system.over_life(spin[name], r[:, 8 + k])
                self.turned[1:, :, k] = np.cumsum((rate[1:] + rate[:-1]) / 2, axis=0) * self.life / STEPS * flip

    def travel(self, system, start, velocity, gravity, rotation, scale, centre):
        n, dt, r = self.count, self.life / STEPS, self.random
        settings = system.settings
        path, speeds = np.empty((STEPS + 1, n, 3)), np.empty((STEPS + 1, n, 3))
        path[0] = start

        def vectors(module, first):
            """Module curves x, y, z over life as vectors of the space the particles move in."""
            v = np.stack([system.over_life(module[a], r[:, first + k]) for k, a in enumerate("xyz")], -1)
            wide = bool(module.get("inWorldSpace"))
            if wide and not system.world:
                return np.einsum("nji,snj->sni", rotation, v)
            v = v * (1 if wide else scale)
            return np.einsum("nij,snj->sni", rotation, v) if system.world and not wide else v
        moving, force = settings.get("VelocityModule"), settings.get("ForceModule")
        limit, noise = settings.get("ClampVelocityModule"), settings.get("NoiseModule")
        extra = vectors(moving, 11) if moving else np.zeros((STEPS + 1, 1, 3))
        push = vectors(force, 14) if force else np.zeros((STEPS + 1, 1, 3))
        rate = system.over_life(moving["speedModifier"], r[:, 17]) if moving and "speedModifier" in moving else np.ones((STEPS + 1, 1))
        orbit = radial = None
        if moving and "orbitalX" in moving:
            orbit = np.stack([system.over_life(moving[f"orbital{a}"], r[:, 18]) for a in "XYZ"], -1)
            radial = system.over_life(moving["radial"], r[:, 19]) if "radial" in moving else None
            orbit = orbit if np.abs(orbit).max(initial=0) > 1e-6 else None
            radial = radial if radial is not None and np.abs(radial).max(initial=0) > 1e-6 else None
        if limit:
            split_axes = limit["separateAxis"]
            caps = [system.over_life(limit[a], r[:, 20]) for a in (("x", "y", "z") if split_axes else ("magnitude",))]
            drag = system.over_life(limit["drag"], r[:, 21]) if "drag" in limit else None
        if noise:
            strength = np.stack([system.over_life(noise[k if noise["separateAxes"] or k == "strength" else "strength"], r[:, 22])
                                 for k in ("strength", "strengthY", "strengthZ")], -1)
            shift = r[:, 21:24] * 100
            scroll = system.over_life(noise["scrollSpeed"], r[:, 22]) if "scrollSpeed" in noise else np.zeros((STEPS + 1, 1))
        v = velocity.copy()
        for k in range(STEPS):
            v = v + (gravity + push[k]) * dt[:, None]
            if limit:
                if drag is not None:
                    v = v * np.clip(1 - drag[k] * dt, 0, 1)[:, None]
                damp = 1 - (1 - min(limit["dampen"], 1)) ** (dt * 30)
                if split_axes:
                    for axis in range(3):
                        over = np.maximum(np.abs(v[:, axis]) - np.abs(caps[axis][k]), 0)
                        v[:, axis] -= np.sign(v[:, axis]) * over * damp
                else:
                    length = np.linalg.norm(v, axis=1)
                    over = np.maximum(length - np.abs(caps[0][k]), 0)
                    v = v * (1 - divide(over * damp, length))[:, None]
            total = v + extra[k]
            here = path[k]
            if orbit is not None or radial is not None:
                offset = np.stack([system.over_life(moving[f"orbitalOffset{a}"], r[:, 18])[k] for a in "XYZ"], -1) \
                    if "orbitalOffsetX" in moving else 0
                around = here - offset - (centre if system.world else 0)
                if system.world:
                    around = np.einsum("nji,nj->ni", rotation, around)
                step = np.zeros((n, 3))
                if orbit is not None:
                    angle = np.linalg.norm(orbit[k], axis=-1)
                    turned = np.einsum("nij,nj->ni", axis_matrix(unit(orbit[k]), angle * dt * rate[k]), around)
                    step += (turned - around) / np.maximum(dt * np.maximum(np.abs(rate[k]), 1e-6), 1e-9)[:, None]
                if radial is not None:
                    step += unit(around) * radial[k][:, None]
                total = total + (np.einsum("nij,nj->ni", rotation, step) if system.world else step)
            if noise:
                total = total + ripple(here * noise["frequency"] + shift + scroll[k][:, None] * (U[k] * self.life)[:, None]) * strength[k]
            speeds[k] = total * rate[k][:, None]
            path[k + 1] = here + speeds[k] * dt[:, None]
        speeds[STEPS] = speeds[STEPS - 1]
        return path, speeds


def ripple(p):
    """A smooth, divergence-poor random field of about unit strength (stands in for Unity's curl noise)."""
    x, y, z = np.moveaxis(p * 2.2, -1, 0)
    return np.stack([np.sin(y * 1.3 + 1.7) * np.cos(z * 1.1 + 4.2) + .5 * np.sin(z * 2.3 + x),
                     np.sin(z * 1.2 + 2.9) * np.cos(x * 1.4 + .6) + .5 * np.sin(x * 2.1 + y),
                     np.sin(x * 1.25 + 5.1) * np.cos(y * 1.15 + 3.3) + .5 * np.sin(y * 2.2 + z)], -1) * .75


def shape_points(system, rng, n, phase):
    """Where particles are born and which way they leave, in the emitter's space (scale not applied)."""
    shape = system.shape
    ahead = np.tile([0., 0, 1], (n, 1))
    if not shape:
        return np.zeros((n, 3)), ahead
    kind, a = shape["type"], rng.random((n, 8))
    radius, thickness = shape["radius"]["value"], np.clip(shape.get("radiusThickness", 1), 0, 1)
    arc = shape["arc"]
    turn = math.radians(arc["value"])
    if arc.get("mode", 0) == 0:
        angle = a[:, 0] * turn
    elif arc["mode"] == 3:
        angle = np.arange(n) / max(n, 1) * turn
    else:
        angle = (np.arange(n) / max(n, 1) if not phase.any() else phase) * turn
    ring = np.stack([np.cos(angle), np.sin(angle), 0 * angle], 1)
    sphere = unit(rng.normal(size=(n, 3)))
    flat = np.sqrt((1 - thickness) ** 2 + (1 - (1 - thickness) ** 2) * a[:, 1])
    if kind in (0, 1, 2, 3):
        if kind > 1:
            sphere[:, 2] = np.abs(sphere[:, 2])
        depth = np.cbrt((1 - thickness) ** 3 + (1 - (1 - thickness) ** 3) * a[:, 1])
        position, direction = sphere * (radius * depth)[:, None], sphere
    elif kind in (4, 7, 8, 9):
        lean = math.radians(shape["angle"])
        direction = unit(ring * (np.sin(lean) * flat)[:, None] + ahead * math.cos(lean))
        position = ring * (radius * flat)[:, None]
        if kind in (8, 9):
            position = position + direction * (shape["length"] * a[:, 2])[:, None]
    elif kind in (5, 15, 16):
        position, direction = a[:, 1:4] - .5, ahead
        if kind == 15:
            side = np.argmax(np.abs(position), axis=1)
            position[np.arange(n), side] = np.sign(position[np.arange(n), side]) * .5
    elif kind in (10, 11):
        position, direction = ring * (radius * flat)[:, None], ring
    elif kind == 12:
        position = np.stack([(a[:, 1] * 2 - 1) * radius, 0 * angle, 0 * angle], 1)
        direction = np.tile([0., 1, 0], (n, 1))
    elif kind == 17:
        tube = a[:, 2] * 2 * math.pi
        out = ring * np.cos(tube)[:, None] + ahead * np.sin(tube)[:, None]
        position, direction = ring * radius + out * (shape["donutRadius"] * flat)[:, None], out
    elif kind == 18:
        position, direction = np.c_[a[:, 1:3] - .5, np.zeros(n)], ahead
    elif kind in (6, 13, 14) and system.shape_mesh:
        points, normals = system.player.mesh(system.shape_mesh)[:2]
        pick = rng.integers(0, len(points), n)
        position, direction = points[pick], normals[pick]
    else:
        position, direction = np.zeros((n, 3)), ahead
    turn = euler_matrix(np.radians(shape.get("m_Rotation", [0, 0, 0])))
    size = np.asarray(shape.get("m_Scale", [1, 1, 1]), float)
    position = (position * size) @ turn.T + shape.get("m_Position", [0, 0, 0])
    direction = unit((direction * size) @ turn.T)
    for amount, other in ((shape.get("randomDirectionAmount", 0), unit(rng.normal(size=(n, 3)))),
                          (shape.get("sphericalDirectionAmount", 0), unit(position + 1e-6))):
        if amount:
            direction = unit(direction * (1 - amount) + other * amount)
    if shape.get("randomPositionAmount"):
        position = position + rng.uniform(-1, 1, (n, 3)) * shape["randomPositionAmount"]
    return position, direction


def split(matrices):
    scale = np.linalg.norm(matrices[:, :3, :3], axis=1)
    return matrices[:, :3, :3] / np.maximum(scale, 1e-9)[:, None, :], scale


class Prefab:
    def __init__(self, player, row):
        self.nodes, self.clips, self.scripts = row["nodes"], row["clips"], row["scripts"]
        self.systems = [System(player, s) for s in row["systems"]]
        self.meshes, self.trails, self.lines = row["meshes"], row["trails"], row.get("lines", ())
        self.parents = [n["parent"] for n in self.nodes]
        self.tracks, self.floats = {}, []
        for clip in self.clips:
            for track in clip["tracks"]:
                self.tracks[track["node"]] = (clip, track)
            for values in clip["floats"]:
                self.floats.append((clip, values["node"], values["name"], player.arrays[values["values"]]))
        self.switched = {node for _, node, name, _ in self.floats if name == "m_IsActive"}
        self.spins = {s["node"]: s for s in self.scripts if "speedPerSecond" in s}
        self.offsets = {}
        for s in self.scripts:
            if "renderQueueOffset" in s:
                self.offsets[s["node"]] = s["renderQueueOffset"]


class Instance:
    def __init__(self, player, number, row):
        self.player, self.number, self.row = player, number, row
        self.prefab = player.prefab(row["prefab"])
        self.begin, self.stop, self.vanish = row["begin"], row["stop"], row["vanish"]
        self.scaling, self.speed = row["scaling"], row["speed"] or 1.0
        self.track = player.arrays_file[f"t{row['track']}"].astype(float)
        self.track_begin = row["track_begin"]
        self.far_end = player.arrays_file[f"t{row['beam']['track']}"].astype(float) if row.get("beam") else None
        self.ready = {}
        self.sources = {s.node: s for s in self.prefab.systems}
        self.driven = {c["node"] for s in self.prefab.systems for c in s.children}

    def rng(self, salt):
        return np.random.default_rng([self.player.seed, self.row["event"], salt])

    # --- where the nodes are; ages are seconds since the effect began
    def root(self, ages, track=None):
        rows, rate = self.track if track is None else track, self.player.fps
        k = np.clip((np.asarray(ages) + self.begin - self.track_begin) * rate, 0, len(rows) - 1)
        low = np.floor(k).astype(int)
        high = np.minimum(low + 1, len(rows) - 1)
        w = (k - low)[:, None, None]
        out = np.zeros((len(low), 4, 4))
        out[:, :3] = rows[low] * (1 - w) + rows[high] * w
        out[:, 3, 3] = 1
        return out

    def clip_place(self, clip, ages, count):
        t = np.asarray(ages) * (self.row["clip_speed"] or 1.0)
        t = np.mod(t, clip["length"]) if clip["loop"] else np.clip(t, 0, clip["length"])
        k = t / clip["length"] * (count - 1)
        low = np.floor(k).astype(int)
        return low, np.minimum(low + 1, count - 1), k - low

    def local(self, node, ages):
        n, row = len(ages), self.prefab.nodes[node]
        values = {"translation": row["position"], "rotation": row["rotation"], "scale": row["scale"]}
        values = {k: np.broadcast_to(np.asarray(v, float), (n, len(v))) for k, v in values.items()}
        if node in self.prefab.tracks:
            clip, track = self.prefab.tracks[node]
            for name in values:
                if name in track:
                    table = self.player.arrays[track[name]].astype(float)
                    low, high, w = self.clip_place(clip, ages, len(table))
                    a, b, w = table[low], table[high], w[:, None]
                    if name == "rotation":
                        b = np.where((a * b).sum(1, keepdims=True) < 0, -b, b)
                    values[name] = a * (1 - w) + b * w
        spin = self.prefab.spins.get(node)
        out = compose(values["translation"], values["rotation"], values["scale"])
        if spin:
            first, rate = (np.array([v[k] for k in "xyz"], float) if isinstance(v, dict) else np.asarray(v, float)
                           for v in (spin["initAngle"], spin["speedPerSecond"]))
            out[:, :3, :3] = euler_matrix(np.radians(first + np.outer(ages, rate))) * values["scale"][:, None, :]
        if node == 0:                                    # the event says where the prefab's root goes
            scale = np.ones((n, 3)) if self.row["own_scale"] else values["scale"]
            out = np.tile(np.eye(4), (n, 1, 1))
            out[:, :3, :3] *= (scale * self.row["root_scale"])[:, None, :]
        elif node in self.sources and self.scaling[0] != 1:
            out[:, :3, :3] *= self.scaling[0]
        return out

    def node_matrices(self, node, ages):
        ages = np.asarray(ages, float)
        out = self.local(node, ages)
        parent = self.prefab.parents[node]
        while parent >= 0:
            out = self.local(parent, ages) @ out
            parent = self.prefab.parents[parent]
        return self.root(ages) @ out

    def own_scale(self, system):
        scale = np.asarray(self.prefab.nodes[system.node]["scale"], float)
        return scale * (self.row["root_scale"] if system.node == 0 else self.scaling[0])

    def active(self, node, ages):
        """Whether a node and all its parents are switched on, per age."""
        on = np.ones(len(ages), bool)
        while node >= 0:
            if node in self.prefab.switched:
                for clip, where, name, values in self.prefab.floats:
                    if where == node and name == "m_IsActive":
                        low, _, _ = self.clip_place(clip, ages, len(values))
                        on &= values[low] > .5
            elif not self.prefab.nodes[node]["active"]:
                on[:] = False
            node = self.prefab.parents[node]
        return on

    def animated(self, node, age):
        """{uniform component: value} a clip or script gives a renderer now."""
        found = {}
        for clip, where, name, values in self.prefab.floats:
            if where == node and name.startswith("material."):
                low, high, w = self.clip_place(clip, np.array([age]), len(values))
                _, uniform, *part = name.split(".")
                found[f"{uniform}.{CHANNEL.get(part[0], part[0]) if part else 'x'}"] = float(values[low[0]] * (1 - w[0]) + values[high[0]] * w[0])
        for s in self.prefab.scripts:
            if s["node"] == node and "m_fScrollSpeedX" in s:
                found.update({"_MainTex_ST.x": s.get("m_fTilingX", 1), "_MainTex_ST.y": s.get("m_fTilingY", 1),
                              "_MainTex_ST.z": s.get("m_fOffsetX", 0) + s["m_fScrollSpeedX"] * age,
                              "_MainTex_ST.w": s.get("m_fOffsetY", 0) + s["m_fScrollSpeedY"] * age})
        return found

    # --- particles
    def switched_on(self, node):
        """Age at which a system starts to play: when its object is first active."""
        if not any(p in self.prefab.switched for p in self.line(node)):
            return 0.0 if self.active(node, np.zeros(1))[0] else None
        ages = np.arange(0, max(self.vanish - self.begin, .1), 1 / 60)
        on = self.active(node, ages)
        return float(ages[np.argmax(on)]) if on.any() else None

    def line(self, node):
        while node >= 0:
            yield node
            node = self.prefab.parents[node]

    def clock(self, system):
        return system.speed * self.speed

    def age_of(self, births, system):
        return self.starts[system.node] + (births + self.delays[system.node]) / self.clock(system)

    starts, delays = {}, {}

    def particles(self, system):
        """The system's particles, worked out the first time they are asked for."""
        if system.node not in self.ready:
            self.starts, self.delays = dict(self.starts), dict(self.delays)
            self.ready[system.node] = self.emit(system)
        return self.ready[system.node]

    def emit(self, system):
        start = self.switched_on(system.node)
        if start is None or not system.emission or system.node in self.driven and not self.parent_of(system):
            return None
        rng = self.rng(-system.node - 1 & 0xffff)
        self.starts[system.node] = start
        self.delays[system.node] = 0.0 if system.looping and system.settings["prewarm"] else \
            float(system.curve(system.settings["startDelay"], np.zeros(1), rng.random(1))[0])
        rate = self.clock(system)
        end = (min(self.stop, self.player.seconds) - self.begin - start) * rate - self.delays[system.node]
        if system.node in self.driven:
            return self.emit_children(system, rng)
        first = -system.longest if system.looping and system.settings["prewarm"] else 0.0
        # Only what can still be seen in the window matters of an effect that has run for minutes.
        first = max(first, (-self.begin - start) * rate - self.delays[system.node] - system.linger) if system.looping else first
        births = emission_times(system, rng, first, end)
        births = np.sort(np.r_[births, self.by_distance(system, first, end)])
        births = self.limited(system, births)
        return Particles(self, system, births) if len(births) else None

    def by_distance(self, system, first, end):
        rate = system.emission.get("rateOverDistance")
        if not rate or max(self.player.arrays[k].max() for k in rate["c"]) <= 0 or end <= first or not system.world:
            return np.zeros(0)
        clock = np.arange(first, end if system.looping else min(end, system.duration), 1 / 120)
        if len(clock) < 2:
            return np.zeros(0)
        place = self.node_matrices(system.node, self.age_of(clock, system))[:, :3, 3]
        count = np.cumsum(np.r_[0, np.linalg.norm(np.diff(place, axis=0), axis=1)]) * self.player.arrays[rate["c"][1]].mean()
        return np.interp(np.arange(1, int(count[-1]) + 1), count, clock)

    def limited(self, system, births):
        top = max(1, int(system.main["maxNumParticles"]))
        if len(births) <= top:
            return births
        longest, kept = system.longest * self.scaling[1], []
        for t in births:                                 # a full system waits until a particle has died
            if len(kept) < top or kept[-top] + longest <= t:
                kept.append(t)
        return np.array(kept)

    def parent_of(self, system):
        for other in self.prefab.systems:
            for child in other.children:
                if child["node"] == system.node and child["type"] in (0, 2) and other.node != system.node:
                    return other, child
        return None

    def emit_children(self, system, rng):
        """Particles born along (type 0) or at the end (type 2) of another system's particles."""
        other, child = self.parent_of(system)
        parents = self.particles(other)
        if parents is None:
            return None
        births, places = [], []
        for k in range(min(parents.count, 200)):
            if rng.random() > child["chance"]:
                continue
            life = parents.life[k]
            if child["type"] == 2:
                own = emission_times(system, rng, 0, system.duration)
                own, when = own[own <= .05], np.full((own <= .05).sum(), 1.0)
                births.append(parents.birth[k] + life + own)
            else:
                own = emission_times(system, rng, 0, life)
                when = own / life
                births.append(parents.birth[k] + own)
            places.append(along(parents.path[:, k], when))
        if not births or not sum(map(len, births)):
            return None
        births, places = np.concatenate(births), np.concatenate(places)
        ages = self.starts[other.node] + (births + self.delays[other.node]) / self.clock(other)
        births = (ages - self.starts[system.node]) * self.clock(system) - self.delays[system.node]
        order = np.argsort(births)
        births, places = births[order], places[order]
        emitter = self.node_matrices(system.node, self.age_of(births, system))
        if not other.world:
            r, s = split(self.node_matrices(other.node, ages[order]))
            places = np.einsum("nij,nj->ni", r, places * (s if other.scaling != 2 else 1)) \
                + self.node_matrices(other.node, ages[order])[:, :3, 3]
        system.world = True                              # children stay where they were born
        return Particles(self, system, births, places - emitter[:, :3, 3])


def along(path, when):
    k = np.clip(when, 0, 1) * STEPS
    low = np.floor(k).astype(int)
    high = np.minimum(low + 1, STEPS)
    return path[low] + (path[high] - path[low]) * (k - low)[:, None]


def emission_times(system, rng, first, end):
    """Birth times on the system's clock between two moments, from its rate and bursts."""
    if not system.looping:
        end = min(end, system.duration)
    if end <= first:
        return np.zeros(0)
    births = []
    rate = system.emission["rateOverTime"]
    if max(system.player.arrays[k].max() for k in rate["c"]) > 0:
        clock = np.arange(first, end + .01, .01)
        u = np.mod(clock, system.duration) / system.duration if system.looping else clock / system.duration
        level = system.curve(rate, u, np.full(len(u), rng.random()))
        total = np.cumsum(np.r_[0, np.maximum(level[:-1], 0) * .01])
        count = int(total[-1] + 1e-6)
        births.append(np.interp(np.arange(count) + 1 - (1 if first >= 0 and level[0] >= 20 else 0), total, clock))
    loops = range(math.floor(first / system.duration), math.ceil(end / system.duration)) if system.looping else (0,)
    for loop in loops:
        for burst in system.emission.get("m_Bursts") or ():
            cycles = burst.get("cycleCount", 1) or max(1, int(system.duration / max(burst["repeatInterval"], .01)))
            for cycle in range(min(cycles, 1000)):
                t = burst["time"] + cycle * burst["repeatInterval"]
                if t > system.duration or rng.random() > burst.get("probability", 1):
                    continue
                t += loop * system.duration
                count = int(round(float(system.curve(burst["countCurve"], np.zeros(1), rng.random(1))[0])))
                if first <= t < end + 1e-6 and count > 0:
                    births.append(np.full(count, t))
    return np.concatenate(births) if births else np.zeros(0)


class Batch:
    """Geometry of one material that is drawn together."""

    def __init__(self):
        self.parts, self.count = [], 0

    def add(self, position, normal, color, coords, triangles, uniforms, depth):
        self.parts.append((position, normal, color, coords, triangles + self.count, uniforms, depth))
        self.count += len(position)


class EffectPlayer:
    def __init__(self, folder, seed=7):
        folder = Path(folder)
        self.folder, self.seed = folder, seed
        self.data = json.loads((folder / "effects.json").read_text())
        self.fps, self.seconds = self.data["fps"], self.data["seconds"]
        self.arrays_file = np.load(folder / "arrays.npz")
        self.arrays = Arrays(self.arrays_file)
        self.materials = self.data["materials"]
        self.programs = {}
        self.prefabs, self.meshes, self.unknown = {}, {}, set()
        self.instances = [Instance(self, k, row) for k, row in enumerate(self.data["instances"])]

    def prefab(self, number):
        if number not in self.prefabs:
            self.prefabs[number] = Prefab(self, self.data["prefabs"][number])
        return self.prefabs[number]

    def mesh(self, key):
        """(positions, normals, colours, texture coordinates (n, 12), triangles per part)"""
        if key not in self.meshes:
            if key in BUILT_IN or key not in self.data["meshes"]:
                points, uv, faces = BUILT_IN["quad"]
                self.meshes[key] = (points, np.tile([0., 0, -1], (4, 1)), np.ones((4, 4)), np.pad(uv, ((0, 0), (0, 10))), [faces])
            else:
                row = self.data["meshes"][key]
                points = self.arrays[row["position"]].astype(float)
                n = len(points)
                get = lambda name, blank: self.arrays[row[name]].astype(float) if name in row else np.tile(blank, (n, 1))
                self.meshes[key] = (points, get("normal", [0., 1, 0]), get("color", [1., 1, 1, 1]),
                                    np.concatenate([get(f"uv{k}", [0.] * 4) for k in range(3)], 1),
                                    [np.array(t, int).reshape(-1, 3) for t in row["triangles"]])
        return self.meshes[key]

    # --- one moment
    def draws(self, time, camera, only=None):
        batches = {}
        for instance in self.instances:
            if instance.begin <= time < instance.vanish and (only is None or only(instance.row)):
                self.add_instance(batches, instance, time - instance.begin, camera)
        out = []
        for (material, order, _), batch in batches.items():
            order = (*order, -max(part[6] for part in batch.parts))
            draw = self.shade(material, order, batch, time, camera)
            if draw is not None:
                out.append(draw)
        return sorted(out, key=lambda d: d.order)

    def add_instance(self, batches, instance, age, camera):
        prefab, now = instance.prefab, np.array([age])
        for row in prefab.meshes:
            if instance.active(row["node"], now)[0]:
                self.add_mesh(batches, instance, row, age, camera)
        for row in prefab.trails:
            if instance.active(row["node"], now)[0]:
                self.add_trail(batches, instance, row, age, camera)
        if instance.far_end is not None:
            for row in prefab.lines:
                if instance.active(row["node"], now)[0]:
                    self.add_beam(batches, instance, row, age, camera)
        for system in prefab.systems:
            if system.renderer or system.trail:
                particles = instance.particles(system)
                if particles is not None and instance.active(system.node, now)[0]:
                    if system.renderer:
                        self.add_particles(batches, instance, system, particles, age, camera)
                    if system.trail:
                        self.add_trails(batches, instance, system, particles, age, camera)

    def put(self, batches, instance, node, numbers, order, *geometry, uniforms=None, camera=None):
        depth = float((geometry[0].mean(0) - camera.position) @ camera.forward)
        shift = sum(instance.prefab.offsets.get(n, 0) for n in instance.line(node))
        for number in numbers:
            row = self.materials[number]
            alone = 0 if row["state"]["dst"] == 1 else instance.number + 1      # adding light needs no order
            key = number, (order, row["queue"] + shift), alone
            batches.setdefault(key, Batch()).add(*geometry, uniforms or {}, depth)

    def add_mesh(self, batches, instance, row, age, camera):
        points, normals, colors, coords, parts = self.mesh(row["mesh"])
        data = self.data["meshes"].get(row["mesh"], {})
        if row.get("bones") and "bones" in data:
            binds = self.arrays[data["binds"]].astype(float)
            bones = np.stack([instance.node_matrices(b, [age])[0] for b in row["bones"]]) @ binds
            index, weight = self.arrays[data["bones"]].astype(int), self.arrays[data["weights"]].astype(float)
            matrix = (bones[index] * weight[..., None, None]).sum(1)
            points = np.einsum("nij,nj->ni", matrix[:, :3, :3], points) + matrix[:, :3, 3]
            normals = unit(np.einsum("nij,nj->ni", matrix[:, :3, :3], normals))
        else:
            matrix = instance.node_matrices(row["node"], [age])[0]
            points = points @ matrix[:3, :3].T + matrix[:3, 3]
            if abs(np.linalg.det(matrix[:3, :3])) > 1e-12:
                normals = unit(normals @ np.linalg.inv(matrix[:3, :3]))
        changed = instance.animated(row["node"], age)
        for k, faces in enumerate(parts):
            if row["materials"]:
                numbers = row["materials"][min(k, len(row["materials"]) - 1)]
                self.put(batches, instance, row["node"], numbers, row["order"], points, normals, colors, coords, faces,
                         uniforms=changed, camera=camera)

    def add_trail(self, batches, instance, row, age, camera):
        ages = age - np.linspace(0, row["time"], TRAIL_POINTS)
        ages = ages[ages >= 0]
        if len(ages) < 2 or not row["materials"]:
            return
        path = instance.node_matrices(row["node"], ages)[:, :3, 3]
        self.ribbon(batches, instance, row["node"], row["materials"][0], row["order"], path, self.arrays[row["width"]],
                    self.arrays[row["color"]], row["texture_mode"], camera, instance.animated(row["node"], age))

    def add_beam(self, batches, instance, row, age, camera):
        """A line from one actor to another: a rope, a chain, lightning."""
        near, far = instance.root([age])[0, :3, 3], instance.root([age], instance.far_end)[0, :3, 3]
        length, repeat = float(np.linalg.norm(far - near)), instance.row["beam"]["repeat"]
        if length < 1e-3 or not row["materials"]:
            return
        uniforms = instance.animated(row["node"], age)
        if repeat is not None:
            uniforms = {**uniforms, "_MainTex_ST.x": repeat * length, "_MainTex_ST.y": 1.0}
        path = near + np.linspace(0, 1, BEAM_POINTS)[:, None] * (far - near)
        self.ribbon(batches, instance, row["node"], row["materials"][0], row["order"], path, self.arrays[row["width"]],
                    self.arrays[row["color"]], row["texture_mode"], camera, uniforms)

    def ribbon(self, batches, instance, node, numbers, order, path, width, color, mode, camera, uniforms, tint=1.0):
        steps = np.linalg.norm(np.diff(path, axis=0), axis=1)
        length = np.r_[0, np.cumsum(steps)]
        if length[-1] < 1e-3:
            return
        u = length / length[-1]
        along_path = unit(np.gradient(path, axis=0))
        side = unit(np.cross(along_path, path - camera.position))
        half = (at_unit(width, u) / 2)[:, None] * side
        points = np.concatenate([path + half, path - half])
        n = len(path)
        across = length if mode == 1 else u
        coords = np.zeros((2 * n, 12))
        coords[:, 0], coords[:n, 1] = np.r_[across, across], 1
        colors = np.tile(at_unit(color, u), (2, 1)) * tint
        k = np.arange(n - 1)
        faces = np.concatenate([np.stack([k, k + 1, k + n], 1), np.stack([k + 1, k + n + 1, k + n], 1)])
        self.put(batches, instance, node, numbers, order, points, np.tile(-camera.forward, (2 * n, 1)), colors, coords, faces,
                 uniforms=uniforms, camera=camera)

    @staticmethod
    def size_and_color(system, p, which, u, whole):
        """Of some particles at the shares u of their lives."""
        size, color, r = p.size[which], p.color[which], p.random[which]
        grow, fade = system.settings.get("SizeModule"), system.settings.get("ColorModule")
        if grow:
            if grow["separateAxes"]:
                size = size * np.stack([system.curve(grow[n], u, r[:, 9]) for n in ("curve", "y", "z")], 1)
            else:
                size = size * system.curve(grow["curve"], u, r[:, 9])[:, None]
        if fade:
            color = color * system.gradient(fade["gradient"], u, r[:, 10])
        return size * np.abs(whole), np.clip(color, 0, 1)

    def add_trails(self, batches, instance, system, p, age, camera):
        """The band each particle draws behind itself (TrailModule, mode "Particles"); its head has u = 0."""
        module, clock = system.settings["TrailModule"], instance.clock(system)
        a = (age - instance.starts[system.node]) * clock - instance.delays[system.node] - p.birth
        r = p.random
        phase = np.mod(p.birth, system.duration) / system.duration
        lasts = system.curve(module["lifetime"], phase, r[:, 16]) * p.life          # a share of the particle's own life
        if module["sizeAffectsLifetime"]:
            lasts = lasts * p.size[:, 0]
        gone = p.life if module["dieWithParticles"] else p.life + lasts
        shown = np.flatnonzero((a > 0) & (a < gone) & (r[:, 17] <= module["ratio"]) & (lasts > 1e-4))
        if not len(shown) or not system.trail["materials"]:
            return
        u = np.clip(a[shown] / p.life[shown], 0, 1)
        emitter = instance.node_matrices(system.node, [age])
        rotation, scale = split(emitter)
        whole = {0: scale[0], 1: instance.own_scale(system), 2: np.ones(3)}[system.scaling]
        size, color = self.size_and_color(system, p, shown, u, whole)
        tint = system.gradient(module["colorOverLifetime"], u, r[shown, 16])
        if module["inheritParticleColor"]:
            tint = tint * color
        share = np.linspace(0, 1, CURVE)
        uniforms = instance.animated(system.node, age)
        for k, n in enumerate(shown):
            ages = a[n] - np.linspace(0, lasts[n], TRAIL_POINTS)
            ages = ages[(ages >= 0) & (ages <= p.life[n])]
            if len(ages) < 2:
                continue
            path = along(p.path[:, n], ages / p.life[n])
            if not system.world:
                turns, places = rotation, emitter[:, :3, 3]
                if module["worldSpace"]:                 # each point stays where the emitter was at that moment
                    then = instance.node_matrices(system.node, age - (a[n] - ages) / clock)
                    turns, places = split(then)[0], then[:, :3, 3]
                path = np.einsum("nij,nj->ni", np.broadcast_to(turns, (len(path), 3, 3)), path) + places
            same = np.full(CURVE, r[n, 18])
            width = system.curve(module["widthOverTrail"], share, same) * (size[k, 0] if module["sizeAffectsWidth"] else abs(whole[0]))
            self.ribbon(batches, instance, system.node, system.trail["materials"][0], system.trail["order"], path, width,
                        system.gradient(module["colorOverTrail"], share, same) * tint[k], module["textureMode"], camera, uniforms)

    def add_particles(self, batches, instance, system, p, age, camera):
        clock = (age - instance.starts[system.node]) * instance.clock(system) - instance.delays[system.node]
        a = clock - p.birth
        alive = np.flatnonzero((a >= 0) & (a < p.life))
        renderer = system.renderer
        if not len(alive) or not renderer["materials"]:
            return
        u, r = a[alive] / p.life[alive], p.random[alive]
        k = np.minimum((u * STEPS).astype(int), STEPS - 1)
        w = (u * STEPS - k)[:, None]
        place = p.path[k, alive] * (1 - w) + p.path[k + 1, alive] * w
        velocity = p.velocity[k, alive] * (1 - w) + p.velocity[k + 1, alive] * w
        turn = p.rotation[alive] + p.turned[k, alive] * (1 - w) + p.turned[k + 1, alive] * w
        emitter = instance.node_matrices(system.node, [age])
        rotation, scale = split(emitter)
        rotation, scale = rotation[0], scale[0]
        whole = {0: scale, 1: instance.own_scale(system), 2: np.ones(3)}[system.scaling]
        if not system.world:
            place = place @ rotation.T + emitter[0, :3, 3]
            velocity = velocity @ rotation.T
        size, color = self.size_and_color(system, p, alive, u, whole)
        sheet = sheet_frames(system, u, r, p.life[alive])
        mode, align = renderer["m_RenderMode"], renderer.get("m_RenderAlignment", 0)
        view = np.stack([camera.right, camera.up, camera.forward], 1)
        frame = {0: view, 1: np.eye(3), 2: rotation, 3: view, 4: view}[align]
        count = len(alive)
        if mode == 4:
            frames = np.broadcast_to(frame, (count, 3, 3)) if align != 4 else look_matrix(velocity)
            if system.main.get("rotation3D") or not np.abs(turn[:, 2]).max() > 0:
                own = euler_matrix(turn)
            else:
                out = p.shape_position[alive] * [1, 1, 0]
                far = np.linalg.norm(out, axis=1, keepdims=True) > 1e-4
                own = axis_matrix(unit(np.where(far, np.cross([0., 0, 1], out), [0., 0, -1])), turn[:, 2])
            points, normals, tints, coords, parts = self.mesh(renderer["meshes"][0] if renderer["meshes"] else "quad")
            matrices = frames @ own
            pivot = np.asarray(renderer.get("m_Pivot", [0, 0, 0]), float) * 2
            local = (points[None] + pivot) * size[:, None]
            world = np.einsum("nij,nvj->nvi", matrices, local) + place[:, None]
            normal = np.einsum("nij,vj->nvi", matrices, normals)
            v = len(points)
            faces = np.concatenate(parts)
            faces = (faces[None] + np.arange(count)[:, None, None] * v).reshape(-1, 3)
            uv, tint = np.tile(coords[None], (count, 1, 1)), color[:, None] * tints[None]
        else:
            corner = QUAD[None] + np.asarray(renderer.get("m_Pivot", [0, 0, 0]), float)[:2]
            uv = np.zeros((count, 4, 12))
            uv[..., :2] = QUAD_UV
            v, faces = 4, (QUAD_FACES[None] + np.arange(count)[:, None, None] * 4).reshape(-1, 3)
            tint = np.repeat(color[:, None], 4, 1)
            if mode == 1:
                speed = np.linalg.norm(velocity, axis=1)
                heading = np.where(speed[:, None] > 1e-5, unit(velocity), rotation[:, 2])
                length = size[:, 1] * renderer["m_LengthScale"] + speed * renderer["m_VelocityScale"]
                side = unit(np.cross(heading, place - camera.position))
                tail = place - heading * length[:, None]
                half = side * size[:, :1] / 2
                world = np.stack([place - half, place + half, tail + half, tail - half], 1)
            else:
                if mode == 2:
                    x, y, size = np.array([1., 0, 0]), np.array([0., 0, 1]), size * math.cos(math.pi / 4)
                elif mode == 3:
                    x, y, size = unit(camera.right * [1, 0, 1]), np.array([0., 1, 0]), size * math.cos(math.pi / 4)
                else:
                    x, y = frame[:, 0], frame[:, 1]
                if system.main.get("rotation3D") and mode == 0:
                    own = euler_matrix(turn * [1, 1, -1])
                    flat = np.concatenate([corner * size[:, None, :2], np.zeros((count, 4, 1))], 2)
                    world = place[:, None] + np.einsum("ij,njk,nvk->nvi", frame, own, flat)
                else:
                    c, s = np.cos(turn[:, 2])[:, None], np.sin(turn[:, 2])[:, None]
                    flat = corner * size[:, None, :2]
                    across, along_y = flat[..., 0] * c + flat[..., 1] * s, flat[..., 1] * c - flat[..., 0] * s
                    world = place[:, None] + across[..., None] * x + along_y[..., None] * y
            normal = np.broadcast_to(-camera.forward, world.shape)
        coords = self.streams(system, renderer, uv, sheet, u, r, p, alive, size, velocity, place)
        order = np.argsort(-((place - camera.position) @ camera.forward), kind="stable") if len(faces) // max(count, 1) <= 2 else None
        if order is not None:
            faces = faces.reshape(count, -1, 3)[order].reshape(-1, 3)
        self.put(batches, instance, system.node, renderer["materials"][0], renderer["m_SortingOrder"], world.reshape(-1, 3),
                 normal.reshape(-1, 3), tint.reshape(-1, 4), coords.reshape(count * v, -1), faces,
                 uniforms=instance.animated(system.node, age), camera=camera)

    @staticmethod
    def streams(system, renderer, uv, sheet, u, r, p, alive, size, velocity, place):
        """Texture coordinates a particle's vertices carry: UV and, when asked for, the custom vertex streams."""
        count, v = uv.shape[:2]
        spread = lambda x: np.repeat(np.asarray(x, float).reshape(count, 1, -1), v, 1)
        first, second, blend = sheet
        uv1 = uv[..., :2] * spread(first[:, 2:]) + spread(first[:, :2])
        uv2 = uv[..., :2] * spread(second[:, 2:]) + spread(second[:, :2])
        if not renderer.get("m_UseCustomVertexStreams"):
            return np.concatenate([uv1, uv2, spread(blend), np.zeros((count, v, 7))], 2)
        module = system.settings.get("CustomDataModule")

        def custom(which):
            if not module or not module[f"mode{which}"]:
                return np.zeros((count, 4))
            if module[f"mode{which}"] == 2:
                return system.gradient(module[f"color{which}"], u, r[:, 15 + which])
            return np.stack([system.curve(module[f"vector{which}_{k}"], u, r[:, 15 + which]) for k in range(4)], 1)
        columns = []
        for stream in renderer["m_VertexStreams"]:
            if stream in (0, 1, 2, 3):
                continue
            columns.append(uv1 if stream == 4 else uv2 if stream == 5 else uv[..., 4:6] if stream == 6 else uv[..., 8:10] if stream == 7
                           else spread(blend) if stream == 8 else spread(place) if stream == 10
                           else spread(size[:, :stream - 11]) if stream in (12, 13, 14) else spread(velocity) if stream == 19
                           else spread(np.linalg.norm(velocity, axis=1)) if stream == 20 else spread(u) if stream == 21
                           else spread(1 / p.life[alive]) if stream == 22 else spread(r[:, 11:11 + stream - 22]) if 23 <= stream <= 26
                           else spread(r[:, 15:15 + stream - 26]) if 27 <= stream <= 30
                           else spread(custom(0)[:, :stream - 30]) if 31 <= stream <= 34
                           else spread(custom(1)[:, :stream - 34]) if 35 <= stream <= 38 else np.zeros((count, v, 1)))
        out = np.concatenate(columns, 2) if columns else uv1
        return np.pad(out, ((0, 0), (0, 0), (0, max(0, 12 - out.shape[2]))))

    # --- the vertex stage of the material's shader
    def shade(self, number, order, batch, time, camera):
        material = self.materials[number]
        if number not in self.programs:
            scope = {}
            exec(compile(material["vertex"], material["name"], "exec"), scope)        # written by our own glsl.py
            self.programs[number] = scope["run"]
        parts = sorted(batch.parts, key=lambda part: -part[6])
        position, normal, color, coords = (np.concatenate([part[k] for part in batch.parts]) for k in range(4))
        triangles = np.concatenate([part[4] for part in parts])
        n = len(position)
        inputs = {"in_POSITION0": position, "in_NORMAL0": normal, "in_COLOR0": color, "in_TEXCOORD0": coords[:, :4],
                  "in_TEXCOORD1": coords[:, 4:8], "in_TEXCOORD2": coords[:, 8:12]}
        fixed = {"_WorldSpaceCameraPos.x": camera.position[0], "_WorldSpaceCameraPos.y": camera.position[1],
                 "_WorldSpaceCameraPos.z": camera.position[2], "_Time.x": time / 20, "_Time.y": time, "_Time.z": time * 2,
                 "_Time.w": time * 3}
        fixed.update({f"unity_MatrixV[{k}].z": -camera.forward[k] for k in range(3)})

        def get(name):
            stem, _, part = name.rpartition(".")
            if stem in inputs:
                table, column = inputs[stem], "xyzw".index(part)
                return table[:, column] if column < table.shape[1] else 1.0
            if any(name in part_[5] for part_ in batch.parts):
                rest = material["resting"].get(name, 0.0)
                return np.concatenate([np.full(len(part_[0]), part_[5].get(name, rest)) for part_ in batch.parts])
            if name in material["resting"]:
                return material["resting"][name]
            if name in fixed:
                return fixed[name]
            self.unknown.add(name)
            return 0.0
        with np.errstate(all="ignore"):
            x, y, z, *values = self.programs[number](np, divide, get, lambda name, u, v: np.ones(np.shape(u) + (4,)))
        out = np.empty((n, 3))
        out[:, 0], out[:, 1], out[:, 2] = x, y, z
        attributes = np.zeros((n, len(values)))
        for k, value in enumerate(values):
            attributes[:, k] = value
        if not np.isfinite(out).all():
            return None
        return Draw(number, order, out, np.nan_to_num(attributes, posinf=0, neginf=0), triangles)


class Arrays:
    """arrays[k] of an npz file, read once."""

    def __init__(self, file):
        self.file, self.kept = file, {}

    def __getitem__(self, k):
        if k not in self.kept:
            self.kept[k] = self.file[f"a{k}"]
        return self.kept[k]


def sheet_frames(system, u, r, life):
    """((offset x, y, width, height) of the frame, of the next frame, blend) of the texture sheet module."""
    module, n = system.settings.get("UVModule"), len(u)
    full = np.tile([0., 0, 1, 1], (n, 1))
    if not module or module.get("mode", 0) != 0:
        return full, full, np.zeros(n)
    wide, high = max(1, module["tilesX"]), max(1, module["tilesY"])
    row_only = module["animationType"] == 1
    frames = wide if row_only else wide * high
    if module.get("timeMode", 0) == 2:
        position = u * life * module.get("fps", 30) / frames
    else:
        position = system.curve(module["frameOverTime"], u, r[:, 12]) * module.get("cycles", 1)
    index = (position + system.curve(module["startFrame"], np.zeros(n), r[:, 13])) * frames
    index = np.where(index >= frames, np.mod(index, frames), index).clip(0, frames - 1e-4)
    low = np.floor(index + 1e-4).astype(int) % frames

    def tile(frame):
        if row_only:
            row = np.floor(r[:, 14] * high).astype(int) if module.get("rowMode", 1) == 1 else module.get("rowIndex", 0)
            x, y = frame, row
        else:
            x, y = frame % wide, frame // wide
        return np.stack([x / wide, 1 - (y + 1) / high, np.full(n, 1 / wide), np.full(n, 1 / high)], 1)
    return tile(low), tile((low + 1) % frames), index - np.floor(index)

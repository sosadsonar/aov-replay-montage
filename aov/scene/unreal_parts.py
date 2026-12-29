"""What a shot needs on its way to Unreal Engine, without Blender and without Unreal: numbers in, files out.

    write_glb(path, meshes)            static meshes with up to eight texture coordinates, in Blender's axes and metres
    hlsl(row)                          the game's fragment shader as the body of a Custom node, its constants as parameters
    evaluate(row, attributes, look_up) the same shader in numpy, for the light an effect throws on its surroundings
    lamps(draws, ...)                  one lamp per hero nearby, as bright as the effects around them
    Spark                              the travelling light of a film: a core and the sparks it leaves behind
    normal_map(picture), grass(...)    surfaces and blades that the game's low models do not have

The game blends in gamma numbers, Unreal in linear light. hlsl() turns the finished colour into light, so an effect keeps its hue and
its shape but adds up like light does; two factors of the project (glow of adding and of covering effects) set the strength.
"""
import hashlib
import json
from pathlib import Path
import struct

import numpy as np

COORDS = 8                                # texture coordinates a static mesh can have; two numbers each
PLAIN = {"white": 1.0, "black": 0.0, "gray": .5, "grey": .5, "bump": .5}


# --- files
def off_the_lens(corners, eye, ahead, near=0.0):
    """Which triangles (n, 3, 3) may stay: not those that face the lens so near that one of them would cover the whole picture, nor any closer than near.

    Those just behind the lens go too: within one picture the camera moves on, and a face it passes through veils that picture."""
    sides = np.roll(corners, -1, 1) - corners
    normal = np.cross(sides[:, 0], sides[:, 1])
    normal /= np.maximum(np.linalg.norm(normal, axis=1), 1e-9)[:, None]
    way = corners.mean(1) - eye
    size = np.linalg.norm(sides, axis=2).max(1)
    return (np.linalg.norm(corners - eye, axis=2).min(1) >= near) & ~((np.abs(normal @ ahead) > .6) & (np.linalg.norm(way, axis=1) < .5 * size))


def write_glb(path, meshes):
    """meshes: [(name, [{"position": (n, 3), "triangles": (m, 3), "material": str, "normal": .., "coords": (n, k)}, ...]), ...]"""
    blob, views, accessors, out, materials, nodes = bytearray(), [], [], [], {}, []

    def accessor(array, kind, component, target, bounds=False):
        while len(blob) % 4:
            blob.append(0)
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": array.nbytes, "target": target})
        blob.extend(array.tobytes())
        row = {"bufferView": len(views) - 1, "componentType": component, "count": len(array) if array.ndim > 1 else array.size, "type": kind}
        if bounds:
            row.update(min=array.min(0).tolist(), max=array.max(0).tolist())
        accessors.append(row)
        return len(accessors) - 1
    turn = lambda v: np.ascontiguousarray(np.stack([v[:, 0], v[:, 2], -v[:, 1]], 1), np.float32)
    for name, parts in meshes:
        primitives = []
        for part in parts:
            if not len(part["triangles"]):
                continue
            attributes = {"POSITION": accessor(turn(part["position"]), "VEC3", 5126, 34962, True)}
            if part.get("normal") is not None:
                attributes["NORMAL"] = accessor(turn(part["normal"]), "VEC3", 5126, 34962)
            coords = part.get("coords")
            if coords is not None:
                coords = np.pad(coords, ((0, 0), (0, coords.shape[1] % 2)))
                for k in range(min(coords.shape[1] // 2, COORDS)):
                    attributes[f"TEXCOORD_{k}"] = accessor(np.ascontiguousarray(coords[:, 2 * k:2 * k + 2], np.float32), "VEC2", 5126, 34962)
            number = materials.setdefault(part["material"], len(materials))
            primitives.append({"attributes": attributes, "material": number,
                               "indices": accessor(np.ascontiguousarray(part["triangles"], np.uint32).ravel(), "SCALAR", 5125, 34963)})
        if primitives:
            out.append({"name": name, "primitives": primitives})
            nodes.append({"name": name, "mesh": len(out) - 1})
    while len(blob) % 4:
        blob.append(0)
    head = {"asset": {"version": "2.0", "generator": "aov-montage"}, "scene": 0, "scenes": [{"nodes": list(range(len(nodes)))}], "nodes": nodes,
            "meshes": out, "materials": [{"name": m} for m in materials], "accessors": accessors, "bufferViews": views,
            "buffers": [{"byteLength": len(blob)}]}
    text = json.dumps(head, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    with Path(path).open("wb") as file:
        file.write(struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(text) + 8 + len(blob)))
        file.write(struct.pack("<I4s", len(text), b"JSON") + text + struct.pack("<I4s", len(blob), b"BIN\0"))
        file.write(blob)
    return len(out)


# --- the game's shaders
BINARY = {"add": "({} + {})", "sub": "({} - {})", "mul": "({} * {})", "div": "({0} / (abs({1}) < 1e-6 ? 1e-6 : {1}))", "min": "min({}, {})",
          "max": "max({}, {})", "pow": "pow(max({}, 1e-6), {})", "mod": "({0} - {1} * floor({0} / {1}))", "atan2": "atan2({}, {})",
          "lt": "({} < {} ? 1.0 : 0.0)", "le": "({} <= {} ? 1.0 : 0.0)", "eq": "(abs({} - {}) < 1e-6 ? 1.0 : 0.0)",
          "ne": "(abs({} - {}) < 1e-6 ? 0.0 : 1.0)", "and": "({} * {})", "or": "max({}, {})"}
UNARY = {"neg": "(-{})", "not": "(1.0 - {})", "exp2": "exp2({})", "log2": "log2(max({}, 1e-6))", "log": "log(max({}, 1e-6))", "fract": "frac({})",
         "abs": "abs({})", "floor": "floor({})", "ceil": "ceil({})", "sqrt": "sqrt(max({}, 0.0))", "exp": "exp({})", "sin": "sin({})", "cos": "cos({})",
         "tan": "tan({})", "asin": "asin({})", "acos": "acos({})", "atan": "atan({})", "sign": "sign({})", "round": "round({})", "trunc": "trunc({})"}


def blending(state):
    """(source factor, target factor, drawn over everything, solid)"""
    source, target = int(round(state["src"])), int(round(state["dst"]))
    return source, target, int(round(state["ztest"])) == 8, source == 1 and target == 0


def hlsl(row):
    """{"code", "samplers": names in the order of the inputs T0.., "constants": values of K0.., "over", "solid", "key"}

    The code expects U0..U7 (float2) and gives float4(light, cover); rows with the same key can share one material."""
    lines, samplers, constants, seen = [], [], [], {}

    def number(value):
        return f"{value:.7g}" if any(c in f"{value:.7g}" for c in ".en") else f"{value:.7g}.0"
    source, target, over, solid = blending(row["state"])
    for k, (op, *args) in enumerate(row["fragment"]):
        if op == "const":
            text = f"K[{len(constants)}]"
            constants.append(float(args[0]))
        elif op == "attribute":
            text = f"U{args[0] // 2}.{'xy'[args[0] % 2]}" if args[0] < 2 * COORDS else "0.0"
        elif op == "tex":
            name, u, v, channel = args
            if name not in samplers and row["samplers"][name] not in PLAIN:
                samplers.append(name)
            if name in samplers:
                place = seen.get((name, u, v))
                if place is None:
                    place = seen[name, u, v] = f"t{k}"
                    n = samplers.index(name)
                    lines.append(f"float4 t{k} = Texture2DSample(T{n}, T{n}Sampler, float2(v{u}, 1.0 - v{v}));")
                text = f"{place}.{'rgba'[channel]}"
            else:
                blank = row["samplers"][name]
                text = number(PLAIN[blank] if channel < 3 else 0.0 if blank == "black" else 1.0)
        elif op == "select":
            text = "(v{0} > 0.5 ? v{1} : v{2})".format(*args)
        else:
            table = BINARY if op in BINARY else UNARY
            if op not in table:
                raise ValueError(f"no HLSL for {op}")
            text = table[op].format(*(f"v{a}" for a in args))
        lines.append(f"float v{k} = {text};")
    r, g, b, a, off = row["outputs"]
    lines += [f"float3 c = saturate(float3(v{r}, v{g}, v{b}));", f"float a = saturate(v{a});", f"float keep = 1.0 - saturate(v{off});"]
    factor = {0: "0.0", 1: "1.0", 3: "c", 5: "a", 6: "(1.0 - c)", 7: "1.0", 8: "0.0", 9: "a", 10: "(1.0 - a)"}
    lines.append(f"float3 through = float3(1,1,1) * {factor.get(target, '0.0')};")
    if source == 2:
        lines += ["float3 share = float3(0,0,0);", "through += c;"]
    elif source == 4:
        lines += ["float3 share = float3(1,1,1);", "through -= c;"]
    else:
        lines.append(f"float3 share = float3(1,1,1) * {factor.get(source, '0.0')};")
    adding = target in (1, 7)
    if adding:                                           # what adds in gamma numbers: soft tails stay soft
        lines.append("float3 light = pow(c * share, 1.9) * GlowAdd;")
    else:
        lines.append("float3 light = pow(c, 2.2) * share * GlowMix;")
    lines += ["float cover = saturate(1.0 - dot(saturate(through), float3(1,1,1) / 3.0));", "return float4(light * keep, cover * keep);"]
    if constants:                                        # one float4 parameter holds four of them
        lines.insert(0, f"float K[{len(constants)}] = {{{', '.join(f'C{k // 4}.{chr(120 + k % 4) if k % 4 < 3 else chr(119)}' for k in range(len(constants)))}}};")
    code = "\n".join(lines)
    key = hashlib.sha1(json.dumps([code, over, solid]).encode()).hexdigest()[:12]
    return {"code": code, "samplers": samplers, "constants": constants, "over": over, "solid": solid, "key": key}


def evaluate(row, attributes, look_up):
    """(n, 3) light and (n,) cover of a shader at points with these attributes; look_up(picture, u, v) -> (n, 4)."""
    n, values, seen = len(attributes), [], {}
    safe = lambda x: np.maximum(x, 1e-6)
    two = {"add": np.add, "sub": np.subtract, "mul": np.multiply, "div": lambda a, b: a / np.where(np.abs(b) < 1e-6, 1e-6, b), "min": np.minimum,
           "max": np.maximum, "pow": lambda a, b: safe(a) ** b, "mod": np.mod, "atan2": np.arctan2, "lt": lambda a, b: (a < b) * 1.0,
           "le": lambda a, b: (a <= b) * 1.0, "eq": lambda a, b: (np.abs(a - b) < 1e-6) * 1.0, "ne": lambda a, b: (np.abs(a - b) >= 1e-6) * 1.0,
           "and": np.multiply, "or": np.maximum}
    one = {"neg": np.negative, "not": lambda a: 1 - a, "exp2": np.exp2, "log2": lambda a: np.log2(safe(a)), "log": lambda a: np.log(safe(a)),
           "fract": lambda a: a - np.floor(a), "sqrt": lambda a: np.sqrt(np.maximum(a, 0)), "asin": np.arcsin, "acos": np.arccos, "atan": np.arctan}
    with np.errstate(all="ignore"):
        for op, *args in row["fragment"]:
            if op == "const":
                value = np.full(n, float(args[0]))
            elif op == "attribute":
                value = attributes[:, args[0]].astype(float) if args[0] < attributes.shape[1] else np.zeros(n)
            elif op == "tex":
                name, u, v, channel = args
                picture = row["samplers"][name]
                if picture in PLAIN:
                    value = np.full(n, PLAIN[picture] if channel < 3 else 0.0 if picture == "black" else 1.0)
                else:
                    if (name, u, v) not in seen:
                        seen[name, u, v] = look_up(picture, values[u], values[v])
                    value = seen[name, u, v][:, channel]
            elif op == "select":
                value = np.where(values[args[0]] > .5, values[args[1]], values[args[2]])
            elif op in two:
                value = two[op](values[args[0]], values[args[1]])
            else:
                value = one.get(op, getattr(np, op, None))(values[args[0]])
            values.append(value)
    r, g, b, a, off = (np.nan_to_num(values[k]) for k in row["outputs"])
    c, a, keep = np.clip(np.stack([r, g, b], 1), 0, 1), np.clip(a, 0, 1)[:, None], 1 - np.clip(off, 0, 1)[:, None]
    source, target, _, _ = blending(row["state"])
    factor = lambda kind: {0: 0.0, 1: 1.0, 3: c, 5: a, 6: 1 - c, 7: 1.0, 9: a, 10: 1 - a}.get(kind, 0.0) * np.ones_like(c)
    through = factor(target) + (c if source == 2 else -c if source == 4 else 0)
    light = np.zeros_like(c) if source == 2 else c if source == 4 else c * factor(source)
    return light * keep, (np.clip(1 - np.clip(through, 0, 1).mean(1), 0, 1)) * keep[:, 0]


def picture_look_up(pictures, wraps):
    """look_up for evaluate(): pictures {key: (h, w, 4) in 0..1}, wraps {key: [x, y]} (0 repeats, 1 holds the edge, 2 mirrors)."""
    def place(x, wrap):
        x = np.nan_to_num(x)
        return np.clip(x, 0, .9999) if wrap == 1 else np.abs((x - 1) % 2 - 1).clip(0, .9999) if wrap == 2 else x % 1

    def look_up(key, u, v):
        picture = pictures.get(key)
        if picture is None:
            return np.ones((len(u), 4))
        h, w = picture.shape[:2]
        return picture[((1 - place(v, wraps[key][1])) * h).astype(int).clip(0, h - 1), (place(u, wraps[key][0]) * w).astype(int).clip(0, w - 1)]
    return look_up


def lamps(patches, people, reach=3.2):
    """Light around everybody named: patches (n, 7) place, colour, area; people (k, 3). Gives (k, 7): place, colour, strength."""
    out = np.zeros((len(people), 7))
    for k, person in enumerate(people):
        middle = np.asarray(person) + (0, 0, 1.0)
        out[k, :3], out[k, 3:6] = middle, 1
        if not len(patches):
            continue
        near = np.exp(-np.square(np.linalg.norm(patches[:, :3] - middle, axis=1) / reach))
        weight = patches[:, 6] * near
        colour = (np.power(patches[:, 3:6], 2.2) * weight[:, None]).sum(0)
        power = float(colour.max())
        if power < 1e-5:
            continue
        glow = patches[:, 3:6].max(1) * weight
        spot = (patches[:, :3] * glow[:, None]).sum(0) / glow.sum()
        spot[2] = max(spot[2], person[2] + .5)
        out[k] = *spot, *(colour / power), power
    return out


def smooth(rows, wide):
    """Rows over time, averaged over so many neighbours, so that a lamp flickers but does not jump."""
    if wide < 2 or len(rows) < 3 or not rows.size:
        return rows
    shape = np.hanning(min(wide, len(rows)) + 2)[1:-1]
    pad = len(shape) // 2
    padded = np.pad(rows, [(pad, len(shape) - 1 - pad)] + [(0, 0)] * (rows.ndim - 1), "edge")
    flat = padded.reshape(len(padded), -1)
    out = np.stack([np.convolve(flat[:, k], shape / shape.sum(), "valid") for k in range(flat.shape[1])], 1)
    return out.reshape(rows.shape)


# --- the travelling light
class Spark:
    """rows: [[part of the shot 0..1, [x, y, z], size], ...]. Sparks are born along the way and drift; none is drawn before its time."""
    LIFE, EACH = 2.6, 170                 # seconds, sparks a second

    def __init__(self, rows, seconds, seed=3):
        self.parts = np.array([r[0] for r in rows], float)
        self.points, self.sizes = np.array([r[1] for r in rows], float), np.array([r[2] for r in rows], float)
        self.seconds, rng = seconds, np.random.default_rng(seed)
        self.births = np.arange(-self.LIFE, seconds, 1 / self.EACH)
        n = len(self.births)
        self.drift, self.wave = rng.normal(0, 1, (n, 3)) * (.16, .16, .10) + (0, 0, .05), rng.uniform(0, 6.28, (n, 3))
        self.scale, self.long, self.offset = rng.lognormal(-.2, .55, n), rng.uniform(.45, 1, n) * self.LIFE, rng.normal(0, .10, (n, 3))

    def place(self, seconds):
        """A smooth line through all points (Catmull-Rom over uneven parts)."""
        x = np.atleast_1d(np.asarray(seconds, float)) / self.seconds
        if len(self.parts) == 1:
            return np.repeat(self.points, len(x), 0)
        slope = np.gradient(self.points, self.parts, axis=0)
        before = np.clip(x, self.parts[0], self.parts[-1])
        k = np.clip(np.searchsorted(self.parts, before, "right") - 1, 0, len(self.parts) - 2)
        wide = self.parts[k + 1] - self.parts[k]
        t = ((before - self.parts[k]) / wide)[:, None]
        a, b, wide = self.points[k], self.points[k + 1], wide[:, None]
        out = (2 * t ** 3 - 3 * t ** 2 + 1) * a + (t ** 3 - 2 * t ** 2 + t) * wide * slope[k] + (-2 * t ** 3 + 3 * t ** 2) * b + (t ** 3 - t ** 2) * wide * slope[k + 1]
        return out + slope[0] * np.minimum(x - self.parts[0], 0)[:, None]           # it came from somewhere

    def size(self, seconds):
        return float(np.interp(seconds / self.seconds, self.parts, self.sizes))

    def draws(self, seconds, right, up):
        """Parts for write_glb: squares that face the camera; coords: corner -1..1, then strength and a share of white."""
        age = seconds - self.births
        alive = (age >= 0) & (age < self.long)
        age, u = age[alive], age[alive] / self.long[alive]
        start = self.place(self.births[alive]) + self.offset[alive] * self.size(seconds)
        swirl = .10 * np.sin(self.wave[alive] + age[:, None] * 2.3) * age[:, None]
        places = start + self.drift[alive] * age[:, None] + swirl
        twinkle = .55 + .45 * np.sin(self.wave[alive, 0] * 5 + age * 11)
        size = .020 * self.scale[alive] * (1 - u) ** .5
        glow = np.minimum(age / .08, 1) * (1 - u) ** 1.6 * twinkle
        core, large = self.place([seconds]), self.size(seconds)
        corners = np.array([(-1, -1), (1, -1), (1, 1), (-1, 1)], float)

        def squares(middles, sizes, strengths, white, material):
            n = len(middles)
            points = (middles[:, None] + sizes[:, None, None] * (corners[None, :, :1] * right + corners[None, :, 1:] * up)).reshape(-1, 3)
            coords = np.concatenate([np.tile(corners, (n, 1)), np.repeat(np.stack([strengths, np.full(n, white)], 1), 4, 0)], 1)
            first = np.arange(n)[:, None] * 4
            return {"position": points, "coords": coords, "material": material,
                    "triangles": np.concatenate([first + (0, 1, 2), first + (0, 2, 3)], 0), "normal": np.tile(np.cross(right, up), (4 * n, 1))}
        return [squares(places, size, glow, .25, "own_spark"), squares(core, np.array([large * 5.5]), np.array([.16]), .0, "own_spark"),
                squares(core, np.array([large]), np.array([3.0]), 1.0, "own_spark")]


# --- surfaces
def normal_map(picture, strength=1.6):
    """Bumps guessed from a painted picture: what is lighter stands higher. (h, w, 3 or 4) of 0..255 in, the green channel as Unreal wants it."""
    from numpy.fft import fft2, ifft2, fftfreq
    height = (picture[..., :3].astype(float) @ (.299, .587, .114)) / 255
    fy, fx = np.meshgrid(fftfreq(height.shape[0]), fftfreq(height.shape[1]), indexing="ij")
    keep = np.exp(-np.square(np.hypot(fx, fy) / .16)) - np.exp(-np.square(np.hypot(fx, fy) / .012))      # neither grain nor large shades
    height = np.real(ifft2(fft2(height) * keep))
    dx, dy = np.roll(height, -1, 1) - np.roll(height, 1, 1), np.roll(height, -1, 0) - np.roll(height, 1, 0)
    size = strength * 6
    n = np.stack([-dx * size, -dy * size, np.ones_like(dx)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    return ((n * .5 + .5) * 255 + .5).astype(np.uint8)


def seated(uv, scale, shift, edge=.0007):
    """A mesh's coordinates in its picture. One tile of a painted ground stays inside of the picture: at the very edge the opposite side shines
    through as a line between two tiles."""
    out = uv * scale + shift
    if np.allclose(scale, 1) or not len(out) or np.ptp(out, 0).max() > 1.01:
        return out.astype(np.float32)
    return (out - np.floor((out.min(0) + out.max(0)) / 2)).clip(edge, 1 - edge).astype(np.float32)


def grass(corners, coords, picture, each, seed=5):
    """Tufts on the green parts of a painted ground. corners (m, 3, 3), coords (m, 3, 2) with v upwards, picture (h, w, 3+) of 0..255,
    each: tufts per square metre. Gives a part for write_glb: coords are the ground's own (so blades take its colour), height 0..1, chance."""
    rng = np.random.default_rng(seed)
    cross = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    size = np.linalg.norm(cross, axis=1)
    flat = np.abs(cross[:, 2]) > .8 * np.maximum(size, 1e-9)
    share = np.where(flat, size / 2, 0)
    n = rng.poisson(share.sum() * each)
    if not n:
        return None
    pick = rng.choice(len(share), n, p=share / share.sum())
    a, b = rng.random(n), rng.random(n)
    a, b = np.where(a + b > 1, 1 - a, a), np.where(a + b > 1, 1 - b, b)
    weights = np.stack([1 - a - b, a, b], 1)
    places, uv = np.einsum("nk,nkd->nd", weights, corners[pick]), np.einsum("nk,nkd->nd", weights, coords[pick])
    h, w = picture.shape[:2]
    colour = picture[((1 - uv[:, 1] % 1) * h).astype(int).clip(0, h - 1), (uv[:, 0] % 1 * w).astype(int).clip(0, w - 1), :3].astype(float)
    green = (colour[:, 1] - np.maximum(colour[:, 0], colour[:, 2] * .92)) / np.maximum(colour.max(1), 24)
    grows = green > .06 + .10 * rng.random(n)
    places, uv, green = places[grows], uv[grows], np.clip(green[grows] / .3, 0, 1)
    n, blades = len(places), 9
    if not n:
        return None
    turn, lean = rng.uniform(0, 2 * np.pi, (n, blades)), rng.uniform(.05, .55, (n, blades))
    tall = rng.uniform(.10, .24, (n, blades)) * (.55 + .75 * green)[:, None] * rng.lognormal(0, .25, n)[:, None]
    foot = places[:, None] + np.concatenate([rng.normal(0, .085, (n, blades, 2)), np.zeros((n, blades, 1))], 2)
    ahead = np.stack([np.cos(turn), np.sin(turn), np.zeros_like(turn)], 2)
    side = np.stack([-np.sin(turn), np.cos(turn), np.zeros_like(turn)], 2) * .011
    rise = np.array([0, 0, 1.0])
    middle = foot + rise * (tall * .55)[..., None] + ahead * (tall * lean * .3)[..., None]
    tip = foot + rise * tall[..., None] + ahead * (tall * lean)[..., None]
    points = np.stack([foot - side, foot + side, middle - side * .75, middle + side * .75, tip], 2).reshape(-1, 3)
    normal = np.repeat((ahead * -.45 + rise).reshape(-1, 3), 5, 0)
    first = np.arange(n * blades)[:, None] * 5
    faces = np.concatenate([first + (0, 1, 3), first + (0, 3, 2), first + (2, 3, 4)], 0)
    height = np.tile([0, 0, .55, .55, 1.0], n * blades)
    chance = np.repeat(rng.random(n), 5 * blades)
    ground = np.repeat(uv, 5 * blades, 0)
    return {"position": points, "normal": normal / np.linalg.norm(normal, axis=1, keepdims=True), "triangles": faces,
            "coords": np.stack([ground[:, 0], 1 - ground[:, 1], height, chance], 1)}

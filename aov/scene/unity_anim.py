"""Decode the legacy AnimationClips of AoV 1.64.1.14 hero bundles.

The game's Unity 2022.3.5f1 fork stores legacy clip data outside the standard
fields (m_RotationCurves and friends are empty and m_MuscleClipSize is zero):

* m_SelfClip.m_Clip.data holds a Mecanim-style clip: a standard StreamedClip
  (Hermite segments), a DenseClip whose samples are UInt16 values in
  m_SampleOptArray, and a standard ConstantClip. Curve indices run through the
  streamed, then dense, then constant sections.
* m_CompressedBindings lists one binding per animated property. attribute "1",
  "2" and "3" are local position (3 curves), rotation quaternion (4) and scale
  (3). pathPartIndices holds one path per binding as indices into strTable,
  each path terminated by -1.
* Dense values are m_CurveMinimum + sample * m_CurveScale, with one
  DenseCurveInfo per dense binding; m_CurveType 1 and 2 matched rotations and
  positions in every Elsu clip.

Verified on all twelve 19613 Elsu clips: curve counts equal the binding widths,
section boundaries fall on binding boundaries, and decoded dense quaternions
have norms between 0.999 and 1.001. Values are returned in Unity space; use
unity_to_gltf_* for the Z-reflected glTF space used by the scene builder.
"""
import math
import struct

import numpy as np


ATTRIBUTE_WIDTH = {"1": 3, "2": 4, "3": 3, "4": 3}
ATTRIBUTE_NAME = {"1": "translation", "2": "rotation", "3": "scale", "4": "euler"}


class Clip:
    def __init__(self, name, duration, sample_rate, wrap_mode, tracks, floats=None):
        self.name = name
        self.duration = duration
        self.sample_rate = sample_rate
        self.wrap_mode = wrap_mode
        # tracks[path][property] = callable(times) -> array (n, width)
        self.tracks = tracks
        # floats[path, property] = callable(times) -> array (n, 1): m_IsActive, material._TintColor.a, ...
        self.floats = floats or {}

    def sample(self, path, prop, times):
        return self.tracks[path][prop](np.asarray(times, dtype=np.float64))


def _binding_paths(bindings):
    paths, current = [], []
    table = bindings["strTable"]
    for index in bindings["pathPartIndices"]:
        if index == -1:
            paths.append("/".join(table[i] for i in current))
            current = []
        else:
            if not 0 <= index < len(table):
                raise ValueError("binding path index outside the string table")
            current.append(index)
    if current or len(paths) != len(bindings["bindings"]):
        raise ValueError("binding paths do not match the binding list")
    return paths


def _streamed_curves(words, curve_count):
    data = struct.pack(f"<{len(words)}I", *words)
    keys = [[] for _ in range(curve_count)]
    offset = 0
    while offset < len(data):
        if offset + 8 > len(data):
            raise ValueError("truncated streamed frame header")
        time, count = struct.unpack_from("<fI", data, offset)
        offset += 8
        if offset + count * 20 > len(data):
            raise ValueError("truncated streamed keys")
        for _ in range(count):
            index, a, b, c, d = struct.unpack_from("<I4f", data, offset)
            offset += 20
            if index >= curve_count:
                raise ValueError("streamed key refers to an unknown curve")
            keys[index].append((time, a, b, c, d))
    curves = []
    for rows in keys:
        # Unity writes a -infinity/-FLT_MAX lead-in and a +infinity terminator.
        rows = [row for row in rows if math.isfinite(row[0]) and abs(row[0]) < 1e30]
        if not rows:
            raise ValueError("streamed curve without finite keys")
        curves.append(np.array(rows, dtype=np.float64))
    return curves


def _eval_streamed(rows, times):
    starts = rows[:, 0]
    index = np.clip(np.searchsorted(starts, times, side="right") - 1, 0, len(rows) - 1)
    dt = np.maximum(times - starts[index], 0.0)          # before the first key the value holds; the cubic must not run backwards
    if len(rows) > 1:
        # The last key of a curve is a hold at its value.
        last = index == len(rows) - 1
        dt = np.where(last, 0.0, dt)
    a, b, c, d = (rows[index, k] for k in range(1, 5))
    return ((a * dt + b) * dt + c) * dt + d


def decode_self_clip(tree):
    """Decode an AnimationClip typetree dict into a Clip."""
    self_clip = tree.get("m_SelfClip")
    if not self_clip or tree.get("m_SelfClipSize", 0) <= 0:
        raise ValueError(f"clip {tree.get('m_Name')!r} has no m_SelfClip data")
    data = self_clip["m_Clip"]["data"]
    streamed, dense, constant = data["m_StreamedClip"], data["m_DenseClip"], data["m_ConstantClip"]["data"]
    raw = data.get("m_RawClip", {})
    if raw.get("m_TotalTrackCount", 0):
        raise ValueError("raw-keyframe clips are not supported")
    bindings = tree["m_CompressedBindings"]
    paths = _binding_paths(bindings)
    rows = []
    for path, binding in zip(paths, bindings["bindings"]):
        attribute = binding["attribute"]
        if attribute in ATTRIBUTE_WIDTH:
            rows.append((path, ATTRIBUTE_NAME[attribute], ATTRIBUTE_WIDTH[attribute]))
        else:
            # Other bound properties (m_IsActive, material values): one float curve each.
            rows.append((path, "=" + attribute, 1))
    s_count, d_count = streamed["curveCount"], dense["m_CurveCount"]
    total = s_count + d_count + len(constant)
    if sum(width for _, _, width in rows) != total:
        raise ValueError(f"{tree['m_Name']}: {total} curves for {sum(w for _, _, w in rows)} binding values")

    streamed_curves = _streamed_curves(streamed["data"], s_count) if s_count else []
    samples = _dense_samples(dense, d_count, rows, s_count)

    tracks, floats = {}, {}
    curve = 0
    for path, prop, width in rows:
        first = curve
        curve += width
        if path is None:
            continue
        if curve <= s_count:
            selected = streamed_curves[first:curve]
            fn = (lambda rows: lambda t: np.stack([_eval_streamed(r, t) for r in rows], axis=1))(selected)
        elif first >= s_count and curve <= s_count + d_count:
            column = first - s_count
            values = samples[:, column:column + width]
            fn = (lambda values, begin, rate: lambda t: _eval_dense(values, begin, rate, t))(
                values, dense["m_BeginTime"], dense["m_SampleRate"])
        elif first >= s_count + d_count:
            start = first - s_count - d_count
            row = np.asarray(constant[start:start + width], dtype=np.float64)
            fn = (lambda row: lambda t: np.tile(row, (len(t), 1)))(row)
        else:
            raise ValueError("binding spans two clip sections")
        if prop[0] == "=":
            floats[path, prop[1:]] = fn
            continue
        if prop == "euler":
            fn = (lambda inner: lambda t: euler_to_quaternion(inner(t)))(fn)
            prop = "rotation"
        if path in tracks and prop in tracks[path]:
            raise ValueError(f"duplicate {prop} binding for {path}")
        tracks.setdefault(path, {})[prop] = fn
    duration = float(self_clip["m_StopTime"]) - float(self_clip["m_StartTime"])
    return Clip(tree["m_Name"], duration, float(tree["m_SampleRate"]), int(tree["m_WrapMode"]), tracks, floats)


TRANSFORM_CLASS_ID = 4
# Standard Mecanim generic bindings on a Transform: 1 position, 2 quaternion,
# 3 scale, 4 Euler angles in degrees. Other bound properties use one curve.
GENERIC_WIDTH = {1: 3, 2: 4, 3: 3, 4: 3}
GENERIC_NAME = {1: "translation", 2: "rotation", 3: "scale", 4: "euler"}


def path_hash(path):
    """Unity's binding hash (CRC32 of the transform path, as a signed int)."""
    import zlib
    value = zlib.crc32(path.encode("utf-8"))
    return value - (1 << 32) if value >= 1 << 31 else value


def _property_name(path, attribute, properties):
    """Name of a bound float: Unity stores CRC32("m_IsActive"), or the low 28 bits of the CRC32 of a material property
    with the colour component above them."""
    import zlib
    if attribute == zlib.crc32(b"m_IsActive"):
        return "m_IsActive"
    if attribute == zlib.crc32(b"m_Enabled"):
        return "m_Enabled"
    for name in (properties or {}).get(path, ()):
        if zlib.crc32(name.encode()) & 0x0FFFFFFF == attribute & 0x0FFFFFFF:
            return f"material.{name}" + ("" if attribute & 0x80000000 else "." + "xyzw"[attribute >> 28 & 3])
    return None


def decode_muscle_clip(tree, paths, properties=None):
    """Decode a standard (Animator/Mecanim generic) clip.

    paths: iterable of transform paths relative to the Animator; bindings whose
    hash matches none of them are skipped (their curves still count).
    properties: {path: material property names} to name the float curves of renderers.
    """
    muscle = tree.get("m_MuscleClip") or {}
    if tree.get("m_MuscleClipSize", 0) <= 0:
        raise ValueError(f"clip {tree.get('m_Name')!r} has no muscle clip data")
    data = muscle["m_Clip"]["data"]
    streamed, dense, constant = data["m_StreamedClip"], data["m_DenseClip"], data["m_ConstantClip"]["data"]
    bindings = tree["m_ClipBindingConstant"]["genericBindings"]
    lookup = {path_hash(p) & 0xFFFFFFFF: p for p in paths}
    lookup.setdefault(0, "")
    rows = []
    for binding in bindings:
        class_id = binding.get("typeID", binding.get("classID"))
        attribute = binding["attribute"]
        if class_id == TRANSFORM_CLASS_ID and attribute in GENERIC_WIDTH:
            rows.append((lookup.get(binding["path"] & 0xFFFFFFFF), GENERIC_NAME[attribute],
                         GENERIC_WIDTH[attribute]))
        else:
            path = lookup.get(binding["path"] & 0xFFFFFFFF)
            name = _property_name(path, attribute & 0xFFFFFFFF, properties)
            rows.append((path, "=" + name, 1) if name and path is not None else (None, None, 1))
    s_count, d_count = streamed["curveCount"], dense["m_CurveCount"]
    total = s_count + d_count + len(constant)
    if sum(width for _, _, width in rows) != total:
        raise ValueError(f"{tree['m_Name']}: {total} curves for {sum(w for _, _, w in rows)} binding values")
    streamed_curves = _streamed_curves(streamed["data"], s_count) if s_count else []
    samples = _dense_samples(dense, d_count, rows, s_count)

    tracks, floats, curve = {}, {}, 0
    for path, prop, width in rows:
        first, curve = curve, curve + width
        if path is None:
            continue
        fn = _section_reader(first, curve, s_count, d_count, streamed_curves, samples,
                             dense, constant)
        if prop[0] == "=":
            floats[path, prop[1:]] = fn
            continue
        if prop == "euler":
            fn = (lambda inner: lambda t: euler_to_quaternion(inner(t)))(fn)
            prop = "rotation"
        tracks.setdefault(path, {})[prop] = fn
    start, stop = float(muscle["m_StartTime"]), float(muscle["m_StopTime"])
    return Clip(tree["m_Name"], stop - start, float(tree["m_SampleRate"]), int(tree["m_WrapMode"]), tracks, floats)


def _dense_samples(dense, d_count, rows, s_count):
    """Dense samples as a (frames, curves) float array.

    Standard clips store floats in m_SampleArray. This game's fork can store
    UInt16 values in m_SampleOptArray instead, with one DenseCurveInfo
    (minimum, scale) per dense binding, as in m_SelfClip.
    """
    frames = dense["m_FrameCount"]
    if not d_count:
        return np.zeros((frames, 0))
    floats = dense.get("m_SampleArray") or []
    if floats:
        samples = np.asarray(floats, dtype=np.float64)
        if samples.size != frames * d_count:
            raise ValueError("dense sample count does not match frames x curves")
        return samples.reshape(frames, d_count)
    infos = dense.get("m_SampleCurveInfoArray") or []
    if any(int(info["m_CurveType"]) >> 8 for info in infos):
        return _packed_dense_samples(dense, d_count, rows, s_count, infos)
    quantized = np.asarray(dense.get("m_SampleOptArray") or [], dtype=np.float64)
    if quantized.size != frames * d_count:
        raise ValueError("dense sample count does not match frames x curves")
    quantized = quantized.reshape(frames, d_count)
    infos = dense.get("m_SampleCurveInfoArray") or []
    out = np.empty_like(quantized)
    curve, info_index = 0, 0
    for _, _, width in rows:
        first, curve = curve, curve + width
        if first < s_count or first >= s_count + d_count:
            continue
        if info_index >= len(infos):
            raise ValueError("missing DenseCurveInfo")
        info = infos[info_index]
        info_index += 1
        column = first - s_count
        out[:, column:column + width] = info["m_CurveMinimum"] + quantized[:, column:column + width] * info["m_CurveScale"]
    if info_index != len(infos):
        raise ValueError("DenseCurveInfo count does not match the dense bindings")
    return out


def _packed_dense_samples(dense, d_count, rows, s_count, infos):
    """Bit-packed dense samples (this fork's newer Mecanim clips).

    DenseCurveInfo.m_CurveType keeps the curve kind in its low byte and the
    sample width in bits (7-12 observed) in the next byte. Each frame is its
    own run of UInt16 words, read least-significant bit first. Per binding:
    positions/scales store width x bits; quaternions store the three smallest
    components (bits each), then a 2-bit index of the dropped largest
    component and a sign bit (1 = positive). value = minimum + q * scale.
    Verified on Butterfly 1166 (40 clips): every frame's bit count matches its
    word count, every quaternion has |xyz| <= 1 and consecutive frames agree.
    """
    frames = dense["m_FrameCount"]
    words = np.asarray(dense.get("m_SampleOptArray") or [], dtype=np.uint32)
    if not frames or words.size % frames:
        raise ValueError("packed dense samples do not divide into frames")
    words = words.reshape(frames, -1)
    bindings = []
    curve = 0
    for _, _, width in rows:
        first, curve = curve, curve + width
        if s_count <= first < s_count + d_count:
            bindings.append((first - s_count, width))
    if len(bindings) != len(infos):
        raise ValueError("DenseCurveInfo count does not match the dense bindings")
    out = np.zeros((frames, d_count))
    needed = sum(3 * (int(info["m_CurveType"]) >> 8) + 3 if width == 4 else width * (int(info["m_CurveType"]) >> 8)
                 for (_, width), info in zip(bindings, infos))
    if needed > 16 * words.shape[1]:
        raise ValueError("packed dense frame is shorter than its bindings")
    stream = np.unpackbits(words.astype("<u2").view(np.uint8), axis=1, bitorder="little").astype(np.int64)
    position = 0

    def take(n, count):
        """count numbers of n bits each, for every frame: (frames, count)."""
        nonlocal position
        part = stream[:, position:position + n * count].reshape(frames, count, n)
        position += n * count
        return part @ (1 << np.arange(n, dtype=np.int64))
    for (column, width), info in zip(bindings, infos):
        bits = int(info["m_CurveType"]) >> 8
        minimum, scale = info["m_CurveMinimum"], info["m_CurveScale"]
        if width == 4:
            small = minimum + take(bits, 3) * scale
            index, sign = take(2, 1), take(1, 1)[:, 0]
            largest = np.sqrt(np.maximum(0.0, 1.0 - (small ** 2).sum(axis=1)))
            slots = np.arange(3) + (np.arange(3) >= index)          # the kept components, around the dropped one
            np.put_along_axis(out[:, column:column + 4], slots, small, axis=1)
            np.put_along_axis(out[:, column:column + 4], index, np.where(sign, largest, -largest)[:, None], axis=1)
        else:
            out[:, column:column + width] = minimum + take(bits, width) * scale
    return out


def _section_reader(first, end, s_count, d_count, streamed_curves, samples, dense, constant):
    if end <= s_count:
        rows = streamed_curves[first:end]
        return lambda t: np.stack([_eval_streamed(r, t) for r in rows], axis=1)
    if first >= s_count and end <= s_count + d_count:
        values = samples[:, first - s_count:end - s_count]
        return lambda t: _eval_dense(values, dense["m_BeginTime"], dense["m_SampleRate"], t)
    if first >= s_count + d_count:
        start = first - s_count - d_count
        row = np.asarray(constant[start:start + end - first], dtype=np.float64)
        return lambda t: np.tile(row, (len(t), 1))
    raise ValueError("binding spans two clip sections")


def euler_to_quaternion(degrees):
    """Unity Euler angles (degrees, applied Z, X, Y) to quaternions (x, y, z, w)."""
    x, y, z = (np.radians(degrees[:, k]) / 2 for k in range(3))
    cx, sx, cy, sy, cz, sz = np.cos(x), np.sin(x), np.cos(y), np.sin(y), np.cos(z), np.sin(z)
    return np.stack([
        sx * cy * cz + cx * sy * sz,
        cx * sy * cz - sx * cy * sz,
        cx * cy * sz - sx * sy * cz,
        cx * cy * cz + sx * sy * sz,
    ], axis=1)


def _eval_dense(values, begin, rate, times):
    if len(values) == 1:
        return np.tile(values[0], (len(times), 1))
    position = np.clip((times - begin) * rate, 0, len(values) - 1)
    low = np.floor(position).astype(int)
    high = np.minimum(low + 1, len(values) - 1)
    weight = (position - low)[:, None]
    return values[low] * (1 - weight) + values[high] * weight


def normalize_quaternions(q):
    q = np.asarray(q, dtype=np.float64)
    norms = np.linalg.norm(q, axis=-1, keepdims=True)
    if np.any(norms < 1e-6):
        raise ValueError("degenerate quaternion")
    q = q / norms
    # Keep a continuous hemisphere so interpolation does not flip.
    for i in range(1, len(q)):
        if np.dot(q[i - 1], q[i]) < 0:
            q[i] = -q[i]
    return q


def unity_to_gltf_translation(v):
    v = np.array(v, dtype=np.float64)
    v[..., 2] *= -1
    return v


def unity_to_gltf_rotation(q):
    q = np.array(q, dtype=np.float64)
    q[..., 0] *= -1
    q[..., 1] *= -1
    return q


def slerp(a, b, weight):
    """Row-wise slerp of quaternion arrays (n, 4) by weight (n,) in [0, 1]."""
    dot = np.sum(a * b, axis=1)
    b = np.where(dot[:, None] < 0, -b, b)
    dot = np.abs(dot)
    w = np.asarray(weight, dtype=np.float64)[:, None]
    near = dot > 0.9995
    theta = np.arccos(np.clip(dot, -1, 1))[:, None]
    sin = np.sin(theta)
    safe = np.where(sin < 1e-9, 1, sin)
    out = np.where(near[:, None], a * (1 - w) + b * w,
                   np.sin((1 - w) * theta) / safe * a + np.sin(w * theta) / safe * b)
    return out / np.linalg.norm(out, axis=1, keepdims=True)

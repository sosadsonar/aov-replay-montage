#!/usr/bin/env python3
"""Read the reflective TLV files in Prefab_Characters (for example *_actorinfo.bytes).

Layout, verified on 196_Elsu_actorinfo.bytes from 1.64.1.14 (all lengths are
little-endian u32 and include their own four bytes):

    node      = length, name, attributes, value, children
    name      = length, UTF-8 bytes
    attributes= length, count, attribute*count
    attribute = length, key (length + bytes), value bytes (rest of attribute)
    value     = length, bytes            (empty in every sampled node)
    children  = length [, count, node*count]

Attribute keys seen: "JT" (Com = object, Pri = primitive, Arr = array; a
value of NULL marks a null reference), "Type" (the C# type name) and "V" (the
primitive value as text). The game resource wrapper and Zstandard dictionary are
handled by aov_static.resource_payload.
"""
import argparse
import json
from pathlib import Path
import struct
import zipfile


def _u32(data, offset, end):
    if offset + 4 > end:
        raise ValueError(f"truncated TLV at byte {offset}")
    return struct.unpack_from("<I", data, offset)[0]


def _block(data, offset, end):
    length = _u32(data, offset, end)
    if length < 4 or offset + length > end:
        raise ValueError(f"invalid TLV length {length} at byte {offset}")
    return offset + 4, offset + length


def read_node(data, offset=0, end=None):
    """Return (node, next_offset). A node is {name, attrs, children}."""
    end = len(data) if end is None else end
    start, node_end = _block(data, offset, end)
    name_start, cursor = _block(data, start, node_end)
    name = data[name_start:cursor].decode("utf-8")

    attr_start, attr_end = _block(data, cursor, node_end)
    count = _u32(data, attr_start, attr_end)
    attrs, position = {}, attr_start + 4
    for _ in range(count):
        item_start, item_end = _block(data, position, attr_end)
        key_start, key_end = _block(data, item_start, item_end)
        attrs[data[key_start:key_end].decode("utf-8")] = data[key_end:item_end].decode("utf-8")
        position = item_end
    if position != attr_end:
        raise ValueError(f"attribute block of {name!r} has trailing bytes")

    value_start, value_end = _block(data, attr_end, node_end)
    if value_end != value_start:
        attrs["_value_hex"] = data[value_start:value_end].hex()

    child_start, child_end = _block(data, value_end, node_end)
    children = []
    if child_end > child_start:
        child_count = _u32(data, child_start, child_end)
        position = child_start + 4
        for _ in range(child_count):
            child, position = read_node(data, position, child_end)
            children.append(child)
        if position != child_end:
            raise ValueError(f"children of {name!r} have trailing bytes")
    if child_end != node_end:
        raise ValueError(f"node {name!r} has trailing bytes")
    return {"name": name, "attrs": attrs, "children": children}, node_end


PRIMITIVES = {
    "System.String": str, "System.Single": float, "System.Double": float,
    "System.Int32": int, "System.UInt32": int, "System.Int64": int, "System.Int16": int,
    "System.UInt16": int, "System.Byte": int, "System.SByte": int,
    "System.Boolean": lambda text: text.lower() == "true",
}


def to_value(node):
    """Convert a node tree to plain Python values (dicts, lists, scalars)."""
    attrs = node["attrs"]
    kind = attrs.get("JT")
    if kind == "NULL" or (kind is None and not node["children"] and "V" not in attrs):
        return None
    if kind == "Pri":
        text = attrs.get("V")
        if text is None:
            return "" if attrs.get("Type") == "System.String" else None
        convert = PRIMITIVES.get(attrs.get("Type"))
        if convert is None:
            return text  # enums and other primitives stay as text
        try:
            return convert(text)
        except ValueError:
            return text
    if kind == "Arr":
        return [to_value(child) for child in node["children"]]
    value = {child["name"]: to_value(child) for child in node["children"]}
    if attrs.get("Type"):
        value["$type"] = attrs["Type"]
    return value


def load(data):
    root, end = read_node(data)
    if root["name"] != "ROOT" or end != len(data):
        raise ValueError("expected a single ROOT node covering the file")
    return to_value(root)


def load_package_member(package, member, dictionary):
    from aov.core.aov_static import resource_payload
    with zipfile.ZipFile(package) as archive:
        return load(resource_payload(archive.read(member), dictionary))


def actor_skins(info):
    """Summarize per-skin battle prefabs. Skin index 0 is the hero's base prefab."""
    rows = [{
        "skin_index": 0, "skin_id": None,
        "battle_prefabs": info.get("ArtPrefabLOD") or [],
        "battle_scale": None, "cross_fade_time": info.get("CrossFadeTime"),
        "use_mecanim": bool(info.get("useMecanim") or info.get("useNewMecanim")),
    }]
    for index, skin in enumerate(info.get("SkinPrefab") or [], start=1):
        if skin is None:
            continue
        rows.append({
            "skin_index": index, "skin_id": skin.get("SkinId"),
            "battle_prefabs": skin.get("ArtSkinPrefabLOD") or [],
            "battle_scale": skin.get("BattleScale"),
            "cross_fade_time": skin.get("CrossFadeTime"),
            "use_mecanim": bool(skin.get("useMecanim") or skin.get("useNewMecanim")),
        })
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("path", type=Path, help="decoded TLV file, or a .pkg.bytes archive with --member")
    parser.add_argument("--member", help="archive member to read")
    parser.add_argument("--dictionary", type=Path, help="the game's Zstandard dictionary")
    parser.add_argument("--skins", action="store_true", help="print only the per-skin battle prefab summary")
    args = parser.parse_args()
    try:
        if args.member:
            info = load_package_member(args.path, args.member, args.dictionary)
        else:
            from aov.core.aov_static import resource_payload
            info = load(resource_payload(args.path.read_bytes(), args.dictionary))
    except (OSError, ValueError, KeyError, UnicodeDecodeError, zipfile.BadZipFile) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")
    print(json.dumps(actor_skins(info) if args.skins else info, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()

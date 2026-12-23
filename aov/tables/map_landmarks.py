#!/usr/bin/env python3
"""Read the installed 5v5 map's level record and fixed landmark coordinates."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import struct
import zipfile

from aov import paths


MAP_ID = 20011
LEVEL_TABLE = f"{paths.RESOURCES}/Databin/Client/Level/AcntBattleLevel.bytes"
SCENE_ARCHIVE = f"{paths.RESOURCES}/SceneExport/Scene_DESIGN_PVPTEST.pkg.bytes.contents"
SIZE = struct.Struct("<I")
POSITION = struct.Struct("<3i")
SCENE_NAMES = re.compile(
    rb'(?P<design>[A-Za-z0-9_]+_Design)\0.{4}'
    rb'(?P<art>[A-Za-z0-9_]+_Artist)\0.{4}(?P<nav>[A-Za-z0-9_]+_Nav)\0', re.S
)
MINIMAP_NAMES = re.compile(
    rb'(?P<small>pvp_[A-Za-z0-9_]+_small)\0.{4}'
    rb'(?P<detail>pvp_[A-Za-z0-9_]+_detail)\0.{4}'
    rb'(?P<big>pvp_[A-Za-z0-9_]+_big)\0', re.S
)
LANDMARK_NAMES = re.compile(
    rb'ON(Tower_(?:Red|Blue)_(?:Mid|Down|Up)_0[123]|'
    rb'Crystal_(?:Blue|Red)|ReviveArea_(?:Left|Right)|SpawnPoint[0-4])(?=\x0d|\x0e)'
)
WORLD_TAG = struct.pack("<II", 21, 5) + b"P"
LOCAL_TAG = struct.pack("<II", 22, 6) + b"LP"
ROTATION_TAG = struct.pack("<II", 25, 5) + b"R"
SCALE_TAG = struct.pack("<II", 21, 5) + b"S"
ROTATION = struct.Struct("<4i")


def level_records(table, wanted=MAP_ID):
    if not table.startswith(b"MSES") or len(table) < 0x8C:
        raise ValueError("invalid map level table")
    row_count = SIZE.unpack_from(table, 12)[0]
    offset = SIZE.unpack_from(table, 0x84)[0]
    if offset != 0x8C or row_count > (len(table) - offset) // 8:
        raise ValueError("unsupported map level table header")
    for _ in range(row_count):
        row_size, map_id = struct.unpack_from("<II", table, offset)
        row_start = offset + 4
        offset = row_start + row_size
        if row_size < 5 or offset > len(table):
            raise ValueError("invalid map record size")
        if map_id == wanted:
            yield row_start, table[row_start:offset]
    if offset != len(table):
        raise ValueError("map record lengths do not account for the table")


def named_fields(match, row):
    if match is None:
        raise ValueError("required map asset names are missing")
    out = {}
    for field, raw in match.groupdict().items():
        start = match.start(field)
        if start < 4 or SIZE.unpack_from(row, start - 4)[0] != len(raw) + 1:
            raise ValueError(f"invalid name length for {field}")
        out[field] = raw.decode("ascii")
    return out


def map_config(data, map_id=MAP_ID):
    records = []
    for offset, row in level_records(data, map_id):
        scene = named_fields(SCENE_NAMES.search(row), row)
        maps = MINIMAP_NAMES.search(row)
        minimap = named_fields(maps, row)
        dimensions = struct.unpack_from("<4i", row, maps.end())
        records.append({"offset": hex(offset), "type": row[4], "scene": scene,
                        "minimap": {**minimap, "small_size": list(dimensions[:2]),
                                    "big_size": list(dimensions[2:])}})
    if not records or any(r["scene"] != records[0]["scene"] or r["minimap"] != records[0]["minimap"]
                          for r in records):
        raise ValueError("map record missing or variants disagree")
    return records


def landmarks(data):
    active_camp = None
    result = []
    for item in LANDMARK_NAMES.finditer(data):
        name = item[1].decode("ascii")
        offset = item.start()
        entry_size, entry_type = struct.unpack_from("<II", data, offset - 8)
        if entry_size != len(item[0]) + 8 or entry_type != 6:
            continue
        if name.startswith("ReviveArea_"):
            camp = re.search(rb"TypeCSProtocol\.COM_PLAYERCAMP.{8}V([12])", data[item.end():item.end() + 620], re.S)
            if camp is None:
                raise ValueError(f"could not identify camp for {name}")
            active_camp = int(camp[1])
            continue
        position_offset = data.find(WORLD_TAG, item.end(), item.end() + 140)
        local_offset = position_offset + len(WORLD_TAG) + POSITION.size
        if position_offset < 0 or not data.startswith(LOCAL_TAG, local_offset):
            raise ValueError(f"invalid coordinate record for {name}")
        coord = POSITION.unpack_from(data, position_offset + len(WORLD_TAG))
        local = POSITION.unpack_from(data, local_offset + len(LOCAL_TAG))
        entry = {"name": name, "node_offset": hex(offset), "position_xyz_raw": coord,
                 "local_xyz_raw": local}
        if name.startswith("SpawnPoint"):
            if active_camp is None:
                raise ValueError("spawn point has no identified revive area")
            entry.update(camp=active_camp, kind="spawn")
        else:
            rotation_offset = local_offset + len(LOCAL_TAG) + POSITION.size
            scale_offset = rotation_offset + len(ROTATION_TAG) + ROTATION.size
            if not (data.startswith(ROTATION_TAG, rotation_offset) and
                    data.startswith(SCALE_TAG, scale_offset)):
                raise ValueError(f"invalid rotation or scale record for {name}")
            entry.update(camp=1 if "_Blue" in name else 2,
                         kind="tower" if name.startswith("Tower_") else "crystal",
                         rotation_xyzw_raw=ROTATION.unpack_from(data, rotation_offset + len(ROTATION_TAG)),
                         scale_xyz_raw=POSITION.unpack_from(data, scale_offset + len(SCALE_TAG)))
        result.append(entry)
    counts = Counter((r["kind"], r["camp"]) for r in result)
    if any(counts[kind, camp] != expected for camp in (1, 2)
           for kind, expected in (("tower", 9), ("crystal", 1), ("spawn", 5))):
        raise ValueError("missing or duplicate map landmark records")
    return result


def inspect(archive_path, map_id=MAP_ID):
    """Scenes and landmarks of a map. 20111 (newer matches) uses the same scenes as 20011."""
    with zipfile.ZipFile(archive_path) as archive:
        records = map_config(archive.read(LEVEL_TABLE), map_id)
        names = records[0]["scene"]
        design = f"{SCENE_ARCHIVE}/Design/{names['design']}/{names['design']}.bytes"
        nav = f"{SCENE_ARCHIVE}/Nav/{names['nav']}/{names['nav']}.bytes"
        return {"map_id": map_id, "level_table": LEVEL_TABLE,
                "level_records": records, "design_resource": design,
                "navigation_resource": nav, "navigation_bytes": archive.getinfo(nav).file_size,
                "landmarks": landmarks(archive.read(design))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("decoded_zip", type=Path)
    args = parser.parse_args()
    try:
        result = inspect(args.decoded_zip)
    except (OSError, KeyError, ValueError, struct.error, zipfile.BadZipFile) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

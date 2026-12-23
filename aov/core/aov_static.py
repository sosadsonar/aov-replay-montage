#!/usr/bin/env python3
"""Read-only inspection of local Arena of Valor files."""
import argparse
from contextlib import redirect_stdout
from functools import lru_cache
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile


try:
    from compression import zstd
except ImportError:
    zstd = None


@lru_cache(maxsize=4)
def zstd_dictionary(path):
    return zstd.ZstdDict(path.read_bytes())


def decompress_zstd(data, dictionary):
    if zstd is not None:
        try:
            return zstd.decompress(data, zstd_dict=zstd_dictionary(dictionary))
        except zstd.ZstdError as exc:
            raise ValueError(str(exc)) from exc
    result = subprocess.run(
        ["zstd", "-d", "-q", "-c", "-D", str(dictionary.resolve())],
        input=data, capture_output=True,
    )
    if result.returncode:
        raise ValueError(result.stderr.decode(errors="replace").strip() or "Zstandard decode failed")
    return result.stdout


def resource_payload(data, dictionary):
    if not data.startswith(b"\x22\x4a\x00\xef"):
        return data
    if len(data) < 12 or data[8:12] != b"\x28\xb5\x2f\xfd":
        raise ValueError("invalid Zstandard resource wrapper")
    if dictionary is None:
        raise ValueError("this resource needs --dictionary (the game's Zstandard dictionary)")
    size = struct.unpack_from("<I", data, 4)[0]
    decoded = decompress_zstd(data[8:], dictionary)
    if len(decoded) != size:
        raise ValueError(f"expected {size} decoded bytes, got {len(decoded)}")
    return decoded


def xml_node(element):
    node = {"tag": element.tag}
    if element.attrib:
        node["attributes"] = element.attrib
    if element.text and element.text.strip():
        node["value"] = element.text.strip()
    if len(element):
        node["children"] = [xml_node(child) for child in element]
    return node


def camera_presets(args):
    with zipfile.ZipFile(args.path) as archive:
        names = sorted(name for name in archive.namelist() if name.lower().endswith(".xml"))
        if args.member is None:
            return {"count": len(names), "members": names}
        if args.member not in names:
            raise ValueError(f"unknown camera preset {args.member!r}")
        payload = resource_payload(archive.read(args.member), args.dictionary)
    return {"member": args.member, "preset": xml_node(ET.fromstring(payload))}


def action_cameras(args):
    events = []
    unsupported = []
    with zipfile.ZipFile(args.path) as archive:
        for member in archive.infolist():
            if not member.filename.lower().endswith(".xml"):
                continue
            data = archive.read(member)
            if data.startswith(b"\x22\x4a") and not data.startswith(b"\x22\x4a\x00\xef"):
                unsupported.append({"member": member.filename, "header_hex": data[:4].hex()})
                continue
            payload = resource_payload(data, args.dictionary)
            for action in ET.fromstring(payload).iter("Action"):
                for track in action.findall("Track"):
                    event_type = track.get("eventType", "")
                    if "camera" not in event_type.lower():
                        continue
                    for event in track.findall("Event"):
                        events.append({
                            "member": member.filename,
                            "action": action.attrib,
                            "track": track.attrib,
                            "conditions": [xml_node(node) for node in track.findall("Condition")],
                            "event": xml_node(event),
                        })
    return {"count": len(events), "events": events, "unsupported_members": unsupported}


def records(args):
    path = args.path.with_suffix(".abch")
    header = json.loads(path.read_text(encoding="utf-8-sig"))
    keys = ("Appversion", "UsedResourceVersion", "RevisionNumber", "gameRecordType",
            "maptype", "mapid", "gameDuration")
    player_keys = ("heroId", "skinId", "bCamp", "bPosOfCamp")
    stream = path.with_suffix(".abc")
    return {
        **{key: header[key] for key in keys if key in header},
        "players": [
            {key: player[key] for key in player_keys if key in player}
            for player in header.get("playerInfo", [])
        ],
        "stream_bytes": stream.stat().st_size if stream.is_file() else None,
    }


def bundles(args):
    found = []
    skin_bundle_id = f"{args.hero}{args.skin}" if args.skin else None
    for context in ("battle", "show"):
        for kind in ("hero", "skin"):
            directory = args.path / context / kind
            if not directory.is_dir():
                continue
            for path in sorted(directory.glob("*.assetbundle")):
                match = re.match(r"(\d+)_", path.name)
                if not match:
                    continue
                identifier = int(match[1])
                if kind == "hero" and identifier != args.hero:
                    continue
                if kind == "skin" and match[1] != skin_bundle_id:
                    continue
                found.append(str(path.relative_to(args.path)))
    if not any((args.path / context / kind).is_dir()
               for context in ("battle", "show") for kind in ("hero", "skin")):
        raise ValueError("expected assetbundle directory with battle/hero or show/hero subdirectories")
    return {"hero": args.hero, "skin_slot": args.skin,
            "skin_bundle_prefix": skin_bundle_id, "candidates": found}


def vector(value, fields):
    return [float(getattr(value, axis)) for axis in fields]


def camera_transform(transform):
    hierarchy = []
    visited = set()
    while True:
        reader = transform.object_reader
        identifier = (id(reader.assets_file), reader.path_id)
        if identifier in visited:
            raise ValueError("camera transform hierarchy contains a cycle")
        visited.add(identifier)
        hierarchy.append({
            "position": vector(transform.m_LocalPosition, "xyz"),
            "rotation_xyzw": vector(transform.m_LocalRotation, "xyzw"),
            "scale": vector(transform.m_LocalScale, "xyz"),
        })
        if not transform.m_Father.m_PathID:
            return hierarchy[::-1]
        transform = transform.m_Father.read()


def unity_cameras(args):
    try:
        import UnityPy
    except ImportError as exc:
        raise ValueError("unity-cameras requires UnityPy") from exc
    with redirect_stdout(sys.stderr):
        if len(args.paths) == 1 and args.paths[0].suffix.lower() == ".apk":
            with zipfile.ZipFile(args.paths[0]) as archive:
                # Named files keep SerializedFile external references resolvable.
                with tempfile.TemporaryDirectory() as temp:
                    directory = Path(temp)
                    for entry in archive.namelist():
                        match = re.fullmatch(
                            r"assets/bin/Data/(globalgamemanagers(?:\.assets)?|level\d+|sharedassets\d+\.assets)",
                            entry,
                        )
                        if match:
                            (directory / match[1]).write_bytes(archive.read(entry))
                    return read_cameras(UnityPy.load(str(directory)))
        return read_cameras(UnityPy.load(*(str(path) for path in args.paths)))


def read_cameras(environment):
    cameras = []
    for reader in environment.objects:
        if reader.type.name != "Camera":
            continue
        camera = reader.read()
        game_object = camera.m_GameObject.read()
        transform = next(
            component.component for component in game_object.m_Component
            if component.component.type.name in ("Transform", "RectTransform")
        )
        viewport = camera.m_NormalizedViewPortRect
        cameras.append({
            "name": game_object.m_Name,
            "source_file": reader.assets_file.name,
            "path_id": reader.path_id,
            "hierarchy": camera_transform(transform.read()),
            "projection": "orthographic" if camera.orthographic else "perspective",
            "projection_mode": camera.m_projectionMatrixMode,
            "vertical_fov_degrees": camera.field_of_view,
            "orthographic_half_height": camera.orthographic_size,
            "near": camera.near_clip_plane,
            "far": camera.far_clip_plane,
            "viewport_xywh": [viewport.x, viewport.y, viewport.width, viewport.height],
            "lens_shift_xy": vector(camera.m_LensShift, "xy") if camera.m_LensShift else None,
        })
    return {"schema": "aov-unity-cameras-v1", "cameras": cameras}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    presets = commands.add_parser("skill-camera", help="list or decode skill-camera presets")
    presets.add_argument("path", type=Path)
    presets.add_argument("--member")
    presets.add_argument("--dictionary", type=Path)
    presets.set_defaults(run=camera_presets)
    actions = commands.add_parser("action-cameras", help="read camera events from an actor action archive")
    actions.add_argument("path", type=Path)
    actions.add_argument("--dictionary", type=Path)
    actions.set_defaults(run=action_cameras)
    replay = commands.add_parser("record", help="read replay metadata without player identities")
    replay.add_argument("path", type=Path, help=".abc or .abch path")
    replay.set_defaults(run=records)
    catalog = commands.add_parser("bundles", help="find local hero and skin bundle candidates")
    catalog.add_argument("path", type=Path, help="root assetbundle directory")
    catalog.add_argument("hero", type=int)
    catalog.add_argument("--skin", type=int, help="replay skin slot, e.g. 4 for bundle prefix 1054")
    catalog.set_defaults(run=bundles)
    cameras = commands.add_parser("unity-cameras", help="read serialized cameras from APK data or readable Unity files")
    cameras.add_argument("paths", nargs="+", type=Path)
    cameras.set_defaults(run=unity_cameras)
    args = parser.parse_args()
    try:
        result = args.run(args)
    except (OSError, ValueError, KeyError, LookupError, ET.ParseError, zipfile.BadZipFile) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

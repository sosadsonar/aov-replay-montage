#!/usr/bin/env python3
"""Build an animated montage scene (GLB) for the video-tracked hero of a replay.

One command: replay (.abc + .abch) -> roster check -> map, towers and crystals ->
the followed hero's original skin model and rig -> clips chosen from the
replay's commands -> one baked "Montage" animation with the follow camera.
Missing game files are copied read-only from the game directory with su.
"""
import argparse
import json
import math
from pathlib import Path
import struct
import zipfile

import numpy as np

from aov import paths

DEFAULT_BUNDLES = paths.BUNDLES
DEFAULT_DICTIONARY = paths.ZSTD_DICT


def load_json(path):
    value = json.loads(Path(path).read_bytes())
    if not isinstance(value, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return value


def heading_vector(degrees):
    """Replay movement angle -> glTF ground direction (x, z).

    The replay convention is (cos d, -sin d) in world X/Z (checked against the
    minimap track); glTF reflects world Z.
    """
    radians = math.radians(degrees)
    return math.cos(radians), math.sin(radians)


def build(args):
    from aov.core.game_assets import AssetStore
    from aov.scene.hero_model import HeroRig, add_baked_animation, yaw_quaternion
    from aov.replay.hero_timeline import actor_commands, build as build_timeline, facing_track, summarize as timeline_summary
    from aov.scene.montage_scene import Scene, add_map, follow_camera, playback_points
    from aov.replay.replay_decode import load_video_alignment, stream_start, summarize

    replay = args.replay.read_bytes()
    sidecar = load_json(args.sidecar or args.replay.with_suffix(".abch"))
    start = stream_start(replay)
    summary = summarize(replay, start, sidecar)
    if not (summary["map_id_matches_sidecar"] and summary["start_timestamp_matches_sidecar"]):
        raise ValueError("the .abc and .abch must have matching map IDs and start timestamps")
    alignment = load_video_alignment(args.video_alignment, replay)
    track = load_json(args.track)
    landmarks = load_json(args.landmarks)
    if not summary["map_id"] == track["map_id"] == landmarks["map_id"]:
        raise ValueError("replay, track and landmarks refer to different maps")
    catalog = load_json(args.catalog)["heroes"]

    roster = []
    for player in summary["players"]:
        hero = catalog.get(str(player.get("heroId")), {})
        skin = hero.get("skins", {}).get(str(player.get("skinId")), {})
        roster.append({**player, "hero_name": hero.get("name"), "skin_name": skin.get("name"),
                       "skin_prefab_id": skin.get("legacy_list_id")})
    actor = next((p for p in roster if p.get("actor_id") == track["actor_id"]), None)
    if actor is None or (actor["heroId"], actor["skinId"]) != (track["hero_id"], track["skin_id"]):
        raise ValueError("the follow track's actor, hero and skin must match the replay roster")

    store = AssetStore(args.bundles, fetch=not args.no_fetch)
    rig = HeroRig(store, actor["heroId"], actor["skinId"], args.dictionary)
    if actor.get("skin_prefab_id") and not rig.prefab.startswith(f"{actor['skin_prefab_id']}_"):
        raise ValueError(f"catalog skin {actor['skin_prefab_id']} disagrees with prefab {rig.prefab}")

    scene = Scene()
    scene.data["scenes"][0]["name"] = f"{actor['hero_name']} montage"
    structures = store.resource("assetbundle/npc/charbattle_5v5_all.assetbundle")
    store.resource("assetbundle/npc/charbattle_5v5_all_raw.assetbundle")
    add_map(scene, args.decoded_zip, landmarks, structures.parent)

    points = playback_points(track)
    t0, t1 = points[0]["video_ms"] / 1000, points[-1]["video_ms"] / 1000
    duration = t1 - t0
    times = np.arange(0, duration, 1 / args.fps)
    times = np.append(times, duration) if duration - times[-1] > 1e-6 else times

    sample_times = np.array([(p["video_ms"] / 1000) - t0 for p in points])
    trajectory = np.array([(p["world_x"], 0.22, -p["world_z"]) for p in points])
    position = np.stack([np.interp(times, sample_times, trajectory[:, k]) for k in range(3)], axis=1)
    camera_path = np.array(follow_camera([tuple(row) for row in trajectory],
                                         [p["video_ms"] for p in points]))
    camera_position = np.stack([np.interp(times, sample_times, camera_path[:, k]) for k in range(3)], axis=1)

    tracking = scene.node(f"{actor['hero_name']} tracking root", translation=position[0].tolist(),
                          extras={k: actor[k] for k in actor if k != "skin_prefab_id"})
    facing_node = scene.add("nodes", {"name": f"{actor['hero_name']} facing", "children": []})
    scene.data["nodes"][tracking]["children"] = [facing_node]
    rig.add_to_scene(scene, facing_node)

    commands, step = actor_commands(replay, start, actor["actor_id"], alignment)
    segments, facing = build_timeline(commands, step, actor["heroId"], rig.actions, rig.clips,
                                      rig.info, (t0, t1), args.attack_interval)
    headings = facing_track(facing, times)
    fallback = next((h for h in headings if h is not None), 0.0)
    rotations = [yaw_quaternion(*heading_vector(h if h is not None else fallback)) for h in headings]
    scene.data["nodes"][facing_node]["rotation"] = list(rotations[0])

    poses = rig.pose_tracks(segments, times)
    camera_id = scene.add("cameras", {"name": "Follow shot", "type": "orthographic",
                                      "orthographic": {"xmag": 13, "ymag": 7.3, "znear": 0.1, "zfar": 160}})
    tilt = math.atan2(-18, 10) / 2
    camera = scene.node("Follow camera", camera=camera_id, translation=camera_position[0].tolist(),
                        rotation=[math.sin(tilt), 0, 0, math.cos(tilt)])
    add_baked_animation(
        scene, "Montage", times,
        [(rig.nodes[path], tracks) for path, tracks in poses.items()],
        extra_channels=[(tracking, "translation", position, "LINEAR"),
                        (facing_node, "rotation", rotations, "LINEAR"),
                        (camera, "translation", camera_position, "LINEAR")])
    if args.clip_library:
        for name in sorted(rig.clips):
            clip = rig.clips[name]
            clip_times = np.linspace(0, clip.duration, max(2, int(round(clip.duration * args.fps)) + 1))
            single = [{"clip": name, "start": 0.0, "end": clip.duration, "fade": 0.0,
                       "offset": 0.0, "speed": 1.0, "source": name}]
            tracks = rig.pose_tracks(single, clip_times)
            add_baked_animation(scene, f"Clip {name}", clip_times,
                                [(rig.nodes[path], t) for path, t in tracks.items()])

    moving_check = heading_agreement(facing, commands, t0, sample_times, trajectory)
    report = {
        "replay_sha256_matches_video_alignment": True,
        "hero": {"hero_id": actor["heroId"], "skin_slot": actor["skinId"], "hero_name": actor["hero_name"],
                 "skin_name": actor["skin_name"], "prefab": rig.prefab, "bundle": rig.bundle,
                 "meshes": rig.meshes, "nodes": len(rig.nodes)},
        "clips": {name: {"seconds": round(c.duration, 3), "source": rig.clip_sources[name],
                         "bound_tracks": len(set(c.tracks) & set(rig.nodes)), "tracks": len(c.tracks)}
                  for name, c in sorted(rig.clips.items())},
        "actions": {name: {k: row[k] for k in ("clip", "length", "commit", "cross_fade")}
                    for name, row in sorted(rig.actions.items())},
        "window_video_seconds": [round(t0, 3), round(t1, 3)],
        "frames": len(times), "fps": args.fps, "attack_interval_seconds": args.attack_interval,
        "timeline": timeline_summary(segments),
        "heading_vs_track": moving_check,
        "roster": [{k: p.get(k) for k in ("heroId", "skinId", "bCamp", "hero_name", "skin_name")} for p in roster],
    }
    scene.data["scenes"][0]["extras"] = {
        "video_start_ms": points[0]["video_ms"], "video_end_ms": points[-1]["video_ms"],
        "timestamp_note": "Animation second zero starts at video_start_ms.",
        "positions": "Estimated from the recorded minimap. Body clips follow the replay commands.",
        "segments": [{k: (round(v, 4) if isinstance(v, float) else v) for k, v in s.items()} for s in segments],
        "roster": report["roster"],
    }
    return scene.file_bytes(), report


def heading_agreement(facing, commands, t0, sample_times, trajectory):
    """Median angle between commanded movement direction and minimap motion."""
    moves = [(t - t0, f["degrees"]) for t, name, f in commands if name == "move_direction"]
    errors = []
    for i in range(len(sample_times) - 1):
        dt = sample_times[i + 1] - sample_times[i]
        dx, dz = trajectory[i + 1, 0] - trajectory[i, 0], trajectory[i + 1, 2] - trajectory[i, 2]
        if dt <= 0 or math.hypot(dx, dz) / dt < 2.0:
            continue
        mid = (sample_times[i] + sample_times[i + 1]) / 2
        recent = [deg for t, deg in moves if mid - 0.5 <= t <= mid]
        if not recent:
            continue
        hx, hz = heading_vector(recent[-1])
        angle = math.degrees(math.atan2(hx * dz - hz * dx, hx * dx + hz * dz))
        errors.append(abs(angle))
    if not errors:
        return {"samples": 0}
    errors.sort()
    return {"samples": len(errors), "median_degrees": round(errors[len(errors) // 2], 1),
            "p90_degrees": round(errors[int(len(errors) * 0.9)], 1)}


def options():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("replay", type=Path, help="match .abc file (its .abch sidecar sits beside it)")
    parser.add_argument("output", type=Path, help="new .glb file")
    parser.add_argument("--sidecar", type=Path)
    parser.add_argument("--track", type=Path, default=paths.ELSU_TRACK)
    parser.add_argument("--video-alignment", type=Path, default=paths.ELSU_ALIGNMENT)
    parser.add_argument("--landmarks", type=Path, default=paths.LANDMARKS)
    parser.add_argument("--decoded-zip", type=Path, default=paths.DECODED_ZIP)
    parser.add_argument("--catalog", type=Path, default=paths.SKIN_CATALOG)
    parser.add_argument("--bundles", type=Path, default=DEFAULT_BUNDLES, help="local game-file mirror")
    parser.add_argument("--dictionary", type=Path, default=DEFAULT_DICTIONARY, help="the game's Zstandard dictionary")
    parser.add_argument("--fps", type=float, default=30.0)
    parser.add_argument("--attack-interval", type=float, default=1.0,
                        help="seconds between basic attacks while the attack button streak lasts (assumed)")
    parser.add_argument("--clip-library", action="store_true", help="also export each clip as its own animation")
    parser.add_argument("--no-fetch", action="store_true", help="do not copy missing files from the game with su")
    parser.add_argument("--report", type=Path, help="write the build report JSON here")
    parser.add_argument("--game-files-only", action="store_true",
                        help="build a 5v5 scene with command-derived position estimates")
    parser.set_defaults(simulate=False)
    if paths.SIMULATOR:
        parser.add_argument("--simulate", action="store_true",
                            help="game-files-only: use the Python simulator instead of the game's own battle code")
    parser.add_argument("--seconds", type=float, default=65.0, help="game-files-only clip length")
    parser.add_argument("--art-level", type=int, default=2, choices=(0, 1, 2, 3, 4, 5),
                        help="game-files-only map art quality (scene_artist_5v5_v4_lv<N>); 0 = "
                             "navmesh floor with design grass/river volumes")
    parser.add_argument("--no-units", dest="units", action="store_false",
                        help="omit minions and jungle monsters")
    parser.add_argument("--no-audio", dest="audio", action="store_false",
                        help="skip the sound (FLAC) written beside the GLB")
    parser.add_argument("--audio-format", default="flac", help="kind of sound file: flac, wav, ogg, m4a or mp3")
    parser.add_argument("--lod", default="3", choices=("show", "1", "2", "3"),
                        help="hero models: show (hero screen, finest), 1 (best of a match) ... 3; missing ones fall back")
    parser.add_argument("--stems", action="store_true",
                        help="also write the followed hero, the others, the voices and the announcer as files of their own")
    parser.add_argument("--max-units", type=int, help="most minions and monsters in the scene (default 120)")
    parser.add_argument("--clean", action="store_true", help="leave out the markers of our own (team disks, HP bars)")
    parser.add_argument("--no-vfx", dest="vfx", action="store_false",
                        help="game-files-only: leave out the skill effect stand-ins")
    parser.add_argument("--start", type=float, default=None,
                        help="game-files-only window start in match seconds (default: the window "
                             "with the most deaths, targeted duels and fights)")
    parser.add_argument("--focus-hero", type=int, default=None,
                        help="game-files-only follow hero ID (default: the hero with the most casts aimed at a hero)")
    parser.add_argument("--validation-track", type=Path,
                        help="optional existing video track used only to measure position error")
    return parser


def main():
    parser = options()
    args = parser.parse_args()
    if args.output.suffix.lower() != ".glb":
        parser.error("output must have a .glb extension")
    if not (math.isfinite(args.fps) and args.fps > 0 and math.isfinite(args.seconds) and args.seconds > 0):
        parser.error("fps and seconds must be positive and finite")
    if args.game_files_only and args.clip_library:
        parser.error("--clip-library applies to the single-hero follow export")
    if args.validation_track and not args.game_files_only:
        parser.error("--validation-track requires --game-files-only")
    try:
        if args.game_files_only:
            from aov.scene.replay_montage import build_game_files
            payload, report = build_game_files(args)
        else:
            payload, report = build(args)
        with args.output.open("xb") as file:
            file.write(payload)
    except (OSError, ValueError, KeyError, TypeError, struct.error, zipfile.BadZipFile) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")
    text = json.dumps(report, ensure_ascii=False, indent=1)
    if args.report:
        args.report.write_text(text + "\n", encoding="utf-8")
    keys = ("decor", "shots", "frames") if args.game_files_only else (
        "hero", "timeline", "heading_vs_track", "frames")
    print(json.dumps({k: report[k] for k in keys}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()

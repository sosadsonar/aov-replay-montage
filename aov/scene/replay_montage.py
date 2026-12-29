"""Build a 5v5 montage using only the local replay and game assets."""
import math
import re
import subprocess
import zipfile
from pathlib import Path

import numpy as np

from aov.scene import evolved, flowborn
from aov.scene.death_pose import CORPSE_SECONDS, bake_collapse
from aov.core.game_assets import shared_store
from aov.replay.replay_motion import TICK
from aov.scene.game_bodies import Series, add_body
from aov.scene.hero_model import add_baked_animation, yaw_quaternion
from aov.replay.hero_timeline import facing_track, segments_from_states
from aov.scene.map_decor import add_decor
from aov.tables.map_landmarks import inspect
from aov.scene.montage_scene import Scene, add_map, column
from aov.scene.show_rig import hero_rig
from aov.replay.replay_decode import stream_start, summarize

SOURCES = {
    "game": "Positions, facing, HP, deaths, casts, minions, monsters, towers and projectiles come from the game's own "
            "battle code replaying the recorded inputs (aov.native.battle).",
    "simulator": "Positions, casts and deaths come from the Python simulator (aov.sim): recorded inputs run through "
                 "rewritten movement and combat rules; deaths are inferred from silent input gaps. Minions and monsters "
                 "follow the wave and spawn tables, towers are never destroyed.",
}
LIMITATIONS = (
    "Clips are chosen from each action's own animation event; blending between them is not the game's.",
    "Skill effects are textured stand-ins for the game's particle systems.",
    "Fog of war is not applied.",
)
HERO_CORPSE = 3.1                         # s a fallen hero stays at least: a video shows 1.7 s and more, minions get 3.1
HERO_DUEL = 12.0                          # units: a killer further away stays out of the shot


def evidence(roster, sim, dead):
    """Per-actor timed highlight evidence: skills aimed at an enemy hero, own casts, and deaths with their killer."""
    camp = [p["bCamp"] for p in roster]
    duels, activity = [], [[] for _ in roster]
    for i, player in enumerate(roster):
        last_attack = -math.inf
        for t, skill_id, _, _, _, target in sim["casts"][i]:
            if skill_id // 100 != player["heroId"]:
                continue
            attack = skill_id % 100 < 10
            if attack and t - last_attack < .75:
                continue
            activity[i].append((t, 1 if attack else 3))
            if attack:
                last_attack = t
            elif target is not None and camp[target] != camp[i]:
                duels.append((t, i, target))
    if "kills" in sim:
        return duels, activity, sim["kills"]
    starts = [np.flatnonzero(dead[1:, i] & ~dead[:-1, i]) + 1 for i in range(len(roster))]
    return duels, activity, [(k * TICK, None, i) for i, ticks in enumerate(starts) for k in ticks]


def director(times, positions, roster, found, anchor, dead_ticks):
    """Choose shots: deaths first, then targeted duels, then nearby fights."""
    duels, activity, deaths = found
    camp = np.array([p["bCamp"] for p in roster])
    blue, red = np.flatnonzero(camp == 1), np.flatnonzero(camp == 2)
    offset = np.array([0., 18., 10.])
    t_lo, t_hi = times[0], times[-1]
    candidates = []  # (priority, score, start, end, actors, kind)
    tick_of = lambda t: min(len(dead_ticks) - 1, max(0, round(t / TICK)))
    for t, killer, victim in deaths:
        if t_lo <= t <= t_hi:
            # The 3 s before the death, with the killer in the picture when they are near.
            k = min(len(times) - 1, int(np.searchsorted(times, t)))
            near = killer is not None and np.linalg.norm(positions[k, killer] - positions[k, victim]) <= HERO_DUEL
            candidates.append((3, 10.0, t - 3.0, t + 1.0, [victim, killer] if near else [victim], "death"))
    for t, i, j in duels:
        if t_lo <= t <= t_hi and not dead_ticks[tick_of(t), i]:
            candidates.append((2, 6.0, t - 1.2, t + 2.8, [i, j], "duel"))
    step = max(1, round(.5 / (times[1] - times[0])))
    for j in range(0, len(times), step):
        t, points = times[j], positions[j]
        alive = ~dead_ticks[tick_of(t)]
        strength = np.array([sum(w for when, w in rows if abs(when - t) <= .75) for rows in activity])
        distances = np.linalg.norm(points[blue, None] - points[red], axis=2)
        scores = strength[blue, None] + strength[red] - distances / 4
        scores[(distances > 10) | (strength[blue, None] + strength[red] < 3)] = -math.inf
        scores[~alive[blue]] = -math.inf
        scores[:, ~alive[red]] = -math.inf
        a, b = np.unravel_index(scores.argmax(), scores.shape)
        if np.isfinite(scores[a, b]):
            candidates.append((1, float(scores[a, b]), t - 1.1, t + 2.9,
                               [int(blue[a]), int(red[b])], "engagement_candidate"))
    selected = []
    for priority, score, start, end, actors, kind in sorted(candidates, key=lambda c: (-c[0], -c[1])):
        start, end = max(t_lo, start), min(t_hi, end)
        if end - start >= 2 and all(end + 1.0 <= s or start - 1.0 >= e for s, e, _, _ in selected):
            selected.append((start, end, actors, kind))
    targets = positions[:, anchor].copy()
    cuts = [{"start": round(float(t_lo), 3), "shot": "follow", "actor_ids": [roster[anchor]["actor_id"]]}]
    boundaries = [0]
    for start, end, actors, kind in sorted(selected):
        lo, hi = np.searchsorted(times, [start, end])
        # Half way between the two, but on the first one alone while the other is still far off.
        first, other = positions[lo:hi, actors[0]], positions[lo:hi, actors[-1]]
        apart = np.linalg.norm(other - first, axis=1)[:, None]
        targets[lo:hi] = first + (other - first) * (1 - apart / (2 * HERO_DUEL)).clip(0, .5)
        boundaries.extend((lo, hi))
        cuts.extend((
            {"start": round(float(times[lo]), 3), "shot": kind,
             "actor_ids": [roster[i]["actor_id"] for i in actors]},
            {"start": round(float(times[min(hi, len(times) - 1)]), 3), "shot": "follow",
             "actor_ids": [roster[anchor]["actor_id"]]},
        ))
    boundaries.append(len(times))
    for lo, hi in zip(boundaries, boundaries[1:]):
        if hi <= lo:
            continue
        smoothed = targets[lo:hi].copy()
        radius = max(1, round(.35 / (times[1] - times[0])))
        for j in range(lo, hi):
            smoothed[j - lo] = targets[max(lo, j - radius):min(hi, j + radius + 1)].mean(0)
        targets[lo:hi] = smoothed
    cuts = [row for i, row in enumerate(cuts) if not i + 1 < len(cuts) or row["start"] != cuts[i + 1]["start"]]
    return targets + offset, cuts


def best_window(duration, seconds, found):
    """Start time of the `seconds` window with the most highlight evidence."""
    duels, activity, deaths = found
    score = np.zeros(int(duration) + 1)
    for t, _, _ in deaths:
        score[int(t)] += 10
    for t, _, _ in duels:
        score[int(t)] += 3
    for rows in activity:
        for t, w in rows:
            score[min(int(t), len(score) - 1)] += w * .2
    width = max(1, int(seconds))
    totals = np.convolve(score, np.ones(width), mode="valid")
    return float(np.argmax(totals)) if len(totals) else 0.0


def add_actor(scene, store, player, dictionary, states, facing, position, times, start, *, ground_y=0, series=None,
              base_speed=3.6, other_rig=None, lod="3"):
    name = player["hero_name"]
    tracking = scene.node(f"{name} tracking root", translation=position[0].tolist(),
                          extras={"actor_id": player["actor_id"], "camp": player["bCamp"]})
    facing_node = scene.add("nodes", {"name": f"{name} facing", "children": []})
    scene.data["nodes"][tracking]["children"] = [facing_node]
    extra = [(tracking, "translation", position, "LINEAR")]
    clock = times + start
    ticks = np.clip(np.floor(clock / TICK + 1e-9).astype(int), 0, len(states) - 1)
    dead = np.asarray(states) == "dead"
    deaths = dead & ~np.r_[False, dead[:-1]]
    death_tick = np.maximum.accumulate(np.where(deaths, np.arange(len(dead)), 0))
    age = np.where(dead[ticks], np.maximum(0, clock - death_tick[ticks] * TICK), -1)

    def hide_corpse(stay):
        visible = age <= stay
        if not visible.all():
            extra.append((tracking, "scale", [(1, 1, 1) if v else (0, 0, 0) for v in visible], "STEP"))
    checkpoint = {key: len(items) for key, items in scene.data.items() if isinstance(items, list)}
    binary_length = len(scene.bin)
    try:
        rig = hero_rig(store, player["heroId"], player["skinId"], dictionary, lod, player.get("evolved", (0, ())), player.get("wear"))
        rig.add_to_scene(scene, facing_node)
    except (ValueError, OSError, KeyError, NotImplementedError, IndexError) as exc:
        for table, length in checkpoint.items():
            del scene.data[table][length:]
        del scene.bin[binary_length:]
        scene.data["nodes"][facing_node]["children"] = []
        hide_corpse(CORPSE_SECONDS)
        vertices, faces = column(.52, 1.65)
        color = (.15, .56, .88) if player["bCamp"] == 1 else (.92, .22, .18)
        material = scene.material(f"{name} marker", color)
        scene.data["nodes"][facing_node].update(
            mesh=scene.mesh(f"{name} marker", vertices, faces, material),
            extras={"aov_director_helper": True})
        return [], extra, {"mode": "marker", "reason": str(exc), "_rig": None}
    lying = "Dead" in rig.clips and series is not None
    hide_corpse(max(HERO_CORPSE, rig.clips["Dead"].duration) if lying else CORPSE_SECONDS)
    heading_rows = [(k * TICK - start, float(facing[k])) for k in range(len(facing))
                    if start - 1 <= k * TICK <= start + times[-1] + 1]
    angles = facing_track(heading_rows, times)
    quats = [yaw_quaternion(math.cos(math.radians(a or 0)), math.sin(math.radians(a or 0))) for a in angles]
    scene.data["nodes"][facing_node]["rotation"] = list(quats[0])
    extra.append((facing_node, "rotation", quats, "LINEAR"))
    if series is not None:
        bones, channels, model, body = add_body(scene, rig, facing_node, series, times, start, base_speed, other_rig)
        if "Dead" not in rig.clips:
            extra.extend(bake_collapse(scene, rig, facing_node, model.parts[0][1], age, ground_y - position[0, 1]))
        return bones, extra + channels, {"mode": "rig", "prefab": rig.prefab, "stand_in": rig.stand_in, "clips": body["clips"], "models": body["models"],
                                         "skeleton": rig.skeleton_source, "_rig": rig, "_model": model,
                                         "_heading": np.array([a or 0 for a in angles], float)}
    window = (start, start + times[-1] + 1e-6)
    segments = segments_from_states([s for s in states], TICK, rig.actions, rig.clips, rig.info, window)
    for previous, row in zip(segments, segments[1:]):
        if previous["source"] == "dead":
            row["fade"] = 0.0
    for row in segments:
        if row["clip"] not in rig.clips:
            row["clip"] = "Idle"
    poses = rig.dress(scene, segments, times, rig.pose_tracks(segments, times))
    extra.extend(bake_collapse(scene, rig, facing_node, poses, age, ground_y - position[0, 1]))
    return [(rig.nodes[path], values) for path, values in poses.items()], extra, {
        "mode": "rig", "prefab": rig.prefab, "stand_in": rig.stand_in, "clips": sorted({row["clip"] for row in segments}),
        "skeleton": rig.skeleton_source, "_rig": rig}


def other_model(store, library, resource, skins=None):
    """Rig of a model a hero turns into, or None. The game looks for it as it does for effects (ParticleUtil.InitLodParam): first the one of the
    skin. skins: {hero id: skin slot} of the match; the folder of the model says whose it is, for some turn others into animals."""
    from aov.scene.unit_rigs import PrefabRig
    owner = re.search(r"/(\d{3})_[^/]*/[^/]*$", resource.replace("\\", "/"))
    hero = int(owner[1]) if owner else 0
    found = library.find(resource, hero, (skins or {}).get(hero, 0))
    if found is None:
        return None
    try:
        return PrefabRig(store, found[0], resource.replace("\\", "/").rsplit("/", 1)[-1], path_id=found[1])
    except (ValueError, OSError, KeyError, IndexError) as exc:
        print(f"{resource}: {exc}")
        return None


def effect_anchors(track, models, times, start):
    """object id -> effect_export.Anchor: heroes with their posed bones, everything else from its recorded path."""
    from aov.scene.effect_export import Anchor
    units = {u.id: u for u in track.units()}
    paths, bullets, cache = track.record["events"]["paths"], track.record["bullets"], {}

    def forward(angle):
        return np.stack([np.cos(np.radians(angle)), -np.sin(np.radians(angle))], axis=1)

    def build(key):
        if key in track.index:
            i = track.index[key]
            clock = np.arange(track.last + 1) * TICK - start
            at = np.c_[track.position[:, i, 0], track.height[:, i], -track.position[:, i, 1]]
            ahead, bones = forward(track.facing[:, i]), None
            model, heading, _ = models.get(key, (None, None, None))
            if model is not None:                        # inside the window: as the body is drawn, turning smoothly
                outside = (clock < times[0]) | (clock > times[-1])
                before = outside & (clock < times[0])
                after = outside & ~before
                inside = np.stack([np.interp(times, clock, at[:, k]) for k in range(3)], axis=1)
                at = np.concatenate([at[before], inside, at[after]])
                ahead = np.concatenate([ahead[before], forward(heading), ahead[after]])
                clock, bones = np.r_[clock[before], times, clock[after]], model.bones
            return Anchor(clock, at, ahead, bones, times)
        rows = paths.get(key)
        if rows is not None and len(rows):
            rows = np.array(rows, float)
            flying = key in bullets
            return Anchor(rows[:, 0] * TICK - start, rows[:, 1:4] / 1000, rows[:, [4, 6]], actor=not flying)
        if key in bullets:
            rows = bullets[key]["rows"].astype(float)
            ahead = np.gradient(rows[:, [1, 3]], axis=0) if len(rows) > 1 else np.array([[0., 1]])
            return Anchor(rows[:, 0] * TICK - start, rows[:, 1:4] / 1000, ahead, actor=False)
        if key in units:
            u = units[key]
            return Anchor(u.ticks * TICK - start, np.c_[u.position[:, 0], u.height, -u.position[:, 1]],
                          forward(u.facing))
        return None

    def anchor(key):
        if key not in cache:
            cache[key] = build(key)
        return cache[key]
    return anchor


def add_health_bar(scene, root, name, camp, share, *, height=2.7, width=1.5, thickness=.2):
    """A bar above a node that faces the gameplay camera and shrinks to the right end's share (0..1 per frame).
    Returns its animation channel. A director helper, so clean renders can hide it."""
    tilt = math.atan2(18, 10) - math.pi / 2                  # the camera looks down from 18 up and 10 back
    frame = scene.add("nodes", {"name": f"{name} HP bar", "translation": [0, height, 0], "children": [],
                                "rotation": [math.sin(tilt / 2), 0, 0, math.cos(tilt / 2)],
                                "extras": {"aov_director_helper": True}})
    scene.data["nodes"][root].setdefault("children", []).append(frame)
    fill = None
    for part, color, edge, depth in (("back", (.03, .03, .04), .05, 0),
                                     ("fill", (.2, .62, .95) if camp == 1 else (.93, .25, .2), 0, .03)):
        key = f"HP bar {part} {camp}"
        mesh = next((k for k, m in enumerate(scene.data["meshes"]) if m["name"] == key), None)
        if mesh is None:
            low, high = -thickness / 2 - edge, thickness / 2 + edge
            corners = [(-edge, low, depth), (width + edge, low, depth), (width + edge, high, depth), (-edge, high, depth)]
            mesh = scene.mesh(key, corners, (0, 1, 2, 0, 2, 3), scene.material(key, color))
        fill = scene.add("nodes", {"name": f"{name} HP {part}", "mesh": mesh, "translation": [-width / 2, 0, 0],
                                   "extras": {"aov_director_helper": True}})
        scene.data["nodes"][frame]["children"].append(fill)
    return fill, "scale", [(max(float(s), 1e-3), 1, 1) for s in share], "LINEAR"


def add_units(scene, store, args, landmarks, sim, times, start, duration, focus):
    """Minions, monsters and fallen buildings: as recorded by the game's code, else from the wave tables."""
    from aov.scene.unit_rigs import MAX_UNITS, add_recorded_units, add_world_units
    from aov.tables.world_units import parse_design
    with zipfile.ZipFile(args.decoded_zip) as archive:
        if "track" in sim:
            return add_recorded_units(scene, store, archive, sim["track"].units(), times, start, duration, focus_xz=focus,
                                      max_units=getattr(args, "max_units", None) or MAX_UNITS,
                                      track=sim["track"])
        lanes, camps = parse_design(archive.read(landmarks["design_resource"]))
        return add_world_units(scene, store, archive, landmarks, lanes, camps, times, start, duration, focus_xz=focus)


def add_camera(scene, name, xmag, ymag, translation, tilt):
    camera = scene.add("cameras", {"name": name, "type": "orthographic",
                       "orthographic": {"xmag": xmag, "ymag": ymag, "znear": .1, "zfar": 210}})
    return scene.node(name, camera=camera, translation=list(map(float, translation)),
                      rotation=[math.sin(tilt/2), 0, 0, math.cos(tilt/2)])


def compare_observations(paths, roster, args):
    """Use the preexisting Elsu observations for validation alone."""
    if args.validation_track is None:
        return None
    from aov.scene.build_montage import load_json
    from aov.replay.replay_decode import load_video_alignment
    replay = args.replay.read_bytes()
    load_video_alignment(args.video_alignment, replay)
    track = load_json(args.validation_track)
    i = next(i for i, p in enumerate(roster) if (p["actor_id"], p["heroId"]) ==
             (track["actor_id"], track["hero_id"]))
    points = [p for p in track["points"] if 0 <= p["replay_frame"] < len(paths)]
    if not points:
        return {"compared_samples": 0}
    observed = np.asarray([(p["world_x"], -p["world_z"]) for p in points])
    predicted = paths[[p["replay_frame"] for p in points], i]
    error = np.linalg.norm(observed-predicted, axis=1)
    return {"compared_samples": len(points), "median_world_error": round(float(np.median(error)), 2),
            "mean_world_error": round(float(error.mean()), 2),
            "p90_world_error": round(float(np.percentile(error, 90)), 2),
            "max_world_error": round(float(error.max()), 2)}


def build_game_files(args):
    from aov.scene.build_montage import load_json
    replay = args.replay.read_bytes()
    offset = stream_start(replay)
    summary = summarize(replay, offset, load_json(args.sidecar or args.replay.with_suffix(".abch")))
    landmarks = inspect(args.decoded_zip, summary["map_id"])
    if (not summary["map_id_matches_sidecar"] or not summary["start_timestamp_matches_sidecar"]
            or summary["map_id"] != landmarks["map_id"]):
        raise ValueError("mismatched replay, sidecar or map")
    catalog = load_json(args.catalog)["heroes"]
    roster = sorted(summary["players"], key=lambda p: (p["bCamp"], p["bPosOfCamp"]))
    if (len(roster) != 10 or len({p["actor_id"] for p in roster}) != 10
            or {(p["bCamp"], p["bPosOfCamp"]) for p in roster} != {(c, i) for c in (1, 2) for i in range(5)}):
        raise ValueError("map 20011 montage requires ten uniquely mapped replay actors")
    for p in roster:
        p["hero_name"] = catalog.get(str(p["heroId"]), {}).get("name") or f"Hero {p['heroId']}"
        if (p["heroId"], p["skinId"]) in evolved.table():
            p["evolved"] = evolved.worn(replay).get(p["actor_id"], (0, ()))
        if p["heroId"] in flowborn.HEROES:
            p["wear"] = flowborn.of_player(replay[:offset], p["at"])
    anchor = next((i for i, p in enumerate(roster) if p["heroId"] == args.focus_hero), None)
    if anchor is None and args.focus_hero is not None:
        raise ValueError("--focus-hero must exist in the replay roster")
    match_seconds = summary["frame_count"] * TICK
    source = "simulator" if args.simulate else "game"
    if args.simulate:
        from aov.sim.coupled import estimate
        paths, _, motion, sim = estimate(replay, offset, roster, args.decoded_zip, landmarks,
                                         summary["frame_count"], attack_interval=args.attack_interval)
    else:
        from aov.native.track import estimate
        paths, _, motion, sim = estimate(args.replay.stem, roster, summary["frame_count"])
    states, facing = sim["states"], sim["facing"]
    dead = np.array([[s == "dead" for s in row] for row in states])
    found = evidence(roster, sim, dead)
    if anchor is None:
        casts = [i for _, i, _ in found[0]]
        anchor = max(range(len(roster)), key=casts.count)
    start = args.start
    if start is None:
        start = best_window(match_seconds, args.seconds, found)
    start = max(0.0, min(start, match_seconds - 1))
    duration = min(args.seconds, match_seconds - start)
    times = np.arange(int(math.floor(duration * args.fps)) + 1) / args.fps
    if len(times) < 2:
        raise ValueError("clip must span at least two output frames")
    clock = np.arange(len(paths)) * TICK
    positions = np.full((len(times), len(roster), 3), 0.22)
    for i in range(len(roster)):
        positions[:, i, 0] = np.interp(times + start, clock, paths[:, i, 0])
        positions[:, i, 2] = np.interp(times + start, clock, paths[:, i, 1])
        if "track" in sim:
            positions[:, i, 1] = np.interp(times + start, clock, sim["track"].height[:len(clock), i])

    store = shared_store(args.bundles, not args.no_fetch)
    scene = Scene()
    scene.data["scenes"][0]["name"] = f"Map 20011 replay montage (positions: {source})"
    structures = store.resource("assetbundle/npc/charbattle_5v5_all.assetbundle")
    store.resource("assetbundle/npc/charbattle_5v5_all_raw.assetbundle")
    art = None
    if getattr(args, "art_level", 2):
        try:
            from aov.scene.art_scene import add_art_scene
            art = add_art_scene(scene, store, args.art_level, camp=roster[anchor]["bCamp"])
        except (ValueError, OSError, KeyError) as exc:
            art = {"error": str(exc)}
    use_art = art is not None and "error" not in art
    add_map(scene, args.decoded_zip, landmarks, structures.parent, floor=not use_art)
    decor = {"art_scene": art} if use_art else add_decor(scene, args.decoded_zip, landmarks, store=store)
    if art is not None and not use_art:
        decor["art_scene"] = art
    local = ([(t - start, i, j) for t, i, j in found[0]], [[(t - start, w) for t, w in rows] for rows in found[1]],
             [(t - start, k, v) for t, k, v in found[2]])
    camera_path, cuts = director(times, positions, roster, local, anchor,
                                 dead[int(start / TICK):][:int(math.ceil(duration / TICK)) + 2])
    for cut in cuts:
        cut["match_time"] = round(cut["start"] + start, 3)
    camera = add_camera(scene, "Replay director", 13, 7.3, camera_path[0], math.atan2(-18, 10))
    add_camera(scene, "Minimap overview", 62, 62, (0, 140, 0), -math.pi/2)
    channels = [(camera, "translation", camera_path, "STEP")]
    bones, actors, disks, rigs = [], [], {}, []
    for camp, color in [(1, (.15, .56, .88)), (2, (.92, .22, .18))]:
        v, f = column(.64, .06)
        disks[camp] = scene.mesh(f"Team {camp} position", v, f, scene.material(f"Team {camp}", color))
    clean, game, library, speeds, models = getattr(args, "clean", False), sim.get("track"), None, {}, {}
    if game is not None:
        from aov.replay.replay_motion import movement_speeds
        from aov.scene.effect_library import EffectLibrary
        speeds = movement_speeds(args.decoded_zip, landmarks["map_id"], [p["heroId"] for p in roster])
        library = EffectLibrary(store, [(p["heroId"], p["skinId"]) for p in roster])
        objects = {v: k for k, v in game.index.items()}
    for i, player in enumerate(roster):
        column_states = [row[i] for row in states]
        series = None if game is None else Series(game, objects[i], game.raw[:, i], game.facing[:, i], game.behaviour[:, i],
                                                  game.dead[:, i])
        poses, track, model = add_actor(scene, store, player, args.dictionary, column_states,
                                        facing[:, i], positions[:, i], times, start,
                                        ground_y=0 if use_art else .20, series=series,
                                        base_speed=speeds.get(player["heroId"], 3600) / 1000,
                                        other_rig=lambda name: other_model(store, library, name, {p["heroId"]: p["skinId"] for p in roster}),
                                        lod=getattr(args, "lod", "3"))
        root = track[0][0]
        if not clean:
            disk = scene.add("nodes", {"name": f"{player['hero_name']} position disk",
                                      "mesh": disks[player["bCamp"]],
                                      "extras": {"aov_director_helper": True}})
            scene.data["nodes"][root]["children"].append(disk)
        if "hp" in sim and not clean:
            channels.append(add_health_bar(scene, root, player["hero_name"], player["bCamp"],
                                           np.interp(times + start, clock, sim["hp"][:, i])))
        bones.extend(poses)
        channels.extend(track)
        rigs.append(model.pop("_rig"))
        if game is not None:
            models[objects[i]] = (model.pop("_model", None), model.pop("_heading", None), positions[:, i])
        lo, hi = int(start / TICK), int((start + duration) / TICK) + 1
        window_events = [e for e in motion[i]["events"] if start <= e["time"] <= start + duration
                         and not e["event"].startswith("skill ")]
        info = {k: v for k, v in motion[i].items() if k != "events"}
        actors.append({**player, **info, **model, "window_events": window_events,
                       "window_distance_world_units": round(float(
                           np.linalg.norm(np.diff(paths[lo:hi, i], axis=0), axis=1).sum()), 1)})
    units = None
    if getattr(args, "units", True):
        try:
            unit_bones, unit_channels, units = add_units(scene, store, args, landmarks, sim, times, start, duration,
                                                         positions[len(times) // 2, anchor, [0, 2]])
            bones.extend(unit_bones)
            channels.extend(unit_channels)
        except (ValueError, OSError, KeyError, IndexError) as exc:
            units = {"error": str(exc)}
    animation = add_baked_animation(scene, "Montage", times, bones, extra_channels=channels)
    effects = None
    if getattr(args, "vfx", True) and game is not None and getattr(args, "output", None):
        from aov.scene.effect_export import export
        from aov.scene.shaders import ShaderBook
        effects = export(Path(args.output).with_suffix(".vfx"), game.record, library, ShaderBook(store),
                         effect_anchors(game, models, times, start), start, float(times[-1]), args.fps, roster[anchor]["bCamp"],
                         ground=0.0)
    elif getattr(args, "vfx", True):
        from aov.tables.action_rules import ActionLibrary
        from aov.scene.vfx import add_effects
        effects = add_effects(scene, animation, store, ActionLibrary(args.decoded_zip, small=True), roster, rigs,
                              sim["casts"], start, start + duration,
                              bullets=sim["track"].bullets() if "track" in sim else None)
    audio = None
    if getattr(args, "audio", True) and getattr(args, "output", None) and game is not None:
        from aov.scene.match_sound import render
        try:
            audio = render(game, roster, anchor, start, float(times[-1]), Path(args.output).with_suffix("." + getattr(args, "audio_format", "flac")),
                           stems=getattr(args, "stems", False))
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
            audio = {"error": str(exc)}
    elif getattr(args, "audio", True) and getattr(args, "output", None):
        try:
            from aov.tables.action_rules import ActionLibrary as _Library
            from aov.scene.montage_audio import build_audio
            audio = build_audio(_Library(args.decoded_zip), roster, sim["casts"], anchor, start, duration,
                                Path(args.output).with_suffix(".wav"))
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
            audio = {"error": str(exc)}
    report = {"map_id": landmarks["map_id"],
              "window_start": round(start, 3), "seconds": round(float(times[-1]), 3),
              "fps": args.fps, "frames": len(times), "hero_object_ids": sim["hero_objects"],
              "units": units, "audio": audio,
              "actors": actors, "decor": decor, "effects": effects, "shots": cuts,
              "positions_from": source, "limitations": (SOURCES[source], *LIMITATIONS)}
    check = compare_observations(paths, roster, args)
    if check is not None:
        report["validation_against_video"] = check
    scene.data["scenes"][0]["extras"] = {k: v for k, v in report.items() if k != "actors"}
    return scene.file_bytes(), report

#!/usr/bin/env python3
"""Per-match event timeline (kills/deaths, recalls, level-ups, purchases, skill casts).

Events are a flat, time-sorted list in match seconds so a director (or the Blender
add-on) can jump to a moment.

Sources:
* frame command 6  = skill level-up: 06 <hero object id u32> <slot u8> <level index u8>.
  Slot 12 (0x0c) is the initial grant; every other record is one hero level, so
  hero level = 1 + number of level-ups seen (cap 15).
* frame command 24 = item purchase: 18 <wEquipID u16 BE> <count u8> <flag u8>.
* the game's own battle code replaying the match (native.track): deaths with their killer, recalls, surf, skill
  casts, and the real hero level at each level-up.
"""
import argparse
import json
import re
import struct
import zipfile
from collections import defaultdict
from pathlib import Path

from aov import paths
from aov.replay.replay_decode import frames, stream_start

TICK = 0.066
INITIAL_SLOT = 0x0C
MAX_LEVEL = 15


EQUIP_TABLE = f"{paths.RESOURCES}/Databin/Client/Battle/EquipInBattle.bytes"
NAME_ENTRY = re.compile(r"([0-9A-F]{16})_## = (.*?)(?=[0-9A-F]{16}_## = |$)", re.S)


def item_names(decoded_zip):
    """wEquipID -> English item name (EquipInBattle name key -> language maps)."""
    from aov.tables.action_rules import table_rows
    archive = zipfile.ZipFile(decoded_zip)
    keys = {}
    for row in table_rows(archive.read(EQUIP_TABLE)):
        match = re.search(rb"([0-9A-F]{16})_##", row)
        if match:
            keys[int.from_bytes(row[:2], "little")] = match.group(1).decode()
    wanted, text = set(keys.values()), {}
    for member in archive.namelist():
        if "/Languages/EN_" in member and member.endswith(".txt"):
            for m in NAME_ENTRY.finditer(archive.read(member).decode("utf8", "replace")):
                if m.group(1) in wanted:
                    text.setdefault(m.group(1), m.group(2).strip())
    return {eid: text[key] for eid, key in keys.items() if key in text}


def decode_extra(replay, offset, roster, names=None):
    """Level-ups and purchases straight from the frame stream."""
    by_actor = {p["actor_id"]: i for i, p in enumerate(roster)}
    levels = defaultdict(int)
    events = []
    for frame in frames(replay, offset, typed=True):
        now = frame["frame"] * TICK
        for cmd in frame["commands"]:
            decoded = cmd.get("decoded") or {}
            idx = by_actor.get(cmd.get("actor_id"))
            if idx is None or "name" in decoded or "id" not in decoded:
                continue
            payload = bytes.fromhex(cmd["data_hex"])
            if decoded["id"] == 6 and len(payload) == 7:
                slot, index = payload[5], payload[6]
                if slot == INITIAL_SLOT:
                    continue
                levels[idx] = min(levels[idx] + 1, MAX_LEVEL)     # the n-th skill point comes with level n
                events.append({"time": round(now, 3), "type": "level_up", "actor": idx,
                               "hero_level": levels[idx], "skill_slot": slot,
                               "skill_level": index + 1})
            elif decoded["id"] == 24 and len(payload) == 5:
                events.append({"time": round(now, 3), "type": "purchase", "actor": idx,
                               "equip_id": (equip := struct.unpack(">H", payload[1:3])[0]),
                               "item": (names or {}).get(equip), "count": payload[3]})
    return events


def decode_sim(motion, casts, roster):
    """Events recorded by game_sim, plus raw skill casts."""
    names = {"death": "death", "respawn": "respawn", "death (inferred)": "death", "recall completed": "recall_complete",
             "recall cancelled": "recall_cancel", "surf": "surf", "surf dismount": "surf_end"}
    out = []
    for i, row in enumerate(motion):
        for e in row["events"]:
            kind = names.get(e["event"])
            if kind:
                out.append({"time": e["time"], "type": kind, "actor": i})
                if e.get("killer") is not None:
                    killer = next(p for p in roster if p["actor_id"] == e["killer"])
                    out[-1]["killer"] = killer.get("hero_name") or killer["heroId"]
            elif e["event"].startswith("skill "):
                _, skill_id, *action = e["event"].split()
                out.append({"time": e["time"], "type": "skill", "actor": i,
                            "skill_id": int(skill_id), "action": " ".join(action)})
    return out


def build(replay, offset, roster, motion, sim, names=None):
    events = decode_extra(replay, offset, roster, names) + decode_sim(motion, sim["casts"], roster)
    events.sort(key=lambda e: (e["time"], e["actor"], e["type"]))
    for e in events:
        if e["type"] == "level_up" and "level" in sim:
            e["hero_level"] = int(sim["level"][min(round(e["time"] / TICK), len(sim["level"]) - 1), e["actor"]])
        p = roster[e["actor"]]
        e["hero"] = p.get("hero_name") or p["heroId"]
        e["camp"] = p["bCamp"]
    return events


def main():
    from aov.scene.build_montage import load_json
    from aov.replay.replay_decode import summarize
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("replay", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--decoded-zip", type=Path, default=paths.DECODED_ZIP)
    ap.add_argument("--catalog", type=Path, default=paths.SKIN_CATALOG)
    ap.set_defaults(simulate=False)
    if paths.SIMULATOR:
        ap.add_argument("--simulate", action="store_true", help="use the Python simulator, not the game's battle code")
    args = ap.parse_args()
    replay = args.replay.read_bytes()
    offset = stream_start(replay)
    summary = summarize(replay, offset, load_json(args.replay.with_suffix(".abch")))
    catalog = load_json(args.catalog)["heroes"]
    roster = sorted(summary["players"], key=lambda p: (p["bCamp"], p["bPosOfCamp"]))
    for p in roster:
        p["hero_name"] = catalog.get(str(p["heroId"]), {}).get("name") or f"Hero {p['heroId']}"
    if args.simulate:
        from aov.sim.game_sim import estimate
        from aov.tables.map_landmarks import inspect
        _, _, motion, sim = estimate(replay, offset, roster, args.decoded_zip, inspect(args.decoded_zip),
                                     summary["frame_count"])
    else:
        from aov.native.track import estimate
        _, _, motion, sim = estimate(args.replay.stem, roster, summary["frame_count"])
    events = build(replay, offset, roster, motion, sim, item_names(args.decoded_zip))
    args.out.write_text(json.dumps({"tick": TICK, "roster": [
        {k: p[k] for k in ("hero_name", "heroId", "bCamp", "bPosOfCamp", "actor_id")} for p in roster],
        "events": events}, indent=1))
    counts = defaultdict(int)
    for e in events:
        counts[e["type"]] += 1
    print(dict(counts))


if __name__ == "__main__":
    main()

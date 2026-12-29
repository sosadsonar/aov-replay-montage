#!/usr/bin/env python3
"""Decode frame and command boundaries in AoV 1.64.1.14 match recordings."""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import struct
import sys


FILE_TAG = struct.pack(">4I", 1075, 5510, 1, 0)
FRAME_TAG = struct.pack(">4I", 1034, 5510, 0, 0)
TYPE2_SIZE = {1: 16, 2: 14, 3: 20}
# IDs and fields from the 1.62.1 CSProtocol dump, cross-checked against
# 1.64.1.14 replay bytes. Retain the raw payload for every record.
FRAME_COMMANDS = {
    2: ("move_direction", ">hB", ("degrees", "sequence")),
    3: ("stop_move", ">b", ("reserved",)),
    10: ("basic_attack", ">bI", ("start_code", "target_object_id")),
    47: ("call_boss", ">II", ("object_id", "serial")),     # the button a teammate's skill offers (ShowCallBossBtnDuration)
    45: ("skill_indicator_direction", ">h", ("degrees",)),
    75: ("skill_indicator_position", ">ii", ("x_raw", "z_raw")),
    78: ("invoke_stop_move", ">b", ("reserved",)),
}
FRAME_COMMAND_NAMES = {44: "charge_skill", 46: "ping_info", 86: "trusteeship_delay"}
PLAYER_STATES = {1: "disconnected", 2: "reconnected", 3: "left"}
FAST_COMMAND_IDS = {2: 2, 3: 3, 4: 10}
SKILL_COMMANDS = {
    1: ("targeted_skill", ">ibiB",
        ("target_object_id", "slot", "skill_id", "advance_select")),
    2: ("directional_skill", ">hbiB",
        ("degrees", "slot", "skill_id", "touch_use")),
    3: ("position_skill", ">iibiB",
        ("x_raw", "y_raw", "slot", "skill_id", "touch_use")),
}


def interpret(tag, subtype, payload):
    if tag == 2 and subtype in SKILL_COMMANDS:
        name, fmt, fields = SKILL_COMMANDS[subtype]
        if len(payload) == struct.calcsize(fmt):
            return {"name": name, "fields": dict(zip(fields, struct.unpack(fmt, payload)))}
    if tag == 3 and len(payload) == 5:
        number, state = struct.unpack(">IB", payload)
        return {"name": "player_state", "fields": {"object_id": number, "state": PLAYER_STATES.get(state, state)}}
    if tag != 1 or not payload:
        return None

    command_id = payload[0]
    if subtype != 1 and FAST_COMMAND_IDS.get(subtype) != command_id:
        return None
    decoded = {"id": command_id}
    if command_id in FRAME_COMMANDS:
        name, fmt, fields = FRAME_COMMANDS[command_id]
        if len(payload) == 1 + struct.calcsize(fmt):
            decoded.update(name=name, fields=dict(zip(fields, struct.unpack_from(fmt, payload, 1))))
    elif command_id in FRAME_COMMAND_NAMES:
        decoded["name"] = FRAME_COMMAND_NAMES[command_id]
    return decoded


def stream_start(data):
    if not data.startswith(FILE_TAG):
        raise ValueError("unrecognized .abc recording header")
    first_frame = FRAME_TAG + struct.pack(">I", 1)
    offset = data.find(first_frame, len(FILE_TAG))
    if offset < 45:
        raise ValueError("could not locate the initial replay frame")
    return offset


def commands(data, start, end, count, *, typed=False):
    offset = start
    for _ in range(count):
        if offset + 6 > end:
            raise ValueError(f"truncated command at byte {offset}")
        tag, actor_id, subtype = struct.unpack_from(">BIB", data, offset)
        if tag == 1:
            if offset + 8 > end:
                raise ValueError(f"truncated command length at byte {offset}")
            payload_start = offset + 8
            next_offset = payload_start + struct.unpack_from(">H", data, offset + 6)[0]
        elif tag == 2 and subtype in TYPE2_SIZE:
            payload_start = offset + 6
            next_offset = offset + TYPE2_SIZE[subtype]
        elif tag == 3 and offset + 6 <= end:             # a player lost the connection, came back or left
            actor_id, subtype = None, None
            payload_start, next_offset = offset + 1, offset + 6
        elif tag == 5:                                   # kind, player: the computer plays for them, or no longer does
            actor_id, subtype = None, None
            payload_start = offset + 1
            next_offset = offset + 6
        elif tag == 9 and offset + 10 <= end:            # kind and two object numbers; what for is not known
            actor_id, subtype = None, None
            payload_start, next_offset = offset + 1, offset + 10
        else:
            raise ValueError(f"unsupported command {tag}/{subtype} at byte {offset}")
        if next_offset > end:
            raise ValueError(f"command extends past its frame at byte {offset}")
        payload = data[payload_start:next_offset]
        record = {"tag": tag, "subtype": subtype, "actor_id": actor_id,
                  "data_hex": payload.hex()}
        if typed and (decoded := interpret(tag, subtype, payload)) is not None:
            record["decoded"] = decoded
        yield record
        offset = next_offset
    if offset != end:
        raise ValueError(f"command count does not account for the frame tail at byte {offset}")


def frames(data, offset, *, typed=False):
    expected_frame = 1
    while offset < len(data):
        if offset + 23 > len(data) or not data.startswith(FRAME_TAG, offset):
            raise ValueError(f"invalid or truncated frame header at byte {offset}")
        frame, length, count = struct.unpack_from(">IHB", data, offset + 16)
        end = offset + 22 + length
        if frame != expected_frame or length == 0 or end > len(data):
            raise ValueError(f"invalid sequence number or frame size at byte {offset}")
        yield {"frame": frame, "offset": offset,
               "commands": list(commands(data, offset + 23, end, count, typed=typed))}
        expected_frame += 1
        offset = end


def match_roster(preamble, header, actor_ids):
    players = []
    for item in header.get("playerInfo", []):
        name = item.get("name")
        if not isinstance(name, str) or not name:
            continue
        encoded = name.encode("utf-8") + b"\0"
        marker = struct.pack(">I", len(encoded)) + encoded
        candidates = {}
        pos = preamble.find(marker, 8)
        while pos >= 0:
            actor = struct.unpack_from(">I", preamble, pos - 8)[0]
            if actor in actor_ids:
                candidates.setdefault(actor, pos - 8)
            pos = preamble.find(marker, pos + len(marker))
        player = {k: item[k] for k in ("heroId", "skinId", "bCamp", "bPosOfCamp") if k in item}
        if len(candidates) == 1:
            (player["actor_id"], player["at"]), = candidates.items()     # at: where the record of this player begins in the message
        players.append(player)
    counts = Counter(p["actor_id"] for p in players if "actor_id" in p)
    for player in players:
        if "actor_id" in player and counts[player["actor_id"]] > 1:
            del player["actor_id"], player["at"]
    return players


def summarize(data, start, header):
    counts = Counter()
    actor_ids = set()
    frame_count = 0
    for frame in frames(data, start):
        frame_count = frame["frame"]
        for command in frame["commands"]:
            tag, subtype = command["tag"], command["subtype"]
            counts[f"{tag}/{subtype}" if subtype is not None else str(tag)] += 1
            if tag == 1 and subtype == 2:
                actor_ids.add(command["actor_id"])
    map_id = struct.unpack_from(">I", data, 41)[0]
    start_stamp = struct.unpack_from(">I", data, 20)[0]
    return {
        "schema": "aov-abc-1.64.1.14",
        "bytes": len(data),
        "preamble_bytes": start,
        "frame_count": frame_count,
        "command_count": sum(counts.values()),
        "command_counts": dict(sorted(counts.items())),
        "map_id": map_id,
        "map_id_matches_sidecar": map_id == header["mapid"] if "mapid" in header else None,
        "start_timestamp_matches_sidecar": (
            start_stamp == header["gameStartTime"] if "gameStartTime" in header else None
        ),
        "reported_duration": header.get("gameDuration"),
        "players": match_roster(data[:start], header, actor_ids),
    }


def load_video_alignment(path, replay_data):
    report = json.loads(path.read_bytes())
    if not isinstance(report, dict) or report.get("replay_sha256") != hashlib.sha256(replay_data).hexdigest():
        raise ValueError("video alignment does not match this replay")
    period = report.get("frame_period_ms")
    start = report.get("video_zero_frame_clock_ms")
    if (type(period) not in (float, int) or not math.isfinite(period) or period <= 0
            or type(start) not in (float, int) or not math.isfinite(start)):
        raise ValueError("video alignment needs a positive frame period and finite time at video start")
    return {"frame_period_ms": period, "video_zero_frame_clock_ms": start}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path)
    parser.add_argument("--sidecar", type=Path, help="override the matching .abch file path")
    parser.add_argument("--jsonl", action="store_true", help="emit a summary line and one line per frame")
    parser.add_argument("--video-alignment", type=Path, help="verified video calibration JSON for this replay")
    args = parser.parse_args()
    try:
        data = args.record.read_bytes()
        sidecar = args.sidecar or args.record.with_suffix(".abch")
        header = json.loads(sidecar.read_bytes()) if args.sidecar or sidecar.is_file() else {}
        if not isinstance(header, dict):
            raise ValueError("sidecar must be a JSON object")
        start = stream_start(data)
        summary = summarize(data, start, header)
        alignment = load_video_alignment(args.video_alignment, data) if args.video_alignment else None
        if alignment:
            summary["video_alignment"] = alignment
    except (OSError, ValueError, struct.error) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")
    print(json.dumps(summary, indent=None if args.jsonl else 2))
    if args.jsonl:
        for frame in frames(data, start, typed=True):
            if alignment:
                frame["video_time_ms"] = (frame["frame"] * alignment["frame_period_ms"]
                                          - alignment["video_zero_frame_clock_ms"])
            print(json.dumps(frame, separators=(",", ":")))


if __name__ == "__main__":
    main()

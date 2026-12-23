#!/usr/bin/env python3
"""Index Wwise SoundBanks (v135): event name -> WEM media ids.

Events are keyed by FNV-1 (32-bit) of the lower-cased name. HIRC chain:
Event(4) -> Action(3, Play 0x0403, idExt) -> Sound(2, sourceID) or a container
(RanSeq 5 / Switch 6 / Actor-Mixer 7 / Music...) whose child list is found by
scanning the body for `u32 n` followed by n known object ids (NodeBaseParams is
variable length, and this avoids re-implementing it).

    wwise_index.py banks_dir [more dirs] --events names.txt   -> JSON on stdout
"""
import json, struct, sys
from pathlib import Path


def fnv1(name):
    h = 2166136261
    for c in name.lower().encode():
        h = ((h * 16777619) & 0xFFFFFFFF) ^ c
    return h


def hirc(data, media=None):
    """Return {id: (type, body)} for one bank (empty if no HIRC). `media`, if a
    dict, receives {media id: (offset, size)} for WEMs embedded in DIDX/DATA."""
    objs, at, didx, data_at = {}, 0, b"", 0
    if data[:4] != b"BKHD":
        return objs
    while at + 8 <= len(data):
        tag, size = data[at:at + 4], struct.unpack_from("<I", data, at + 4)[0]
        if tag == b"DIDX":
            didx = data[at + 8: at + 8 + size]
        elif tag == b"DATA":
            data_at = at + 8
        if tag == b"HIRC":
            body = data[at + 8: at + 8 + size]
            n, p = struct.unpack_from("<I", body)[0], 4
            for _ in range(n):
                t, ln = body[p], struct.unpack_from("<I", body, p + 1)[0]
                oid = struct.unpack_from("<I", body, p + 5)[0]
                objs[oid] = (t, body[p + 9: p + 5 + ln])
                p += 5 + ln
        at += 8 + size
    if media is not None:
        for i in range(0, len(didx) - 11, 12):
            mid, off, length = struct.unpack_from("<III", didx, i)
            media[mid] = (data_at + off, length)
    return objs


VOLUME, PITCH, DELAY = 0x00, 0x02, 0x3B                # property numbers


def _varint(body, at):
    value = body[at] & 0x7F
    while body[at] & 0x80:
        at += 1
        value = value << 7 | body[at] & 0x7F
    return value, at + 1


def read_props(body, at):
    """({property: (float value, the same bits as a number)}, offset after both property lists)."""
    count = body[at]
    ids = body[at + 1:at + 1 + count]
    at += 1 + count
    props = {k: (struct.unpack_from("<f", body, at + 4 * i)[0], struct.unpack_from("<I", body, at + 4 * i)[0])
             for i, k in enumerate(ids)}
    at += 4 * count
    return props, at + 1 + 9 * body[at]                  # then the random ranges: number, low, high


def read_node(kind, body):
    """The settings every playable object starts with (bank version 135)."""
    if kind not in (2, 5, 6, 7, 9):
        raise KeyError(kind)
    at = 14 if kind == 2 else 0
    if kind == 2 and body[0] & 0x0F == 2:                # a source made by a plug-in carries its size
        at += 4
    effects = body[at + 1]
    at += 2 + (1 + 7 * effects if effects else 0) + 1    # effects, then the attachment flag
    _bus, parent = struct.unpack_from("<II", body, at)
    props, at = read_props(body, at + 9)
    place = body[at]
    at += 1
    if place & 1 and place & 2:                          # own positioning, in space
        at += 1
        if place >> 5 & 3:
            points, = struct.unpack_from("<I", body, at + 5)
            at += 9 + 16 * points
            lists, = struct.unpack_from("<I", body, at)
            at += 4 + 20 * lists
    at += 1 + (16 if body[at] & 8 else 0) + 4            # auxiliary sends, reflections bus
    at += 6
    count, at = _varint(body, at)
    for _ in range(count):
        _, at = _varint(body, at)
        at += 2
    count, at = _varint(body, at)
    for _ in range(count):
        states, at = _varint(body, at + 5)
        at += 8 * states
    count, = struct.unpack_from("<H", body, at)
    at += 2
    for _ in range(count):
        _, at = _varint(body, at + 6)
        points, = struct.unpack_from("<H", body, at + 5)
        at += 7 + 12 * points
    return {"parent": parent, "props": {k: v[0] for k, v in props.items()}, "raw": {k: v[1] for k, v in props.items()}, "end": at}


def volume_curve(body):
    at = 1 + (20 if body[0] else 0)                      # cone
    used = struct.unpack_from("<7b", body, at)
    count, at = body[at + 7], at + 8
    for k in range(count):
        scaling, points = struct.unpack_from("<BH", body, at)
        rows = [struct.unpack_from("<ffI", body, at + 3 + 12 * i) for i in range(points)]
        at += 3 + 12 * points
        if k == used[0]:
            return [(x, max(0.0, 1 + y) if scaling == 2 else y) for x, y, _ in rows]
    return None


class Index:
    def __init__(self):
        self.objs, self.bank_of, self.embedded, self._nodes = {}, {}, {}, {}

    def add_bank(self, path):
        media = {}
        for oid, v in hirc(Path(path).read_bytes(), media).items():
            self.objs.setdefault(oid, v); self.bank_of.setdefault(oid, Path(path).name)
        for mid, (off, size) in media.items():
            self.embedded.setdefault(mid, (str(path), off, size))

    def wem_bytes(self, media_id):
        """WEM payload if it is embedded in a loaded bank, else None."""
        if media_id not in self.embedded:
            return None
        path, off, size = self.embedded[media_id]
        with open(path, "rb") as f:
            f.seek(off)
            return f.read(size)

    def node(self, oid):
        """Play settings of a sound or container: parent, props, own data after the common part (None if unreadable)."""
        if oid not in self._nodes:
            try:
                self._nodes[oid] = read_node(*self.objs[oid])
            except (KeyError, struct.error, IndexError):
                self._nodes[oid] = None
        return self._nodes[oid]

    def setting(self, oid, prop):
        """A property summed over a node and everything above it (volume dB, pitch cents)."""
        total, seen = 0.0, set()
        while oid and oid not in seen:
            seen.add(oid)
            node = self.node(oid)
            if node is None:
                break
            total += node["props"].get(prop, 0.0)
            oid = node["parent"]
        return total

    def attenuation(self, oid):
        """[(distance, gain)] of the nearest attenuation up the tree, or None for sounds heard alike everywhere."""
        seen = set()
        while oid and oid not in seen:
            seen.add(oid)
            node = self.node(oid)
            if node is None:
                return None
            for raw in node["raw"].values():
                if raw in self.objs and self.objs[raw][0] == 14:
                    return volume_curve(self.objs[raw][1])
            oid = node["parent"]
        return None

    def play(self, oid, pick, delay=0.0, seen=()):
        """[(delay s, sound id, media id)] of one playing of a node; pick(node id, count, weights) -> child number."""
        if oid not in self.objs or oid in seen:
            return []
        kind, body = self.objs[oid]
        node = self.node(oid)
        delay += node["props"].get(DELAY, 0.0) if node else 0.0
        seen = (*seen, oid)
        if kind == 2:
            return [(delay, oid, struct.unpack_from("<I", body, 5)[0])]
        if kind not in (5, 6, 7, 9) or node is None:
            return []
        rest = body[node["end"]:]
        if kind == 5:
            order, = struct.unpack_from("<B", rest, 22)          # 0 random or shuffle, 1 in sequence
            count, = struct.unpack_from("<I", rest, 24)
            at = 28 + 4 * count
            rows, = struct.unpack_from("<H", rest, at)
            rows = [struct.unpack_from("<Ii", rest, at + 2 + 8 * k) for k in range(rows)]
            if not rows:
                return []
            return self.play(rows[pick(oid, len(rows), None if order else [max(w, 0) for _, w in rows])][0], pick, delay, seen)
        if kind == 6:
            default, = struct.unpack_from("<I", rest, 5)
            count, = struct.unpack_from("<I", rest, 10)
            at = 14 + 4 * count
            groups, = struct.unpack_from("<I", rest, at)
            at += 4
            found = {}
            for _ in range(groups):
                switch, n = struct.unpack_from("<II", rest, at)
                found[switch] = struct.unpack_from(f"<{n}I", rest, at + 8)
                at += 8 + 4 * n
            chosen = found.get(default) or next((v for v in found.values() if v), ())
            return [row for child in chosen for row in self.play(child, pick, delay, seen)]
        count, = struct.unpack_from("<I", rest)
        return [row for child in struct.unpack_from(f"<{count}I", rest, 4) for row in self.play(child, pick, delay, seen)]

    def start(self, event, pick):
        """What an event id starts: [(delay s, sound id, media id)], or None when no bank has it."""
        if self.objs.get(event, (0,))[0] != 4:
            return None
        out = []
        for action in self.actions(event):
            kind, target = struct.unpack_from("<HI", self.objs[action][1])
            if kind == 0x0403:
                props, _ = read_props(self.objs[action][1], 7)
                out += self.play(target, pick, props.get(DELAY, (0.0, 0))[0])
        return out

    def actions(self, event):
        body = self.objs[event][1]
        n, p = body[0], 1
        if n & 0x80:
            n, p = ((n & 0x7F) << 7) | body[1], 2
        return [a for a in struct.unpack_from(f"<{n}I", body, p) if self.objs.get(a, (0,))[0] == 3]

    def children(self, body):
        ids = self.objs
        for i in range(0, len(body) - 8, 1):
            n = struct.unpack_from("<I", body, i)[0]
            if 1 <= n <= 128 and i + 4 + 4 * n <= len(body):
                kids = struct.unpack_from("<%dI" % n, body, i + 4)
                if all(k in ids for k in kids):
                    return list(kids)
        return []

    def media(self, oid, seen=None):
        seen = seen if seen is not None else set()
        if oid in seen or oid not in self.objs:
            return []
        seen.add(oid)
        t, body = self.objs[oid]
        if t == 2:                                   # Sound SFX/Voice
            return [struct.unpack_from("<I", body, 5)[0]] if len(body) >= 9 else []
        if t in (5, 6, 7, 9, 10, 11, 12, 13, 14):
            return [m for k in self.children(body) for m in self.media(k, seen)]
        return []

    def event(self, name):
        oid = fnv1(name)
        if oid not in self.objs or self.objs[oid][0] != 4:
            return None
        body = self.objs[oid][1]
        n, p = body[0], 1
        if n & 0x80:                                 # varint count
            n, p = ((n & 0x7F) << 8) | body[1], 2
        out = []
        for a in struct.unpack_from("<%dI" % n, body, p):
            if a in self.objs and self.objs[a][0] == 3:
                atype, target = struct.unpack_from("<HI", self.objs[a][1], 0)
                if atype == 0x0403:                  # Play
                    out += self.media(target)
        return {"bank": self.bank_of[oid], "media": out}


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    names = Path(sys.argv[sys.argv.index("--events") + 1]).read_text().split() if "--events" in sys.argv else []
    names = [n for n in names if n not in args]
    idx = Index()
    for d in args:
        for f in sorted(Path(d).rglob("*.bnk")):
            idx.add_bank(f)
    print(json.dumps({n: idx.event(n) for n in names}, indent=1))


if __name__ == "__main__":
    main()

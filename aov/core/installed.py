"""The game's files without root: out of the app that is installed on the phone, and its hot patch from the game's own server.

On the phone the library of the game's code and the folder Resources are closed to adb. The app they came from is not (pm path, adb pull): two of its parts
hold a 7z archive under another name, packed with Oodle (ooz.py):

    lib/arm64-v8a/libResources.so      libil2cpp.so and global-metadata.dat
    assets/game_resources.png          Resources, as they were when this version came out

Since then the game may have fetched a hot patch. Resources/<version>/filelist.json is open and says where: an .ifs of 150 MB, an MPQ archive with other
letters in front, that holds all of Resources. Its index lies open on the phone too (.ifs.res) with place and MD5 of each file, so only the files that
changed are fetched, by their place. Everything is compared with that MD5 before it is written. Nothing is sent but the request for those bytes.
"""
import hashlib
import io
import json
import lzma
from pathlib import Path
import shlex
import ssl
import struct
import urllib.request
import zipfile
import zlib

from aov import paths
from aov.core import device, ooz

PACKAGE = "com.garena.game.kgvn"
CODE, DATA = "lib/arm64-v8a/libResources.so", "assets/game_resources.png"
LIBRARY, METADATA = "arm64-v8a/libil2cpp.so", "Managed/Metadata/global-metadata.dat"


# --- the archives in the app: 7z
def _number(b):
    first, mask, value = b.read(1)[0], 0x80, 0
    for k in range(8):
        if not first & mask:
            return value | (first & (mask - 1)) << (8 * k)
        value |= b.read(1)[0] << (8 * k)
        mask >>= 1
    return value


def _bits(b, count):
    data = b.read((count + 7) // 8)
    return [bool(data[k // 8] >> (7 - k % 8) & 1) for k in range(count)]


def _sums(b, count):
    known = [True] * count if b.read(1)[0] else _bits(b, count)
    return [struct.unpack("<I", b.read(4))[0] if k else None for k in known]


def _streams(b):
    """(where the packed bytes start, their length, method, its settings, unpacked size, sizes of the files, their CRC) of an archive that is one stream."""
    start = packed = method = settings = whole = None
    sizes, sums = None, []
    while (kind := b.read(1)[0]) != 0:
        if kind == 6:
            start, count = _number(b), _number(b)
            while (part := b.read(1)[0]) != 0:
                if part == 9:
                    packed = sum(_number(b) for _ in range(count))
                elif part == 10:
                    _sums(b, count)
        elif kind == 7:
            if b.read(1) != b"\x0b" or _number(b) != 1 or b.read(1) != b"\0" or _number(b) != 1:
                raise ValueError("the archive in the app is built differently")
            flags = b.read(1)[0]
            method = b.read(flags & 15).hex()
            settings = b.read(_number(b)) if flags & 32 else b""
            if flags & 16 or b.read(1) != b"\x0c":
                raise ValueError("the archive in the app is built differently")
            whole = _number(b)
            while (part := b.read(1)[0]) != 0:
                if part == 10:
                    sums = _sums(b, 1)
        elif kind == 8:
            count = 1
            while (part := b.read(1)[0]) != 0:
                if part == 13:
                    count = _number(b)
                elif part == 9:
                    sizes = [_number(b) for _ in range(count - 1)]
                    sizes.append(whole - sum(sizes))
                elif part == 10:
                    sums = _sums(b, count)
        else:
            raise ValueError(f"the archive in the app has an unknown part {kind}")
    return start, packed, method, settings, whole, [whole] if sizes is None else sizes, sums


class Archive:
    """The files of a 7z archive whose one stream is packed with Oodle in blocks: <unpacked size, 0, packed size> and the bytes."""

    def __init__(self, data):
        if data[:6] != b"7z\xbc\xaf\x27\x1c":
            raise ValueError("no archive where the app had one")
        self.data = data
        at, size, _ = struct.unpack("<QQI", data[12:32])
        head = data[32 + at:32 + at + size]
        while head[0] == 0x17:                           # the list is packed itself
            start, packed, method, how, whole, *_ = _streams(io.BytesIO(head[1:]))
            if method != "030101":
                raise ValueError(f"the list of the archive is packed with method {method}")
            lc, rest = how[0] % 9, how[0] // 9
            rules = [{"id": lzma.FILTER_LZMA1, "lc": lc, "lp": rest % 5, "pb": rest // 5, "dict_size": struct.unpack("<I", how[1:5])[0]}]
            head = lzma.LZMADecompressor(lzma.FORMAT_RAW, filters=rules).decompress(data[32 + start:32 + start + packed], whole)
        b = io.BytesIO(head)
        if b.read(2) != b"\x01\x04":
            raise ValueError("the archive in the app is built differently")
        start, packed, method, _, whole, sizes, sums = _streams(b)
        if method != "22":
            raise ValueError(f"the archive in the app is packed with method {method}, not with Oodle")
        if b.read(1) != b"\x05":
            raise ValueError("the archive in the app names no files")
        count, names, empty = _number(b), [], []
        while (kind := b.read(1)[0]) != 0:
            part = b.read(_number(b))
            if kind == 0x11:
                names = part[1:].decode("utf-16-le").split("\0")[:count]
            elif kind == 0x0e:
                empty = _bits(io.BytesIO(part), count)
        names = [n for n, none in zip(names, empty or [False] * count) if not none]
        if len(names) != len(sizes):
            raise ValueError("the archive in the app is built differently")
        self.files, at = {}, 0
        for name, size, crc in zip(names, sizes, sums or [None] * len(sizes)):
            self.files[name] = at, size, crc
            at += size
        self.blocks, at, out = [], 32 + start, 0
        while at < 32 + start + packed:
            size, _, small = struct.unpack_from("<III", data, at)
            self.blocks.append((out, size, at + 12, small))
            at, out = at + 12 + small, out + size
        if out != whole:
            raise ValueError("the blocks of the archive do not add up")

    def read(self, names):
        """(name, its bytes) of each, in the order they lie; blocks without any of them are not unpacked."""
        block, held = -1, b""
        for name in sorted(names, key=lambda n: self.files[n][0]):
            at, size, crc = self.files[name]
            out = bytearray()
            for number, (start, whole, place, packed) in enumerate(self.blocks):
                if start + whole <= at or start >= at + size:
                    continue
                if number != block:
                    block, held = number, ooz.unpack(self.data[place:place + packed], whole)
                out += held[max(0, at - start):at + size - start]
            if len(out) != size or crc is not None and zlib.crc32(out) != crc:
                raise ValueError(f"{name} did not unpack as it was packed")
            yield name, bytes(out)


def archive(member, work):
    """The archive in the installed app. The part of the app that holds it is copied into the folder work and deleted again."""
    said = device.shell(f"pm path {PACKAGE}").decode()
    parts = [line.removeprefix("package:").strip() for line in said.splitlines() if line.startswith("package:")]
    if not parts:
        raise OSError("the game is not installed on this phone")
    likely = "arm64" if member == CODE else "assetpack"
    for part in sorted(parts, key=lambda p: (likely not in p.rpartition("/")[2], p)):       # an app that came as one file has only base.apk
        copy = Path(work) / part.rpartition("/")[2]
        try:
            device.copy(part, copy)
            with zipfile.ZipFile(copy) as pack:
                if member in pack.namelist():
                    return Archive(pack.read(member))
        finally:
            copy.unlink(missing_ok=True)
    raise OSError(f"the game on this phone has no {member}" + (": it needs a phone with a 64-bit processor (arm64)" if member == CODE else ""))


def code(work):
    """Library and metadata of the installed game, written into the folder work; returns their MD5."""
    held, sums = archive(CODE, work), []
    for inside, file in ((LIBRARY, "libil2cpp.so"), (METADATA, "global-metadata.dat")):
        (_, data), = held.read([inside])
        (Path(work) / file).write_bytes(data)
        sums.append(hashlib.md5(data).hexdigest())
    return sums


# --- the hot patch: MPQ, with "nifs" in front
SECTOR = 0x4000
PACKED, LOCKED, BY_PLACE, ONE_PIECE = 0x200, 0x10000, 0x20000, 0x1000000
M = 0xffffffff


def _scrambler():
    table, seed = [0] * 0x500, 0x100001
    for low in range(256):
        for at in range(low, 0x500, 256):
            seed = (seed * 125 + 3) % 0x2AAAAB
            high = (seed & 0xffff) << 16
            seed = (seed * 125 + 3) % 0x2AAAAB
            table[at] = high | seed & 0xffff
    return table


TABLE = _scrambler()


def key(word):
    a, b = 0x7FED7FED, 0xEEEEEEEE
    for c in word.upper().encode():
        a = TABLE[0x300 + c] ^ (a + b) & M
        b = (c + a + b * 33 + 3) & M
    return a


def unlock(data, k, back=False):
    """Undoes the archive's scrambling; back does it."""
    words, seed = list(struct.unpack_from(f"<{len(data) // 4}I", data)), 0xEEEEEEEE
    for i, word in enumerate(words):
        seed = seed + TABLE[0x400 + (k & 0xff)] & M
        words[i] = word ^ (k + seed) & M
        k = ((~k << 21) + 0x11111111 | k >> 11) & M
        seed = ((word if back else words[i]) + seed * 33 + 3) & M
    return struct.pack(f"<{len(words)}I", *words) + data[len(words) * 4:]


def name_hash(name):
    """Jenkins' hashlittle2 of a path, as the index keeps it (the lower 56 bits)."""
    turn = lambda x, k: (x << k | x >> 32 - k) & M
    data = name.lower().replace("/", "\\").encode()
    a = b = c = 0xdeadbeef + len(data) + 2 & M
    c = c + 1 & M
    while len(data) > 12:
        x, y, z = struct.unpack_from("<III", data)
        a, b, c, data = a + x & M, b + y & M, c + z & M, data[12:]
        a = (a - c & M) ^ turn(c, 4); c = c + b & M
        b = (b - a & M) ^ turn(a, 6); a = a + c & M
        c = (c - b & M) ^ turn(b, 8); b = b + a & M
        a = (a - c & M) ^ turn(c, 16); c = c + b & M
        b = (b - a & M) ^ turn(a, 19); a = a + c & M
        c = (c - b & M) ^ turn(b, 4); b = b + a & M
    if data:
        x, y, z = struct.unpack("<III", data.ljust(12, b"\0"))
        a, b, c = a + x & M, b + y & M, c + z & M
        c = (c ^ b) - turn(b, 14) & M
        a = (a ^ c) - turn(c, 11) & M
        b = (b ^ a) - turn(a, 25) & M
        c = (c ^ b) - turn(b, 16) & M
        a = (a ^ c) - turn(c, 4) & M
        b = (b ^ a) - turn(a, 14) & M
        c = (c ^ b) - turn(b, 24) & M
    return (b << 32 | c) & (1 << 56) - 1


def read_index(data):
    """{name hash: (place, size, packed size, flags, MD5)} out of an .ifs.res; what is empty is left out."""
    at = data.find(b"BET\x1a")
    if at < 0 or b"nifs" not in data[:at]:
        raise ValueError("the index of the hot patch is written differently")
    size, = struct.unpack_from("<I", data, at + 8)
    if hashlib.md5(data[at:at + 12 + size]).digest() not in data[:at]:
        raise ValueError("the index of the hot patch is damaged")
    body = unlock(data[at + 12:at + 12 + size], key("(block table)"))
    head = struct.unpack_from("<21I", body)
    count, wide, starts, widths, long = head[1], head[2], head[3:7] + head[8:9], head[9:14], head[17]
    if widths[4] != 128 or long != 56:
        raise ValueError("the index of the hot patch is written differently")
    end, out = 84 + (count * wide + 7) // 8, {}
    rows, hashes = body[84:end], body[end:]

    def bits(source, at, many):
        return int.from_bytes(source[at >> 3:at + many + 7 >> 3], "little") >> (at & 7) & (1 << many) - 1
    for n in range(count):
        place, whole, packed, flags, md5 = (bits(rows, n * wide + s, w) for s, w in zip(starts, widths))
        if packed:
            out[bits(hashes, n * long, long)] = place, whole, packed, flags, md5.to_bytes(16, "little").hex()
    return out


def unpack(data, entry, name=""):
    """A file of the hot patch from the bytes at its place."""
    place, size, packed, flags, md5 = entry
    lock = None
    if flags & LOCKED:
        lock = key(name.replace("\\", "/").rpartition("/")[2])
        if flags & BY_PLACE:
            lock = (lock + place & M) ^ size
    if flags & ONE_PIECE:
        parts = [(0, packed, size)]
    elif flags & PACKED:
        count = (size + SECTOR - 1) // SECTOR
        table = data[:4 * (count + 1)]
        ends = struct.unpack(f"<{count + 1}I", table if lock is None else unlock(table, lock - 1 & M))
        parts = [(ends[k], ends[k + 1], min(SECTOR, size - k * SECTOR)) for k in range(count)]
    else:
        parts = [(k, min(k + SECTOR, size), min(SECTOR, size - k)) for k in range(0, size, SECTOR)]
    out = bytearray()
    for number, (a, b, whole) in enumerate(parts):
        part = data[a:b] if lock is None else unlock(data[a:b], lock + number & M)
        if len(part) != whole:
            if part[:1] != b"\x02":
                raise ValueError(f"{name}: a way of packing that is not known here ({part[:1].hex()})")
            part = zlib.decompress(part[1:])
        out += part
    if hashlib.md5(out).hexdigest() != md5:
        raise ValueError(f"{name}: not the file its index speaks of")
    return bytes(out)


def ask(address, first, count):
    """count bytes of a file on the game's server."""
    import certifi
    asked = urllib.request.Request(address, headers={"Range": f"bytes={first}-{first + count - 1}"})
    with urllib.request.urlopen(asked, timeout=60, context=ssl.create_default_context(cafile=certifi.where())) as page:
        if page.status != 206:
            raise OSError(f"the game's server does not give parts of a file (answer {page.status})")
        data = page.read(count + 1)
    if len(data) != count:
        raise OSError(f"the game's server sent {len(data)} of {count} bytes")
    return data


def from_server(address, entries, say=print):
    """(name, bytes) of {name: entry}; what lies close together is asked for at once."""
    from concurrent.futures import ThreadPoolExecutor
    rows, groups = sorted(entries.items(), key=lambda r: r[1][0]), []
    for row in rows:
        place, packed = row[1][0], row[1][2]
        if groups and place - groups[-1][1] < 1 << 16 and place + packed - groups[-1][0] < 1 << 23:
            groups[-1][1] = max(groups[-1][1], place + packed)
            groups[-1][2].append(row)
        else:
            groups.append([place, place + packed, [row]])
    with ThreadPoolExecutor(8) as several:
        for (first, _, inside), data in zip(groups, several.map(lambda g: ask(address, g[0], g[1] - g[0]), groups)):
            for name, entry in inside:
                yield name, unpack(data[entry[0] - first:entry[0] - first + entry[2]], entry, name)
    say(f"  {len(rows)} files of the hot patch from the game's server, {sum(g[1] - g[0] for g in groups) / 1e6:.1f} MB")


def patch(folder):
    """(address of the .ifs or None, its index or None, index of what the app brought or None) for Resources/<version>."""
    there = f"{paths.GAME_FILES}/{folder}"
    files = set(device.shell(f"ls {shlex.quote(there)}").decode().splitlines())
    read = lambda name: device.shell(f"cat {shlex.quote(f'{there}/{name}')}")
    first = read_index(read("filelistcheck.res")) if "filelistcheck.res" in files else None
    if "filelist.json" in files:
        for row in reversed(json.loads(read("filelist.json").decode("utf-8-sig")).get("filelist") or []):
            if f"{row['filename']}.res" in files:
                if not row["url"].startswith("https://"):
                    raise ValueError("the address of the hot patch is not https")
                return row["url"], read_index(read(f"{row['filename']}.res")), first
    return None, first, first


def md5(file):
    return hashlib.md5(file.read_bytes()).hexdigest() if file.is_file() else None


def resources(folder, place, held, work, say=print):
    """Brings Resources/<version> up to what the phone plays with; returns the names of the files that were written.

    place(name) is where a file belongs, None for one that is not wanted. held: names that are here already, asked first, so that a second run needs neither
    the app nor the server. A name the index has and nobody can tell is counted and said."""
    address, index, first = patch(folder)
    names, pack = {name_hash(n): n for n in ("(listfile)", *held)}, None

    def learn(more):
        names.update((name_hash(n), n) for n in more if n)
    if index and address and any(h not in names for h in index):
        entry = index.get(name_hash("(listfile)"))
        if entry:
            learn(unpack(ask(address, entry[0], entry[2]), entry, "(listfile)").decode("utf-8-sig").replace("\\", "/").split("\r\n"))
    if index is None or any(h not in names for h in index):
        pack = archive(DATA, work)
        learn(pack.files)
    if index is None:                                    # never patched, and no index: what the app brought is all there is
        wanted = {n: None for n in pack.files if place(n)}
    else:
        nameless = sum(h not in names for h in index)
        if nameless:
            say(f"  {nameless} files of the game have no known name and were left out")
        wanted = {names[h]: e for h, e in index.items() if h in names and not names[h].startswith("(") and place(names[h])}
        wanted = {n: e for n, e in wanted.items() if md5(place(n)) != e[4]}
    written = []

    def keep(name, data):
        file = place(name)
        file.parent.mkdir(parents=True, exist_ok=True)
        half = file.with_name(file.name + ".part")
        half.write_bytes(data)
        half.replace(file)
        written.append(name)
    old = {e[4] for e in first.values()} if first else None
    if wanted and (pack or old is None or any(e[4] in old for e in wanted.values())):
        pack = pack or archive(DATA, work)
        for name, data in pack.read([n for n in wanted if n in pack.files]):
            if wanted[name] is None or hashlib.md5(data).hexdigest() == wanted[name][4]:
                if wanted[name] is not None or md5(place(name)) != hashlib.md5(data).hexdigest():
                    keep(name, data)
    rest = {n: e for n, e in wanted.items() if e is not None and n not in set(written)}
    if rest:
        if not address:
            raise ValueError(f"{len(rest)} files are neither in the app nor in a hot patch, {next(iter(rest))} for one")
        for name, data in from_server(address, rest, say):
            keep(name, data)
    return written

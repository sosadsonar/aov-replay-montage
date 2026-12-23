"""Wwise .wem sounds to samples: Vorbis is re-wrapped as Ogg here, FFmpeg decodes.

Wwise keeps Vorbis packets without the Ogg container and with the codebooks replaced by numbers into a fixed table (the
aoTuV 6.03 set, packed_codebooks_aoTuV_603.bin of ww2ogg). The headers are written out again bit by bit; each audio
packet gets back the type bit and the window bits that Wwise drops.
"""
import struct
import subprocess
from functools import lru_cache

import numpy as np

from aov.paths import LAB

CODEBOOKS = LAB / "tools" / "ww2ogg" / "packed_codebooks_aoTuV_603.bin"
RATE = 48000


class Bits:
    """Vorbis bit order: least significant first."""

    def __init__(self, data):
        self.value, self.at, self.size = int.from_bytes(data, "little"), 0, len(data) * 8

    def read(self, count):
        if self.at + count > self.size:
            raise ValueError("read past the end of a Vorbis packet")
        out = self.value >> self.at & (1 << count) - 1
        self.at += count
        return out


class Writer:
    def __init__(self):
        self.value = self.at = 0

    def write(self, value, count):
        self.value |= (value & (1 << count) - 1) << self.at
        self.at += count

    def copy(self, bits, count):
        value = bits.read(count)
        self.write(value, count)
        return value

    def bytes(self):
        return self.value.to_bytes((self.at + 7) // 8, "little")


@lru_cache(1)
def codebooks():
    data = CODEBOOKS.read_bytes()
    table, = struct.unpack_from("<I", data, len(data) - 4)
    starts = struct.unpack_from(f"<{(len(data) - table) // 4}I", data, table)
    return [data[a:b] for a, b in zip(starts, starts[1:])]


def _lookup_values(entries, dimensions):
    """How many values a lattice codebook lists: the largest n with n ** dimensions <= entries."""
    count = int(entries ** (1 / dimensions))
    while (count + 1) ** dimensions <= entries:
        count += 1
    while count ** dimensions > entries:
        count -= 1
    return count


def _codebook(number, out):
    bits = Bits(codebooks()[number])
    dimensions, entries = bits.read(4), bits.read(14)
    out.write(0x564342, 24)
    out.write(dimensions, 16)
    out.write(entries, 24)
    if out.copy(bits, 1):                                # lengths in rising order
        out.copy(bits, 5)
        current = 0
        while current < entries:
            current += out.copy(bits, (entries - current).bit_length())
    else:
        width, sparse = bits.read(3), bits.read(1)
        out.write(sparse, 1)
        for _ in range(entries):
            if not sparse or out.copy(bits, 1):
                out.write(bits.read(width), 5)
    kind = bits.read(1)
    out.write(kind, 4)
    if kind:
        out.copy(bits, 32)
        out.copy(bits, 32)
        width = out.copy(bits, 4) + 1
        out.copy(bits, 1)
        for _ in range(_lookup_values(entries, dimensions)):
            out.copy(bits, width)


def _setup(packet, channels):
    """(Vorbis setup header, long-window flag of every mode)."""
    bits, out = Bits(packet), Writer()
    for byte in b"\x05vorbis":
        out.write(byte, 8)
    for _ in range(out.copy(bits, 8) + 1):
        _codebook(bits.read(10), out)
    out.write(0, 6)                                      # one unused time transform
    out.write(0, 16)
    for _ in range(out.copy(bits, 6) + 1):
        out.write(1, 16)                                 # floor type 1
        classes = [out.copy(bits, 4) for _ in range(out.copy(bits, 5))]
        sizes = []
        for _ in range(max(classes, default=-1) + 1):
            sizes.append(out.copy(bits, 3) + 1)
            subclasses = out.copy(bits, 2)
            if subclasses:
                out.copy(bits, 8)
            for _ in range(1 << subclasses):
                out.copy(bits, 8)
        out.copy(bits, 2)
        width = out.copy(bits, 4)
        for c in classes:
            for _ in range(sizes[c]):
                out.copy(bits, width)
    for _ in range(out.copy(bits, 6) + 1):
        out.write(bits.read(2), 16)                      # residue type
        for _ in range(3):
            out.copy(bits, 24)
        count = out.copy(bits, 6) + 1
        out.copy(bits, 8)
        books = 0
        for _ in range(count):
            low = out.copy(bits, 3)
            high = out.copy(bits, 5) if out.copy(bits, 1) else 0
            books += (high << 3 | low).bit_count()
        for _ in range(books):
            out.copy(bits, 8)
    for _ in range(out.copy(bits, 6) + 1):
        out.write(0, 16)                                 # mapping type 0
        submaps = out.copy(bits, 4) + 1 if out.copy(bits, 1) else 1
        if out.copy(bits, 1):
            width = (channels - 1).bit_length()
            for _ in range(out.copy(bits, 8) + 1):
                out.copy(bits, width)
                out.copy(bits, width)
        out.copy(bits, 2)
        if submaps > 1:
            for _ in range(channels):
                out.copy(bits, 4)
        for _ in range(submaps * 3):
            out.copy(bits, 8)
    long_windows = []
    for _ in range(out.copy(bits, 6) + 1):
        long_windows.append(out.copy(bits, 1))
        out.write(0, 32)
        out.copy(bits, 8)
    out.write(1, 1)
    return out.bytes(), long_windows


_CRC = []
for _n in range(256):
    _r = _n << 24
    for _ in range(8):
        _r = (_r << 1 ^ 0x04c11db7 if _r & 0x80000000 else _r << 1) & 0xffffffff
    _CRC.append(_r)


def _page(packet, granule, number, kind):
    lacing = b"\xff" * (len(packet) // 255) + bytes([len(packet) % 255])
    page = struct.pack("<4sBBqIIIB", b"OggS", 0, kind, granule, 1, number, 0, len(lacing)) + lacing + packet
    crc = 0
    for byte in page:
        crc = crc << 8 & 0xffffffff ^ _CRC[crc >> 24 ^ byte]
    return page[:22] + struct.pack("<I", crc) + page[26:]


def chunks(data):
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ValueError("not a WEM file")
    at, found = 12, {}
    while at + 8 <= len(data):
        name, size = data[at:at + 4], struct.unpack_from("<I", data, at + 4)[0]
        found.setdefault(name, data[at + 8:at + 8 + size])
        at += 8 + size + (size & 1 if name != b"data" else 0)
    return found


def to_ogg(data):
    """The Ogg Vorbis file of a Wwise Vorbis sound."""
    parts = chunks(data)
    fmt, body = parts[b"fmt "], parts[b"data"]
    tag, channels, rate, average = struct.unpack_from("<HHII", fmt)
    if tag != 0xffff or len(fmt) != 0x42:
        raise ValueError(f"not a modern Wwise Vorbis sound (format {tag:#x}, header {len(fmt)})")
    extra = fmt[0x18:]
    samples, signal = struct.unpack_from("<II", extra)
    dropped = signal not in (0x4a, 0x4b, 0x69, 0x70)      # window bits left out of the audio packets
    setup_at, audio_at = struct.unpack_from("<II", extra, 0x10)
    short, long = extra[0x28], extra[0x29]
    size, = struct.unpack_from("<H", body, setup_at)
    setup, modes = _setup(body[setup_at + 2:setup_at + 2 + size], channels)
    identity = b"\x01vorbis" + struct.pack("<IBIIIIBB", 0, channels, rate, 0, average * 8, 0, long << 4 | short, 1)
    comment = b"\x03vorbis" + struct.pack("<I", 3) + b"aov" + struct.pack("<I", 0) + b"\x01"
    packets, at = [], audio_at
    while at + 2 <= len(body):
        size, = struct.unpack_from("<H", body, at)
        packets.append(body[at + 2:at + 2 + size])
        at += 2 + size
    width = (len(modes) - 1).bit_length()
    window = lambda k: modes[packets[k][0] >> (0 if dropped else 1) & (1 << width) - 1] if 0 <= k < len(packets) and packets[k] else 0
    out = [_page(identity, 0, 0, 2), _page(comment, 0, 1, 0), _page(setup, 0, 2, 0)]
    granule, before = 0, None
    for k, packet in enumerate(packets):
        if not packet:
            continue
        block = 1 << (long if window(k) else short)
        if dropped:
            bits, new = Bits(packet), Writer()
            new.write(0, 1)
            new.copy(bits, width)
            if window(k):
                new.write(window(k - 1), 1)
                new.write(window(k + 1), 1)
            new.copy(bits, bits.size - bits.at)
            packet = new.bytes()
        granule += 0 if before is None else before // 4 + block // 4
        before = block
        out.append(_page(packet, min(granule, samples), len(out), 4 if k == len(packets) - 1 else 0))
    return b"".join(out)


def decode(data, rate=RATE):
    """[samples, 2] floats at the given rate."""
    try:
        data = to_ogg(data)
    except (ValueError, KeyError, struct.error, IndexError):
        pass                                             # PCM and ADPCM: FFmpeg may know them as they are
    run = subprocess.run(["ffmpeg", "-v", "error", "-i", "-", "-f", "f32le", "-ac", "2", "-ar", str(rate), "-"],
                         input=data, capture_output=True)
    if run.returncode or not run.stdout:
        raise ValueError(run.stderr.decode(errors="replace").strip()[:200] or "no sound decoded")
    return np.frombuffer(run.stdout, "<f4").reshape(-1, 2)

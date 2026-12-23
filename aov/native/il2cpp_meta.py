#!/usr/bin/env python3
"""Restore the game's protected global-metadata.dat to the stock IL2CPP layout.

The game ships metadata whose sanity word is 0xEAB11BAF and whose 256-byte
header is scrambled. libil2cpp's loader (MetadataCache init) compares with that
magic and calls an unscrambler, found by build.Places.unscramble(), that permutes the header fields and applies (x + a) ^ b with constants from
.rodata. This tool runs that exact routine through arm64_mini, so no constant
is re-typed, then:

* restores the stock magic 0xFAB11BAF;
* lays the tables out in header order (stock layout);
* fills stringLiteralOffset/Size, which the routine leaves bogus, with the one
  unreferenced region of the file. That region is verified to be a
  (length, dataIndex) table with cumulative indices before it is accepted.

The table bodies are copied unchanged. String-literal data stays as shipped
(it is not plain text), which does not affect type/method names.
"""
import argparse
from pathlib import Path
import struct

from aov.native.arm64_mini import Image, Machine

STOCK_MAGIC = 0xFAB11BAF
GAME_MAGIC = 0xEAB11BAF
HEADER_SIZE = 0x100


def unscramble_header(library, data, entry):
    machine = Machine(Image(library))
    source = machine.buffer(data[:HEADER_SIZE * 2])
    target = machine.buffer(bytes(HEADER_SIZE))
    machine.x[0], machine.x[1] = source, target
    machine.run(entry)
    return bytearray(machine.buffers[target])


def literal_table_gap(header, size):
    pairs = [struct.unpack_from("<II", header, at) for at in range(0x10, HEADER_SIZE, 8)]
    regions = sorted((o, o + s) for o, s in pairs if s)
    cursor, gaps = HEADER_SIZE, []
    for start, end in regions:
        if start > cursor:
            gaps.append((cursor, start))
        cursor = max(cursor, end)
    if cursor < size:
        gaps.append((cursor, size))
    return gaps


def looks_like_literal_table(data, start, end):
    count = (end - start) // 8
    if (end - start) % 8 or count < 2:
        return False
    rows = struct.unpack_from(f"<{2 * min(count, 4096)}I", data, start)
    expected = 0
    for length, index in zip(rows[::2], rows[1::2]):
        if index != expected:
            return False
        expected += length
    return True


def restore(library, data, entries):
    """(stock metadata, facts); entries: addresses that may be the unscrambler, the first that gives a sound header is it."""
    if struct.unpack_from("<I", data)[0] != GAME_MAGIC:
        raise ValueError(f"the metadata starts with {data[:4].hex()}, not with the game's 0xEAB11BAF: its protection changed")
    problems = []
    for entry in entries:
        try:
            return restore_with(library, data, entry)
        except Exception as exc:                         # the wrong function may do anything at all
            problems.append(f"{entry:#x}: {type(exc).__name__} {exc}"[:200])
    raise ValueError(f"no function undoes the metadata header; tried {problems}")


def restore_with(library, data, entry):
    header = unscramble_header(library, data, entry)
    gaps = literal_table_gap(header, len(data))
    tables = [g for g in gaps if looks_like_literal_table(data, *g)]
    if len(tables) != 1:
        raise ValueError(f"expected one string-literal table gap, found {gaps}")
    start, end = tables[0]
    struct.pack_into("<III", header, 0, STOCK_MAGIC, struct.unpack_from("<I", header, 4)[0], start)
    struct.pack_into("<I", header, 0x0C, end - start)
    for at in range(0x08, HEADER_SIZE, 8):
        offset, length = struct.unpack_from("<II", header, at)
        if offset + length > len(data):
            raise ValueError(f"header field {at:#x} points outside the file")
    return repack(header, data), {"literal_table": [start, end - start], "unscrambler": entry}


def repack(header, data):
    """Lay the tables out in header order right after the header, as stock
    IL2CPP writes them (readers such as REA require stringLiterals at 0x100)."""
    header = bytearray(header)
    body, cursor = bytearray(), HEADER_SIZE
    for at in range(0x08, HEADER_SIZE, 8):
        offset, length = struct.unpack_from("<II", header, at)
        struct.pack_into("<I", header, at, cursor if length else 0)
        body += data[offset:offset + length]
        cursor += length
        pad = -cursor % 4
        body += bytes(pad)
        cursor += pad
    return bytes(header) + bytes(body)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("library", type=Path, help="matching libil2cpp.so")
    parser.add_argument("metadata", type=Path, help="game global-metadata.dat")
    parser.add_argument("output", type=Path, help="new restored metadata file")
    args = parser.parse_args()
    from aov.native.build import Places
    from aov.native.vm import IMAGE, code_range, unpack  # the unpacked copy of the installed library
    if not IMAGE.exists():
        unpack()
    entries = Places(IMAGE.read_bytes(), code_range()).unscramble()
    restored, info = restore(args.library, args.metadata.read_bytes(), entries)
    with args.output.open("xb") as handle:
        handle.write(restored)
    print(f"wrote {args.output} ({len(restored)} bytes), literal table at "
          f"{info['literal_table'][0]:#x}+{info['literal_table'][1]:#x}")


if __name__ == "__main__":
    main()

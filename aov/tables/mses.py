"""Rows of the game's MSES configuration tables, as raw bytes."""
import struct


def table_rows(data):
    """Raw row payloads of an MSES table."""
    if len(data) < 0x8C or not data.startswith(b"MSES"):
        raise ValueError("invalid configuration table")
    count, = struct.unpack_from("<I", data, 12)
    offset, = struct.unpack_from("<I", data, 0x84)
    for _ in range(count):
        size, = struct.unpack_from("<I", data, offset)
        end = offset + size + 4
        if size < 8 or end > len(data):
            raise ValueError("invalid configuration row")
        yield data[offset + 4:end]
        offset = end
    if offset != len(data):
        raise ValueError("unused bytes at end of configuration table")

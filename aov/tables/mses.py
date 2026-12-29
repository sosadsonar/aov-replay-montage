"""Rows of the game's MSES configuration tables, as raw bytes."""
import struct
import zipfile

from aov import paths


def kept(*names):
    """{file name: its bytes} of the unpacked tables of the game, as far as they are here."""
    out = {}
    for archive in (paths.DECODED_ZIP, paths.SMALL_ZIP):
        if archive.exists():
            with zipfile.ZipFile(archive) as files:
                for name in files.namelist():
                    if (last := name.rpartition("/")[2]) in names and last not in out:
                        out[last] = files.read(name)
    return out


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

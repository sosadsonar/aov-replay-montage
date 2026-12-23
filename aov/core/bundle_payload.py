#!/usr/bin/env python3
"""Inspect readable payloads in AoV 1.64.1 UnityFS bundles."""
import argparse
from collections import Counter
from contextlib import redirect_stdout
import io
import json
import lzma
from pathlib import Path
import re
import struct
import sys


UNITY_V22 = bytes(8) + struct.pack(">I", 22)
LZMA1_PROPERTIES = bytes.fromhex("5d00000800")
LZ4_PREFIX = bytes.fromhex("16000100")


def outer_header(data):
    if not data.startswith(b"UnityFS\0") or len(data) < 32:
        raise ValueError("expected a UnityFS file")
    version = struct.unpack_from(">I", data, 8)[0]
    if version != 8:
        raise ValueError(f"expected UnityFS version 8, found {version}")
    version_string_start = data.index(0, 12) + 1
    engine_version_end = data.index(0, version_string_start)
    fields = engine_version_end + 1
    if fields + 20 > len(data):
        raise ValueError("truncated UnityFS header")
    size, packed, unpacked, flags = struct.unpack_from(">QIII", data, fields)
    return {
        "format_version": version,
        "engine_version": data[version_string_start:engine_version_end].decode("ascii"),
        "outer_flags": f"0x{flags:x}",
        "size_fields": {
            "file_size_raw": f"0x{size:x}",
            "packed_directory_size_raw": f"0x{packed:x}",
            "unpacked_directory_size_raw": f"0x{unpacked:x}",
            "file_size_matches": size == len(data),
        },
        "directory_offset": (fields + 20 + 15) & ~15,
    }


def read_clear_directory(data, header):
    """Read the reordered, clear directory used by the observed 0x243 files."""
    if header["outer_flags"] != "0x243" or not header["size_fields"]["file_size_matches"]:
        return None
    from lz4 import block

    packed_size = int(header["size_fields"]["packed_directory_size_raw"], 16)
    raw_size = int(header["size_fields"]["unpacked_directory_size_raw"], 16)
    offset = header["directory_offset"]
    packed_end = offset + packed_size
    if not 24 <= raw_size <= 16 << 20 or not 0 < packed_size <= len(data) - offset:
        raise ValueError("implausible directory sizes")
    try:
        raw = block.decompress(data[offset:packed_end], uncompressed_size=raw_size)
    except block.LZ4BlockError as exc:
        raise ValueError("could not decompress the clear directory") from exc
    if len(raw) != raw_size:
        raise ValueError("decoded directory size does not match its header")

    table = io.BytesIO(raw)
    digest_field = table.read(16).hex()
    block_count, = struct.unpack(">I", table.read(4))
    if block_count > (raw_size - 24) // 12:
        raise ValueError("block table exceeds the directory")
    blocks = []
    for _ in range(block_count):
        flags, compressed, uncompressed = struct.unpack(">H2xII", table.read(12))
        blocks.append({"flags": f"0x{flags:x}", "compressed_size": compressed,
                       "uncompressed_size": uncompressed})

    entry_count, = struct.unpack(">I", table.read(4))
    uncompressed_total = sum(item["uncompressed_size"] for item in blocks)
    if entry_count > (raw_size - table.tell()) // 21:
        raise ValueError("entry table exceeds the directory")
    entries = []
    for _ in range(entry_count):
        size, node_offset, flags = struct.unpack(">QQI", table.read(20))
        name_start = table.tell()
        name_end = raw.index(0, name_start)
        name = raw[name_start:name_end].decode("utf-8")
        table.seek(name_end + 1)
        if node_offset + size > uncompressed_total:
            raise ValueError("entry extends beyond the decoded blocks")
        entries.append({"name": name, "offset": node_offset, "size": size,
                        "flags": f"0x{flags:x}"})

    payload_offset = (packed_end + 15) & ~15
    if table.tell() != raw_size or payload_offset + sum(
            item["compressed_size"] for item in blocks) != len(data):
        raise ValueError("directory does not account for the entire file")
    return {"digest_field_raw": digest_field, "payload_offset": payload_offset,
            "blocks": blocks, "entries": entries}


def inspect_header(path):
    data = path.read_bytes()
    report = {"name": path.name, "physical_file_size": len(data), **outer_header(data)}
    try:
        directory = read_clear_directory(data, report)
    except ImportError:
        report["directory_error"] = "clear directory inspection requires the lz4 Python package"
    except (ValueError, RuntimeError, struct.error) as exc:
        report["directory_error"] = str(exc)
    else:
        report["clear_directory"] = directory
    return report

def payload_candidates(data, search_limit=16384):
    for offset in range(0x70, min(len(data), search_limit), 16):
        if data.startswith(LZMA1_PROPERTIES + b"\0", offset):
            yield offset, "lzma1"
        elif data.startswith(LZ4_PREFIX, offset):
            yield offset, "lz4"
        elif data.startswith(UNITY_V22, offset):
            yield offset, "stored"


def decompress_lz4(data, limit):
    try:
        from lz4 import block
    except ImportError as exc:
        raise ValueError("LZ4 candidates require the lz4 Python package") from exc
    size = min(limit, max(1 << 20, len(data) * 4))
    while True:
        try:
            return block.decompress(data, uncompressed_size=size)
        except block.LZ4BlockError as exc:
            if size == limit:
                raise ValueError(f"LZ4 candidate failed within the {limit}-byte limit") from exc
            size = min(limit, size * 2)


def decompress_lz4_chunks(data, limit, chunk=0x20000):
    """Decode Unity's chunked LZ4: independent blocks of `chunk` decoded bytes.

    The protected block table is unreadable, so block boundaries are found by
    decoding: an LZ4 block ends with a literal-only sequence once it has
    produced `chunk` bytes, and the next block starts right after it. The last
    block is shorter; decoding stops when the input is consumed.
    """
    out = bytearray()
    src = memoryview(data)
    pos, n = 0, len(data)
    while pos < n and len(out) < limit:
        start = len(out)
        while pos < n:
            token = src[pos]
            pos += 1
            literal = token >> 4
            if literal == 15:
                while True:
                    extra = src[pos]
                    pos += 1
                    literal += extra
                    if extra != 255:
                        break
            out += src[pos:pos + literal]
            pos += literal
            if len(out) - start >= chunk or pos >= n:
                break
            match_offset = src[pos] | (src[pos + 1] << 8)
            pos += 2
            if match_offset == 0 or match_offset > len(out) - start:
                raise ValueError("invalid LZ4 match offset")
            length = token & 15
            if length == 15:
                while True:
                    extra = src[pos]
                    pos += 1
                    length += extra
                    if extra != 255:
                        break
            length += 4
            begin = len(out) - match_offset
            if match_offset >= length:
                out += out[begin:begin + length]
            else:
                for i in range(length):
                    out.append(out[begin + i])
        if len(out) - start > chunk:
            raise ValueError("LZ4 block decoded past its chunk size")
        if len(out) - start < chunk and pos < n:
            raise ValueError("LZ4 block ended early")
    return bytes(out)


def decode_candidate(data, offset, codec, limit):
    if codec == "stored":
        if len(data) - offset > limit:
            raise ValueError("stored payload exceeds the byte limit")
        return data[offset:]
    if codec == "lz4":
        return decompress_lz4(data[offset:], limit)
    decoder = lzma.LZMADecompressor(format=lzma.FORMAT_RAW, filters=[{
        "id": lzma.FILTER_LZMA1, "dict_size": 512 << 10, "lc": 3, "lp": 0, "pb": 2,
    }])
    result = decoder.decompress(data[offset + len(LZMA1_PROPERTIES):], max_length=limit + 1)
    if len(result) > limit or not decoder.eof:
        raise ValueError("raw LZMA1 stream ended early or exceeded the decoded-size limit")
    if decoder.unused_data:
        raise ValueError("raw LZMA1 stream has an unclassified compressed suffix")
    return result


def serialized_size(payload):
    if len(payload) < 48 or not payload.startswith(UNITY_V22):
        raise ValueError("candidate did not decode to a Unity v22 serialized file")
    metadata_size, file_size, data_offset = struct.unpack_from(">IQQ", payload, 20)
    if not (0 < metadata_size <= data_offset - 48 and data_offset <= file_size <= len(payload)):
        raise ValueError("invalid serialized-file sizes")
    if not re.match(rb"\d{4}\.\d+\.\d+[abfp]\d+\0", payload[48:84]):
        raise ValueError("invalid serialized Unity version string")
    return file_size


def inspect(path, limit, output=None):
    import UnityPy

    data = path.read_bytes()
    report = {"name": path.name, **outer_header(data), "candidates": []}
    for offset, codec in payload_candidates(data):
        record = {"offset": hex(offset), "codec": codec}
        report["candidates"].append(record)
        try:
            payload = decode_candidate(data, offset, codec, limit)
            file_size = serialized_size(payload)
            record.update(serialized_bytes=file_size, tail_bytes=len(payload) - file_size)
            with redirect_stdout(io.StringIO()):
                environment = UnityPy.load(payload[:file_size])
            objects = environment.objects
            if not objects:
                raise ValueError("UnityPy found no serialized objects")
        except (ValueError, lzma.LZMAError, EOFError, struct.error, IndexError) as exc:
            record["error"] = str(exc)
            continue
        except Exception as exc:
            # UnityPy also raises generic exceptions for malformed type-tree fields.
            record["error"] = f"{type(exc).__name__}: {exc}"
            continue
        record["objects"] = dict(sorted(Counter(obj.type.name for obj in objects).items()))
        record["external_files"] = sorted({
            external.path
            for asset_file in environment.files.values()
            for external in getattr(asset_file, "externals", [])
        })
        if output is not None:
            output.mkdir(exist_ok=False)
            (output / "serialized.assets").write_bytes(payload[:file_size])
            if len(payload) > file_size:
                (output / "stream-tail.bin").write_bytes(payload[file_size:])
        report["validated"] = True
        return report
    report["validated"] = False
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundles", nargs="+", type=Path)
    parser.add_argument("--header-only", action="store_true", help="read the outer header and any validated clear directory")
    parser.add_argument("--out", type=Path, help="new directory for one verified serialized payload and its tail")
    parser.add_argument("--max-decoded-mib", type=int, default=256)
    args = parser.parse_args()
    if args.max_decoded_mib <= 0:
        parser.error("--max-decoded-mib must be positive")
    if args.out is not None and (args.header_only or len(args.bundles) != 1 or args.out.exists()):
        parser.error("--out requires exactly one bundle and a new directory")
    if not args.header_only:
        try:
            import UnityPy  # noqa: F401
        except ImportError:
            parser.error("UnityPy is required to validate serialized payloads")
    reports = []
    for bundle in args.bundles:
        try:
            report = (inspect_header(bundle) if args.header_only
                      else inspect(bundle, args.max_decoded_mib << 20, args.out))
            reports.append(report)
        except (OSError, ValueError, UnicodeError) as exc:
            reports.append({"name": bundle.name, "validated": False, "error": str(exc)})
    print(json.dumps(reports, indent=2, ensure_ascii=False))
    return int(any(
        "error" in report or "directory_error" in report or report.get("validated") is False
        for report in reports
    ))


if __name__ == "__main__":
    sys.exit(main())

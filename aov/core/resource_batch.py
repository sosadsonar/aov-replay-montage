#!/usr/bin/env python3
"""Inventory offline AoV resources and archive successfully decoded Zstandard files.

Files counted as wrapper_0x224a6700 (AES, all the small ones) are not decoded here: aov.native.small_files does that.
"""
import argparse
from collections import Counter
import json
import os
from pathlib import Path, PurePosixPath
import struct
import tempfile
import zipfile

from aov.core.aov_static import resource_payload, zstd, zstd_dictionary


def classify(header):
    if header.startswith(b"\x22\x4a\x00\xef") and header[8:12] == b"\x28\xb5\x2f\xfd":
        return "zstd_wrapper"
    if header.startswith(b"\x22\x4a"):
        return f"wrapper_0x{header[:4].hex()}"
    if header.startswith(b"UnityFS\0"):
        parts = header[12:].split(b"\0", 2)
        if len(parts) == 3 and len(parts[2]) >= 20:
            flags = struct.unpack_from(">I", parts[2], 16)[0]
            return f"unityfs_flags_0x{flags:x}"
        return "unityfs_short_header"
    if header.startswith((b"PK\x03\x04", b"PK\x05\x06")):
        return "zip"
    return "other"


def safe_member(name):
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name or not path.parts:
        raise ValueError("unsafe ZIP member path")
    return str(path)


def process_stream(stream, name, header, counter, decoded_zip, dictionary, failures):
    kind = classify(header)
    counter[kind] += 1
    if kind != "zstd_wrapper" or decoded_zip is None:
        return
    try:
        name = safe_member(name)
        if name in decoded_zip.NameToInfo:
            raise ValueError("duplicate output name")
        decoded = resource_payload(header + stream.read(), dictionary)
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile) as exc:
        failures.append({"path": name, "error": str(exc)})
        return
    decoded_zip.writestr(name, decoded)
    counter["decoded"] += 1
    counter["decoded_bytes"] += len(decoded)


def scan(root, decoded_zip, dictionary):
    files, members = Counter(), Counter()
    failures = []
    examples = {}
    for directory, folders, names in os.walk(root):
        folders.sort()
        for filename in sorted(names):
            path = Path(directory, filename)
            if path.is_symlink() or not path.is_file():
                continue
            name = path.relative_to(root).as_posix()
            try:
                with path.open("rb") as source:
                    header = source.read(128)
                    kind = classify(header)
                    if kind != "other":
                        examples.setdefault(kind, name)
                    process_stream(source, name, header, files, decoded_zip, dictionary, failures)
                if kind != "zip":
                    continue
                with zipfile.ZipFile(path) as archive:
                    for entry in archive.infolist():
                        if entry.is_dir():
                            continue
                        with archive.open(entry) as source:
                            member_header = source.read(128)
                            logical_name = f"{name}.contents/{safe_member(entry.filename)}"
                            process_stream(source, logical_name, member_header, members,
                                           decoded_zip, dictionary, failures)
            except (OSError, ValueError, RuntimeError, zipfile.BadZipFile, NotImplementedError) as exc:
                failures.append({"path": name, "error": str(exc)})
    return {"files": dict(sorted(files.items())), "zip_members": dict(sorted(members.items())),
            "file_examples": examples, "failures": failures}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--dictionary", type=Path)
    parser.add_argument("--decoded-zip", type=Path, help="new archive of decoded Zstandard payloads")
    args = parser.parse_args()
    if not args.root.is_dir():
        parser.error("root must be a directory")
    destination = args.decoded_zip.resolve() if args.decoded_zip else None
    if destination:
        if not args.dictionary or not args.dictionary.is_file():
            parser.error("--decoded-zip requires a readable --dictionary file")
        if destination.is_relative_to(args.root.resolve()) or destination.exists():
            parser.error("--decoded-zip must be a new file outside the source")
        if zstd is not None:
            try:
                zstd_dictionary(args.dictionary)
            except (OSError, ValueError, zstd.ZstdError) as exc:
                parser.error(f"dictionary: {exc}")
    if destination is None:
        report = scan(args.root, None, None)
    else:
        with tempfile.TemporaryDirectory(dir=destination.parent) as directory:
            temp_zip = Path(directory, "decoded.zip")
            with zipfile.ZipFile(temp_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as output:
                report = scan(args.root, output, args.dictionary)
            # Android Python may omit hard links. Reserve the name exclusively,
            # then place the completed ZIP with an atomic replacement.
            with destination.open("xb"):
                pass
            try:
                temp_zip.replace(destination)
            except OSError:
                destination.unlink(missing_ok=True)
                raise
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return int(bool(report["failures"]))


if __name__ == "__main__":
    raise SystemExit(main())

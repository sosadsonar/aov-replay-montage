"""The programs and tables the toolkit needs and does not bring: which are here, and fetching those that may be fetched.

    python -m aov.core.tools                  a line for each
    python -m aov.core.tools --get adb        fetches "adb" or "tables" into the lab; "PART 3/40" is printed meanwhile
    python -m aov.core.tools --json

A packaged copy brings Python, its libraries and ffmpeg. adb is Google's and may not be passed on, the dictionary that unpacks the game's files is linked
only (GPL-3.0): everybody gets them from where they come from. Blender and Unreal have installers of their own; "page" says where.
"""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import ssl
import urllib.request
import zipfile

from aov import paths
from aov.core import machine

ADB = f"https://dl.google.com/android/repository/platform-tools-latest-{ {'Windows': 'windows', 'Darwin': 'darwin'}.get(machine.SYSTEM, 'linux') }.zip"
RAW = "https://raw.githubusercontent.com"
# (address, SHA-256, file below the lab's tools/); a commit is named, so that what is fetched stays the same
TABLES = [(f"{RAW}/h3x4n1um/AoV-Zstd/f2713a18bd921032de3405a5575cbb163ccd735d/zstd_dict.bin", "31b20cd87696711187434c53ba140fc2595083a0714c4037d5021db106aae483", "AoV-Zstd/zstd_dict.bin"),
          (f"{RAW}/hcs64/ww2ogg/14ed9b0dd62e815a38702b5f03c57006cbe2501b/packed_codebooks_aoTuV_603.bin", "00a93eab267d281401b1efd54e888a2e183299b9e6c446c48d09f701a89d9d27",
           "ww2ogg/packed_codebooks_aoTuV_603.bin")]
PAGES = {"adb": "https://developer.android.com/tools/releases/platform-tools", "tables": "https://github.com/h3x4n1um/AoV-Zstd", "ffmpeg": "https://ffmpeg.org/download.html",
         "blender": "https://www.blender.org/download/", "unreal": "https://www.unrealengine.com/download"}
GET = "adb", "tables"


def places():
    """{name: where it lies, or None}"""
    tables = [paths.TOOLS / file for _, _, file in TABLES]
    return {"adb": shutil.which("adb"), "tables": str(paths.TOOLS) if all(f.is_file() for f in tables) else None,
            "ffmpeg": shutil.which("ffmpeg") if shutil.which("ffprobe") else None,
            "blender": os.environ.get("AOV_BLENDER") or shutil.which("blender"), "unreal": str(machine.unreal() or "") or None}


def rows():
    return [{"name": name, "path": place or "", "get": name in GET, "page": PAGES[name]} for name, place in places().items()]


def fetched(address, say=print):
    """The bytes behind an https address."""
    import certifi
    out = io.BytesIO()
    with urllib.request.urlopen(address, timeout=60, context=ssl.create_default_context(cafile=certifi.where())) as page:
        whole = int(page.headers.get("Content-Length") or 0)
        while part := page.read(1 << 18):
            out.write(part)
            if whole:
                say(f"PART {out.tell() >> 10}/{whole >> 10}")
    if whole and out.tell() != whole:
        raise OSError(f"{address}: received {out.tell()} of {whole} bytes")
    return out.getvalue()


def put(file, data):
    file.parent.mkdir(parents=True, exist_ok=True)
    half = file.with_name(file.name + ".part")
    half.write_bytes(data)
    half.replace(file)


def get(name, say=print):
    if name == "tables":
        for address, digest, file in TABLES:
            if (paths.TOOLS / file).is_file():
                continue
            data = fetched(address, say)
            if hashlib.sha256(data).hexdigest() != digest:
                raise OSError(f"{address} is not the file that was expected")
            put(paths.TOOLS / file, data)
        return
    with zipfile.ZipFile(io.BytesIO(fetched(ADB, say))) as pack:
        for one in pack.infolist():
            folder, _, file = one.filename.partition("/")
            if folder == "platform-tools" and file and "/" not in file and "\\" not in file:       # its folders are for other programs
                put(paths.TOOLS / folder / file, pack.read(one))
    program = paths.TOOLS / "platform-tools" / f"adb{machine.EXE}"
    program.chmod(0o755)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--get", choices=GET)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.get:
        get(args.get, lambda line: print(line, flush=True))
    if args.json:
        return print(json.dumps(rows(), ensure_ascii=False))
    for row in rows():
        print(f"{row['name']:8s} {row['path'] or 'missing: ' + ('python -m aov.core.tools --get ' + row['name'] if row['get'] else row['page'])}")


if __name__ == "__main__":
    main()

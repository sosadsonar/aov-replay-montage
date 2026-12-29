"""Builds what players download: the app with a Python, its libraries, ffmpeg and the keyframe scripts, for the system this runs on.

    python tools/package.py --skill ../skill-builder [--version 0.1.0] [--out dist]

Linux: an AppImage. Windows: an installer that needs no administrator (Inno Setup has to be there). macOS: a .dmg for Apple chips, without a signature of
Apple. The app starts its commands with "python -m aov...", so a whole Python is packed and nothing is frozen into one program. Needs uv, git, a
C++ compiler and the internet. No file of the game gets in: only what git tracks is copied. tools/smoke.py tries the result before it is wrapped.
"""
import argparse
import gzip
import hashlib
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import urllib.request

REPO = Path(__file__).resolve().parent.parent
SYSTEM = platform.system()
PYTHON = "3.14"
APP = ("aov", "blender", "unreal", "locales")
VERSION = re.search(r'__version__ = "(.+?)"', (REPO / "aov/__init__.py").read_text(encoding="utf-8"))[1]
SKILL = ("scripts/keyframes.py", "scripts/keyframe_render.py", "scripts/camera_moves.py", "camera-movements/moves.json", "keyframes/techniques.json")
FFMPEG = "https://github.com/eugeneware/ffmpeg-static/releases/download/b6.1.1"      # GPL builds with x264, the same version for every system
SUMS = {"Linux": ("linux-x64", "bfe8a8fc511530457b528c48d77b5737527b504a3797a9bc4866aeca69c2dffa", "25d9b6ccb05e3d9de9e04e31e2506d8dd7f9f0418981965ac6df12e8d3afd067"),
        "Windows": ("win32-x64", "8883a3dffbd0a16cf4ef95206ea05283f78908dbfb118f73c83f4951dcc06d77", "f309e6223ad89d2fe54bccd420a7709b66fd27540674e92309578ed491a43c8d"),
        "Darwin": ("darwin-arm64", "8923876afa8db5585022d7860ec7e589af192f441c56793971276d450ed3bbfa", "d986a8ec7b030899fe66a8a288ed809a3543338705a3ce178cfb85869c5d80be")}
APPIMAGE = (("appimagetool", "https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage", "ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0"),
            ("runtime", "https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-x86_64", "2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d"))
# never used here, and large: the browser, the tools of Qt's designers, tests. fmod_toolkit holds a library that may not simply be passed on.
LEFT_OUT = ("PySide6/Qt/lib/*WebEngine*", "PySide6/Qt/lib/*Pdf*", "PySide6/Qt/libexec/QtWebEngine*", "PySide6/Qt/resources/*", "PySide6/Qt/translations/*", "PySide6/*WebEngine*", "PySide6/*Pdf*",
            "PySide6/assistant*", "PySide6/Assistant*", "PySide6/designer*", "PySide6/Designer*", "PySide6/linguist*", "PySide6/Linguist*", "PySide6/include", "PySide6/typesystems",
            "PySide6/resources", "PySide6/translations", "PySide6/examples", "PySide6/glue", "PySide6/doc", "numpy/*/tests", "scipy/*/tests", "scipy/*/*/tests", "fmod_toolkit/libfmod")
NOTICE = """AoV Montage {version}

Free software under the GNU General Public License, version 3 or later: LICENSE.txt. Its source: https://github.com/sosadsonar/aov-replay-montage

This package holds, besides the app itself:
- the decoder of ooz (GPL-3.0-or-later), built from app/aov/native/ooz, where its source and what was changed lie; https://github.com/powzix/ooz
- Unicorn Engine (GPL-2.0): https://github.com/unicorn-engine/unicorn
- Python (PSF licence) and the libraries of requirements.txt; the licence of each lies in its *.dist-info folder
- Qt for Python (LGPL-3.0), as separate files that can be replaced: https://code.qt.io/cgit/pyside/pyside-setup.git
- FFmpeg 6.1.1 with x264 (GPL-3.0), run as a program of its own. Built by {ffmpeg}
  its source: https://ffmpeg.org/releases/ffmpeg-6.1.1.tar.xz and https://code.videolan.org/videolan/x264

It holds no file of the game. A fan project, not tied to Garena or Tencent.
"""


os.environ["PYTHONNOUSERSITE"] = "1"                     # what else lies on this computer must not hide that something is missing


def run(*words, **how):
    print("+", *words, flush=True)
    return subprocess.run([str(w) for w in words], check=True, **how)


def fetched(address, digest):
    with urllib.request.urlopen(address, timeout=300) as page:
        data = page.read()
    if hashlib.sha256(data).hexdigest() != digest:
        raise SystemExit(f"{address} is not the file that was expected")
    return data


def python(folder, work):
    """A Python that can be moved, with the libraries in it; returns the program."""
    run("uv", "python", "install", PYTHON, "--install-dir", work / "pythons", "--no-bin")
    found = next(p for p in sorted((work / "pythons").glob(f"cpython-{PYTHON}.*")) if not p.is_symlink())
    shutil.copytree(found, folder, symlinks=True)
    program = folder / ("python.exe" if SYSTEM == "Windows" else f"bin/python{PYTHON}")
    run("uv", "pip", "install", "--python", program, "--break-system-packages", "--link-mode", "copy", "-r", REPO / "requirements.txt")
    site = Path(run(program, "-c", "import sysconfig; print(sysconfig.get_path('purelib'))", capture_output=True, text=True).stdout.strip())
    for pattern in LEFT_OUT:
        for one in site.glob(pattern):
            shutil.rmtree(one) if one.is_dir() and not one.is_symlink() else one.unlink()
    (site / "aov-montage.pth").write_text(os.path.relpath(folder.parent / "app", site) + "\n")      # so that "-m aov..." works from any folder
    return program


def copy_app(app, skill):
    names = subprocess.run(["git", "-C", str(REPO), "ls-files", "-z", *APP], check=True, capture_output=True).stdout.decode().split("\0")
    for name in filter(None, names):
        (app / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / name, app / name)
    for name in SKILL:
        (app / "skill" / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(skill / name, app / "skill" / name)
    kind, *sums = SUMS[SYSTEM]
    (app / "bin").mkdir()
    for name, digest in zip(("ffmpeg", "ffprobe"), sums):
        file = app / "bin" / (name + (".exe" if SYSTEM == "Windows" else ""))
        file.write_bytes(gzip.decompress(fetched(f"{FFMPEG}/{name}-{kind}.gz", digest)))
        file.chmod(0o755)


# --- one file for each system
START = """#!/bin/sh
# without words: the window. "aov.update --sound" and the like: that command.
here="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
export PYTHONNOUSERSITE=1 PYTHONSAFEPATH=1 PYTHONDONTWRITEBYTECODE=1
case "$1" in aov.*) ;; *) set -- aov.studio "$@" ;; esac
exec "$here/{python}" -m "$@"
"""


def script(file, python):
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(START.replace("{python}", python))
    file.chmod(0o755)


def appimage(tree, out, version, work):
    script(tree / "AppRun", f"python/bin/python{PYTHON}")
    (tree / "aov-montage.desktop").write_text("[Desktop Entry]\nType=Application\nName=AoV Montage\nExec=AppRun\nIcon=aov-montage\nCategories=AudioVideo;Video;\n")
    shutil.copy(REPO / "tools/icon.svg", tree / "aov-montage.svg")
    for name, address, digest in APPIMAGE:
        (work / name).write_bytes(fetched(address, digest))
        (work / name).chmod(0o755)
    target = out / f"AoV-Montage-{version}-linux-x86_64.AppImage"
    run(work / "appimagetool", "--runtime-file", work / "runtime", "--no-appstream", tree, target, env={**os.environ, "ARCH": "x86_64", "APPIMAGE_EXTRACT_AND_RUN": "1"})
    return target


def installer(tree, out, version, work):
    (tree / "aov.cmd").write_text('@"%~dp0python\\python.exe" -s -P -X utf8 -m %*\r\n', newline="")
    number = ".".join((re.findall(r"\d+", version) + ["0"] * 3)[:3]) if version[:1].isdigit() else "0.0.0"
    (work / "setup.iss").write_text(f"""[Setup]
AppId=AoVMontage
AppName=AoV Montage
AppVersion={version}
VersionInfoVersion={number}
DefaultDirName={{localappdata}}\\Programs\\AoV Montage
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
Compression=lzma2/fast
SolidCompression=yes
OutputDir={out}
OutputBaseFilename=AoV-Montage-{version}-windows-x64
[InstallDelete]
Type: filesandordirs; Name: "{{app}}\\app"
Type: filesandordirs; Name: "{{app}}\\python"
[Files]
Source: "{tree}\\*"; DestDir: "{{app}}"; Flags: recursesubdirs createallsubdirs ignoreversion
[Icons]
Name: "{{userprograms}}\\AoV Montage"; Filename: "{{app}}\\python\\pythonw.exe"; Parameters: "-s -P -X utf8 -m aov.studio"; WorkingDir: "{{app}}\\app"
[Run]
Filename: "{{app}}\\python\\pythonw.exe"; Parameters: "-s -P -X utf8 -m aov.studio"; WorkingDir: "{{app}}\\app"; Description: "AoV Montage"; Flags: nowait postinstall skipifsilent
""", encoding="utf-8")
    compiler = shutil.which("iscc") or next((str(p) for p in Path("C:/Program Files (x86)").glob("Inno Setup */ISCC.exe")), None)
    if not compiler:
        raise SystemExit("Inno Setup is not installed")
    run(compiler, "/Qp", work / "setup.iss")
    return out / f"AoV-Montage-{version}-windows-x64.exe"


def dmg(tree, out, version, work):
    bundle = work / "dmg" / "AoV Montage.app"
    (bundle / "Contents/Resources").mkdir(parents=True)
    for one in tree.iterdir():
        shutil.move(one, bundle / "Contents/Resources" / one.name)
    script(bundle / "Contents/MacOS/aov-montage", f"../Resources/python/bin/python{PYTHON}")
    (bundle / "Contents/Info.plist").write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleName</key><string>AoV Montage</string>
<key>CFBundleIdentifier</key><string>io.github.sosadsonar.aov-montage</string>
<key>CFBundleExecutable</key><string>aov-montage</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>{version}</string>
<key>LSMinimumSystemVersion</key><string>15.0</string>
<key>NSHighResolutionCapable</key><true/>
</dict></plist>
""")
    (work / "dmg/Applications").symlink_to("/Applications")
    target = out / f"AoV-Montage-{version}-macos-arm64.dmg"
    run("hdiutil", "create", "-volname", "AoV Montage", "-srcfolder", work / "dmg", "-ov", "-format", "UDZO", target)
    return target


def tried(target, work):
    """Installs or opens the finished file as a player would and asks it for a command."""
    if SYSTEM == "Windows":
        run(target, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/DIR={work / 'installed'}")
        words = ["cmd", "/c", work / "installed/aov.cmd"]
    elif SYSTEM == "Darwin":
        run("hdiutil", "attach", target, "-nobrowse", "-readonly", "-mountpoint", work / "opened")
        words = [work / "opened/AoV Montage.app/Contents/MacOS/aov-montage"]
    else:
        words = [target]
    said = run(*words, "aov.core.tools", capture_output=True, text=True, env={**os.environ, "APPIMAGE_EXTRACT_AND_RUN": "1", "AOV_LAB": str(work / "lab")}).stdout
    print(said)
    if not re.search(r"^ffmpeg .*[/\\]app[/\\]bin[/\\]", said, re.M):
        raise SystemExit("the finished file does not find its own ffmpeg")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--skill", type=Path, required=True, help="a checkout of github.com/sosadsonar/skill-builder")
    parser.add_argument("--version", default=VERSION)
    parser.add_argument("--out", type=Path, default=REPO / "dist")
    parser.add_argument("--try", dest="attempt", action="store_true", help="install the result on this computer and run it (GitHub does)")
    args = parser.parse_args()
    if not re.fullmatch(r"[\w.-]+", args.version):
        raise SystemExit("a version has letters, digits, dots and dashes only")
    if args.version != VERSION and not args.version.startswith("dev"):
        raise SystemExit(f"aov/__init__.py says {VERSION}, not {args.version}")
    out = args.out.resolve()
    work, tree = out / "work", out / "work/tree"
    shutil.rmtree(work, ignore_errors=True)
    tree.mkdir(parents=True)
    program = python(tree / "python", work)
    copy_app(tree / "app", args.skill.resolve())
    run(program, "-c", "from aov.core import ooz; print(ooz.build(ooz.SOURCE / ooz.NAME))", cwd=work)      # with the C++ compiler of this computer
    shutil.copy(REPO / "LICENSE", tree / "LICENSE.txt")
    (tree / "NOTICE.txt").write_text(NOTICE.format(version=args.version, ffmpeg=FFMPEG.partition("/releases")[0]), encoding="utf-8")
    run(program, "-m", "compileall", "-q", "-j", "0", "--invalidation-mode", "unchecked-hash", tree / "app")
    run(program, "-X", "utf8", REPO / "tools/smoke.py", "--picture", out / f"smoke-{SYSTEM.lower()}.png", cwd=work)
    target = {"Linux": appimage, "Windows": installer, "Darwin": dmg}[SYSTEM](tree, out, args.version, work)
    if args.attempt:
        tried(target, work)
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    target.with_name(target.name + ".sha256").write_text(f"{digest}  {target.name}\n", newline="\n")
    print(f"{target}: {target.stat().st_size >> 20} MB")


if __name__ == "__main__":
    sys.exit(main())

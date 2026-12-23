"""Prepare everything a new build of the game needs, from the phone, in one command.

    python -m aov.update                look at the phone; when the build changed, make a new lab for it and fill it
    python -m aov.update --sound        also copy the sound files (1.7 GB; needed for the sound of a clip)
    python -m aov.update --no-phone     only redo what is derived from the files already here
    python -m aov.update --play 60      seconds of the newest fitting match to run as a check (default 60, 0 = none)
    python -m aov.update --lab FOLDER   use this lab instead of choosing one

The phone (USB debugging, root) is only read. Matches play correctly only with the build they were recorded on, so each build
keeps its own lab: the first is ~/aov-lab, a later one ~/aov-lab-<version>; use it with AOV_LAB=<folder>.
A second run copies only what changed. The step that fails names what this build has not got: that is what needs a person.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

from aov import paths
from aov.core import device

PACKAGE = "com.garena.game.kgvn"
LIBRARY = f"/data/data/{PACKAGE}/files/Resources/{{code}}/arm64-v8a/libil2cpp.so"
METADATA = f"{paths.GAME_FILES}/il2cpp/Metadata/global-metadata.dat"
# Everything but these is data a battle or a table may ask for, 60 MB. Models are copied one by one when a scene needs them.
SKIPPED = re.compile(r"assetbundle|languages_ab|Sound|Sound_DLC|ISPDiff|puffer_.*|EN_.*|.*\.(res|flist|manifest|ifs)|.*[Ll]ua.*|dlc_.*")
DERIVED = ("libil2cpp.image.bin", "libil2cpp.places.json", "global-metadata.restored.dat", "il2cpp-names.tsv")


def on_phone():
    """What the phone has: version name and code, resource version, folders, MD5 of the library and its metadata."""
    text = device.root(f"dumpsys package {PACKAGE}").decode(errors="replace")
    name, code = re.search(r"versionName=(\S+)", text)[1], re.search(r"versionCode=(\d+)", text)[1]
    folders = {}
    for kind in ("Resources", "Extra"):
        # the folder used last: a new build may leave the old one behind
        folders[kind] = device.root(f"ls -td {paths.GAME_FILES}/{kind}/*/ | head -1").decode().strip().rstrip("/").split("/")[-1]
    library = LIBRARY.format(code=code)
    sums = [line.split()[0] for line in device.root(f"md5sum {library} {METADATA}").decode().splitlines()]
    version = device.root(f"cat {paths.GAME_FILES}/Resources/{folders['Resources']}/version.txt").decode().split("|")[0].strip()
    return dict(name=name, code=code, resources=version, folders=folders, library=library, md5=sums)


def md5(path):
    return hashlib.md5(path.read_bytes()).hexdigest() if path.is_file() else None


def choose_lab(phone):
    """This lab if it is empty or holds the same library, else one of its own for the build."""
    here = md5(paths.NATIVE / "libil2cpp.so")
    if here in (None, phone["md5"][0]):
        return paths.LAB
    base = re.sub(r"-\d+(\.\d+)+$", "", paths.LAB.name)
    return paths.LAB.with_name(f"{base}-{phone['name']}")


def prepare(lab):
    """Tools do not depend on the build: a new lab points at those of the current one."""
    for folder in ("input/native", "out"):
        (lab / folder).mkdir(parents=True, exist_ok=True)
    for name in ("tools", "venv"):
        if not (lab / name).exists() and (paths.LAB / name).exists():
            (lab / name).symlink_to((paths.LAB / name).resolve())


def fetch(phone, sound):
    """Copy what is new; returns (library changed, data changed)."""
    library, metadata = paths.NATIVE / "libil2cpp.so", paths.NATIVE / "global-metadata.dat"
    new = [md5(library), md5(metadata)] != phone["md5"]
    if new:
        for source, target, digest in zip((phone["library"], METADATA), (library, metadata), phone["md5"]):
            target.unlink(missing_ok=True)
            device.pull(source, target)
            if md5(target) != digest:
                raise OSError(f"{target.name} differs from the phone")
    resources, extra = f"Resources/{phone['folders']['Resources']}", f"Extra/{phone['folders']['Extra']}"
    names = [f"{folder}/{n}" for folder in (resources, extra)
             for n in device.root(f"ls {paths.GAME_FILES}/{folder}").decode().split() if not SKIPPED.fullmatch(n)]
    changed = device.sync(paths.GAME_FILES, paths.INPUT / "battle-data", names)
    models = device.sync(paths.GAME_FILES, paths.BUNDLES, [resources, extra], held_only=True) if paths.BUNDLES.is_dir() else []
    matches = device.sync(paths.GAME_FILES, paths.INPUT, ["RecentRecords"])
    print(f"library {'copied' if new else 'unchanged'}, battle data {len(changed)} files, models refreshed {len(models)}, "
          f"replay files {len(matches)}")
    if sound:
        found = device.sync(paths.GAME_FILES, paths.SOUND / "phone", [f"{resources}/Sound", f"{extra}/Sound_DLC"])
        print("sound", len(found), "files")
    return new, bool(changed or models)


def native(again):
    """Unpacked library, readable metadata, address list."""
    from aov.native import build, il2cpp_meta, il2cpp_names, vm
    if again:
        for name in DERIVED:
            (paths.NATIVE / name).unlink(missing_ok=True)
    if not vm.IMAGE.exists():
        vm.unpack()
    restored, table = paths.NATIVE / "global-metadata.restored.dat", paths.NATIVE / "il2cpp-names.tsv"
    if not restored.exists():
        entries = build.Places(vm.IMAGE.read_bytes(), vm.code_range()).unscramble()
        data, info = il2cpp_meta.restore(vm.UNPACKED_FROM, (paths.NATIVE / "global-metadata.dat").read_bytes(), entries)
        restored.write_bytes(data)
        print("metadata restored by the function at", hex(info["unscrambler"]))
    if not table.exists():
        rows, _ = il2cpp_names.name_methods(vm.UNPACKED_FROM, restored.read_bytes())
        lines = [f"{a:#x}\t{image}\t{full}\t{name}\t{token:#x}\n" for a, image, full, name, token in sorted(rows)]
        table.write_text("address\timage\ttype\tmethod\ttoken\n" + "".join(lines), encoding="utf-8")
        print("named", len(rows), "methods")


def tables(again):
    """Decoded copies of the game's data; the previous archive stays as *.previous.zip."""
    import zipfile
    from aov.core.resource_batch import scan
    from aov.native import small_files
    target = paths.DECODED_ZIP
    if again or not target.exists():
        part = target.with_suffix(".part")
        target.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as out:
            report = scan(paths.INPUT / "battle-data", out, paths.ZSTD_DICT)
        if report["failures"]:
            raise ValueError(f"{len(report['failures'])} files do not decode (a new dictionary or format?): {report['failures'][:3]}")
        if target.exists():
            target.replace(target.with_suffix(".previous.zip"))
        part.replace(target)
        print("decoded", report["files"].get("decoded", 0) + report["zip_members"].get("decoded", 0), "large files")
    if again or not paths.SMALL_ZIP.exists():
        small_files.main()


def names_of_heroes():
    from aov.tables import hero_names
    hero_names.main()


def compare_map():
    """This build's tower and spawn places against the ones kept from before; the first build writes them down."""
    from aov.tables.map_landmarks import inspect
    now = json.loads(json.dumps(inspect(paths.DECODED_ZIP)))
    if not paths.LANDMARKS.exists():
        paths.LANDMARKS.write_text(json.dumps(now, indent=1))
        print("map: towers and spawn points written to", paths.LANDMARKS)
        return
    known = json.loads(paths.LANDMARKS.read_bytes())
    other = sorted(k for k in set(known) | set(now) if known.get(k) != now.get(k) and k in now and k in known)
    print("map:", "as before" if not other else f"DIFFERS in {other}; look before trusting {paths.LANDMARKS.name}")


def check_names():
    from aov.native import build, vm
    game = vm.Game()
    build.Fields(game)
    for name in build.METHODS:
        build.overload(game, name)
    build.static_address(game, *build.RECOVER)
    from aov.native.battle import names
    known = names()[2]
    lost = [n for n in build.native_names() if n not in known and not (n.endswith("__api") and any(k.startswith(n) for k in known))]
    if lost:
        raise build.Missing("this build has no method " + ", ".join(lost))
    print(len(build.FIELDS), "fields,", len(build.native_names()) + len(build.METHODS), "methods found by name")


def fitting_match(resources):
    """The newest replay recorded on this build, else None."""
    best = None
    for path in paths.INPUT.rglob("*.abch"):
        head = json.loads(path.read_text(encoding="utf-8-sig"))
        if str(head.get("UsedResourceVersion", "")).rsplit(".", 1)[0] == resources.rsplit(".", 1)[0] and path.with_suffix(".abc").exists():
            best = max(best or path, path, key=lambda p: int(p.stem))
    return best and best.stem


def play(seconds, resources):
    """Run the start of a real match. The record goes to out/update-check, never over a finished one."""
    from aov.native import battle
    match = fitting_match(resources)
    if not match:
        print("no replay of this build here: play or download one, then run this again")
        return
    battle.OUT = paths.OUT / "update-check"
    run = battle.Battle(match, quiet=True)
    run.load()
    record = run.play(seconds)
    first, last = record["heroes"][0], record["heroes"][-1]
    moved = sum(a[:2] != b[:2] for a, b in zip(first, last))
    print(f"match {match}: {len(record['frames'])} frames, {len(first)} heroes of whom {moved} moved, {len(record['casts'])} casts, "
          f"{len(run.events.rows)} effect events, {len(run.g.reports)} exceptions, {len(run.g.resources.missing)} files asked for and absent")
    if not record["frames"] or moved < len(first) or not run.events.rows:
        raise ValueError("the match does not run as it should")


def step(title, work, *args):
    start = time.time()
    print(f"== {title}", flush=True)
    found = work(*args)
    print(f"   {time.time() - start:.0f} s", flush=True)
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sound", action="store_true")
    parser.add_argument("--no-phone", action="store_true")
    parser.add_argument("--play", type=float, default=60, metavar="SECONDS")
    parser.add_argument("--lab", type=Path)
    parser.add_argument("--stage", choices=("fetch", "build"), help=argparse.SUPPRESS)      # each in its own process, see below
    args = parser.parse_args()
    state = paths.LAB / "build.json"
    if args.stage == "fetch":
        phone = json.loads(state.read_text())
        new, data = step("copy from the phone", fetch, phone, args.sound)
        state.write_text(json.dumps(dict(phone, new=new or phone.get("new", False), data=data or phone.get("data", False)), indent=1))
        return
    if args.stage == "build":
        build = json.loads(state.read_text()) if state.exists() else {}
        step("library", native, build.get("new", False))
        step("tables", tables, build.get("data", False))
        step("names of heroes and skins", names_of_heroes)
        step("map", compare_map)
        step("fields and methods", check_names)
        if state.exists():                                         # only now is the old derived data really replaced
            state.write_text(json.dumps(dict(build, new=False, data=False), indent=1))
        if args.play:
            step(f"first {args.play:.0f} s of a match", play, args.play, build.get("resources", paths.RESOURCES.split("/")[1] + ".0"))
        return
    lab, stages = args.lab or paths.LAB, ["build"]
    if not args.no_phone:
        phone = on_phone()
        lab = args.lab or choose_lab(phone)
        prepare(lab)
        print(f"phone: game {phone['name']} ({phone['code']}), resources {phone['resources']} -> {lab}")
        here = lab / "build.json"
        kept = json.loads(here.read_text()) if here.exists() else {}
        here.write_text(json.dumps(dict(phone, new=kept.get("new", False), data=kept.get("data", False)), indent=1))
        stages.insert(0, "fetch")
    # the folders of paths.py are read at import, so each stage starts after the files of the one before are there
    options = ["--play", str(args.play)] + ["--sound"] * args.sound
    for stage in stages:
        run = subprocess.run([sys.executable, "-u", "-m", "aov.update", "--stage", stage, *options], cwd=paths.REPO,
                             env=dict(os.environ, AOV_LAB=str(lab)))
        if run.returncode:
            raise SystemExit(f"stopped in stage {stage}: the message above names what this build has differently")
    print(f"ready. Use it with: AOV_LAB={lab}")


if __name__ == "__main__":
    main()

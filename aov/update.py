"""Prepare everything a new build of the game needs, from the phone, in one command.

    python -m aov.update                look at the phone and copy what changed over what is here
    python -m aov.update --matches      only the recorded matches: seconds
    python -m aov.update --keep-old     a new build gets a lab of its own and the old one stays
    python -m aov.update --all          also all models and the sound (about 7 GB), so that no scene needs the phone afterwards
    python -m aov.update --sound        also copy the sound files (1.7 GB; needed for the sound of a clip)
    python -m aov.update --no-phone     only redo what is derived from the files already here
    python -m aov.update --play 60      seconds of the newest fitting match to run as a check (default 60, 0 = none)
    python -m aov.update --lab FOLDER   use this lab instead of choosing one

The phone (USB debugging) is only read, without root. What it keeps closed (the library of a new build, most of Resources/) comes out of the installed app
and, for what a hot patch changed since, from the game's own server: aov/core/installed.py.
Everything stays in the lab (~/aov-lab, outside of the repository), and a second run copies only what changed. Matches play only
with the build they were recorded on: after an update the old ones that were never played here cannot be played any more, those
already played keep their record. --keep-old puts a new build into ~/aov-lab-<version> instead; use it with AOV_LAB=<folder>.
The step that fails names what this build has not got: that is what needs a person.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

from aov import paths
from aov.core import device, installed
from aov.replay import matches
from aov.tables import pictures

# Everything but these is data a battle or a table may ask for, 60 MB. Models are copied one by one when a scene needs them.
SKIPPED = re.compile(r"assetbundle|languages_ab|Sound|Sound_DLC|ISPDiff|puffer_.*|EN_.*|.*\.(res|flist|manifest|ifs)|.*[Ll]ua.*|dlc_.*")
FRESH = paths.LAB / "fresh"                              # what was unpacked from the app and has not found its place yet
DERIVED = ("libil2cpp.image.bin", "libil2cpp.places.json", "global-metadata.restored.dat", "il2cpp-names.tsv")


def held_sums(code, resources):
    """MD5 of the library and metadata in this lab, if they came from this very build; then the app on the phone need not be opened."""
    state, files = paths.LAB / "build.json", (paths.NATIVE / "libil2cpp.so", paths.NATIVE / "global-metadata.dat")
    kept = json.loads(state.read_text()) if state.exists() else {}
    sums = [md5(f) for f in files]
    return sums if (kept.get("code"), kept.get("resources"), kept.get("md5")) == (code, resources, sums) else None


def on_phone():
    """What the phone has: version name and code, resource version, folders, MD5 of the library and its metadata.

    Those two are unpacked into FRESH when they are not here yet."""
    text = device.shell(f"dumpsys package {installed.PACKAGE}").decode(errors="replace")
    name, code = re.search(r"versionName=(\S+)", text), re.search(r"versionCode=(\d+)", text)
    if not name or not code:
        raise SystemExit("the game is not installed on this phone")
    name, code = name[1], code[1]
    folders = {}
    for kind in ("Resources", "Extra"):
        # the folder used last: a new build may leave the old one behind
        folders[kind] = device.shell(f"ls -td {paths.GAME_FILES}/{kind}/*/ | head -1").decode().strip().rstrip("/").split("/")[-1]
    version = device.shell(f"cat {paths.GAME_FILES}/Resources/{folders['Resources']}/version.txt").decode().split("|")[0].strip()
    sums = held_sums(code, version) or None
    if not sums:
        shutil.rmtree(FRESH, ignore_errors=True)
        FRESH.mkdir(parents=True)
        try:
            sums = installed.code(FRESH)
        except (OSError, ValueError) as exc:
            raise SystemExit(f"This build of the game is new here, and its code could not be taken out of the app on the phone: {exc}\n"
                             "Nothing here was changed. Matches can still be copied: python -m aov.update --matches") from exc
    return dict(name=name, code=code, resources=version, folders=folders, md5=sums)


def md5(path):
    return hashlib.md5(path.read_bytes()).hexdigest() if path.is_file() else None


def choose_lab(phone, keep_old=False):
    """This lab; with keep_old a build other than the one it holds gets a lab of its own."""
    here = md5(paths.NATIVE / "libil2cpp.so")
    if not keep_old or here in (None, phone["md5"][0]):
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


def copy_matches():
    """The matches of the phone that are not here, wherever they lie here; returns the files copied."""
    held = {p.stem for p in paths.INPUT.rglob("*.abch") if p.with_suffix(".abc").exists()}
    names = [name for match, file in matches.phone_files().items() if match not in held for name in (file[:-1], file)]
    return device.sync(paths.GAME_FILES, paths.INPUT, names) if names else []


def follow(folders):
    """The game names its folders by version: what is here takes the new name, so that new files go over the old ones."""
    for store in (paths.INPUT / "battle-data", paths.BUNDLES, paths.SOUND / "phone"):
        for kind, name in folders.items():
            held = sorted((p for p in (store / kind).glob("*") if p.is_dir()), key=lambda p: p.stat().st_mtime)
            if held and not (store / kind / name).exists():
                held[-1].rename(store / kind / name)


def fetch(phone, sound, everything=False):
    """Copy what is new; returns (library changed, data changed)."""
    library, metadata = paths.NATIVE / "libil2cpp.so", paths.NATIVE / "global-metadata.dat"
    new = [md5(library), md5(metadata)] != phone["md5"]
    if new:
        for target, digest in zip((library, metadata), phone["md5"]):
            if md5(target) == digest:
                continue
            fresh = Path(phone["fresh"]) / target.name
            if md5(fresh) != digest:
                raise OSError(f"{target.name} is not the one that was unpacked")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(fresh, target.with_suffix(".part"))
            target.with_suffix(".part").replace(target)
    resources, extra = f"Resources/{phone['folders']['Resources']}", f"Extra/{phone['folders']['Extra']}"
    follow(phone["folders"])
    stores = {"assetbundle": paths.BUNDLES, "Sound": paths.SOUND / "phone"}

    def place(name):
        """Where a file of Resources belongs. Its models come whole (200 MB): a scene cannot ask the phone for them later."""
        top = name.split("/")[0]
        store = stores.get(top) or (None if SKIPPED.fullmatch(top) else paths.INPUT / "battle-data")
        return store and store / resources / name
    held = {str(p.relative_to(store / resources).as_posix()) for store in (paths.INPUT / "battle-data", *stores.values()) for p in (store / resources).rglob("*") if p.is_file()}
    with tempfile.TemporaryDirectory(dir=paths.LAB) as work:
        written = installed.resources(resources, place, held, work)
    names = [f"{resources}/filelist.json"] + [f"{extra}/{n}" for n in device.shell(f"ls {paths.GAME_FILES}/{extra}").decode().split() if not SKIPPED.fullmatch(n)]
    models = [n for n in written if n.split("/")[0] in stores]
    changed = [n for n in written if n.split("/")[0] not in stores] + device.sync(paths.GAME_FILES, paths.INPUT / "battle-data", names)
    models += device.sync(paths.GAME_FILES, paths.BUNDLES, [extra], held_only=True) if (paths.BUNDLES / extra).is_dir() else []
    if everything:
        models += device.sync(paths.GAME_FILES, paths.BUNDLES, [f"{extra}/assetbundle"])
    replays = copy_matches()
    pictures.fetch()
    print(f"library {'copied' if new else 'unchanged'}, battle data {len(changed)} files, models {len(models)}, "
          f"replay files {len(replays)}")
    if sound or everything:
        found = device.sync(paths.GAME_FILES, paths.SOUND / "phone", [f"{extra}/Sound_DLC"])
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
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--no-phone", action="store_true")
    parser.add_argument("--matches", action="store_true")
    parser.add_argument("--keep-old", action="store_true")
    parser.add_argument("--play", type=float, default=60, metavar="SECONDS")
    parser.add_argument("--lab", type=Path)
    parser.add_argument("--stage", choices=("fetch", "build"), help=argparse.SUPPRESS)      # each in its own process, see below
    args = parser.parse_args()
    if args.matches:
        found = copy_matches()
        pictures.refresh()
        print(f"{sum(f.endswith('.abc') for f in found)} new matches in {paths.INPUT}")
        return
    state = paths.LAB / "build.json"
    if args.stage == "fetch":
        phone = json.loads(state.read_text())
        new, data = step("copy from the phone", fetch, phone, args.sound, args.all)
        state.write_text(json.dumps(dict(phone, new=new or phone.get("new", False), data=data or phone.get("data", False)), indent=1))
        return
    if args.stage == "build":
        build = json.loads(state.read_text()) if state.exists() else {}
        step("library", native, build.get("new", False))
        step("tables", tables, build.get("data", False))
        step("names of heroes and skins", names_of_heroes)
        if pictures.FOLDER.is_dir():
            step("pictures of heroes", pictures.write)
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
        lab = args.lab or choose_lab(phone, args.keep_old)
        prepare(lab)
        if lab == paths.LAB and md5(paths.NATIVE / "libil2cpp.so") not in (None, phone["md5"][0]):
            unplayed = [p.stem for p in paths.INPUT.rglob("*.abc") if not (paths.OUT / "native-battle" / f"{p.stem}.pkl.gz").exists()]
            print(f"a new build: it goes over the old one. {len(unplayed)} matches here were never played and now cannot be (--keep-old avoids that)")
        print(f"phone: game {phone['name']} ({phone['code']}), resources {phone['resources']} -> {lab}")
        here = lab / "build.json"
        kept = json.loads(here.read_text()) if here.exists() else {}
        here.write_text(json.dumps(dict(phone, fresh=str(FRESH), new=kept.get("new", False), data=kept.get("data", False)), indent=1))
        stages.insert(0, "fetch")
    # the folders of paths.py are read at import, so each stage starts after the files of the one before are there
    options = ["--play", str(args.play)] + ["--sound"] * args.sound + ["--all"] * args.all
    for stage in stages:
        run = subprocess.run([sys.executable, "-u", "-m", "aov.update", "--stage", stage, *options], cwd=paths.REPO,
                             env=dict(os.environ, AOV_LAB=str(lab)))
        if run.returncode:
            raise SystemExit(f"stopped in stage {stage}: the message above names what this build has differently")
        shutil.rmtree(FRESH, ignore_errors=True)
    print(f"ready. Use it with: AOV_LAB={lab}")


if __name__ == "__main__":
    main()

"""The recorded matches: on this computer and, with --phone, those that are still on the phone only.

    python -m aov.replay.matches [--phone] [--json]
"read": the match was played with the game's code already, so everything opens at once. "fits": it was recorded with the build of the game that lies
here; another one cannot be played (python -m aov.update). "hero" is the hero of the phone's owner. Copying: python -m aov.update --matches.
"lacks" names the files of the game without which no replay can be played here, "root" says that they come from a rooted phone only. A replay itself,
.abc and .abch, can be copied by hand.
"""
import argparse
import json
import shlex
import time

from aov import paths

STORE = paths.OUT / "native-battle"
FOLDERS = ("RecentRecords", "SavingRecords")             # on the phone: the last matches, and those kept by hand; in both a folder for each account


def row(head, match, names, here=True):
    """What the small file beside a replay says about it, without names or numbers of players."""
    mine = head.get("roleInfo", {}).get("playerUllUID")
    people = [{"name": names.get(str(p["heroId"]), {}).get("name") or f"Hero {p['heroId']}", "id": p["heroId"], "camp": p["bCamp"], "skin": p.get("skinId")} for p in
              sorted(head["playerInfo"], key=lambda p: (p["bCamp"], p["bPosOfCamp"]))]
    owner = next((p["heroId"] for p in head["playerInfo"] if p.get("uuid") == mine), None)
    return {"match": match, "start": head.get("gameStartTime"), "seconds": head.get("gameDuration"), "map": head.get("mapid"), "hero": next((p["name"] for p in people if p["id"] == owner), None),
            "heroes": people, "here": here, "read": (STORE / f"{match}.pkl.gz").exists(), "fits": str(head.get("UsedResourceVersion")).rsplit(".", 1)[0] == paths.RESOURCES.split("/")[-1]}


def lacks():
    """{"files": what is missing to play a replay, "root": whether only a rooted phone has it}; without root they are here and only have to be prepared."""
    # the library lies in /data/data, its metadata and parts of Resources are closed to adb
    closed = [name for name in ("libil2cpp.so", "global-metadata.dat") if not (paths.NATIVE / name).is_file()]
    if not any((paths.INPUT / "battle-data").glob("Resources/*/*")):
        closed.append("Resources")
    made = [paths.NATIVE / name for name in ("libil2cpp.image.bin", "libil2cpp.places.json", "global-metadata.restored.dat", "il2cpp-names.tsv")]
    made += [paths.DECODED_ZIP, paths.SMALL_ZIP]
    return {"files": closed or [file.name for file in made if not file.is_file()], "root": bool(closed)}


def catalog():
    return json.loads(paths.SKIN_CATALOG.read_bytes())["heroes"] if paths.SKIN_CATALOG.exists() else {}


def here():
    names, out = catalog(), {}
    for file in paths.INPUT.rglob("*.abch"):
        if file.with_suffix(".abc").exists():
            out[file.stem] = row(json.loads(file.read_text(encoding="utf-8-sig")), file.stem, names)
    return out


def phone_files():
    """{match: its .abch on the phone, below GAME_FILES}, only those whose .abc is there too; OSError without a phone or without the game."""
    from aov.core import device
    # one of the folders may be missing, the game's own may not
    files = set(device.shell(f"cd {shlex.quote(paths.GAME_FILES)} && {{ find {' '.join(FOLDERS)} -type f -name '*.abc*'; true; }}").decode().splitlines())
    out = {}
    for file in sorted(files):
        match = file.rpartition("/")[2].removesuffix(".abch")
        if file.endswith(".abch") and match.isdigit() and file[:-1] in files:
            out.setdefault(match, file)
    return out


def on_phone(known):
    """Those of the phone that are not here yet."""
    from aov.core import device
    names = catalog()
    return {match: row(json.loads(device.shell(f"cat {shlex.quote(f'{paths.GAME_FILES}/{file}')}").decode("utf-8-sig")), match, names, here=False)
            for match, file in phone_files().items() if match not in known}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--phone", action="store_true", help="also look on the phone")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    found, phone = here(), None
    if args.phone:
        try:
            found.update(on_phone(found))
            phone = True
        except OSError as problem:
            phone = str(problem)
    rows = sorted(found.values(), key=lambda r: r["start"] or 0, reverse=True)
    missing = lacks()
    if args.json:
        return print(json.dumps({"phone": phone, "matches": rows, "lacks": missing}, ensure_ascii=False))
    for r in rows:
        state = "on the phone" if not r["here"] else "read" if r["read"] else "not read yet" if r["fits"] else "another build of the game"
        print(f"{r['match']}  {time.strftime('%Y-%m-%d %H:%M', time.localtime(r['start'] or 0))}  {(r['seconds'] or 0) // 60:2d}:{(r['seconds'] or 0) % 60:02d}  {r['hero'] or '?':14s} {state}")
    if isinstance(phone, str):
        print(f"the phone: {phone}")
    if missing["files"]:
        print(f"no replay can be played yet, missing: {', '.join(missing['files'])}. "
              + ("Connect a rooted phone with the game, then: python -m aov.update" if missing["root"] else "Prepare them with: python -m aov.update --no-phone"))


if __name__ == "__main__":
    main()

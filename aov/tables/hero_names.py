"""Names of heroes and skins from the client's own tables and Vietnamese text -> out/hero-skins-vn.json.

    python -m aov.tables.hero_names            write the list, unless one edited by hand is there
    python -m aov.tables.hero_names --compare  compare it with the list that is there

Strings are keys of the language map: a hero's first one is its name; a skin row has the hero's name, then its own.
Skin ids count from zero as in the replay (table id = hero id * 100 + skin id).
"""
import json
import re
import struct
import sys
import zipfile

from aov import paths
from aov.tables.mses import table_rows

KEY = re.compile(rb"[0-9A-F]{16}_##")
MADE_BY = "aov.tables.hero_names"                       # a list without this mark was edited by hand and is never replaced
LANGUAGE = f"{paths.RESOURCES}/Languages/VN_Garena_VN/"


def members(prefix):
    """{name: data} of the decoded files whose path starts with prefix; the same name in both archives counts once."""
    found = {}
    for archive in (paths.DECODED_ZIP, paths.SMALL_ZIP):
        if archive.exists():
            with zipfile.ZipFile(archive) as z:
                found.update({n: z.read(n) for n in z.namelist() if n.startswith(prefix) and n not in found})
    if not found:
        raise FileNotFoundError(f"{prefix} is in neither archive of decoded files")
    return found


def language():
    """{key: text}; the incremental file is the newest and wins."""
    words = {}
    files = members(LANGUAGE)
    for name in sorted(files, key=lambda n: ("Incremental" in n, n)):
        for line in files[name].decode("utf-8-sig", "replace").splitlines():
            key, found, value = line.partition(" = ")
            if found:
                words[key.strip()] = value.strip()
    return words


def catalog():
    words, heroes = language(), {}
    say = lambda key: words.get(key.decode(), "")
    actor = f"{paths.RESOURCES}/Databin/Client/Actor/"
    rows = lambda name: table_rows(members(actor + name)[actor + name])
    for row in rows("hero.bytes"):
        key = KEY.search(row)
        heroes[struct.unpack_from("<I", row)[0]] = dict(name=say(key[0]) if key else "", skins={})
    for row in rows("heroSkin.bytes"):
        number, hero = struct.unpack_from("<2I", row)
        keys = KEY.findall(row)
        if hero in heroes and number // 100 == hero and len(keys) > 1:
            heroes[hero]["skins"][str(number - 100 * hero)] = dict(table_id=number, name=say(keys[1]), source="client")
    return dict(schema="aov-vn-hero-skins-v1", made_by=MADE_BY, resource_version=paths.RESOURCES.split("/")[1],
                heroes={str(k): heroes[k] for k in sorted(heroes) if heroes[k]["name"]})


def main():
    found = catalog()
    count = sum(len(h["skins"]) for h in found["heroes"].values())
    print(len(found["heroes"]), "heroes,", count, "skins")
    if "--compare" in sys.argv:
        known = json.loads(paths.SKIN_CATALOG.read_bytes())["heroes"]
        other = [(k, h["name"], found["heroes"].get(k, {}).get("name")) for k, h in known.items()
                 if h["name"] != found["heroes"].get(k, {}).get("name")]
        skins = [(k, s, v["name"], found["heroes"].get(k, {}).get("skins", {}).get(s, {}).get("name"))
                 for k, h in known.items() for s, v in h["skins"].items()]
        wrong = [r for r in skins if r[2] != r[3]]
        print(len(known), "known heroes, other name:", other)
        print(len(skins), "known skins, other name:", len(wrong), wrong[:12])
    elif paths.SKIN_CATALOG.exists() and json.loads(paths.SKIN_CATALOG.read_bytes()).get("made_by") != MADE_BY:
        print("kept the list edited by hand,", paths.SKIN_CATALOG)
    else:
        paths.SKIN_CATALOG.parent.mkdir(parents=True, exist_ok=True)
        paths.SKIN_CATALOG.write_text(json.dumps(found, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()

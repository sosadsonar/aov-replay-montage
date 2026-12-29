"""Skins that evolve: which body the game shows at the level the player wears.

Such a skin has one number and up to five levels (bSkinWakeLevel in the message that opens a recording). SkinWakeCondition lists what
each level brings; its feature of kind 20 names a row of ResComponentPrefabReplace with the model of the hero screen and of the match.
The rule is that of AwakeSkinHelper.GetAwakenReplacePrefab: the highest row below the level counts, a row of the very level only if
the player has switched that feature on.
"""
import functools
import re
import struct
import zipfile

from aov import paths

REPLACE = 20                    # RES_SKIN_WAKE_FEATURE_CONTENT_PREFAB_REPLACE
TOP = 5


def records(data):
    at = 140
    while at + 4 <= len(data):
        size, = struct.unpack_from("<I", data, at)
        if not 8 <= size <= len(data) - at - 4:
            return
        yield data[at + 4:at + 4 + size]
        at += 4 + size


def read(conditions, replacements):
    """{(hero, skin): [(level, number of the feature in it, model of the match or "")]} of the two tables."""
    models = {}
    for row in records(replacements):
        number, size = struct.unpack_from("<2I", row)                       # the model of the hero screen comes first
        length, = struct.unpack_from("<I", row, 8 + size)
        models[number] = row[12 + size:12 + size + length].rstrip(b"\0").decode()
    out = {}
    for row in records(conditions):
        _, hero, number = struct.unpack_from("<3I", row)
        for found in re.finditer(struct.pack("<H", REPLACE) + rb"(.)\0\0\0(\d+)\0", row, re.S):
            if found[1][0] == len(found[2]) + 1 and int(found[2]) in models:
                out.setdefault((hero, number - hero * 100), []).append((row[12], row[13], models[int(found[2])]))
    return out


@functools.lru_cache(1)
def table():
    wanted = {}
    for archive in (paths.DECODED_ZIP, paths.SMALL_ZIP):
        if archive.exists():
            with zipfile.ZipFile(archive) as files:
                for name in files.namelist():
                    if name.endswith(("/SkinWakeCondition.bytes", "/ResComponentPrefabReplace.bytes")):
                        wanted.setdefault(name.rsplit("/", 1)[-1], files.read(name))
    return read(wanted["SkinWakeCondition.bytes"], wanted["ResComponentPrefabReplace.bytes"]) if len(wanted) == 2 else {}


def body(rows, level, features=()):
    """The model worn instead of the skin's own, without its _LOD ending, or None."""
    reached = [row for row in rows if row[0] < level or row[0] == level and row[1] in features]
    return max(reached, key=lambda row: row[0])[2] or None if reached else None


def dressed(prefab, hero, skin, level, features=()):
    """Name of the battle prefab at this level: 11621_JingKe_AW1_LOD3 -> 11621_JingKe_04_LOD3."""
    other = level and body(table().get((hero, skin), ()), level, features)
    return other + prefab[prefab.rindex("_"):] if other else prefab


def worn(replay):
    """{actor id: (level, numbers of the features switched on)} of the players in an evolved skin."""
    try:
        from aov.replay.begin_load import decode             # not part of the public tools: there the first level is shown
    except ImportError:
        return {}
    out = {}
    for player in decode(replay)["stPlayerInfo"]["astCampPlayerInfo"]:
        hero = player["stPlayerInfo"]["astChoiceHero"][0]
        if hero["bSkinWakeLevel"]:
            mask = hero["ullSkinWakeFeatureMask"]
            out[player["stPlayerInfo"]["dwObjId"]] = hero["bSkinWakeLevel"], [n for n in range(64) if mask >> n & 1]
    return out

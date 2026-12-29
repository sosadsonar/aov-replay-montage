"""What a row of clips.json (aov.scene.export_match) tells; without numpy, for the app."""


def bodiless(row):
    """Heroes of a clip of clips.json that were only a cylinder. Older rows keep the reason where the model's name belongs."""
    return row["bodiless"] if "bodiless" in row else sorted(hero for hero, model in (row.get("models") or {}).items() if " " in (model or ""))


# Hero-screen models that are wrong when they play the battle: torn, turned round, without a weapon or with the scenery of the hero screen.
# Judged by eye beside the battle model, which is worn instead.
UNFIT = tuple(f"{number}_" for number in (
    "1061 1111 1121 1165 1166 11621 11622 1203 1211 1213 1217 1231 1291 1341 1363 13616 1415 1421 1429 14214 1521 1522 1523 1524 "
    "15219 1531 1541 1661 1731 1751 1755 1861 1862 1866 1911 1921 1961 5011 50123 5051 5141 51411 51815 5204 52016 5271 5272 52710 "
    "52713 5321 5371 5391 5431 5461 5631 5671 5771 5981").split())

BODIES = 7                                # goes up when bodies are made in another way
# 3: hero-screen models that are not worn any more, pets with a skeleton of their own, parts that clips switch: those in CHANGED
# 4: every hero-screen model that is worn: arms and legs with the twist bones of their own, bones of their own length
# 5: what a hero turns into wears the skin too: the horse of Volkath, the fox of Liliana. Those whose skin has such a model of its own are in TURNED
# 6: Flowborn has the sex and the clothes of the player; before, everyone was the woman of the start
# 7: and the colour of their skin
TURNED = tuple(f"{number}_" for number in (
    "1212 1214 1215 1217 1218 1219 1712 1713 1714 1715 1717 1718 1719 5102 5103 5104 5105 5106 5107 5108 5109 51010 51014 51015 51016 "
    "5232 5233 5234 5235 5237 5262 5263 5264 5265 5266 5267 5268 5269 52610 52611 52613 5292 5293 5294 5295 5296 5297 5298 5299 "
    "5433 5434 5435 5438 5439 54310 54311 5952 10621 11124 13216 15218 5373 52114").split())
CHANGED = tuple(f"{number}_" for number in (
    "14214 5771 1411 1701 1357 1269 1377 1594 1596 1678 1719 1897 5019 5387 5403 5459 5485 5486 5671 5672 5674 5932 5985 5993 5994 "
    "10619 10621 10813 10916 11120 11121 11123 11124 11216 11612 11620 11621 12314 12813 13117 13119 13317 13614 13616 14119 14121 "
    "14216 15016 15017 15218 15414 16713 19016 19112 19610 50119 50120 50614 52012 52017 52418 54212 54310").split())


def outdated(row):
    """Is this clip to be exported again: a hero had no body, or one that is made better now? Others stay, for what was rendered from them stays good."""
    made, models = row.get("bodies", 1), [m or "" for m in (row.get("models") or {}).values()]
    return bool(bodiless(row)) or made < 4 and any("_Show" in m for m in models) or made < 3 and any(m.startswith(CHANGED) for m in models) \
        or made < 5 and any(m.startswith(TURNED) for m in models) or made < 7 and any(m.startswith("Prefab_") for m in models)

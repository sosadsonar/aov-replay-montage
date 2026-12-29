"""The game's own pictures of heroes and skins: python -m aov.tables.pictures [--no-phone] [--missing] [--server]

The game keeps what it has shown in files/CDNImage on the phone. This copies the folder to the lab and writes
hero-pictures.json: {hero id: {number of the skin: {"head", "small", "label", "splash"}}}, files under input/CDNImage.
A file is called after the MD5 of its address. The table heroSkin names the picture of the head and the address of heads and
labels (the badge of a skin's rank) is known. That of the large pictures comes from the server, so these are found by
comparing them with the named skin art in ref/skins, and those of newer skins by their head, which is cut out of the large picture.
Only what the player has looked at in the game is on the phone: open a skin there once and copy again to get its splash.
--missing names the skins that lack a picture. --server gets heads and badges from the game's own server, where nearly all of them are.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
import functools
import hashlib
import json
import re
import struct
import unicodedata
import urllib.error
import urllib.request
import zipfile

import numpy as np

from aov import paths

FOLDER, KEPT, ART = paths.INPUT / "CDNImage", paths.OUT / "hero-pictures.json", paths.REF / "skins"
ADDRESS = "https://dl.ops.kgvn.garenanow.com/hok/VN/{}/{}"
TABLE, SHOP = "/Databin/Client/Actor/heroSkin.bytes", "HeroSkinShop.bytes"
PLACES = {"HeroHeadPath": "HeroHeadIcon", "SkinLabel": "SkinLabel"}     # folder of the server: folder on the phone
SPLASH = 1386, 852                       # the size of a splash; adverts, which show heroes too, come in others
ALIKE, AHEAD = .8, .1                     # how like a named picture a splash must be, and by how much more than the next one
POINTS, CLEAR, SAME = 12, .7, 60          # so many points of a head must lie in a splash as in the head, and in the next one at most this share of them, unless the two have that many in common


def file_name(folder, name):
    return hashlib.md5(ADDRESS.format(folder, name).encode()).hexdigest().upper()


def skin_rows(data):
    """[(hero, number of the skin, names of its pictures)] of heroSkin.bytes or HeroSkinShop.bytes."""
    at, out = 140, []
    while at + 4 <= len(data):
        size = struct.unpack_from("<I", data, at)[0]
        if not 8 <= size <= len(data) - at - 4:
            break
        row = data[at + 4:at + 4 + size]
        number, hero = struct.unpack_from("<2I", row)
        if 0 <= number - hero * 100 < 100:
            out.append((hero, number - hero * 100, [n.decode() for n in re.findall(rb"\w{2,60}\.(?:jpg|png)", row)]))
        at += 4 + size
    return out


def tables():
    """(rows of heroSkin, {(hero, skin): file of its badge} of the shop: many skins share one, such as T6limited.png)"""
    with zipfile.ZipFile(paths.DECODED_ZIP) as archive:
        shop = next(n for n in archive.namelist() if n.endswith("/" + SHOP))
        return skin_rows(archive.read(paths.RESOURCES + TABLE)), badges(skin_rows(archive.read(shop)))


def badges(rows):
    return {(hero, skin): name for hero, skin, names in rows for name in names[::-1] if name.endswith(".png")}


def label_names(hero, skin, shop):
    own = f"{hero * 100 + skin}.png"
    return [shop[hero, skin], own] if shop.get((hero, skin), own) != own else [own]


def head_names(hero, skin, names):
    return [n for n in names if re.fullmatch(rf"30{hero}{skin}(head|_)?\w*\.jpg", n) and not re.match(rf"30{hero}{skin}\d", n)]


def catalogue(rows, files, shop={}):
    """What is there of every skin. files: {name of a file: its path under CDNImage}, shop: badges()."""
    out = {}
    for hero, skin, names in rows:
        heads = head_names(hero, skin, names)
        wanted = {"head": [("HeroHeadPath", n) for n in heads if "head" not in n], "small": [("HeroHeadPath", n) for n in heads if "head" in n],
                  "label": [("SkinLabel", n) for n in label_names(hero, skin, shop)]}
        found = {kind: files[file_name(*n)] for kind, some in wanted.items() for n in some[::-1] if file_name(*n) in files}
        if found:
            out.setdefault(str(hero), {}).setdefault(str(skin), {}).update(found)
    return out


def plain(text, gap=" "):
    """The words without accents and signs, for names are written in many ways. gap="" for heroes: Eland'orr is Elando'rr."""
    text = "".join(c for c in unicodedata.normalize("NFD", text.casefold().replace("đ", "d")) if not unicodedata.combining(c))
    return gap.join(re.findall(r"[^\W_]+", text))


@functools.lru_cache(1)
def shelf():
    """({hero: [(number, name of the skin, file)]}, {id of a skin: file}) of the named art in ref/skins. Names are plain().

    A hero is found by the name and by the folder, for some rows have no name. Newer files on the website are called after the skin's id."""
    out, ids = {}, {}
    if (ART / "manifest.csv").exists():
        with (ART / "manifest.csv").open(encoding="utf-8-sig", newline="") as text:
            for row in csv.reader(text):
                files = sorted((ART / row[0]).glob(f"{int(row[2]):02d}_*")) if len(row) > 3 and row[2].isdigit() else []
                if not files:
                    continue
                for hero in {plain(row[0], ""), plain(row[1], "")} - {""}:
                    out.setdefault(hero, []).append((int(row[2]), plain(row[3]), files[0]))
                if len(row) > 6 and (number := re.search(r"/(\d{5})(?:-\d+)?\.\w+$", row[6])):
                    ids.setdefault(int(number[1]), files[0])
    return out, ids


def named(hero, skin, number=0):
    """The art of a hero's skin by its name, else by its id (hero * 100 + skin), or None. The first look has the hero's own name there."""
    heroes, ids = shelf()
    rows, name = heroes.get(plain(hero, ""), []), (skin or "").casefold().split(" (")[0].strip()
    if name in ("", "mặc định"):
        return rows[0][2] if rows else None
    name, whole = plain(name), plain(hero + name, "")
    return next((file for _, title, file in rows if name and (f" {title}".endswith(f" {name}") or title.replace(" ", "") == whole)), None) or ids.get(int(number))


def thumb(file):
    """A tiny copy to compare by, or None if it is no large picture."""
    from PIL import Image
    try:
        with Image.open(file) as picture:
            if picture.width < 600 or not 1.3 < picture.width / picture.height < 1.9:
                return None
            picture.draft("RGB", (400, 300))
            small = np.asarray(picture.convert("RGB").resize((32, 20)), float).ravel()
    except OSError:
        return None
    small -= small.mean()
    return small / max(np.linalg.norm(small), 1e-9)


def pairs(some, others):
    """[(index in some, index in others)] of pictures that are surely the same."""
    if not len(some) or not len(others):
        return []
    like = np.asarray(some) @ np.asarray(others).T
    best = like.argmax(axis=1)
    top = like[np.arange(len(like)), best]
    like[np.arange(len(like)), best] = -1
    return [(k, int(best[k])) for k in np.flatnonzero((top >= ALIKE) & (top - like.max(axis=1) >= AHEAD))]


def splashes(files):
    """{(hero id, skin): file} for the large pictures that match the named art of a skin."""
    from aov.replay.matches import catalog
    art = {}
    for hero, row in catalog().items():
        for skin, look in row.get("skins", {}).items():
            file = named(row.get("name", ""), "" if skin == "0" else look.get("name") or "?", int(hero) * 100 + int(skin))
            if file:
                art.setdefault(file, (hero, skin))
    with ThreadPoolExecutor() as pool:
        large = [(f, t) for f, t in zip(files, pool.map(lambda f: thumb(FOLDER / f), files)) if t is not None]
        known = [(f, t) for f, t in zip(art, pool.map(thumb, art)) if t is not None]
    found = pairs([t for _, t in large], [t for _, t in known])
    return {art[known[b][0]]: large[a][0] for a, b in found}


def points(file):
    """What OpenCV recognises a picture by: ([(x, y)], what is there)."""
    import cv2
    picture = cv2.imdecode(np.fromfile(str(file), np.uint8), cv2.IMREAD_GRAYSCALE)
    where, what = cv2.SIFT_create(2500).detectAndCompute(picture, None) if picture is not None else ((), None)
    return np.float32([p.pt for p in where]).reshape(-1, 2), what


def common(head, splash):
    """How many points of a head are in the splash where they belong: the head is a part of it, larger or smaller but never turned."""
    import cv2
    if any(what is None or len(what) < 4 for _, what in (head, splash)):
        return 0
    near = [p[0] for p in cv2.BFMatcher().knnMatch(head[1], splash[1], k=2) if p[0].distance < .75 * p[1].distance]
    if len(near) < 4:
        return 0
    way, inside = cv2.estimateAffinePartial2D(head[0][[m.queryIdx for m in near]], splash[0][[m.trainIdx for m in near]], ransacReprojThreshold=4)
    if way is None or not .15 < np.hypot(way[0, 0], way[1, 0]) < 4 or abs(np.arctan2(way[1, 0], way[0, 0])) > .14:
        return 0
    return int(inside.sum())


def by_head(heads, larges):
    """{(hero, skin): file}: the large picture each head was cut out of. heads: {(hero, skin): file}; those that fit two pictures or none are left out."""
    try:
        import cv2
    except ImportError:
        return {}
    with ThreadPoolExecutor() as pool:
        known = [(file, there) for file, there in zip(larges, pool.map(points, larges)) if there[1] is not None]
        if not heads or not known:
            return {}
        search = cv2.FlannBasedMatcher({"algorithm": 1, "trees": 4}, {"checks": 48})
        search.add([there[1] for _, there in known])
        search.train()

        def find(head):
            """[(how much is common, which picture)], the best first, of the few that share anything."""
            here = points(head)
            if here[1] is None:
                return []
            votes = Counter(m.imgIdx for some in search.knnMatch(here[1], k=4) for m in some)
            return sorted(((common(here, known[n][1]), -n) for n, _ in votes.most_common(6)), reverse=True)
        found = dict(zip(heads, map(find, heads.values())))
    owner = {}
    for key, rows in found.items():
        if not rows or rows[0][0] < POINTS:
            continue
        (count, best), *others = rows
        best = -best
        twins = [-n for much, n in others if much > CLEAR * count and common(known[-n][1], known[best][1]) >= SAME]
        if any(much > CLEAR * count and -n not in twins for much, n in others):
            continue                                     # fits another one too
        best = max([best, *twins], key=lambda n: float(np.ptp(known[n][1][0], axis=0)[0]))        # the same picture is there in two sizes
        if best not in owner or count > owner[best][0]:  # two skins cannot share a picture: the better one has it
            owner[best] = count, key
    return {key: known[n][0] for n, (_, key) in owner.items()}


def size_of(file):
    from PIL import Image
    try:
        with Image.open(file) as picture:
            return picture.size
    except OSError:
        return None


def newer(out, files, skins):
    """{(hero, skin): file}: large pictures of skins that ref/skins has no name for yet. skins: {(hero, skin): (names)}, see missing()."""
    taken = {row["splash"] for hero in out.values() for row in hero.values() if "splash" in row}
    heads = {}
    for (hero, skin), (name, look) in skins.items():
        row = out.get(str(hero), {}).get(str(skin), {})
        if "splash" not in row and ("head" in row or "small" in row) and not named(name, "" if not skin else look, hero * 100 + skin):
            heads[str(hero), str(skin)] = FOLDER / row.get("head", row.get("small"))
    larges = [FOLDER / f for f in files if f not in taken and size_of(FOLDER / f) == SPLASH]
    return {key: str(file.relative_to(FOLDER)) for key, file in by_head(heads, larges).items()}


def lacking(rows, kept, skins, shop={}):
    """{(hero, skin): {"head" or "label": [(folder, name) on the server]}} of what these skins (a set of (hero, skin)) lack. A first look has no badge."""
    out = {}
    for hero, skin, names in rows:
        there = kept.get(str(hero), {}).get(str(skin), {})
        if (hero, skin) not in skins:
            continue
        if not {"head", "small"} & set(there):
            out.setdefault((hero, skin), {})["head"] = [("HeroHeadPath", n) for n in head_names(hero, skin, names)]
        if skin and "label" not in there:
            out.setdefault((hero, skin), {})["label"] = [("SkinLabel", n) for n in label_names(hero, skin, shop)]
    return out


def all_skins():
    from aov.replay.matches import catalog
    return {(int(hero), int(skin)): (row.get("name", ""), look.get("name") or "-") for hero, row in catalog().items() for skin, look in row.get("skins", {}).items()}


def missing(kept):
    skins = all_skins()
    rows, shop = tables()
    return lacking(rows, kept, skins, shop), skins


def download(place):
    """A (folder, name) of the game's server into the folder where the game keeps it: 1, or 0 if the server has none."""
    file = FOLDER / PLACES[place[0]] / file_name(*place)
    try:
        with urllib.request.urlopen(ADDRESS.format(*place), timeout=20) as answer:
            data = answer.read()
    except urllib.error.HTTPError as error:
        if error.code in (403, 404):
            return 0
        raise
    if not data.startswith((b"\xff\xd8", b"\x89PNG", b"RIFF")):
        return 0
    file.parent.mkdir(parents=True, exist_ok=True)
    part = file.with_suffix(".part")
    part.write_bytes(data)
    part.replace(file)
    return 1


def tell(kept):
    gaps, skins = missing(kept)
    lacks = {key: list(row) for key, row in gaps.items()}
    for (hero, skin), (name, look) in skins.items():
        if "splash" not in kept.get(str(hero), {}).get(str(skin), {}) and not named(name, "" if not skin else look, hero * 100 + skin):
            lacks.setdefault((hero, skin), []).append("large")
    count = {kind: sum(kind in row for row in lacks.values()) for kind in ("head", "label", "large")}
    print(f"of {len(skins)} skins, without a head: {count['head']}, a badge: {count['label']}, a large picture: {count['large']}")
    for hero, skin in sorted(lacks):
        print(f"  {hero}:{skin}  {', '.join(skins[hero, skin])}: {', '.join(lacks[hero, skin])}")


def write():
    files = {f.name: str(f.relative_to(FOLDER)) for f in FOLDER.rglob("*") if f.is_file()}
    rows, shop = tables()
    out = catalogue(rows, files, shop)
    for (hero, skin), file in splashes([f for f in files.values() if "/" not in f]).items():
        out.setdefault(hero, {}).setdefault(skin, {})["splash"] = file
    for (hero, skin), file in newer(out, [f for f in files.values() if "/" not in f], all_skins()).items():
        out[hero][skin]["splash"] = file
    KEPT.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    kinds = {kind: sum(kind in skin for hero in out.values() for skin in hero.values()) for kind in ("head", "small", "label", "splash")}
    print(f"pictures: {len(files)} files, {len(out)} heroes; " + ", ".join(f"{kind} {n}" for kind, n in kinds.items()))
    return out


def fetch():
    """Copy what is new on the phone; True if the list has to be written again."""
    from aov.core import device
    there = device.shell(f"ls -d {paths.GAME_FILES}/CDNImage 2>/dev/null || true").strip()
    return bool(there and device.sync(paths.GAME_FILES, paths.INPUT, ["CDNImage"]))


def refresh(phone=True):
    """After a copy, or when there is no list yet. The picture list is no reason to fail for what comes with it."""
    changed = phone and fetch()
    if FOLDER.is_dir() and paths.DECODED_ZIP.exists() and (changed or not KEPT.exists()):
        write()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--no-phone", action="store_true", help="only write the list again")
    parser.add_argument("--missing", action="store_true", help="name the skins that lack a head, a badge or a large picture")
    parser.add_argument("--server", action="store_true", help="get missing heads and badges from the game's server")
    args = parser.parse_args()
    if not args.no_phone:
        fetch()
    kept = write()
    if args.server:
        wanted = sorted({place for row in missing(kept)[0].values() for places in row.values() for place in places})     # skins can share one
        with ThreadPoolExecutor(8) as pool:
            print(f"server: {sum(pool.map(download, wanted))} of {len(wanted)} pictures")
        kept = write()
    if args.missing or args.server:
        tell(kept)


if __name__ == "__main__":
    main()

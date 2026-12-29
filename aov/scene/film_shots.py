"""Shots to start from for the fights of a match: which moments, from where, in which light. Everything can be changed afterwards.

    python -m aov.scene.export_match <match> --list                         the fights and their numbers
    python -m aov.scene.film_shots <match> 30 33 -o film.json               a film.json with the shots of these fights, one fight after the other
        [--kind solo|combo|team]      the way it is filmed (default: one against one; two kills or all by one hero; more)     [--hero Errol]     whose film it is
        [--pace calm|usual|quick]     [--variant 2]     longer or shorter shots; another choice
    python -m aov.scene.film_shots --kinds [--json]                         the ready-made shots (film_recipes.json)

A shot needs the 3D scene of its fight; the command says how to export those that are missing. Then: python -m aov.scene.film film.json draft
"""
import argparse
import copy
import json
import math
from pathlib import Path
import random
import sys

from aov.core import words
from aov.replay.fights import weight
from aov.scene.project import stamped

RECIPES = Path(__file__).with_name("film_recipes.json")
CALM = {"kill": "blow", "above": "clash"}   # what these shots are called when nobody fell
HIGH = 45                                 # degrees from above from which on a shot shows health bars
LEAST, EDGE = .7, .5                      # seconds a shot must have; seconds kept free at the ends of a clip for transitions
LEAD, SHORT, IDLE, MOST = 1.1, 2.6, 3.2, 9.0          # seconds before the first blow; before a kill at least; without a blow until the film jumps; before a kill at most
AFTER, REST, EARLY = 3.4, .9, .15         # seconds shown after the last kill, after the last blow before a jump; how long before a blow a cut falls
CUT = .75                                 # what a cut costs: a new shot has to show something better
PACES = {"calm": 1.6, "usual": 1.0, "quick": .65}     # how long shots like to be


def recipes():
    return json.loads(RECIPES.read_text(encoding="utf-8"))


def beats(fight, kills, alone):
    """[(second, how much happens, who does it, to whom or None, what: "hero", "ult", "foe", "other" or "kill")] in their order. alone: only what the two do to each other."""
    main, out = {k["by"] for k in kills}, []
    foes = {k["who"] for k in kills}
    for when, by, slot, whom, lost in fight.get("acts") or [[k["at"], k["by"], 1, k["who"], .3] for k in fight.get("blows", ())]:
        if alone and (by not in main | foes or whom is not None and whom not in main | foes or slot == 0 and whom is None):
            continue
        out.append((when, weight(slot, lost) * (1.3 if by in main else 1), by, whom, "ult" if slot == 3 and by in main else "hero" if by in main else "foe" if by in foes else "other"))
    return sorted([*out, *((k["at"], 3.0, k["by"], k["who"], "kill") for k in kills)])


def scenes(rows, kills, window):
    """[(from, to)] in which something happens: back from each kill as long as the blows follow one another. Where nothing does for a while, the film jumps."""
    low, high, first, last = window[0] + EDGE, window[1] - EDGE, kills[0]["at"], kills[-1]["at"]
    busy = [r[0] for r in rows if r[1] >= .3 and r[0] <= last]
    out, end = [], min(high, last + AFTER)
    for when, before in zip(busy[::-1], [*busy[::-1][1:], None]):
        done = when <= first and (before is None or first - before > MOST)
        if done or before is None or when - before > IDLE:
            start = max(low, min(when - LEAD, first - SHORT if when <= first else when))
            if end - start >= LEAST:
                out.insert(0, (start, end))
            if done or before is None:
                break
            end = min(before + REST, start)
    return out


def plan(fight, kills, ready, kind, alone, window, pace="usual", variant=0):
    """[(name, start, end, kill it leads to)]: which shot from when to when. Cuts fall just before a skill or a blow; every shot gets what it shows best; two that would look
    alike do not follow each other. variant: other choices that are nearly as good; the same number always makes the same film."""
    rows, likes, quick = beats(fight, kills, alone), ready["kinds"][kind]["likes"], PACES[pace]
    strong, out, last_ = [r for r in rows if r[1] >= .3], [], kills[-1]["at"]
    first = {n: s["camera"][0] for n, s in ready["shots"].items()}
    taste = {(n, k): random.Random(f"{variant} {n} {k}").uniform(-.4, .4) if variant else 0.0 for n in first for k in range(40)}

    def fits(name, a, b, begins, ends):
        """How well a shot shows what happens from a to b."""
        shows, inside = ready["shots"][name]["shows"], [r for r in strong if a <= r[0] < b and r[0] <= last_]
        if not inside:
            what = shows["after"] if a > last_ else shows["begin"] if begins else shows["calm"]
        else:
            fallen, crowd = sum(r[4] == "kill" for r in inside), len({h for r in inside for h in r[2:4] if h is not None})
            what = sum(r[1] * shows.get("kills" if r[4] == "kill" and fallen > 1 else "foe" if r[4] == "other" else r[4], 0) for r in inside) / sum(r[1] for r in inside)
            what = .7 * what + .3 * shows.get("many", 0) if crowd > 2 else what
            if begins and b - inside[0][0] < .6:
                what = max(what, shows["begin"])
        long = ready["shots"][name]["long"] * quick
        return what + likes.get(name, 0) * (what > .3) - 1.1 * math.log((b - a) / long) ** 2

    for n, (start, end) in enumerate(scenes(rows, kills, window)):
        marks = {start: 0.0, end: 0.0}
        for r in strong:
            if start + LEAST < r[0] - EARLY < end - LEAST and r[0] <= last_:
                marks[round(r[0] - EARLY, 2)] = min(.35, .3 * r[1])
        for k in range(1, int((end - start) / .4)):
            marks.setdefault(round(start + k * .4, 2), -.25)
        if start < last_ + .7 < end:
            marks.update({round(last_ + v, 2): .3 for v in (.8, .95, 1.1) if last_ + v < end - LEAST})
        cuts = [c for c in sorted(marks) if c in (start, end) or not any(k["at"] - .5 < c < k["at"] + .6 for k in kills)]
        best = {start: [(0.0, ())]}                      # cut -> the best rows of shots up to it
        for j, b in enumerate(cuts[1:], 1):
            found = []
            for a in cuts[:j]:
                if not LEAST <= b - a <= 9 or a not in best:
                    continue
                if a < last_ < b and b == end and b - last_ > 1.6:
                    continue                             # what follows the last kill is a shot of its own
                for name in first:
                    own = fits(name, a, b, n == 0 and a == start, b == end) + marks[a] - CUT
                    for score, before in best[a]:
                        found.append((score + own + taste[name, len(before) % 40] + follows([*(r[0] for r in out[-2:]), *(r[0] for r in before)], name, first), (*before, (name, a, b))))
            if found:
                best[b] = sorted(found, key=lambda r: -r[0])[:14]
        if end in best:
            out += best[end][0][1]
    return [(name, round(a, 2), round(b, 2), next((k for k in kills if k["at"] >= a), kills[-1])) for name, a, b in out]


def follows(before, name, first):
    """What it costs or gains that this shot comes after those: another look is good, the same one again is no cut."""
    if not before:
        return 0.0
    one, two = first[before[-1]], first[name]
    high = one["pitch"] >= HIGH, two["pitch"] >= HIGH
    if before[-1] == name:
        costs = 3.0
    elif all(high):
        costs = .5 if max(one["distance"], two["distance"]) / min(one["distance"], two["distance"]) >= 1.5 else 2.0
    elif any(high):
        costs = -.1
    else:
        turn = abs((one["yaw"] - two["yaw"] + 180) % 360 - 180)
        costs = (1.5 if turn < 30 else .5 if turn < 60 else .1) if one["on"][0] == two["on"][0] else .1
    return -costs - .3 * before[:-1].count(name)


def shots(fight, names, clip, kind=None, hero=None, ready=None, window=None, pace="usual", variant=0):
    """The shots of one fight. fight: a row of fights(), names: heroes by roster index; hero: a name, to follow its kills only; window: what its clip really holds.
    "aim": [] asks aim.py to look for a place where nothing hides the heroes."""
    from aov.scene.film_script import cast
    ready, out = ready or recipes(), []
    kills = [k for k in fight["kills"] or fight.get("blows", ()) if k["by"] is not None and (hero is None or names[k["by"]] == hero)]
    if not kills:
        raise ValueError(f"{hero or 'nobody'} does nothing in this fight")
    alone = fight.get("kind", "solo" if len(kills) == 1 else "") == "solo"             # one against one, whoever else falls elsewhere
    kind = kind or ("solo" if alone else "combo" if len(kills) <= 2 or len({k["by"] for k in kills}) == 1 else "team")
    if kind not in ready["kinds"]:
        raise ValueError(f"no kind {kind}; there are {', '.join(ready['kinds'])}")
    if pace not in PACES:
        raise ValueError(f"no pace {pace}; there are {', '.join(PACES)}")
    for name, a, b, kill in plan(fight, kills, ready, kind, alone, window or (fight["start"], fight["end"]), pace, variant):
        shot, roles = copy.deepcopy(ready["shots"][name]), {"hero": names[kill["by"]], "foe": names[kill["who"]]}
        first, last = cast(shot["camera"], roles)
        name = name if fight["kills"] else CALM.get(name, name)
        one = {"name": name, "clip": clip, "span": [a, b], "purpose": words.read("en")[f"shot.{name}"], "camera": [{"at": a, **first}, {"at": b, **last}], "unreal": dict(ready["light"][shot["light"]]), "aim": []}
        one.update({k: shot[k] for k in ("strikes", "raw") if k in shot})
        hits = [[k["at"], names[k["who"]]] for k in fight["kills"] if a <= k["at"] <= b and names[k["who"]] in first["on"]]
        out.append({**one, **({"hits": hits} if hits else {})})
    return out


def angle(name, hero, foe=None, ready=None):
    """(first, last, light) of a ready-made angle: two camera rows without "at", and the light that suits it.
    One hero is looked at, the yaw counted from the way that hero looks, or both, as the map lies or ("toward") counted from the line between them."""
    ready = ready or recipes()
    if name not in ready["angles"]:
        raise ValueError(f"no angle {name}; there are {', '.join(ready['angles'])}")
    one = ready["angles"][name]
    whom = {"on": [hero], "facing": True} if one["alone"] or one.get("toward") and not foe else {"on": [hero, foe] if foe else [hero], **({"toward": foe} if one.get("toward") else {})}
    return {**whom, **one["from"]}, {**whom, **one["to"]}, dict(ready["light"][one["light"]])


def film(match, told, numbers, kind=None, hero=None, pace="usual", variant=0):
    """film.json of these fights; told: what export_match --list --json says."""
    names, ready, out = [h["name"] for h in told["heroes"]], recipes(), []
    for number in numbers:
        fight = next((f for f in told["fights"] if f["number"] == number), None)
        if fight is None:
            raise ValueError(f"no fight {number}; there are 1 to {len(told['fights'])}")
        held = next(((c["start"], c["end"]) for c in told.get("clips", ()) if c["name"] == fight["clip"] and c.get("end")), None)       # exported before, perhaps shorter
        out += [{**s, "fight": number} for s in shots(fight, names, fight["clip"], kind, hero, ready, held, pace, variant)]
    for n, shot in enumerate(out, 1):
        shot["name"] = f"{n:0{len(str(len(out)))}d}-{shot['name']}"
    first = next(f for f in told["fights"] if f["number"] == numbers[0])
    star = hero or names[first["main"]]
    foe = next((names[k["who"]] for k in first["kills"] or first["blows"] if k["by"] is not None and names[k["by"]] == star), None)
    bars = [s["span"] for s in out if min(r.get("pitch", 55) for r in s["camera"]) >= HIGH]        # health bars only where the game's own view shows them
    return stamped({"title": f"{star}-{'-'.join(map(str, numbers))}", "engine": "unreal", "plan": {"pace": pace, "variant": variant}, "cast": {"hero": star, **({"foe": foe} if foe else {})}, "folder": told["folder"], "match": str(match),
            "size": [1920, 1080], "fps": 30, "reach": 40, "unreal_look": ready["look"], "raw": {"handles": EDGE - .05}, "draft_step": 10, **({"bars": {"when": bars}} if bars else {}), "shots": out})


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("match", nargs="?")
    parser.add_argument("fights", nargs="*", type=int)
    parser.add_argument("--kind")
    parser.add_argument("--hero")
    parser.add_argument("--pace", choices=list(PACES), default="usual", help="how long the shots are")
    parser.add_argument("--variant", type=int, default=0, help="another number is another choice")
    parser.add_argument("--kinds", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("-o", "--out", type=Path)
    args = parser.parse_args()
    if args.kinds:
        ready = recipes()
        if args.json:
            return print(json.dumps(ready, ensure_ascii=False))
        print("angles: " + ", ".join(ready["angles"]))
        for name, shot in ready["shots"].items():
            print(f"{name:7s} about {shot['long']} s; best for " + ", ".join(k for k, v in shot["shows"].items() if v >= .7))
        return print("kinds: " + ", ".join(ready["kinds"]))
    if not args.match or not args.fights:
        parser.error("name a match and the numbers of its fights")
    from aov.scene.export_match import listing
    try:
        told = listing(args.match)
        made = film(args.match, told, args.fights, args.kind, args.hero, args.pace, args.variant)
    except (ValueError, OSError, KeyError) as problem:
        parser.exit(1, f"{parser.prog}: {problem}\n")
    text = json.dumps(made, ensure_ascii=False, indent=1)
    if args.out:
        with args.out.open("x", encoding="utf-8") as file:                       # never writes over somebody's film
            file.write(text + "\n")
    else:
        print(text)
    missing = [f["number"] for f in told["fights"] if f["number"] in args.fights and not (Path(told["folder"]) / f"{f['clip']}.glb").exists()]
    if missing:
        print(f"first: python -m aov.scene.export_match {args.match} --fights {' '.join(map(str, missing))} --format glb", file=sys.stderr)


if __name__ == "__main__":
    main()

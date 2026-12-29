"""The fights of a match: kills that belong together by time and place, and clashes in which nobody fell.

    python -m aov.scene.export_match <match> --list --json      prints them with everything else an interface needs
A kill belongs to the fight of an earlier one when less than GAP seconds lie between them and less than NEAR metres, or when the game counts both
as one multi-kill. Kills at two ends of the map are therefore two fights, even in the same second.
Who took part is read from the blows: an attack or skill at a hero of the other team, who then lost health. Blows less than PAUSE seconds and CLOSE metres
apart are one clash. A clash without a kill counts when everybody in it lost BARS whole health bars together.
"""
import numpy as np

from aov.replay import multi_kill
from aov.replay.replay_motion import TICK

GAP, NEAR = 10.0, 32.0                    # seconds, metres (a lane is about 100 m long)
BEFORE, AFTER = 7.0, 4.0                  # seconds shown around the first and the last kill
ALONE = 3.6, 10.5                         # one against one: this long before its first blow, but never longer before the kill than this
REACH, PAUSE, CLOSE = 12.0, 5.0, 18.0     # metres of a skill, seconds, metres
BARS, BETWEEN = 1.0, 2.5
SPENT = 2.0                               # seconds after the last blow in which a skill still takes health
FORMAT = 6                                # of what export_match --list --json says; kept lists of another one are asked for again


def runs(kills):
    """[[number of the kill, ...]] of kills by one hero in a row, as the game counts them; a single kill is a run of one."""
    out, last = [], {}
    for n, (when, killer, _) in enumerate(kills):
        if killer is None:
            continue
        run = last.get(killer)
        if run is None or not multi_kill.goes_on(len(run), when - kills[run[-1]][0]):
            run = last[killer] = []
            out.append(run)
        run.append(n)
    return out


def group(kills, places):
    """[[number of the kill, ...]] in the order of the first kill. places: [x, z] of every victim."""
    home = list(range(len(kills)))

    def top(n):
        while home[n] != n:
            n = home[n]
        return n
    for b, (when, _, _) in enumerate(kills):
        for a in range(b):
            if when - kills[a][0] < GAP and sum((p - q) ** 2 for p, q in zip(places[a], places[b])) ** .5 < NEAR:
                home[max(top(a), top(b))] = min(top(a), top(b))
    for run in runs(kills):
        for a, b in zip(run, run[1:]):
            home[max(top(a), top(b))] = min(top(a), top(b))
    found = {}
    for n in range(len(kills)):
        found.setdefault(top(n), []).append(n)
    return list(found.values())


def blows(track, roster):
    """[(seconds, attacker, victim, share of the victim's health lost)] between heroes of the two teams: a basic attack or skill aimed at a hero, or a skill
    used within REACH metres of one, after which that hero lost health. Health lost to others in the same second is not told apart."""
    hp, camp, out, wait = track.hp.astype(float), [p["bCamp"] for p in roster], [], round(1 / TICK)
    lost = np.zeros_like(hp)
    lost[1:] = np.maximum(0, hp[:-1] - hp[1:]) / np.maximum(track.max_hp[1:], 1)
    for a, casts in enumerate(track.casts):
        for cast in casts:
            if cast["slot"] not in (0, 1, 2, 3):          # Heal, Punish, the way home
                continue
            tick, aimed = min(cast["frame"], track.last), track.index.get(cast["target"])
            foes = [aimed] if aimed is not None and camp[aimed] != camp[a] else [b for b in range(len(roster)) if camp[b] != camp[a]] if cast["slot"] else []
            for b in foes:
                if b == aimed or np.hypot(*(track.position[tick, b] - track.position[tick, a])) <= REACH:
                    hurt = float(lost[tick:tick + wait, b].sum())
                    if hurt >= .01:
                        out.append((tick * TICK, a, b, hurt))
    return sorted(out), lost


def clashes(track, roster):
    """[{from, to, who, lost, blows}]: blows that belong together by time and place. lost: in whole health bars, of everybody in it."""
    rows, lost = blows(track, roster)
    home, spots = list(range(len(rows))), [track.position[int(t / TICK), b] for t, _, b, _ in rows]

    def top(n):
        while home[n] != n:
            home[n] = home[home[n]]
            n = home[n]
        return n
    for j, (when, *_) in enumerate(rows):
        for i in range(j - 1, -1, -1):
            if when - rows[i][0] > PAUSE:
                break
            if np.hypot(*(spots[i] - spots[j])) < CLOSE:
                home[top(j)] = top(i)
    found = {}
    for n in range(len(rows)):
        found.setdefault(top(n), []).append(rows[n])
    out = []
    for some in found.values():
        a, b, who = some[0][0], some[-1][0], sorted({h for _, x, y, _ in some for h in (x, y)})
        out.append({"from": a, "to": b, "who": who, "blows": some, "lost": float(lost[int(a / TICK):int(b / TICK) + round(1 / TICK)][:, who].sum())})
    return out


def kind(people):
    """solo: one against one; team: at least three on both sides; small: all between."""
    return "solo" if sorted(people) == [1, 1] else "team" if min(people) >= 3 else "small"


def sides(who, main, roster):
    """[heroes of the team of main, of the other]"""
    ours = sum(roster[h]["bCamp"] == roster[main]["bCamp"] for h in who)
    return [ours, len(who) - ours]


def heaviest(some, most):
    """The hardest blows of a clash, not two of them within BETWEEN seconds, in their order."""
    out = []
    for row in sorted(some, key=lambda r: -r[3]):
        if len(out) < most and all(abs(row[0] - r[0]) >= BETWEEN for r in out):
            out.append(row)
    return sorted(out)


def acts(track, fight, rows):
    """[[seconds, hero, slot, hero hit hardest or None, health lost by all it hit]] of everybody in a fight, in their order: every skill (slot 1 to 3; 3 is the strongest one),
    and basic attacks (0) that took health. rows: what blows() found in the match."""
    hit, out = {}, []
    for when, a, b, hurt in rows:
        if fight["start"] <= when <= fight["end"]:
            hit.setdefault((round(when, 3), a), []).append((hurt, b))
    for hero in fight["who"]:
        for cast in track.casts[hero]:
            when = cast["frame"] * TICK
            if fight["start"] <= when <= fight["end"] and cast["slot"] in (0, 1, 2, 3):
                found = hit.get((round(when, 3), hero), [])
                if cast["slot"] or found:
                    out.append([round(when, 2), hero, cast["slot"], max(found)[1] if found else None, round(sum(h for h, _ in found), 3)])
    return sorted(out, key=lambda r: r[:3])


def spells(track, fight):
    """[[seconds, hero, skill]]: the spell each hero chose before the match, such as Flash (80115). They are kept apart from the acts, which say how fierce a fight was."""
    return sorted([round(c["frame"] * TICK, 2), hero, c["skill"]] for hero in fight["who"] for c in track.casts[hero] if c["slot"] == 5 and fight["start"] <= c["frame"] * TICK <= fight["end"])


def weight(slot, lost):
    """How much an act counts: a skill more than an attack, the strongest one more than the others, and all the more with the share of health it took."""
    return (1.0 if slot == 3 else .45 if slot else .12) + min(1.0, 2 * lost)


def heat(fight):
    """How fierce a fight was: about 3 for one against one without much ado, about 85 for ten who use everything they have."""
    return round(2 * len(fight["kills"]) + sum(weight(slot, lost) for _, _, slot, _, lost in fight.get("acts", ())), 1)


def fights(track, roster):
    """[{began, start, end, kind, people, who, main, multi, score, kills, blows, low, acts, spells}]; heroes are roster indices. First those with kills, then those in which nobody
    fell, each in the order of time: so the number of a fight with kills does not depend on the others.
    began: the first blow between the two of the first kill, None when none was seen.  who: everybody who hit or was hit; people: how many of them on the side of main, on the other. score: kills of the same two sides.
    main: who has the longest run of kills, else the most; without kills who hit hardest. multi: {"by", "count", "from", "to"} of a run of two or more.
    blows: like kills, the hardest blows of a fight in which nobody fell. low: [[hero, share of the health that was left]] of everybody in such a fight, the lowest first."""
    kills, length = track.kills(), track.last * TICK
    places = [[round(float(v), 2) for v in track.position[min(int(when / TICK), track.last), victim]] for when, _, victim in kills]
    streaks, out, met = runs(kills), [], clashes(track, roster)
    theirs = [[c for c in met if c["from"] - 1 <= when <= c["to"] + 3 and victim in c["who"]] for when, _, victim in kills]
    for numbers in group(kills, places):
        rows = [kills[n] for n in numbers]
        best = max((r for r in streaks if r[0] in numbers), key=len, default=[])
        multi = {"by": kills[best[0]][1], "count": len(best), "from": round(kills[best[0]][0], 2), "to": round(kills[best[-1]][0], 2)} if len(best) > 1 else None
        killers = [k for _, k, _ in rows if k is not None]
        main = multi["by"] if multi else max(killers, key=killers.count) if killers else None
        ours = sum(k is not None and main is not None and roster[k]["bCamp"] == roster[main]["bCamp"] for _, k, _ in rows)
        who = sorted({h for _, k, v in rows for h in (k, v) if h is not None} | {h for n in numbers for c in theirs[n] for h in c["who"]})
        people = sides(who, main, roster) if main is not None else sides(who, rows[0][2], roster)[::-1]
        met_ = [r[0] for n in numbers for c in theirs[n] for r in c["blows"] if {r[1], r[2]} == {rows[0][1], rows[0][2]} and r[0] <= rows[0][0]]
        began = min(met_, default=None)
        before = BEFORE if began is None or kind(people) != "solo" else min(max(BEFORE, rows[0][0] - began + ALONE[0]), ALONE[1])
        out.append({"began": None if began is None else round(began, 2), "start": round(max(0.0, rows[0][0] - before), 2), "end": round(min(length, rows[-1][0] + AFTER), 2), "kind": kind(people), "people": people, "who": who, "main": main, "multi": multi,
                    "score": [ours, len(rows) - ours], "kills": [{"at": round(when, 2), "by": k, "who": v, "place": places[n]} for n, (when, k, v) in zip(numbers, rows)], "blows": [], "low": []})
    out.sort(key=lambda f: f["start"])
    deadly, calm = [c for some in theirs for c in some], []
    for c in met:
        inside = any(c["from"] < f["end"] and c["to"] > f["start"] and len({*c["who"]} & {*f["who"]}) > 1 for f in out)
        if c["lost"] < BARS or inside or any(c is d for d in deadly):
            continue
        dealt = {h: sum(r[3] for r in c["blows"] if r[1] == h) for h in c["who"]}
        main = max(dealt, key=dealt.get)
        people = sides(c["who"], main, roster)
        left = (track.hp / np.maximum(track.max_hp, 1))[int(c["from"] / TICK):int((c["to"] + SPENT) / TICK) + 1].min(axis=0)
        hard = heaviest(c["blows"], 1 if sum(people) == 2 else 3)
        calm.append({"began": round(c["from"], 2), "start": round(max(0.0, min(c["from"] if kind(people) != "solo" else max(c["from"] - ALONE[0], hard[0][0] - ALONE[1]), hard[0][0] - BEFORE)), 2), "end": round(min(length, max(c["to"], hard[-1][0] + AFTER)), 2), "kind": kind(people), "people": people,
                     "who": c["who"], "main": main, "multi": None, "score": [0, 0], "kills": [], "low": sorted(([h, round(float(left[h]), 4)] for h in c["who"]), key=lambda r: r[1]),
                     "blows": [{"at": round(t, 2), "by": a, "who": b, "place": [round(float(v), 2) for v in track.position[int(t / TICK), b]]} for t, a, b, _ in hard]})
    out += sorted(calm, key=lambda f: f["start"])
    rows = blows(track, roster)[0]
    for fight in out:
        fight["acts"], fight["spells"] = acts(track, fight, rows), spells(track, fight)
    return out

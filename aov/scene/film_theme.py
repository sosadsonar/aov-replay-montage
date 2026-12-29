"""The theme of a film: a color that starts at a spot of the map, spreads over the ground and goes again, and the light that goes with it.

In film.json:

    "theme": {
      "use": "frost",                               a row of THEMES, or leave it out and write "look" and "ground" yourself
      "from": {"hero": "Errol", "at": 806.7},       where it starts: a hero at a match second, or [x, y] in metres of the map
      "arc": [["1-hero", 0, 0], ["3-duel", 0.5, 9], ["5-kill", 1, 22], ["6-after", 1, 40], ["6-after:end", 0, 40]]
    }

arc: [shot, how much 0..1, how far in metres]; "name" is the start of the shot, "name:end" its end, "name:0.4" a part of it. Between two rows the values
glide, in seconds of the film. No row before the first or after the last: the value of that row stays. "theme": false in a shot leaves it as it is;
"theme": "frost" in a shot gives it that theme at full strength, with or without one for the film.

Only values that are numbers or colors glide ("sun", "fog_colour"); "exposure" is added to that of the shot; heroes and effects keep their own colors, so everybody stays readable.

    python -m aov.scene.film_theme film.json                  the arc as a table, and what every shot gets
    python -m aov.scene.film_theme film.json three 5-kill     one still of the shot without and with each of three
                                                              themes on one sheet, to choose from; more names after the shot: those themes
"""
import sys

# look: values of film_in_unreal.LOOK at full strength. ground: color, how much of the old picture goes, how soft the border is (metres), how smooth it lies
THEMES = {
    "frost": {"for": "calm, cold heroes; ends well by melting", "ground": {"colour": [.42, .56, .68], "cover": .62, "edge": 3.5, "smooth": .34},
              "look": {"sun_colour": [.72, .86, 1.0], "zenith": [.02, .05, .11], "horizon": [.16, .24, .33], "fog_colour": [.10, .17, .25], "haze_glow": [.30, .42, .55], "saturation": .92, "exposure": -.25}},
    "ember": {"for": "revenge, a hunt; ends well by burning out", "ground": {"colour": [.26, .12, .075], "cover": .62, "edge": 5.0, "smooth": .70},
              "look": {"sun_colour": [1.0, .60, .36], "zenith": [.035, .014, .02], "horizon": [.26, .09, .05], "fog_colour": [.12, .045, .03], "haze_glow": [.75, .28, .10], "saturation": 1.05}},
    "night": {"for": "assassins, being watched; ends well with the first warm light", "ground": {"colour": [.13, .15, .27], "cover": .58, "edge": 6.0, "smooth": .45},
              "look": {"sun": 3.4, "sun_colour": [.62, .70, 1.0], "zenith": [.006, .008, .03], "horizon": [.05, .05, .13], "fog_colour": [.03, .03, .08], "haze_glow": [.20, .18, .42], "stars": 1.4}},
    "bloom": {"for": "healers, a return; ends well by staying", "ground": {"colour": [.62, .40, .47], "cover": .52, "edge": 4.0, "smooth": .60},
              "look": {"sun_colour": [1.0, .84, .80], "zenith": [.05, .05, .11], "horizon": [.30, .20, .24], "fog_colour": [.16, .11, .14], "haze_glow": [.60, .42, .42], "saturation": 1.04}},
    "gold": {"for": "the last hero standing, glory; ends well at the peak", "ground": {"colour": [.58, .41, .18], "cover": .50, "edge": 5.0, "smooth": .42},
             "look": {"sun_colour": [1.0, .74, .38], "zenith": [.03, .035, .07], "horizon": [.30, .20, .10], "fog_colour": [.12, .09, .05], "haze_glow": [.80, .55, .25]}},
}
# the values Unreal starts from when a film says nothing: film_in_unreal.LOOK
PLAIN = {"sun": 6.0, "sun_colour": [1.0, .86, .68], "zenith": [.012, .030, .075], "horizon": [.07, .14, .22], "fog_colour": [.05, .10, .16], "haze_glow": [.5, .42, .30],
         "stars": 0, "saturation": 1.0, "exposure": 0.0, "fog": .035, "shafts": 1.6, "wet": .35, "contrast": 1.06, "clouds": .8, "sky_light": 1.6, "key": 1.6}


def wish(film):
    say = film.get("theme")
    if not say:
        return None
    if say.get("use") and say["use"] not in THEMES:
        raise SystemExit(f"theme {say['use']}: there are {', '.join(THEMES)}")
    known = THEMES.get(say.get("use"), {})
    out = {"look": {**known.get("look", {}), **say.get("look", {})}, "ground": {**known.get("ground", {}), **say.get("ground", {})}, "arc": say["arc"], "from": say["from"]}
    if not out["ground"].get("colour"):
        raise SystemExit('theme: "use" or "ground": {"colour": [r, g, b]} is missing')
    return out


def lengths(film):
    """{shot: (start, end)} in seconds of the film."""
    from aov.scene.film import pictures
    from aov.scene.film_script import moments
    out, now = {}, 0.0
    for shot in film["shots"]:                           # from the script alone: the light is needed before there are pictures
        fps = shot.get("fps", film["fps"])
        long = len(moments(shot["span"], shot.get("speed", []), fps, pictures(film, shot))[slice(*shot.get("keep", [None]))]) / fps if "span" in shot else \
            (pictures(film, shot) or round(shot.get("seconds", 0) * fps)) / fps
        out[shot["name"]] = (now, now + long)
        now += long
    return out


def moment(word, spans):
    name, _, part = word.partition(":")
    if name not in spans:
        raise SystemExit(f"theme: no shot is called {name}")
    a, b = spans[name]
    return a + (b - a) * (1.0 if part == "end" else float(part or 0))


def at(arc, second):
    """(how much, how far) at a second of the film; arc: [[second, much, far], ...] in order."""
    if second <= arc[0][0]:
        return arc[0][1:]
    for (a, *u), (b, *v) in zip(arc, arc[1:]):
        if second <= b:
            x = (second - a) / max(b - a, 1e-6)
            x = x * x * (3 - 2 * x)
            return [p + (q - p) * x for p, q in zip(u, v)]
    return arc[-1][1:]


def glide(a, b, x):
    return [glide(p, q, x) for p, q in zip(a, b)] if isinstance(b, list) else a + (b - a) * x


def spot(where, film):
    """[x, y] in metres, as in people.json."""
    if isinstance(where, dict):
        from aov.replay.replay_motion import TICK
        from aov.scene.health_bars import hero_names
        from aov.scene.match_sound import open_match
        track, roster = open_match(film["match"])
        x, y = track.position[min(int(where["at"] / TICK), track.last), hero_names(roster).index(where["hero"])][:2]
        return [round(float(x), 2), round(float(-y), 2)]
    return [float(v) for v in where[:2]]


def whole(film, shot):
    """A shot all in one theme, spread around the first hero it looks at."""
    known = THEMES.get(shot["theme"])
    if not known:
        raise SystemExit(f"theme {shot['theme']}: there are {', '.join(THEMES)}")
    old, first = {**PLAIN, **film.get("unreal_look", {}), **shot.get("unreal", {})}, shot["camera"][0].get("on", [[0, 0]])[0]
    look = {**{k: v for k, v in known["look"].items() if k in old}, "exposure": old["exposure"] + known["look"].get("exposure", 0)}
    centre = spot({"hero": first, "at": sum(shot["span"]) / 2} if isinstance(first, str) else first, film)
    return {**look, "theme": {"at": centre, "steps": [[round(k / 8, 3), 1.0, 40.0] for k in range(9)], **known["ground"]}}


def of_film(film, spans=None, centre=None, arc_spans=None):
    """{shot: {"look": {...}, "theme": {...}}}: what is added to a shot's "unreal"; empty without a theme. arc_spans: where the names in the arc
    stand, when spans are longer than the shots."""
    out = {s["name"]: whole(film, s) for s in film.get("shots", ()) if isinstance(s.get("theme"), str)}
    say = wish(film)
    if not say:
        return out
    spans = spans or lengths(film)
    centre = centre or spot(say["from"], film)
    arc = [[moment(word, arc_spans or spans), float(much), float(far)] for word, much, far in say["arc"]]
    if any(b[0] < a[0] for a, b in zip(arc, arc[1:])):
        raise SystemExit("theme: the rows of the arc have to follow each other")
    for shot in film["shots"]:
        if shot.get("theme") is False or shot["name"] in out:
            continue
        a, b = spans[shot["name"]]
        steps = [[round(k / 8, 3), *(round(v, 4) for v in at(arc, a + (b - a) * k / 8))] for k in range(9)]
        if not any(much for _, much, _ in steps):
            continue
        middle = at(arc, (a + b) / 2)[0]                 # the light of a shot is one: it must not jump inside a picture
        old = {**PLAIN, **film.get("unreal_look", {}), **shot.get("unreal", {})}
        look = {k: glide(old[k], v, middle) for k, v in say["look"].items() if k in old}
        if "exposure" in say["look"]:                    # brighter or darker than the shot was set, which corrects for its camera
            look["exposure"] = old["exposure"] + say["look"]["exposure"] * middle
        out[shot["name"]] = {**look, "theme": {"at": centre, "steps": steps, **say["ground"]}}
    return out


def three(film, name, picks=None):
    """One still of a shot in every theme, side by side: <film>.draft/themes-<shot>.jpg. Same project, no other film file."""
    import subprocess
    from aov.scene.film import render
    shot = next((s for s in film["shots"] if s["name"] == name), None)
    if not shot:
        raise SystemExit(f"no shot is called {name}")
    say, picks = film.get("theme"), picks or ["frost", "ember", "night"]
    if not say:
        raise SystemExit('the film needs "theme": {"from": ...}')
    far = max([row[2] for row in say.get("arc", ())], default=0) or 20
    a, b = shot["span"]
    middle = shot["hits"][0][0] if shot.get("hits") else (a + b) / 2
    tries, looks = [], {}
    for pick in ("none", *picks):
        one = {**{k: v for k, v in shot.items() if k not in ("beats", "hits", "speed", "use", "hit_beat")}, "name": f"{name}-{pick}", "span": [round(middle, 3), round(middle + .1, 3)]}
        tries.append(one)
        if pick != "none":
            looks.update(of_film({**film, "shots": [one], "theme": {"from": say["from"], "use": pick, "arc": [[one["name"], 1, far]]}}, {one["name"]: (0, 1)}))
    render({**film, "shots": tries, "theme_looks": looks, "draft_step": 60}, [], True)
    base, names = film["root"].with_suffix(".draft"), [t["name"] for t in tries]
    sheet = base / f"themes-{name}.jpg"
    words = [w for n in names for w in ("-i", str(sorted((base / n).glob("*.png"))[0]))]
    fit = "".join(f"[{k}]scale=960:-2[p{k}];" for k in range(len(names)))
    places = "|".join(f"{'w0' if k % 2 else '0'}_{'+'.join(['h0'] * (k // 2)) or '0'}" for k in range(len(names)))
    subprocess.run(["ffmpeg", "-v", "error", "-y", *words, "-filter_complex",
                    fit + "".join(f"[p{k}]" for k in range(len(names))) + f"xstack=inputs={len(names)}:layout={places}:fill=black", "-frames:v", "1", str(sheet)], check=True)
    print(f"{sheet}: {', '.join(names)}, from left to right, row by row")
    return sheet


def main():
    from aov.scene.film import load
    path, *rest = sys.argv[1:]
    if rest[:1] == ["three"]:
        three(load(path), rest[1], rest[2:])
        return
    film = load(path)
    spans = lengths(film)
    for name, more in of_film(film, spans).items():
        first, last = more["theme"]["steps"][0], more["theme"]["steps"][-1]
        print(f"{name:14s} {spans[name][0]:6.2f}-{spans[name][1]:6.2f} s   strength {first[1]:.2f} -> {last[1]:.2f}   reach {first[2]:5.1f} -> {last[2]:5.1f} m")


if __name__ == "__main__":
    main()

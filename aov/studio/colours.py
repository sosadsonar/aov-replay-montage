"""The colours of the window: a palette of 19 colours goes in, a colour for every word of Look.qml comes out. The rules are in ui/colours.json, the palettes of Gogh in
ui/palettes.json; ~/aov-lab/out/studio/colours.json can add palettes and rules of one's own.

    python -m aov.studio.colours                      every palette
    python -m aov.studio.colours Nord [--accent green]        what each word is with it
"""
import argparse
import functools
import json
from pathlib import Path

from aov import paths

UI, OWN = Path(__file__).with_name("ui"), paths.OUT / "studio" / "colours.json"
USUAL = "AoV Montage"
NAMES = ("back", "fore", "cursor", *(p + n for p in ("", "bright_") for n in ("black", "red", "green", "yellow", "blue", "magenta", "cyan", "white")))
ACCENTS = "red", "yellow", "green", "cyan", "blue", "magenta"
now = {}                                  # the colours the window has at the moment, for what is painted in Python


def rgb(colour):
    return tuple(int(colour[-6:][k:k + 2], 16) for k in (0, 2, 4))


def of(parts):
    return "#" + "".join(f"{min(max(round(v), 0), 255):02x}" for v in parts)


def mix(a, b, share):
    return of(x + (y - x) * share for x, y in zip(rgb(a), rgb(b)))


def light(colour):
    """How light it is, 0..1, as WCAG counts."""
    return sum(w * (v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4) for w, v in zip((.2126, .7152, .0722), (c / 255 for c in rgb(colour))))


def contrast(a, b):
    a, b = sorted((light(a), light(b)))
    return (b + .05) / (a + .05)


def legible(colour, grounds, least):
    """The colour, made lighter or darker until it can be read on all these grounds; as far as that goes."""
    worst = lambda c: min(contrast(c, g) for g in grounds)
    if worst(colour) >= least:
        return colour
    end = max(("#ffffff", "#000000"), key=worst)
    return next((c for k in range(1, 21) if worst(c := mix(colour, end, k / 20)) >= least), end)


@functools.lru_cache(1)
def shipped():
    rules = json.loads((UI / "colours.json").read_text(encoding="utf-8"))
    rules["palettes"] = {**rules["palettes"], **json.loads((UI / "palettes.json").read_text(encoding="utf-8"))["palettes"]}
    return rules


def sheet():
    """The rules and palettes, with those of one's own on top."""
    out = dict(shipped())
    try:
        own = json.loads(OWN.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return out
    for key in ("rules", "places", "legible", "only", "palettes"):
        if isinstance(own.get(key), dict):
            out[key] = {**out[key], **own[key]}
    out["first"] = [*own.get("palettes", {}), *out["first"]]
    return out


def palette(name, rules=None):
    """{"back": "#...", "fore", ...}; an unknown name is the usual one."""
    all_ = (rules or sheet())["palettes"]
    return dict(zip(NAMES, ("#" + v for v in all_.get(name, all_[USUAL]).split())))


def dark(colours):
    return light(colours["back"]) < light(colours["fore"])


def loudest(colours):
    """The colour of a palette that stands out most from its background; red is kept for what goes wrong and for kills."""
    loud = lambda n: (max(rgb(colours[n])) - min(rgb(colours[n]))) / 255 * min(contrast(colours[n], colours["back"]), 6) * (.6 if "red" in n else 1)
    return max((p + n for p in ("", "bright_") for n in ACCENTS), key=loud)


def roles(name=USUAL, accent="", rules=None):
    """{word: "#rrggbb" or "#aarrggbb"}. accent: another colour of the palette than the one the rules choose."""
    rules = rules or sheet()
    colours = palette(name, rules)
    name = name if name in rules["palettes"] else USUAL
    say = {**rules["rules"], **rules["places"], **rules["only"].get(name, {})}
    if accent and accent in colours:
        special = {"glow", "deep", "sleep", "sleep_ink", "chosen", "mark", "ink"}        # follow the accent again, whatever this palette says
        say = {**say, **{k: v for k, v in {**rules["rules"], **rules["places"]}.items() if k in special}, "accent": accent}
    out, busy = {}, []

    def value(word):
        if word.startswith("#"):
            return word
        if word == "pick":
            return colours[loudest(colours)]
        if word in say:
            return find(word)
        if word in colours:
            return colours[word]
        raise ValueError(f"no colour {word!r}")

    def find(word):
        if word in out:
            return out[word]
        if word in busy:
            raise ValueError(f"{word} is made from itself")
        busy.append(word)
        text = say[word].split("|")
        words = text[0 if dark(colours) or len(text) == 1 else 1].split()
        if len(words) == 3 and words[1] == "@":
            share, found = float(words[2].rstrip("%")) / 100, value(words[0])
            out[word] = f"#{round(share * 255):02x}{found[-6:]}"
        else:
            found = mix(value(words[0]), value(words[1]), float(words[2].rstrip("%")) / 100) if len(words) == 3 else value(words[0])
            if word in rules["legible"]:
                grounds, least = rules["legible"][word]
                found = legible(found, [value(g) for g in grounds.split()], least)
            out[word] = found
        busy.pop()
        return out[word]
    for word in say:
        find(word)
    return out


def listing():
    """[{"name", "dark", "colours": [...]}] for the window: the best known first, then the others by name."""
    rules = sheet()
    first = [n for n in dict.fromkeys(rules["first"]) if n in rules["palettes"]]
    out = []
    for name in [*first, *sorted((n for n in rules["palettes"] if n not in first), key=str.lower)]:
        own = palette(name, rules)
        out.append({"name": name, "dark": dark(own), "back": own["back"], "fore": own["fore"], "colours": [own[n] for n in ACCENTS], "first": name in first})
    return out


def wear(name, accent=""):
    """From now on everything painted in Python has these colours; returns them."""
    now.clear()
    now.update(roles(name, accent))
    return dict(now)


def ink(word, alpha=""):
    """A colour of the window for QPainter; alpha: two hexadecimal digits."""
    return f"#{alpha}{(now or wear(USUAL))[word][-6:]}"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("name", nargs="?")
    parser.add_argument("--accent", choices=NAMES, default="")
    args = parser.parse_args()
    if not args.name:
        return print("\n".join(f"{'dark ' if p['dark'] else 'light'} {p['name']}" for p in listing()))
    if args.name not in sheet()["palettes"]:
        parser.exit(1, f"{parser.prog}: no palette {args.name}\n")
    print("\n".join(f"{word:10s} {colour}" for word, colour in roles(args.name, args.accent).items()))


if __name__ == "__main__":
    main()

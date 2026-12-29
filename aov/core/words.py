"""The texts of the app, one file per language in locales/ (docs/I18N.md).

    python -m aov.core.words            checks them: keys, parameters, plurals, and that the interface has no text written into its code
"""
import json
from pathlib import Path
import re
import sys

from aov import paths

HOME = paths.REPO / "locales"
SCREENS = paths.REPO / "aov/studio/ui"
USED = re.compile(r'Look\.(?:t|named)\(((?:[^()"]|"[^"]*")*?)[,)]')        # what stands before the first comma may be a choice of two keys
KEY = re.compile(r'"([a-z]+\.[a-z0-9_.]*)"')
LETTERS = re.compile(r"[À-ÖØ-öø-ỹ\u3400-\u9fff]")
# QML that shows something: a text there in quotes is written into the code
SHOWN = re.compile(r'\b(?:text|tip|says|todo|name|Accessible\.name|ToolTip\.text)\s*:\s*(?:[^";{}]*[?:]\s*)?"([A-Z][a-z]+(?: [^"]*)?)"')
PROPER = {"AoV Montage", "Unreal", "Blender", "Space", "Shift", "Del"}


def languages():
    """[{"code", "name", "short"}], as the window offers them."""
    return json.loads((HOME / "index.json").read_text(encoding="utf-8"))["locales"]


def read(code):
    return json.loads((HOME / f"{code}.json").read_text(encoding="utf-8"))


def words(code):
    """Every text of a language; what is not translated yet is English."""
    return {**read("en"), **read(code)}


def ready_made(shot):
    """The key of a shot's name: "3-duel" was made from the ready-made shot "duel". Any other name stands for itself."""
    key = "shot." + shot.partition("-")[2].partition("+")[0]          # "3-duel+2" is a part of it
    return key if key in read("en") else shot


def parameters(text):
    """The names in {braces} and the branches of its plurals."""
    plurals = {n: set(re.findall(r"(=\d+|zero|one|two|few|many|other) \{", rest)) for n, rest in re.findall(r"\{(\w+), plural,((?:[^{}]|\{[^{}]*\})*)\}", text)}
    return set(re.findall(r"\{(\w+)[,}]", re.sub(r"(=\d+|zero|one|two|few|many|other) \{", "", text))), plurals


def problems():
    source = read("en")
    keys = {k for k in source if k != "@meta"}
    for one in languages():
        code, mine = one["code"], read(one["code"])
        if mine.get("@meta", {}).get("code") != code:
            yield f"{code}: @meta names another language"
        for key in sorted({k for k in mine if k != "@meta"} - keys):
            yield f"{code}: {key} is not in en.json"
        if mine["@meta"].get("status") != "partial":
            for key in sorted(keys - set(mine)):
                yield f"{code}: {key} is missing"
        for key in sorted(keys & set(mine)):
            names, plurals = parameters(mine[key])
            if not mine[key]:
                yield f"{code}: {key} is empty"
            if mine[key].count("{") != mine[key].count("}"):
                yield f"{code}: {key} has a brace too many"
            if names != parameters(source[key])[0]:
                yield f"{code}: {key} has the parameters {sorted(names)}, English has {sorted(parameters(source[key])[0])}"
            for name, branches in plurals.items():
                if "other" not in branches:
                    yield f"{code}: {key}: the plural of {name} needs the branch other"
    for file in HOME.glob("*.json"):
        if file.stem != "index" and file.stem not in {one["code"] for one in languages()}:
            yield f"{file.name} is not in index.json"
    seen = {k for k in keys if k.startswith(("shot.", "angle."))}                    # chosen by ready_made()
    for file in sorted(SCREENS.glob("*.qml")):
        for number, line in enumerate(file.read_text(encoding="utf-8").splitlines(), 1):
            code = re.sub(r"(^|\s)//.*", "", line)
            for key in KEY.findall(code):
                found = {k for k in keys if k.startswith(key)} if key.endswith((".", "_")) else {key} & keys
                seen |= found
                if not found and key.partition(".")[0] in {k.partition(".")[0] for k in keys}:
                    yield f"{file.name}:{number}: {key} is not in en.json"
            if LETTERS.search(code) or any(text not in PROPER for text in SHOWN.findall(code)):
                yield f"{file.name}:{number}: a text in the code, it belongs into locales/"
    for key in sorted(keys - seen):
        yield f"{key} is not used"


def main():
    found = list(problems())
    print(*found, sep="\n") if found else print(f"{len(read('en')) - 1} texts, {len(languages())} languages, all right")
    return bool(found)


if __name__ == "__main__":
    sys.exit(main())

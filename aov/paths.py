"""Every filesystem location used by the toolkit. Nothing else hard-codes a path.

AOV_LAB (default ~/aov-lab) holds the untracked game data:
    input/<account>/<match>.abc[h], input/RecentRecords, input/bundles, input/native, input/sound
    out/      decoded-resources.zip, catalogs, tracks, build products
    ref/      video frames and position tracks
    tools/    AoV-Zstd dictionary, ww2ogg, ...
"""
import os
import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "data"                      # small tracked JSON inputs, not in the public copy
SIMULATOR = (REPO / "aov/sim").is_dir()   # the old Python simulator, not in the public copy either
LAB = Path(os.environ.get("AOV_LAB", Path.home() / "aov-lab"))
INPUT, OUT, REF, TOOLS = LAB / "input", LAB / "out", LAB / "ref", LAB / "tools"
NATIVE, BUNDLES, SOUND = INPUT / "native", INPUT / "bundles", INPUT / "sound"


def _newest(kind):
    """The game's own folder name inside Resources/ and Extra/ ("1.64.1", "2022.V3"), from the files fetched into this lab."""
    found = [p.name for p in (INPUT / "battle-data" / kind).glob("*") if p.is_dir()]
    number = lambda name: [int(n) for n in re.findall(r"\d+", name)]
    return f"{kind}/{max(found, key=number)}" if found else None


RESOURCES = _newest("Resources") or "Resources/1.64.1"      # one lab holds one build of the game; see aov/update.py
EXTRA = _newest("Extra") or "Extra/2022.V3"

DECODED_ZIP = OUT / "decoded-resources.zip"
SMALL_ZIP = OUT / "decoded-small.zip"     # the AES files, about 1 KB and less (native/small_files.py)
SKIN_CATALOG = OUT / "hero-skins-vn.json"
ELSU_TRACK = OUT / "follow-shot-track.json"
ELSU_ALIGNMENT = OUT / "replay-video-validation.json"
_KEPT = DATA / "map-20011-landmarks.json"
LANDMARKS = _KEPT if _KEPT.exists() else OUT / "map-landmarks.json"      # the second is written by aov.update
ZSTD_DICT = TOOLS / "AoV-Zstd" / "zstd_dict.bin"
GAME_FILES = "/sdcard/Android/data/com.garena.game.kgvn/files"   # on the phone


def replay(match):
    """The .abc of a match id, wherever it sits under input/ (account folders are not named in code)."""
    found = sorted(INPUT.rglob(f"{match}.abc"))
    if not found:
        raise FileNotFoundError(f"{match}.abc is not under {INPUT}")
    return found[0]

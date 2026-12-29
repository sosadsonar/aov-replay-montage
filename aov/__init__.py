"""The toolkit. Here only: where the programs lie that it calls by name.

A packaged copy (tools/package.py) brings ffmpeg in bin/ beside this folder. adb may be fetched into the lab (aov.core.tools); one that is installed goes first.
"""
import os
from pathlib import Path

__version__ = "0.1.2"                                    # the tag of a release is this with a "v" in front (tools/package.py compares them)

_OWN = Path(__file__).resolve().parent.parent / "bin"
_FETCHED = Path(os.environ.get("AOV_LAB", Path.home() / "aov-lab")) / "tools" / "platform-tools"
_known = os.environ.get("PATH", "").split(os.pathsep)
os.environ["PATH"] = os.pathsep.join([*([str(_OWN)] if _OWN.is_dir() and str(_OWN) not in _known else []), *_known,
                                      *([str(_FETCHED)] if str(_FETCHED) not in _known else [])])
if _OWN.is_dir():
    os.environ.setdefault("PYTHONNOUSERSITE", "1")       # a packaged copy uses its own libraries only, also in the commands it starts
    os.environ.setdefault("PYTHONSAFEPATH", "1")         # and nothing out of the folder it was opened from
if os.name == "nt":
    os.environ.setdefault("PYTHONUTF8", "1")             # for the commands that are started from here; the files of the lab are all UTF-8
    from aov.core import machine
    machine.silent()                                     # in the window and in every command it starts, for those start programs too

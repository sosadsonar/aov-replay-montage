"""The window. What it shows comes from work.py (matches, jobs), takes.py (cameras) and bench.py (the timeline).

    python -m aov.studio [film.json]        or the folder of a raw export
"""
import argparse
import json
import os
from pathlib import Path
import sys

# GNOME gives no frame to a window on Wayland. The one that Qt draws instead loses a line of pixels at a scale such as 133 %, right through a row of text
# (tests/test_studio_window.py), so the window has its own buttons there.
BARE = "QT_WAYLAND_DISABLE_WINDOWDECORATION"
if os.environ.get("WAYLAND_DISPLAY") and "GNOME" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper():
    os.environ.setdefault(BARE, "1")
os.environ.setdefault("QSG_RENDER_LOOP", "basic")         # takes.py paints in Python: in a thread of its own Qt would wait for Python and Python for Qt

from PySide6.QtCore import QUrl
from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterType
from PySide6.QtQuickControls2 import QQuickStyle

from aov.studio.ahead import Ahead
from aov.studio.art import Art
from aov.studio.bench import Bench
from aov.studio.frame import Frame, Sheet
from aov.studio.takes import Path_, Plan, Setup, Takes
from aov.studio.work import Work


def fonts():
    for file in sorted((Path(__file__).with_name("ui")).glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(file))
    font = QFont("Montage Sans")
    font.setPixelSize(14)
    QGuiApplication.setFont(font)


def window(film=None, threads=4, start=True):
    """(engine, work, bench); the application has to exist. start: look for matches at once."""
    fonts()
    qmlRegisterType(Path_, "Studio", 1, 0, "CameraPath")
    qmlRegisterType(Plan, "Studio", 1, 0, "CameraPlan")
    qmlRegisterType(Setup, "Studio", 1, 0, "CameraSetup")
    qmlRegisterType(Ahead, "Studio", 1, 0, "Ahead")
    engine = QQmlApplicationEngine()
    bench, work = Bench(threads), Work()
    work.takes = takes = Takes(work)
    work.bench, bench.titles = bench, takes.title
    bench.dressed.connect(lambda: work.dress())
    work.coloured.connect(takes.looked)                  # paths and small maps are painted in Python
    engine.addImageProvider("art", Art())
    windows = QGuiApplication.platformName() == "windows"
    bare = windows or os.environ.get(BARE) == "1" and QGuiApplication.platformName().startswith("wayland")
    engine.setInitialProperties({"bare": bare, "work": work, "bench": bench, "takes": takes, "terms": json.loads((Path(__file__).with_name("ui") / "names.json").read_text(encoding="utf-8"))})
    engine.load(QUrl.fromLocalFile(str(Path(__file__).with_name("ui") / "Main.qml")))
    work.setParent(engine)                               # the window goes first when all of it ends
    bench.setParent(engine)
    takes.setParent(engine)
    if not engine.rootObjects():
        raise SystemExit("the window could not be made")
    if bare:
        engine.frame = (Sheet if windows else Frame)(engine.rootObjects()[0], engine)
    if start:
        work.start()
    if film:
        work.open_file(str(film))
    return engine, work, bench


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("film", type=Path, nargs="?")
    parser.add_argument("--threads", type=int, default=4, help="pictures made at a time")
    args = parser.parse_args()
    QQuickStyle.setStyle("Basic")
    app = QGuiApplication(sys.argv[:1])
    app.setApplicationName("AoV Montage")
    engine, work, bench = window(args.film, args.threads)
    code = app.exec()
    work.takes.save()
    work.close()
    bench.close()
    del engine
    sys.exit(code)

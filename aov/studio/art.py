"""Icons for the window: line drawings of ui/icons.json in any colour, and the game's own pictures of heroes (aov.tables.pictures).

    image://art/icon/play/d6d6d6        image://art/hero/<name>/<number of the skin>        image://art/theme/frost
    image://art/splash/<name>/<skin>    image://art/label/<name>/<skin>     the large picture, and the badge of a skin's rank (empty if there is none)
Look.qml writes stamp() behind those of a hero: another address, so Qt asks again when the pictures have come.

A head the phone has not loaded yet is cut out of the skin pictures in the lab:
ref/skins/<hero>/<nn>_<skin>.jpg are the pictures, manifest.csv beside them names them. ref/skins/faces.json may say where a face is:
{"<hero>/<nn>": [x, y, side]} in parts of the width and height; without it the upper middle is taken, and a hero without a picture gets a letter.
"""
import functools
import json
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt, QUrl
from PySide6.QtGui import QColor, QFont, QImage, QImageReader, QLinearGradient, QPainter
from PySide6.QtQuick import QQuickImageProvider
from PySide6.QtSvg import QSvgRenderer

from aov import paths
from aov.tables import pictures

SKINS = paths.REF / "skins"
ICONS = json.loads(Path(__file__).with_name("ui").joinpath("icons.json").read_text())
FACE = .5, .24, .24


def stamp():
    """Changes when the lists of names and pictures are written: on a new computer that is after the window was opened, when the files of the game are copied."""
    return "-".join(str(file.stat().st_mtime_ns) if file.exists() else "0" for file in (paths.SKIN_CATALOG, pictures.KEPT))


def heroes():
    return _heroes(paths.SKIN_CATALOG.stat().st_mtime_ns if paths.SKIN_CATALOG.exists() else 0)


@functools.lru_cache(1)
def _heroes(_):
    """{hero in small letters: (id, {number the replay gives: name of the skin})}"""
    from aov.replay.matches import catalog
    return {h["name"].casefold(): (key, {k: s["name"] for k, s in h["skins"].items()}) for key, h in catalog().items() if "name" in h}


@functools.lru_cache(1)
def listed(when):
    return json.loads(pictures.KEPT.read_text(encoding="utf-8")) if when else {}


def loaded(hero, skin, *kinds):
    """The game's own picture of a skin, the first of these kinds that is there, or an empty one."""
    number = heroes().get(hero.casefold(), ("", {}))[0]
    row = listed(pictures.KEPT.stat().st_mtime if pictures.KEPT.exists() else 0).get(number, {}).get(str(skin), {})
    return next((art for kind in kinds if kind in row and not (art := opened(pictures.FOLDER / row[kind])).isNull()), QImage())


def opened(file):
    """Files of the phone have no ending, so the kind of picture is taken from what is in them."""
    reader = QImageReader(str(file))
    reader.setDecideFormatFromContent(True)
    return reader.read()


def picture(hero, skin="0"):
    """(file, where the face is) of the named art of this skin, or None."""
    number, skins = heroes().get(hero.casefold(), ("0", {}))
    file, faces = pictures.named(hero, skins.get(str(skin)) or "?" if str(skin) != "0" else "", int(number) * 100 + int(skin)), SKINS / "faces.json"
    known = json.loads(faces.read_text()) if faces.exists() else {}
    return file and (file, known.get(f"{file.parent.name}/{file.name[:2]}", FACE))


def large(hero, skin="0"):
    art = loaded(hero, skin, "splash")
    found = None if not art.isNull() else picture(hero, skin)
    return QImage(str(found[0])) if found else art


def face(hero, skin="0", side=96):
    return _face(hero, skin, side, stamp())


@functools.lru_cache(64)
def _face(hero, skin, side, _):
    art = loaded(hero, skin, "small", "head") if side <= 100 else loaded(hero, skin, "head", "small")
    found = None if not art.isNull() else picture(hero, skin)
    if art.isNull() and not found:                       # neither: the hero's first look
        art, found = loaded(hero, "0", "head", "small"), picture(hero)
    if not art.isNull():
        return art.scaled(side, side, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    art = QImage(str(found[0])) if found else QImage()
    if not art.isNull():
        x, y, part = found[1]
        wide = part * art.width()
        cut = art.copy(round(x * art.width() - wide / 2), max(0, round(y * art.height() - wide / 2)), round(wide), round(wide))
        return cut.scaled(side, side, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    out = QImage(side, side, QImage.Format.Format_RGB32)
    out.fill(QColor("#343434"))
    with QPainter(out) as pen:
        font = QFont()
        font.setPixelSize(side // 2)
        pen.setFont(font)
        pen.setPen(QColor("#d6d6d6"))
        pen.drawText(out.rect(), Qt.AlignmentFlag.AlignCenter, hero[:1].upper())
    return out


def icon(name, colour, side):
    out = QImage(side, side, QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(Qt.GlobalColor.transparent)
    text = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="#{colour}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</svg>'
    with QPainter(out) as pen:
        QSvgRenderer(QByteArray(text.encode())).render(pen, QRectF(0, 0, side, side))
    return out


def theme(name, wide=160, high=100):
    """What a theme does to a picture of the map: its tint, and its sky as haze from above."""
    from aov.studio.light import SKIES
    from aov.studio.work import HOME
    sky, tint, near, _ = SKIES.get(name, SKIES[None])
    out = QImage(wide, high, QImage.Format.Format_RGB32)
    out.fill(QColor(sky))
    with QPainter(out) as pen:
        ground = QImage(str(HOME / "map.jpg"))
        if not ground.isNull():
            pen.drawImage(out.rect(), ground.copy(int(ground.width() * .34), int(ground.height() * .3), int(ground.width() * .32), int(ground.width() * .2)))
        pen.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
        pen.fillRect(out.rect(), QColor(tint))
        pen.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        haze = QLinearGradient(0, 0, 0, high)
        far, clear = QColor(sky), QColor(sky)
        far.setAlphaF(min(1.0, 42 / near) if name in SKIES and name else .35)
        clear.setAlphaF(0)
        haze.setColorAt(0, far)
        haze.setColorAt(.8, clear)
        pen.fillRect(out.rect(), haze)
    return out


class Art(QQuickImageProvider):
    def __init__(self):
        super().__init__(QQuickImageProvider.ImageType.Image)
        self.kept = {}

    def requestImage(self, name, size, wished):
        side = max(wished.width(), wished.height())
        side = side if side > 0 else 48
        if (name, side) not in self.kept:
            kind, one, two = (QUrl.fromPercentEncoding(name.encode()).split("/") + ["0"])[:3]
            if kind in ("splash", "label"):
                art = large(one, two) if kind == "splash" else loaded(one, two, "label")
                blank = QImage(1, 1, QImage.Format.Format_ARGB32)      # an empty picture would be told as an error
                blank.fill(Qt.GlobalColor.transparent)
                if art.isNull():
                    return blank                         # not kept: it may be copied from the phone meanwhile
                most = min(side, max(art.width(), art.height()))
                self.kept[name, side] = art.scaled(
                    most, most, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            else:
                self.kept[name, side] = icon(one, two, side) if kind == "icon" else theme(one) if kind == "theme" else face(one, two, side)
        return self.kept[name, side]

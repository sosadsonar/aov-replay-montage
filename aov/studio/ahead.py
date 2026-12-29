"""The pictures of a shot, made ready ahead of the one that is shown, so that a shot plays (ui/Roll.qml).

A rendered picture of 1920 x 1080 takes about 48 ms to be read, one at 30 a second has 33 ms, and Qt reads one after another and gives up the one it reads when
the next is asked for: played by an Image, not one of them was ever seen. Here several threads read them, and a small JPEG of each is kept.
"""
from collections import deque
from pathlib import Path
import threading

from PySide6.QtCore import QObject, QUrl, Slot
from PySide6.QtGui import QImage
from PySide6.QtMultimedia import QVideoFrame

LARGE = 1280                                             # points of the longer side while it moves; a picture that stands is read in full
THREADS = 4


def small(file):
    """A picture as a JPEG of at most LARGE points, or nothing when it cannot be read."""
    import cv2
    import numpy as np
    try:
        picture = cv2.imdecode(np.fromfile(file, np.uint8), cv2.IMREAD_COLOR)      # imread knows no Vietnamese names on Windows
        high, wide = picture.shape[:2]
        if (part := LARGE / max(high, wide)) < 1:
            picture = cv2.resize(picture, (round(wide * part), round(high * part)), interpolation=cv2.INTER_AREA)
        return cv2.imencode(".jpg", picture, [cv2.IMWRITE_JPEG_QUALITY, 92])[1].tobytes()
    except (OSError, AttributeError, cv2.error):
        return b""


class Ahead(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.lock = threading.Lock()
        self.wanted, self.kept, self.todo = {}, {}, deque()     # {name: when its file was written}, {name: JPEG}, names
        self.crew, self.sink = 0, None

    @Slot(QObject)
    def attach(self, screen):
        self.sink = screen.property("videoSink")

    @Slot("QVariantList", int)
    def load(self, names, first):
        """names: the places of all pictures in their order; they are made from the first one on. What is there already and has not been written anew stays."""
        def written(name):
            try:
                return self.file(name).stat().st_mtime_ns
            except OSError:
                return 0
        wanted = {name: written(name) for name in names if name}
        with self.lock:
            self.kept = {name: data for name, data in self.kept.items() if name in wanted and wanted[name] == self.wanted.get(name)}
            self.wanted = wanted
            self.todo = deque(name for name in dict.fromkeys(names[first:] + names[:first]) if name and name not in self.kept)
            new = min(THREADS, len(self.todo)) - self.crew
            self.crew += max(0, new)
        for _ in range(new):
            threading.Thread(target=self.work, daemon=True).start()

    @staticmethod
    def file(name):
        return Path(QUrl(name).toLocalFile())            # without the ?stamp of a light picture

    def work(self):
        while True:
            with self.lock:
                if not self.todo:
                    self.crew -= 1
                    return
                name = self.todo.popleft()
                when = self.wanted[name]
            data = small(self.file(name))
            with self.lock:
                if self.wanted.get(name) == when:        # else another shot is looked at by now
                    self.kept[name] = data

    @Slot(str, result=bool)
    def show(self, name):
        """Puts a picture on the screen; False while it is not made. One that cannot be read counts as made, or the shot would stop there."""
        with self.lock:
            data = self.kept.get(name)
        if data and self.sink:
            self.sink.setVideoFrame(QVideoFrame(QImage.fromData(data)))
        return data is not None or not name

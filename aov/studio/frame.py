"""The room around a window that draws its own frame: there its shadow lies, and there its edges are taken hold of.

GNOME draws no shadow for such a window; it only has to know that this room is not part of it, or it would lay the window against the screen with a gap. Qt
can tell it (xdg_surface.set_window_geometry) but has no word for that in Python, so the function of its Wayland library is called. Without it (another Qt)
the window still has round corners, only no shadow.
"""
import ctypes

from PySide6.QtCore import QObject, QRect
from PySide6.QtGui import QRegion, QWindow
from shiboken6 import getCppPointer

ROOM = 36                                                # whole pixels at 125, 133, 150, 167 and 175 %, or every line of the window would be blurred
REACH = 8                                                # as far outside the window it can be taken hold of; further out a click goes to what lies under it


def margins():
    """QWaylandNativeInterface::setWindowMargins(QWindow *, const QMargins &), a static function; None when it is not there."""
    try:
        call = ctypes.CDLL("libQt6WaylandClient.so.6")._ZN15QtWaylandClient23QWaylandNativeInterface16setWindowMarginsEP7QWindowRK8QMargins
    except (OSError, AttributeError):
        return None
    call.argtypes, call.restype = [ctypes.c_void_p, ctypes.c_void_p], None
    return call


class Frame(QObject):
    def __init__(self, window, parent=None):
        super().__init__(parent)
        self.window, self.call = window, margins()
        if self.call:
            window.visibilityChanged.connect(self.fit)
            window.widthChanged.connect(self.reach)
            window.heightChanged.connect(self.reach)
            self.fit()

    def fit(self, *_):
        """A window that fills the screen has no room around it."""
        seen = self.window.visibility()
        if seen in (QWindow.Visibility.Hidden, QWindow.Visibility.Minimized):
            return
        self.window.create()                             # does nothing where the window is on the screen already
        room = 0 if seen in (QWindow.Visibility.Maximized, QWindow.Visibility.FullScreen) else ROOM
        if room != self.window.property("rim"):
            self.window.setProperty("rim", room)
            self.call(getCppPointer(self.window)[0], ctypes.byref((ctypes.c_int * 4)(room, room, room, room)))
        self.reach()

    def reach(self, *_):
        room = self.window.property("rim")
        self.window.setMask(QRegion(QRect(0, 0, self.window.width(), self.window.height()).adjusted(room - REACH, room - REACH, REACH - room, REACH - room)) if room else QRegion())

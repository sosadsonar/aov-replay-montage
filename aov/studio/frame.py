"""A window that draws its own frame, on GNOME (Frame) and on Windows (Sheet).

Frame: the room around it. There its shadow lies, and there its edges are taken hold of.

GNOME draws no shadow for such a window; it only has to know that this room is not part of it, or it would lay the window against the screen with a gap. Qt
can tell it (xdg_surface.set_window_geometry) but has no word for that in Python, so the function of its Wayland library is called. Without it (another Qt)
the window still has round corners, only no shadow.

Sheet: Windows draws shadow and round corners itself (10: square ones), but only around a window it takes for one with a title bar and edges. So the window says it
has them, and when Windows asks how much room they take, the answer is none. That way it still snaps to the sides, and grows and shrinks as the others do.
"""
import ctypes
from ctypes import wintypes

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


class Sheet(QObject):
    STYLE, PROCEDURE = -16, -4                           # GWL_STYLE, GWLP_WNDPROC
    FRAME = 0x00CF0000                                   # WS_OVERLAPPEDWINDOW: title bar, edges, menu, both buttons
    POPUP = 0x80000000
    SIZE, ACTIVE, GONE = 0x83, 0x86, 0x82                # WM_NCCALCSIZE, WM_NCACTIVATE, WM_NCDESTROY
    LOOKS = (33, 2), (34, 0xFFFFFFFE)                    # DWMWA_WINDOW_CORNER_PREFERENCE: round; DWMWA_BORDER_COLOR: none, or a grey line stays around it

    def __init__(self, window, parent=None):
        super().__init__(parent)
        self.user = user = ctypes.WinDLL("user32")
        number, pointer = ctypes.c_ssize_t, ctypes.c_void_p
        kind = ctypes.WINFUNCTYPE(number, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
        for name, result, *words in (("GetWindowLongPtrW", number, wintypes.HWND, ctypes.c_int), ("SetWindowLongPtrW", number, wintypes.HWND, ctypes.c_int, number),
                                     ("CallWindowProcW", number, number, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM), ("IsZoomed", ctypes.c_int, wintypes.HWND),
                                     ("MonitorFromWindow", pointer, wintypes.HWND, wintypes.DWORD), ("GetMonitorInfoW", ctypes.c_int, pointer, pointer),
                                     ("SetWindowPos", ctypes.c_int, wintypes.HWND, wintypes.HWND, *[ctypes.c_int] * 4, wintypes.UINT)):
            call = getattr(user, name)
            call.restype, call.argtypes = result, words
        self.handle = handle = int(window.winId())
        self.heard = kind(self.hear)                     # Windows calls it as long as the window is there
        self.before = user.SetWindowLongPtrW(handle, self.PROCEDURE, ctypes.cast(self.heard, pointer).value)
        user.SetWindowLongPtrW(handle, self.STYLE, user.GetWindowLongPtrW(handle, self.STYLE) & ~self.POPUP | self.FRAME)
        looks = ctypes.WinDLL("dwmapi")
        looks.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, pointer, wintypes.DWORD]
        looks.DwmExtendFrameIntoClientArea.argtypes = [wintypes.HWND, pointer]
        for what, value in self.LOOKS:                   # Windows 10 does not know them and says no
            looks.DwmSetWindowAttribute(handle, what, ctypes.byref(wintypes.DWORD(value)), 4)
        looks.DwmExtendFrameIntoClientArea(handle, ctypes.byref((ctypes.c_int * 4)(0, 0, 0, 1)))      # a frame of one line, under the picture: without any there is no shadow
        user.SetWindowPos(handle, None, 0, 0, 0, 0, 0x37)                    # only: ask for the frame again

    def hear(self, handle, what, word, more):
        if what == self.SIZE and word:                   # more: where the window will be; left as it is, all of it is ours
            if self.user.IsZoomed(handle):               # it reaches over the screen by the edges it does not have, and may not cover the task bar
                screen = (wintypes.DWORD * 10)(40)       # size, the screen, what of it is free, flags
                if self.user.GetMonitorInfoW(self.user.MonitorFromWindow(handle, 2), screen):
                    free, here = (wintypes.LONG * 4).from_buffer(screen, 20), (wintypes.LONG * 4).from_address(more)
                    here[:] = max(here[0], free[0]), max(here[1], free[1]), min(here[2], free[2]), min(here[3], free[3])
            return 0
        if what == self.ACTIVE:
            more = -1                                    # do not draw a title bar for it
        if what == self.GONE:
            self.user.SetWindowLongPtrW(handle, self.PROCEDURE, self.before)
        return self.user.CallWindowProcW(self.before, handle, what, word, more)

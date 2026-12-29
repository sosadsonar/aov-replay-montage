"""Only on Windows: what adb.exe says is understood, no black window opens, and the window has no frame but its own. adb.exe is real, its server and the phone are not."""
import ctypes
import json
import os
from pathlib import Path
import queue
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

HERE = Path(__file__).parent.parent
HELD = bytes(range(256)) + b"\r\n\r\r\n\n"
PHONE = "abcd1234\t"                                     # starts as the length of a message could


def serve(states):
    """An adb server with one phone, whose state changes as (seconds, state) says; returns its port."""
    door = socket.create_server(("127.0.0.1", 0))

    def full(line, count):
        out = b""
        while len(out) < count:
            if not (part := line.recv(count - len(out))):
                raise OSError
            out += part
        return out

    def answer(line):
        try:
            while True:
                word = full(line, int(full(line, 4), 16)).decode()
                if word.startswith("host:tport"):
                    line.sendall(b"OKAY" + (1).to_bytes(8, "little"))
                    continue
                if word == "host:version":
                    line.sendall(b"OKAY00040029")
                elif word.startswith("host:track-devices"):
                    line.sendall(b"OKAY")
                    for wait, state in states:
                        time.sleep(wait)
                        text = f"{PHONE}{state}\n".encode() if state else b""
                        line.sendall(b"%04x" % len(text) + text)
                    time.sleep(120)
                elif "features" in word:
                    line.sendall(b"OKAY000cshell_v2,cmd")
                elif word.startswith("shell"):
                    said = b"\n" if word.endswith(":echo") else HELD
                    line.sendall(b"OKAY\x01" + len(said).to_bytes(4, "little") + said + b"\x03" + (1).to_bytes(4, "little") + b"\0")
                    time.sleep(.3)
                else:
                    line.sendall(b"FAIL0002no")
                return line.close()
        except (OSError, ValueError):
            pass

    def wait():
        while True:
            threading.Thread(target=answer, args=[door.accept()[0]], daemon=True).start()
    threading.Thread(target=wait, daemon=True).start()
    return door.getsockname()[1]


def plugged():
    """A phone that lets everybody in, for "adb connect"; returns its port."""
    door = socket.create_server(("127.0.0.1", 0))
    said = b"device::ro.product.name=x;ro.product.model=x;ro.product.device=x;features=cmd"

    def answer(line):
        try:
            while len(head := line.recv(24, socket.MSG_WAITALL)) == 24:
                word, _, _, size, _, _ = struct.unpack("<6I", head)
                if size:
                    line.recv(size, socket.MSG_WAITALL)
                if word == 0x4e584e43:                   # CNXN
                    line.sendall(struct.pack("<6I", word, 0x01000000, 4096, len(said), sum(said), word ^ 0xffffffff) + said)
        except OSError:
            pass

    def wait():
        while True:
            threading.Thread(target=answer, args=[door.accept()[0]], daemon=True).start()
    threading.Thread(target=wait, daemon=True).start()
    return door.getsockname()[1]


# Runs under pythonw.exe, as the installed app does, so it writes into a file.
START = r"""
import ctypes, json, os, sys, time
from ctypes import wintypes
from pathlib import Path
root = Path(sys.argv[1]); out = {}
def finish():
    (root / "told.json").write_text(json.dumps(out)); os._exit(0)
def broken(*what):
    import traceback; out["broken"] = "".join(traceback.format_exception(*what)); finish()
sys.excepthook = broken
from aov.studio import app as studio
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuickControls2 import QQuickStyle
from aov.studio import work as place
place.HOME, place.FILMS = root / "home", root / "films"
QQuickStyle.setStyle("Basic")
app = QGuiApplication(sys.argv[:1])
user = ctypes.WinDLL("user32")
def seen():
    found = {}
    @ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HWND, wintypes.LPARAM)
    def each(handle, _):
        if user.IsWindowVisible(handle):
            name, rect = ctypes.create_unicode_buffer(300), wintypes.RECT()
            user.GetWindowTextW(handle, name, 300); user.GetWindowRect(handle, ctypes.byref(rect))
            if rect.right > rect.left: found[handle] = name.value
        return 1
    user.EnumWindows(each, 0)
    return found
def wait(seconds, look=lambda: None):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents(); look(); time.sleep(.005)
"""


@unittest.skipUnless(sys.platform == "win32", "needs Windows")
class WindowsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def told(self, code, **env):
        (self.root / "try.py").write_text(START + code + "\nfinish()\n", encoding="utf-8")
        subprocess.run([str(Path(sys.executable).with_name("pythonw.exe")), str(self.root / "try.py"), str(self.root)], cwd=HERE, timeout=150,
                       env={**os.environ, "PYTHONPATH": str(HERE), "AOV_LAB": str(self.root / "lab"), "PYTHONUTF8": "1", **env})
        told = json.loads((self.root / "told.json").read_text())
        self.assertNotIn("broken", told, told.get("broken"))
        return told

    @unittest.skipUnless(shutil.which("adb"), "needs adb.exe")
    def test_words_and_files_come_as_the_phone_sent_them(self):
        from aov.core import device
        port = serve([(0, ""), (.5, "authorizing"), (.5, "unauthorized"), (.5, "device")])
        with mock.patch.dict(os.environ, {"ANDROID_ADB_SERVER_PORT": str(port)}):
            states = device.watch()
            self.assertEqual([next(states)[0] for _ in range(4)], ["", "authorizing", "unauthorized", "device"])
            states.close()
            self.assertEqual(device.shell("cat file"), HELD)

    @unittest.skipUnless(shutil.which("adb"), "needs adb.exe")
    def test_adbs_own_server_is_started_and_started_again(self):
        """Nothing here is made up but the phone: no server runs when the watch begins, and later somebody ends the one it has started."""
        from aov.core import device
        with socket.create_server(("127.0.0.1", 0)) as door:
            port = door.getsockname()[1]
        said, over = queue.Queue(), threading.Event()

        def listen():
            for state, _ in device.watch(wait=.2):
                said.put(state)
                if over.is_set():
                    return

        def started():                                   # by the watch: nobody has called adb.exe
            for _ in range(300):
                try:
                    return socket.create_connection(("127.0.0.1", port), 1).close()
                except OSError:
                    time.sleep(.1)
            self.fail("adb's server was not started")
        adb = lambda *words: subprocess.run(["adb", *words], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
        with mock.patch.dict(os.environ, {"ANDROID_ADB_SERVER_PORT": str(port)}):
            ear = threading.Thread(target=listen, daemon=True)
            ear.start()
            self.assertEqual(said.get(timeout=60), "")
            for last in (False, True):
                started()
                adb("connect", f"127.0.0.1:{plugged()}")
                while (state := said.get(timeout=30)) != "device":
                    self.assertIn(state, ("", "offline", "connecting", "authorizing"))
                if last:
                    over.set()
                adb("kill-server")
                self.assertEqual(said.get(timeout=30), "")
            ear.join(10)

    @unittest.skipUnless(shutil.which("adb"), "needs adb.exe")
    def test_a_phone_is_found_and_no_other_window_opens(self):
        """The whole way: the window, its command that waits, adb.exe. Each is started by one that has no console."""
        port = serve([(0, ""), (2, "authorizing"), (.5, "unauthorized"), (3, "device")])
        told = self.told("""
before, others, states = set(seen()), set(), []
engine, work, bench = studio.window()
mine = int(engine.rootObjects()[0].winId())
def look():
    others.update(name for handle, name in seen().items() if handle not in before and handle != mine)
    if not states or states[-1] != work.phone: states.append(work.phone)
wait(12, look)
out.update(others=sorted(others), states=states)
work.close()
""", ANDROID_ADB_SERVER_PORT=str(port))
        self.assertEqual(told["others"], [])
        states = [s for n, s in enumerate(told["states"]) if n or s != "look"]     # it looks until adb says its first word
        self.assertEqual(states[:4], ["no", "look", "ask", "yes"], told["states"])

    def test_the_window_has_no_frame_but_its_own(self):
        """No title bar and no line of Windows around it, large or not; the task bar stays to be seen, and it comes back as large as it was."""
        told = self.told("""
engine, work, bench = studio.window(start=False)
top = engine.rootObjects()[0]; handle = int(top.winId()); wait(1)
def rects():
    one, all_, corner = wintypes.RECT(), wintypes.RECT(), wintypes.POINT()
    user.GetClientRect(handle, ctypes.byref(one)); user.GetWindowRect(handle, ctypes.byref(all_)); user.ClientToScreen(handle, ctypes.byref(corner))
    return [corner.x, corner.y, corner.x + one.right, corner.y + one.bottom], [all_.left, all_.top, all_.right, all_.bottom]
def fits():
    k = top.devicePixelRatio()
    inside, _ = rects()
    return [round(top.width() * k) - (inside[2] - inside[0]), round(top.height() * k) - (inside[3] - inside[1])]
def edges():                                             # from the picture of the screen, as somebody sees it; its right side may lie outside of a small one
    picture = app.primaryScreen().grabWindow(0).toImage()
    (left, top_, _, bottom), _ = rects()
    return sorted({picture.pixelColor(x, y).name() for x, y in [(left, (top_ + bottom) // 2), (left + 200, top_), (left + 200, bottom - 1)]})
top.setPosition(20, 20); top.resize(1100, 680); wait(.6)
small = rects()
out.update(bare=top.property("bare"), small=small, fits=[fits()], room=work.colours["room"][-6:], edges=edges(), style=user.GetWindowLongW(handle, -16) & 0x00CF0000)
app.primaryScreen().grabWindow(0).save(str(root / "small.png"))
top.showMaximized(); wait(.8)
free = wintypes.RECT(); user.SystemParametersInfoW(0x30, 0, ctypes.byref(free), 0)
out.update(large=rects()[0], free=[free.left, free.top, free.right, free.bottom]); out["fits"].append(fits())
app.primaryScreen().grabWindow(0).save(str(root / "large.png"))
top.showNormal(); wait(.8)
out["again"] = rects(); out["fits"].append(fits())
""")
        if folder := os.environ.get("AOV_PICTURES"):
            for name in ("small.png", "large.png"):
                shutil.copy(self.root / name, folder)
        self.assertTrue(told["bare"])
        self.assertEqual(told["small"][0], told["small"][1])
        self.assertEqual(told["fits"], [[0, 0]] * 3)
        self.assertEqual(told["edges"], ["#" + told["room"]])
        self.assertEqual(told["style"], 0x00CF0000)                            # or it would neither snap to a side nor have a shadow
        self.assertEqual(told["large"], told["free"])
        self.assertEqual(told["again"], told["small"])


if __name__ == "__main__":
    unittest.main()

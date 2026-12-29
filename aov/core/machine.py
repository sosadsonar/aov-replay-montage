"""What differs from one computer to the next: memory, fonts, where Unreal and the Android compiler lie. Tried on Linux, silent() on
Windows too; the other answers for Windows and macOS follow their documentation and nobody has run them yet."""
import ctypes
import functools
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys

SYSTEM = platform.system()                # Linux, Windows, Darwin
FONTS = {"Linux": ("/usr/share/fonts",), "Windows": (os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts"),), "Darwin": ("/System/Library/Fonts", "/Library/Fonts")}
NAMES = {"title": ("Ubuntu[[]wdth,wght].ttf", "Ubuntu-R.ttf", "segoeui.ttf", "HelveticaNeue.ttc", "DejaVuSans.ttf", "Arial.ttf", "arial.ttf"),
         "bold": ("DejaVuSans-Bold.ttf", "segoeuib.ttf", "arialbd.ttf", "Arial Bold.ttf", "LiberationSans-Bold.ttf")}
EDITOR = {"Linux": "Linux/UnrealEditor-Cmd", "Windows": "Win64/UnrealEditor-Cmd.exe", "Darwin": "Mac/UnrealEditor-Cmd"}
PLACES = {"Linux": (("~", "Linux_Unreal_Engine_5*"), ("/opt", "unreal-engine")), "Windows": (("C:/Program Files/Epic Games", "UE_5*"),), "Darwin": (("/Users/Shared/Epic Games", "UE_5*"),)}
SETTINGS = {"Linux": "LinuxEditor", "Windows": "WindowsEditor", "Darwin": "MacEditor"}[SYSTEM if SYSTEM in EDITOR else "Linux"]      # the folder of an editor's own settings
NDK = {"Linux": ("~/Android/Sdk/ndk", "linux-x86_64"), "Windows": ("~/AppData/Local/Android/Sdk/ndk", "windows-x86_64"), "Darwin": ("~/Library/Android/sdk/ndk", "darwin-x86_64")}
EXE = ".exe" if SYSTEM == "Windows" else ""


def free_memory():
    """GB that programs can still have, or None when this computer does not say."""
    try:
        if SYSTEM == "Windows":
            class Status(ctypes.Structure):
                _fields_ = [("size", ctypes.c_ulong), ("load", ctypes.c_ulong), *((n, ctypes.c_ulonglong) for n in ("all", "free", "page", "page_free", "virtual", "virtual_free", "more"))]
            status = Status(size=ctypes.sizeof(Status))
            return status.free / 1e9 if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)) else None
        if SYSTEM == "Darwin":
            rows = subprocess.run(["vm_stat"], capture_output=True, text=True, check=True).stdout.splitlines()
            page = int("".join(c for c in rows[0] if c.isdigit()))
            return sum(int(r.split(":")[1].strip(" .")) for r in rows if r.startswith(("Pages free", "Pages inactive", "Pages speculative"))) * page / 1e9
        return next(int(line.split()[1]) for line in open("/proc/meminfo") if line.startswith("MemAvailable")) / 1e6
    except (OSError, StopIteration, ValueError, subprocess.CalledProcessError):
        return None


def all_memory():
    """GB that are built in, or None."""
    try:
        return next(int(line.split()[1]) for line in Path("/proc/meminfo").read_text().splitlines() if line.startswith("MemTotal")) / 1e6
    except (OSError, StopIteration, ValueError):
        return None


@functools.cache
def units():
    """Whether systemd starts something for this user in a unit of its own (Linux)."""
    if SYSTEM != "Linux" or not shutil.which("systemd-run"):
        return False
    try:
        return not subprocess.run([*UNIT, "true"], capture_output=True, timeout=5).returncode
    except (OSError, subprocess.TimeoutExpired):
        return False


UNIT = ["systemd-run", "--user", "--scope", "--quiet", "--collect", "-p", "OOMPolicy=continue"]
SPARE, LEAST, SWAP = 3, 4, 4              # GB that something heavy leaves to everything else, may have in any case, and may move to the disk: with all of that the desktop stands still


def apart(words):
    """The command for something that needs a lot of memory, so that nothing else falls with it. When memory runs out, Linux ends the largest program, and
    systemd then ends everything that stands in the same unit: the window, and the terminal it was started from. In a unit of its own only the
    command itself is lost, and it cannot take the last GB in the first place. The process stays the same one (systemd-run becomes the command)."""
    words = [str(w) for w in words]
    if not units():
        return words
    most = max(LEAST, (all_memory() or 1e3) - SPARE)
    return [*UNIT, "-p", f"MemoryMax={most * 1e9:.0f}", "-p", f"MemorySwapMax={SWAP * 1e9:.0f}", "--", *words]


def lacked_memory(code):
    """Whether this return code says that Linux ended the program: nobody else here sends that signal."""
    return SYSTEM == "Linux" and code in (-9, 137)


def silent():
    """Windows opens a black console for every program that is started by one without a console, as the window is and each of its commands (pythonw.exe).
    Not from here on. A program that is not told where to write writes where this one does, or its words would go to the console nobody sees."""
    if SYSTEM != "Windows" or ctypes.windll.kernel32.GetConsoleWindow():
        return
    plain = subprocess.Popen.__init__

    @functools.wraps(plain)
    def start(self, *args, **how):
        for name in ("stdout", "stderr"):
            if how.get(name) is None and getattr(sys, name) is not None:
                how[name] = getattr(sys, name)
        plain(self, *args, **{"creationflags": subprocess.CREATE_NO_WINDOW, **how})
    subprocess.Popen.__init__ = start


def end_tree(number):
    """Ends a program and everything it has started (Windows; elsewhere process groups do that)."""
    subprocess.run(["taskkill", "/F", "/T", "/PID", str(number)], capture_output=True, stdin=subprocess.DEVNULL)


def wait_for_end(number):
    """Returns when that process is gone (Windows, where a child keeps the number of a parent that ended)."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype, kernel.OpenProcess.argtypes = ctypes.c_void_p, [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
    kernel.WaitForSingleObject.argtypes, kernel.CloseHandle.argtypes = [ctypes.c_void_p, ctypes.c_ulong], [ctypes.c_void_p]
    if handle := kernel.OpenProcess(0x100000, False, number):              # SYNCHRONIZE
        kernel.WaitForSingleObject(handle, 0xFFFFFFFF)
        kernel.CloseHandle(handle)


def font(kind):
    """The first font of NAMES[kind] that is installed."""
    for name in NAMES[kind]:
        for folder in FONTS.get(SYSTEM, FONTS["Linux"]):
            for file in Path(folder).rglob(name):
                return str(file)
    raise SystemExit(f"none of these fonts is installed: {', '.join(NAMES[kind])}")


def unreal(named=None):
    """UnrealEditor-Cmd in the folder that is named, in AOV_UNREAL, or in the newest one where it is usually installed; None: not found."""
    places = [Path(p).expanduser() for p in (named, os.environ.get("AOV_UNREAL")) if p]
    if not places:
        places = [p for folder, name in PLACES.get(SYSTEM, ()) for p in sorted(Path(folder).expanduser().glob(name), reverse=True)]
    return next((p for p in (place / "Engine/Binaries" / EDITOR.get(SYSTEM, EDITOR["Linux"]) for place in places) if p.exists()), None)


def ndk():
    """The folder with clang of the newest Android NDK."""
    folder, host = NDK.get(SYSTEM, NDK["Linux"])
    found = sorted(Path(folder).expanduser().glob(f"*/toolchains/llvm/prebuilt/{host}/bin"))
    if not found:
        raise SystemExit(f"no Android NDK in {folder}: install it with Android Studio")
    return found[-1]

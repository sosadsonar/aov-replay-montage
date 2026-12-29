"""Does a packaged copy work on this system? Run with the Python of the package; needs no file of the game and no screen.

    <package>/python/bin/python3.14 tools/smoke.py [--picture window.png]
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

LAB = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["AOV_LAB"] = LAB.name
os.environ.pop("AOV_SKILL", None)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")


def libraries():
    import certifi, cv2, PIL.Image, scipy.signal, texture2ddecoder, UnityPy                                 # noqa: E401, F401
    from compression import zstd                                                                              # noqa: F401
    from aov import paths
    here = Path(sys.prefix).resolve().parent
    strange = [name for name, one in sys.modules.items() if getattr(one, "__file__", None) and not Path(one.__file__).resolve().is_relative_to(here) and name != "__main__"]
    assert not strange, f"taken from this computer, not from the package: {strange[:5]}"
    assert paths.REPO.is_relative_to(here), f"{paths.REPO} is not the copy in {here}"


def processor():
    """The ready-made machine code runs in the emulator, and AES is undone."""
    from unicorn import UC_ARCH_ARM64, UC_MODE_ARM, Uc
    from unicorn.arm64_const import UC_ARM64_REG_LR, UC_ARM64_REG_X0
    from aov.native import small_files, vm
    code, at = vm.shim()
    machine, text = Uc(UC_ARCH_ARM64, UC_MODE_ARM), 0x10000
    machine.mem_map(vm.SHIM & ~0xffff, 0x10000)
    machine.mem_map(text, 0x10000)
    machine.mem_write(vm.SHIM, code)
    machine.mem_write(text, b"Arena of Valor\0")
    machine.reg_write(UC_ARM64_REG_X0, text)
    machine.reg_write(UC_ARM64_REG_LR, text + 0x8000)
    machine.emu_start(at["strlen"], text + 0x8000)
    assert machine.reg_read(UC_ARM64_REG_X0) == 14
    key, iv = bytes.fromhex("2b7e151628aed2a6abf7158809cf4f3c"), bytes(range(16))                            # NIST SP 800-38A, F.2.2
    assert small_files.plain(key, iv, bytes.fromhex("7649abac8119b246cee98e9b12e9197d")).hex() == "6bc1bee22e409f96e93d7e117393172a"


def decoder():
    """The decoder for the files in the game's app was built for this system and gives what went in."""
    from aov.core import ooz
    assert ooz.place().parent == ooz.SOURCE, f"{ooz.place()} is not the one of the package"
    ooz.check()


def video():
    """ffmpeg of the package: pictures to H.264 and ProRes, and the sheet of a draft."""
    import cv2
    import numpy as np
    from aov.core import tools
    from aov.scene.film import contact
    from aov.scene.film_post import skill
    folder = Path(LAB.name) / "video"
    folder.mkdir()
    for n in range(5):
        cv2.imwrite(str(folder / f"{n:05d}.png"), np.full((90, 160, 3), 40 * n, np.uint8))
    assert "bin" in Path(tools.places()["ffmpeg"]).parts, tools.places()
    for kind, name in ((["-c:v", "libx264", "-pix_fmt", "yuv420p"], "a.mp4"), (["-c:v", "prores_ks", "-profile:v", "3"], "a.mov")):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(folder / "%05d.png"), *kind, str(folder / name)], check=True)
        said = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width", "-of", "csv=p=0", str(folder / name)], check=True, capture_output=True, text=True).stdout
        assert said.strip().startswith("160"), said
    contact(folder, folder / "sheet.jpg")
    assert cv2.imread(str(folder / "sheet.jpg")) is not None
    listed = subprocess.run([sys.executable, str(skill("camera_moves.py")), "suits", "side", "--long", "2"], capture_output=True, text=True)
    assert listed.returncode == 0 and listed.stdout.strip(), listed.stderr


def window(picture):
    """The window opens, its commands answer, and what it has started ends with it."""
    from aov.studio import app as studio
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQuickControls2 import QQuickStyle
    QQuickStyle.setStyle("Basic")
    app = QGuiApplication(sys.argv[:1])
    engine, work, bench = studio.window()
    until = time.time() + 90

    def wait(test):
        while not test():
            assert time.time() < until, (work.text, [(j.kind, j.name, j.state, list(j.said)) for j in work.jobs])
            app.processEvents()
            time.sleep(.01)
    wait(lambda: work.lacks["files"] and work.found and work.phone != "look")
    assert work.lacks["phone"] and work.phone == "no", (work.lacks, work.phone)
    settled = time.time() + 1
    wait(lambda: time.time() > settled)
    top = engine.rootObjects()[0]
    image = top.grabWindow()
    assert image.width() > 600 and len({image.pixel(x, y) for x in range(0, image.width(), 9) for y in range(0, image.height(), 9)}) > 5, "the window is empty"
    if picture:
        assert image.save(str(picture))
    watcher = work.busy("watch")
    number = watcher.process.processId()
    work.cancel("watch", "")
    wait(lambda: not work.busy("watch"))
    assert number
    work.close()
    bench.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--picture", type=Path)
    args = parser.parse_args()
    for name, test in (("libraries", libraries), ("processor", processor), ("decoder", decoder), ("video", video), ("window", lambda: window(args.picture))):
        begun = time.time()
        test()
        print(f"{name}: works ({time.time() - begun:.1f} s)", flush=True)
    said = subprocess.run([sys.executable, "-m", "aov.core.tools", "--json"], capture_output=True, text=True, check=True).stdout
    print(json.dumps({r["name"]: bool(r["path"]) for r in json.loads(said)}), flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()

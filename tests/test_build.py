"""Finding a new build's addresses and names, and choosing its lab; no game files needed."""
import contextlib
import os
import hashlib
import json
from pathlib import Path
import socket
import struct
import subprocess
import tempfile
import threading
import unittest
from unittest import mock

import numpy as np

from aov import paths, update
from aov.core import device
from aov.native import build
from aov.replay import matches

BL = lambda at, to: 0x94000000 | (to - at) // 4 & 0x3FFFFFF


class Build(unittest.TestCase):
    def test_branches_both_ways(self):
        words = np.array([BL(0x1000, 0x1008), 0xD503201F, BL(0x1008, 0x1000)], np.uint32)
        at, to = build.branches(words, 0x1000)
        self.assertEqual((at.tolist(), to.tolist()), ([0x1000, 0x1008], [0x1008, 0x1000]))

    def test_unscrambler_is_called_after_the_magic(self):
        words = np.full(64, 0xD503201F, np.uint32)
        words[8] = 0x72A00000 | 0xEAB1 << 5 | 9                      # movk w9, #0xeab1, lsl 16
        words[4], words[12], words[14] = BL(16, 200), BL(48, 128), BL(56, 128)
        self.assertEqual(build.Places(words.tobytes(), (0, 256)).unscramble(), [128])

    def test_every_field_path_can_be_split(self):
        for name, path in build.FIELDS.items():
            owner, _, field = path.partition("+")[0].split("/")[0].rpartition(".")
            self.assertTrue(owner.startswith("NucleusDrive."), name)
            self.assertRegex(field, r"^(\w+|<\w+>k__BackingField)$", name)

    def test_dump_listing(self):
        text = ("// Namespace: A.B\npublic class Child : Parent, IThing // TypeDefIndex: 1\n{\n\t// Fields\n"
                "\tprivate uint <Id>k__BackingField; // 0x24\n\tpublic int[] list; // 0x28\n\n\t// Methods\n"
                "\tpublic void Go(int a, bool b = True) { }\n}\n")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "dump.cs")
            path.write_text(text)
            fields, methods, base = build.read_dump(path)["A.B.Child"]
        self.assertEqual(fields, {"<Id>k__BackingField": 0x24, "list": 0x28})
        self.assertEqual((methods["Go"], base), (["int a, bool b = True"], "Parent"))


class Lacks(unittest.TestCase):
    def test_what_only_a_rooted_phone_has_is_told_from_what_can_be_made_here(self):
        with tempfile.TemporaryDirectory() as folder:
            lab = Path(folder)
            native, out = lab / "input/native", lab / "out"
            with mock.patch.multiple(paths, NATIVE=native, INPUT=lab / "input", DECODED_ZIP=out / "decoded.zip", SMALL_ZIP=out / "small.zip"):
                self.assertEqual(matches.lacks(), {"files": ["libil2cpp.so", "global-metadata.dat", "Resources"], "phone": True})
                (lab / "input/battle-data/Resources/1.0/Databin").mkdir(parents=True)
                native.mkdir()
                (native / "libil2cpp.so").touch()
                self.assertEqual(matches.lacks(), {"files": ["global-metadata.dat"], "phone": True})
                (native / "global-metadata.dat").touch()
                found = matches.lacks()
                self.assertFalse(found["phone"])
                self.assertIn("decoded.zip", found["files"])
                out.mkdir()
                for name in found["files"]:
                    (out if name.endswith(".zip") else native).joinpath(name).touch()
                self.assertEqual(matches.lacks(), {"files": [], "phone": False})


class Update(unittest.TestCase):
    def test_a_new_build_goes_over_the_old_one_or_beside_it(self):
        with tempfile.TemporaryDirectory() as folder:
            lab = Path(folder, "aov-lab-1.64.1.14")
            native = lab / "input/native"
            native.mkdir(parents=True)
            with mock.patch.multiple(paths, LAB=lab, NATIVE=native):
                phone = dict(name="1.65.1.2", md5=[hashlib.md5(b"new").hexdigest(), ""])
                self.assertEqual(update.choose_lab(phone), lab)                 # empty: fill it
                (native / "libil2cpp.so").write_bytes(b"old")
                self.assertEqual(update.choose_lab(phone), lab)
                self.assertEqual(update.choose_lab(phone, keep_old=True), lab.with_name("aov-lab-1.65.1.2"))
                (native / "libil2cpp.so").write_bytes(b"new")
                self.assertEqual(update.choose_lab(phone, keep_old=True), lab)

    def test_a_known_build_needs_no_root(self):
        with tempfile.TemporaryDirectory() as folder:
            lab = Path(folder)
            for name in ("libil2cpp.so", "global-metadata.dat"):
                (lab / name).write_bytes(name.encode())
            with mock.patch.multiple(paths, LAB=lab, NATIVE=lab):
                self.assertIsNone(update.held_sums("18", "1.64.1.15"))
                sums = [hashlib.md5(n).hexdigest() for n in (b"libil2cpp.so", b"global-metadata.dat")]
                (lab / "build.json").write_text(json.dumps(dict(code="18", resources="1.64.1.15", md5=sums)))
                self.assertEqual(update.held_sums("18", "1.64.1.15"), sums)
                self.assertIsNone(update.held_sums("18", "1.64.1.16"))          # updated
                self.assertIsNone(update.held_sums("19", "1.64.1.15"))
                (lab / "libil2cpp.so").write_bytes(b"half")                     # damaged here
                self.assertIsNone(update.held_sums("18", "1.64.1.15"))

    def test_new_folder_names_take_over_what_is_here(self):
        with tempfile.TemporaryDirectory() as folder:
            lab = Path(folder)
            (lab / "bundles/Resources/1.64.1").mkdir(parents=True)
            (lab / "bundles/Resources/1.64.1/hero").write_bytes(b"x")
            with mock.patch.multiple(paths, INPUT=lab, BUNDLES=lab / "bundles", SOUND=lab / "sound"):
                for _ in range(2):
                    update.follow({"Resources": "1.65.1", "Extra": "2022.V3"})
                    self.assertEqual([p.name for p in (lab / "bundles/Resources").iterdir()], ["1.65.1"])
            self.assertEqual((lab / "bundles/Resources/1.65.1/hero").read_bytes(), b"x")

    def test_what_is_left_on_the_phone(self):
        skipped = [n for n in ("assetbundle", "Sound_DLC", "MallLua.pkg.bytes", "ILua_1.pkg.bytes", "puffer_res.eifs", "Ages", "Blueprint",
                               "Databin", "Behaviac.pkg.bytes", "SceneExport", "AILab_Model.pkg.bytes") if update.SKIPPED.fullmatch(n)]
        self.assertEqual(skipped, ["assetbundle", "Sound_DLC", "MallLua.pkg.bytes", "ILua_1.pkg.bytes", "puffer_res.eifs"])

    def test_batches_respect_count_and_size(self):
        rows = [(str(k), 60, 0) for k in range(5)]
        self.assertEqual([len(b) for b in device._batches(rows, count=3, size=1000)], [3, 2])
        self.assertEqual([len(b) for b in device._batches(rows, count=9, size=130)], [2, 2, 1])


@unittest.skipIf(device.ON_PHONE, "needs a PC")
class Phone(unittest.TestCase):
    """device.py against a phone made of two small scripts: adb runs the command here, su notes that it was asked."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        for name, text in (("adb", 'shift 2; [ -n "$GONE" ] && { echo "adb: no devices/emulators found" >&2; exit 1; }\n'
                                   '[ -n "$DENIED" ] && case "$1" in su*) ;; *) echo "ls: x: Permission denied" >&2; exit "$DENIED";; esac\nexec sh -c "$1"'),
                           ("su", 'echo x >> "$ASKED"; [ -n "$NO_ROOT" ] && { echo "su: not found" >&2; exit 127; }\nexec sh -c "$2"')):
            (self.home / name).write_text("#!/bin/sh\n" + text + "\n")
            (self.home / name).chmod(0o755)
        self.there, self.here, self.asked = self.home / "phone", self.home / "pc", self.home / "asked"
        (self.there / "RecentRecords").mkdir(parents=True)
        (self.there / "RecentRecords/1.abc").write_bytes(b"\0match\n" * 99)
        self.world = {"PATH": f"{self.home}:{os.environ['PATH']}", "ASKED": str(self.asked), "ANDROID_SERIAL": "7"}

    def copy(self, **world):
        with mock.patch.dict(os.environ, {**self.world, **world}):
            return device.sync(str(self.there), self.here, ["RecentRecords"], log=lambda *_: None)

    def test_no_root_where_adb_may_read(self):
        self.assertEqual(self.copy(), ["RecentRecords/1.abc"])
        self.assertEqual((self.here / "RecentRecords/1.abc").read_bytes(), b"\0match\n" * 99)
        self.assertEqual(self.copy(), [])                                       # nothing twice
        (self.there / "RecentRecords/1.abc").write_bytes(b"newer")
        self.assertEqual(self.copy(), ["RecentRecords/1.abc"])                  # and what changed goes over it
        self.assertEqual((self.here / "RecentRecords/1.abc").read_bytes(), b"newer")
        self.assertFalse(self.asked.exists())

    def test_root_where_it_may_not(self):
        for code in "10":                                                       # "|| true" hides the code, not the words
            self.copy(DENIED=code)
            self.assertTrue(self.asked.exists())
            self.asked.unlink()
            (self.here / "RecentRecords/1.abc").unlink()

    def test_what_went_wrong_is_said(self):
        with self.assertRaisesRegex(OSError, "Permission denied.*root"):
            self.copy(DENIED="1", NO_ROOT="1")
        self.asked.unlink()
        with self.assertRaisesRegex(OSError, "no phone"):
            self.copy(GONE="1")
        self.assertFalse(self.asked.exists())

    def test_matches_lie_in_a_folder_of_the_account(self):
        """As on a real phone; one that was kept by hand as well comes once, half a replay and one that is here do not come."""
        head = json.dumps({"roleInfo": {}, "playerInfo": [], "gameStartTime": 5}).encode("utf-8-sig")
        for name in ("RecentRecords/7_8/11", "RecentRecords/7_8/12", "SavingRecords/7_8/12", "SavingRecords/7_8/13", "RecentRecords/7_8/14"):
            file = self.there / f"{name}.abch"
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(head)
            if not name.endswith("14"):
                file.with_suffix(".abc").write_bytes(b"match")
        (self.here / "9").mkdir(parents=True)
        for end in ("abc", "abch"):
            (self.here / f"9/11.{end}").write_bytes(head)
        with mock.patch.dict(os.environ, self.world), mock.patch.object(paths, "GAME_FILES", str(self.there)), mock.patch.object(paths, "INPUT", self.here):
            self.assertEqual(set(matches.on_phone(matches.here())), {"12", "13"})
            self.assertEqual(sorted(update.copy_matches()), [f"{n}.{end}" for n in ("RecentRecords/7_8/12", "SavingRecords/7_8/13") for end in ("abc", "abch")])
            self.assertEqual((matches.on_phone(matches.here()), update.copy_matches()), ({}, []))
            self.assertEqual(set(matches.here()), {"11", "12", "13"})
            with mock.patch.object(paths, "GAME_FILES", str(self.home / "no-game")), self.assertRaises(OSError):
                matches.phone_files()

    def test_what_adb_does_to_line_ends_on_windows_is_undone(self):
        """There every "\\n" comes as "\\r\\n", in the bytes of a replay as in the words of its server, whose counts know nothing of it."""
        real, held = subprocess.run, bytes(range(256)) * 3 + b"\r\n\r\r\n\n"
        (self.there / "RecentRecords/1.abc").write_bytes(held)

        def run(argv, **how):
            done = real(argv, **how)
            done.stdout = done.stdout.replace(b"\n", b"\r\n")
            return done
        self.addCleanup(device._translates.cache_clear)
        for spoilt in (run, real):                                              # an adb that leaves them alone is left alone too
            device._translates.cache_clear()
            with mock.patch.object(device, "TRANSLATED", True), mock.patch.object(subprocess, "run", spoilt):
                self.assertEqual(self.copy(), ["RecentRecords/1.abc"])
            self.assertEqual((self.here / "RecentRecords/1.abc").read_bytes(), held)
            (self.here / "RecentRecords/1.abc").unlink()

    def server(self, rows, port=0):
        """An adb server that pushes these rows to everybody who asks, a byte at a time, and then hangs up; returns its port."""
        door = socket.create_server(("127.0.0.1", port))
        self.addCleanup(door.close)

        def wait():
            while True:
                try:
                    line = door.accept()[0]
                except OSError:
                    return
                with line, contextlib.suppress(OSError):                        # the one who asked may be gone before the end
                    if line.recv(99) == b"0012host:track-devices":
                        for byte in "OKAY" + "".join(f"{len(r):04x}{r}" for r in rows):
                            line.sendall(byte.encode())
        threading.Thread(target=wait, daemon=True).start()
        return door.getsockname()[1]

    def test_plugged_in_allowed_and_pulled(self):
        rows = ["", "7\tunauthorized\n", "7\tdevice\n", "7\tdevice\n", "7\tdevice\n8\toffline\n", "", "7\tdevice\n"]
        with mock.patch.dict(os.environ, {"ANDROID_ADB_SERVER_PORT": str(self.server(rows))}):
            states = device.watch(wait=0)
            self.assertEqual([next(states)[0] for _ in range(7)], ["", "unauthorized", "device", "", "device", "", "unauthorized"])
            states.close()

    def several(self, rows, about):
        """An adb that sees these phones and answers for each what about says; returns what the commands are then begun with, or the refusal."""
        def run(argv, timeout, **how):
            self.assertEqual(argv[:2], ["adb", "-s"])
            asked.append(argv[2])
            return subprocess.CompletedProcess(argv, 0, about[argv[2]].encode(), b"")
        asked = []
        world = {k: v for k, v in os.environ.items() if k != "ANDROID_SERIAL"} | {"ANDROID_ADB_SERVER_PORT": str(self.server(rows if isinstance(rows, list) else [rows]))}
        device._adb.cache_clear()
        self.addCleanup(device._adb.cache_clear)
        with mock.patch.dict(os.environ, world, clear=True), mock.patch.object(subprocess, "run", run):
            try:
                return device._adb(), asked
            except OSError as problem:
                return str(problem), asked

    def test_one_of_several_phones_is_read(self):
        game, none = "package:/data/app/base.apk\n", ""
        self.assertEqual(self.several("emulator-5554\toffline\n7\tdevice\n", {}), (("adb", "-s", "7"), []))       # nobody has to be asked
        self.assertEqual(self.several(["", "7\toffline\n", "7\tdevice\n"], {}), (("adb", "-s", "7"), []))               # the server has just started
        both = "emulator-5554\tdevice\n7\tdevice\n"
        self.assertEqual(self.several(both, {"emulator-5554": "E\nTab\n" + none, "7": "7\nPhone\n" + game})[0], ("adb", "-s", "7"))
        self.assertEqual(self.several(both, {"emulator-5554": "E\r\nTab\r\n" + game, "7": "7\r\nPhone\r\n" + game})[0],
                         "several phones, set ANDROID_SERIAL to one of: emulator-5554 (Tab), 7 (Phone)")
        self.assertIn("5554 (Tab emulator-5554), 7 (Tab 7)", self.several(both, {"emulator-5554": "E\nTab\n", "7": "7\nTab\n"})[0])     # nobody has it: all
        self.assertEqual(self.several("10.0.0.2:5555\tdevice\n7\tdevice\n", dict.fromkeys(["10.0.0.2:5555", "7"], "7\nPhone\n" + game))[0], ("adb", "-s", "7"))
        self.assertEqual(self.several("emulator-5554\toffline\n7\tunauthorized\n", {})[0], "no phone: emulator-5554 is offline, 7 is unauthorized")

    def test_an_emulator_that_sleeps_does_not_hide_the_phone(self):
        rows = ["8\toffline\n7\tunauthorized\n", "8\toffline\n7\tdevice\n", "7\tdevice\n", "8\toffline\n7\tdevice\n", "8\toffline\n"]
        with mock.patch.dict(os.environ, {"ANDROID_ADB_SERVER_PORT": str(self.server(rows))}):
            states, one = device.watch(wait=0), [{"serial": "7", "name": "7"}]
            self.assertEqual([next(states) for _ in range(4)], [("unauthorized", []), ("device", one), ("offline", []), ("", [])])
            states.close()

    def test_an_emulator_that_is_not_there_is_no_phone(self):
        """adb listed one behind whose door nobody answered, and the app said that a phone was plugged in and could not be read."""
        gone = "emulator-5562\toffline\n"
        rows = [gone, "emulator-5562\tconnecting\n", gone + "7\tdevice\n", gone, gone + "7\toffline\n", "10.0.0.2:5555\toffline\n", "emulator-5562\tdevice\n"]
        with mock.patch.dict(os.environ, {"ANDROID_ADB_SERVER_PORT": str(self.server(rows))}):
            states = device.watch(wait=0)
            self.assertEqual([next(states)[0] for _ in range(6)], ["", "device", "", "offline", "", "device"])
            states.close()

    def test_adb_only_starts_its_server(self):
        """Also one that does not come to an end with it; and without adb there is no phone, but no crash."""
        with socket.create_server(("127.0.0.1", 0)) as door:
            port = door.getsockname()[1]                                        # nobody listens there any more
        asked = []

        def run(argv, timeout, **how):
            asked.append(argv)
            self.server(["7\tdevice\n"], port)
            raise subprocess.TimeoutExpired(argv, timeout)
        with mock.patch.dict(os.environ, {"ADB_SERVER_SOCKET": f"tcp:127.0.0.1:{port}"}), mock.patch.object(subprocess, "run", run):
            states = device.watch(wait=0)
            self.assertEqual([next(states)[0] for _ in range(3)], ["device", "", "device"])
            states.close()
        self.assertEqual(asked, [["adb", "start-server"]])
        with socket.create_server(("127.0.0.1", 0)) as door:
            port = door.getsockname()[1]
        with mock.patch.dict(os.environ, {"PATH": str(self.home / "nowhere"), "ANDROID_ADB_SERVER_PORT": str(port)}):
            states = device.watch(wait=0)
            self.assertEqual(next(states), ("", []))
            states.close()


if __name__ == "__main__":
    unittest.main()

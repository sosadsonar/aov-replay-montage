"""The game's files out of the installed app and its hot patch, with an app and a server made here (aov/core/installed.py, ooz.py)."""
import hashlib
import io
import json
import lzma
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest
from unittest import mock
import zipfile
import zlib

from aov import paths
from aov.core import device, installed, ooz

COMPILER = any(map(shutil.which, ("c++", "clang++", "g++"))) or (ooz.SOURCE / ooz.NAME).is_file()
number = lambda n: bytes([0xff]) + n.to_bytes(8, "little")          # the longest way to write one is allowed too
md5 = lambda data: hashlib.md5(data).hexdigest()


def seven(files, block=100_000, packed_list=True):
    """A 7z archive as in the app: {name: bytes}, None for a folder; the blocks are Oodle's own "not packed"."""
    held = {n: d for n, d in files.items() if d is not None}
    whole, body = b"".join(held.values()), b""
    for at in range(0, len(whole), block):
        part = whole[at:at + block]
        body += struct.pack("<III", len(part), 0, len(part) + 2) + b"\xcc\x06" + part
    names = "".join(n + "\0" for n in files).encode("utf-16-le")
    none = [d is None for d in files.values()]
    flags = bytes(sum(b << 7 - k for k, b in enumerate(none[i:i + 8])) for i in range(0, len(none), 8))
    sizes = [len(d) for d in held.values()]
    head = (b"\x01\x04\x06" + number(0) + number(1) + b"\x09" + number(len(body)) + b"\0"
            + b"\x07\x0b" + number(1) + b"\0" + number(1) + b"\x01\x22\x0c" + number(len(whole)) + b"\0"
            + b"\x08\x0d" + number(len(sizes)) + b"\x09" + b"".join(map(number, sizes[:-1])) + b"\x0a\x01" + b"".join(struct.pack("<I", zlib.crc32(d)) for d in held.values()) + b"\0\0"
            + b"\x05" + number(len(files)) + b"\x0e" + number(len(flags)) + flags + b"\x11" + number(len(names) + 1) + b"\0" + names + b"\0\0")
    after = b""
    if packed_list:
        rule = {"id": lzma.FILTER_LZMA1, "lc": 3, "lp": 0, "pb": 2, "dict_size": 1 << 16}
        after = lzma.compress(head, lzma.FORMAT_RAW, filters=[rule])
        head = (b"\x17\x06" + number(len(body)) + number(1) + b"\x09" + number(len(after)) + b"\0" + b"\x07\x0b" + number(1) + b"\0" + number(1) + b"\x23\x03\x01\x01" + number(5)
                + b"\x5d" + struct.pack("<I", 1 << 16) + b"\x0c" + number(len(head)) + b"\0\0")
    return b"7z\xbc\xaf\x27\x1c\0\x04" + b"\0" * 4 + struct.pack("<QQI", len(body) + len(after), len(head), 0) + body + after + head


def patch(files, listed=True):
    """(.ifs, its .res) of {name: bytes}."""
    if listed:
        files = {**files, "(listfile)": "\r\n".join(n.replace("/", "\\") for n in files).encode()}
    body, rows, hashes = b"x" * 172, 0, b""
    for k, (name, data) in enumerate(files.items()):
        parts = [b"\x02" + zlib.compress(data[a:a + 0x4000]) for a in range(0, len(data), 0x4000)]
        parts = [p if len(p) < len(data[a:a + 0x4000]) else data[a:a + 0x4000] for p, a in zip(parts, range(0, len(data), 0x4000))]
        ends = [4 * (len(parts) + 1)]
        for p in parts:
            ends.append(ends[-1] + len(p))
        table, flags = struct.pack(f"<{len(ends)}I", *ends), 0x80000200
        if name == "(listfile)":
            lock, flags = installed.key(name), flags | 0x10000
            table, parts = installed.unlock(table, lock - 1, back=True), [installed.unlock(p, lock + n, back=True) for n, p in enumerate(parts)]
        stored = table + b"".join(parts)
        rows |= (len(body) | len(data) << 28 | len(stored) << 53 | flags << 78 | int.from_bytes(hashlib.md5(data).digest(), "little") << 110) << k * 238
        hashes += installed.name_hash(name).to_bytes(7, "little")
        body += stored
    head = struct.pack("<21I", 0, len(files), 238, 0, 28, 53, 78, 110, 110, 28, 25, 25, 32, 128, 0, 56, 0, 56, len(hashes), 0, 0)
    table = head + rows.to_bytes((len(files) * 238 + 7) // 8, "little") + hashes
    table = b"BET\x1a" + struct.pack("<II", 1, len(table)) + installed.unlock(table, installed.key("(block table)"), back=True)
    return body, b"\0" * 96 + b"nifs" + hashlib.md5(table).digest() + table


@unittest.skipUnless(COMPILER, "needs a C++ compiler")
class Decoder(unittest.TestCase):
    def test_what_epics_packer_packed(self):
        ooz.check()
        with self.assertRaises(ValueError):
            ooz.unpack(b"\xcc\x06short", 100)

    def test_the_words_for_other_processors_say_the_same(self):
        """Apple chips have no SSE2: ooz.h writes those few words out."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            plain = ooz.build(Path(folder, ooz.NAME), "-DOOZ_PLAIN")
            ooz._decoder.cache_clear()
            self.addCleanup(ooz._decoder.cache_clear)
            with mock.patch.object(ooz, "place", lambda: plain):
                ooz.check()

    def test_without_a_compiler_it_says_so(self):
        with mock.patch.object(shutil, "which", lambda *_: None), self.assertRaisesRegex(OSError, "no C\\+\\+ compiler"):
            ooz.build(Path("nowhere"))


@unittest.skipUnless(COMPILER, "needs a C++ compiler")
class Installed(unittest.TestCase):
    first = {"Databin/a.bytes": b"a" * 70_000, "Databin/b.bytes": bytes(range(256)) * 900, "assetbundle/m.assetbundle": b"model", "version.txt": b"1.0.0.1|5", "Databin": None}

    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.home, self.pulled, self.asked = Path(folder.name), [], []
        self.lab, self.work = self.home / "lab", self.home / "work"
        self.work.mkdir()
        apps = self.home / "app"
        apps.mkdir()
        self.code = {"arm64-v8a/libil2cpp.so": b"\x7fELF" * 60_000, "Managed/Metadata/global-metadata.dat": b"names" * 999, "arm64-v8a/other.so": b"o" * 5}
        for name, inside in (("base.apk", {"classes.dex": b""}), ("split_config.arm64_v8a.apk", {installed.CODE: seven(self.code)}), ("split_assetpack.apk", {installed.DATA: seven(self.first, packed_list=False)})):
            with zipfile.ZipFile(apps / name, "w") as pack:
                for member, data in inside.items():
                    pack.writestr(member, data)
        self.phone = {}

        def shell(command, timeout=0):
            if command.startswith("pm path"):
                return "".join(f"package:{p.as_posix()}\n" for p in sorted(apps.iterdir())).encode()
            if command.startswith("ls "):
                return "\n".join(self.phone).encode()
            return self.phone[command.removeprefix("cat ").strip("'").rpartition("/")[2]]

        def copy(source, target):
            self.pulled.append(Path(source).name)
            shutil.copyfile(source, target)

        def ask(address, first, count):
            self.asked.append((address, count))
            return self.ifs[first:first + count]
        for where, name, what in ((device, "shell", shell), (device, "copy", copy), (installed, "ask", ask)):
            taken = mock.patch.object(where, name, what)
            taken.start()
            self.addCleanup(taken.stop)

    def bring(self):
        self.pulled.clear(), self.asked.clear()
        held = [p.relative_to(self.lab).as_posix() for p in self.lab.rglob("*") if p.is_file()]
        return sorted(installed.resources("Resources/1.0", lambda n: None if n.startswith("ISPDiff") else self.lab / n, held, self.work, say=lambda *_: None))

    def here(self):
        return {p.relative_to(self.lab).as_posix(): p.read_bytes() for p in self.lab.rglob("*") if p.is_file()}

    def patched(self, files):
        self.ifs, index = patch(files)
        self.phone = {"filelistcheck.res": patch({n: d for n, d in self.first.items() if d})[1], "p.ifs.res": index,
                      "filelist.json": json.dumps({"filelist": [{"filename": "p.ifs", "url": "https://game.example/p.ifs"}]}).encode()}

    def test_library_and_metadata(self):
        self.assertEqual(installed.code(self.work), [md5(self.code[n]) for n in (installed.LIBRARY, installed.METADATA)])
        self.assertEqual((self.work / "libil2cpp.so").read_bytes(), self.code[installed.LIBRARY])
        self.assertEqual(self.pulled, ["split_config.arm64_v8a.apk"])           # the likely part first, and nothing of it stays
        self.assertEqual({p.name for p in self.work.iterdir()}, {"libil2cpp.so", "global-metadata.dat"})

    def test_a_game_that_was_never_patched(self):
        whole = {n: d for n, d in self.first.items() if d}
        self.assertEqual(self.bring(), sorted(whole))
        self.assertEqual((self.here(), self.asked, self.bring()), (whole, [], []))

    def test_only_what_the_patch_changed_comes_from_the_server(self):
        now = {"Databin/a.bytes": self.first["Databin/a.bytes"], "Databin/b.bytes": b"b" * 40_000 + bytes(range(256)) * 9, "assetbundle/m.assetbundle": b"model", "version.txt": b"1.0.0.2|6",
               "Databin/new.bytes": b"new" * 9, "ISPDiff/x": b"not wanted"}
        self.patched(now)
        wanted = {n: d for n, d in now.items() if not n.startswith("ISPDiff")}
        self.assertEqual(self.bring(), sorted(wanted))
        self.assertEqual(self.here(), wanted)
        self.assertEqual(self.pulled, ["split_assetpack.apk"])
        self.assertEqual({a for a, _ in self.asked}, {"https://game.example/p.ifs"})
        self.bring()
        self.assertEqual(self.pulled, [])                                       # all here: the app is not opened again
        (self.lab / "Databin/b.bytes").write_bytes(b"spoilt")                  # that one the patch has, so the app is not needed either
        self.assertEqual((self.bring(), self.pulled, self.here()), (["Databin/b.bytes"], [], wanted))

    def test_nothing_wrong_is_written(self):
        self.patched({"Databin/b.bytes": b"b" * 40_000})
        good, self.ifs = self.ifs, self.ifs.replace(b"x" * 172, b"y" * 172)
        self.ifs = good[:180] + bytes([good[180] ^ 1]) + good[181:]
        with self.assertRaises((ValueError, zlib.error, struct.error)):
            self.bring()
        self.assertNotIn("Databin/b.bytes", self.here())
        self.phone["p.ifs.res"] = self.phone["p.ifs.res"][:-1] + b"?"
        with self.assertRaisesRegex(ValueError, "damaged"):
            self.bring()
        self.phone["filelist.json"] = self.phone["filelist.json"].replace(b"https", b"http")
        with self.assertRaisesRegex(ValueError, "not https"):
            self.bring()

    def test_a_game_that_is_not_there(self):
        with mock.patch.object(device, "shell", lambda *_: b""), self.assertRaisesRegex(OSError, "not installed"):
            installed.code(self.work)
        with mock.patch.object(installed, "CODE", "lib/arm64-v8a/nothing.so"), self.assertRaisesRegex(OSError, "has no lib"):
            installed.code(self.work)


if __name__ == "__main__":
    unittest.main()

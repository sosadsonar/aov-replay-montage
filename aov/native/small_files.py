"""Decode the game's small resource files (magic 22 4A 67 00) that resource_batch.py leaves out.

    python -m aov.native.small_files            input/battle-data and input/bundles -> out/decoded-small.zip
    python -m aov.update                        copies input/battle-data from the phone and runs this

They are AES-CBC: 4 bytes magic, u32 real size, then the padded body. The key depends on the bare file name; the game's
own ResDReader.GetMixedKey works it out here, inside the VM, so no key is written down anywhere.
Every table and skill file below about 1 KB is stored this way.
"""
import struct
import subprocess
import zipfile

from aov import paths
from aov.native.battle import Engine

BATTLE_DATA = paths.INPUT / "battle-data"            # Resources/<build>/{Ages,Databin,AssetRefs,Config,...} from the phone
MAGIC = b"\x22\x4a\x67\x00"


class Decoder:
    def __init__(self):
        self.g = g = Engine(quiet=True)
        reader = g.cls("CommonLibs.FileModule.ResDReader")
        g.il2cpp("runtime_class_init", reader)
        self.iv = self.array(g.u64(g.u64(reader + 0xb8)))

    def array(self, p):
        return self.g.rd(p + 0x18, self.g.i32(p + 0x10))

    def decode(self, name, data):
        """data is the whole file, name its path; only the last part without extension enters the key."""
        stem = name.split("/")[-1].rsplit(".", 1)[0]
        key = self.array(self.g.run("ResDReader::GetMixedKey", self.g.il2cpp("string_new", stem.encode())))
        size, = struct.unpack_from("<I", data, 4)
        # the key is on openssl's command line for a moment: visible to other users of this PC, and it is the game's
        out = subprocess.run(["openssl", "enc", "-d", f"-aes-{8 * len(key)}-cbc", "-nopad", "-K", key.hex(),
                              "-iv", self.iv.hex()], input=data[8:], capture_output=True, check=True).stdout
        return out[:size]


def main():
    decoder, seen, bad, part = Decoder(), set(), [], paths.SMALL_ZIP.with_suffix(".part")
    with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as out:
        for root in (BATTLE_DATA, paths.BUNDLES):
            for path in sorted(p for p in root.rglob("*") if p.is_file()):
                name, data = path.relative_to(root).as_posix(), path.read_bytes()
                if data[:4] == MAGIC:
                    found = [(name, data)]
                elif data[:4] == b"PK\3\4":
                    with zipfile.ZipFile(path) as z:
                        found = [(f"{name}.contents/{i.filename}", z.read(i)) for i in z.infolist()]
                else:
                    continue
                for member, data in found:
                    if data[:4] == MAGIC and member not in seen:
                        seen.add(member)
                        plain = decoder.decode(member, data)
                        table = "/Databin/" in member and "/Client/" in member
                        if member.endswith(".xml") and b"<" not in plain[:5] or table and plain[:4] != b"MSES":
                            bad.append(member)
                        else:
                            out.writestr(member, plain)
    part.replace(paths.SMALL_ZIP)
    print(len(seen) - len(bad), "decoded,", len(bad), "failed", bad[:5])


if __name__ == "__main__":
    main()

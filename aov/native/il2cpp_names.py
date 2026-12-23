#!/usr/bin/env python3
"""Name the managed methods of libil2cpp.so using a restored global-metadata.dat.

Reads the stock v29 metadata written by il2cpp_meta.py, computes every image's
method count, then finds each image's Il2CppCodeGenModule in the library:
{moduleName*, uint32 methodPointerCount, methodPointers*, ...}. Pointers in an
Android ELF are R_AARCH64_RELATIVE relocations, so the scan reads their addends
from .rela.dyn instead of the (zero) slot bytes. methodPointers[rid - 1] is the
code for the method whose token row id is rid.

Output: TSV of address, image, Namespace.Type, method, token.
"""
import argparse
from collections import defaultdict
from pathlib import Path
import struct

import numpy as np
from elftools.elf.elffile import ELFFile

R_AARCH64_RELATIVE = 1027


class Metadata:
    def __init__(self, data):
        self.d = data
        self.sec = [struct.unpack_from("<II", data, at) for at in range(8, 256, 8)]

    def table(self, index, size):
        off, span = self.sec[index]
        return off, span // size

    def string(self, index):
        off = self.sec[2][0] + index          # header 0x18: identifier strings
        return self.d[off:self.d.index(b"\0", off)].decode("utf-8", "replace")

    def images(self):
        off, n = self.table(20, 40)           # header 0xA8
        for i in range(n):
            name, asm, tstart, tcount = struct.unpack_from("<iiii", self.d, off + 40 * i)
            yield self.string(name), tstart, tcount

    def types(self, start, count):
        off, _ = self.table(19, 88)           # header 0xA0
        for j in range(start, start + count):
            row = struct.unpack_from("<16i8H2I", self.d, off + 88 * j)
            yield j, self.string(row[0]), self.string(row[1]), row[9], row[16]

    def methods(self, start, count):
        off, _ = self.table(5, 32)            # header 0x30
        for k in range(start, start + count):
            name, declaring, ret, pstart, gc, token, flags, iflags, slot, pcount = \
                struct.unpack_from("<6i4H", self.d, off + 32 * k)
            yield self.string(name), token, gc


def relocations(library):
    with open(library, "rb") as handle:
        elf = ELFFile(handle)
        section = elf.get_section_by_name(".rela.dyn")
        raw = np.frombuffer(section.data(), dtype=np.dtype([("off", "<u8"), ("info", "<u8"), ("add", "<i8")]))
    raw = raw[(raw["info"] & 0xFFFFFFFF) == R_AARCH64_RELATIVE]
    order = np.argsort(raw["off"])
    return raw["off"][order], raw["add"][order].astype(np.uint64)


def name_methods(library, metadata):
    meta = Metadata(metadata)
    offsets, addends = relocations(library)
    pointer = dict(zip(offsets.tolist(), addends.tolist()))
    lib = open(library, "rb").read()

    def u32_at(vaddr):
        # data segments: vaddr - file offset delta is found from program headers
        for vbase, size, fbase in loads:
            if vbase <= vaddr < vbase + size:
                return struct.unpack_from("<I", lib, fbase + vaddr - vbase)[0]
        return None

    with open(library, "rb") as handle:
        loads = [(s["p_vaddr"], s["p_filesz"], s["p_offset"])
                 for s in ELFFile(handle).iter_segments() if s["p_type"] == "PT_LOAD"]

    by_count = defaultdict(list)
    for o in offsets.tolist():
        if o + 16 in pointer and o in pointer:
            value = u32_at(o + 8)
            if value:
                by_count[value].append(o)

    rows, modules = [], {}
    for image, tstart, tcount in meta.images():
        methods = []
        for _, tname, ns, mstart, mcount in meta.types(tstart, tcount):
            full = f"{ns}.{tname}" if ns else tname
            for name, token, gc in meta.methods(mstart, mcount):
                methods.append((token & 0xFFFFFF, full, name, token, gc))
        count = max((m[0] for m in methods), default=0)
        if not count:
            continue
        # A module struct: name pointer at +0, count at +8, method pointer array
        # at +16. Some module names are stored XOR 0x5D; accept either
        # spelling, or the only struct carrying this exact method count.
        candidates = by_count.get(count, [])
        hits = [o for o in candidates if image in (_c_string(lib, loads, pointer[o]),
                                                   _c_string(lib, loads, pointer[o], 0x5D))]
        if not hits and len(candidates) == 1:
            hits = candidates
        if len(hits) != 1:
            modules[image] = {"methods": count, "module_candidates": len(hits)}
            continue
        array = pointer[hits[0] + 16]
        modules[image] = {"methods": count, "module": hits[0], "method_pointers": array}
        for rid, full, name, token, gc in methods:
            address = pointer.get(array + 8 * (rid - 1), 0)
            if address:
                rows.append((address, image, full, name, token))
    return rows, modules


def _c_string(lib, loads, vaddr, key=0):
    for vbase, size, fbase in loads:
        if vbase <= vaddr < vbase + size:
            start = fbase + vaddr - vbase
            end = lib.find(bytes([key]), start, start + 512)
            if end < 0:
                return None
            return bytes(b ^ key for b in lib[start:end]).decode("utf-8", "replace")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("library", type=Path)
    parser.add_argument("metadata", type=Path, help="restored metadata from il2cpp_meta.py")
    parser.add_argument("output", type=Path, help="new TSV file")
    args = parser.parse_args()
    rows, modules = name_methods(args.library, args.metadata.read_bytes())
    for image, info in modules.items():
        if "module" not in info:
            print(f"unlinked {image}: {info}")
    with args.output.open("x") as handle:
        handle.write("address\timage\ttype\tmethod\ttoken\n")
        for address, image, full, name, token in sorted(rows):
            handle.write(f"{address:#x}\t{image}\t{full}\t{name}\t{token:#x}\n")
    print(f"named {len(rows)} methods in {sum('module' in i for i in modules.values())}/{len(modules)} images")


if __name__ == "__main__":
    main()

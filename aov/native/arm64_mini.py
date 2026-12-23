"""Tiny ARM64 interpreter for short, straight-line routines in libil2cpp.so.

It exists to run the game's own data-decoding helpers (for example the
global-metadata header unscrambler) on files offline, without re-typing their
constants. Only the instructions those helpers use are implemented; anything
else raises NotImplementedError so a silent mistranslation cannot happen.
"""
import re
import struct

import capstone
from elftools.elf.elffile import ELFFile

MASK64 = (1 << 64) - 1


class Image:
    """Read-only view of an ELF file addressed by virtual address."""

    def __init__(self, path):
        self.file = open(path, "rb")
        self.loads = [(s["p_vaddr"], s["p_filesz"], s["p_offset"])
                      for s in ELFFile(self.file).iter_segments() if s["p_type"] == "PT_LOAD"]

    def read(self, address, size):
        for vaddr, filesz, offset in self.loads:
            if vaddr <= address and address + size <= vaddr + filesz:
                self.file.seek(offset + address - vaddr)
                return self.file.read(size)
        raise ValueError(f"address {address:#x} is outside the file-backed image")


class Machine:
    def __init__(self, image):
        self.image = image
        self.x = [0] * 32
        self.v = [bytearray(16) for _ in range(32)]
        self.buffers = {}          # base -> bytearray
        self.next_base = 0x7000_0000_0000
        self.md = capstone.Cs(capstone.CS_ARCH_ARM64, capstone.CS_MODE_ARM)

    def buffer(self, data):
        base = self.next_base
        self.next_base += 0x1_0000_0000
        self.buffers[base] = bytearray(data)
        return base

    # memory -------------------------------------------------------------
    def load(self, address, size):
        for base, buf in self.buffers.items():
            if base <= address < base + len(buf):
                start = address - base
                if start + size > len(buf):
                    raise ValueError("read past buffer end")
                return bytes(buf[start:start + size])
        return self.image.read(address, size)

    def store(self, address, data):
        for base, buf in self.buffers.items():
            if base <= address < base + len(buf):
                start = address - base
                if start + len(data) > len(buf):
                    raise ValueError("write past buffer end")
                buf[start:start + len(data)] = data
                return
        raise ValueError(f"write to unmapped address {address:#x}")

    # registers ----------------------------------------------------------
    def reg(self, name):
        if name in ("xzr", "wzr"):
            return 0
        if name == "sp":
            return self.x[31]
        value = self.x[int(name[1:])]
        return value & 0xFFFFFFFF if name[0] == "w" else value

    def set_reg(self, name, value):
        if name in ("xzr", "wzr"):
            return
        index = 31 if name == "sp" else int(name[1:])
        self.x[index] = value & (0xFFFFFFFF if name[0] == "w" else MASK64)

    def vreg(self, name):
        return self.v[int(re.match(r"[vqdsb](\d+)", name).group(1))]

    @staticmethod
    def width(name):
        return {"q": 16, "d": 8, "s": 4}[name[0]]

    def address(self, operand):
        m = re.fullmatch(r"\[(\w+)(?:, #(-?0x[0-9a-f]+|-?\d+))?\](!)?", operand)
        if not m:
            raise NotImplementedError(f"addressing mode {operand}")
        return (self.reg(m.group(1)) + int(m.group(2) or "0", 0)) & MASK64

    # execution ----------------------------------------------------------
    def run(self, entry, max_steps=100_000):
        pc = entry
        for _ in range(max_steps):
            insn = next(self.md.disasm(self.image.read(pc, 4), pc))
            if insn.mnemonic == "ret":
                return
            self.step(insn)
            pc += 4
        raise RuntimeError("step limit reached")

    def step(self, insn):
        op, args = insn.mnemonic, [a.strip() for a in re.split(r",\s*(?![^\[]*\])", insn.op_str)]
        if op == "adrp":
            self.set_reg(args[0], int(args[1][1:], 0))
        elif op in ("mov", "movz") and args[1].startswith("#"):
            self.set_reg(args[0], int(args[1][1:], 0))
        elif op == "movk":
            shift = int(args[2].split("#")[1], 0) if len(args) > 2 else 0
            old = self.reg(args[0])
            value = (old & ~(0xFFFF << shift)) | (int(args[1][1:], 0) << shift)
            self.set_reg(args[0], value)
        elif op == "mov" and ".d[" in args[0]:
            dst, di = re.match(r"(v\d+)\.d\[(\d)\]", args[0]).groups()
            src, si = re.match(r"(v\d+)\.d\[(\d)\]", args[1]).groups()
            chunk = bytes(self.vreg(src)[int(si) * 8:int(si) * 8 + 8])
            self.vreg(dst)[int(di) * 8:int(di) * 8 + 8] = chunk
        elif op == "mov" and args[0][0] in "xw" and args[1][0] in "xw":
            self.set_reg(args[0], self.reg(args[1]))
        elif op == "dup":
            lanes = args[0].split(".")[1]
            count, size = {"2s": (2, 4), "4s": (4, 4)}[lanes]
            value = self.reg(args[1]) & 0xFFFFFFFF
            out = struct.pack("<I", value) * count
            self.vreg(args[0])[:] = out.ljust(16, b"\0")
        elif op in ("ldr", "ldur"):
            size = self.width(args[0]) if args[0][0] in "qds" else (8 if args[0][0] == "x" else 4)
            data = self.load(self.address(args[1]), size)
            if args[0][0] in "qds":
                self.vreg(args[0])[:] = data.ljust(16, b"\0")
            else:
                self.set_reg(args[0], int.from_bytes(data, "little"))
        elif op == "ldp":
            size = self.width(args[0])
            base = self.address(args[2])
            for i, name in enumerate(args[:2]):
                self.vreg(name)[:] = self.load(base + i * size, size).ljust(16, b"\0")
        elif op in ("str", "stur"):
            size = self.width(args[0]) if args[0][0] in "qds" else (8 if args[0][0] == "x" else 4)
            if args[0][0] in "qds":
                data = bytes(self.vreg(args[0])[:size])
            else:
                data = self.reg(args[0]).to_bytes(size, "little")
            self.store(self.address(args[1]), data)
        elif op == "stp" and args[0][0] in "qd":
            size = self.width(args[0])
            base = self.address(args[2])
            for i, name in enumerate(args[:2]):
                self.store(base + i * size, bytes(self.vreg(name)[:size]))
        elif op in ("add", "eor") and args[0].startswith("v"):
            lanes = args[0].split(".")[1]
            total = {"2s": 8, "4s": 16, "8b": 8, "16b": 16}[lanes]
            a = bytes(self.vreg(args[1])[:total])
            b = bytes(self.vreg(args[2])[:total])
            if op == "eor":
                out = bytes(x ^ y for x, y in zip(a, b))
            else:
                n = total // 4
                out = struct.pack(f"<{n}I", *[(x + y) & 0xFFFFFFFF for x, y in
                                              zip(struct.unpack(f"<{n}I", a), struct.unpack(f"<{n}I", b))])
            self.vreg(args[0])[:] = out.ljust(16, b"\0")
        elif op == "ext":
            n = int(args[3][1:], 0)
            total = 16 if args[0].endswith("16b") else 8
            joined = bytes(self.vreg(args[1])[:total]) + bytes(self.vreg(args[2])[:total])
            self.vreg(args[0])[:] = joined[n:n + total].ljust(16, b"\0")
        else:
            raise NotImplementedError(f"{insn.address:#x}: {op} {insn.op_str}")

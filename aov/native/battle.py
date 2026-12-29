"""Play a recorded match with the game's own battle code (NucleusDrive.Logic in libil2cpp.so) on this PC.

    python -m aov.native.battle 1234567890 [--seconds 120] [--quiet]     -> out/native-battle/<match>.pkl.gz

The game reads the .abc itself (LWatchController.StartReplay), loads its own tables, map, skills and behaviour trees,
and LFramework.Update then advances one 66 ms frame per call. Nothing of the match is modelled here: this file only
hands over files, Unity's maths (engine_stubs) and the few start-up steps the app outside the battle code does.
docs/NATIVE_VM.md explains the order of those steps and what each failure looks like.

With all of the game's files present the result is the real match (see docs/NATIVE_VM.md). It needs them all: files that
are not on this PC are listed as "missing", and a single wrong hit soon turns it into a different match.
"""
import argparse
import bisect
import collections
import functools
import gzip
import os
from pathlib import Path
import pickle
import re
import struct
import sys
import time
import zipfile

import numpy as np
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE, UC_HOOK_MEM_UNMAPPED
from unicorn.arm64_const import UC_ARM64_REG_PC, UC_ARM64_REG_X0, UC_ARM64_REG_X30

from aov import paths
from aov.native import engine_stubs
from aov.native.build import RECOVER, Fields, Missing, overload, places, static_address
from aov.native.events import EventLog
from aov.native.vm import HEAP, IMAGE, TRAP, Game, Libc, M

OUT = paths.OUT / "native-battle"
MAPS = 0x5800000000
LOG_LEVELS = ("error", "fatal", "warning", "info", "verbose", "debug")
SIGHT = 3                                              # frames between two looks at who sees whom, .2 s
VERSION = 4                                            # of the record play() writes
HERO_COLUMNS = "x z facing_x facing_z hp level gold behaviour skill y".split()


@functools.lru_cache(maxsize=1)
def names():
    """([address], ["Type::method"], {"Type::method": [addresses]}), sorted by address."""
    rows = []
    for line in open(paths.NATIVE / "il2cpp-names.tsv", encoding="utf8"):
        address, _, kind, method = line.rstrip("\n").split("\t")[:4]
        if address.startswith("0x") and address != "0x0":
            rows.append((int(address, 16), kind.rsplit(".", 1)[-1] + "::" + method))
    rows.sort()
    by_name = {}
    for address, name in rows:
        by_name.setdefault(name, []).append(address)
    return [r[0] for r in rows], [r[1] for r in rows], by_name


def where(address):
    starts, labels, _ = names()
    i = bisect.bisect_right(starts, address) - 1
    return f"{labels[i]}+{address - starts[i]:#x}" if i >= 0 and address - starts[i] < 0x8000 else hex(address)


class Resources:
    """The game's resource folder, served from the decoded archives by the paths the C# code asks for."""
    ROOTS = "", "ages/", "behaviac/", "btdata/", "behaviac/btdata/"

    def __init__(self):
        self.where, self.missing = {}, collections.Counter()
        for archive in (paths.DECODED_ZIP, paths.SMALL_ZIP):
            if archive.exists():
                z = zipfile.ZipFile(archive)
                for name in z.namelist():
                    key = re.sub(r"^(Resources|Extra)/[^/]+/", "", name)
                    self.where.setdefault(re.sub(r"[^/]*\.pkg\.bytes\.contents/", "", key).lower(), (z, name))

    def find(self, path):
        key = path.replace("\\", "/").lower().lstrip("/")
        return next((r + key + e for e in ("", ".bytes", ".xml") for r in self.ROOTS if r + key + e in self.where), None)

    def read(self, path):
        key = self.find(path)
        if key is None:
            self.missing[path] += 1
            return None
        z, name = self.where[key]
        return z.read(name)


class Engine(Game):
    """Game plus what a battle needs around it: resource files, an in-memory disk, engine calls, logs, snapshots."""
    KEEP = "brk free sizes tls th now files fd maps errno clock keys api vfs dirs traps names idle handles".split()

    def __init__(self, snapshot=None, quiet=False):
        self.vfs, self.dirs = {}, {"/", "/data", "/data/il2cpp", "/tmp", "/replay"}
        self.handles, self.gametime, self.quiet = {}, 0.0, quiet
        self.logs, self.throws, self.reports = collections.Counter(), collections.Counter(), []
        self.resources, self.zero = Resources(), 0
        if snapshot:
            Libc.__init__(self, False, image=IMAGE)
            self.uc.hook_add(UC_HOOK_MEM_UNMAPPED, lambda uc, t, a, s, v, _: setattr(self, "fault", hex(a)) or False)
            self.restore(snapshot)
        else:
            super().__init__()
        for address, kind in places()["throws"]:
            self.uc.hook_add(UC_HOOK_CODE, lambda *_, kind=kind: self.throws.update([(kind, self.trace(3)[-1])]),
                             begin=address, end=address)
        by_name = names()[2]
        for method, answer in {
                "LFileManagerMobile::OpenRead": self.open_read, "LFileManagerMobile::Halt": lambda: 0,
                "LFileManagerMobile::Exists": lambda: int(self.resources.find(self.text(self.x(1))) is not None),
                "NDLog::ReportCriticalException": self.report, "log::is_enable_for": lambda: 0}.items():
            for address in by_name[method]:
                self.replace(address, answer)
        for level in LOG_LEVELS:
            for address in by_name["log::" + level]:
                self.replace(address, functools.partial(self.log, level))
        for name, addresses in by_name.items():
            if name.startswith("log_invoker::__api"):
                self.replace(addresses[0], functools.partial(self.log_library, name))
        if not self.resources.find("Databin/Client/Battle/ResPolarInfoCfg.bytes"):
            self.replace(self.address("PolarManager::InitData"), lambda: 0)     # reads its table without checking
        self.byte, self.stream = self.cls("System.Byte"), self.cls("System.IO.MemoryStream")
        self.stream_ctor, self.at = overload(self, "stream"), Fields(self)
        engine_stubs.install(self)

    # --- calling and replacing
    def addresses(self, name):
        if name not in names()[2]:
            raise Missing(f"this build has no method {name}")
        return names()[2][name]

    def address(self, name):
        found, = self.addresses(name)
        return found

    def run(self, name, *args, seconds=600):
        """Call "Type::method" (or an address) from outside."""
        return self.go(name if isinstance(name, int) else self.address(name), *args, 0, seconds=seconds)

    def napi(self, name, *args):
        """An il2cpp_* function from inside an answer to the game."""
        return self.nested(self.api["il2cpp_" + name], *args)

    def replace(self, address, answer):
        """answer() stands in for the function at address; None leaves the result register alone."""
        def hook(uc, *_):
            back = uc.reg_read(UC_ARM64_REG_X30)
            result = answer()
            if result is not None:
                uc.reg_write(UC_ARM64_REG_X0, result & M)
            uc.reg_write(UC_ARM64_REG_PC, back)
        self.uc.hook_add(UC_HOOK_CODE, hook, begin=address, end=address)

    def icall(self, name, answer):
        """answer(machine) replies to the Unity engine call name."""
        self.py[name] = answer
        if name not in self.traps:
            self.traps.append(name)
            self.il2cpp("add_internal_call", name.encode(), TRAP + 16 * (len(self.traps) - 1))

    def singleton(self, full_name):
        kind = self.cls(full_name)
        while kind:
            method = self.il2cpp("class_get_method_from_name", kind, b"GetInstance", 0)
            if method:
                return self.go(self.u64(method), method)
            kind = self.il2cpp("class_get_parent", kind)
        raise KeyError(full_name)

    # --- looking at objects
    def i32(self, address):
        return struct.unpack("<i", self.rd(address, 4))[0]

    def text(self, string):
        return self.rd(string + 12, 2 * self.i32(string + 8)).decode("utf-16le", "replace") if string else None

    def class_name(self, obj):
        return self.s(self.u64(self.u64(obj) + 0x10)).decode()

    def fields(self, obj):
        """{field: offset} of an object, base classes included."""
        kind, found = self.u64(obj), {}
        while kind:
            it = self.alloc(8)
            self.wr(it, bytes(8))
            while field := self.napi("class_get_fields", kind, it):
                if not self.napi("field_get_flags", field) & 0x10:
                    found.setdefault(self.s(self.napi("field_get_name", field)).decode(), self.napi("field_get_offset", field))
            kind = self.napi("class_get_parent", kind)
        return found

    def trace(self, n=20):
        return [where(int(a, 16)) for a in self.back()][:n]

    def called(self, action):
        """(result of action(), names of every known method it entered)"""
        starts, seen = set(names()[0]), []
        hook = self.uc.hook_add(UC_HOOK_BLOCK, lambda uc, a, s, _: seen.append(a) if a in starts else None)
        self.uc.ctl_flush_tb()                  # hooks do not reach code that is already translated
        result = action()
        self.uc.hook_del(hook)
        self.uc.ctl_flush_tb()
        return result, [where(a).split("+")[0] for a in seen]

    # --- answers to the game
    def open_read(self):
        data = self.resources.read(self.text(self.x(1)))
        if data is None:
            return 0
        array = self.napi("array_new", self.byte, len(data))
        self.wr(array + 0x18, data)
        stream = self.napi("object_new", self.stream)
        self.nested(self.stream_ctor, stream, array, 0)
        return stream

    def log(self, level):
        try:
            message = self.text(self.x(1))
        except Exception:
            message = "?"
        self.logs[level, message] += 1
        if level in ("error", "fatal") and self.logs[level, message] == 1 and not self.quiet:
            print("  log", level, message, "|", " < ".join(self.trace(5)))
        return 0

    def log_library(self, name):
        if "bitmap" in name or "masks" in name:
            if not self.zero:
                self.zero = self.alloc(4096)
                self.wr(self.zero, bytes(4096))
            return self.zero
        return int("create" in name)

    def report(self):
        """An exception the battle code caught: the rest of that update was skipped."""
        found = []
        for i in range(4):
            obj = self.x(i)
            try:
                kind = self.class_name(obj) if obj > HEAP else ""
                if kind == "String":
                    found.append(self.text(obj)[:300])
                elif kind.endswith("Exception"):
                    found.append(kind + ": " + str(self.text(self.u64(obj + self.fields(obj)["_message"]))))
            except Exception:
                found.append("?")
        self.reports.append((self.gametime, found, self.trace(12)))
        if len(self.reports) < 20:
            print("  EXCEPTION", found, "|", " < ".join(self.trace(12)))
        return 0

    # --- in-memory disk
    def path(self, p):
        return "/" + self.s(p).decode(errors="replace").strip("/")

    def fail(self, errno):
        self.wr(self.errno, struct.pack("<I", errno))
        return M

    def c_open(self, p, flags, mode):
        name = self.path(p)
        if name.endswith("global-metadata.dat"):
            return super().c_open(p)
        if name in self.dirs:
            data = b""
        elif name in self.vfs or flags & 0o100:
            data = self.vfs.setdefault(name, bytearray())
            if flags & 0o1000:
                del data[:]
        else:
            return self.fail(2)
        self.fd += 1
        self.files[self.fd] = [data, 0, name]
        return self.fd

    def c_write(self, fd, data, n):
        f = self.files.get(fd & 0xffffffff)
        if f and isinstance(f[0], bytearray):
            f[0][f[1]:f[1] + n] = self.rd(data, n)
            f[1] += n
        return n

    def c_pwrite(self, fd, data, n, offset):
        self.files[fd & 0xffffffff][0][offset:offset + n] = self.rd(data, n)
        return n

    def c_stat(self, p, buffer):
        name = self.path(p)
        if name.endswith("global-metadata.dat"):
            return super().c_stat(p, buffer)
        if name in self.vfs:
            return self.st(buffer, len(self.vfs[name]))
        if name in self.dirs:
            self.st(buffer, 4096)
            self.wr(buffer + 16, struct.pack("<I", 0o40755))
            return 0
        return self.fail(2)

    c_lstat = c_stat

    def c_mkdir(self, p, mode):
        self.dirs.add(self.path(p))
        return 0

    def c_access(self, p, mode):
        return 0 if self.path(p) in self.vfs or self.path(p) in self.dirs else self.fail(2)

    def c_unlink(self, p):
        self.vfs.pop(self.path(p), None)
        return 0

    c_remove = c_unlink

    def c_ftruncate(self, fd, n):
        data = self.files[fd & 0xffffffff][0]
        del data[n:]
        data.extend(bytes(n - len(data)))
        return 0

    def c_flock(self, fd, how): return 0
    def c_fsync(self, fd): return 0
    def c_fdatasync(self, fd): return 0
    def c_dlerror(self): return self.cstr(b"no such library")
    def c_lrand48(self): return 1234567
    def c_srand48(self, seed): return 0

    # --- snapshots (about 700 MB; restoring takes 2 s where loading takes 2 minutes)
    def snapshot(self, path):
        memory = []
        for begin, last, _ in self.uc.mem_regions():
            if begin not in (TRAP, 0x3000001000):
                end = {HEAP: self.brk, MAPS: self.maps}.get(begin, last + 1)
                memory.append((begin, last + 1 - begin, bytes(self.uc.mem_read(begin, ((end + 0xfff) & ~0xfff) - begin))))
        state = {k: getattr(self, k) for k in self.KEEP}
        with open(path, "wb") as f:
            pickle.dump((memory, state, [self.uc.reg_read(r) for r in self.REGS]), f, 5)

    def restore(self, path):
        with open(path, "rb") as f:
            memory, state, registers = pickle.load(f)
        have = {begin for begin, _, _ in self.uc.mem_regions()}
        for begin, size, data in memory:
            if begin not in have:
                self.uc.mem_map(begin, size)
            self.uc.mem_write(begin, data)
        for k, v in state.items():
            setattr(self, k, v)
        for r, v in zip(self.REGS, registers):
            self.uc.reg_write(r, v)


class Battle:
    """One recorded match inside an Engine, ready at frame 0 after load()."""

    def __init__(self, match, snapshot=None, quiet=False):
        self.match, self.out = match, OUT
        self.g = Engine(snapshot, quiet)
        if snapshot:
            self.bind()

    def step(self, title, action):
        start = time.time()
        result = action()
        print(f"{title}: {time.time() - start:.1f} s", flush=True)
        return result

    def load(self):
        g = self.g
        if not g.resources.find("Databin/Client/Actor/battleParam.bytes"):
            raise SystemExit("the small game files are missing: run python -m aov.native.small_files --fetch")
        data = g.new("NucleusDrive.DataCenter.DataManager")
        g.run("DataManager::.ctor", data)
        self.step("tables", lambda: g.run(overload(g, "reload"), g.u64(data + g.at.tables), 7, 1, 0, seconds=900))
        g.run("BTConfig::SetBTConfig")            # registers the methods behaviour trees call; without it nobody walks
        context = g.alloc(64)
        g.wr(context, bytes(64))
        core = g.singleton("NucleusDrive.Logic.LLogicCore")
        g.run("LLogicCore::CreateLogicCore", core, data, context, 0)
        g.run("LLogicCore::StartDesk", core, 0)
        framework = g.new("NucleusDrive.Logic.LFramework")
        g.run("LFramework::.ctor", framework, core)
        view = g.new("NucleusDrive.Share.LVPipe")
        g.run("LVPipe::.ctor", view)
        g.run("PipeConnector::ConnectorPipes", g.u64(framework + g.at.view_pipe), view)
        g.run("LLogicCore::AddDeskInstance", core, framework)
        g.run("LLogicCore::SetCurUpdatingDesk", core, framework)
        g.handles.update(framework=framework)
        g.wr(static_address(g, *RECOVER), b"\1")
        g.vfs["/replay/m.abc"] = bytearray(paths.replay(self.match).read_bytes())
        text = lambda s: g.il2cpp("string_new", s.encode())
        g.run("LWatchController::StartReplay", g.u64(framework + g.at.watch), text("/replay/m.abc"), text(""), 0, 0)
        self.step("match", self.load_match)
        self.bind()

    def load_match(self):
        g, at, framework = self.g, self.g.at, self.g.handles["framework"]
        for _ in range(60):
            self.update()
            battle = g.u64(framework + at.battle)
            if battle and g.i32(battle + at.battle_state) == 5:             # BattleState.eFighting
                g.handles["battle"] = battle
                g.wr(g.u64(framework + at.frame_sync) + at.stepping, b"\1")     # one frame per update
                return
            loader = battle and g.u64(battle + at.game_info) and g.u64(g.u64(battle + at.game_info) + at.loader)
            if loader:
                g.wr(loader + at.loader_waits, b"\0")            # "the view has finished loading"
        raise RuntimeError("the battle did not start")

    def bind(self):
        g, at = self.g, self.g.at
        self.frames = g.u64(g.handles["framework"] + at.frame_sync)
        self.manager = g.u64(g.handles["battle"] + at.actor_manager)
        self.heroes = self.actors(at.heroes)
        self.values = [g.u64(a + at.value) for a in self.heroes]
        self.ids, self.camps, self.players, self.objects = (
            [g.i32(a + offset) for a in self.heroes] for offset in (at.config, at.camp, at.player, at.id))
        self.casts, self.deaths, self.names = [], [], {}
        for name, record in (("LObjWrapper::NtfUseSKill", self.on_cast), ("CPlayerKDAStat::OnActorDead", self.on_death)):
            address = g.address(name)
            g.uc.hook_add(UC_HOOK_CODE, record, begin=address, end=address)
        self.events = EventLog(self)
        g.uc.ctl_flush_tb()

    def update(self):
        self.g.gametime += 0.066
        self.g.run("LFramework::Update", self.g.handles["framework"])

    @property
    def frame(self):
        return self.g.i32(self.frames + self.g.at.frame_number)

    # --- what is written down. The two hooks only read memory: calling the game from a hook would fire it again.
    def actors(self, offset):
        """The LActorRoot objects of one List<PoolObjHandle<LActorRoot>> of the actor manager."""
        g, found = self.g, self.g.u64(self.manager + offset)
        count = g.i32(found + 0x10)
        return struct.unpack(f"<{2 * count}Q", g.rd(g.u64(found + 8) + 0x18, 16 * count))[1::2] if count else ()

    def action(self, skill):
        """ActionName of a BaseSkill (path of the action file, without extension); strings never move."""
        pointer = self.g.u64(skill + self.g.at.skill_action)
        if pointer not in self.names:
            self.names[pointer] = self.g.text(pointer) or ""
        return self.names[pointer]

    def object_id(self, actor):
        return self.g.i32(actor + self.g.at.id) if actor else 0

    def pose(self, actor):
        """(x, y, z, forward x, y, z)"""
        g, at = self.g, self.g.at
        return struct.unpack("<3i", g.rd(actor + at.place, 12)) + struct.unpack("<3i", g.rd(actor + at.forward, 12))

    def cryptic(self, value, offset):
        """A CrypticInt32: two words, value = a ^ b."""
        a, b = struct.unpack("<2I", self.g.rd(value + offset, 8))
        return a ^ b

    def on_cast(self, *_):
        """An accepted skill or basic attack, by any actor (InternalUseSkill calls this last, with the skill running)."""
        g, at = self.g, self.g.at
        actor = g.u64(g.x(0) + at.owner_actor)
        skill = g.u64(g.u64(actor + at.skills) + at.skill_last)
        context, running = g.u64(skill + at.skill_context), g.u64(skill + at.skill_running)
        speed = struct.unpack("<2q", g.rd(running + at.action_speed, 16)) if running else (1, 1)
        self.casts.append(dict(frame=self.frame, actor=self.object_id(actor), skill=g.i32(skill + at.skill_id),
                               action=self.action(skill), slot=g.i32(context + at.use_slot), appoint=g.i32(context + at.use_appoint),
                               target=g.i32(context + at.use_target), vector=struct.unpack("<3i", g.rd(context + at.use_vector, 12)),
                               position=self.pose(actor)[:3], speed=speed[0] / speed[1] if speed[1] else 1.0))

    def on_death(self, *_):
        g, event = self.g, self.g.x(1)
        victim, killer, first, owner = (g.u64(event + 8 + 16 * i) for i in range(4))
        self.deaths.append(dict(frame=self.frame, victim=self.object_id(victim), killer=self.object_id(killer),
                                owner=self.object_id(owner), revives=g.rd(event + 0x40, 1) != b"\0"))

    def heroes_now(self):
        """One row per hero, columns HERO_COLUMNS, in the game's units (1000 = 1 u; the scene's z has the other sign)."""
        g, at, rows = self.g, self.g.at, []
        for actor, value in zip(self.heroes, self.values):
            x, y, z, fx, _, fz = self.pose(actor)
            skill = g.u64(g.u64(actor + at.skills) + at.skill_now)
            running = skill and g.u64(skill + at.skill_running)
            rows.append((x, z, fx, fz, *(self.cryptic(value, o) for o in (at.hp, at.level, at.gold)),
                         g.i32(g.u64(actor + at.control) + at.behaviour), g.i32(skill + at.skill_id) if running else 0, y))
        return rows

    def units_now(self, frame, units):
        """Minions, monsters and buildings: appends (frame, x, z, fx, fz, hp, behaviour, y) to units[object id]["rows"]."""
        g, at = self.g, self.g.at
        for offset in (at.monsters, at.organs):
            for actor in self.actors(offset):
                key = g.i32(actor + at.id)
                if key not in units:
                    units[key] = dict(rows=[], **{name: g.i32(actor + getattr(at, name)) for name in ("config", "kind", "camp", "host")})
                x, y, z, fx, _, fz = self.pose(actor)
                units[key]["rows"].append((frame, x, z, fx, fz, self.cryptic(g.u64(actor + at.value), at.hp),
                                           g.i32(g.u64(actor + at.control) + at.behaviour), y))

    def bullets_now(self, frame, bullets):
        """Projectiles that run an action of their own: appends (frame, x, y, z) to bullets[object id]["rows"]."""
        g, at = self.g, self.g.at
        for actor in self.actors(at.bullets):
            key = g.i32(actor + at.id)
            if key not in bullets:
                control = g.u64(actor + at.control)
                owner, skill = g.u64(control + at.bullet_owner), g.u64(control + at.bullet_skill)
                action = self.action(skill) if skill else ""
                bullets[key] = dict(owner=self.object_id(owner), action=action, rows=[])
            if bullets[key]["action"]:
                bullets[key]["rows"].append((frame, *self.pose(actor)[:3]))

    def max_hp(self):
        return [self.g.run("ValuePropertyComponent::get_actorHpTotal", v) & 0xffffffff for v in self.values]

    def sight_now(self):
        """Per hero: 1 the other side sees it (the game's own answer), + 2 it stands in the grass."""
        g, at, rows, sides = self.g, self.g.at, [], sorted(set(self.camps))
        for actor, camp in zip(self.heroes, self.camps):
            marker, other = g.u64(actor + at.marker), next((c for c in sides if c != camp), camp)
            seen = g.run("HorizonMarker::IsVisibleFor", marker, other, 0, 10) & 1
            rows.append(seen | 2 * (g.rd(marker + at.in_grass, 1) != b"\0"))
        return rows

    def play(self, seconds=None):
        """Runs to the end (or for seconds of game time) and returns the record; also saved every minute.
        track.py reads it."""
        record = dict(version=VERSION, match=self.match, ids=self.ids, camps=self.camps, players=self.players,
                      objects=self.objects, columns=HERO_COLUMNS, frames=[], heroes=[], max_hp={}, units={}, bullets={},
                      casts=self.casts, deaths=self.deaths, sight={}, complete=False)
        start, last, idle = time.time(), 0, 0
        while idle < 50 and (seconds is None or last * 0.066 < seconds):
            self.update()
            frame = self.frame
            if frame == last:
                idle += 1
                continue
            idle, last = 0, frame
            record["frames"].append(frame)
            record["heroes"].append(self.heroes_now())
            self.units_now(frame, record["units"])
            self.bullets_now(frame, record["bullets"])
            self.events.follow(frame)
            if frame % SIGHT == 0:
                record["sight"][frame] = self.sight_now()
            if frame % 15 == 1:
                record["max_hp"][frame] = self.max_hp()
            if frame % 900 == 0:
                print(f"game {frame * 0.066:.0f} s, took {time.time() - start:.0f} s, exceptions {len(self.g.reports)}, "
                      f"casts {len(self.casts)}, levels {[h[5] for h in record['heroes'][-1]]}", flush=True)
                self.save(record)
        record["complete"] = seconds is None
        self.save(record)
        return record

    def save(self, record):
        pack = lambda rows: np.array(rows, np.int32)
        out = dict(record, frames=pack(record["frames"]), heroes=pack(record["heroes"]),
                   units={k: dict(u, rows=pack(u["rows"])) for k, u in record["units"].items()},
                   bullets={k: dict(b, rows=pack(b["rows"])) for k, b in record["bullets"].items() if b["rows"]},
                   missing=dict(self.g.resources.missing), reports=self.g.reports, events=self.events.record())
        self.out.mkdir(parents=True, exist_ok=True)
        target = self.out / f"{self.match}.pkl.gz"
        part = target.with_suffix(f".{os.getpid()}.part")
        with gzip.open(part, "wb", compresslevel=1) as f:
            pickle.dump(out, f, 5)
        part.replace(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("match")
    parser.add_argument("--seconds", type=float, help="stop after this much game time")
    parser.add_argument("--quiet", action="store_true", help="do not print the game's own error log")
    parser.add_argument("--snapshot", action="store_true", help="keep the loaded match (700 MB) and start from it next time")
    parser.add_argument("--out", help="another folder for the record, to compare it with the one there is")
    args = parser.parse_args()
    sys.stdout.reconfigure(line_buffering=True)
    saved = OUT / f"{args.match}.vm"
    if args.snapshot and saved.exists():
        battle = Battle(args.match, saved, quiet=args.quiet)
    else:
        battle = Battle(args.match, quiet=args.quiet)
        battle.load()
        if args.snapshot:
            OUT.mkdir(parents=True, exist_ok=True)
            battle.g.snapshot(saved)
    battle.out = Path(args.out) if args.out else OUT
    print("missing files:", len(battle.g.resources.missing), "| heroes", battle.ids)
    battle.play(args.seconds)


if __name__ == "__main__":
    main()

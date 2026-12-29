"""What differs between two builds of the game, found instead of written down.

    python -m aov.native.build                  find everything in the installed library and say what is missing
    python -m aov.native.build --dump dump.cs   check the names against an Il2CppDumper listing of another build

* Addresses of the runtime itself come from the ELF header and from the shape of the code (Places).
* Methods come from il2cpp-names.tsv, overloads from the parameter types the running library reports (overload).
* Fields come from the running library too (Fields): FIELDS names every one that is read.
Checked: on 1.64.1.14 all of it equals the numbers that used to be typed in here by hand.
"""
import argparse
import collections
import functools
import json
import re
import struct

import numpy as np

from aov import paths

RET = 0xD65F03C0
GAME_MAGIC = 0xEAB11BAF                                  # first word of the protected global-metadata.dat
LOGIC, SHARE, DATA = "NucleusDrive.Logic.", "NucleusDrive.Share.", "NucleusDrive.DataCenter."

# name used here -> class and fields; "/" goes on inside a struct, "+obj" is the object of a pool handle
FIELDS = {
    "tables": DATA + "DataManager.tableManager",
    "view_pipe": LOGIC + "LFramework.<LvPipe>k__BackingField",
    "battle": LOGIC + "LFramework._battleLogic",
    "frame_sync": LOGIC + "LFramework._frameSynchr",
    "watch": LOGIC + "LFramework._lWatchController",
    "frame_number": LOGIC + "LFrameSynchr._curFrameNum",
    "stepping": LOGIC + "LFrameSynchr.<IsStepping>k__BackingField",
    "game_info": LOGIC + "LBattleLogic.<m_GameInfo>k__BackingField",
    "battle_state": LOGIC + "LBattleLogic.CurBattleState",
    "actor_manager": LOGIC + "LBattleLogic.<gameActorMgr>k__BackingField",
    "loader": LOGIC + "LGameBase.GameLoader",
    "loader_waits": LOGIC + "LGameLoader.bVLoaderReducing",
    "heroes": LOGIC + "LGameActorMgr.HeroActors",
    "bullets": LOGIC + "LGameActorMgr.BulletActors",
    "organs": LOGIC + "LGameActorMgr.OrganActors",
    "monsters": LOGIC + "LGameActorMgr.MonsterActors",
    "id": LOGIC + "LActorRoot.mRealObjID",
    "config": LOGIC + "LActorRoot.TheActorMeta/ConfigId",
    "player": LOGIC + "LActorRoot.TheActorMeta/PlayerId",
    "host": LOGIC + "LActorRoot.TheActorMeta/HostObjId",
    "kind": LOGIC + "LActorRoot.TheActorMeta/ActorType",
    "camp": LOGIC + "LActorRoot.TheActorMeta/ActorCamp",
    "skin": LOGIC + "LActorRoot.TheActorMeta/SkinID",
    "place": LOGIC + "LActorRoot._location",
    "forward": LOGIC + "LActorRoot._forward",
    "control": LOGIC + "LActorRoot.ActorControl",
    "skills": LOGIC + "LActorRoot.SkillControl",
    "value": LOGIC + "LActorRoot.ValueComponent",
    "marker": LOGIC + "LActorRoot.HorizonMarker",
    "in_grass": LOGIC + "HorizonMarker._jungleStatus",
    "owner_actor": LOGIC + "LObjWrapper.actor",
    "behaviour": LOGIC + "LObjWrapper.myBehavior",
    "bullet_owner": LOGIC + "BulletWrapper.m_bulletOwner+obj",
    "bullet_skill": LOGIC + "BulletWrapper.m_bulletSkill",
    "hp": LOGIC + "ValuePropertyComponent._nObjCurHp",
    "level": LOGIC + "ValuePropertyComponent._soulLevel",
    "gold": LOGIC + "ValuePropertyComponent.m_goldCoinIncomeInBattle",
    "skill_now": LOGIC + "LSkillComponent.CurUseSkill",
    "skill_last": LOGIC + "LSkillComponent.LastInternalUseSkill",
    "skill_id": LOGIC + "BaseSkill.SkillID",
    "skill_action": LOGIC + "BaseSkill.ActionName",
    "skill_running": LOGIC + "BaseSkill.curAction+obj",
    "skill_context": LOGIC + "BaseSkill.skillContext",
    "use_slot": LOGIC + "LSkillUseContext.<SlotType>k__BackingField",
    "use_appoint": LOGIC + "LSkillUseContext.<AppointType>k__BackingField",
    "use_target": LOGIC + "LSkillUseContext.<TargetID>k__BackingField",
    "use_vector": LOGIC + "LSkillUseContext.<UseVector>k__BackingField",
    "event_track": LOGIC + "LAGE.BaseEvent.track",
    "event_data": LOGIC + "LAGE.BaseEvent.StaticData",
    "event_dynamic": LOGIC + "LAGE.BaseEvent.DynamicData",
    "track_action": LOGIC + "LAGE.Track.action",
    "action_actors": LOGIC + "LAGE.Action.actorHandles",
    "action_name": LOGIC + "LAGE.Action.<actionName>k__BackingField",
    "action_speed": LOGIC + "LAGE.Action.playSpeed",
    "action_time": LOGIC + "LAGE.Action.time",
    "action_run": LOGIC + "LAGE.Action._VGUID",
}
METHODS = {                                              # name used here -> class, method, parameter types
    "stream": ("System.IO.MemoryStream", ".ctor", ["System.Byte[]"]),
    "reload": (DATA + "TableManager", "Reload", [DATA + "Table.TableLifetime", "System.Boolean", "System.Boolean"]),
}
RECOVER = SHARE + "Application", "<bEnableStateRecover>k__BackingField"      # lets a battle start without a view


class Missing(LookupError):
    """Names this build does not have: the place where a game update needs a person."""


def branches(words, first=0):
    """(address of every BL, address it calls) in an array of instructions that starts at first."""
    at = np.flatnonzero(words >> 26 == 0x25)
    step = (words[at] & 0x3FFFFFF).astype(np.int64)
    return first + 4 * at, first + 4 * (at + np.where(step >= 1 << 25, step - (1 << 26), step))


class Places:
    """Addresses inside the unpacked library, load address 0."""

    def __init__(self, image, code):
        self.words = np.frombuffer(image, np.uint32)
        self.low, self.high = code
        self.at, self.to = branches(self.words[self.low // 4:self.high // 4], self.low)
        self.calls = dict(zip(*(v.tolist() for v in np.unique(self.to, return_counts=True))))

    def unscramble(self):
        """Every function called right after the comparison with GAME_MAGIC; one of them undoes the metadata's header."""
        high = np.flatnonzero((self.words[self.low // 4:self.high // 4] & 0xFFFFFFE0) == (0x72A00000 | GAME_MAGIC >> 16 << 5))
        found = []
        for k in (self.low + 4 * high).tolist():
            near = (self.at > k) & (self.at < k + 160)
            found += [t for t in self.to[near].tolist() if self.low <= t < self.high]
        return list(dict.fromkeys(found))

    def api(self):
        """(function that fills the table of il2cpp_* names, function it calls for each)."""
        for target, count in sorted(self.calls.items(), key=lambda r: -r[1]):
            if not 150 <= count <= 1000:
                continue
            sites = np.sort(self.at[self.to == target])
            if sites[-1] - sites[0] < 100 * count and np.diff(sites).max() < 400:
                start = int(sites[0])
                while self.words[start // 4 - 1] != RET and start > sites[0] - 400:      # nothing calls it directly
                    start -= 4
                return start, target
        raise Missing("the function that lists the il2cpp_* API")

    def throws(self):
        """{address: kind}, only for messages. The null check is what the code calls most; the others stand beside it."""
        null = max(self.calls, key=self.calls.get)
        beside = {null: "NullReference", null + 0x10: "IndexOutOfRange", null + 0x28C: "InvalidCast"}
        return {a: kind for a, kind in beside.items() if self.calls.get(a, 0) > 10000}


@functools.lru_cache(maxsize=1)
def places():
    """{name: address} of the installed library, kept beside its unpacked image."""
    from aov.native.vm import IMAGE, code_range
    kept, stamp = IMAGE.with_name("libil2cpp.places.json"), [IMAGE.stat().st_size, IMAGE.stat().st_mtime_ns]
    if kept.exists() and (found := json.loads(kept.read_text()))["stamp"] == stamp:
        return found
    look = Places(IMAGE.read_bytes(), code_range())
    table, insert = look.api()
    found = dict(stamp=stamp, api_table=table, api_insert=insert, throws=list(look.throws().items()))
    kept.write_text(json.dumps(found, indent=1))
    return found


class Fields:
    """FIELDS as attributes: byte offsets from the object, taken from the running library."""

    def __init__(self, game):
        self.game, missing = game, []
        for name, path in FIELDS.items():
            try:
                setattr(self, name, self.offset(path))
            except Missing as exc:
                missing.append(str(exc))
        if missing:
            raise Missing("this build has no " + "; ".join(missing))

    def offset(self, path):
        path, _, handle = path.partition("+")
        path, *inner = path.split("/")
        owner, _, first = path.rpartition(".")
        kind = self.game.cls(owner)
        if not kind:
            raise Missing(owner)
        total = 0
        for depth, name in enumerate([first, *inner]):
            field = self.game.il2cpp("class_get_field_from_name", kind, name.encode())
            if not field:
                raise Missing("/".join([path, *inner]))
            total += (self.game.il2cpp("field_get_offset", field) & 0xFFFFFFFF) - (8 if depth else 0)      # structs count a header
            kind = self.game.il2cpp("class_from_type", self.game.il2cpp("field_get_type", field))
        return total + (8 if handle else 0)              # PoolObjHandle: sequence number, then the object


def overload(game, name):
    """Address of one of METHODS."""
    owner, title, wanted = METHODS[name]
    kind, step, seen = game.cls(owner), game.alloc(8), []
    game.wr(step, bytes(8))
    while kind and (found := game.il2cpp("class_get_methods", kind, step)):
        if game.s(game.il2cpp("method_get_name", found)).decode() == title:
            count = game.il2cpp("method_get_param_count", found) & 0xFFFFFFFF
            types = [game.s(game.il2cpp("type_get_name", game.il2cpp("method_get_param", found, k))).decode() for k in range(count)]
            if types == wanted:
                return game.u64(found)
            seen.append(types)
    raise Missing(f"{owner}::{title}({', '.join(wanted)}), only {seen}")


def static_address(game, owner, name):
    """Where a static field lies."""
    kind = game.cls(owner)
    field = kind and game.il2cpp("class_get_field_from_name", kind, name.encode())
    if not field:
        raise Missing(f"{owner}.{name}")
    game.il2cpp("runtime_class_init", kind)
    return game.u64(kind + 0xB8) + (game.il2cpp("field_get_offset", field) & 0xFFFFFFFF)


# --- against a listing of another build
def read_dump(path):
    """{class: ({field: offset}, {method: [parameter text]}, base class)} of a dump.cs, classes by full name."""
    found, space, now = {}, "", None
    head = re.compile(r"^(?:\[.*\]\s*)?(?:(?:public|private|internal|protected|sealed|abstract|static|readonly|ref|partial)\s+)*"
                      r"(?:class|struct|enum|interface)\s+(.+?)\s*// TypeDefIndex")
    for line in open(path, encoding="utf-8", errors="replace"):
        if line.startswith("// Namespace:"):
            space = line[13:].strip()
        elif match := head.match(line):
            name, _, base = (part.strip() for part in match[1].partition(" : "))
            now = found.setdefault(f"{space}.{name}" if space else name, ({}, collections.defaultdict(list), base.split(",")[0].strip()))
        elif now and (match := re.match(r"^\t[^/(]*?(\S+?);\s*// 0x([0-9A-Fa-f]+)", line)):
            now[0][match[1]] = int(match[2], 16)
        elif now and (match := re.match(r"^\t[^/]*?\s(\S+?)\((.*?)\)\s*\{", line)):
            now[1][match[1]].append(match[2])
    return found


def native_names():
    """Every "Type::method" the sources of aov.native ask for."""
    text = "".join(p.read_text(encoding="utf-8") for p in sorted((paths.REPO / "aov/native").glob("*.py")) if p.name != "build.py")
    return sorted(n for n in set(re.findall(r'"([A-Za-z_][\w.]*::[.\w]+)"', text)) if n != "Type::method")


def check_dump(path):
    """[(what, problem)] of the names a listing lacks."""
    kinds, bad = read_dump(path), []
    short = collections.defaultdict(set)
    for name, (_, methods, _) in kinds.items():
        short[name.rsplit(".", 1)[-1]] |= set(methods)
    for title in native_names():
        owner, method_name = title.split("::")
        if not owner.startswith(("UnityEngine", "log")) and method_name not in short.get(owner.rsplit(".", 1)[-1], ()):
            bad.append((title, "no such method"))
    for name, path_ in FIELDS.items():
        first, *inner = path_.partition("+")[0].split("/")
        owner, _, field = first.rpartition(".")
        here = owner
        while here in kinds and field not in kinds[here][0]:
            here = next((k for k in (kinds[here][2], owner.rpartition(".")[0] + "." + kinds[here][2]) if k in kinds), None)
        if owner not in kinds:
            bad.append((path_, "no such class"))
        elif here is None:
            bad.append((path_, "no such field"))
        elif inner and inner[0] not in kinds.get("ActorMeta", ({}, {}, ""))[0]:
            bad.append((path_, "no such field in the struct"))
    for owner, title, wanted in METHODS.values():
        if not any(len([p for p in text.split(", ") if p]) == len(wanted) for text in kinds.get(owner, ({}, {}, ""))[1].get(title, ())):
            bad.append((f"{owner}::{title}", f"no overload with {len(wanted)} parameters"))
    return bad


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dump", help="dump.cs of another build")
    args = parser.parse_args()
    if args.dump:
        bad = check_dump(args.dump)
        print(f"{len(native_names())} methods, {len(FIELDS)} fields and {len(METHODS)} overloads looked up, {len(bad)} missing")
        for what, problem in bad:
            print(f"  {what}: {problem}")
        raise SystemExit(bool(bad))
    from aov.native.vm import Game
    print("places", {k: hex(v) if isinstance(v, int) else [(hex(a), n) for a, n in v] for k, v in places().items() if k != "stamp"})
    game = Game()
    fields = Fields(game)
    print("fields", {name: hex(getattr(fields, name)) for name in FIELDS})
    print("methods", {name: hex(overload(game, name)) for name in METHODS}, "recover", hex(static_address(game, *RECOVER)))


if __name__ == "__main__":
    main()

"""Game rules for the replay simulator, read from the installed game data.

Sources (all inside decoded-resources.zip):

* Databin/Client/Skill/skill.bytes (ResSkillCfgInfo): each skill row names its
  action, for example 19630 -> Prefab_Characters/Prefab_Hero/196_Elsu/skill/U1,
  80115 -> .../KeySpell/S15 (Flash), 90005 -> .../commonresource/Back (recall),
  910810 -> Actions/SysEvent/PVP_5V5/Surf/U1 (the base surfboard).
* Ages action XML (the game's timeline scripts). The simulator only executes the
  events that move or lock the caster:
    ForbidAbilityDuration forbidMove      -> movement lock window
    MoveActorDuration (actor = self)      -> dash/blink/leap (CalcStartEndPos 0x6a76290):
        moveType 1 goes to the skill's target position, moveType 2 moves moveDistance along the
        skill direction (negative = backwards), otherwise it goes to destId. For position and
        target moves moveDistance is added to the gap (-1000 = stop 1 m short)
    ActorSprintDuration                   -> steerable sprint (min/max speed,
        acceleration, turn rate)
    MoveCityDuration                      -> recall teleport time
* Databin/Client/Skill/skillcombine.bytes (ResSkillCombineCfgInfo): buff
  duration and the SkillFunc type 6 (movement speed) percentage.
* The map design export: fountain speed-trigger centre, radius and buff ids.

Track conditions refer to checks of special buffs, skins or states. The reader
assumes those checks are false, so an event guarded by `status="false"` runs and
one guarded by `status="true"` does not. Unconditional movement events win when
an action has both.
"""
from dataclasses import dataclass, field
from functools import lru_cache
import re
import struct
import xml.etree.ElementTree as ET
import zipfile

from aov import paths
from aov.paths import SMALL_ZIP
from aov.replay.replay_motion import table_rows

SKILL_TABLE = f"{paths.RESOURCES}/Databin/Client/Skill/skill.bytes"
BUFF_TABLE = f"{paths.RESOURCES}/Databin/Client/Skill/skillcombine.bytes"
ACTION_PATH = re.compile(rb"((?:Prefab_Characters|Actions)/[\x21-\x7e]+)\x00")
SELF_NAMES = {None, "self", "攻击者"}


@dataclass
class Move:
    time: float
    duration: float
    mode: str              # "dir", "dest" or "target"
    distance: float = 0.0  # world units, signed for "dir"
    speed: float = 0.0     # world units per second (0 = instantaneous)
    teleport: bool = False
    ignore_collision: bool = False
    max_distance: float = 0.0


@dataclass
class Sprint:
    time: float
    duration: float
    start_speed: float
    min_speed: float
    max_speed: float
    acceleration: float  # world units per second squared
    turn_rate: float     # degrees per second
    pause_when_blocked: bool = True


@dataclass
class ActionSpec:
    path: str
    length: float
    # [(start, end)] seconds in which the caster cannot walk while this is the skill in use: forbidMove, or the
    # skill may not be aborted by moving (forbidSkillAbort, on by default, without abortFilterMove: a move
    # command then waits in the skill cache, LObjWrapper.CmdMoveDirectionInner 0x71760c0)
    locks: list = field(default_factory=list)
    stops: bool = False                         # SetBehaviourModeTick with stopMove (the default) halts the caster
    holds: list = field(default_factory=list)   # the forbidMove ones only: they also work from a bullet's action
    moves: list = field(default_factory=list)
    sprint: Sprint = None
    move_city: float = None
    particles: list = field(default_factory=list)  # [(time, length, resource path)]
    bullets: list = field(default_factory=list)    # [(time, bullet action path)]
    bullet_move: tuple = None                      # (distance, velocity) of a bullet action
    sounds: list = field(default_factory=list)     # [(time, Wwise event name)]
    ally_hits: list = field(default_factory=list)  # [(start, end, radius or None = everyone, caster too?, [skill-combine ids])]
    self_buffs: list = field(default_factory=list) # [(time, skill-combine id)] unconditionally put on the caster

    @property
    def name(self):
        return self.path.rsplit("/", 1)[-1]

    def locked(self, t):
        return any(a <= t < b for a, b in self.locks)


def _params(event):
    out = {}
    for child in event:
        name = child.get("name")
        if child.tag.startswith("Vector"):
            out[name] = tuple(float(child.get(k) or 0) for k in "xyz")
        elif child.tag == "TemplateObject":
            out[name] = child.get("objectName")
        else:
            out[name] = child.get("value")
    return out


def _true(params, key):
    return (params.get(key) or "").lower() == "true"


def _number(params, key, default=0.0):
    try:
        return float(params.get(key, default))
    except (TypeError, ValueError):
        return default


def parse_action(path, text):
    root = ET.fromstring(text)
    action = root.find("Action")
    if action is None:
        raise ValueError(f"{path} has no Action element")
    spec = ActionSpec(path, float(action.get("length") or 0))
    unconditional, conditional = [], []
    guarded_particles, guarded_sounds = [], []
    radii = {}                                     # trigger object -> its sphere's radius
    for event in action.iterfind("Track[@eventType='SetCollisionTick']/Event"):
        p = _params(event)
        if action.find(f"Track[@enabled='true']/Event[@guid='{event.get('guid')}']") is not None and p.get("type") == "1":
            radii[p.get("targetId")] = _number(p, "Radius") / 1000
    for track in action.findall("Track"):
        if track.get("enabled") == "false":
            continue
        conditions = track.findall("Condition")
        passes = all(c.get("status") == "false" for c in conditions)
        kind = track.get("eventType")
        for event in track.findall("Event"):
            t = float(event.get("time") or 0)
            length = float(event.get("length") or 0)
            p = _params(event)
            if kind == "ForbidAbilityDuration" and passes:
                if p.get("attackerId") in SELF_NAMES and p.get("targetId") in SELF_NAMES:
                    if _true(p, "forbidMove"):
                        spec.holds.append((t, t + length))
                    if _true(p, "forbidMove") or (p.get("forbidSkillAbort") != "false" and not _true(p, "abortFilterMove")):
                        spec.locks.append((t, t + length))
            elif kind == "SetBehaviourModeTick" and passes and p.get("targetId") in SELF_NAMES:
                spec.stops |= p.get("stopMove") != "false"
            elif kind == "MoveActorDuration" and passes and p.get("actorId") in SELF_NAMES:
                dest = p.get("destId")
                move_type = p.get("moveType")
                distance = _number(p, "moveDistance") / 1000
                if move_type == "1":
                    mode = "dest"
                elif move_type == "2":
                    mode = "dir"
                elif dest not in (None, "None"):
                    mode = "target"
                else:
                    continue
                move = Move(t, length, mode, distance, abs(_number(p, "moveSpeed")) / 1000,
                            _true(p, "teleport"), _true(p, "IgnoreCollision"),
                            _number(p, "maxMoveDistance") / 1000)
                (conditional if conditions else unconditional).append(move)
            elif kind == "ActorSprintDuration" and passes:
                spec.sprint = Sprint(t, length, _number(p, "moveSpeed") / 1000,
                                     _number(p, "minMoveSpeed") / 1000,
                                     _number(p, "maxMoveSpeed") / 1000,
                                     _number(p, "accelerSpeed") / 1000,
                                     _number(p, "rotateSpeed", 360),
                                     _true(p, "bPauseWhenMoveLimited"))
            elif kind == "MoveCityDuration" and passes:
                spec.move_city = t
            elif kind in ("TriggerParticle", "TriggerParticleTick") and p.get("resourceName"):
                if kind == "TriggerParticleTick":
                    length = _number(p, "lifeTime", 1.0)
                # Effects are often guarded by skin checks; keep guarded ones as
                # a fallback when an action has no unconditional effect.
                (spec.particles if not conditions else guarded_particles).append(
                    (t, length, p["resourceName"]))
            elif kind in ("PlayHeroSoundTick", "PlaySoundTick", "PlayHeroSoundDuration") and p.get("eventName"):
                (spec.sounds if not conditions else guarded_sounds).append((t, p["eventName"]))
            elif kind == "HitTriggerDuration" and passes and p.get("bFilterFriend") == "false":
                ids = [int(v) for k, v in p.items() if k.startswith("TargetSkillCombine") and v not in (None, "0")]
                if ids:
                    spec.ally_hits.append((t, t + length, radii.get(p.get("triggerId")), p.get("bFilterMyself") == "false", ids))
            elif kind == "HitTriggerTick" and not conditions and p.get("targetId") in SELF_NAMES:
                for key, value in p.items():
                    if key.startswith("SelfSkillCombineID") and value not in (None, "0"):
                        spec.self_buffs.append((t, int(value)))
            elif kind == "SpawnBulletTick" and passes and p.get("ActionName"):
                spec.bullets.append((t, p["ActionName"]))
            elif kind == "MoveBulletDuration" and passes and spec.bullet_move is None:
                distance = _number(p, "distance") / 1000
                velocity = _number(p, "velocity") / 1000
                if distance > 0 and velocity > 0:
                    spec.bullet_move = (distance, velocity)
    spec.moves = unconditional or conditional
    if not spec.sounds:
        spec.sounds = guarded_sounds[:3]   # skin-guarded sounds: keep a few as fallback
    if not spec.particles:
        seen = set()
        for row in guarded_particles:
            if row[2].lower() not in seen:
                seen.add(row[2].lower())
                spec.particles.append(row)
    return spec


class ActionLibrary:
    """Skill id -> ActionSpec, reading the skill table and Ages action XML."""

    def __init__(self, decoded_zip, small=False):
        """small: also use the short action files of native/small_files.py. The simulators leave them out, so that their
        measured accuracy stays reproducible."""
        self.archive = zipfile.ZipFile(decoded_zip)
        self.small = zipfile.ZipFile(SMALL_ZIP) if small and SMALL_ZIP.exists() else None
        self.skills = {}
        for row in table_rows(self.archive.read(SKILL_TABLE)):
            self.skills[struct.unpack_from("<i", row)[0]] = row
        self.members = {}
        self.in_small = set(self.small.namelist()) - set(self.archive.namelist()) if self.small else set()
        for name in self.archive.namelist() + sorted(self.in_small):
            if "/Ages/" in name and name.endswith(".xml"):
                tail = name.split(".pkg.bytes.contents/", 1)[-1].lower()
                self.members.setdefault(tail, []).append(name)

    def _spec(self, path, member):
        archive = self.small if member in self.in_small else self.archive
        return parse_action(path, archive.read(member).decode("utf-8-sig"))

    def action_path(self, skill_id):
        row = self.skills.get(skill_id)
        if row is None:
            return None
        for raw in ACTION_PATH.findall(row):
            text = raw.decode("ascii")
            if "Indicator" not in text and "Effect" not in text:
                return text
        return None

    def _member(self, path):
        parts = path.split("/")
        # Prefab_Characters/Prefab_Hero/<hero>/skill/A1 is stored inside the
        # hero's action package as <hero>/skill/A1.xml; Actions/<pkg>/... keeps
        # its package folder name. Map-specific overrides (PVP_*) are skipped.
        tail = "/".join(parts[2:] if parts[0].lower() == "prefab_characters" else parts[1:]).lower() + ".xml"
        candidates = [m for m in self.members.get(tail, []) if "/PVP_" not in m]
        candidates = candidates or self.members.get(tail, [])
        if not candidates:
            # Package members keep the hero folder's own capitalization.
            for key, names in self.members.items():
                if key.endswith("/" + tail) or key == tail:
                    candidates = names
                    break
        return candidates[0] if candidates else None

    @lru_cache(maxsize=None)
    def cast_range(self, skill_id):
        """Largest of iFixedDistance, iGuideDistance and iMaxAttackDistance (units).

        ResSkillCfgInfo stores, right after szPrefab: dwSkillUseCancelCombineID,
        iSelfSkillCombine, iTargetSkillCombine, dwRangeAppointType,
        bIndicatorType, iRangeRadius, dwTgtIncludeSelf, dwTgtIncludeEnemy,
        iBaseDamage, iFixedDistance, iGuideDistance, iMaxAttackDistance
        (1.62.1 dump order; Flash reads 4000, Zephys's leap 6500).
        """
        row, path = self.skills.get(skill_id), self.action_path(skill_id)
        if row is None or path is None:
            return None
        at = row.find(path.encode("ascii") + b"\0")
        if at < 0 or at + len(path) + 46 > len(row):
            return None
        values = struct.unpack_from("<IiiIBiIIiiii", row, at + len(path) + 1)
        reach = max(values[9], values[10], values[11]) / 1000
        return reach if 0.5 <= reach <= 60 else None

    @lru_cache(maxsize=None)
    def skill(self, skill_id):
        path = self.action_path(skill_id)
        if path is None:
            return None
        member = self._member(path)
        if member is None:
            return None
        return self._spec(path, member)

    @lru_cache(maxsize=None)
    def started(self, skill_id):
        """[(delay, ActionSpec)] of a skill's action and every bullet action it starts, itself first."""
        out, seen = [], set()

        def visit(spec, at):
            if spec is None or spec.path.lower() in seen:
                return
            seen.add(spec.path.lower())
            out.append((at, spec))
            for t, path in spec.bullets:
                visit(self.action(path), at + t)
        visit(self.skill(skill_id), 0.0)
        return out

    def self_buffs(self, skill_id):
        """[(delay, skill-combine id)] a cast puts on its caster, through the bullet actions it starts."""
        return [(at + t, buff) for at, spec in self.started(skill_id) for t, buff in spec.self_buffs]

    def locks(self, skill_id):
        """[(start, end)] seconds after the cast in which the caster cannot walk."""
        return [(at + a, at + b) for k, (at, spec) in enumerate(self.started(skill_id))
                for a, b in (spec.locks if k == 0 and spec.stops else spec.holds)]

    def steering_lock(self, skill_id):
        """Seconds after the cast in which a caster who was walking keeps going but cannot turn: the skill does
        not stop it, and new move commands wait until the skill may be aborted."""
        spec = self.skill(skill_id)
        return 0.0 if spec is None or spec.stops else max((b for _, b in spec.locks), default=0.0)

    def basic_attack(self, hero_id):
        return self.skill(hero_id * 100)

    @lru_cache(maxsize=None)
    def action(self, path):
        """ActionSpec for an action path such as .../196_Elsu/skill/s1b1."""
        member = self._member(path)
        if member is None:
            return None
        return self._spec(path, member)


def buff(decoded_zip, buff_id):
    """Return (duration seconds or None for unlimited, movement-speed fraction)."""
    with zipfile.ZipFile(decoded_zip) as archive:
        for row in table_rows(archive.read(BUFF_TABLE)):
            if struct.unpack_from("<i", row)[0] != buff_id:
                continue
            at = 82  # fixed fields before szSkillCombineName (1.62.1 dump order)
            for _ in range(4):
                length, = struct.unpack_from("<I", row, at)
                at += 4 + length
            duration, _, count = struct.unpack_from("<iiB", row, at)
            at += 9
            speed = 0.0
            for _ in range(count):
                func_type, = struct.unpack_from("<I", row, at)
                # dwSkillFuncType, dwSkillFuncFreq, then SkillFuncParam[];
                # type 6 changes movement speed by param[1] / 10000.
                params = struct.unpack_from("<4i", row, at + 8)
                if func_type == 6:
                    speed = params[1] / 10000
                break
            return (None if duration < 0 else duration / 1000), speed
    raise KeyError(f"buff {buff_id} not in {BUFF_TABLE}")


def fountain_heals(design):
    """[(camp, centre, radius, effect id, seconds between uses)] of the HP triggers at the spawn points."""
    out = []
    for match in re.finditer(rb"ONTrigger_HPbuff_(Blue|Red)_(?:Always|NoFight)(?=\x0e)", design):
        seg = design[match.end():match.end() + 3000]
        x, _, z = struct.unpack_from("<3i", seg, seg.index(struct.pack("<II", 21, 5) + b"P") + 9)
        # Its integers in order: effect, radius, trigger kind, interval (ms).
        effect_id, radius, _, ms = (int(v) for v in re.findall(rb"Int3.{0,40}?V(-?[0-9]+)\x04", seg, re.S)[:4])
        out.append((1 if match[1] == b"Blue" else 2, (x / 1000, -z / 1000), radius / 1000, effect_id, ms / 1000))
    return out


def fountain_triggers(design):
    """Fountain speed triggers in the design export (camp, centre, radius, buffs)."""
    out = {}
    for match in re.finditer(rb"ONTrigger_Speedbuff_(Blue|Red)(?=\x0e)", design):
        seg = design[match.end():match.end() + 3000]
        at = seg.index(struct.pack("<II", 21, 5) + b"P") + 9
        x, _, z = struct.unpack_from("<3i", seg, at)

        def value(key):
            m = re.search(re.escape(key) + rb".{0,80}?V(-?[0-9]+)\x04", seg, re.S)
            if m is None:
                raise ValueError(f"fountain trigger lacks {key!r}")
            return int(m[1])
        camp = 1 if match[1] == b"Blue" else 2
        out[camp] = {"center": (x / 1000, -z / 1000), "radius": value(b"Radius") / 1000,
                     "buff": value(b"\x00BuffID"), "leave_buff": value(b"LeaveBuffID")}
    if set(out) != {1, 2}:
        raise ValueError("map design lacks the two fountain speed triggers")
    return out

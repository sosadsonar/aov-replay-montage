"""What the battle code tells the view to show: effects, body clips, sounds and model changes, as they are sent.

Every action event with something to see or hear ends in BaseEvent.SendAgeStartCmd (and SendAgeEndCmd when it lasts).
By then the game has checked the track's conditions, the skin filters and the skin's replacement effect, so nothing of
that has to be modelled. EventLog hooks both and writes one row per event:

    frame, end      match frames (end: None for a momentary event, or while it still runs)
    ms              time inside its action, speed: the action's playing speed
    kind            TriggerParticle, PlayAnimDuration, PlayHeroSoundTick, ...
    action, run     path of the action file and the running action's number
    data            index into statics: the event's parameters with reference parameters already filled in
    dynamic         values worked out by the battle code (location, direction, particleScale, ...)
    actors          {parameter: object id} for targetId, objectSpaceId, lookTargetId, ...; "self" is the caster
    at              (x, y, z, fx, fy, fz) of the target (else the object space, else the caster) at the start

objects holds who an object id is, paths where the non-hero ones went while an effect was on them.
"""
import struct

from unicorn import UC_HOOK_CODE
from unicorn.arm64_const import UC_ARM64_REG_S0

SPACE = "NucleusDrive.Logic.LAGE."
KINDS = ("TriggerParticle TriggerParticleTick PlayAnimDuration PlayAnimationTick ChangeAnimDuration PlayHeroSoundTick "
         "PlayHeroSoundDuration PlaySoundTick PlayActionSoundTick SetAnimationParamsTick SetAnimationParamsDuration "
         "ChangeActorMeshDuration ChangeActorMeshTick SetActorVisibilityTick SetActorNodeActiveTick "
         "PlayMaterialEffectDuration CameraShakeDuration SetActorNodeActiveDuration HideActorModelDuration "
         "SpawnLiteObjDuration MoveBeamDuration").split()
TARGETS = "targetId objectSpaceId lookTargetId sourceId casterId rotToTargetId attackerId".split()
# Il2CppTypeEnum -> struct format of the plain types
PLAIN = {2: "?", 4: "b", 5: "B", 6: "h", 7: "H", 8: "i", 9: "I", 10: "q", 11: "Q", 12: "f", 13: "d"}
VALUES = {"Vector3": "3f", "VInt3": "3i", "Quaternion": "4f", "VInt": "i"}
FOLLOW_SECONDS = 6.0


class EventLog:
    def __init__(self, battle):
        self.battle, self.g = battle, battle.g
        self.layouts = {}
        for kind in KINDS:
            for part in ("Data", "DynamicData"):
                pointer = self.g.cls(SPACE + kind + part)
                if pointer:
                    self.layouts[pointer] = self.layout(pointer)
        self.kinds, self.running, self.asked = {}, {}, {}
        self.rows, self.statics, self.known, self.objects, self.paths, self.followed = [], [], {}, {}, {}, {}
        # Hero sounds are only sent while the sound is on, which a battle without a view leaves off.
        self.g.replace(self.g.address("LSoundManager::get_DisableSound"), lambda: 0)
        for name, record in (("BaseEvent::SendAgeStartCmd", self.on_start), ("BaseEvent::SendAgeEndCmd", self.on_end),
                             ("LObjWrapper::PlayAnimation", self.on_play)):
            address = self.g.address(name)
            self.g.uc.hook_add(UC_HOOK_CODE, record, begin=address, end=address)

    def layout(self, pointer):
        """[(name, offset, format or "s" / "S" / "I[]" ...)] of a class, base classes included. Calls the game."""
        g, found = self.g, []
        it = g.alloc(8)
        while pointer:
            g.wr(it, bytes(8))
            while field := g.il2cpp("class_get_fields", pointer, it):
                if g.il2cpp("field_get_flags", field) & 0x10:
                    continue
                name, offset = g.s(g.il2cpp("field_get_name", field)).decode(), g.il2cpp("field_get_offset", field)
                if name == "usingSeq":                        # a counter of the object pool
                    continue
                kind = g.il2cpp("field_get_type", field)
                code = g.il2cpp("type_get_type", kind) & 0xff
                if code == 0x0e:
                    found.append((name, offset, "s"))
                elif code in PLAIN:
                    found.append((name, offset, PLAIN[code]))
                elif code == 0x11:
                    value = g.il2cpp("class_from_type", kind)
                    if g.il2cpp("class_is_enum", value) & 0xff:
                        found.append((name, offset, "i"))
                    elif (label := g.s(g.il2cpp("class_get_name", value)).decode()) in VALUES:
                        found.append((name, offset, VALUES[label]))
                elif code == 0x1d:
                    element = g.il2cpp("type_get_name", kind)
                    found.append((name, offset, "[]" + g.s(element).decode()))
                elif name.startswith("eventIdSkin"):
                    found.append((name, offset, "{}"))
            pointer = g.il2cpp("class_get_parent", pointer)
        return found

    # --- reading, no calls into the game from here on
    def array(self, pointer, kind):
        g = self.g
        count = g.i32(pointer + 0x10)
        if not 0 < count <= 64:
            return ()
        if kind == "System.String[]":
            return tuple(g.text(p) for p in struct.unpack(f"<{count}Q", g.rd(pointer + 0x18, 8 * count)))
        form = {"System.Single[]": "f", "System.Int32[]": "i", "System.UInt32[]": "I", "System.Boolean[]": "?"}.get(kind)
        size = form and struct.calcsize(form)
        return struct.unpack(f"<{count}{form}", g.rd(pointer + 0x18, size * count)) if form else ()

    def pairs(self, pointer):
        """A small Dictionary<uint, uint>."""
        g, count = self.g, self.g.i32(pointer + 0x18)
        if not 0 < count <= 16:
            return ()
        rows = struct.unpack(f"<{4 * count}I", g.rd(g.u64(pointer + 0x10) + 0x18, 16 * count))
        return tuple((rows[4 * k + 2], rows[4 * k + 3]) for k in range(count))

    def values(self, obj):
        """{name: value} of a data object, leaving out zero, false and empty."""
        g, found = self.g, {}
        for name, offset, form in self.layouts.get(g.u64(obj), ()) if obj else ():
            if form == "s" or form[0] in "[{":
                pointer = g.u64(obj + offset)
                value = (None if not pointer else g.text(pointer) if form == "s" else self.pairs(pointer) if form == "{}"
                         else self.array(pointer, form[2:]))
            else:
                value = struct.unpack("<" + form, g.rd(obj + offset, struct.calcsize("<" + form)))
                value = value[0] if len(value) == 1 else value if any(value) else None
            if value:
                found[name] = value
        return found

    def actor(self, handles, count, index):
        return self.g.u64(handles + 0x18 + 16 * index + 8) if 0 <= index < count else 0

    def who(self, actor):
        """Object id of an actor, described in objects the first time."""
        g, at, key = self.g, self.g.at, self.battle.object_id(actor)
        if key not in self.objects:
            self.objects[key] = {name: g.i32(actor + getattr(at, name)) for name in ("config", "player", "host", "kind", "camp", "skin")}
        return key

    def on_start(self, *_):
        g, at, event = self.g, self.g.at, self.g.x(0)
        kind = self.kinds.get(g.u64(event))
        if kind is None:
            kind = self.kinds[g.u64(event)] = g.class_name(event)
        if kind not in KINDS:
            return
        data, dynamic, track = g.u64(event + at.event_data), g.u64(event + at.event_dynamic), g.u64(event + at.event_track)
        action = track and g.u64(track + at.track_action)
        if not action or not data:
            return
        values = self.values(data)
        key = kind, tuple(sorted(values.items()))
        if key not in self.known:
            self.known[key] = len(self.statics)
            self.statics.append(values)
        handles = g.u64(action + at.action_actors)
        count, items = g.i32(handles + 0x10), g.u64(handles + 8)
        actors, first = {}, 0
        for name in TARGETS:
            # An id of zero is the caster and, like every zero, not among the values.
            if name in values or name == "targetId":
                pointer = self.actor(items, count, values.get(name, 0))
                if pointer:
                    actors[name] = self.who(pointer)
                    first = first or pointer
        caster = self.actor(items, count, 0)
        if caster:
            actors["self"] = self.who(caster)
            first = first or caster
        name = g.u64(action + at.action_name)
        if name not in self.battle.names:
            self.battle.names[name] = g.text(name) or ""
        top, bottom = struct.unpack("<2q", g.rd(action + at.action_speed, 16))
        frame = self.battle.frame
        row = dict(frame=frame, end=None, ms=g.i32(action + at.action_time), speed=top / bottom if bottom else 1.0, kind=kind,
                   action=self.battle.names[name], run=g.i32(action + at.action_run), data=self.known[key],
                   dynamic=self.values(dynamic), actors=actors,
                   at=self.battle.pose(first) if first else None)
        self.rows.append(row)
        if not kind.endswith("Tick"):
            self.running[event] = row
        if kind.startswith("TriggerParticle"):
            for name in ("targetId", "objectSpaceId"):
                pointer = self.actor(items, count, values.get(name, 0)) if name in actors else 0
                if pointer and actors[name] not in self.battle.objects:
                    self.followed.setdefault(actors[name], (pointer, []))[1].append(row)

    def on_play(self, *_):
        """A clip the battle logic asks for itself, outside any action: idle after a skill, the death of a lane minion..."""
        g = self.g
        actor, clip, fade = g.u64(g.x(0) + g.at.owner_actor), g.text(g.x(1)), g.uc.reg_read(UC_ARM64_REG_S0)
        if not actor or not clip or self.asked.get(actor) == clip:         # behaviour trees ask for Run every frame
            return
        self.asked[actor] = clip
        values = dict(clipName=clip, crossFadeTime=struct.unpack("<f", (fade & 0xffffffff).to_bytes(4, "little"))[0],
                      layer=g.x(2) & 0xffffffff, bLoop=bool(g.x(3) & 1))
        key = "PlayAnimation", tuple(values.items())
        if key not in self.known:
            self.known[key] = len(self.statics)
            self.statics.append(values)
        who = self.who(actor)
        self.rows.append(dict(frame=self.battle.frame, end=None, ms=0, speed=1.0, kind="PlayAnimation", action="", run=0,
                              data=self.known[key], dynamic={}, actors={"targetId": who, "self": who},
                              at=self.battle.pose(actor)))

    def on_end(self, *_):
        row = self.running.pop(self.g.x(0), None)
        if row:
            row["end"] = self.battle.frame

    def follow(self, frame):
        """Positions of the non-hero actors that carry an effect; call once per frame."""
        g = self.g
        for key, (actor, rows) in list(self.followed.items()):
            rows[:] = [r for r in rows if r["end"] is None and (frame - r["frame"]) * .066 < (
                FOLLOW_SECONDS if r["kind"].endswith("Tick") else 1e9)]
            if not rows or self.battle.object_id(actor) != key:
                del self.followed[key]
                continue
            self.paths.setdefault(key, []).append((frame, *self.battle.pose(actor)))

    def record(self):
        return dict(rows=self.rows, statics=self.statics, objects=self.objects, paths=self.paths)

"""Flowborn's body. This hero has no prefab: the player puts it together, so the game keeps heads, hair, clothes and weapons
apart (assetbundle/dimension) and joins them on one skeleton. FlowbornRig does the same with what the player wore, which the replay says (worn).
"""
import functools
import itertools
import re
import struct
import types

from aov.scene import hero_model as hm
from aov.tables.mses import kept, table_rows

HEROES = {581: ("Tank01", "12"), 582: ("Mage01", "14"), 584: ("Marksman01", "13")}        # hero: (clips, weapon)
STARTER = 50_000_001, 20_000_000, 10_000_000             # clothes, head and hair everyone starts with; a part is written as in worn(), here without the sex
KINDS = {1: "Hair", 2: "Head", 3: "Upperbody", 4: "Lowerbody", 5: "Onesie", 6: "Headgear", 8: "Mask", 9: "Backgear", 11: "Bracelet", 16: "Facemodel"}
MALE, FEMALE = 1, 2
PLAIN = 1                                                 # the colour of the skin as it is painted
UNSAID = FEMALE, (), PLAIN
HAND, BACK = "Root/Slot_Hand_R", "Root/Slot_Backgear_B"
# The bundles of the parts do not tell how their objects are laid out; those of any other hero do.
TEACHERS = ("assetbundle/battle/hero/528_damo_battle_base_low.assetbundle",
            "assetbundle/battle/hero/528_damo_battle_base_low_raw_h.assetbundle")


def worn(message):
    """[(place in the message, (MALE or FEMALE, the parts worn, the colour of the skin))] of the ten players in their order, out of the message that opens a replay.

    The message is long and its grammar the game's, so what is looked for is the one shape that nothing else in it has: an empty name, the number of an outfit,
    a count and as many pairs of place and part, two more numbers, the sex, the colour of the skin, a number and an address. A part is written
    place * 10,000,000 + sex * 1,000,000 + number. Every player has this, whatever hero they play; no parts at all means those of the start."""
    found, at = [], 0
    while (at := message.find(b"\0\0\0\1\0", at) + 1) > 0:
        try:
            outfit, count = struct.unpack_from(">II", message, at + 4)
            if outfit > 99_999 or count > 24:
                continue
            here = at + 12 + 8 * count
            parts = [struct.unpack_from(">II", message, at + 12 + 8 * k)[1] for k in range(count)]
            upper, face, sex, colour, _, long = struct.unpack_from(">IIBBII", message, here)
        except struct.error:
            continue
        address = message[here + 18:here + 18 + long] if 1 <= long <= 400 else b""
        if upper > 99_999 or face > 99_999 or sex not in (MALE, FEMALE) or colour > 20 or address[-1:] != b"\0" or not all(32 < c < 127 for c in address[:-1]):
            continue
        if all(p // 10_000_000 in KINDS and p // 1_000_000 % 10 == sex for p in parts):
            found.append((at, (sex, tuple(parts), colour)))
    return found


def of_player(message, at):
    """What the player wears whose record begins at this place of the message; the female starter when it does not say."""
    return next((wear for place, wear in worn(message) if place > at), UNSAID)


def dressing(wear):
    """All parts of a body. The replay lists everything but what goes without saying: those of the start, and a head when nothing covers it."""
    sex, parts, _ = wear
    parts = list(parts) or [p + sex * 1_000_000 for p in STARTER]
    kinds = {p // 10_000_000 for p in parts}
    if not kinds & {2, 6}:
        parts.append(20_000_000 + sex * 1_000_000)
    if not kinds & {3, 4, 5}:
        parts.append(50_000_001 + sex * 1_000_000)
    return parts


def read_colours(table):
    """{number: (red, green, blue), each up to 1} of ResDimensionSkinColor. A row has two: that of the closet, which is what the player picks from, and that of the match."""
    out = {}
    for row in table_rows(table):
        closet, = struct.unpack_from("<I", row, 1)
        size, = struct.unpack_from("<I", row, 5 + closet)
        out[row[0]] = tuple(v / 255 for v in bytes.fromhex(row[9 + closet:8 + closet + size].decode()))
    return out


@functools.lru_cache(1)
def tables():
    """(the colours, {part: number of the colour it brings along}); a few faces come with a colour of their own (bBindSkin, the end of a row)."""
    found = kept("ResDimensionSkinColor.bytes", "ResDimensionPart.bytes")
    return (read_colours(found["ResDimensionSkinColor.bytes"]) if "ResDimensionSkinColor.bytes" in found else {},
            {struct.unpack_from("<I", row)[0]: row[-1] for row in table_rows(found["ResDimensionPart.bytes"]) if row[-1]} if "ResDimensionPart.bytes" in found else {})


def skin_colour(wear):
    """What the game's BattleDimensionHeroModelLoader.ChangeSkinColor gives the shader as _SkinColor; None changes nothing."""
    colours, bound = tables()
    found = colours.get(next((bound[p] for p in wear[1] if p in bound), wear[2]))
    return None if found == (1, 1, 1) else found


class Joint:
    """One bone of the joined skeleton: the transforms of the same path in every part."""

    def __init__(self, name, transform):
        self.m_Name, self.m_IsActive, self.m_Component, self.m_Children = name, True, [], []
        self.m_GameObject, self.same = self, []
        self.m_LocalPosition, self.m_LocalRotation, self.m_LocalScale = (
            transform.m_LocalPosition, transform.m_LocalRotation, transform.m_LocalScale)
        self.object_reader = types.SimpleNamespace(path_id=("joint", id(self)))

    def read(self):
        return self

    def join(self, transform):
        """Take in a part's transform and all below it."""
        self.same.append(transform.object_reader.path_id)
        for child in transform.m_Children:
            child = child.read()
            name = child.m_GameObject.read().m_Name
            mine = next((c for c in self.m_Children if c.m_Name == name), None)
            if mine is None:
                self.m_Children.append(mine := Joint(name, child))
            mine.join(child)

    def at(self, path):
        joint = self
        for name in path.split("/"):
            joint = next(c for c in joint.m_Children if c.m_Name == name)
        return joint


class FlowbornRig(hm.HeroRig):
    def __init__(self, store, hero_id, skin_id, dictionary, lod=1, wear=UNSAID):
        """wear: the sex, the parts and the colour of one player, as worn() reads them."""
        self.hero_id, self.skin_id, self.skin_tint = hero_id, skin_id, skin_colour(wear)
        self.clip_set, weapon = HEROES[hero_id]
        male = wear[0] == MALE
        sex, number = ("M", 101) if male else ("F", 102)
        level = min(max(lod, 1), 3)
        self.info, self.actions = {}, {}
        try:
            _, self.info = hm.actor_info(store, hero_id, dictionary)
            self.actions = hm.action_clips(store, hero_id, dictionary)
        except FileNotFoundError:                        # 581 is not in this install's tables yet
            pass
        for bundle in TEACHERS:
            store.bundle(bundle)
        self.parts, self.bundle, self.prefab, self.stand_in = [], None, None, None
        for part in dressing(wear):
            problem = None
            for detail in dict.fromkeys((level, 2, 3, 1)):       # a few parts cannot be read at one of their details
                try:
                    bundle, prefab = self._find(store, part, "male" if male else "female", detail)
                    self.parts.append(self._part(store, bundle, prefab))
                except (ValueError, FileNotFoundError) as exc:
                    problem = problem or exc
                    continue
                self.bundle, self.prefab = self.bundle or bundle, self.prefab or prefab
                break
            else:
                if part % 1_000_000:                     # what goes without saying may be missing: bare wrists
                    self.stand_in = f"without {KINDS[part // 10_000_000]} {part}: {problem}"
        if not self.parts:
            raise ValueError(self.stand_in or "no part of this body is in this install")
        self.root_transform = Joint(self.prefab, self.parts[0][1])
        for _, transform in self.parts:
            if "_Backgear_" in (name := transform.m_GameObject.read().m_Name):       # wings and flags have bones of their own
                self._hang(BACK, name, transform)
            else:
                self.root_transform.join(transform)
        self.skeleton_source = "parts"
        self.paths = self._transform_paths()
        self.index = self.parts[0][0]
        self._add_weapon(store, sex, number, weapon, level)
        self.clips, self.clip_sources, self.alias = {}, {}, hm.StateNames({})
        self.animation_kind = "Animator controller"
        env, _ = store.bundle(f"assetbundle/dimension/weapon/{number}{weapon}0000_battle_low.assetbundle")
        found = {}
        for obj in env.objects:
            name = obj.type.name == "AnimationClip" and re.fullmatch(rf"Anim_{sex}_P0000_Fullbody_{self.clip_set}_(\w+?)_N_(\d+)_Lod0", obj.peek_name())
            if name:
                clip = hm.decode_muscle_clip(obj.read_typetree(), self.paths)
                found[name[1] if name[2] == "01" else f"{name[1]}_{int(name[2])}"] = clip
        self._add_clips(found, "parts")
        for wanted, like in [(f"{name}_1", name) for name in found] + [("Atk10", "Atk1"), ("Atk11", "Atk2")]:
            if like in found:                            # the tables of the mage ask for Spell3_1
                self._add_clips({wanted: found[like]}, "parts")
        if "Idle" not in self.clips:
            raise ValueError(f"no Idle clip of {self.clip_set} among {sorted(found)[:12]}")

    def _hang(self, slot, name, transform):
        self.root_transform.at(slot).m_Children.append(joint := Joint(name, transform))
        joint.join(transform)

    @staticmethod
    def _find(store, part, word, level):
        """(bundle, prefab) of a part: a bundle of its own, else the one with the clothes of the start. What fits both sexes exists once, with either's letter
        and number."""
        low = "_low" if level == 3 else ""
        other = part + (1_000_000 if part // 1_000_000 % 10 == MALE else -1_000_000)
        own, twin = (f"assetbundle/dimension/part/part_{p}_battle{low}.assetbundle" for p in (part, other))
        name = rf"Prefab_[MF]_P0000_{KINDS[part // 10_000_000]}_[A-Z]{part % 10_000:04d}_Lod{level}"
        for bundle in (own, f"assetbundle/dimension/hero/{word}_hero_battle{low}.assetbundle", *([twin] if part // 10_000_000 in (6, 8, 9) else [])):
            try:
                env, _ = store.bundle(bundle)
            except FileNotFoundError:
                continue
            for obj in env.objects:
                if obj.type.name == "GameObject" and re.fullmatch(name, found := str(obj.peek_name())):
                    return bundle, found
        raise FileNotFoundError(f"{name} is in no bundle here")

    @staticmethod
    def _part(store, bundle, prefab):
        env, _ = store.bundle(bundle)
        root = hm.prefab_root(env, prefab)
        return hm.ObjectIndex(store, bundle), next(p.component.read() for p in root.m_Component if p.component.type.name == "Transform")

    def _add_weapon(self, store, sex, number, weapon, level):
        """The weapon in the right hand; without one of that sex the other's, without any none."""
        for s, n, detail in itertools.product((sex, "F", "M"), (number, 203 - number), dict.fromkeys((level, 2, 3, 1))):
            for low in ("", "_low"):
                try:
                    part = self._part(store, f"assetbundle/dimension/weapon/{n}{weapon}0000_battle{low}.assetbundle",
                                      f"Prefab_{s}_P0000_Weapon{weapon}_A0000_Lod{detail}")
                except (ValueError, FileNotFoundError):
                    continue
                self._hang(HAND, part[1].m_GameObject.read().m_Name, part[1])
                self.parts.append(part)
                return

    def _skin_renderers(self):
        out = []
        for index, transform in self.parts:
            self.skin_transform, self.index = transform, index
            for name, renderer in super()._skin_renderers():
                renderer.index_of_part = index
                out.append((name, renderer))
        return out

    def _add_skinned(self, scene, renderer, by_path_id, root_node, name):
        self.index = renderer.index_of_part
        super()._add_skinned(scene, renderer, by_path_id, root_node, name)

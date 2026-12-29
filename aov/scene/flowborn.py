"""Flowborn's body. This hero has no prefab: the player puts it together, so the game keeps heads, hair, clothes and weapons
apart (assetbundle/dimension) and joins them on one skeleton. FlowbornRig does the same with the clothes everyone starts with.
"""
import re
import types

from aov.scene import hero_model as hm

HEROES = {581: ("Tank01", "12"), 582: ("Mage01", "14"), 584: ("Marksman01", "13")}        # hero: (clips, weapon)
PARTS = ("Onesie_A0001", "Head_A0000", "Hair_A0000")
HAND = "Root/Slot_Hand_R"
# The bundles of the parts do not tell how their objects are laid out; those of any other hero do.
TEACHERS = ("assetbundle/battle/hero/528_damo_battle_base_low.assetbundle",
            "assetbundle/battle/hero/528_damo_battle_base_low_raw_h.assetbundle")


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
    def __init__(self, store, hero_id, skin_id, dictionary, lod=1, female=True):
        self.hero_id, self.skin_id = hero_id, skin_id
        self.clip_set, weapon = HEROES[hero_id]
        sex, word, number = ("F", "female", 102) if female else ("M", "male", 101)
        level = min(max(lod, 1), 2)
        self.info, self.actions = {}, {}
        try:
            _, self.info = hm.actor_info(store, hero_id, dictionary)
            self.actions = hm.action_clips(store, hero_id, dictionary)
        except FileNotFoundError:                        # 581 is not in this install's tables yet
            pass
        for bundle in TEACHERS:
            store.bundle(bundle)
        low = "_low" if level == 2 else ""
        self.bundle = f"assetbundle/dimension/hero/{word}_hero_battle{low}.assetbundle"
        self.prefab = f"Prefab_{sex}_P0000_{PARTS[0]}_Lod{level}"
        self.parts = [self._part(store, self.bundle, f"Prefab_{sex}_P0000_{part}_Lod{level}") for part in PARTS]
        self.root_transform = Joint(self.prefab, self.parts[0][1])
        for _, transform in self.parts:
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

    @staticmethod
    def _part(store, bundle, prefab):
        env, _ = store.bundle(bundle)
        root = hm.prefab_root(env, prefab)
        return hm.ObjectIndex(store, bundle), next(p.component.read() for p in root.m_Component if p.component.type.name == "Transform")

    def _add_weapon(self, store, sex, number, weapon, level):
        """The weapon in the right hand; without one of that sex the other's, without any none."""
        for s, n in ((sex, number), (sex, 203 - number), ("F", 101), ("M", 101)):
            for low in ("", "_low"):
                try:
                    part = self._part(store, f"assetbundle/dimension/weapon/{n}{weapon}0000_battle{low}.assetbundle",
                                      f"Prefab_{s}_P0000_Weapon{weapon}_A0000_Lod{level}")
                except (ValueError, FileNotFoundError):
                    continue
                hand = self.root_transform.at(HAND)
                hand.m_Children.append(joint := Joint(part[1].m_GameObject.read().m_Name, part[1]))
                joint.join(part[1])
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

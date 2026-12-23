"""A rig stands where its actor is, whatever position the prefab's root was saved with."""
import unittest
from types import SimpleNamespace as NS

from aov.scene.hero_model import HeroRig
from aov.scene.montage_scene import Scene


def transform(name, position, path_id, children=()):
    pointer = lambda value: NS(read=lambda: value)
    return NS(m_GameObject=pointer(NS(m_Name=name)), m_LocalPosition=NS(**dict(zip("xyz", position))),
              m_LocalRotation=NS(x=0.0, y=0.0, z=0.0, w=1.0), m_LocalScale=NS(x=1.0, y=1.0, z=1.0),
              m_Children=[pointer(c) for c in children], object_reader=NS(path_id=path_id))


class RootTests(unittest.TestCase):
    def test_root_offset_is_dropped_and_bones_keep_theirs(self):
        rig = HeroRig.__new__(HeroRig)
        rig.prefab = "Soldier_Bow_Lod3"
        rig.root_transform = transform(rig.prefab, (6.13, 0.0, 0.0), 1, [transform("Bone_Car", (1.3, 0.3, 0.0), 2)])
        rig._skin_renderers = lambda: [("body", None)]
        rig._add_skinned = lambda *_: rig.meshes.append({})
        scene = Scene()
        root = rig.add_to_scene(scene, scene.node("facing"))
        nodes = scene.data["nodes"]
        self.assertEqual([abs(v) for v in nodes[root]["translation"]], [0, 0, 0])
        self.assertAlmostEqual(nodes[rig.nodes["Bone_Car"]]["translation"][0], 1.3)


if __name__ == "__main__":
    unittest.main()

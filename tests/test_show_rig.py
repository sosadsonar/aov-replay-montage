"""The hero-screen model's bones and the battle bones they follow."""
import unittest

import numpy as np

from aov.scene.effect_runtime import quaternion_matrix
from aov.scene.show_rig import is_body, kind, matrices, parts


class ShowRigTests(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual([kind(n) for n in ("Bone_L_Cloak01", "Bip001 Xtra05Opp", "Bone052", "Bone_weapon", "Bone_Skirt3_Left")],
                         ["cloak", "xtra", "", "weapon", "skirt"])
        self.assertEqual([is_body(n) for n in ("Bip001 L Hand", "Bip001 Xtra01", "Bone_Hair01")], [True, False, False])

    def test_matrices_and_back(self):
        rng = np.random.default_rng(3)
        turn = rng.normal(size=(50, 4))
        turn /= np.linalg.norm(turn, axis=1)[:, None]
        track = {"translation": rng.normal(size=(50, 3)), "rotation": turn, "scale": rng.uniform(.5, 2, (50, 3))}
        back = parts(matrices(track, {k: v[0] for k, v in track.items()}, 50))
        np.testing.assert_allclose(back["translation"], track["translation"])
        np.testing.assert_allclose(back["scale"], track["scale"])
        np.testing.assert_allclose(quaternion_matrix(back["rotation"]), quaternion_matrix(turn), atol=1e-9)
        self.assertTrue(((back["rotation"][1:] * back["rotation"][:-1]).sum(axis=1) >= 0).all())


if __name__ == "__main__":
    unittest.main()

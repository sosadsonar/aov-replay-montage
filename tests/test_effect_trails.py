"""The bands particles draw behind themselves, and passes that write no colour."""
from types import SimpleNamespace as Row
import unittest

import numpy as np

from aov.scene.effect_runtime import EffectPlayer
from aov.scene.shaders import Pass

MODULE = {"mode": 0, "ratio": 1.0, "lifetime": .5, "minVertexDistance": 0, "textureMode": 0, "worldSpace": False,
          "dieWithParticles": True, "sizeAffectsWidth": True, "sizeAffectsLifetime": False, "inheritParticleColor": True,
          "colorOverLifetime": 1.0, "colorOverTrail": 1.0, "widthOverTrail": 3.0}


def draw(age, **changes):
    """One particle that lives 2 s and flies 4 u along x; returns the bands drawn at an age."""
    particle = Row(birth=np.zeros(1), life=np.full(1, 2.0), size=np.full((1, 3), .5), color=np.full((1, 4), .5),
                   random=np.zeros((1, 32)), path=np.linspace([[0, 0, 0]], [[4, 0, 0]], 49))
    system = Row(settings={"TrailModule": {**MODULE, **changes}}, node=0, duration=2.0, scaling=1, world=False,
                 trail={"materials": [7], "order": 0}, curve=lambda c, u, r: np.full(len(u), float(c)),
                 gradient=lambda g, u, r: np.full((len(u), 4), float(g)))
    instance = Row(clock=lambda s: 1.0, starts=[0.0], delays=[0.0], own_scale=lambda s: np.ones(3), animated=lambda n, t: {},
                   node_matrices=lambda n, t: np.tile(np.eye(4), (len(t), 1, 1)))
    bands = []
    player = Row(size_and_color=EffectPlayer.size_and_color,
                 ribbon=lambda batches, instance, node, numbers, order, path, width, color, *rest: bands.append((path, width, color)))
    EffectPlayer.add_trails(player, {}, instance, system, particle, age, None)
    return bands


class TrailTests(unittest.TestCase):
    def test_band_reaches_back_its_share_of_the_life(self):
        (path, width, color), = draw(1.5)
        self.assertAlmostEqual(path[0, 0], 3.0, 3)       # the particle
        self.assertAlmostEqual(path[-1, 0], 1.0, 3)      # half a life, 1 s, earlier
        self.assertAlmostEqual(width[0], 1.5)
        self.assertAlmostEqual(color[0, 0], .5)

    def test_young_band_starts_at_the_birth(self):
        (path, *_), = draw(.5)
        self.assertGreaterEqual(path[:, 0].min(), 0)
        self.assertLess(path[-1, 0], .1)

    def test_band_ends_with_its_particle_or_outlives_it(self):
        self.assertEqual(draw(2.5), [])
        (path, *_), = draw(2.5, dieWithParticles=False)
        self.assertTrue(3.0 <= path[:, 0].min() and path[:, 0].max() <= 4.0)
        self.assertEqual(draw(3.1, dieWithParticles=False), [])


class PassTests(unittest.TestCase):
    def test_colour_mask_is_read(self):
        value = lambda v: {"name": v if isinstance(v, str) else "", "val": v}
        for mask in (1.0, 14.0, "_ColorMask"):
            state = {"rtBlend0": {k: value(1.0) for k in ("srcBlend", "destBlend", "blendOp")} | {"colMask": value(mask)},
                     **{k: value(0.0) for k in ("culling", "zWrite", "zTest")}}
            self.assertEqual(Pass(None, {"m_State": state, "progVertex": {"m_PlayerSubPrograms": []}}).mask, mask)


if __name__ == "__main__":
    unittest.main()

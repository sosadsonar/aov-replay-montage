"""Curves of the game's animations between, before and after their keys."""
import unittest

import numpy as np

from aov.scene.unity_anim import _eval_streamed


class StreamedCurveTests(unittest.TestCase):
    def test_a_curve_holds_before_its_first_and_after_its_last_key(self):
        rows = np.array([[.5, 0, 0, 10, 1], [1.0, 0, 0, 0, 6]])             # time, then the cubic: 1 rising to 6, then still
        out = _eval_streamed(rows, np.array([0, .25, .5, .75, 1.0, 3.0]))
        np.testing.assert_allclose(out, [1, 1, 1, 3.5, 6, 6])


if __name__ == "__main__":
    unittest.main()

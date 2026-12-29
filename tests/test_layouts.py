"""Reading the game's files where a bundle does not say how its parts are laid out."""
from types import SimpleNamespace
import unittest
from unittest import mock

from aov.scene import unity_montage_models as models


class Node(SimpleNamespace):
    pass


def layout(kind, *names):
    return Node(m_Type=kind, m_Name="Base", m_Level=0, m_Children=[Node(m_Name=n) for n in names])


class LayoutTests(unittest.TestCase):
    def test_a_renderer_nobody_described_begins_like_one_that_was(self):
        """The game keeps more in its renderers than Unity does; read without that, a rope cost the whole fight."""
        stock = layout("LineRenderer", "m_Enabled", "m_SortingOrder", "m_Positions", "m_Loop")
        with mock.patch.dict(models.LAYOUTS, {23: layout("MeshRenderer", "m_Enabled", "m_Yarp", "m_SortingOrder", "m_Streams")}, clear=True):
            made = models._renderer(120, stock)
            self.assertEqual(([n.m_Name for n in made.m_Children], made.m_Type), (["m_Enabled", "m_Yarp", "m_SortingOrder", "m_Positions", "m_Loop"], "LineRenderer"))
            self.assertIs(models.LAYOUTS[120], made)
            self.assertIsNone(models._renderer(4, stock))                # a Transform is no renderer
        with mock.patch.dict(models.LAYOUTS, {}, clear=True):
            self.assertIsNone(models._renderer(120, stock))              # nothing is known yet


if __name__ == "__main__":
    unittest.main()

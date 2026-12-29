"""The parts of the Unreal export that need neither Blender nor Unreal."""
import ast
import json
from pathlib import Path
import struct
import tempfile
import unittest

import numpy as np

from aov.scene import film_unreal, unreal_parts as U

REPO = Path(__file__).resolve().parent.parent
STATE = {"src": 5.0, "dst": 1.0, "ztest": 4.0, "cull": 0.0}
TINTED = {"name": "t", "state": STATE, "samplers": {"_Main": "7"}, "outputs": [5, 5, 5, 6, 4],
          "fragment": [["attribute", 0], ["attribute", 1], ["attribute", 2], ["tex", "_Main", 0, 1, 0], ["const", 0.0], ["mul", 3, 2], ["tex", "_Main", 0, 1, 3]]}


def head(path):
    data = Path(path).read_bytes()
    size = struct.unpack("<I", data[12:16])[0]
    return json.loads(data[20:20 + size]), data[20 + size + 8:]


class GlbTests(unittest.TestCase):
    def test_nothing_covers_the_lens(self):
        wall = lambda far, size: [[-size, far, -size], [size, far, -size], [0, far, size]]
        floor = [[-9, -9, -1.6], [9, -9, -1.6], [0, 9, -1.6]]
        corners = np.array([wall(.8, 3), wall(8, 3), wall(.8, .2), wall(-.8, 3), floor], float)         # the fourth is behind: the lens may move through it within one picture
        self.assertEqual(U.off_the_lens(corners, np.zeros(3), np.array([0, 1.0, 0])).tolist(), [False, True, True, False, True])
        self.assertEqual(U.off_the_lens(corners, np.zeros(3), np.array([0, 1.0, 0]), 1.2).tolist(), [False, True, False, False, True])

    def test_tile_of_the_ground_fills_its_picture(self):
        quarter = np.array([[.75, .0], [1.0, .25], [.75, .25]])
        seat = U.seated(quarter, np.array([-4.0, -4.0]), np.array([4.0, 1.0]))
        self.assertTrue((seat > 0).all() and (seat < 1).all())
        np.testing.assert_allclose(seat, [[1, 1], [0, 0], [1, 0]], atol=.001)
        np.testing.assert_allclose(U.seated(quarter * 9, np.ones(2), np.zeros(2)), quarter * 9)

    def test_numbers_survive(self):
        points, coords = np.array([[1, 2, 3], [4, 5, 6], [7, 8, 10.]]), np.arange(15.).reshape(3, 5)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "a.glb"
            U.write_glb(path, [("one", [{"position": points, "triangles": np.array([[0, 1, 2]]), "material": "m", "coords": coords}]), ("none", [])])
            top, blob = head(path)
            self.assertEqual(path.stat().st_size, struct.unpack("<I", path.read_bytes()[8:12])[0])
        self.assertEqual([n["name"] for n in top["nodes"]], ["one"])           # nothing to draw, no mesh
        where = top["meshes"][0]["primitives"][0]["attributes"]
        self.assertEqual(sorted(where), ["POSITION", "TEXCOORD_0", "TEXCOORD_1", "TEXCOORD_2"])

        def read(k, width):
            view = top["bufferViews"][top["accessors"][k]["bufferView"]]
            return np.frombuffer(blob[view["byteOffset"]:view["byteOffset"] + view["byteLength"]], np.float32).reshape(-1, width)
        np.testing.assert_allclose(read(where["POSITION"], 3), [[1, 3, -2], [4, 6, -5], [7, 10, -8]])
        np.testing.assert_allclose(read(where["TEXCOORD_2"], 2), [[4, 0], [9, 0], [14, 0]])


class ShaderTests(unittest.TestCase):
    def test_same_shader_other_numbers_share_a_parent(self):
        other = json.loads(json.dumps(TINTED))
        other["fragment"][4][1] = .25
        a, b = U.hlsl(TINTED), U.hlsl(other)
        self.assertEqual(a["key"], b["key"])
        self.assertNotEqual(a["constants"], b["constants"])
        self.assertNotEqual(a["key"], U.hlsl({**TINTED, "state": {**STATE, "ztest": 8.0}})["key"])
        self.assertEqual(a["code"].count("Texture2DSample("), 1)               # one picture, read once
        self.assertNotIn("float3 pass ", a["code"])                             # a word HLSL keeps for itself

    def test_light(self):
        look_up = U.picture_look_up({"7": np.full((2, 2, 4), .5)}, {"7": [0, 0]})
        light, cover = U.evaluate(TINTED, np.array([[.1, .1, 1.0], [.1, .1, .5]]), look_up)
        np.testing.assert_allclose(light[:, 0], [.25, .125])
        np.testing.assert_allclose(cover, [0, 0])                               # what adds hides nothing
        _, cover = U.evaluate({**TINTED, "state": {**STATE, "dst": 10.0}}, np.array([[.1, .1, 1.0]]), look_up)
        np.testing.assert_allclose(cover, [.5])

    def test_lamp_sits_where_the_light_is(self):
        patches = np.array([[1, 0, 1, 1, 0, 0, .5], [40, 0, 1, 0, 1, 0, 6]], float)
        lamp = U.lamps(patches, [[0, 0, 0]])[0]
        np.testing.assert_allclose(lamp[3:6], [1, 0, 0], atol=1e-6)
        self.assertAlmostEqual(lamp[0], 1, 3)
        self.assertEqual(U.lamps(np.zeros((0, 7)), [[0, 0, 0]])[0, 6], 0)


class SparkTests(unittest.TestCase):
    def test_goes_through_its_points(self):
        spark = U.Spark([[0, [0, 0, 1], .1], [.4, [3, 1, 1], .2], [1, [5, 5, 2], .3]], 4.0)
        np.testing.assert_allclose(spark.place([0, 1.6, 4.0]), [[0, 0, 1], [3, 1, 1], [5, 5, 2]], atol=1e-9)
        for seconds in (0, 2, 4):
            for part in spark.draws(seconds, np.array([1., 0, 0]), np.array([0., 0, 1])):
                self.assertTrue(np.isfinite(part["position"]).all())
                self.assertLess(part["triangles"].max(), len(part["position"]))


class SurfaceTests(unittest.TestCase):
    def test_flat_picture_has_no_bumps(self):
        np.testing.assert_array_equal(U.normal_map(np.full((16, 16, 3), 90))[3, 3], [128, 128, 255])

    def test_grass_grows_on_green_only(self):
        corners, coords = np.array([[[0, 0, 0], [8, 0, 0], [0, 8, 0]]], float), np.array([[[0, 0], [1, 0], [0, 1]]], float)
        green, stone = np.full((4, 4, 3), (40, 140, 40)), np.full((4, 4, 3), (120, 120, 125))
        self.assertIsNone(U.grass(corners, coords, stone, 10))
        blades = U.grass(corners, coords, green, 10)
        self.assertGreaterEqual(blades["position"][:, 2].min(), -1e-9)
        self.assertLess(blades["position"][:, 2].max(), 1.2)
        self.assertEqual(blades["coords"].shape, (len(blades["position"]), 4))


class ProjectTests(unittest.TestCase):
    def test_order(self):
        film = {"size": [1920, 804], "fps": 30, "unreal_look": {"sun": 3, "fog": .1}}
        shot = {"name": "a", "clip": "c", "span": [1, 2], "camera": [], "bodies": False, "walls": False, "unreal": {"sun": 5}}
        plan = film_unreal.order(film, shot, True)
        self.assertIs(plan["walls"], False)
        self.assertEqual((plan["unreal"], plan["bodies"], plan["size"]), ({"sun": 5, "fog": .1}, False, [1920, 804]))

    def test_script_for_the_editor_is_valid(self):
        tree = ast.parse((REPO / "unreal/film_in_unreal.py").read_text(encoding="utf-8"))
        look = next(n.value for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "LOOK")
        self.assertIn("sun_side", ast.literal_eval(look))


if __name__ == "__main__":
    unittest.main()

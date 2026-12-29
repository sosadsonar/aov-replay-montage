"""One GLB with the versions of a hero's model side by side, for judging them: python -m aov.scene.model_sheet out.glb 536:8 ...

LOD1..LOD3 are what a match shows at high to low settings, Show the model of the hero screen. Names each column in the
node "<hero> <version>"; blender/render_sheet.py takes the pictures.
"""
import argparse
import json
from pathlib import Path

import numpy as np

from aov import paths
from aov.core.game_assets import AssetStore
from aov.scene import hero_model as hm
from aov.scene.montage_scene import Scene
from aov.scene.show_rig import find_show
from aov.scene.unit_rigs import PrefabRig

SPACING = 4.0


def show_rig(store, hero, skin, battle=None):
    """The hero-screen model (the best there is on this install) as it stands there, or None."""
    found = find_show(store, hero, skin, battle)
    return found and PrefabRig(store, found[0], found[1], path_id=found[2], idle=False)


def triangles(scene, first):
    return sum(scene.data["accessors"][p["indices"]]["count"] // 3 for m in scene.data["meshes"][first:] for p in m["primitives"])


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("output", type=Path)
    parser.add_argument("heroes", nargs="+", help="<hero id>:<skin id>")
    args = parser.parse_args()
    store = AssetStore(paths.BUNDLES, fetch=False)
    names = json.loads(paths.SKIN_CATALOG.read_bytes())["heroes"]
    columns = []
    for word in args.heroes:
        hero, skin = map(int, word.split(":"))
        scene, sheet, seen = Scene(), [], set()
        rigs = []
        for lod in (3, 2, 1):
            rig = hm.load(store, hero, skin, paths.ZSTD_DICT, lod=lod)
            if rig.prefab not in seen:
                seen.add(rig.prefab)
                rigs.append((rig.prefab.rsplit("_", 1)[1], rig))
        show = show_rig(store, hero, skin, rig.prefab)
        rigs += [("Show", show)] if show else []
        for k, (label, rig) in enumerate(rigs):
            title = f"{names[str(hero)]['name']} {label}"
            root = scene.node(title, translation=[k * SPACING, 0, 0], children=[])
            before = len(scene.data["meshes"])
            rig.add_to_scene(scene, root)
            idle = next((n for n in ("Idle", "Idle_Show", "Show_Idle", "idle") if n in rig.clips),
                        next((n for n in rig.clips if "idle" in n.lower()), None))
            if idle:
                pose = rig.pose_tracks([{"clip": idle, "start": 0.0, "end": 1.0, "fade": 0.0, "offset": 0.0, "speed": 1.0, "source": idle}],
                                       np.array([0.3, 0.4]))
                for path, tracks in pose.items():
                    scene.data["nodes"][rig.nodes[path]].update({key: [float(v) for v in value[0]] for key, value in tracks.items()})
            sheet.append({"title": title, "x": k * SPACING, "prefab": rig.prefab, "triangles": triangles(scene, before), "idle": idle,
                          "clips": len(rig.clips)})
        path = args.output.with_name(f"{args.output.stem}_{hero}{args.output.suffix}")
        scene.data["scenes"][0]["extras"] = {"sheet": sheet}
        path.write_bytes(scene.file_bytes())
        columns += sheet
        print(path.name, sheet, flush=True)


if __name__ == "__main__":
    main()

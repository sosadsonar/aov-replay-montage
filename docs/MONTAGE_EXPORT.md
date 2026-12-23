# From a recorded match to a clip: bodies, effects, sound

How a match that the game's own code has replayed ([NATIVE_VM.md](NATIVE_VM.md)) becomes a Blender project or a GLB, what
is the game's and what is ours. Measured on a 16-minute match with build 1.64.1.14.

## Use

```
python -m aov.scene.export_match <match> --list                              who killed whom; exports nothing
python -m aov.scene.export_match <match> --at 3:20-3:35                      <lab>/out/montage/<match>/03m20_clip.blend
python -m aov.scene.export_match <match> --deaths --before 7 --after 3       every hero death; also --kills, --streaks N
python -m aov.scene.export_match <match> --full --part 60                    the whole match; --one-file for a single file
```

| Choice | Values |
| --- | --- |
| `--format` | `blend` (default), `glb`, or both |
| `--audio` | `flac` (default), `wav`, `ogg`, `m4a`, `mp3`, `none`; `--stems` adds hero / others / voices / announcer |
| `--lod` | `show` (default, hero screen), `1`, `2`, `3`; a hero without that model gets the next best, the run prints which |
| rest | `--focus HERO --fps --art-level --max-units --no-units --no-effects --markers --eyes --from --to --merge --slow --size --jobs` |

**Why .blend.** A GLB has no particles, no moving texture coordinates and no additive blending, so it cannot hold the
effects. Alembic and USD keep changing meshes but not the game's shaders. `blender/make_blend.py` puts the bodies, the camera
of the plan and the sound into a project together with a script that rebuilds the effects on every frame. Blender asks once
to allow it. Keep `<clip>.vfx/` beside the project. About 0.16 s a frame for the effects of a team fight, so the preview
drops frames to stay with the sound; rendering is exact. Do not hook `render_pre` to change those meshes: Blender 5.3 crashes.

`blender/render_clip.py clip.glb clip.plan.json out/` renders numbered pictures with slow motion; the plan's camera and speed
are a first proposal to edit, and an existing plan is never overwritten.

## Time and size

| Step | Measured |
| --- | --- |
| Replaying the match once (kept as a record) | about 1.15 times the length of the match |
| First 15 s clip at 60 fps, `--lod show`, to .blend + sound | 56 s; .blend 73 MB, .vfx 18 MB, GLB 43 MB |
| Every hero death, 10 s each, GLB, LOD3, 3 at a time | 5.5 s and 37 MB a clip (16 MB of it is the same map) |
| Whole match in one GLB, 30 fps, LOD3, every unit | 977 s; GLB 412 MB, .vfx 72 MB, FLAC 81 MB |

## Bodies

- **Clips** come from the battle code's own animation events (`aov/native/clips.py`). Lane minions have no death action: the
  logic calls `LObjWrapper.PlayAnimation("Dead")` itself, which is why that call is recorded. A minion's body stays 47 frames.
  A hero's is removed by the view, which we do not run: we keep it to the end of its `Dead` clip, 3.1 s at least (a video of
  the match shows 1.7 s and more).
- **Height** is recorded too: Aya on a teammate stands at 2.4 u, the ground is 0.2.
- **Models.** LOD1 and LOD2 share one mesh of about 3000 triangles, LOD3 has about 1000. The game only downloads the finer
  ones with its HD resources: on the phone used here four of ten skins have LOD3 alone.
- **Show models** (4,500 to 33,000 triangles) have no battle clips and other bones (`aov/scene/show_rig.py`). Body bones have
  the same names and follow the battle skeleton. Hair, cloth and weapons are numbered differently, so each follows the
  battle bone of its kind that stood nearest at bind time. A bone the prefab scales to 0 stays hidden; weapons only the hero
  screen uses are hidden. Effects still hang on the battle skeleton. Checked by eye: three heroes in 4 poses each.
- **Their light is ours.** Match textures carry painted light, Show textures do not. The GLB gets normal, roughness, metal and
  occlusion maps (the game's mask is rough, metal, occlusion in R, G, B); `blender/body_light.py` shades them in the
  game's gamma numbers.
- The disk under each hero with `--markers` is ours (blue team 1, red team 2). Rings with ornaments are the game's own buff effects.

## Effects

`effect_export.py` finds the prefab of every effect event, `effect_runtime.py` plays particle systems, animated meshes and
trails (`TrailRenderer`, and the bands particles draw behind themselves: `TrailModule`), `glsl.py` turns the game's fragment shaders into shader nodes.

- A skin's own effect: `prefab_skill_effects/hero_skill_effects/{folder}/{hero}{skin:02}/{name}`, else the plain one. Which
  hero's skin counts is the originator, or the target with `bUseTargetSkinEffect`.
- Colours are blended in gamma space: view transform Raw, textures Non-Color.
- A hero may use another hero's effect. `resourcepackerinfosetall.assetbundle` is the game's own list of every resource and its
  bundle (path hash in the low 32 bits of `HashCode`); `AssetStore.where` asks it when the match's own bundles lack a name.
- The report's `not_in_game_files` names effects that this list does not have for that skin either, so the game shows nothing there.
- A shader pass that writes only alpha (`colMask` 1) stores the game's bloom and is left out. Drawn as colour it is a black panel.
- Not reproduced: the ribbon mode of `TrailModule` (no effect of the two matches looked at uses it); the uniforms
  `_ColorMaskTex_Wrap, _Saturation, _TriggerLevelOffset, _UVTime` read as 0; Unity's noise is approximated and random seeds
  differ, so single sparks are elsewhere.
- **Depth of field.** The effects are see-through and write no depth, so EEVEE's usual blur gives them the background's.
  `prepare_pictures` turns on `use_bokeh_jittered` and sets `bokeh_max_size` to 0: the camera itself moves over the lens
  between samples. 64 samples are smooth at f/0.25. Effects that ignore depth are then drawn at 0.9 of their distance, not 0.2.
- **Eyes.** The camera sits at the bone `Bip001 Head`, 0.12 u up and 0.45 u ahead on the side it looks to (clear of hair and
  collar). The direction is the body's or the enemy's, not the head bone's, which shakes with every step.
- **Nothing personal in the files.** A .blend remembers the folder it was saved in and Blender writes that and the date into
  PNGs. `make_blend.py` saves in an unnamed folder and moves the project; the stamps are off.

## Sound

Wwise events of the same actions, decoded from the game's banks, Vietnamese voices first (`match_sound.py`). Not reproduced:
game parameters (RTPC), bus volumes, random spread. The 10 s window of the multi-kill announcer is our assumption.

# From a recorded match to a clip: bodies, effects, sound

How a match that the game's own code has replayed ([NATIVE_VM.md](NATIVE_VM.md)) becomes a Blender project or a GLB, what
is the game's and what is ours. Measured on a 16-minute match with build 1.64.1.14.

## Use

```
python -m aov.scene.export_match <match> --list                              who killed whom; exports nothing
python -m aov.scene.export_match <match> --list --json                       the same and the fights, for programs
python -m aov.scene.export_match <match> --fights 4 7                        whole fights by their number in the list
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
drops frames to stay with the sound; rendering is exact.

**Rendering from the window.** Render Animation runs in a second thread. Changing meshes, hiding objects or making new ones from a
handler there crashes Blender 5.3 as long as a 3D view is open (tried in six combinations; only leaving out all three got through).
The project therefore leaves the effects alone during such a render and brings its own button, AoV > Render video, which renders a
copy of the project in `blender --background` and joins the pictures with ffmpeg. Two traps on the way: while an animation renders,
`scene.camera.matrix_world` keeps the place from before (sprites then face an old camera and seem to lag; use the evaluated camera of the
handler's depsgraph), and EEVEE prepares lamp shadows although there is no lamp (`use_shadows = False` halves the time of a picture).

`blender/render_clip.py clip.glb clip.plan.json out/` renders numbered pictures with slow motion; the plan's camera and speed
are a first proposal to edit, and an existing plan is never overwritten.

## A film from several clips

`python -m aov.scene.film film.json draft | render | finish out.mp4 | cut out.mp4` cuts shots from exported clips (GLB and .vfx). The head of
`aov/scene/film.py` lists the fields. Per shot: a stretch of the match, speed, camera rows, hits, and `dying` for a hero whose eyes close.

- Motion blur is the average of `subframes` pictures over half a frame, so effects blur too.
- `look` (`blender/film_look.py`) adds haze, a river that mirrors, and flattened shadows. None of it is the game's.
- The camera keeps out of rocks: `Walls` casts rays against the map, comes closer smoothly before something is in the way, and holds
  eyes 0.35 u off every wall. Bodies closer than 1.7 u to somebody's eyes are left out unless they are looked at.
- `flash` and `dust` are 4 x 4 flipbooks on black. The last two pictures are never shown: image generators put a mark there.
- 1,400 pictures of 1920 x 804 with 4 subframes took about 45 minutes with other work beside it, grading and cutting 3.5 more.
  A Blender holds up to 3.8 GB; `film.py` starts only as many as fit. Starting more by hand ran 30 GB full and the kernel killed one.

### With a script

`aov/scene/film_script.py` turns a script into such a film: `use` names a camera of `film_cameras.json`, `cast` fills in the heroes, `beats` and `bpm` set
the length. `film_story.json` is a 42-second script to fill in (`--new`).

- `toward` measures `yaw` from the line between two heroes, taken once per shot in the middle of its time. Fixed map angles hid the second hero
  behind rocks or outside of the picture in half of the shots tried.
- `"facing": true` measures `yaw` from the way the first hero of `on` looks, on the whole of the move: 0 is behind the back, 180 in front of the face. A body in the
  `.glb` looks along the -z of its "<hero> facing" node; checked with pictures from both sides and against the way heroes run.
- A shot gets exactly its number of pictures: `clip_clock.moments` multiplies all speeds by one factor. Cuts are rounded from the start of the film, so
  errors do not add up. `hit_beat` moves the start of the shot, in steps of 5 ms, until the hit is on the beat.
- `focus` takes a hero's name. Depth of field needs `samples` 16 with 4 subframes.
- `film_paint.py` flies into a picture with a depth map. The camera uses a widened, blurred depth so that nothing tears; what the light goes behind uses
  the sharp one. A push above .15 bends trunks at the edge.
- `alone` renders one hero on a transparent ground for `stage`. Its effects are left out: they carry no owner.
- First person from inside a shield shows the shield's texture very large and blocky. Use a camera outside of it.
- `film_score.py` makes the music from sines and noise, in three beats to the bar, by the `music` of each shot.

- `python -m aov.scene.film_check film.json [film.mp4]` measures the film: first cut, place of the peak, silence before it (`hush`), changes of speed, hits
  against the beat; with Unreal's bake also walls near the lens and between lens and heroes (the map alone: no grass, no other heroes); with the finished
  film flashes, length and loudness. The numbers come from a montage rulebook and are starting points; `"rules"` in the film replaces them.
- Slow motion at every hit made none of them count. The film that passed keeps two changes of speed, and its last hit comes after one silent beat.

- Through somebody's eyes their own effects fill the picture. `bake_unreal.py` leaves out what is closer than 1.2 m there, and in every shot a triangle that
  faces the lens and would cover all of it.
- **A veil for a single picture** (grey in one shot, red in another, both through somebody's eyes) was an effect of 5 m lying right behind the lens. A picture
  is taken in several moments while the camera moves, and the lens passed through it. `off_the_lens` now drops such faces behind the lens as well.
  `film_check` finds such pictures in the finished film (`whole`: 44 % of the picture was unlike both neighbours, real flashes reach 6 %).
- Two editors and a browser once ran 30 GB full and the render was stopped. It goes on where it was; `"lanes": 1` needs half the memory.
- **A camera that trembles has two causes.** `"shake"` used to swing 2 to 9 times a second, up to 15 pixels: a machine, not a hand. It now drifts below one
  swing a second. And a hero who dashes pulled the camera in uneven steps (27, 19, 22, 27, 17 cm), because its place was averaged from only nine moments of
  equal weight; now 43, the outer ones counting little. Eyes follow the head evened out over some pictures. `film_check` says `steady`: 1.5 pixels at most.
- `film_check` also names those who fall outside of the picture or behind a rock. An eye on contact sheets had missed one of them.

### In Unreal Engine 5

With `"engine": "unreal"` the same script is rendered by Unreal (`aov/scene/film_unreal.py`; tried with 5.9 on Linux, Intel Arc iGPU, Vulkan SM6, software
Lumen). Three steps for each shot:

1. `blender/bake_unreal.py` places camera and bodies as `render_clip.py` does, then writes bodies as Alembic caches, the effects of every picture as one
   mesh in `effects.glb` (their shader numbers in up to 8 UV sets), and camera, lamps and visibility in `shot.json`. Materials and pictures are shared by
   all shots, in `stock/`, named after their content.
2. `unreal/film_in_unreal.py` runs inside the editor: imports, builds materials (the game's fragment shaders from `unreal_parts.hlsl`), a level and a
   level sequence, then renders with Movie Render Queue.
3. `film.py finish` grades, cuts and adds sound as before.

What was learned:

- One editor per shot. An editor that brought in twelve shots before rendering filled 30 GB of memory and all swap.
- **Bringing in and rendering are two editors, one after the other** (`film_unreal.run`, `brought.json` in the project says what is there). An editor keeps what it needed to bring a shot in:
  at 1920 x 1080 with depth one editor for both reached 19.6 GB, two reach 13.2 and 13.7 GB. On a chip without memory of its own about 8 GB of that are pictures of the graphics chip.
  When memory runs out all the same, only the render ends (`machine.apart`).
- Start with `-ExecCmds="py file"`. `-ExecutePythonScript` ends the editor when the script returns, before Movie Render Queue has a picture.
- All bodies of a shot go into one `import_asset_tasks`. Materials go onto components: setting them in a static mesh builds the mesh again.
- Delete the sequence before the level. A level that a sequence points to is not deleted, and `new_level` then returns False without an error; the actors
  landed in another level, and the picture showed all effects at once from a camera that did not move.
- `r.Lumen.TranslucencyVolume.Enable 0`: on this GPU that volume held rubbish, seen as coloured smudges in the haze.
- `r.RDG.TransientAllocator 0`: with it on, single pictures had glowing dots with black squares in them (up to 10,000 changed pixels at 960 x 402, in 3 of
  36 pictures; none with it off). Switching off async compute did not help.
- A geometry cache plays from the start of its section and begins again after its last picture. A section that began ten pictures early put every hero ten
  pictures ahead of the effects and the camera, and back at the start in the last ten. Check that shields surround their heroes, also in the last picture.
- Two editors render different shots at a time when 18 GB of memory are free, 28 with depth (`"lanes"` in the film, 1 turns it off). The second one works in a copy of the
  project, `<film>.unreal2`. While one brings in bodies the other has the graphics chip for itself.
- Measured in the editor (Intel Arc of Meteor Lake, Mesa 26.0): 0 to 1 % of the graphics chip and about one core while bodies come in, 62 % while it
  renders. Unreal refuses ray tracing in hardware on this driver ("disabled because of failed profile check"); Lumen traces in software.
- `finish film.mp4` writes H.264 to share, `cut film.mov` the same pictures as ProRes 422 HQ, 10 bit, to keep or to edit. The film is joined from single
  pictures, never from finished videos: each further encoding would cost quality.
- Most of the time of a draft goes into bringing in the bodies: 1 to 2 minutes a shot, against 10 to 25 s for its pictures.
- The game mixes colours in gamma numbers, Unreal mixes light. Half-covering effects are therefore thinned by the square root of their cover.
- Flat, level effects above the camera are left out (`CEILING`): the game draws them for a camera that is always higher.
- Grain on cliffs is projected from three sides; along the game's own texture coordinates it became long bright scratches.
- The ground's materials carry a texture transform (`KHR_texture_transform`, scale 4). Without it every tile showed a sixteenth of its picture, four times
  too large, with hard edges between tiles. `unreal_parts.seated` applies it; `M_ground` clamps and has no bumps at the edges, which drew dark lines.
- `top_down` measures `yaw` from the line between the two heroes, so that they lie side by side. In a 2.39:1 picture they were cut off above and below.
- `"hide": ["map_310"]` in a shot's `unreal` leaves parts of the map out, such as the flat painted tree behind the river.

`python -m aov.scene.film_unreal film.json editor` starts an editor that stays open and listens to MCP on port 8765 (Unreal's ModelContextProtocol plugin);
`call TOOLSET TOOL '{...}'` speaks to it, `render` uses it while it runs, `close` ends it. `print` goes to the editor's log, not into the answer.

### Raw pictures and post

`film raw` (`film_raw.py`) renders shots of their own, `raw-<shot>`: constant speed, `blur`, `vignette`, `shift` and `grain` at 0, no camera shake, handles at both
ends, and twice the pictures where the script slows down below .8. `film.json fps 60` sets the pictures a second of all shots, `fps 120 5-kill` of one, `fps auto` takes the
choice back: kills then get the 120 their recipe wishes (`"raw": {"dense": 120}`). Beside each picture lie

- `depth/00000.png`: 16 bits, `log2(1 + metres) * 6000`, from Unreal's `MovieRenderQueue_WorldDepth` pass. `film_fog.unpack` reads it;
- `people.json`: for every hero near the camera the place in the picture, the width of a metre there, the distance and the place on the map;
- `times.json`: the match second of every picture. The sound follows it, also after a speed ramp (`--clock` of the keyframe renderer).

`film_post.py` paints fog, color and bars onto copies, in this order, so that bars stay sharp. `film_theme.py` colors the map around one spot: `Theme*` values in the
`Mood` parameter collection, read by every material of the map and by none of the heroes. A project made before is brought up to date by itself; its
materials are compiled once more. `film_upright.py` turns the cameras for a tall picture.

`film_edit.py` keeps the timeline, beats and sound layers in `film.json`; `film_post plan` applies them. `aov/replay/fights.py` groups kills into fights and
`film_shots.py` proposes shots for them from `film_recipes.json`. What depends on the operating system (free memory, fonts, the paths of Unreal and the
NDK) is in `aov/core/machine.py`. The start of the app is tried on Windows and macOS with every package (`tools/smoke.py`), a whole film is not.

## Time and size

| Step | Measured |
| --- | --- |
| Replaying the match once (kept as a record) | about 1.15 times the length of the match |
| First 15 s clip at 60 fps, `--lod show`, to .blend + sound | 56 s; .blend 73 MB, .vfx 18 MB, GLB 43 MB |
| A 42 s film in Unreal, 1920 x 804, 6 samples a picture, Intel Arc iGPU | about 2.5 s a picture, 1.5 h in all |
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
- **What a hero turns into wears the skin too.** The battle code names a plain model (Volkath on his horse), and the game's view then looks up the model of the skin
  that is worn. `other_model` in `replay_montage.py` does the same; before, he lost his skin whenever he mounted. It also concerned Liliana, Dirak, Zill, Edras, Krixi and others.
  Some models still cannot be loaded, among them Billow's shark: the hero keeps the own body there.
- **Flowborn wears the player's own clothes** (`aov/scene/flowborn.py`): sex and parts come from the replay, each part is a prefab, and all share one skeleton. A flag or wings hang on
  `Slot_Backgear_B`; hats, masks and things for the back exist once for both sexes. The colour of the skin is that of the match, which is a
  shade of grey over the painted skin and not the colour shown in the closet. `BODIES` 7 marks the clips made since.
- **Skin weights.** For compressed meshes, Unity stores three weights in units of 1/31 and leaves the fourth implicit.
  UnityPy 1.25.4 can return `1 - sum` for the fourth weight with the sum still in integer units. The model and effect readers
  recover `(31 - sum) / 31` before normalization when they see that pattern. Re-export affected scenes to update old files.
  Measured on the bundles of one phone: 96,062 vertices in 436 of 4,655 compressed meshes were wrong. UnityPy's `master` branch has the fix,
  the newest release (1.25.4) does not.
- **Show models** (4,500 to 33,000 triangles) have no battle clips and other bones (`aov/scene/show_rig.py`). Body bones have
  the same names and follow the battle skeleton. Hair, cloth and weapons are numbered differently, so each follows the
  battle bone of its kind that stood nearest at bind time, but only one of the same skeleton: a pet has its own (`Bip002`), and
  its skirt used to follow the hero's, which drew it out into a long strip. An ornament that `Idle` or `Run` would tear from its
  parent stays with the parent. A bone the prefab scales to 0 stays hidden; weapons only the hero screen uses are hidden.
  Effects still hang on the battle skeleton.
- **Arms and legs of a Show model.** Its bones turn with the battle skeleton but keep their own length: ankles that stood where the smaller battle
  body has them were bent. Many are skinned to twist bones the battle skeleton lacks, which hang on the shoulder or the thigh; left there, the hand
  moved and its arm did not. They are worked out: forearm and shin share the turn of hand and foot evenly (one bone: half, two: a third and two thirds;
  measured on the 15 models whose battle model has them too), upper arm and thigh are bent with the limb and rolled in steps. Fingers follow only if
  both skeletons have the same ones. A weapon that hangs on no bone of the body is placed from the nearest hand. The battle model says how large the
  body is and which way its prefab faces.
- **Do they hold together when they move?** A check plays standing, running, hits, skills and death on every hero in every skin
  and measures open joints, skin drawn out into strips, and hands, feet and head beside the battle model. 1,342 bodies, about a minute with 11 to 14
  processes, none at fault; the rule before this one left 25 cm between arm and hand on one model, 13 to 21 cm on others.
  Three moments of seven clips are looked at, not every frame.
- **Not every Show model is fit for a match.** All 105 were drawn running, hitting and casting below their battle model and judged by eye: 58 are torn, float,
  lack their weapon, or come with a throne, rocks or curtains. They are listed in `UNFIT` (`clip_rows.py`) and the battle model is worn instead. No measure
  finds a missing weapon or scenery. `AOV_EVERY_SHOW=1` wears them all the same, to judge them again.
- **Parts that come and go** (`HeroRig.dress`). A prefab holds everything a skin ever shows: a box to hide in, a second weapon,
  the props of a dance. Clips switch them (`m_IsActive`, `m_Enabled`), and so do skills (`SetActorNodeActive...`). What a clip
  does not name stays as the last one left it; before the first clip `Idle` counts. 66 skins have such parts. The limbs of
  Wukong's box are named by no clip that is played in a fight; that they go with the box, whose skeleton they share, is our
  reading and was not compared with the game. A part switched within a clip gets joints of its own under one node, whose
  scale is the switch; checked in Blender at three moments. Show models do not switch parts.
- **Which layers are drawn** (`hero_model.coats`). Colours lie in `_MainTex`, `_BaseMap`, `_Albedo` or `_AlbedoMap` (times `_AlbedoColor`). A material that is added to what is
  behind it (destination blend One), or has none of these pictures, is light: as a surface it was a white or black shell. A part without a material is not drawn, materials
  beyond the number of parts lie over the last one, meshes called `BG_...` are the rocks round the hero screen. Found on the materials of 2233 bundles; before, 15 of the 39
  hero-screen models drawn for the comparison had white or black patches or lacked parts, one nearly the whole body. Transparent cloth (`_AlphaMask`, `_AlphaTex`) is still drawn solid.
- **Their light is ours.** Match textures carry painted light, Show textures do not. The GLB gets normal, roughness, metal and
  occlusion maps (the game's mask is rough, metal, occlusion in R, G, B); `blender/body_light.py` shades them in the
  game's gamma numbers.
- The disk under each hero with `--markers` is ours (blue team 1, red team 2). Rings with ornaments are the game's own buff effects.

## Effects

`effect_export.py` finds the prefab of every effect event, `effect_runtime.py` plays particle systems, animated meshes and
trails (`TrailRenderer`, and the bands particles draw behind themselves: `TrailModule`), `glsl.py` turns the game's fragment shaders into shader nodes.

- **Ropes and lightning** between two actors come from another event, `MoveBeamDuration`, and a `LineRenderer`: Aoi's long arm to the
  wall, the dragon's lightning, linked gear. The game code gives the ends (`beam_ends`): the bone `bindPointName`, or an offset turned
  with the body; the picture repeats `textureScale` x length times. Not read: `bUseShakeBeam`, `bParabola`, `bUseLineChange`.
- A skin's own effect: `prefab_skill_effects/hero_skill_effects/{folder}/{hero}{skin:02}/{name}`, else the plain one. Which
  hero's skin counts is the originator, or the target with `bUseTargetSkinEffect`.
- Colours are blended in gamma space: view transform Raw, textures Non-Color.
- A hero may use another hero's effect. `resourcepackerinfosetall.assetbundle` is the game's own list of every resource and its
  bundle (path hash in the low 32 bits of `HashCode`); `AssetStore.where` asks it when the match's own bundles lack a name.
- The report's `not_in_game_files` names effects that this list does not have for that skin either, so the game shows nothing there.
- **A curve holds before its first key.** Until 25 December 2026 the cubic ran backwards there: 16 of 166 effects in one 18 s clip had wrong sizes or
  turns for their first tenths of a second (seen as a black band across the picture at a ground crack). Clips exported before that keep the
  error in their `.vfx`; export them again. Bodies were not affected.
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
game parameters (RTPC), bus volumes, random spread. Multi-kills follow the game's own code: under 10 s between two kills, under 20 s for the fifth (`aov/replay/multi_kill.py`).

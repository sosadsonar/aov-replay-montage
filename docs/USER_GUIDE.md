# User guide

**English** · [Tiếng Việt](USER_GUIDE.vi.md) · [繁體中文](USER_GUIDE.zh-TW.md)

For anyone who wants to make a montage from a match saved in the game. If you can open a terminal and find your way around Blender,
you know enough.

## Set up once

You need:

- A Linux PC with Python 3.14, Blender 5.3, `ffmpeg`, `openssl`, `adb`, and an Android NDK installed through Android Studio
  (`~/Android/Sdk/ndk`).
- A rooted phone with USB debugging on and the game installed. The scripts only read from it.
- About 5 GB free for each game version. Rendered pictures come on top: 1,093 frames at 1080p took 2.6 GB.

```sh
git clone https://github.com/sosadsonar/aov-replay-montage && cd aov-replay-montage
python3.14 -m venv ~/aov-lab/venv && source ~/aov-lab/venv/bin/activate
pip install -r requirements.txt
git clone https://github.com/h3x4n1um/AoV-Zstd ~/aov-lab/tools/AoV-Zstd
```

Also download `packed_codebooks_aoTuV_603.bin` from [ww2ogg](https://github.com/hcs64/ww2ogg) into `~/aov-lab/tools/ww2ogg/`.

Plug in the phone, unlock it, and run:

```sh
python -m aov.update --sound
```

This copies the game data and your saved replays, then plays the first 60 seconds of the newest match as a test. Allow 5 to 7 minutes.
You are done when you see `ready. Use it with: AOV_LAB=...`.

## Export a moment

The match id is the name of the `.abc` file in `~/aov-lab/input/RecentRecords/`.

1. See what happened:

   ```sh
   python -m aov.scene.export_match 1234567890 --list
   ```

   The first time takes a while: a 16-minute match needed about 18 minutes. The result is kept, so the next command starts at once.

2. Export:

   ```sh
   python -m aov.scene.export_match 1234567890 --at 3:20-3:35 --fetch
   ```

   `--fetch` gets missing models from the phone. Once you have them, drop it and leave the phone unplugged.

3. Open `~/aov-lab/out/montage/1234567890/03m20_clip.blend`. When Blender asks about scripts, choose **Allow Execution**, or the
   effects stay hidden. Press Space to play.

You should see heroes, minions, map and effects, hear the sound, and have a first camera to work from. The `03m20_clip.vfx` folder must
stay next to the `.blend`. If you move one, move both.

## Pick the moments

| You want | Add |
| --- | --- |
| A stretch of time | `--at 3:20-3:35`, as often as you like |
| The seconds around one moment | `--at 500 --before 7 --after 3` |
| Every kill by a hero, or by a team | `--kills Murad`, `--kills team1` |
| Every death | `--deaths`, `--deaths Raz` |
| Multi-kills | `--streaks 2` |
| The whole match, cut every 60 seconds | `--full --part 60` |
| The whole match in one file | `--full --one-file` |

## Pick quality and format

| You want | Add |
| --- | --- |
| The best models (default) | `--lod show` |
| Something lighter | `--lod 1`, `2` or `3`; 3 is the coarsest |
| Another 3D program | `--format glb`, or `--format blend glb` for both |
| A different sound file | `--audio flac`, `wav`, `ogg`, `m4a`, `mp3`, `none` |
| Separate tracks to mix | `--stems`: your hero, the others, voices, announcer |
| To hear the match as one hero | `--focus Murad` |
| Team rings under the heroes | `--markers`; these are ours, the game has none |

If a hero has no model at the level you chose, the nearest one is used and the command prints which. For better ones, download the HD
resources inside the game, then export again with `--fetch --overwrite`.

## Camera, slow motion, video

**In Blender.** Keyframe the camera in the `.blend` and use Render Animation. Best when you direct the shot by hand.
For a blurred background, turn on Depth of Field in the camera settings, pick a hero as the focus object, start with F-Stop 0.25 and set
Render > Sampling to 64. The effects are blurred by their own distance. The viewport shows only a rough preview.

**Through a hero's eyes.** Every hero has a camera in the head, named for example `Murad eyes`. Select it and press Ctrl + Numpad 0 to look
through it. To switch during the video, add timeline markers and use Marker > Bind Camera to Markers. `--eyes` makes the first camera
do this by itself: 2.5 seconds before a kill it sees what the followed hero sees and keeps the enemy in view, then it cuts outside. In a
crowded melee other bodies can block the view, and a dead hero sees nothing. The dusk sky is ours: the game has none.

**With the plan file.** Export with `--format blend glb` and edit `03m20_clip.plan.json`:

- `speed` holds pairs of [match second, speed]. `[204.5, 0.3]` plays at 0.3x from second 204.5.
- `camera` is a list of points with `at` (seconds), `on` (heroes to look at), `yaw`, `pitch`, `distance` and `fov`. Add `"cut": true` to cut
  instead of gliding.
- A point with `"eyes": "Murad"` looks out of that hero's head, at the heroes in `on` or straight ahead without `on`.
- For a blurred background add `"fstop": 0.25` to a camera point (smaller blurs more) and set `"samples": 64`. The point looked at stays
  sharp; `"focus": 12` moves the sharp plane to 12 units from the camera. A picture takes three to four times as long.

Then, from the repository folder:

```sh
C=~/aov-lab/out/montage/1234567890/03m20_clip
blender --background --factory-startup --python blender/render_clip.py -- $C.glb $C.plan.json $C.pictures
python -m aov.scene.match_sound 1234567890 $C.slow.flac --start 200 --seconds 15 --focus N --times $C.pictures/times.json
ffmpeg -framerate 60 -i $C.pictures/%05d.png -i $C.slow.flac -c:v libx264 -crf 17 -pix_fmt yuv420p -c:a aac -b:a 256k $C.mp4
```

`--start` is where the clip begins, `--focus N` is the hero's number (see `clips.json`), and `-framerate` must equal `fps` in the plan. The sound
stretches with the slow motion. Check a few frames first with `--only 0,200,400`. To go faster, run two terminals with `--part 0/2` and
`--part 1/2`; 1,093 frames at 1080p took about 20 minutes that way.

## After a game update

```sh
python -m aov.update --sound
```

A new game version gets its own folder, such as `~/aov-lab-1.65.1.2`. The old one stays, because old matches need the old data. Pick the new
one by putting it in front: `AOV_LAB=~/aov-lab-1.65.1.2 python -m aov.scene.export_match ...`

This was tested by rebuilding version 1.64.1.14 from an empty folder. No newer version has come out to try it on.

## When something goes wrong

| You see | Likely cause | Do this |
| --- | --- | --- |
| `root command failed` or `phone did not answer` | cable, USB permission or root | run `adb devices` and accept the prompt on the phone |
| `is not in the local mirror or the game directory` | a missing model | add `--fetch` |
| No effects in Blender | scripts not allowed, or no `.vfx` folder | reopen and choose Allow Execution; keep `.vfx` beside the file |
| Choppy preview | effects are rebuilt each frame, about 0.16 s | normal; renders lose no frames |
| A hero looks rough | the phone only has LOD3 of that skin | download the HD resources, export again with `--fetch --overwrite` |
| `the battle did not start` | a match from another version, or missing data | run `aov.update`, check `AOV_LAB` |
| `stopped in stage build` after an update | the game changed something the code needs | the line above says what; see [Contributing](../CONTRIBUTING.md#when-aovupdate-stops) |

## Quick questions

**How big is a whole match?** A 16-minute match at LOD3 and 30 fps: 412 MB of GLB, 72 MB of effects, 81 MB of sound, exported in 16 minutes.

**Will exporting again overwrite my plan?** No. An existing `.plan.json` is kept. So `--eyes` and `--slow` only change a clip after you delete its plan file.

**Can I leave out effects or minions?** Yes: `--no-effects`, `--no-units`.

## Final check

Run `python -m aov.scene.export_match <match> --at 1:00-1:05`, open the `.blend` and press Space. Moving heroes, visible effects and sound
mean everything is installed correctly.

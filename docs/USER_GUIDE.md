# User guide

**English** · [Tiếng Việt](USER_GUIDE.vi.md) · [繁體中文](USER_GUIDE.zh-TW.md)

For anyone who wants to make a montage from a match saved in the game. If you can open a terminal and find your way around Blender,
you know enough.

## Set up once

### The app, ready to run

Packages lie under [Releases](https://github.com/sosadsonar/aov-replay-montage/releases). They bring Python and FFmpeg. A release without a macOS file: GitHub had no Mac
free to build it, so it follows later or you run [the source](#from-the-source).

| System | File | First start |
| --- | --- | --- |
| Linux (glibc 2.34 or newer) | `.AppImage` | make it executable, open it. Needs `libva2 libva-drm2 libva-x11-2 libxcb-cursor0`, which most desktops have |
| Windows 10, 11 | `.exe` | the installer has no signature: **More info**, then **Run anyway** |
| macOS 15, Apple chip, on trial | `.dmg` | drag it to Applications, open it once, then allow it in System Settings > Privacy & Security |

Open **Settings > App**: *adb* and the *tables* are downloaded there with one click, Blender and Unreal Engine have installers of their own. Then connect the
phone with USB debugging on and press **Copy the game files from the phone** on the first screen. It need not be rooted, but the PC needs the internet. On Windows and macOS only the start of the app was tried, not a whole film.

The commands of this guide work there too: `./AoV-Montage-….AppImage aov.update --matches`, on Windows `aov.cmd aov.update --matches` in
`%LOCALAPPDATA%\Programs\AoV Montage`.

### From the source

You need:

- A PC with Python 3.14, Blender 5.3, `ffmpeg`, `adb` and a C++ compiler (`g++` or `clang++`; on macOS `xcode-select --install`). Whole films were only made on Linux.
- An Android phone with USB debugging on and the game installed. No root. The scripts only read from it.
- About 5 GB free for each game version. Rendered pictures come on top: 1,093 frames at 1080p took 2.6 GB.

```sh
git clone https://github.com/sosadsonar/aov-replay-montage && cd aov-replay-montage
python3.14 -m venv ~/aov-lab/venv && source ~/aov-lab/venv/bin/activate
pip install -r requirements.txt
python -m aov.core.tools --get tables
```

The last line downloads `zstd_dict.bin` from [AoV-Zstd](https://github.com/h3x4n1um/AoV-Zstd) and `packed_codebooks_aoTuV_603.bin` from
[ww2ogg](https://github.com/hcs64/ww2ogg) into `~/aov-lab/tools/`. `python -m aov.core.tools` alone lists what is still missing.

Plug in the phone, unlock it, and run:

```sh
python -m aov.update --sound
```

This copies the game data and your saved replays, then plays the first 60 seconds of the newest match as a test. Allow 5 to 7 minutes.
You are done when you see `ready. Use it with: AOV_LAB=...`.

Everything is kept in `~/aov-lab`, outside of the repository, and is not copied twice. With `--all` instead of `--sound` you also get every model
(about 7 GB together); after that a scene no longer needs the phone.

New matches only: `python -m aov.update --matches`. It takes seconds.

Where the files come from: models and sounds are read from the game's folder on the phone, its code and tables are unpacked from the installed app, and the few
files a hot patch of the game has changed since are downloaded from the game's own server (about 10 MB). Tried with one phone; another maker may close more to adb.

To build a package of your own, on macOS too: [CONTRIBUTING](../CONTRIBUTING.md#packages-to-download).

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

**In Blender.** Keyframe the camera in the `.blend`, save, then press N in the 3D view and use AoV > Render video (or Ctrl + F12). Best when you direct
the shot by hand. The video appears beside the project as `<name>.video.mp4`, with sound, and Blender stays usable meanwhile. Do not use
Render > Render Animation: the effects stand still there.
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

## A film from a script

For several moments joined into one film with a beginning, a low point and an end. Every scene needs a reason to be there; the script keeps that
reason next to the camera.

1. Export the moments you need with `--format glb`.
2. Get a 42-second script with 15 scenes: `python -m aov.scene.film_script --new story.json`.
3. In `story.json`, put the heroes' names into `cast`, the clips' folder into `folder`, then `clip`, `span` (match seconds) and `hits` into each scene.
4. Read it as a table: `python -m aov.scene.film_script story.json`. Lines with `!` need your attention.
5. Look at a draft: `python -m aov.scene.film story.json draft`. `story.draft/` gets one overview picture per scene.
6. Check rhythm and cameras: `python -m aov.scene.film_check story.json`. Lines with `!!` miss a rule and say by how much; whether to follow it is up to you.
7. Make it: `render` in place of `draft`, then `finish film.mp4`. A stopped render goes on where it was.
8. To edit it further, run `cut film.mov` as well: a much larger file with better quality (ProRes). Share the `.mp4`.

`use` picks a ready-made camera. Angles are measured from the line between the two heroes, so they work in any match:

| Name | Use it to |
| --- | --- |
| `hero_low` | introduce a hero: low camera, soft background |
| `danger_behind` | move the focus from the hero to an enemy behind them |
| `hunter_eyes`, `prey_eyes` | see in first person: the pursuer (narrowing view), the hunted (widening, tilting view) |
| `game_view` | show who stands where |
| `last_breath` | almost stop time while the colour fades |
| `strike`, `over_shoulder` | show a kill from the side, or from behind the hero |
| `closing_eyes` | look out of the victim's eyes as they close |
| `rise_away` | leave the match upwards |
| `top_down`, `top_dive`, `top_rise` | look straight down on the fight, fall into it, or rise away from it |
| `stage` | put the hero alone into a painting |

`set` changes single values: `"set": {"fov": [80, 50], "yaw": 20}` (a list has one value per camera point). `beats` is the length in beats, and
`hit_beat` moves the start so that the hit falls on that beat. Scenes with `painting` need a picture and a depth map of your own (white is near, black is
far); without those scenes the film still works. The music is generated; set `"score": false` to add your own.

### More realistic pictures with Unreal Engine 5

The same script can be rendered by Unreal Engine 5: light bounces, haze catches the sun, and the river mirrors what stands beside it. You need
Unreal Engine 5 (tried with 5.9 on Linux) and Blender. Add two lines to `story.json`:

```json
{
  "engine": "unreal",
  "unreal": "/path/to/Linux_Unreal_Engine_5"
}
```

Then use `draft`, `render` and `finish` as before. You do not have to open Unreal. The first run takes much longer than the next ones, because every
picture and material is brought into a project once, in `story.unreal/`. You can open that project in the editor to look around.

The light of a scene is `"unreal": {...}` inside it: `sun_side` (0 behind the camera, 180 in front of it), `sun_height`, `fog`, `wet`, `exposure`. All
names are in `LOOK` in `unreal/film_in_unreal.py`. `"spark"` lets a small light travel through a scene, and `"bodies": false` shows the map without anybody.

### Raw pictures for your own edit

`film raw` renders every scene at constant speed, without blur, shake, zoom, bars or fog, with half a second more at both ends. Put the ProRes files into
Premiere or After Effects, or let the script go on:

```sh
python -m aov.scene.film story.json raw raw               # raw/<scene>.mov, .wav, raw.json
python -m aov.scene.film_post dress raw/raw.json          # health bars, fog, color
python -m aov.scene.film_post plan raw/dressed.json       # keyframes for cuts and hits, in raw/edit.json
python -m aov.scene.film_post cut raw/edit.json film.mp4  # the film with the game's sound
```

`plan` and `cut` use the keyframe tool of [skill-builder](https://github.com/sosadsonar/skill-builder). Clone it to `~/skill-builder` or name its folder in
`AOV_SKILL`. Change a mark in `edit.json` and run `cut` again; Unreal is not needed for that. These options go into `story.json`:

```json
{
  "bars": {"when": [[801.2, 806.3]], "who": "all"},
  "fog": true,
  "sight": "ours",
  "music": {"file": "song.flac", "from": 12, "game": 0.6}
}
```

- `bars` draws health bars as in the game. Times are match seconds; `who` is `all`, `ours`, `theirs` or a list of names. `true` means everybody, all the time.
  `python -m aov.scene.health_bars story.json bars` writes the bars alone, transparent, to lay over your own edit.
- `fog` covers what is far from your side. Through a hero's eyes (`"eyes"` in the camera) only figures are left in the distance.
- `sight` set to `ours` leaves out enemies your side could not see at that moment. It needs a match replayed with this version.
- `music` is your own song, here from its second 12. Name places in it with `"marks": [{"at": 12.4, "kind": "drop"}]` (seconds of the film; nothing listens
  for beats). `{"match": 806.7, "use": "speed_ramp"}` asks for one technique at the hit of that match second.
- `"strikes": true` in a scene also marks strong blows, not only kills.

All of this also works with the mouse: `python -m aov.studio` (needs PySide6, see `requirements.txt`) opens a window that leads from the match to the finished
film. Pick fights, set the cameras in 3D, render, cut to your song, then press **Export** on the timeline. The timeline works before anything is rendered, with quick light pictures. Tap `M`
to the music to set beats, then click a hit or a cut to choose its effect. Every change is saved by itself to a
project file, `<name>.aovm`. To go on later, press **Project** on the first screen, or run `python -m aov.studio my-film.aovm`; a `story.json` opens too.
Keep the folders beside the file: they hold the rendered pictures. Music and videos stay where they are, so do not move them.

On the map in **Fight**, the larger and brighter a circle, the fiercer the fight. In a match with many fights the small ones are dots; hold the mouse over one to see its number. Tick the fights you want, one or many, then press **Place the cameras**. The app says how long building the 3D scenes takes; you can
look at the shots meanwhile, and the scene you are looking at is built first. A whole match is a lot: 45 fights make a film of nine minutes that renders for more than a day.

In **Shots**, the upper lane is the whole fight: every skill has its own row, from the bottom up spells (+), basic attacks (0), skills 1 and 2 and the ultimate (3), and kills are red. The larger a dot,
the more health it took. The main hero has the accent colour, your side is bright, the other grey. The button with three lines explains this, and shows or hides attacks, spells and the other heroes. Click the lane to look at any moment, or drag
along the strip of shots. The arrow keys step one picture, with Shift ten, and Space plays from there to the end of the film. `L`, or the button with two arrows, repeats only this shot.
Drag the two grips of a shot to make it longer or shorter.

A new film already has shots that work. The app reads who used a skill, who was hit and who fell, cuts just before the blows, leaves out the time in which nothing happens, and looks for
places where grass, rocks, monsters and other heroes do not hide yours. **Choose shots** asks how fast the film should be cut (quick, medium, calm) or offers **Try another choice**; Ctrl+Z brings back
what you had. In a script: `--pace quick --variant 2` with `film_shots`.

You can also choose every shot yourself:

- **Any part of the fight**: drag over it on the upper lane (or press `B` where it begins and `N` where it ends), then **Film these … seconds** or `Enter`. The app finds a first camera, and the shot
  goes where it belongs in time. `Esc` lets go of the mark.
- **Whom to film**: click a face above the angles. The angle and the move stay.
- **Which angle**: click a card, or press **Compare 9** (`G`) to see all nine large and moving at the same moment, and click one.
- **By hand**: drag on the picture to go round the hero, turn the wheel to come nearer. In first person you turn the head instead. The sliders are under **Fine tuning**.

If something is in the way, or two shots in a row look alike, a line above the strip says so and has a button that fixes it. The small map in the corner shows the heroes and the camera from
above; click it to draw the camera's path yourself. Above the strip you can split a shot at the needle, join two or delete one. Ctrl+Z takes back any of it.

Under **Movement** there are 29 ready-made moves, each shown with a picture of your own shot. Hold the mouse over a move and the big picture plays it once on your own
shot; a click applies it. Those that suit this angle come first. A dim card cannot be used now; hold the mouse over it to see why. Then set how much, and **Reverse direction** where a move has two.

Each move has a small drawing of **where the camera stands**: the amber wedge is the camera and what it sees, the dashed line is its way, the white dot is the hero. While you
hold the mouse over a move, the drawing is shown large in the corner of the picture, from above and from the side, with the focal length (mm), distance and height. The line
**Camera** below the moves gives the same numbers for the shot as it is.

- **Stop time**: put the needle on the blow and press this button above the strip. Everything stands still while the camera goes round, then the match goes on. The app adds a shot
  for that moment, which you can make longer or shorter; delete it, or press **Join with the next** on the shot before it, to take it away.
- **Match the last shot**: the hero begins as large and in the same place as the hero at the end of the shot before, so the cut looks seamless. If you change the shot before,
  this one follows.
- **Rack focus**: sharp on the hero, then on somebody nearer or farther away. It needs somebody like that in the picture.

In **Render**, the line above the list applies to the shots you have ticked, or to the whole film while none is ticked. To have only some shots at 120 fps, tick them and choose 120;
hold `Ctrl` and click to add a shot, `Shift` to take a whole range. The **Render** button beside it renders only the ticked shots too.

**Frames per second** can be Automatic, 30, 60 or 120. **Automatic** renders kills at 120 fps so that they stay smooth in slow motion, and
the other shots at the frame rate of the film. Twice the frames take twice as long. The command is `python -m aov.scene.film story.json fps 60`; add the name of a shot to change only that one.

Rendering needs a lot of memory, so close other programs when the app says that little is free. If memory runs out, only the render stops and the app stays open. Press Render again to go on;
finished shots are kept.

To work on a shot yourself, open it in Unreal or Blender under **Advanced editing**.

In the **Timeline**, click a cut or a hit to choose its effect. The cards show the effects on your own film: light pictures before the render, the rendered ones after it.
Hold the mouse over a card and the big picture plays it at that spot; a click applies it. Nothing is locked, so every effect can be tried on every angle. The curves under **Easing**
work the same way, including the 30 of [easings.net](https://easings.net). Back, Elastic and Bounce make the film run backwards for a moment in effects that change time.

- **Dissolve, morph, fade, wipe, smash cut, freeze and rewind** are never picked by the app itself. A morph looks good only between two similar pictures, for example after
  **Match the last shot**.
- **Smash cut**: the sound dies away before the cut, then the new shot comes in with a blow. It works best from a calm shot into a fight.
- **Jump cut**: put the needle where time should jump and press `Shift+J`. The camera stays and 0.4 s are left out. Click that cut to leave out more or less.
- **Playback speed** goes from 0.25× to 4×. **Full, Half, Quarter** is the size of the preview: smaller is lighter on memory. The exported film is always full size.

Click a cut there and pull **Sound**: to the left the next shot is heard before it is seen (J-cut), to the right the last shot is still heard over the new picture (L-cut).
The command is `python -m aov.scene.film_edit raw/raw.json mark cut:<shot> sound=-0.4`.

**Settings** (the button at the upper right) have three tabs: **Appearance**, **Keyboard shortcuts** and **App** (language, playing on hover, the folder of your data).

**Appearance** has 1,285 palettes, most of them from [Gogh](https://gogh.website/). Hold the mouse
over one and the whole window wears it; a click keeps it. Another accent colour goes with any palette. To change single colours, write `~/aov-lab/out/studio/colours.json`, for example
`{"rules": {"accent": "blue", "back": "#101418"}}`; `python -m aov.studio.colours` lists the names.

Under **Keyboard shortcuts**, click a key and press the new one; if that key did something else, the two change places. The defaults follow After Effects:
`Page Up` and `Page Down` step one frame, `J` and `K` go to the marker before and after, `Ctrl+Shift+D` cuts at the needle, `=` and `-` zoom the timeline, `Ctrl+M` opens the export.
Hold the mouse over a button to see its key.

**Velocity**, slow motion that leaps on the beat, is in the **Timeline**: click a shot, set its speed to Velocity, then pull the sliders for the slow part, the leap, zoom,
shake and blur. Tap the beats with `M` first and the leaps follow them. It suits shots from above. In a script: `python -m aov.scene.film_edit raw/raw.json velocity all`.

Plug in the phone whenever you like, also while the app is open: it says how many replays are new, and **Copy to this computer** gets them.
The pictures of heroes come from the game on your phone and are copied along. The game only keeps those it has shown: to get the large picture of a skin, open that skin in the game once, then copy again. Until then you see the hero's first look.
To see what is missing, run `python -m aov.tables.pictures --missing`: it names every skin without an icon, a rank badge or a large picture. With `--server` missing icons and badges are downloaded from the game's own server. Large pictures still come from the phone, or from the skin art on your PC.
After a match played with the cable in, press **Check again**. If the app asks for USB debugging, accept the prompt on the phone.

To choose what a hero says at a kill, run `python -m aov.scene.voice_page story.json`. A page opens on your PC, you listen and pick. For a phone,
`python -m aov.scene.film_upright story.json` writes `story-9x16.json`, the same scenes with cameras for an upright picture. Render that file like any other.

### Let the script propose the shots

Kills that belong together are listed as one numbered fight, with the number of heroes on each side (1v1, 4v3). Fights in which nobody fell come last. Pick a number and get a script to start from:

```sh
python -m aov.scene.export_match <match> --list                     # kills, then fights with their numbers
python -m aov.scene.export_match <match> --fights 4 --format glb    # the 3D scene of fight 4
python -m aov.scene.film_shots <match> 4 -o story.json              # shots that suit this fight
python -m aov.scene.film story.json status                          # what is rendered, and what was changed since
```

### Change the order, the length and the sound

These commands work on the raw pictures, so nothing is rendered in Unreal again. They write into `story.json`. Afterwards run `plan` and `cut` as above.

```sh
python -m aov.scene.film_edit raw/raw.json show                     # pieces, marks, distance to the beat
python -m aov.scene.film_edit raw/raw.json split 3-duel 1.2         # cut in two after 1.2 s
python -m aov.scene.film_edit raw/raw.json jump 3-duel 1.2 0.4      # jump cut: leave out 0.4 s after 1.2 s
python -m aov.scene.film_edit raw/raw.json trim 3-duel 0.2 1.5      # from second 0.2, 1.5 s long
python -m aov.scene.film_edit raw/raw.json move 5-kill 1            # to the first place
python -m aov.scene.film_edit raw/raw.json music song.mp3 12        # your song from its second 12
python -m aov.scene.film_edit raw/raw.json beats 12.4 12.9 13.4     # beats, in seconds of the song
python -m aov.scene.film_edit raw/raw.json fit all                  # slide pictures until hits lie on beats
python -m aov.scene.film_edit raw/raw.json mark cut:4-chase use=slide ease=overshoot
python -m aov.scene.film_edit raw/raw.json sfx boom 6.4             # a sound at a second of the film
python -m aov.scene.film_edit raw/raw.json mix game=0.6 mute=sfx    # loudness of the layers
```

`python -m aov.scene.film_edit` without anything else prints all commands.

### A film from videos

Screen recordings work too, without a replay. Health bars, fog and 3D cameras are not available then.

```sh
python -m aov.scene.film_edit video my-film a.mp4 b.mp4@12-20       # b.mp4 only from second 12 to 20
python -m aov.scene.film_post all my-film/raw/raw.json film.mp4 --size 1280x720
```

## After a game update

```sh
python -m aov.update --sound
```

Use `--all` if you used it before. The new files go over the old ones. A match only plays on the version that recorded it, so export at least one moment
from every match you care about **before** you update: that keeps its record. The command tells you how many matches were never played.

To keep the old version as well, add `--keep-old`. The new one then gets its own folder, and you pick it by putting it in front:
`AOV_LAB=~/aov-lab-1.65.1.2 python -m aov.scene.export_match ...`

This was tested by rebuilding version 1.64.1.14 from an empty folder. No newer version has come out to try it on.

## When something goes wrong

| You see | Likely cause | Do this |
| --- | --- | --- |
| `no phone` or `phone did not answer` | cable or USB permission | run `adb devices` and accept the prompt on the phone |
| `several phones, set ANDROID_SERIAL to one of: ...` | more than one phone or emulator has the game | in the app, pick one on the **Match** screen; for a command, set `ANDROID_SERIAL` to one of the names it lists |
| On Windows the app finds no phone, and `adb devices` hangs | TCP was switched to BBR2, connections to localhost hang | switch back to CUBIC, or as administrator run `netsh int ipv4 set global loopbacklargemtu=disable` and the same with `ipv6` (reported by others, not tried by us) |
| `Permission denied (and with root: ...)` | this phone closes the game's folder to adb | nothing to do without root on such a phone; please report the model |
| `is not in the local mirror or the game directory` | a missing model | add `--fetch` |
| No effects in Blender | scripts not allowed, or no `.vfx` folder | reopen and choose Allow Execution; keep `.vfx` beside the file |
| Blender closes while rendering, or effects trail behind a moving camera | a project exported before 24 December 2026 | export again with `--overwrite`, then AoV > Render video |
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

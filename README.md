<div align="center">

# aov-replay-montage

**Turn a saved Arena of Valor match into a 3D scene you can film yourself.**

<img src="docs/images/demo.gif" width="640" alt="One hero dives and kills another, slowed to 0.3x">

![Python 3.14](https://img.shields.io/badge/Python-3.14-3776AB) ![Blender 5.3](https://img.shields.io/badge/Blender-5.3-E87D0D) ![Linux](https://img.shields.io/badge/OS-Linux-333333) ![AoV VN 1.64.1](https://img.shields.io/badge/AoV%20VN-1.64.1-7B2D8B)

<b>English</b> · <a href="README.vi.md">Tiếng Việt</a> · <a href="README.zh-TW.md">繁體中文</a>

</div>

The clip above comes from a real match. Nobody recorded the screen: the game's own battle code replays the match file, and
the result opens in Blender with heroes, skins, effects and sound. Put the camera where you like. Slow time down when it matters.

## What you get

| <img src="docs/images/edge.jpg" width="300" alt=""> | <img src="docs/images/fight.jpg" width="300" alt=""> | <img src="docs/images/close.jpg" width="300" alt=""> |
| :---: | :---: | :---: |
| Get close to a fight | Keep the effects | Film from the grass |

```
$ python -m aov.scene.export_match 1234567890 --at 3:20-3:35

03m20_clip.blend    opens in Blender: heroes, map, effects, sound, a first camera
03m20_clip.flac     the sound of that stretch
```

## One kill, four cameras

The same three seconds each time. Only the camera is different.

| <img src="docs/images/view_game.gif" width="400" alt=""> | <img src="docs/images/view_eyes.gif" width="400" alt=""> |
| :---: | :---: |
| From above, as in the game | Through the attacker's eyes |
| <img src="docs/images/view_victim.gif" width="400" alt=""> | <img src="docs/images/view_low.gif" width="400" alt=""> |
| Through the victim's eyes | Close to the ground, background blurred |

[How to set up these views](docs/USER_GUIDE.md#camera-slow-motion-video)

## Try it

There is an app with a window, and the same work as commands. Both need a PC and an Android phone with the Vietnamese build of the game; it need not be rooted.
Packages of the app for Linux, Windows and macOS: [how to install them](docs/USER_GUIDE.md#the-app-ready-to-run). The commands, on Linux:
[Set it up once](docs/USER_GUIDE.md#set-up-once), then:

```sh
# copy game data and replays from the phone
python -m aov.update --sound

# who killed whom, and when
python -m aov.scene.export_match <match> --list

# export that stretch
python -m aov.scene.export_match <match> --at 3:20-3:35 --fetch
```

The first export of a match replays all of it, which takes a little longer than the match did. After that a 15-second clip takes
about a minute.

## Popular uses

| You want | Add this |
| --- | --- |
| Every kill of one hero | `--kills Murad --before 7 --after 3` |
| The seconds before a kill through the hero's own eyes | `--kills Murad --eyes` |
| Multi-kills for a highlight reel | `--streaks 2` |
| A whole match for other 3D software | `--full --one-file --format glb --lod 3` |
| Separate sound tracks to mix yourself | `--stems` |

## How it works

```mermaid
flowchart LR
    A["Replay file from your phone"]
    B["Game's own battle code, on your PC"]
    C["Positions, HP, skills, kills"]
    D["Blender scene + effects + sound"]
    E["Your video"]
    A --> B --> C --> D --> E
```

## Before you start

- Only tried with the Vietnamese build (`com.garena.game.kgvn` 1.64.1), the normal 5v5 map, on Linux. Other regions need [a few changes](CONTRIBUTING.md#other-regions) that nobody has tested.
- Clips are safe to share: they hold no player names, no match number and no folder names of your PC. Your folders in `out/montage` do carry the match number.
- GLB files cannot hold the effects. Use `.blend` when you want them.
- Single sparks land elsewhere than in the game: they are random there too.
- Heroes look as good as what your phone has downloaded. Without the HD pack some skins are low-detail.
- A match only plays on the game version that recorded it. After a game update, run `aov.update` again.

## Read on

| Page | What is in it |
| --- | --- |
| [User guide](docs/USER_GUIDE.md) | set-up, picking moments, camera, rendering, fixing problems |
| [Contributing](CONTRIBUTING.md) | architecture, data formats, supporting a new game version |
| [NATIVE_VM](docs/NATIVE_VM.md), [MONTAGE_EXPORT](docs/MONTAGE_EXPORT.md) | technical details and measurements |

## Credits

- [h3x4n1um/AoV-Zstd](https://github.com/h3x4n1um/AoV-Zstd) (GPL-3.0): the Zstandard dictionary `zstd_dict.bin` that unpacks the game's resources. It is not included here; you download it from there.
- [hcs64/ww2ogg](https://github.com/hcs64/ww2ogg): the codebooks `packed_codebooks_aoTuV_603.bin` for Wwise audio.
- [Gogh](https://github.com/Gogh-Co/Gogh) (MIT, Apache 2.0): the colour palettes of the app.
- [powzix/ooz](https://github.com/powzix/ooz) (GPL-3.0-or-later): the decoder for the archives inside the game's app. Its source, with our changes named, is in `aov/native/ooz`.
- [Unicorn](https://github.com/unicorn-engine/unicorn) (GPL-2.0), UnityPy, Blender and FFmpeg.

## Licence

aov-replay-montage is free software under the [GNU General Public License](LICENSE), version 3 or later: use it, change it, pass it on, with its source and under the same licence. What changed in each version: [CHANGELOG](CHANGELOG.md).

The game, its models and its sounds belong to the publishers of Arena of Valor. This repository contains no game files apart from the preview pictures. It is a non-commercial fan project with no ties to Garena or Tencent, for watching and filming matches you have already played. It does not change the game and must not be used in live matches.

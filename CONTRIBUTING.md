# Contributing

**English** · [Tiếng Việt](docs/CONTRIBUTING.vi.md) · [繁體中文](docs/CONTRIBUTING.zh-TW.md)

Bug reports, fixes and tests on other phones or regions are welcome, in English, Vietnamese or Chinese. This page is also the handover
note for the code. If the translations disagree, this version is the right one.

## Send a change

1. Branch from `main`. One topic per pull request.
2. Run the unit tests. If you touched `aov/native` or `aov/update.py`, also run the 60-second match below; it must report
   `0 exceptions` and `0 files asked for and absent`.
3. Say in the pull request what you measured and on which game version. "Not tested" is a fine answer.
4. Changed an option or a file format? Update the three user guides too.

**Never commit** game files, keys, `.abc`/`.abch` files or names from them. Replays contain other players' names and account ids.

For a bug, include the command, the last lines it printed, the game version and the match time where it goes wrong.

Good places to start: a native speaker's review of the Traditional Chinese pages (translated entirely by AI),
[another region](#other-regions), a match
checked against video.

## Run it locally

Install as in the [user guide](docs/USER_GUIDE.md#set-up-once). Both variables are optional:

| Variable | Default | Meaning |
| --- | --- | --- |
| `AOV_LAB` | `~/aov-lab` | one lab for each game version |
| `AOV_BLENDER` | `blender` on the PATH | for example `/snap/bin/blender` |

```sh
python -m unittest discover -s tests             # no game files needed, under a second
python -m aov.native.vm                          # 1000 / 1000 times: the emulator works
python -m aov.native.build                       # the addresses and offsets it found
python -m aov.update --no-phone --play 60        # plays 60 s of a match
```

## Packages to download

`tools/package.py` packs the app with a whole Python, FFmpeg and the keyframe scripts, for the system it runs on; `tools/smoke.py` then tries that copy: libraries, video, the
window and its commands. GitHub runs them (`.github/workflows/build.yml`):

| When | What runs |
| --- | --- |
| a push or pull request that touches more than the docs | the tests, on Linux |
| a tag such as `v0.1.0` | Linux, Windows and macOS, then a release with the files and the notes of [CHANGELOG](CHANGELOG.md) |
| Actions > build > Run workflow | the systems you tick; the files are deleted after 3 days |

GitHub lends few Macs and sometimes none. The release does not wait: it comes out with Linux and Windows, and **Re-run failed jobs** on the same run adds the `.dmg` later.

To build one yourself, on the system it is for, you need `git`, [uv](https://docs.astral.sh/uv/), a C++ compiler (macOS: `xcode-select --install`; Windows: MinGW, and Inno Setup) and the internet:

```sh
git clone https://github.com/sosadsonar/aov-replay-montage && cd aov-replay-montage
git clone https://github.com/sosadsonar/skill-builder ../skill-builder       # the keyframe scripts
uv run --no-project --python 3.14 python tools/package.py --skill ../skill-builder
```

The file lands in `dist/`. A new version: raise `__version__` in `aov/__init__.py`, write its part of the CHANGELOG, then set the tag.

Files of the game never go into a package. After a game update players copy them again from their own phone; a new package is only needed when the code has to change.

## How it fits together

```mermaid
flowchart TD
    phone["phone"] -->|aov.update| input["lab/input"]
    input --> tables["lab/out/decoded-*.zip<br>il2cpp-names.tsv"]
    input --> replay["match.abc"]
    tables --> battle["aov.native.battle<br>libil2cpp.so in Unicorn"]
    replay --> battle
    battle --> record["native-battle/match.pkl.gz"]
    record -->|aov.native.track| export["aov.scene.export_match"]
    export --> glb["build_montage<br>.glb + .vfx"]
    export --> sound["match_sound<br>.flac"]
    glb --> blend["blender/make_blend.py<br>.blend"]
    sound --> blend
```

| Folder | Job |
| --- | --- |
| `aov/core` | reading the phone, unpacking, finding game files |
| `aov/native` | emulator, battle, record. What depends on the game build is in `build.py` |
| `aov/tables` | configuration tables, hero names, map |
| `aov/scene` | GLB, effects, sound, the export command |
| `aov/studio` | the desktop app; its texts are in `locales/`, see [I18N](docs/I18N.md) |
| `blender/` | runs inside Blender and cannot import `aov` |

More detail: [NATIVE_VM](docs/NATIVE_VM.md) (running the game's code), [MONTAGE_EXPORT](docs/MONTAGE_EXPORT.md) (picture and sound).

## What comes from the phone

| What | Where on the phone | In `lab/input` |
| --- | --- | --- |
| `libil2cpp.so`, `global-metadata.dat` | in the installed app: `lib/arm64-v8a/libResources.so` | `native/` |
| tables, skills, AI, map design (61 MB) | `<files>/Resources/<version>/` and `<files>/Extra/2022.V3/` | `battle-data/` |
| models, effects (200 MB of Resources at once; 4.5 GB of Extra, one by one when needed) | `assetbundle/` in both of those | `bundles/` |
| sound (1.66 GB, `--sound`) | `Resources/<version>/Sound`, `Extra/2022.V3/Sound_DLC` | `sound/phone/` |
| saved matches | `<files>/RecentRecords/` | `RecentRecords/` |

`<files>` is `/sdcard/Android/data/com.garena.game.kgvn/files`. `lab/input` keeps the game's folder layout. `aov/paths.py` reads `<version>` from
the copied folders, so do not write `1.64.1` into new code.

**No root is needed.** adb may read `Extra` and the matches, but not the folders in `Resources`. `core/installed.py` takes those out of the installed app: `adb pull` of its parts,
in them 7z archives packed with Oodle (`assets/game_resources.png` is one), unpacked by `aov/native/ooz`. What a hot patch changed since is in an `.ifs` on the game's server, an MPQ archive that
begins with `nifs`. Its index, with an MD5 for each file, lies readable on the phone, so only the changed files are fetched, by HTTP range. Measured on 1.64.1.15 from an empty folder:
3,207 files, 143 of them from the server, every one with the MD5 of the index.

**No RAM dump is needed.** `libil2cpp.so` is packed, but `vm.unpack()` runs its own start code (`DT_INIT`) in Unicorn and saves the result. The
metadata has a scrambled header; `il2cpp_meta.restore()` calls the library's own function to undo it.

### Two kinds of packed file

| First 4 bytes | What it is | Unpacked in |
| --- | --- | --- |
| `22 4A 00 EF` | Zstandard with the dictionary from AoV-Zstd | `core/resource_batch.py` |
| `22 4A 67 00` | AES-CBC: magic, u32 real size, padded body | `native/small_files.py` |

The AES key comes from `CommonLibs.FileModule.ResDReader.GetMixedKey(string)`. Its input is the **file name without folder and extension**, not the
whole path. The IV is the array in the first static field of `ResDReader`. We call the game's function in the emulator, so no key is written
in this repository. In 1.64.1.15 all 2,631 files decode.

## A new game version

`python -m aov.update` copies the files, unpacks the library, restores the metadata, names 255,375 methods, decodes the tables, lists heroes and
skins, compares the map, looks up every method and field, and plays 60 seconds of a match recorded on that version. It stops at the first
step that fails.

The battle code has no typed-in addresses or offsets left:

- Methods are found by name in `il2cpp-names.tsv`, overloads by parameter types.
- Offsets come from the running library's `il2cpp_*` API. To read another field, add a line to `build.FIELDS` and use `g.at.<name>`.
- Functions without a name are found by the shape of the code (`build.Places`).

Rebuilding 1.64.1.14 from an empty folder gave the same offsets as the old hand-typed ones and an identical record for the first 120
seconds of a match.

```sh
python -m aov.native.build --dump <dump.cs of another version>
```

All 29 methods, 54 fields and 2 overloads we need exist in 1.62.1. The two versions share 33,064 types; 1.64.1 adds 968 and drops 367. **We
have not run 1.62.1**: only its `dump.cs` is available, without library or data. Matching names are a good sign, not proof.

### When aov.update stops

| Message | Meaning | Look at |
| --- | --- | --- |
| `the metadata starts with ..., not with` | the metadata is protected in a new way | `il2cpp_meta.py` |
| `no function undoes the metadata header` | the unscrambler looks different | `build.Places.unscramble` |
| `the function that lists the il2cpp_* API` | the API table looks different | `build.Places.api` |
| `this build has no ...` | a class, field or method was renamed | find the new name in `il2cpp-names.tsv`, edit `FIELDS` or `METHODS` |
| `files do not decode` | new dictionary or packing | see whether AoV-Zstd has an update |
| `the battle did not start` | a missing file, or a new start sequence | `Battle.load`, "Starting a match" in NATIVE_VM.md |
| `map: DIFFERS` | towers or spawn points moved | `out/map-landmarks.json` in the lab: delete it to accept the new places |

To go back after updating within one lab, the previous tables are in `out/decoded-resources.previous.zip`. Labs of other versions are not
touched.

## Other regions

Only the Vietnamese build has been tried. These places name it:

| What | Where |
| --- | --- |
| package name | `PACKAGE` in `aov/update.py` |
| data folder on the phone | `GAME_FILES` in `aov/paths.py` |
| language of hero and skin names | `LANGUAGE` in `aov/tables/hero_names.py` |
| language of the voices | `LANGUAGE` in `aov/scene/match_sound.py` |

Change them, use an empty `AOV_LAB`, and run `python -m aov.update`. We do not know yet whether other regions pack their files the same way.
Please report the result even if it fails.

## The match record

`out/native-battle/<match>.pkl.gz`. Raise `VERSION` in both `battle.py` and `track.py` when you change its layout, so old records are played again.

| Key | Content |
| --- | --- |
| `frames` | frame numbers, 66 ms each |
| `heroes` | [frame, hero, column]: x, z, facing, HP, level, gold, behaviour, running skill, height |
| `max_hp` | maximum HP, every 15 frames |
| `casts` | skills the game accepted: id, slot, target, direction |
| `deaths` | every death, minions included |
| `units`, `bullets` | minions, monsters, towers; projectiles with an action of their own |
| `events` | every effect, sound and animation, with the actors involved |

In game units 1000 is one map unit. The scene's z axis has the opposite sign.

## Easy to break

- Page 0 of the emulator must stay unmapped, or null pointers quietly read the ELF header.
- A hook on a single address must not call game functions. It fires again forever.
- With a data file missing the match still runs, but slowly turns into a different match.
- Do not change meshes in Blender's `render_pre`: 5.3 crashes.
- `Engine.reports` collects the game's exceptions. One of them costs every actor its update for that frame.

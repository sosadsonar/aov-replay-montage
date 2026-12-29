# Running the game's own code on the PC

Goal: replay a `.abc` with the game's own battle logic, so results are 1:1 instead of re-implemented.
Code: [vm.py](../aov/native/vm.py) (the machine), [battle.py](../aov/native/battle.py) (a match),
[engine_stubs.py](../aov/native/engine_stubs.py) (Unity maths, RapidXml), [small_files.py](../aov/native/small_files.py), [libc_shim.c](../aov/native/libc_shim.c). Build 1.64.1.14 only.
Nothing here touches the phone or a running game.

## Status

| Step | State |
|---|---|
| Unpack `libil2cpp.so` with its own start code | works; code section equals the phone's memory dump, 100 % |
| Boot the il2cpp runtime with the shipped metadata | works, about 2.5 s; 250 API functions, 88 assemblies |
| Create C# objects and call methods | works; `LFrameRandom.Random` equals our formula 1000 / 1000 |
| Play a whole `.abc` with the original battle code, read positions, HP, levels | works, no exceptions during the fight; about real time |
| Same result every time | yes, 1970 of 1970 frames identical between two runs |
| Same result as the real match | **yes, on both matches checked, to the last frame** (needs all game files, below) |

## How exact it is (both matches whole, never corrected after frame 0)

A and B are two matches. The checks and the older Python simulator are not in the public copy.

| Check | Game code | Python simulator |
|---|---|---|
| Position, A, 23737 sightings in the video | **median 0.66 u, mean 0.68, 100 % within 3 u** | median 8.31 u, mean 20.22 |
| Same, median per minute | 0.58-0.74 in every minute: no drift | 1.7 to 27 |
| HP bars, A (always-full: 0.140) | **error 0.050**, correlation 0.86 | - |
| Kill score, A, 4 HUD readings | all equal | one kill off |
| Kill score, B, 8 HUD readings | **all equal**, also the final score | one kill off |

- Of the 0.66 u, a constant (0.20, 0.56) u is an offset of the video measurement. Without it: median 0.36 u, p90 0.69, max 4.03.
  What is left is of the size of the minimap reading error; it does not show an error of the game code.
- The simulator reads deaths from gaps in the recorded commands, so its score is not a prediction. The game code's is.
- No position track exists for B and no other matches were checked. Matches from before the last resource update
  may need the older files.

**The game files decide everything.** A run with about 300 small files missing (tables `battleParam`, `buffRmvInfo`,
`PropertyValueInfo`; the melee soldier's damage, tower slows, items, runes) was right for one minute and then became another
match (median 24.65 u, and the other team won). Hotfixes are not loaded and were not needed for these two matches.

## Reproduce

Needs in `~/aov-lab/input/native/`: `libil2cpp.so` and `global-metadata.dat` as shipped (copied from the phone earlier),
`il2cpp-names.tsv` for looking up addresses. Tools: `unicorn` 2.1.4 in `~/aov-lab/venv`, and an Android NDK in `~/Android/Sdk/ndk` only when `libc_shim.c` was changed (its machine code lies beside it).

```sh
PYTHONPATH=. ~/aov-lab/venv/bin/python -m aov.native.vm
```

The first run writes `libil2cpp.image.bin` (next to the library) and `out/libc_shim.*`; delete them to rebuild.
Expected output: `LFrameRandom.Random equals our formula 1000 / 1000 times`.

```python
vm = Game()
rng = vm.new("NucleusDrive.Logic.LFrameRandom")
vm.go(names()[2]["LFrameRandom::ResetSeed"][0], rng, seed, 0)   # battle.names(); object, arguments, then MethodInfo = 0
vm.il2cpp("class_get_name", vm.cls("NucleusDrive.Logic.LBattleLogic"))
```

```sh
python -m aov.update                                  # phone -> library, tables, names, a trial run (once per game update)
python -m aov.native.battle <match> --snapshot       # -> out/native-battle/<match>.pkl.gz; the snapshot is 1.1 GB; delete it after new files
```

`go` returns None and prints the fault and the return addresses when the code stops early.

## Facts found on the way (each one cost time)

- **Strings are masked in blocks.** The first 16 KB of every 64 KB of `.rodata` from 0x162e000 is XOR 0x5D, and some of
  these blocks are also swapped with each other. Do not undo it by hand: run the start code (`DT_INIT`).
- **The start code must run at a non-zero load address.** At 0 it takes its base for null and exits.
- **Rebase only the relocated words** when saving the image. Any 64-bit word whose upper half is 0x10 looks like an
  address too; changing those broke type sizes (`Quaternion` lost its static storage).
- **The `il2cpp_*` exports are gone** from the symbol table. One function builds a table of names and addresses; hooking its
  insert function recovers all of them (`build.Places.api` finds both). Run the constructors first or the names are still masked.
- **Object headers are 8 bytes**, not stock il2cpp's 16. Ask the il2cpp API for field offsets.
- **Page 0 must stay unmapped**, or null pointers silently read the ELF header.
- `il2cpp_init` needs a second thread (the finalizer) to run, `dup`, `mmap` with MAP_FIXED, and callbacks from `bsearch`.
- **Hotfixes.** Nearly every C# method first asks `IsPatched(id)` (0x6df9090) and may run a downloaded patch instead. The VM
  loads no patches, so it runs the shipped logic. If a replay drifts, check whether the live game had patches.

- **Small files are AES-CBC**, magic `22 4A 67 00`, key from `ResDReader.GetMixedKey(bare file name)`. `resource_batch.py` leaves
  them out, so every table and skill file under about 1 KB was missing from `decoded-resources.zip`. 2264 of 2264 decode.

## Starting a match (order matters; each line is a failure that was met)

1. `TableManager.Reload`, then **`BTConfig.SetBTConfig`** before the core is created. Without it all commands run and nobody walks.
2. `LLogicCore`, `LFramework`, an `LVPipe` on the view side, then `LWatchController.StartReplay(path)`: the game reads the `.abc` itself.
3. `LFramework.Update` until loaded. Clear the loader's `bVLoaderReducing` (+0x50), which the view normally does, or it waits forever.
4. Set `LFrameSynchr.IsStepping` (+0xd0): one frame of 66 ms per `Update`. Otherwise it follows the real clock.
5. `PolarManager.InitData` reads its missing table without a check, so it is skipped while the table is absent.

Traps in the VM: hooks added late need `ctl_flush_tb()`; a hook on a single address must not call game functions, it fires
again forever. An exception in one actor ends that frame's update for all, so watch `Engine.reports`.

## What a run records

`battle.py` writes one compressed pickle per match; [track.py](../aov/native/track.py) turns it into scene coordinates and is
what the montage, the event list and the check read.

| What | Read from |
| --- | --- |
| Heroes, every frame: position, forward, HP, level, gold, behaviour, running skill | `LActorRoot` +0xe0 / +0xec, `ValueComponent`, `ActorControl.myBehavior` +0x4c, `SkillControl.CurUseSkill` +0x48 |
| Casts: skill id, action file, slot, target, aimed point or direction, playing speed | hook on `LObjWrapper.NtfUseSKill`, which is only reached once the game has accepted the skill |
| Deaths of anything, with the killer | hook on `CPlayerKDAStat.OnActorDead`; the hero credited is `logicAtker` |
| Minions, monsters, towers, crystals, every frame | `LGameActorMgr` lists +0x70 and +0x60 |
| Height of every actor (Aya rides at 2.4 u) | `LActorRoot` +0xe4 |
| Every effect, sound and animation event of the running actions, with its actors | hooks on `BaseEvent.SendAgeStartCmd` / `SendAgeEndCmd` ([events.py](../aov/native/events.py)) |
| Clips the logic starts itself (birth, death of minions) | hook on `LObjWrapper.PlayAnimation` |
| Projectiles with an action of their own | list +0x50; owner and skill at `ActorControl` +0x6a0 / +0x6a8 |

Checks on both whole matches:

- The skill recorded by the hook names the same action file as `skill.bytes` for every hero cast looked up (442 of 442).
- Of the skill commands in the replay, 84 % became casts, 96-98 % of
  those in the frame of the command. The other 16 % did not become a cast
  within a second; the game had refused them.
- Kills, positions and HP are the same as in the table above; the fallen crystal is the losing team's.
- Rendered frames were looked at: bars, kills, minions and a falling tower are where the record says.

**Trap: stray prefab roots.** Some prefabs were saved away from the origin: both ballistas (`Soldier_Bow*`) at x = 6.13 and
`1301_GongBenWuZang_LOD3` at x = -1.46. The recorded position is the actor's, so `HeroRig.add_to_scene` ignores the root's own
position. Before that every ballista stood 6.1 u beside its place; now 0.25 u from model centre to actor, like the other minions.
Many effect prefabs have such roots too: ignore them there as well.

The clip shown between two actions (idle, run) is derived from the recorded movement. Everything else is the game's.

## Another build of the game

Nothing that differs between builds is typed in any more: `aov/native/build.py` finds addresses by the shape of the code, methods by
name, field offsets through the running library. Measured by building 1.64.1.14 again in an empty folder:

- every address and offset equals the number that used to be written here by hand, the restored metadata is equal byte for byte;
- the first 120 s of a match give the same record, down to the number of casts, units, projectiles and events;
- a match never run before: 60 s, ten heroes, 0 exceptions, 0 missing files.

The empty folder also showed that `Blueprint` is needed: without it the battle does not start. So everything is copied except
models, sound, Lua and patches. The names were checked against the 1.62.1 dump (all there); no other build has been run.

## Next

Check more matches, one of them with a position track. Read mana, cooldowns, items, buffs and vision into the record.

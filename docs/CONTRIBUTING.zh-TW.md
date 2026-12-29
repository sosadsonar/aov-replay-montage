# 參與開發

[English](../CONTRIBUTING.md) · [Tiếng Việt](CONTRIBUTING.vi.md) · **繁體中文**

> [!IMPORTANT]
> **本頁完全由 AI 翻譯，尚未經過母語人士校對，需要協助。**
> 看到不自然的句子或錯誤的遊戲用語（例如「奧義」、「附魔」），歡迎開 issue 或直接[送出修改](#送出修改)。內容有出入時，以英文版為準。
>
> *Needs contributors: this page was translated entirely by AI and has not been reviewed by a native speaker.*

歡迎回報問題、送修正，或在其他手機和地區測試，用英文、越南文或中文都可以。這一頁同時是程式碼的交接說明。各語言版本有出入時，以
[英文版](../CONTRIBUTING.md)為準。

## 送出修改

1. 從 `main` 開分支，一個 pull request 只處理一件事。
2. 執行單元測試。如果動到 `aov/native` 或 `aov/update.py`，也要跑下面的 60 秒對戰，結果必須是 `0 exceptions` 和
   `0 files asked for and absent`。
3. 在 pull request 裡寫下量了什麼、用哪個遊戲版本。寫「沒有測試」也沒關係。
4. 改了選項或檔案格式，三種語言的使用說明也要一起改。

**絕對不要 commit** 遊戲檔案、金鑰、`.abc`／`.abch` 檔，或其中的名稱。重播檔含有其他玩家的名字和帳號編號。

回報問題時，請附上指令、最後幾行輸出、遊戲版本，以及出錯的對戰時間。

適合入門的題目：校對繁體中文頁面（完全由 AI 翻譯）、[支援其他地區](#其他地區)、拿一場對戰和影片比對。

## 在本機執行

照[使用說明](USER_GUIDE.zh-TW.md#一次性安裝)安裝。兩個環境變數都可以不設：

| 變數 | 預設值 | 用途 |
| --- | --- | --- |
| `AOV_LAB` | `~/aov-lab` | 一個 lab 放一個遊戲版本；更新會覆蓋，`--keep-old` 另開一個 |
| `AOV_BLENDER` | PATH 裡的 `blender` | 例如 `/snap/bin/blender` |

```sh
python -m unittest discover -s tests             # 不需要遊戲檔案，不到一秒
python -m aov.native.vm                          # 1000 / 1000 times：模擬器正常
python -m aov.native.build                       # 找到的位址和 offset
python -m aov.update --no-phone --play 60        # 跑一場對戰的 60 秒
```

## 打包下載檔

`tools/package.py` 會把程式連同完整的 Python、FFmpeg 和關鍵影格腳本，打包成目前作業系統用的檔案；`tools/smoke.py` 接著測試這份打包檔：函式庫、影片、視窗與指令。兩者都由 GitHub 執行（`.github/workflows/build.yml`）：

| 時機 | 執行內容 |
| --- | --- |
| 修改不只文件的 push 或 pull request | 在 Linux 上跑測試 |
| `v0.1.0` 這類標籤 | Linux、Windows、macOS，並建立附檔案的正式版本，說明取自 [CHANGELOG](../CHANGELOG.md) |
| Actions > build > Run workflow | 你勾選的系統；檔案 3 天後刪除 |

GitHub 的 Mac 不多，有時一台也沒有。發行不會等待：先推出 Linux 和 Windows，之後在同一次執行按 **Re-run failed jobs**，就會補上 `.dmg`。

想自己建置，請在目標系統上進行，需要 `git`、[uv](https://docs.astral.sh/uv/)、C++ 編譯器（macOS：`xcode-select --install`；Windows：MinGW，另需 Inno Setup）和網路：

```sh
git clone https://github.com/sosadsonar/aov-replay-montage && cd aov-replay-montage
git clone https://github.com/sosadsonar/skill-builder ../skill-builder       # 關鍵影格腳本
uv run --no-project --python 3.14 python tools/package.py --skill ../skill-builder
```

檔案會放在 `dist/`。推出新版本：提高 `aov/__init__.py` 裡的 `__version__`，在 CHANGELOG 寫好該版內容，再加上標籤。

打包檔絕不包含遊戲檔案。遊戲更新後，玩家從自己的手機重新複製即可；只有程式碼需要修改時才需要新的打包檔。

## 整體架構

```mermaid
flowchart TD
    phone["手機"] -->|aov.update| input["lab/input"]
    input --> tables["lab/out/decoded-*.zip<br>il2cpp-names.tsv"]
    input --> replay["match.abc"]
    tables --> battle["aov.native.battle<br>在 Unicorn 裡跑 libil2cpp.so"]
    replay --> battle
    battle --> record["native-battle/match.pkl.gz"]
    record -->|aov.native.track| export["aov.scene.export_match"]
    export --> glb["build_montage<br>.glb + .vfx"]
    export --> sound["match_sound<br>.flac"]
    glb --> blend["blender/make_blend.py<br>.blend"]
    sound --> blend
```

| 資料夾 | 負責什麼 |
| --- | --- |
| `aov/core` | 讀取手機、解壓縮、尋找遊戲檔案 |
| `aov/native` | 模擬器、對戰、紀錄。和遊戲版本有關的都在 `build.py` |
| `aov/tables` | 設定表、英雄名稱、地圖 |
| `aov/scene` | GLB、特效、聲音、匯出指令 |
| `aov/studio` | 桌面程式；介面文字在 `locales/`，見 [I18N](I18N.md) |
| `blender/` | 在 Blender 裡執行，不能 import `aov` |

細節請看（英文）：[NATIVE_VM](NATIVE_VM.md)（執行遊戲程式）、[MONTAGE_EXPORT](MONTAGE_EXPORT.md)（畫面與聲音）。

## 從手機拿了什麼

| 內容 | 手機上的位置 | 在 `lab/input` 裡 |
| --- | --- | --- |
| `libil2cpp.so`、`global-metadata.dat` | 已安裝的 App 內：`lib/arm64-v8a/libResources.so` | `native/` |
| 設定表、技能、AI、地圖設計（61 MB） | `<files>/Resources/<版本>/` 和 `<files>/Extra/2022.V3/` | `battle-data/` |
| 模型、特效（Resources 的 200 MB 一次複製；Extra 的 4.5 GB 需要時逐檔複製） | 上面兩處的 `assetbundle/` | `bundles/` |
| 聲音（1.66 GB，`--sound`） | `Resources/<版本>/Sound`、`Extra/2022.V3/Sound_DLC` | `sound/phone/` |
| 存下的對戰 | `<files>/RecentRecords/` | `RecentRecords/` |

**不需 root。** adb 可以讀 `Extra` 和對戰，但進不了 `Resources` 裡的資料夾。`core/installed.py` 改從已安裝的 App 取得：用 `adb pull` 取出 App 的各部分，裡面是以 Oodle 壓縮的 7z（`assets/game_resources.png` 就是其中之一），由 `aov/native/ooz` 解開。修補檔後來改過的內容放在遊戲伺服器上的 `.ifs`，也就是以 `nifs` 開頭的 MPQ。它的索引（含每個檔案的 MD5）在手機上可以讀取，因此只用 HTTP range 下載改過的檔案。以 1.64.1.15 從空資料夾實測：3,207 個檔案，其中 143 個來自伺服器，全部符合索引的 MD5。

`<files>` 是 `/sdcard/Android/data/com.garena.game.kgvn/files`。`lab/input` 保留遊戲原本的資料夾結構。`aov/paths.py` 會從複製來的資料夾認出
`<版本>`，新程式碼裡不要寫死 `1.64.1`。

**不需要 dump 記憶體。** 手機上的 `libil2cpp.so` 有加殼，`vm.unpack()` 會在 Unicorn 裡執行它自己的啟動程式（`DT_INIT`）再存下結果。metadata 的
header 被打亂，`il2cpp_meta.restore()` 會呼叫函式庫自己的函式還原。

### 兩種壓縮檔

| 前 4 個位元組 | 是什麼 | 在哪裡解 |
| --- | --- | --- |
| `22 4A 00 EF` | Zstandard，使用 AoV-Zstd 的字典 | `core/resource_batch.py` |
| `22 4A 67 00` | AES-CBC：magic、u32 實際大小、補齊過的內容 | `native/small_files.py` |

AES 金鑰由 `CommonLibs.FileModule.ResDReader.GetMixedKey(string)` 產生，輸入是**去掉資料夾和副檔名的檔名**，不是完整路徑。IV 是 `ResDReader` 第一個
static 欄位裡的陣列。我們直接在模擬器裡呼叫遊戲的函式，所以專案裡沒有寫下任何金鑰。1.64.1.15 的 2,631 個檔案全部可以解開。

## 遊戲出新版本

`python -m aov.update` 會依序複製檔案、脫殼、還原 metadata、替 255,375 個函式命名、解開設定表、列出英雄和造型、比對地圖、查出需要的函式和欄位，最後跑一場該版本對戰的前 60 秒。哪一步失敗就停在哪一步。

對戰部分已經沒有手寫的位址或 offset：

- 函式用名稱在 `il2cpp-names.tsv` 裡找，overload 用參數型別分辨。
- offset 透過執行中函式庫的 `il2cpp_*` API 取得。要多讀一個欄位，在 `build.FIELDS` 加一行，再用 `g.at.<名稱>`。
- 沒有名稱的函式依程式碼的樣子辨認（`build.Places`）。

從空資料夾重建 1.64.1.14 後，offset 和以前手寫的完全相同，一場對戰前 120 秒的紀錄也一模一樣。

```sh
python -m aov.native.build --dump <其他版本的 dump.cs>
```

需要的 29 個函式、54 個欄位和 2 個 overload 在 1.62.1 裡都有。兩個版本共用 33,064 個型別，1.64.1 多了 968 個、少了 367 個。**我們沒有實際跑過
1.62.1**，手上只有它的 `dump.cs`，沒有函式庫和資料。名稱相符是好跡象，不等於證明。

### aov.update 中途停下時

| 訊息 | 意思 | 看哪裡 |
| --- | --- | --- |
| `the metadata starts with ..., not with` | metadata 的保護方式變了 | `il2cpp_meta.py` |
| `no function undoes the metadata header` | 還原函式長得不一樣了 | `build.Places.unscramble` |
| `the function that lists the il2cpp_* API` | API 表長得不一樣了 | `build.Places.api` |
| `this build has no ...` | 類別、欄位或函式改名了 | 在 `il2cpp-names.tsv` 找新名稱，修改 `FIELDS` 或 `METHODS` |
| `files do not decode` | 字典或壓縮方式換了 | 看 AoV-Zstd 有沒有更新 |
| `the battle did not start` | 缺檔案，或啟動順序變了 | `Battle.load`，以及 NATIVE_VM.md 的 "Starting a match" |
| `map: DIFFERS` | 防禦塔或出生點移動了 | lab 裡的 `out/map-landmarks.json`，刪掉它就會採用新位置 |

在同一個 lab 裡更新後想退回，舊的設定表在 `out/decoded-resources.previous.zip`。其他版本的 lab 不會被動到。

## 其他地區

目前只試過越南版，台灣版還沒有人測過。下面幾個地方寫著越南版的資訊：

| 內容 | 位置 |
| --- | --- |
| 套件名稱 | `aov/update.py` 的 `PACKAGE` |
| 手機上的資料夾 | `aov/paths.py` 的 `GAME_FILES` |
| 英雄和造型名稱的語言 | `aov/tables/hero_names.py` 的 `LANGUAGE` |
| 語音的語言 | `aov/scene/match_sound.py` 的 `LANGUAGE` |

改好之後指定一個空的 `AOV_LAB`，執行 `python -m aov.update`。我們還不知道其他地區的檔案是不是用同樣方式包裝，所以就算失敗也請回報結果。

## 對戰紀錄

`out/native-battle/<對戰>.pkl.gz`。改了結構就把 `battle.py` 和 `track.py` 的 `VERSION` 一起加一，舊紀錄才會重跑。

| 鍵 | 內容 |
| --- | --- |
| `frames` | 影格編號，每格 66 ms |
| `heroes` | [影格, 英雄, 欄位]：x、z、面向、血量、等級、金錢、行為、進行中的技能、高度 |
| `max_hp` | 最大血量，每 15 格一次 |
| `casts` | 遊戲接受的技能：編號、欄位、目標、方向 |
| `deaths` | 所有死亡，包括小兵 |
| `units`、`bullets` | 小兵、野怪、防禦塔；有自己動作的彈道 |
| `events` | 所有特效、聲音、動畫，以及相關角色 |

遊戲單位 1000 等於地圖上的 1 單位。場景的 z 軸正負號相反。

## 容易弄壞的地方

- 模擬器的第 0 頁不能對映，否則 null 指標會默默讀到 ELF header。
- 掛在單一位址的 hook 不能呼叫遊戲函式，它會不停觸發自己。
- 缺少資料檔時對戰照樣會跑，但會慢慢變成另一場對戰。
- 不要在 Blender 的 `render_pre` 裡改 mesh，5.3 會當掉。
- `Engine.reports` 收集遊戲的 exception。只要出現一個，所有角色都會少更新那一格。

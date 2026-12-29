# 使用說明

[English](USER_GUIDE.md) · [Tiếng Việt](USER_GUIDE.vi.md) · **繁體中文**

> [!IMPORTANT]
> **本頁完全由 AI 翻譯，尚未經過母語人士校對，需要協助。**
> 看到不自然的句子或錯誤的遊戲用語（例如「奧義」、「附魔」），歡迎開 issue 或直接[送出修改](CONTRIBUTING.zh-TW.md#送出修改)。內容有出入時，以英文版為準。
>
> *Needs contributors: this page was translated entirely by AI and has not been reviewed by a native speaker.*

寫給想用遊戲裡的重播來剪精華的人。會開終端機、用過 Blender 就夠了。

> 目前只在越南版遊戲上測過。台灣版需要改幾個地方，請看[參與開發](CONTRIBUTING.zh-TW.md#其他地區)。

## 一次性安裝

### 使用打包好的程式

安裝檔放在 [Releases](https://github.com/sosadsonar/aov-replay-montage/releases)，已包含 Python 與 FFmpeg。如果某個版本沒有 macOS 檔案，是因為當時 GitHub 沒有空閒的 Mac 可供建置：檔案會稍後補上，也可以從[原始碼執行](#從原始碼執行)。

| 系統 | 檔案 | 第一次開啟 |
| --- | --- | --- |
| Linux（glibc 2.34 以上） | `.AppImage` | 加上執行權限後開啟。需要 `libva2 libva-drm2 libva-x11-2 libxcb-cursor0`，多數桌面版已內建 |
| Windows 10、11 | `.exe` | 安裝檔沒有簽章：按 **More info**，再按 **Run anyway** |
| macOS 15、Apple 晶片（試驗中） | `.dmg` | 拖到 Applications，開啟一次，再到 System Settings > Privacy & Security 允許 |

開啟**設定 > 應用程式**：*adb* 和*對照表*按一下就會下載，Blender 與 Unreal Engine 則用各自的安裝程式。接著連接手機、開啟 USB 偵錯，在第一個畫面按**從手機複製遊戲檔案**。不需 root，但電腦要能上網。
Windows 與 macOS 目前只測過能開啟程式，還沒有完整做過一部影片。

本頁的指令也能用在打包版：`./AoV-Montage-….AppImage aov.update --matches`；Windows 則在 `%LOCALAPPDATA%\Programs\AoV Montage` 執行 `aov.cmd aov.update --matches`。

### 從原始碼執行

需要準備：

- 電腦，裝好 Python 3.14、Blender 5.3、`ffmpeg`、`adb` 和 C++ 編譯器（`g++` 或 `clang++`；macOS 請執行 `xcode-select --install`）。目前只在 Linux 上完整做過影片。
- 裝有遊戲並開啟 USB 偵錯的 Android 手機，不需 root。腳本只讀取，不會更動手機。
- 每個遊戲版本約 5 GB 空間。算圖另計：1,093 張 1080p 圖片用了 2.6 GB。

```sh
git clone https://github.com/sosadsonar/aov-replay-montage && cd aov-replay-montage
python3.14 -m venv ~/aov-lab/venv && source ~/aov-lab/venv/bin/activate
pip install -r requirements.txt
python -m aov.core.tools --get tables
```

最後一行會從 [AoV-Zstd](https://github.com/h3x4n1um/AoV-Zstd) 下載 `zstd_dict.bin`，並從 [ww2ogg](https://github.com/hcs64/ww2ogg) 下載 `packed_codebooks_aoTuV_603.bin`，放到 `~/aov-lab/tools/`。執行 `python -m aov.core.tools` 可查看還缺什麼。

接上手機、解鎖螢幕，然後執行：

```sh
python -m aov.update --sound
```

這個指令會複製遊戲資料和你存下的重播，再試跑最新一場的前 60 秒，大約 5 到 7 分鐘。看到 `ready. Use it with: AOV_LAB=...` 就完成了。

所有檔案都放在 repo 之外的 `~/aov-lab`，不會重複複製。把 `--sound` 換成 `--all`，會連同全部模型一起複製（合計約 7 GB），之後製作任何場景都不必再接手機。

只要新的對戰：`python -m aov.update --matches`。幾秒就好。

檔案來源：模型和聲音讀自手機上的遊戲資料夾，程式碼和資料表從已安裝的 App 解出，遊戲修補檔後來改過的少數檔案則從遊戲自己的伺服器下載（約 10 MB）。目前只在一支手機上測過，其他廠牌可能限制更多。

想自己建置安裝檔（包括 macOS），請看[參與開發](CONTRIBUTING.zh-TW.md#打包下載檔)。

## 匯出一段

對戰編號就是 `~/aov-lab/input/RecentRecords/` 裡 `.abc` 檔的檔名。

1. 先看這場發生了什麼：

   ```sh
   python -m aov.scene.export_match 1234567890 --list
   ```

   每場第一次會比較久，一場 16 分鐘的對戰約需 18 分鐘。結果會保留，之後馬上就能開始。

2. 匯出：

   ```sh
   python -m aov.scene.export_match 1234567890 --at 3:20-3:35 --fetch
   ```

   `--fetch` 會從手機補齊缺少的模型。模型都有了就可以拿掉，也不必再接手機。

3. 開啟 `~/aov-lab/out/montage/1234567890/03m20_clip.blend`。Blender 詢問腳本時選 **Allow Execution**，否則看不到特效。按空白鍵播放。

這時應該看得到英雄、小兵、地圖和特效，聽得到聲音，也有一個預設鏡頭。`03m20_clip.vfx` 資料夾必須和 `.blend` 放在一起，要搬就兩個一起搬。

## 挑選片段

| 你想要 | 加上 |
| --- | --- |
| 一段時間 | `--at 3:20-3:35`，可以重複使用 |
| 某個時間點前後 | `--at 500 --before 7 --after 3` |
| 某位英雄或某一隊的所有擊殺 | `--kills Murad`、`--kills team1` |
| 所有陣亡 | `--deaths`、`--deaths Raz` |
| 連殺 | `--streaks 2` |
| 整場，每 60 秒切一段 | `--full --part 60` |
| 整場放進一個檔案 | `--full --one-file` |

英雄名稱請照 `--list` 顯示的寫法輸入。

## 選擇畫質與格式

| 你想要 | 加上 |
| --- | --- |
| 最精細的模型（預設） | `--lod show` |
| 比較不吃效能 | `--lod 1`、`2` 或 `3`，3 最粗糙 |
| 用在其他 3D 軟體 | `--format glb`，或用 `--format blend glb` 兩種都要 |
| 其他聲音格式 | `--audio flac`、`wav`、`ogg`、`m4a`、`mp3`、`none` |
| 分軌自己混音 | `--stems`：主角英雄、其他英雄、語音、播報 |
| 以某位英雄的角度聽聲音 | `--focus Murad` |
| 英雄腳下的隊伍圈圈 | `--markers`，這是我們加的，遊戲裡沒有 |

如果某位英雄沒有你選的精細度，會改用最接近的模型，指令也會印出用了哪一個。想要更好的模型，先在遊戲裡下載 HD 資源，再加上
`--fetch --overwrite` 重新匯出。

## 鏡頭、慢動作、輸出影片

**直接在 Blender 裡做。** 在 `.blend` 裡替攝影機設關鍵影格並存檔，在 3D 檢視區按 N，選 AoV > Render video（或 Ctrl + F12）。適合自己設計運鏡。完成的影片含聲音，放在專案旁邊，檔名是 `<名稱>.video.mp4`，等待時仍可繼續使用 Blender。不要用 Render > Render Animation，那裡的特效會停住不動。想要背景模糊，就在攝影機設定裡開啟 Depth of Field，選一位英雄當對焦物件，F-Stop 先試 0.25，Render > Sampling 設為 64。特效會依照自己的距離模糊。檢視區只能看到大概的效果。

**英雄的第一人稱視角。** 每位英雄的頭上都有一台攝影機，名稱像 `Murad eyes`。選取後按 Ctrl + 數字鍵 0，就能從那裡看出去。想在影片中途切換，可以在時間軸加上標記，再用 Marker > Bind Camera to Markers。匯出時加 `--eyes`，預設鏡頭會自動處理：擊殺前 2.5 秒改用主角英雄的視角並盯著敵人，之後再切到外面。近身混戰時，其他角色可能會擋住畫面；已陣亡的英雄什麼都看不到。天空是我們加的，遊戲裡沒有。

**用計畫檔。** 匯出時加 `--format blend glb`，再編輯 `03m20_clip.plan.json`：

- `speed` 是一組組 [對戰秒數, 速度]。`[204.5, 0.3]` 代表從第 204.5 秒開始用 0.3 倍速。
- `camera` 的每個點有 `at`（秒）、`on`（要看哪些英雄）、`yaw`、`pitch`、`distance`、`fov`。加上 `"cut": true` 會直接切鏡，不會滑過去。
- 點裡寫上 `"eyes": "Murad"`，就會從那位英雄的頭部看向 `on` 裡的英雄；沒有 `on` 就看正前方。
- 想要背景模糊，在鏡頭的點加上 `"fstop": 0.25`（數字越小越模糊），並設定 `"samples": 64`。鏡頭看的位置會保持清晰；`"focus": 12` 會把清晰的平面移到離鏡頭 12 單位的地方。每張圖要花三到四倍時間。

接著在專案資料夾執行：

```sh
C=~/aov-lab/out/montage/1234567890/03m20_clip
blender --background --factory-startup --python blender/render_clip.py -- $C.glb $C.plan.json $C.pictures
python -m aov.scene.match_sound 1234567890 $C.slow.flac --start 200 --seconds 15 --focus N --times $C.pictures/times.json
ffmpeg -framerate 60 -i $C.pictures/%05d.png -i $C.slow.flac -c:v libx264 -crf 17 -pix_fmt yuv420p -c:a aac -b:a 256k $C.mp4
```

`--start` 是片段開始的秒數，`--focus N` 是英雄編號（寫在 `clips.json`），`-framerate` 要和計畫檔的 `fps` 相同。聲音會跟著慢動作一起拉長。全部算圖前，先用 `--only 0,200,400` 看幾張。想快一點可以開兩個終端機，分別加 `--part 0/2` 和 `--part 1/2`；1,093 張 1080p 這樣大約 20 分鐘。

## 照劇本剪成一部片

想把好幾段接成有開頭、低谷和結尾的影片時用這個。每一場都要有存在的理由，劇本會把理由寫在鏡頭旁邊。

1. 用 `--format glb` 匯出需要的片段。
2. 取得 42 秒、15 場的範本：`python -m aov.scene.film_script --new story.json`。
3. 在 `story.json` 的 `cast` 填英雄名稱，`folder` 填片段所在資料夾，再替每一場填 `clip`、`span`（對戰秒數）和 `hits`。
4. 用表格檢查：`python -m aov.scene.film_script story.json`。開頭是 `!` 的行需要修改。
5. 看草稿：`python -m aov.scene.film story.json draft`。每一場的總覽圖在 `story.draft/`。
6. 檢查節奏和鏡頭：`python -m aov.scene.film_check story.json`。開頭是 `!!` 的行不符合規則，後面有量到的數字；要不要改由你決定。
7. 正式算圖：把 `draft` 換成 `render`，完成後執行 `finish film.mp4`。中途停下，再執行一次會從原處繼續。
8. 若還要繼續剪輯，再執行 `cut film.mov`：檔案大很多，但畫質更好（ProRes）。分享請用 `.mp4`。

每一場用 `use` 選一個現成鏡頭。角度以兩位英雄之間的連線為準，所以換一場對戰也能用：

| 名稱 | 用途 |
| --- | --- |
| `hero_low` | 介紹英雄：低角度，背景模糊 |
| `danger_behind` | 焦點從主角移到後方的敵人 |
| `hunter_eyes`、`prey_eyes` | 第一人稱：追擊者（視野變窄）、被追的人（視野變寬並傾斜） |
| `game_view` | 交代每個人的位置 |
| `last_breath` | 時間幾乎停住，顏色褪去 |
| `strike`、`over_shoulder` | 從側面，或從主角背後看擊殺 |
| `closing_eyes` | 從被擊殺者的眼睛看出去，眼皮闔上 |
| `rise_away` | 鏡頭升高，離開戰場 |
| `top_down`、`top_dive`、`top_rise` | 從正上方俯視戰鬥、俯衝而下，或升高離開 |
| `stage` | 讓英雄獨自站在一幅畫裡 |

`set` 可以改個別數值：`"set": {"fov": [80, 50], "yaw": 20}`（清單代表每個鏡頭點各一個值）。`beats` 是以拍計算的長度，`hit_beat` 會移動開頭，讓擊殺落在那一拍。有 `painting` 的場景需要自備圖片和深度圖（白色近、黑色遠）；拿掉這些場景一樣能完成影片。配樂由程式產生，想用自己的音樂就設 `"score": false`。

### 用 Unreal Engine 5 算出更真實的畫面

同一份劇本也能交給 Unreal Engine 5 算圖：光線會反彈，霧氣會透出陽光，河面會映出兩岸。需要 Unreal Engine 5（在 Linux 上以 5.9 版測試過）和 Blender。在 `story.json` 加兩行：

```json
{
  "engine": "unreal",
  "unreal": "/path/to/Linux_Unreal_Engine_5"
}
```

之後照樣使用 `draft`、`render`、`finish`，不必打開 Unreal。第一次會比之後久很多，因為所有圖片和材質都要先匯入專案一次，位置在 `story.unreal/`。想看看場景，可以用 Unreal 開啟這個專案。

每一場的光線寫在該場的 `"unreal": {...}`：`sun_side`（0 是陽光從鏡頭後方來，180 是鏡頭朝著太陽）、`sun_height`、`fog`、`wet`、`exposure`。完整名稱在 `unreal/film_in_unreal.py` 的 `LOOK`。`"spark"` 讓一點光飛過場景，`"bodies": false` 只顯示地圖，不出現任何人。

### 輸出原始畫面，自己剪輯

`film raw` 以固定速度算出每一場，不加模糊、震動、縮放、血條或霧，前後各多留半秒。你可以把這些 ProRes 檔案放進 Premiere 或 After Effects，也可以讓程式繼續做完：

```sh
python -m aov.scene.film story.json raw raw               # raw/<場景>.mov, .wav, raw.json
python -m aov.scene.film_post dress raw/raw.json          # 血條、霧、調色
python -m aov.scene.film_post plan raw/dressed.json       # 剪接點和命中的關鍵影格，寫在 raw/edit.json
python -m aov.scene.film_post cut raw/edit.json film.mp4  # 加上遊戲音效的影片
```

`plan` 和 `cut` 使用 [skill-builder](https://github.com/sosadsonar/skill-builder) 的關鍵影格工具。請 clone 到 `~/skill-builder`，或用環境變數 `AOV_SKILL` 指定資料夾。想改某個時間點，修改 `edit.json` 再執行 `cut` 即可，不需要 Unreal。下面的選項寫在 `story.json`：

```json
{
  "bars": {"when": [[801.2, 806.3]], "who": "all"},
  "fog": true,
  "sight": "ours",
  "music": {"file": "song.flac", "from": 12, "game": 0.6}
}
```

- `bars` 畫出和遊戲一樣的血條。時間是比賽的秒數；`who` 可以是 `all`、`ours`、`theirs` 或名字清單。寫 `true` 代表所有英雄、整部影片。`python -m aov.scene.health_bars story.json bars` 只輸出透明背景的血條，可以疊在自己的剪輯上。
- `fog` 用霧蓋住離我方較遠的地方。用英雄的眼睛看時（鏡頭裡的 `"eyes"`），遠處只剩人影。
- `sight` 設為 `ours` 時，我方當下看不到的敵人不會出現。比賽必須用這個版本重新播放過。
- `music` 是你自己的歌曲，這裡從第 12 秒開始。歌曲中的重點用 `"marks": [{"at": 12.4, "kind": "drop"}]` 標出（影片的秒數；程式不會自動找節拍）。`{"match": 806.7, "use": "speed_ramp"}` 指定比賽那一秒的命中要用哪種手法。
- 場景裡的 `"strikes": true` 會連大量扣血的攻擊也標出來，不只擊殺。

以上步驟也可以用滑鼠完成：執行 `python -m aov.studio`（需要 PySide6，見 `requirements.txt`），視窗會帶你從對局一路做到成品：選擇戰鬥、在 3D 中調整鏡頭、算圖、配合音樂剪輯，最後在時間軸按**輸出**。還沒算圖時，時間軸就能用輕量畫面操作。隨音樂按 `M` 設定節拍，再點選命中或剪點來選擇特效。所有變更都會自動存入專案檔 `<名稱>.aovm`。之後要繼續製作，請在第一個畫面按**專案**，或執行 `python -m aov.studio my-film.aovm`；`story.json` 也能開啟。請保留檔案旁的資料夾，算好的圖都在裡面。音樂和影片仍留在原處，請勿移動。

在**戰鬥**畫面的地圖上，圓圈越大、越亮代表打得越激烈。交戰很多時，較小的會縮成圓點，將滑鼠移上去即可看到編號。勾選一場或多場，再按**設定鏡頭**。程式會顯示建立 3D 場景要多久；等待時可以先看其他鏡頭，正在看的那一場會優先建立。選整場對局很吃力：45 場戰鬥會做成九分鐘的影片，算圖要一天以上。

在**鏡頭**畫面，上方的長條是整場交戰：每個技能一列，由下往上是召喚師技能（+）、普攻（0）、技能 1、2 和大招（3），擊殺為紅色。圓點越大，造成的傷害越多；主角使用強調色，我方較亮，對方為灰色。三條線的按鈕會說明這些標記，也可以顯示或隱藏普攻、召喚師技能和其他英雄。點一下長條就能查看任何時刻，也可以在下方的鏡頭列上拖曳。方向鍵一次移動一格，按住 Shift 移動十格，空白鍵從該處播放到影片結尾，`L` 或雙箭頭按鈕只重複這個鏡頭。拖曳鏡頭兩端的把手可以加長或縮短。

新影片一開始就有可用的鏡頭。程式會讀取誰放了技能、誰被打中、誰倒下，在攻擊前一刻剪接，略過沒事發生的時間，並尋找不被草叢、岩石、野怪或其他英雄擋住的位置。**自動選鏡頭**可以選節奏（快、中、慢），或**換一種選法**；按 Ctrl+Z 就能回到原本的鏡頭。用指令時，在 `film_shots` 加上 `--pace quick --variant 2`。

每個鏡頭也可以自己選：

- **拍哪一段**：在上方長條拖曳選取（或在開頭按 `B`、結尾按 `N`），再按**拍這 … 秒**或 `Enter`。程式會先找好一個機位，並依時間放進正確的位置。`Esc` 取消選取。
- **拍誰**：點選機位上方的英雄頭像，角度和運鏡不變。
- **用哪個角度**：點一張小圖，或按**比較 9 個機位**（`G`），同時用大圖看九個機位播放同一時刻，再點選其中一個。
- **手動調整**：在畫面上拖曳可繞著英雄轉，滾輪可拉近或拉遠。第一人稱時拖曳是轉頭。滑桿在**微調**分頁。

畫面被擋住，或相鄰兩個鏡頭看起來太像時，鏡頭列上方會提示，並附上修正按鈕。角落的小地圖從正上方顯示英雄和鏡頭的位置，點擊後可自行繪製鏡頭路徑。鏡頭列上方的按鈕可在指針處分割、合併或刪除鏡頭。以上都能用 Ctrl+Z 復原。

**運鏡**分頁列出 29 種運鏡，每種都附上你這個鏡頭的實際畫面。滑鼠停在哪一種上面，大畫面就會用你的鏡頭試播一次，按下去才會套用。適合目前角度的排在前面。變暗的目前不能用，把滑鼠停在上面可以看到原因。之後可調整幅度，
有兩個方向的運鏡還能**反轉方向**。

每種運鏡都有一張**機位**小圖：橘色扇形是攝影機和它看到的範圍，虛線是移動路線，白點是英雄。滑鼠停在運鏡上時，畫面角落會放大顯示俯視圖和側視圖，並標出焦距（mm）、距離和高度。
運鏡清單下方的**機位**一行，列出目前鏡頭的同一組數字。

- **凍結時間**：把指針移到命中的瞬間，再按鏡頭列上方的這個按鈕。一切靜止，攝影機繞行，之後比賽繼續。程式會為這段新增一個鏡頭，長度可調；不要時刪除該鏡頭，或在前一個鏡頭按合併。
- **對齊上一鏡頭**：英雄開場時的大小和位置，與上一鏡頭結尾的英雄相同，剪接處看起來連貫。修改上一鏡頭時，這個鏡頭會跟著調整。
- **焦點轉移**：先對焦英雄，再轉到較近或較遠的人。畫面中必須有這樣的人。

在**算圖**畫面，清單上方那一列會套用到已勾選的鏡頭；沒有勾選時套用到整部片。只想讓幾個鏡頭用 120 fps，就勾選它們再選 120。按住 `Ctrl` 點選可加選，按住 `Shift` 可選取一段。旁邊的**算圖**按鈕同樣只處理已勾選的鏡頭。

**每秒影格數**有自動、30、60 和 120。**自動**會以 120 fps 算擊殺鏡頭，慢動作才流暢，其他鏡頭則與影片相同。影格加倍，算圖時間也加倍。
指令是 `python -m aov.scene.film story.json fps 60`，加上鏡頭名稱就只改那一個。

算圖需要大量記憶體，程式提示可用記憶體不多時，請先關閉其他程式。如果中途記憶體用盡，只有算圖會停止，程式仍會開著。再按一次算圖即可繼續，已完成的鏡頭會保留。

想自己深入修改時，可在**進階編輯**用 Unreal 或 Blender 開啟該鏡頭。

在**時間軸**點選剪接點或命中點，就能選擇效果。每張小圖都用你自己的影片顯示效果：算圖前是輕量畫面，算圖後是算好的畫面。滑鼠停在小圖上，大畫面會在該處播放效果，按下去才會套用。
沒有任何效果會被鎖住，每種角度都能試。**Easing** 的曲線也能這樣試看，包括 [easings.net](https://easings.net) 的 30 種。用在改變時間的效果時，Back、Elastic 和 Bounce 會讓影片短暫倒退。

- **疊化、變形轉場、淡出淡入、劃像、猛然切入、定格和倒帶**不會自動套用，要由你選擇。變形轉場只適合兩個相似的畫面，例如用過**對齊上一鏡頭**之後。
- **猛然切入**（smash cut）：剪接點之前聲音漸漸消失，接著新鏡頭重重切入。最適合從平靜的鏡頭切到戰鬥。
- **跳接**（jump cut）：把指針移到想讓時間跳過的地方，再按 `Shift+J`。鏡頭不變，影片略過 0.4 秒。點選該剪接點可調整略過多少。
- **播放速度**可從 0.25× 調到 4×。**完整、一半、四分之一**是預覽的解析度，越小越省記憶體。輸出的影片一律是完整解析度。

點選剪接點後可拖曳**聲音偏移**：向左是先聽到下一鏡頭再看到畫面（J-cut），向右是上一鏡頭的聲音延續到新畫面（L-cut）。
指令是 `python -m aov.scene.film_edit raw/raw.json mark cut:<鏡頭> sound=-0.4`。

**設定**（右上角的按鈕）分成三頁：**外觀**、**快捷鍵**和**程式**（語言、滑鼠停留時播放、資料夾位置）。

**外觀**頁有 1,285 組配色，大多來自 [Gogh](https://gogh.website/)。滑鼠停在哪一組，整個視窗就換成那組顏色，點一下才會保留。每組配色都能另選強調色。想改個別顏色時，寫一個 `~/aov-lab/out/studio/colours.json`，例如 `{"rules": {"accent": "blue", "back": "#101418"}}`；`python -m aov.studio.colours` 會列出所有名稱。

在**快捷鍵**頁點選要改的按鍵，再按下新按鍵；如果該按鍵已有其他用途，兩者會互換。預設依照 After Effects：`Page Up` 和 `Page Down` 移動一格，`J` 和 `K` 跳到前後標記，`Ctrl+Shift+D` 在指針處剪開，`=` 和 `-` 縮放時間軸，`Ctrl+M` 開啟輸出設定。滑鼠停在按鈕上即可看到它的按鍵。

**Velocity**（慢動作隨節拍猛然加速）在**時間軸**畫面：點選一個鏡頭，把速度改為 Velocity，再調整慢速段、加速時長、推近、震動和動態模糊。先用 `M` 打拍，加速就會跟著節拍走。這種效果適合俯視鏡頭。也可以用指令：`python -m aov.scene.film_edit raw/raw.json velocity all`。

手機隨時都可以接上，程式開著時也行：程式會顯示有幾場新重播，按**複製到電腦**即可取得。接著手機打完一場後，請按**重新檢查**。如果程式提示允許 USB 偵錯，請在手機上按允許。
英雄圖片也會從手機上的遊戲一起複製過來。遊戲只保留顯示過的圖片：想要某個造型的大圖，先在遊戲裡打開該造型一次，再重新複製。還沒有時會先顯示英雄的原始造型。
想知道還缺什麼，執行 `python -m aov.tables.pictures --missing`，會列出缺少圖示、等級標籤或大圖的造型。加上 `--server` 就會從遊戲的伺服器下載缺少的圖示和標籤。大圖仍然來自手機，或電腦上的造型圖集。

想選擇英雄擊殺時說的話，執行 `python -m aov.scene.voice_page story.json`，電腦上會開啟一個頁面，可以試聽並選擇。要做手機直式影片，`python -m aov.scene.film_upright story.json` 會產生 `story-9x16.json`，場景相同，鏡頭重新擺過。之後照一般方式算圖。

### 讓程式提議鏡頭

相近的擊殺會合成一場有編號的交戰，並標出雙方人數（1v1、4v3）。無人陣亡的交戰排在最後。選一個編號，就能得到一份初步的劇本：

```sh
python -m aov.scene.export_match <match> --list                     # 先列擊殺，再列交戰和編號
python -m aov.scene.export_match <match> --fights 4 --format glb    # 第 4 場交戰的 3D 場景
python -m aov.scene.film_shots <match> 4 -o story.json              # 適合這場交戰的鏡頭
python -m aov.scene.film story.json status                          # 哪些已算圖，哪些之後又改過
```

### 調整順序、長度和聲音

這些指令處理的是原始畫面，不必用 Unreal 重新算圖。結果寫進 `story.json`，之後照上面的方式執行 `plan` 和 `cut`。

```sh
python -m aov.scene.film_edit raw/raw.json show                     # 片段、標記、和節拍的差距
python -m aov.scene.film_edit raw/raw.json split 3-duel 1.2         # 在 1.2 秒處切成兩段
python -m aov.scene.film_edit raw/raw.json jump 3-duel 1.2 0.4      # 跳接：從 1.2 秒起略過 0.4 秒
python -m aov.scene.film_edit raw/raw.json trim 3-duel 0.2 1.5      # 從第 0.2 秒開始，長 1.5 秒
python -m aov.scene.film_edit raw/raw.json move 5-kill 1            # 移到最前面
python -m aov.scene.film_edit raw/raw.json music song.mp3 12        # 你的歌曲，從第 12 秒開始
python -m aov.scene.film_edit raw/raw.json beats 12.4 12.9 13.4     # 節拍，以歌曲的秒數計算
python -m aov.scene.film_edit raw/raw.json fit all                  # 移動畫面，讓命中落在節拍上
python -m aov.scene.film_edit raw/raw.json mark cut:4-chase use=slide ease=overshoot
python -m aov.scene.film_edit raw/raw.json sfx boom 6.4             # 在影片的這一秒加入音效
python -m aov.scene.film_edit raw/raw.json mix game=0.6 mute=sfx    # 各層音量
```

單獨執行 `python -m aov.scene.film_edit` 會列出所有指令。

### 用影片剪輯

沒有回放也可以使用螢幕錄影，但不會有血條、霧和 3D 鏡頭。

```sh
python -m aov.scene.film_edit video my-film a.mp4 b.mp4@12-20       # b.mp4 只取第 12 到 20 秒
python -m aov.scene.film_post all my-film/raw/raw.json film.mp4 --size 1280x720
```

## 遊戲更新之後

```sh
python -m aov.update --sound
```

之前用 `--all` 的話，這次也用 `--all`。新檔案會覆蓋舊檔案。對戰只能在錄製它的版本上重跑，所以**更新之前**，請先從每一場想保留的對戰匯出至少一段，它的紀錄就會留下來。指令也會告訴你還有幾場從未跑過。

想同時保留舊版，就加上 `--keep-old`。新版會有自己的資料夾，使用時寫在指令前面：
`AOV_LAB=~/aov-lab-1.65.1.2 python -m aov.scene.export_match ...`

這個流程已經從空資料夾重建過 1.64.1.14。目前還沒有更新的版本可以實際測試。

## 遇到問題

| 看到什麼 | 可能原因 | 怎麼做 |
| --- | --- | --- |
| `no phone` 或 `phone did not answer` | 傳輸線或 USB 授權 | 執行 `adb devices`，在手機上按允許 |
| `several phones, set ANDROID_SERIAL to one of: ...` | 有多支手機或模擬器都裝了遊戲 | 在程式的**對局**畫面選一支；用指令時，把 `ANDROID_SERIAL` 設成列出的其中一個名稱 |
| Windows 上程式找不到手機，`adb devices` 也卡住 | TCP 改成了 BBR2，連到 localhost 會卡住 | 改回 CUBIC，或以系統管理員執行 `netsh int ipv4 set global loopbacklargemtu=disable`，再用 `ipv6` 執行一次（他人回報有效，我們沒有試過） |
| `Permission denied (and with root: ...)` | 這支手機不讓 adb 讀取遊戲資料夾 | 這類手機必須 root 才能取得；請回報手機型號 |
| `is not in the local mirror or the game directory` | 缺少模型 | 加上 `--fetch` |
| Blender 裡沒有特效 | 沒有允許腳本，或缺少 `.vfx` 資料夾 | 重新開啟並選 Allow Execution，`.vfx` 放在檔案旁邊 |
| 算圖時 Blender 自己關掉，或鏡頭移動時特效跟不上 | 專案是 2026 年 12 月 24 日以前匯出的 | 用 `--overwrite` 重新匯出，再用 AoV > Render video |
| 預覽不順 | 特效每格都要重算，約 0.16 秒 | 正常現象，算圖不會掉格 |
| 英雄看起來很粗糙 | 手機裡這個造型只有 LOD3 | 下載 HD 資源，再用 `--fetch --overwrite` 匯出 |
| `the battle did not start` | 其他版本的對戰，或缺少資料 | 執行 `aov.update`，確認 `AOV_LAB` |
| 更新後出現 `stopped in stage build` | 遊戲改了程式需要的東西 | 上一行會說缺什麼，請看[參與開發](CONTRIBUTING.zh-TW.md#aovupdate-中途停下時) |

## 快問快答

**整場有多大？** 16 分鐘的對戰，LOD3、30 fps：GLB 412 MB、特效 72 MB、聲音 81 MB，匯出花了 16 分鐘。

**重新匯出會蓋掉我改過的計畫檔嗎？** 不會，已經存在的 `.plan.json` 會保留。所以想用 `--eyes` 或 `--slow` 改變舊片段，要先刪掉它的計畫檔。

**可以不要特效或小兵嗎？** 可以：`--no-effects`、`--no-units`。

## 最後確認

執行 `python -m aov.scene.export_match <對戰編號> --at 1:00-1:05`，開啟 `.blend` 後按空白鍵。英雄會動、看得到特效、聽得到聲音，就代表安裝正確。

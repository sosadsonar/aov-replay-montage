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

需要準備：

- Linux 電腦，裝好 Python 3.14、Blender 5.3、`ffmpeg`、`openssl`、`adb`，以及透過 Android Studio 安裝的 Android NDK（`~/Android/Sdk/ndk`）。
- 已 root、開啟 USB 偵錯並裝有遊戲的手機。腳本只讀取，不會更動手機。
- 每個遊戲版本約 5 GB 空間。算圖另計：1,093 張 1080p 圖片用了 2.6 GB。

```sh
git clone https://github.com/sosadsonar/aov-replay-montage && cd aov-replay-montage
python3.14 -m venv ~/aov-lab/venv && source ~/aov-lab/venv/bin/activate
pip install -r requirements.txt
git clone https://github.com/h3x4n1um/AoV-Zstd ~/aov-lab/tools/AoV-Zstd
```

另外從 [ww2ogg](https://github.com/hcs64/ww2ogg) 下載 `packed_codebooks_aoTuV_603.bin`，放到 `~/aov-lab/tools/ww2ogg/`。

接上手機、解鎖螢幕，然後執行：

```sh
python -m aov.update --sound
```

這個指令會複製遊戲資料和你存下的重播，再試跑最新一場的前 60 秒，大約 5 到 7 分鐘。看到 `ready. Use it with: AOV_LAB=...` 就完成了。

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

**直接在 Blender 裡做。** 在 `.blend` 裡替攝影機設關鍵影格，再用 Render Animation。適合自己設計運鏡。想要背景模糊，就在攝影機設定裡開啟 Depth of Field，選一位英雄當對焦物件，F-Stop 先試 0.25，Render > Sampling 設為 64。特效會依照自己的距離模糊。檢視區只能看到大概的效果。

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

## 遊戲更新之後

```sh
python -m aov.update --sound
```

新版本會有自己的資料夾，例如 `~/aov-lab-1.65.1.2`。舊的會留著，因為舊對戰需要舊資料。要用新版，把它寫在指令前面：
`AOV_LAB=~/aov-lab-1.65.1.2 python -m aov.scene.export_match ...`

這個流程已經從空資料夾重建過 1.64.1.14。目前還沒有更新的版本可以實際測試。

## 遇到問題

| 看到什麼 | 可能原因 | 怎麼做 |
| --- | --- | --- |
| `root command failed` 或 `phone did not answer` | 傳輸線、USB 授權或 root | 執行 `adb devices`，在手機上按允許 |
| `is not in the local mirror or the game directory` | 缺少模型 | 加上 `--fetch` |
| Blender 裡沒有特效 | 沒有允許腳本，或缺少 `.vfx` 資料夾 | 重新開啟並選 Allow Execution，`.vfx` 放在檔案旁邊 |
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

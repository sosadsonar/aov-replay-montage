<div align="center">

# aov-replay-montage

**把存在手機裡的《傳說對決》對戰，變成可以自己掌鏡的 3D 場景。**

<img src="docs/images/demo.gif" width="640" alt="一名英雄切入擊殺對手，0.3 倍慢動作">

![Python 3.14](https://img.shields.io/badge/Python-3.14-3776AB) ![Blender 5.3](https://img.shields.io/badge/Blender-5.3-E87D0D) ![Linux](https://img.shields.io/badge/OS-Linux-333333) ![AoV VN 1.64.1](https://img.shields.io/badge/AoV%20VN-1.64.1-7B2D8B)

<a href="README.md">English</a> · <a href="README.vi.md">Tiếng Việt</a> · <b>繁體中文</b>

</div>

> [!IMPORTANT]
> **本頁完全由 AI 翻譯，尚未經過母語人士校對，需要協助。**
> 看到不自然的句子或錯誤的遊戲用語（例如「奧義」、「附魔」），歡迎開 issue 或直接[送出修改](docs/CONTRIBUTING.zh-TW.md#送出修改)。內容有出入時，以英文版為準。
>
> *Needs contributors: this page was translated entirely by AI and has not been reviewed by a native speaker.*

上面這段來自一場真實對戰，沒有側錄螢幕。遊戲本身的戰鬥程式會重跑重播檔，結果可以直接在 Blender 開啟，英雄、造型、特效和聲音都在。鏡頭放哪裡、什麼時候放慢，由你決定。

## 你會得到什麼

| <img src="docs/images/edge.jpg" width="300" alt=""> | <img src="docs/images/fight.jpg" width="300" alt=""> | <img src="docs/images/close.jpg" width="300" alt=""> |
| :---: | :---: | :---: |
| 貼近團戰 | 保留特效 | 從草叢裡取景 |

```
$ python -m aov.scene.export_match 1234567890 --at 3:20-3:35

03m20_clip.blend    用 Blender 開啟：英雄、地圖、特效、聲音、預設鏡頭
03m20_clip.flac     這一段的聲音
```

## 同一次擊殺，四個鏡頭

都是同樣的三秒，只有鏡頭不同。

| <img src="docs/images/view_game.gif" width="400" alt=""> | <img src="docs/images/view_eyes.gif" width="400" alt=""> |
| :---: | :---: |
| 和遊戲一樣從上方看 | 進攻方的第一人稱視角 |
| <img src="docs/images/view_victim.gif" width="400" alt=""> | <img src="docs/images/view_low.gif" width="400" alt=""> |
| 被擊殺者的第一人稱視角 | 貼近地面，背景模糊 |

[這些鏡頭怎麼設定](docs/USER_GUIDE.zh-TW.md#鏡頭慢動作輸出影片)

## 試試看

有視窗程式，也能用指令完成同樣的工作。兩者都需要電腦，以及裝有越南版遊戲的 Android 手機，不需 root。Linux、Windows、macOS 的打包版：[安裝方式](docs/USER_GUIDE.zh-TW.md#使用打包好的程式)。在 Linux 上用指令：先完成[一次性安裝](docs/USER_GUIDE.zh-TW.md#一次性安裝)，接著執行：

```sh
# 從手機複製遊戲資料和重播
python -m aov.update --sound

# 誰在什麼時候擊殺了誰
python -m aov.scene.export_match <對戰編號> --list

# 匯出這一段
python -m aov.scene.export_match <對戰編號> --at 3:20-3:35 --fetch
```

每場對戰第一次匯出時要重跑整場，花的時間比對戰本身稍長。之後一段 15 秒的片段大約一分鐘就好。

## 常見用途

| 你想要 | 在指令加上 |
| --- | --- |
| 某位英雄的所有擊殺 | `--kills Murad --before 7 --after 3` |
| 擊殺前幾秒，用英雄的第一人稱視角 | `--kills Murad --eyes` |
| 找出連殺來剪精華 | `--streaks 2` |
| 把整場匯到其他 3D 軟體 | `--full --one-file --format glb --lod 3` |
| 分軌聲音，自己混音 | `--stems` |

## 運作方式

```mermaid
flowchart LR
    A["手機裡的重播檔"]
    B["遊戲本身的戰鬥程式，在電腦上執行"]
    C["位置、血量、技能、擊殺"]
    D["Blender 場景 + 特效 + 聲音"]
    E["你的影片"]
    A --> B --> C --> D --> E
```

## 使用前先知道

- 目前只測過越南版（`com.garena.game.kgvn` 1.64.1）、一般 5v5 地圖、Linux。**台灣版還沒有人測過**，需要[改幾個地方](docs/CONTRIBUTING.zh-TW.md#其他地區)。
- 匯出的片段可以放心分享：檔案裡沒有玩家名稱、對戰編號，也沒有你電腦上的資料夾名稱。不過 `out/montage` 裡的資料夾是以對戰編號命名。
- GLB 檔放不了特效。需要特效請用 `.blend`。
- 火花不會和遊戲裡每一顆都對上，因為遊戲裡的火花本來就是隨機的。
- 英雄的精細度取決於手機下載了什麼。沒有下載 HD 資源時，部分造型只有低精度模型。
- 對戰只能用錄製當時的遊戲版本重跑。遊戲更新後，請再執行一次 `aov.update`。

## 延伸閱讀

| 頁面 | 內容 |
| --- | --- |
| [使用說明](docs/USER_GUIDE.zh-TW.md) | 安裝、挑片段、鏡頭、輸出影片、排除問題 |
| [參與開發](docs/CONTRIBUTING.zh-TW.md) | 架構、資料格式、支援新版遊戲 |
| [NATIVE_VM](docs/NATIVE_VM.md)、[MONTAGE_EXPORT](docs/MONTAGE_EXPORT.md) | 技術細節與量測數據（英文） |

## 致謝

- [h3x4n1um/AoV-Zstd](https://github.com/h3x4n1um/AoV-Zstd)（GPL-3.0）：解開遊戲資源所需的 Zstandard 字典 `zstd_dict.bin`。本專案沒有附上，請到原處下載。
- [hcs64/ww2ogg](https://github.com/hcs64/ww2ogg)：讀取 Wwise 音訊所需的 `packed_codebooks_aoTuV_603.bin`。
- [Gogh](https://github.com/Gogh-Co/Gogh)（MIT、Apache 2.0）：程式的介面配色。
- [powzix/ooz](https://github.com/powzix/ooz)（GPL-3.0 以上）：解開遊戲 App 內壓縮檔的解碼器。原始碼在 `aov/native/ooz`，並註明修改之處。
- [Unicorn](https://github.com/unicorn-engine/unicorn)（GPL-2.0）、UnityPy、Blender 與 FFmpeg。

## 授權

aov-replay-montage 是自由軟體，採用 [GNU General Public License](LICENSE) 第 3 版或更新版本：可以使用、修改和再散布，但須附上原始碼並沿用相同授權。各版本的變更請見 [CHANGELOG](CHANGELOG.md)。

遊戲、模型與聲音皆屬《傳說對決》發行商所有。除了預覽圖片，本專案不含任何遊戲檔案。這是非商業性質的玩家專案，與 Garena、騰訊無關，只用來回顧和拍攝已經打完的對戰。它不會修改遊戲，也不得用在進行中的對戰。

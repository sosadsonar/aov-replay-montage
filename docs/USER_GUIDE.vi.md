# Hướng dẫn sử dụng

[English](USER_GUIDE.md) · **Tiếng Việt** · [繁體中文](USER_GUIDE.zh-TW.md)

Dành cho người muốn dựng montage từ trận đã lưu trong game. Biết mở terminal và dùng Blender ở mức cơ bản là đủ.

## Cài đặt một lần

### Dùng app đóng gói sẵn

File cài nằm ở trang [Releases](https://github.com/sosadsonar/aov-replay-montage/releases), đã kèm Python và FFmpeg. Bản nào thiếu file macOS là do lúc đó GitHub không còn
máy Mac trống để build: file sẽ được thêm sau, hoặc bạn chạy từ [mã nguồn](#chạy-từ-mã-nguồn).

| Hệ điều hành | File | Mở lần đầu |
| --- | --- | --- |
| Linux (glibc 2.34 trở lên) | `.AppImage` | cấp quyền chạy rồi mở. Cần `libva2 libva-drm2 libva-x11-2 libxcb-cursor0`, đa số bản desktop có sẵn |
| Windows 10, 11 | `.exe` | bộ cài chưa có chữ ký: bấm **More info**, rồi **Run anyway** |
| macOS 15, chip Apple, đang thử nghiệm | `.dmg` | kéo vào Applications, mở một lần, rồi cho phép trong System Settings > Privacy & Security |

Mở **Cài đặt > Ứng dụng**: *adb* và *bảng giải nén* bấm là tải về, còn Blender và Unreal Engine có bộ cài riêng. Sau đó cắm điện thoại, bật gỡ lỗi USB và bấm
**Chép file game từ điện thoại** ở màn đầu tiên. Không cần root, nhưng máy tính cần có mạng. Trên Windows và macOS mới thử mở app, chưa thử làm trọn một phim.

Các lệnh trong trang này cũng dùng được với app: `./AoV-Montage-….AppImage aov.update --matches`, trên Windows là `aov.cmd aov.update --matches` trong
`%LOCALAPPDATA%\Programs\AoV Montage`.

### Chạy từ mã nguồn

Cần có:

- PC có Python 3.14, Blender 5.3, `ffmpeg`, `adb` và trình biên dịch C++ (`g++` hoặc `clang++`; trên macOS chạy `xcode-select --install`). Mới làm trọn phim trên Linux.
- Điện thoại Android có cài game, bật gỡ lỗi USB, không cần root. Script chỉ đọc, không sửa gì trên điện thoại.
- Khoảng 5 GB trống cho mỗi phiên bản game. Ảnh render tính riêng: 1.093 khung 1080p chiếm 2,6 GB.

```sh
git clone https://github.com/sosadsonar/aov-replay-montage && cd aov-replay-montage
python3.14 -m venv ~/aov-lab/venv && source ~/aov-lab/venv/bin/activate
pip install -r requirements.txt
python -m aov.core.tools --get tables
```

Dòng cuối tải `zstd_dict.bin` từ [AoV-Zstd](https://github.com/h3x4n1um/AoV-Zstd) và `packed_codebooks_aoTuV_603.bin` từ
[ww2ogg](https://github.com/hcs64/ww2ogg) vào `~/aov-lab/tools/`. Chạy `python -m aov.core.tools` để xem còn thiếu gì.

Cắm điện thoại, mở khóa màn hình, rồi chạy:

```sh
python -m aov.update --sound
```

Lệnh này chép dữ liệu game và các trận trong mục xem lại, sau đó chạy thử 60 giây đầu của trận mới nhất. Mất khoảng 5 đến 7 phút.
Thấy dòng `ready. Use it with: AOV_LAB=...` là xong.

Mọi thứ nằm trong `~/aov-lab`, ngoài repo, và không bị chép lại lần hai. Thay `--sound` bằng `--all` thì lấy luôn toàn bộ model (tổng cộng khoảng 7 GB),
sau đó dựng cảnh nào cũng không cần cắm điện thoại nữa.

Chỉ lấy trận mới: `python -m aov.update --matches`. Mất vài giây.

File được lấy từ đâu: model và âm thanh đọc từ thư mục của game trên điện thoại, code và bảng dữ liệu giải nén từ app đã cài, còn số ít file mà bản vá của game
đã đổi thì tải từ máy chủ của game (khoảng 10 MB). Mới thử với một điện thoại; hãng khác có thể chặn adb chặt hơn.

Muốn tự build bản cài, kể cả trên macOS: xem [CONTRIBUTING](CONTRIBUTING.vi.md#đóng-gói-để-tải-về).

## Xuất một đoạn

Mã trận là tên file `.abc` trong `~/aov-lab/input/RecentRecords/`.

1. Xem trận có gì:

   ```sh
   python -m aov.scene.export_match 1234567890 --list
   ```

   Lần đầu của mỗi trận chờ hơi lâu: trận 16 phút mất khoảng 18 phút. Máy giữ lại kết quả, lần sau có ngay.

2. Xuất:

   ```sh
   python -m aov.scene.export_match 1234567890 --at 3:20-3:35 --fetch
   ```

   `--fetch` cho phép lấy model còn thiếu từ điện thoại. Đủ model rồi thì bỏ đi và không cần cắm máy.

3. Mở `~/aov-lab/out/montage/1234567890/03m20_clip.blend`. Blender hỏi về script thì chọn **Allow Execution**, không thì hiệu ứng
   không hiện. Bấm Space để xem.

Kết quả: tướng, lính, map, hiệu ứng, tiếng và một camera gợi ý. Thư mục `03m20_clip.vfx` phải nằm cạnh file `.blend`; chuyển đi đâu
thì mang cả hai.

## Chọn đoạn nào

| Muốn | Thêm |
| --- | --- |
| Một khoảng thời gian | `--at 3:20-3:35`, lặp lại được |
| Quanh một thời điểm | `--at 500 --before 7 --after 3` |
| Mọi mạng của một tướng, hoặc cả đội | `--kills Murad`, `--kills team1` |
| Mọi lần chết | `--deaths`, `--deaths Raz` |
| Chuỗi hạ gục | `--streaks 2` |
| Cả trận, cắt mỗi 60 giây | `--full --part 60` |
| Cả trận trong một file | `--full --one-file` |

## Chọn chất lượng và định dạng

| Muốn | Thêm |
| --- | --- |
| Model đẹp nhất (mặc định) | `--lod show` |
| Nhẹ máy hơn | `--lod 1`, `2` hoặc `3`; 3 là thô nhất |
| Dùng ở phần mềm khác | `--format glb`, hoặc `--format blend glb` để có cả hai |
| Loại file tiếng | `--audio flac`, `wav`, `ogg`, `m4a`, `mp3`, `none` |
| Tách tiếng để tự trộn | `--stems`: tướng chính, tướng khác, giọng nói, bình luận viên |
| Nghe như đang chơi tướng nào | `--focus Murad` |
| Vòng màu dưới chân để phân biệt đội | `--markers`; vòng này do mình thêm, game không có |

Tướng nào thiếu model mức đã chọn sẽ dùng mức gần nhất, lệnh in ra tên model từng tướng. Muốn có bản đẹp hơn: vào game tải gói tài
nguyên HD, rồi chạy lại `python -m aov.update` và xuất với `--fetch --overwrite`.

## Đặt camera, quay chậm, xuất video

**Cách 1, làm trong Blender.** Đặt keyframe cho camera trong `.blend`, lưu lại, bấm N trong khung 3D rồi chọn AoV > Render video (hoặc Ctrl + F12).
Hợp với cảnh tự dàn dựng. Video có tiếng nằm cạnh project, tên `<tên>.video.mp4`; trong lúc chờ vẫn dùng Blender được. Đừng dùng
Render > Render Animation: ở đó hiệu ứng đứng yên.
Muốn mờ nền thì bật Depth of Field trong phần cài đặt camera, chọn một tướng làm vật lấy nét, thử F-Stop 0,25 trước và đặt
Render > Sampling là 64. Hiệu ứng mờ theo khoảng cách của chính nó. Khung nhìn chỉ cho xem trước gần đúng.

**Góc nhìn thứ nhất.** Tướng nào cũng có sẵn một camera ở đầu, tên kiểu `Murad eyes`. Chọn nó rồi bấm Ctrl + Numpad 0 để nhìn qua mắt
tướng. Muốn đổi camera giữa video thì đặt marker trên timeline rồi dùng Marker > Bind Camera to Markers. Thêm `--eyes` lúc xuất thì camera
gợi ý tự làm việc này: 2,5 giây trước cú hạ gục, nó nhìn bằng mắt tướng đang theo dõi và giữ địch trong khung, sau đó cắt ra ngoài. Lúc
đánh giáp lá cà, thân người khác có thể che ống kính; tướng đã chết thì không thấy gì. Bầu trời là do mình thêm, game không có.

**Cách 2, dùng file kế hoạch.** Cần xuất kèm `--format blend glb`. Sửa `03m20_clip.plan.json`:

- `speed`: các cặp [giây trong trận, tốc độ]. `[204.5, 0.3]` là chạy 0,3 lần từ giây 204,5.
- `camera`: mỗi mốc có `at` (giây), `on` (tên tướng cần nhìn), `yaw`, `pitch`, `distance`, `fov`. Thêm `"cut": true` để cắt cảnh thay vì lướt.
- Mốc có `"eyes": "Murad"` sẽ nhìn từ đầu tướng đó, hướng về các tướng trong `on`; không có `on` thì nhìn thẳng.
- Muốn mờ nền: thêm `"fstop": 0.25` vào mốc camera (số càng nhỏ càng mờ) và đặt `"samples": 64`. Điểm đang nhìn vẫn nét;
  `"focus": 12` dời mặt nét ra cách camera 12 đơn vị. Mỗi khung lâu gấp ba đến bốn lần.

Rồi chạy trong thư mục repo:

```sh
C=~/aov-lab/out/montage/1234567890/03m20_clip
blender --background --factory-startup --python blender/render_clip.py -- $C.glb $C.plan.json $C.pictures
python -m aov.scene.match_sound 1234567890 $C.slow.flac --start 200 --seconds 15 --focus N --times $C.pictures/times.json
ffmpeg -framerate 60 -i $C.pictures/%05d.png -i $C.slow.flac -c:v libx264 -crf 17 -pix_fmt yuv420p -c:a aac -b:a 256k $C.mp4
```

`--start` là giây bắt đầu đoạn, `--focus N` là mã tướng (có trong `clips.json`), `-framerate` phải bằng `fps` trong kế hoạch. Tiếng tự co giãn
theo đoạn quay chậm. Xem thử vài khung trước khi render hết: thêm `--only 0,200,400`. Có thể mở hai terminal, một bên `--part 0/2`,
một bên `--part 1/2`; 1.093 khung 1080p mất khoảng 20 phút theo cách này.

## Dựng phim theo kịch bản

Dùng khi muốn ghép nhiều đoạn thành một phim có mở đầu, cao trào và kết. Mỗi cảnh phải có lý do để tồn tại; kịch bản ghi lý do đó cạnh góc máy.

1. Xuất các đoạn cần dùng, kèm `--format glb`.
2. Lấy kịch bản mẫu 42 giây, 15 cảnh: `python -m aov.scene.film_script --new story.json`.
3. Mở `story.json`, điền tên tướng vào `cast`, thư mục chứa các đoạn vào `folder`, rồi điền `clip`, `span` (giây trong trận) và `hits` cho từng cảnh.
4. Đọc lại dưới dạng bảng: `python -m aov.scene.film_script story.json`. Dòng có dấu `!` là chỗ cần sửa.
5. Xem nháp: `python -m aov.scene.film story.json draft`. Mỗi cảnh có một ảnh tổng hợp trong `story.draft/`.
6. Kiểm tra nhịp và góc máy: `python -m aov.scene.film_check story.json`. Dòng có `!!` là chỗ lệch quy tắc, kèm số đo; sửa hay giữ là tùy bạn.
7. Dựng thật: thay `draft` bằng `render`, xong thì `finish phim.mp4`. Dừng giữa chừng rồi chạy lại vẫn tiếp tục từ chỗ cũ.
8. Muốn chỉnh sửa tiếp thì chạy thêm `cut phim.mov`: file nặng hơn nhiều nhưng nét hơn (ProRes). Để đăng thì dùng `.mp4`.

Mỗi cảnh chọn một góc máy có sẵn bằng `use`. Góc được tính theo đường nối hai tướng nên dùng lại được ở trận khác:

| Tên | Dùng khi |
| --- | --- |
| `hero_low` | giới thiệu một tướng, máy thấp, nền mờ |
| `danger_behind` | nét chuyển từ tướng chính sang kẻ địch phía sau |
| `hunter_eyes`, `prey_eyes` | ngôi thứ nhất: kẻ săn (góc nhìn hẹp dần), người bị săn (góc nhìn nở rộng và nghiêng) |
| `game_view` | cho biết ai đứng đâu |
| `last_breath` | thời gian gần như dừng, màu rút đi |
| `strike`, `over_shoulder` | cú hạ gục nhìn từ bên cạnh, hoặc từ sau lưng tướng chính |
| `closing_eyes` | nhìn bằng mắt người bị hạ, mí mắt khép lại |
| `rise_away` | rời trận đấu, máy lên cao |
| `top_down`, `top_dive`, `top_rise` | nhìn thẳng từ trên xuống giao tranh, lao xuống, hoặc bay lên rời khỏi đó |
| `stage` | tướng đứng một mình trong một bức tranh |

Đổi vài con số của góc có sẵn bằng `set`: `"set": {"fov": [80, 50], "yaw": 20}` (danh sách là giá trị cho từng mốc). `beats` là độ dài tính bằng
phách, `hit_beat` dời điểm bắt đầu để cú đánh rơi đúng phách. Cảnh có `painting` cần ảnh nền và ảnh độ sâu của bạn (trắng là gần, đen là xa); bỏ
những cảnh đó đi thì phim vẫn dựng được. Nhạc do chương trình tự tạo; đặt `"score": false` nếu muốn tự lồng nhạc.

### Hình chân thực hơn với Unreal Engine 5

Cùng kịch bản đó có thể render bằng Unreal Engine 5: ánh sáng dội qua lại, sương bắt nắng, mặt sông phản chiếu cảnh vật hai bên. Bạn cần
Unreal Engine 5 (đã thử với bản 5.9 trên Linux) và Blender. Thêm hai dòng vào `story.json`:

```json
{
  "engine": "unreal",
  "unreal": "/path/to/Linux_Unreal_Engine_5"
}
```

Sau đó vẫn dùng `draft`, `render`, `finish` như trên, không phải mở Unreal. Lần chạy đầu lâu hơn hẳn những lần sau, vì toàn bộ ảnh và vật liệu
phải được đưa vào dự án một lần, trong `story.unreal/`. Bạn có thể mở dự án này bằng Unreal để xem.

Ánh sáng của từng cảnh nằm trong `"unreal": {...}` của cảnh đó: `sun_side` (0 là nắng từ sau máy, 180 là máy nhìn về phía nắng), `sun_height`, `fog`,
`wet`, `exposure`. Danh sách đầy đủ ở `LOOK` trong `unreal/film_in_unreal.py`. `"spark"` cho một đốm sáng bay qua cảnh, `"bodies": false` chỉ hiện bản đồ, không có ai.

### Hình thô để tự dựng

`film raw` render từng cảnh ở tốc độ đều, không làm mờ, không rung, không zoom, không thanh máu hay sương, dư nửa giây ở hai đầu. Bạn có thể đưa các file
ProRes này vào Premiere hoặc After Effects, hoặc để script làm tiếp:

```sh
python -m aov.scene.film story.json raw raw               # raw/<cảnh>.mov, .wav, raw.json
python -m aov.scene.film_post dress raw/raw.json          # thanh máu, sương, màu
python -m aov.scene.film_post plan raw/dressed.json       # keyframe cho chỗ cắt và cú trúng, trong raw/edit.json
python -m aov.scene.film_post cut raw/edit.json film.mp4  # phim kèm âm thanh của game
```

`plan` và `cut` dùng công cụ keyframe của [skill-builder](https://github.com/sosadsonar/skill-builder). Hãy clone về `~/skill-builder`, hoặc ghi thư mục
của nó vào biến `AOV_SKILL`. Muốn đổi một mốc thì sửa `edit.json` rồi chạy lại `cut`, không cần Unreal. Các tùy chọn sau ghi vào `story.json`:

```json
{
  "bars": {"when": [[801.2, 806.3]], "who": "all"},
  "fog": true,
  "sight": "ours",
  "music": {"file": "song.flac", "from": 12, "game": 0.6}
}
```

- `bars` vẽ thanh máu như trong game. Thời gian tính bằng giây của trận; `who` là `all`, `ours`, `theirs` hoặc danh sách tên. Ghi `true` là mọi tướng, suốt phim.
  `python -m aov.scene.health_bars story.json bars` xuất riêng lớp thanh máu nền trong suốt để bạn đặt lên bản dựng của mình.
- `fog` phủ sương lên những gì ở xa đội bạn. Khi nhìn qua mắt tướng (`"eyes"` trong camera), phía xa chỉ còn bóng người.
- `sight` đặt là `ours` thì những đối thủ mà đội bạn không nhìn thấy lúc đó sẽ không có trong hình. Trận phải được chạy lại bằng phiên bản này.
- `music` là bài nhạc của bạn, ở đây lấy từ giây thứ 12. Ghi các chỗ quan trọng trong nhạc bằng `"marks": [{"at": 12.4, "kind": "drop"}]` (giây của phim;
  script không tự dò beat). `{"match": 806.7, "use": "speed_ramp"}` yêu cầu đúng kỹ thuật đó cho cú trúng ở giây ấy của trận.
- `"strikes": true` trong một cảnh đánh dấu cả những đòn mất nhiều máu, không chỉ lúc hạ gục.

Mọi việc trên cũng làm được bằng chuột: `python -m aov.studio` (cần PySide6, xem `requirements.txt`) mở một cửa sổ đi từ trận đấu tới phim hoàn chỉnh. Bạn chọn
pha giao tranh, chỉnh camera trong 3D, render, dựng theo nhạc rồi bấm **Xuất phim** ngay trên timeline. Timeline dùng được ngay khi chưa render, bằng hình nhẹ. Bấm `M` theo nhạc để đặt
beat, sau đó bấm vào cú đánh hoặc điểm cắt để chọn hiệu ứng. App tự lưu mọi thay
đổi vào file project `<tên>.aovm`. Muốn làm tiếp, bấm **Project** ở màn đầu, hoặc chạy `python -m aov.studio my-film.aovm`; `story.json` cũng mở được. Giữ lại
các thư mục nằm cạnh file vì ảnh đã render ở trong đó. Nhạc và video vẫn nằm ở chỗ cũ, đừng di chuyển chúng.

Trên bản đồ ở màn **Pha giao tranh**, vòng tròn càng to và càng sáng thì pha đó đánh càng dữ. Trận có nhiều pha thì các pha nhỏ thu lại thành chấm, rê chuột vào để xem số. Tích một hoặc nhiều pha rồi bấm **Đặt góc máy**. App báo dựng cảnh 3D mất bao lâu; trong lúc chờ bạn vẫn xem được các
cảnh, và cảnh bạn đang xem được dựng trước. Chọn cả trận thì rất nặng: 45 pha thành phim chín phút, render hơn một ngày.

Ở màn **Cảnh quay**, dải phía trên là cả pha giao tranh: mỗi chiêu một hàng, từ dưới lên là phép bổ trợ (+), đánh thường (0), rồi chiêu 1, 2 và chiêu cuối (3), mạng hạ gục màu đỏ. Chấm càng to thì lấy càng nhiều máu.
Tướng chính có màu nhấn, phe bạn màu sáng, phe kia màu xám. Nút ba gạch giải thích các ký hiệu này và cho bật tắt đánh thường, phép bổ trợ hay các tướng khác. Bấm vào dải để xem bất kỳ lúc nào,
hoặc kéo trên dải cảnh bên dưới. Phím mũi tên đi từng khung hình, giữ Shift thì đi mười khung, Space chạy từ đó đến hết phim. Phím `L` hoặc nút hai mũi tên chỉ lặp lại cảnh này.
Kéo hai tay nắm của một cảnh để cảnh dài ra hoặc ngắn lại.

Phim mới đã có sẵn các cảnh dùng được. App đọc xem ai ra chiêu, ai trúng đòn, ai bị hạ, cắt ngay trước các cú đánh, bỏ những đoạn không có gì xảy ra và tìm chỗ đặt máy không bị cỏ, đá,
quái hay tướng khác che. Nút **Tự chọn cảnh** cho bạn chọn nhịp (nhanh, vừa, chậm) hoặc **Thử phương án khác**; Ctrl+Z lấy lại bản đang có. Dùng lệnh: thêm `--pace quick --variant 2` vào `film_shots`.

Bạn cũng có thể tự chọn từng cảnh:

- **Quay đoạn nào**: kéo ngang trên dải phía trên (hoặc bấm `B` ở chỗ bắt đầu, `N` ở chỗ kết thúc), rồi bấm **Quay … giây này** hoặc `Enter`. App tìm góc máy đầu tiên và đặt cảnh vào đúng chỗ theo
  thời gian. `Esc` để bỏ đoạn đã chọn.
- **Quay ai**: bấm vào mặt tướng phía trên các góc máy. Góc và kiểu di chuyển giữ nguyên.
- **Góc nào**: bấm một ô, hoặc bấm **So 9 góc** (`G`) để xem cả chín góc to và cùng chạy ở một thời điểm rồi chọn.
- **Chỉnh tay**: kéo trên khung hình để xoay quanh tướng, lăn chuột để lại gần hoặc ra xa. Ở góc nhìn thứ nhất thì kéo để quay đầu. Các thanh kéo nằm ở thẻ **Tinh chỉnh**.

Khi có gì che hoặc hai cảnh liền nhau trông giống nhau, dòng chữ trên dải cảnh báo cho bạn, kèm nút sửa. Bản đồ nhỏ ở góc khung hình cho thấy tướng và máy quay nhìn từ trên xuống, bấm vào để tự vẽ
đường máy. Ngay trên dải cảnh có nút cắt cảnh tại kim, gộp và xoá cảnh. Ctrl+Z hoàn tác được tất cả.

Thẻ **Di chuyển** có sẵn 29 mẫu, mỗi mẫu có ảnh chụp từ chính cảnh của bạn. Rê chuột vào mẫu nào thì khung hình lớn chạy thử mẫu đó một lượt, bấm mới áp dụng.
Mẫu hợp với góc máy này xếp trước. Ô mờ là mẫu chưa dùng được, rê chuột để xem lý do. Sau đó chỉnh nhiều hay ít và **Đổi chiều** nếu mẫu có hai chiều.

Mỗi mẫu có hình vẽ nhỏ cho thấy **chỗ đặt máy**: hình quạt màu cam là máy và vùng nó thấy, đường đứt là đường máy đi, chấm trắng là tướng. Khi rê chuột, hình này hiện lớn ở
góc khung hình, nhìn từ trên và từ bên, kèm tiêu cự (mm), khoảng cách và độ cao. Dưới danh sách mẫu có dòng **Đặt máy** ghi cùng các số đó cho cảnh đang dùng.

- **Dừng thời gian**: kéo kim tới cú đánh rồi bấm nút này trên dải cảnh. Mọi thứ đứng lại, máy bay vòng quanh, rồi trận chạy tiếp. App thêm một cảnh cho đoạn đứng lại, kéo dài
  hay thu ngắn được; muốn bỏ thì xoá cảnh đó hoặc bấm **Gộp với cảnh sau** ở cảnh trước nó.
- **Khớp hình cảnh trước**: tướng mở cảnh to bằng và đứng đúng chỗ tướng ở cuối cảnh trước, nên chỗ cắt trông liền mạch. Sửa cảnh trước thì cảnh này tự khớp theo.
- **Đổi nét**: nét ở tướng rồi chuyển sang người đứng gần hoặc xa hơn. Trong hình phải có người như vậy.

Ở màn **Render**, dòng phía trên danh sách áp dụng cho các cảnh bạn đã tick. Chưa tick cảnh nào thì áp dụng cho cả phim. Muốn riêng vài cảnh chạy 120 fps thì tick các cảnh đó rồi chọn 120;
giữ `Ctrl` và bấm để chọn thêm, giữ `Shift` để chọn cả đoạn. Nút **Render** bên cạnh cũng chỉ render các cảnh đã tick.

**Khung hình trên giây** có Tự động, 30, 60 và 120. **Tự động** render các cú hạ gục ở 120 fps để làm chậm vẫn mượt, các cảnh khác theo fps của phim. Gấp đôi fps thì render lâu gấp đôi.
Dùng lệnh: `python -m aov.scene.film story.json fps 60`, thêm tên cảnh để chỉ đổi cảnh đó.

Render cần nhiều RAM, nên đóng bớt ứng dụng khác khi máy báo còn ít. Nếu hết RAM giữa chừng, chỉ việc render dừng lại, app vẫn mở. Bấm Render lần nữa là chạy tiếp, các cảnh đã xong vẫn còn.
Muốn tự chỉnh sâu hơn, mở cảnh trong Unreal hoặc Blender ở mục **Chỉnh nâng cao**.

Trong **Timeline**, bấm vào chỗ cắt hoặc cú đánh để chọn hiệu ứng. Các ô hiện hiệu ứng trên chính phim của bạn: chưa render thì dùng hình nhẹ, render rồi thì dùng hình đã render.
Rê chuột vào ô nào thì khung hình lớn chạy thử hiệu ứng đó ngay tại chỗ, bấm mới áp dụng. Không kiểu nào bị khóa, góc máy nào cũng thử được. Các đường cong ở mục **Easing** cũng xem
thử như vậy, có cả 30 kiểu của [easings.net](https://easings.net). Với hiệu ứng đổi thời gian, Back, Elastic và Bounce làm phim chạy lùi một thoáng.

- **Hòa cảnh, biến hình, tối dần, gạt ngang, smash cut, đứng hình, tua ngược**: app không tự chọn, bạn bấm mới có. Biến hình chỉ đẹp khi hai hình gần giống nhau, ví dụ sau khi
  **Khớp hình cảnh trước**.
- **Smash cut**: tiếng lặng dần trước chỗ cắt rồi cảnh mới đập vào. Hợp nhất khi đi từ cảnh lặng sang giao tranh.
- **Jump cut**: đặt kim ở chỗ muốn thời gian nhảy rồi bấm `Shift+J`. Góc máy giữ nguyên, phim bỏ bớt 0,4 giây. Bấm vào chỗ cắt đó để chỉnh bỏ nhiều hay ít.
- **Tốc độ phát** chọn được từ 0,25× tới 4×. **Full, Half, Quarter** là độ phân giải khi xem trước, càng nhỏ càng nhẹ RAM. Phim xuất ra luôn đủ độ phân giải.

Cũng ở đó, bấm vào chỗ cắt rồi kéo **Tiếng lệch**. Kéo sang trái thì nghe cảnh sau trước khi thấy hình (J-cut), sang phải thì tiếng cảnh trước còn vang trên hình mới (L-cut).
Dùng lệnh: `python -m aov.scene.film_edit raw/raw.json mark cut:<cảnh> sound=-0.4`.

**Cài đặt** (nút ở góc trên bên phải) có ba mục: **Giao diện**, **Phím tắt** và **Ứng dụng** (ngôn ngữ, chạy thử khi rê chuột, thư mục dữ liệu).

**Giao diện** có 1.285 bảng màu, phần lớn từ [Gogh](https://gogh.website/). Rê chuột vào bảng nào thì cả app đổi màu theo,
bấm để giữ. Bảng nào cũng đổi được màu nhấn. Muốn đổi từng màu, viết file `~/aov-lab/out/studio/colours.json`, ví dụ `{"rules": {"accent": "blue", "back": "#101418"}}`; lệnh
`python -m aov.studio.colours` liệt kê các tên.

Ở mục **Phím tắt**, bấm vào phím muốn đổi rồi nhấn phím mới; nếu phím đó đang dùng cho việc khác thì hai việc đổi phím cho nhau. Mặc định theo After Effects:
`Page Up` và `Page Down` đi từng khung hình, `J` và `K` nhảy tới marker trước và sau, `Ctrl+Shift+D` cắt tại kim, `=` và `-` phóng to, thu nhỏ timeline, `Ctrl+M` mở phần xuất phim.
Rê chuột vào nút nào cũng thấy phím của nút đó.

**Velocity**, kiểu chạy chậm rồi vọt nhanh đúng nhịp, nằm ở màn **Timeline**: bấm vào một cảnh, đổi tốc độ sang Velocity, rồi kéo các thanh đoạn chậm, vọt trong bao lâu,
phóng vào, rung, nhòe. Gõ nhịp bằng `M` trước thì các lần vọt sẽ theo nhịp. Kiểu này hợp với cảnh từ trên cao. Dùng lệnh:
`python -m aov.scene.film_edit raw/raw.json velocity all`.

Cắm điện thoại lúc nào cũng được, kể cả khi app đang mở: app báo có bao nhiêu replay mới, bấm **Chép về máy** để lấy.
Ảnh tướng cũng được chép theo từ game trên điện thoại. Game chỉ giữ ảnh đã từng hiện, nên muốn có ảnh lớn của trang phục nào thì mở trang phục đó trong game một lần rồi chép lại. Khi chưa có, app hiện ảnh gốc của tướng.
Muốn biết còn thiếu gì, chạy `python -m aov.tables.pictures --missing`: lệnh in tên từng trang phục chưa có icon, nhãn bậc hoặc ảnh lớn. Thêm `--server` thì icon và nhãn còn thiếu được tải từ máy chủ của game. Ảnh lớn vẫn lấy từ điện thoại, hoặc từ bộ tranh trang phục trên máy.
Vừa chơi xong một trận mà vẫn cắm cáp thì bấm **Kiểm tra lại**. Nếu app nhắc cho phép gỡ lỗi USB, hãy bấm đồng ý trên điện thoại.

Muốn chọn câu tướng nói khi hạ gục, chạy `python -m aov.scene.voice_page story.json`. Một trang mở ra trên máy bạn để nghe và chọn. Làm video cho điện thoại
thì `python -m aov.scene.film_upright story.json` tạo `story-9x16.json`, cùng các cảnh đó với camera đặt lại cho khung dọc. Render file này như bình thường.

### Để script đề xuất cảnh quay

Các mạng hạ gục liền nhau được gom thành một pha giao tranh có đánh số, kèm số người mỗi bên (1v1, 4v3). Các pha không ai chết nằm cuối. Chọn một số để có kịch bản ban đầu:

```sh
python -m aov.scene.export_match <match> --list                     # các mạng hạ gục, rồi các pha kèm số
python -m aov.scene.export_match <match> --fights 4 --format glb    # cảnh 3D của pha số 4
python -m aov.scene.film_shots <match> 4 -o story.json              # các cảnh hợp với pha này
python -m aov.scene.film story.json status                          # cảnh nào đã render, cảnh nào vừa bị sửa
```

### Đổi thứ tự, độ dài và âm thanh

Các lệnh này làm trên hình thô nên không phải render lại bằng Unreal. Chúng ghi vào `story.json`; sau đó chạy `plan` và `cut` như trên.

```sh
python -m aov.scene.film_edit raw/raw.json show                     # các đoạn, marker, độ lệch so với beat
python -m aov.scene.film_edit raw/raw.json split 3-duel 1.2         # cắt đôi sau 1,2 giây
python -m aov.scene.film_edit raw/raw.json jump 3-duel 1.2 0.4      # jump cut: bỏ 0,4 giây kể từ giây 1,2
python -m aov.scene.film_edit raw/raw.json trim 3-duel 0.2 1.5      # từ giây 0,2, dài 1,5 giây
python -m aov.scene.film_edit raw/raw.json move 5-kill 1            # lên đầu phim
python -m aov.scene.film_edit raw/raw.json music song.mp3 12        # nhạc của bạn, từ giây 12
python -m aov.scene.film_edit raw/raw.json beats 12.4 12.9 13.4     # beat, tính bằng giây của bài nhạc
python -m aov.scene.film_edit raw/raw.json fit all                  # trượt hình cho cú trúng rơi đúng beat
python -m aov.scene.film_edit raw/raw.json mark cut:4-chase use=slide ease=overshoot
python -m aov.scene.film_edit raw/raw.json sfx boom 6.4             # một âm thanh tại giây đó của phim
python -m aov.scene.film_edit raw/raw.json mix game=0.6 mute=sfx    # âm lượng từng lớp
```

Chạy `python -m aov.scene.film_edit` không kèm gì để xem mọi lệnh.

### Dựng phim từ video

Bạn cũng có thể dùng video quay màn hình, không cần replay. Khi đó không có thanh máu, sương và camera 3D.

```sh
python -m aov.scene.film_edit video my-film a.mp4 b.mp4@12-20       # b.mp4 chỉ lấy từ giây 12 đến 20
python -m aov.scene.film_post all my-film/raw/raw.json film.mp4 --size 1280x720
```

## Khi game cập nhật

```sh
python -m aov.update --sound
```

Trước đây dùng `--all` thì giờ cũng dùng `--all`. File mới ghi đè lên file cũ. Trận chỉ chạy được trên phiên bản đã ghi ra nó, nên hãy xuất ít nhất
một đoạn của mỗi trận bạn muốn giữ **trước khi** cập nhật; bản ghi của trận sẽ được lưu lại. Lệnh này cũng báo có bao nhiêu trận chưa từng chạy.

Muốn giữ cả bản cũ thì thêm `--keep-old`. Bản mới sẽ có thư mục riêng, dùng bằng cách đặt trước lệnh:
`AOV_LAB=~/aov-lab-1.65.1.2 python -m aov.scene.export_match ...`

Quy trình này đã chạy trọn từ thư mục trống với bản 1.64.1.14. Chưa có bản game mới nào để thử thật.

## Gặp lỗi

| Thấy gì | Thường là do | Làm gì |
| --- | --- | --- |
| `no phone` hoặc `phone did not answer` | chưa cắm hoặc chưa cấp quyền USB | chạy `adb devices`, bấm cho phép trên điện thoại |
| `several phones, set ANDROID_SERIAL to one of: ...` | có hơn một điện thoại hoặc giả lập cài game | trong app thì chọn máy ở màn **Trận đấu**; chạy lệnh thì đặt `ANDROID_SERIAL` bằng một trong các tên được liệt kê |
| Trên Windows app không thấy điện thoại, `adb devices` cũng treo | TCP đã chuyển sang BBR2, kết nối tới localhost bị treo | chuyển lại CUBIC, hoặc mở cmd bằng quyền admin, chạy `netsh int ipv4 set global loopbacklargemtu=disable` rồi chạy lại với `ipv6` (nhiều người báo là được, chúng tôi chưa thử) |
| `Permission denied (and with root: ...)` | điện thoại này chặn adb đọc thư mục game | máy như vậy thì phải root mới lấy được; hãy báo cho chúng tôi tên máy |
| `is not in the local mirror or the game directory` | thiếu model | thêm `--fetch` |
| Mở `.blend` không có hiệu ứng | chưa cho chạy script, hoặc thiếu thư mục `.vfx` | mở lại, chọn Allow Execution; đặt `.vfx` cạnh file |
| Blender tự tắt khi render, hoặc hiệu ứng chạy sau tướng khi camera di chuyển | project xuất trước ngày 24/12/2026 | xuất lại với `--overwrite`, rồi dùng AoV > Render video |
| Xem trước bị giật | hiệu ứng tính lại từng khung, khoảng 0,16 giây mỗi khung | bình thường; bản render không mất khung |
| Tướng trông thô | máy chỉ có LOD3 của skin đó | tải gói HD trong game, xuất lại với `--fetch --overwrite` |
| `the battle did not start` | trận của phiên bản khác, hoặc thiếu dữ liệu | chạy `aov.update`, đặt đúng `AOV_LAB` |
| `stopped in stage build` sau khi game cập nhật | game đổi thứ mà code cần | dòng ngay trên nói thiếu gì; xem [hướng dẫn cho dev](CONTRIBUTING.vi.md#khi-aovupdate-dừng-giữa-chừng) |

## Hỏi nhanh

**Cả trận nặng bao nhiêu?** Trận 16 phút ở LOD3, 30 fps: GLB 412 MB, hiệu ứng 72 MB, tiếng 81 MB, xuất trong 16 phút.

**Sửa kế hoạch rồi xuất lại có mất không?** Không. File `.plan.json` đã có thì giữ nguyên. Vì vậy muốn `--eyes` hay `--slow` đổi một clip cũ thì xóa file kế hoạch của clip đó trước.

**Bỏ hiệu ứng hoặc lính được không?** Được: `--no-effects`, `--no-units`.

## Kiểm tra lần cuối

Chạy `python -m aov.scene.export_match <mã trận> --at 1:00-1:05`, mở file `.blend` rồi bấm Space. Thấy tướng di chuyển, có hiệu ứng và nghe
được tiếng là mọi thứ đã cài đúng.

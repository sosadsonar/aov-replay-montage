# Hướng dẫn sử dụng

[English](USER_GUIDE.md) · **Tiếng Việt** · [繁體中文](USER_GUIDE.zh-TW.md)

Dành cho người muốn dựng montage từ trận đã lưu trong game. Biết mở terminal và dùng Blender ở mức cơ bản là đủ.

## Cài đặt một lần

Cần có:

- Máy Linux, Python 3.14, Blender 5.3, `ffmpeg`, `openssl`, `adb`, và Android NDK cài qua Android Studio (`~/Android/Sdk/ndk`).
- Điện thoại đã root, bật gỡ lỗi USB, có cài game. Script chỉ đọc, không sửa gì trên điện thoại.
- Khoảng 5 GB trống cho mỗi phiên bản game. Ảnh render tính riêng: 1.093 khung 1080p chiếm 2,6 GB.

```sh
git clone https://github.com/sosadsonar/aov-replay-montage && cd aov-replay-montage
python3.14 -m venv ~/aov-lab/venv && source ~/aov-lab/venv/bin/activate
pip install -r requirements.txt
git clone https://github.com/h3x4n1um/AoV-Zstd ~/aov-lab/tools/AoV-Zstd
```

Tải thêm `packed_codebooks_aoTuV_603.bin` từ [ww2ogg](https://github.com/hcs64/ww2ogg) và đặt vào `~/aov-lab/tools/ww2ogg/`.

Cắm điện thoại, mở khóa màn hình, rồi chạy:

```sh
python -m aov.update --sound
```

Lệnh này chép dữ liệu game và các trận trong mục xem lại, sau đó chạy thử 60 giây đầu của trận mới nhất. Mất khoảng 5 đến 7 phút.
Thấy dòng `ready. Use it with: AOV_LAB=...` là xong.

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

**Cách 1, làm trong Blender.** Đặt keyframe cho camera trong `.blend` rồi Render Animation. Hợp với cảnh tự dàn dựng.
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

## Khi game cập nhật

```sh
python -m aov.update --sound
```

Nếu là bản mới, script tạo thư mục riêng như `~/aov-lab-1.65.1.2` và giữ nguyên bản cũ, vì trận cũ chỉ chạy đúng với dữ liệu cũ. Dùng bản
mới bằng cách đặt trước lệnh: `AOV_LAB=~/aov-lab-1.65.1.2 python -m aov.scene.export_match ...`

Quy trình này đã chạy trọn từ thư mục trống với bản 1.64.1.14. Chưa có bản game mới nào để thử thật.

## Gặp lỗi

| Thấy gì | Thường là do | Làm gì |
| --- | --- | --- |
| `root command failed` hoặc `phone did not answer` | chưa cắm, chưa cấp quyền USB hoặc root | chạy `adb devices`, bấm cho phép trên điện thoại |
| `is not in the local mirror or the game directory` | thiếu model | thêm `--fetch` |
| Mở `.blend` không có hiệu ứng | chưa cho chạy script, hoặc thiếu thư mục `.vfx` | mở lại, chọn Allow Execution; đặt `.vfx` cạnh file |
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

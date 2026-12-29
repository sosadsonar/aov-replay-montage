# Đóng góp code

[English](../CONTRIBUTING.md) · **Tiếng Việt** · [繁體中文](CONTRIBUTING.zh-TW.md)

Báo lỗi, gửi bản sửa hay thử trên điện thoại và máy chủ khác đều được, viết tiếng Việt, Anh hay Trung tùy bạn. Trang này cũng là ghi chú
bàn giao code. Các bản dịch lệch nhau thì theo [bản tiếng Anh](../CONTRIBUTING.md).

## Gửi thay đổi

1. Tách nhánh từ `main`. Mỗi pull request một việc.
2. Chạy unit test. Nếu đụng tới `aov/native` hoặc `aov/update.py` thì chạy thêm trận 60 giây ở dưới; phải ra `0 exceptions` và
   `0 files asked for and absent`.
3. Ghi trong pull request đã đo gì, trên bản game nào. "Chưa thử" cũng là câu trả lời được.
4. Đổi tùy chọn hoặc định dạng file thì sửa cả ba bản hướng dẫn sử dụng.

**Đừng bao giờ commit** file game, khóa, file `.abc`/`.abch` hay tên lấy từ đó. Replay có tên và mã tài khoản của người chơi khác.

Báo lỗi thì kèm lệnh đã chạy, mấy dòng in ra cuối cùng, phiên bản game và thời điểm trong trận bị sai.

Việc hợp để bắt đầu: nhờ người bản ngữ đọc lại các trang tiếng Trung phồn thể (hoàn toàn do AI dịch),
[hỗ trợ máy chủ khác](#máy-chủ-khác), so thêm một trận với video.

## Chạy local

Cài như [hướng dẫn sử dụng](USER_GUIDE.vi.md#cài-đặt-một-lần). Hai biến môi trường đều tùy chọn:

| Biến | Mặc định | Ý nghĩa |
| --- | --- | --- |
| `AOV_LAB` | `~/aov-lab` | một lab chứa một bản game; cập nhật ghi đè, `--keep-old` thì tạo lab mới |
| `AOV_BLENDER` | `blender` trong PATH | ví dụ `/snap/bin/blender` |

```sh
python -m unittest discover -s tests             # không cần file game, dưới 1 giây
python -m aov.native.vm                          # 1000 / 1000 times: máy ảo chạy đúng
python -m aov.native.build                       # địa chỉ, offset tìm được
python -m aov.update --no-phone --play 60        # chạy 60 giây của một trận
```

## Đóng gói để tải về

`tools/package.py` gói app cùng một bản Python đầy đủ, FFmpeg và các script keyframe, cho hệ điều hành đang chạy nó. Sau đó `tools/smoke.py` thử bản vừa gói: thư viện, video,
cửa sổ và các lệnh. GitHub chạy cả hai (`.github/workflows/build.yml`):

| Khi nào | Chạy gì |
| --- | --- |
| push hoặc pull request có sửa ngoài docs | test, trên Linux |
| tag như `v0.1.0` | Linux, Windows và macOS, rồi tạo bản phát hành kèm file và phần ghi chú trong [CHANGELOG](../CHANGELOG.md) |
| Actions > build > Run workflow | các hệ điều hành bạn chọn; file tự xóa sau 3 ngày |

GitHub có ít máy Mac, đôi khi không còn máy nào. Bản phát hành không chờ: nó ra trước với Linux và Windows, sau đó bấm **Re-run failed jobs** ở chính lần chạy đó để thêm file `.dmg`.

Muốn tự build, hãy làm trên đúng hệ điều hành cần dùng. Cần có `git`, [uv](https://docs.astral.sh/uv/), trình biên dịch C++ (macOS: `xcode-select --install`; Windows: MinGW, thêm Inno Setup) và mạng:

```sh
git clone https://github.com/sosadsonar/aov-replay-montage && cd aov-replay-montage
git clone https://github.com/sosadsonar/skill-builder ../skill-builder       # các script keyframe
uv run --no-project --python 3.14 python tools/package.py --skill ../skill-builder
```

File nằm trong `dist/`. Ra phiên bản mới: tăng `__version__` trong `aov/__init__.py`, viết phần của nó trong CHANGELOG, rồi gắn tag.

File của game không bao giờ nằm trong gói. Game cập nhật thì người chơi chép lại từ điện thoại của mình; chỉ cần gói mới khi code phải sửa.

## Kiến trúc

```mermaid
flowchart TD
    phone["điện thoại"] -->|aov.update| input["lab/input"]
    input --> tables["lab/out/decoded-*.zip<br>il2cpp-names.tsv"]
    input --> replay["match.abc"]
    tables --> battle["aov.native.battle<br>libil2cpp.so trong Unicorn"]
    replay --> battle
    battle --> record["native-battle/match.pkl.gz"]
    record -->|aov.native.track| export["aov.scene.export_match"]
    export --> glb["build_montage<br>.glb + .vfx"]
    export --> sound["match_sound<br>.flac"]
    glb --> blend["blender/make_blend.py<br>.blend"]
    sound --> blend
```

| Thư mục | Lo việc gì |
| --- | --- |
| `aov/core` | đọc điện thoại, giải nén, tìm file game |
| `aov/native` | máy ảo, trận đấu, bản ghi. Mọi thứ phụ thuộc bản build nằm ở `build.py` |
| `aov/tables` | bảng cấu hình, tên tướng, map |
| `aov/scene` | GLB, hiệu ứng, âm thanh, lệnh xuất |
| `aov/studio` | app desktop; chữ của app nằm trong `locales/`, xem [I18N](I18N.md) |
| `blender/` | chạy bên trong Blender, không import được `aov` |

Chi tiết (tiếng Anh): [NATIVE_VM](NATIVE_VM.md) (chạy code game), [MONTAGE_EXPORT](MONTAGE_EXPORT.md) (dựng hình, tiếng).

## Lấy gì từ điện thoại

| Thứ | Ở đâu trên điện thoại | Vào `lab/input` |
| --- | --- | --- |
| `libil2cpp.so`, `global-metadata.dat` | trong app đã cài: `lib/arm64-v8a/libResources.so` | `native/` |
| bảng, chiêu, AI, bản thiết kế map (61 MB) | `<files>/Resources/<bản>/` và `<files>/Extra/2022.V3/` | `battle-data/` |
| model, hiệu ứng (200 MB của Resources chép một lần; 4,5 GB của Extra chép từng file khi cần) | `.../assetbundle/` của hai thư mục trên | `bundles/` |
| âm thanh (1,66 GB, `--sound`) | `Resources/<bản>/Sound`, `Extra/2022.V3/Sound_DLC` | `sound/phone/` |
| trận đã lưu | `<files>/RecentRecords/` | `RecentRecords/` |

**Không cần root.** adb đọc được `Extra` và các trận, nhưng không vào được các thư mục trong `Resources`. `core/installed.py` lấy chúng từ app đã cài: `adb pull` các phần của app, bên trong
là kho 7z nén bằng Oodle (`assets/game_resources.png` là một kho như vậy), giải nén bằng `aov/native/ooz`. Những gì bản vá đã đổi nằm trong một file `.ifs` trên máy chủ của game, là kho MPQ bắt đầu bằng
`nifs`. Mục lục của nó, có MD5 của từng file, đọc được trên điện thoại, nên chỉ tải đúng các file đã đổi bằng HTTP range. Đo với 1.64.1.15 từ thư mục trống: 3.207 file, 143 file lấy từ
máy chủ, tất cả đúng MD5 trong mục lục.

`<files>` là `/sdcard/Android/data/com.garena.game.kgvn/files`. Trong `lab/input` giữ nguyên cây thư mục của game. Tên `<bản>` do `aov/paths.py` tự
nhận từ thư mục đã chép, đừng viết cứng `1.64.1` trong code mới.

**Không cần dump RAM.** `libil2cpp.so` trên máy bị đóng gói, nhưng `vm.unpack()` cho chính code khởi động (`DT_INIT`) của nó chạy trong Unicorn và lưu
kết quả. Metadata có header bị xáo; `il2cpp_meta.restore()` gọi hàm giải của thư viện để dựng lại dạng chuẩn.

### Hai kiểu file nén

| 4 byte đầu | Là gì | Giải ở đâu |
| --- | --- | --- |
| `22 4A 00 EF` | Zstandard kèm từ điển của AoV-Zstd | `core/resource_batch.py` |
| `22 4A 67 00` | AES-CBC: magic, u32 kích thước thật, thân đã đệm | `native/small_files.py` |

Khóa AES do `CommonLibs.FileModule.ResDReader.GetMixedKey(string)` sinh từ **tên file bỏ thư mục và phần mở rộng**, không phải cả đường dẫn. IV là mảng ở
trường static đầu tiên của `ResDReader`. Ta gọi thẳng hàm của game trong máy ảo nên không có khóa nào ghi trong repo. Bản 1.64.1.15: 2.631 trên
2.631 file giải được.

## Cập nhật theo bản game mới

`python -m aov.update` làm lần lượt: chép file, giải nén thư viện, dựng metadata, đặt tên 255.375 hàm, giải bảng, lập danh sách tướng và skin, so map, tra
tên hàm và trường, chạy 60 giây đầu của một trận đúng phiên bản. Bước nào hỏng thì dừng ở đó.

Không còn địa chỉ hay offset gõ tay cho phần chạy trận:

- Hàm tra theo tên trong `il2cpp-names.tsv`; overload tra theo kiểu tham số.
- Offset tra qua API `il2cpp_*` của thư viện đang chạy. Cần thêm trường thì thêm một dòng vào `build.FIELDS` rồi dùng `g.at.<tên>`.
- Hàm không có tên thì nhận theo hình dạng code (`build.Places`): hàm giải header đứng sau phép so với magic `0xEAB11BAF`; bảng API là chỗ gọi một hàm
  250 lần liền nhau.

Đã kiểm bằng cách dựng lại 1.64.1.14 từ thư mục trống: mọi offset trùng số gõ tay cũ, và 120 giây đầu của một trận cho bản ghi giống hệt (vị trí,
máu, chiêu, lính, đạn, 9.158 sự kiện).

### So với bản 1.62.1

```sh
python -m aov.native.build --dump <dump.cs của bản khác>
```

Cả 29 hàm, 54 trường và 2 overload cần dùng đều có trong 1.62.1. Hai bản chung 33.064 kiểu, 1.64.1 thêm 968 và bỏ 367; các offset so được đều
bằng nhau. **Chưa chạy được 1.62.1**: ta chỉ có `dump.cs`, không có thư viện và dữ liệu của bản đó. Tên khớp là dấu hiệu tốt, chưa phải bằng chứng.

### Khi aov.update dừng giữa chừng

| Thông báo | Nghĩa là | Xem ở |
| --- | --- | --- |
| `the metadata starts with ..., not with` | cách bảo vệ metadata đã đổi | `il2cpp_meta.py` |
| `no function undoes the metadata header` | hàm giải có hình dạng khác | `build.Places.unscramble` |
| `the function that lists the il2cpp_* API` | bảng API có hình dạng khác | `build.Places.api` |
| `this build has no ...` | lớp, trường hoặc hàm bị đổi tên | tìm tên mới trong `il2cpp-names.tsv`, sửa `FIELDS`, `METHODS` |
| `files do not decode` | từ điển hoặc cách nén mới | xem AoV-Zstd có bản mới không |
| `the battle did not start` | thiếu file hoặc trình tự khởi động đổi | `Battle.load`, mục "Starting a match" trong NATIVE_VM.md |
| `map: DIFFERS` | trụ hoặc điểm hồi sinh đổi chỗ | `out/map-landmarks.json` trong lab; xóa nó để nhận vị trí mới |

Muốn lùi lại sau khi cập nhật trong cùng lab: bảng cũ còn ở `out/decoded-resources.previous.zip`. Lab của bản game khác không bị đụng tới.

## Máy chủ khác

Mới thử với bản Việt Nam. Những chỗ ghi thông tin của bản này:

| Thứ | Ở đâu |
| --- | --- |
| tên gói | `PACKAGE` trong `aov/update.py` |
| thư mục dữ liệu trên điện thoại | `GAME_FILES` trong `aov/paths.py` |
| ngôn ngữ tên tướng, skin | `LANGUAGE` trong `aov/tables/hero_names.py` |
| ngôn ngữ giọng nói | `LANGUAGE` trong `aov/scene/match_sound.py` |

Sửa xong, trỏ `AOV_LAB` vào một thư mục trống rồi chạy `python -m aov.update`. Chưa biết máy chủ khác có đóng gói file giống vậy không, nên hỏng cũng
hãy báo lại kết quả.

## Bản ghi trận

`out/native-battle/<trận>.pkl.gz`. Đổi cấu trúc thì tăng `VERSION` ở cả `battle.py` và `track.py`, bản ghi cũ sẽ được chạy lại.

| Khóa | Nội dung |
| --- | --- |
| `frames` | số khung, 66 ms một khung |
| `heroes` | [khung, tướng, cột]: x, z, hướng, máu, cấp, vàng, hành vi, chiêu đang chạy, độ cao |
| `max_hp` | máu tối đa, 15 khung một lần |
| `casts` | chiêu game đã chấp nhận: mã, slot, mục tiêu, hướng |
| `deaths` | mọi cái chết, kể cả lính |
| `units`, `bullets` | lính, quái, trụ; đạn có hành động riêng |
| `events` | mọi hiệu ứng, âm thanh, hoạt ảnh, kèm tướng liên quan |

Đơn vị của game: 1000 = 1 đơn vị bản đồ; trục z của cảnh ngược dấu.

## Chỗ dễ vỡ

- Trang 0 của máy ảo phải để trống, không thì con trỏ null đọc nhầm header ELF.
- Hook trên một địa chỉ không được gọi hàm game, nó sẽ tự kích hoạt lại mãi.
- Thiếu file dữ liệu thì trận vẫn chạy nhưng dần thành trận khác. Nhìn số `files asked for and absent`, phải bằng 0.
- Trong Blender đừng sửa mesh ở `render_pre`: 5.3 crash.
- `Engine.reports` chứa exception của game. Một exception làm mọi nhân vật mất lượt cập nhật khung đó.

<div align="center">

# aov-replay-montage

**Biến một trận Liên Quân đã lưu thành cảnh 3D để bạn tự quay.**

<img src="docs/images/demo.gif" width="640" alt="Một tướng lao vào hạ gục đối thủ, quay chậm 0,3 lần">

![Python 3.14](https://img.shields.io/badge/Python-3.14-3776AB) ![Blender 5.3](https://img.shields.io/badge/Blender-5.3-E87D0D) ![Linux](https://img.shields.io/badge/OS-Linux-333333) ![AoV VN 1.64.1](https://img.shields.io/badge/AoV%20VN-1.64.1-7B2D8B)

<a href="README.md">English</a> · <b>Tiếng Việt</b> · <a href="README.zh-TW.md">繁體中文</a>

</div>

Cảnh trên lấy từ một trận thật, không quay màn hình. Code trận đấu của chính game chạy lại file replay, rồi kết quả mở được trong
Blender với đủ tướng, skin, hiệu ứng và tiếng. Muốn đặt camera ở đâu, quay chậm lúc nào là tùy bạn.

## Bạn nhận được gì

| <img src="docs/images/edge.jpg" width="300" alt=""> | <img src="docs/images/fight.jpg" width="300" alt=""> | <img src="docs/images/close.jpg" width="300" alt=""> |
| :---: | :---: | :---: |
| Vào sát pha giao tranh | Giữ nguyên hiệu ứng | Quay từ trong bụi cỏ |

```
$ python -m aov.scene.export_match 1234567890 --at 3:20-3:35

03m20_clip.blend    mở bằng Blender: tướng, map, hiệu ứng, tiếng, camera gợi ý
03m20_clip.flac     tiếng của đoạn đó
```

## Một mạng, bốn góc quay

Vẫn là ba giây đó, chỉ đổi chỗ đặt camera.

| <img src="docs/images/view_game.gif" width="400" alt=""> | <img src="docs/images/view_eyes.gif" width="400" alt=""> |
| :---: | :---: |
| Từ trên xuống như trong game | Qua mắt người tấn công |
| <img src="docs/images/view_victim.gif" width="400" alt=""> | <img src="docs/images/view_low.gif" width="400" alt=""> |
| Qua mắt nạn nhân | Sát mặt đất, mờ nền |

[Cách đặt các góc này](docs/USER_GUIDE.vi.md#đặt-camera-quay-chậm-xuất-video)

## Chạy thử

Có app với cửa sổ đồ họa, và mọi việc trong app đều làm được bằng lệnh. Cả hai cần PC và điện thoại Android có cài game bản Việt Nam, không cần root.
App đóng gói cho Linux, Windows và macOS: [cách cài](docs/USER_GUIDE.vi.md#dùng-app-đóng-gói-sẵn). Còn dùng lệnh trên Linux thì
[cài đặt một lần](docs/USER_GUIDE.vi.md#cài-đặt-một-lần), rồi:

```sh
# chép dữ liệu và replay từ điện thoại
python -m aov.update --sound

# ai hạ ai, lúc nào
python -m aov.scene.export_match <mã trận> --list

# xuất đoạn đó
python -m aov.scene.export_match <mã trận> --at 3:20-3:35 --fetch
```

Lần xuất đầu tiên của mỗi trận phải chạy lại cả trận, lâu hơn thời lượng trận một chút. Những lần sau, một clip 15 giây mất
khoảng một phút.

## Hay dùng để

| Bạn muốn | Thêm vào lệnh |
| --- | --- |
| Gom mọi mạng của một tướng | `--kills Murad --before 7 --after 3` |
| Góc nhìn thứ nhất của tướng ngay trước cú hạ gục | `--kills Murad --eyes` |
| Tìm chuỗi hạ gục làm highlight | `--streaks 2` |
| Đưa cả trận sang phần mềm 3D khác | `--full --one-file --format glb --lod 3` |
| Tách tiếng để tự trộn | `--stems` |

## Cách hoạt động

```mermaid
flowchart LR
    A["File replay từ điện thoại"]
    B["Code trận đấu của game, chạy trên PC"]
    C["Vị trí, máu, chiêu, mạng"]
    D["Cảnh Blender + hiệu ứng + tiếng"]
    E["Video của bạn"]
    A --> B --> C --> D --> E
```

## Biết trước khi dùng

- Mới thử với bản Việt Nam (`com.garena.game.kgvn` 1.64.1), bản đồ 5v5 thường, trên Linux. Máy chủ khác cần [sửa vài chỗ](docs/CONTRIBUTING.vi.md#máy-chủ-khác) và chưa ai thử.
- Gửi clip cho người khác được: trong file không có tên người chơi, mã trận hay tên thư mục trên máy bạn. Riêng thư mục trong `out/montage` có tên là mã trận.
- GLB không chứa hiệu ứng. Cần hiệu ứng thì dùng `.blend`.
- Tia lửa không trùng từng hạt với game, vì trong game chúng cũng bay ngẫu nhiên.
- Tướng chỉ đẹp bằng thứ điện thoại đã tải. Chưa tải gói HD thì một số skin chỉ có bản thô.
- Trận chỉ chạy đúng trên phiên bản game đã ghi ra nó. Game cập nhật thì chạy lại `aov.update`.

## Đọc tiếp

| Trang | Nội dung |
| --- | --- |
| [Hướng dẫn sử dụng](docs/USER_GUIDE.vi.md) | cài đặt, chọn đoạn, camera, xuất video, sửa lỗi |
| [Đóng góp code](docs/CONTRIBUTING.vi.md) | kiến trúc, dữ liệu, hỗ trợ bản game mới |
| [NATIVE_VM](docs/NATIVE_VM.md), [MONTAGE_EXPORT](docs/MONTAGE_EXPORT.md) | chi tiết kỹ thuật và số đo (tiếng Anh) |

## Ghi công

- [h3x4n1um/AoV-Zstd](https://github.com/h3x4n1um/AoV-Zstd) (GPL-3.0): từ điển Zstandard `zstd_dict.bin` để giải nén tài nguyên của game. Repo này không kèm file đó, bạn tải từ nguồn.
- [hcs64/ww2ogg](https://github.com/hcs64/ww2ogg): bảng codebook `packed_codebooks_aoTuV_603.bin` để đọc âm thanh Wwise.
- [Gogh](https://github.com/Gogh-Co/Gogh) (MIT, Apache 2.0): các bảng màu của app.
- [powzix/ooz](https://github.com/powzix/ooz) (GPL-3.0 trở lên): bộ giải nén các kho file trong app của game. Mã nguồn nằm ở `aov/native/ooz`, có ghi rõ những chỗ đã sửa.
- [Unicorn](https://github.com/unicorn-engine/unicorn) (GPL-2.0), UnityPy, Blender và FFmpeg.

## Giấy phép

aov-replay-montage là phần mềm tự do theo [GNU General Public License](LICENSE) phiên bản 3 trở lên: bạn được dùng, sửa và chia sẻ lại, miễn là kèm mã nguồn và giữ nguyên giấy phép này. Thay đổi của từng phiên bản: [CHANGELOG](CHANGELOG.md).

Game, model và âm thanh thuộc về nhà phát hành Liên Quân Mobile. Ngoài mấy ảnh minh họa, repo không chứa file game. Đây là dự án phi thương mại của fan, không liên quan tới Garena hay Tencent, dùng để xem lại và quay những trận đã đánh xong. Nó không sửa game và không được dùng trong trận đang diễn ra.

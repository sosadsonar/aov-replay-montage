# Changelog

What changed for those who use the app. The numbers are those of the [releases](https://github.com/sosadsonar/aov-replay-montage/releases).

## 0.1.1

- **Flowborn has the skin tone the player chose**, as the match shows it.
- The app asks adb's server itself which phone is connected, instead of reading what the adb program prints, and starts that server when there is none. On one Windows computer the app went on saying "No phone" with the phone plugged in. The cause is not found yet, so this may or may not cure it. If you see it too, run `adb kill-server` while the app is open and tell us what `adb devices` says before and after.

**Tiếng Việt.** Flowborn hiện đúng màu da người chơi đã chọn. App hỏi thẳng server của adb xem điện thoại nào đang cắm và tự bật server khi chưa có. Trên một máy Windows, app vẫn báo "Chưa có điện thoại" dù đã cắm máy; nguyên nhân chưa tìm ra nên bản này có thể chưa sửa được. Nếu bạn cũng gặp, hãy chạy `adb kill-server` khi app đang mở và cho chúng tôi biết `adb devices` hiện gì trước và sau đó.

## 0.1.0

The first release: the desktop app for Linux, Windows and, on trial, macOS.

- **No root any more.** The app copies what it needs from the phone the game is installed on, with USB debugging on. The game's code and tables come out of the installed app, and what a hot patch changed since comes from the game's own server.
- **Flowborn looks like the player's own**: man or woman, with the hair, clothes, hats and wings worn in the match. Clips made before are built again.
- Windows: a phone is found when it is plugged in, no black command windows open, and the window has no frame of the system around it.
- Settings: all key boxes have one size, and the version and the licence are shown.
- Free software under the GPL, version 3 or later.

Known limits: only the Vietnamese build of the game was tried, and one phone. Whole films were only made on Linux. The files are not signed, so Windows and macOS ask before the first start. If the macOS file is missing, GitHub had no Mac free: it is added later, or [build it yourself](https://github.com/sosadsonar/aov-replay-montage/blob/main/CONTRIBUTING.md#packages-to-download).

**Tiếng Việt.** Bản phát hành đầu tiên. Không cần root điện thoại nữa: cắm máy có cài game, bật gỡ lỗi USB rồi bấm **Chép file game từ điện thoại**. Flowborn hiện đúng giới tính và quần áo của từng người chơi. Trên Windows, app nhận điện thoại khi cắm vào, không còn cửa sổ cmd và viền xám. Phần mềm tự do theo GPL-3.0 trở lên.

# Changelog

What changed for those who use the app. The numbers are those of the [releases](https://github.com/sosadsonar/aov-replay-montage/releases).

## 0.1.3

- **Windows: "Failed to initialize graphics backend for OpenGL" is gone.** The small pictures of the shots and the map behind the fights could not be drawn on Windows at all. They are drawn with Direct3D now.
- "Phone plugged in, its replays cannot be read" no longer appears when no phone is there and adb only lists an emulator that does not answer.
- A match that was analysed while the list of replays was read again no longer goes back to "Not analysed".
- The pictures of the heroes appear as soon as the files of the game are copied, without starting the app again.

**Tiếng Việt.** Trên Windows không còn lỗi "Failed to initialize graphics backend for OpenGL": ảnh xem trước của các cảnh quay và bản đồ sau các pha giao tranh trước đây không vẽ được, nay vẽ bằng Direct3D. App không còn báo "Đã cắm điện thoại nhưng không đọc được" khi không có điện thoại nào mà adb chỉ thấy một giả lập không trả lời. Trận đã phân tích không còn quay về "Chưa phân tích". Ảnh tướng hiện ngay sau khi chép xong file game, không cần mở lại app.

## 0.1.2

- **Several phones or emulators at once.** An emulator that is offline no longer keeps the app from reading the phone. With several connected, the app takes the one that has the game, and lets you choose on the Match screen when more than one has it.
- The "No phone" on one Windows computer that 0.1.1 speaks of is explained: TCP was set to BBR2 there, which can make connections to localhost hang. Neither the app nor adb was the cause; the user guide says what to do.

**Tiếng Việt.** Giả lập đang offline không còn làm app không đọc được điện thoại. Khi có nhiều máy, app tự lấy máy có cài game, và cho bạn chọn ở màn Trận đấu nếu có hơn một máy như vậy. Lỗi "Chưa có điện thoại" trên một máy Windows nói ở bản 0.1.1 đã rõ nguyên nhân: máy đó đặt TCP sang BBR2, có thể làm kết nối tới localhost bị treo. Lỗi không do app hay adb; cách xử lý có trong hướng dẫn sử dụng.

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

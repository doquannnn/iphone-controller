# Điều khiển iPhone thật bằng Claude Code (WebDriverAgent + mobile-mcp)

Claude Code đọc cây UI (accessibility tree) dạng văn bản và gửi lệnh tap/vuốt/gõ/mở app tới iPhone,
giống ADB với Android. Ảnh chụp màn hình chỉ dùng khi không đọc được cây UI.

```
Claude Code ──stdio──> mobile-mcp (mcp/) ──HTTP localhost:8100──> tools/wifi-bridge.mjs ──tunnel CoreDevice (Wi-Fi hoặc cáp)──> WDA trên iPhone
                              └── GO_IOS_PATH = tools/ios-devicectl.mjs : list / info / launch / kill / apps / install / uninstall
                                                 (gọi `xcrun devicectl` của Apple, thay cho go-ios)
```

> Trạng thái (28/11/2026): chạy thành công **qua Wi-Fi, không cắm cáp** — mở Settings, đọc cây UI, tap "General", đọc lại xác nhận đã vào trang General.
> Ký lại WDA qua Wi-Fi không cần mở Xcode cũng đã kiểm chứng (`scripts/resign-wda.sh`).

## Repo này chứa gì / dựng lại trên máy mới

Repo chỉ chứa script, cấu hình và patch. Các thư mục lớn hoặc nhạy cảm nằm trong `.gitignore`:
`WebDriverAgent/`, `mcp/`, `build/`, `tools/go-ios/`, `logs/`, `selfIdentity.plist` (khoá ghép đôi), `.claude/settings.local.json`.
Cấu hình Claude Code dùng chung thì có commit: `CLAUDE.md`, `.claude/settings.json` (quyền, hook), `.claude/skills/`, `.claude/hooks/`.

```bash
./scripts/setup.sh                 # clone WDA v16.15.3 + áp patches/wda-v16.15.3-signing.patch, cài mobile-mcp vào ./mcp
./scripts/resign-wda.sh --force    # build + ký + cài WDA (iPhone phải mở khoá, Xcode đã đăng nhập Apple ID)
./scripts/start-all.sh
```
`.mcp.json` dùng đường dẫn tuyệt đối `/Users/doquan/Desktop/Personal/Application/IPhone-controller/...` — clone sang chỗ khác thì sửa lại.
UDID và model iPhone nằm ở `config/device.env`; dùng iPhone khác thì sửa file đó (hoặc đặt biến môi trường `UDID`).

## Máy & thiết bị (đã kiểm tra thực tế)

| Mục | Giá trị |
|---|---|
| Mac | MacBook Air M1, macOS 27.3 (build `26C5047e`), Xcode 27.2 (`27B52`), devicectl 651.32, Node 26.13.1 |
| iPhone | iPhone 17 (iPhone18,3), iOS 27.3.1 (build `24C101`), UDID `00008150-0019256E1AE1401C` |
| Developer Mode | Bật |
| Kết nối | **Wi-Fi** (iPhone và Mac cùng mạng) hoặc cáp USB — cả hai đều chạy. iPhone đã bật `EnableWifiConnections`. |
| Tunnel | iOS 17+ cần tunnel. Dùng **tunnel CoreDevice của macOS** (tự dựng, không cần sudo, chạy cả Wi-Fi lẫn cáp). go-ios **không thấy iPhone qua Wi-Fi** (`ios list` rỗng khi tháo cáp) nên không dùng go-ios nữa. |
| Ký app | Apple ID miễn phí — Personal Team `8C9R47832Y` |

Lưu ý: số build iOS/macOS có dạng `5xxx` + chữ thường, thường là bản beta của Apple.

## Đã cài / đã tạo (tất cả nằm trong thư mục này, không cài gì toàn cục)

| Thứ | Ở đâu | Dung lượng |
|---|---|---|
| WebDriverAgent v16.15.3 (appium, commit `02cb92f`) | `WebDriverAgent/` | 5 MB |
| Bản build WDA | `build/` | 133 MB |
| go-ios giả dùng devicectl (mobile-mcp gọi qua `GO_IOS_PATH`) | `tools/ios-devicectl.mjs` | — |
| Cầu nối `localhost:8100` → WDA, mở `localhost:60105` | `tools/wifi-bridge.mjs` | — |
| go-ios v1.3.2 (chỉ còn dùng cho `start-all-goios-usb.sh`; SHA-256 `100f225b…0c57` khớp GitHub) | `tools/go-ios/ios` | 43 MB |
| mobile-mcp 1.0.20 (+ mobilecli, mobilewright…) | `mcp/` (`npm install --prefix ./mcp`) | 88 MB |
| Cấu hình MCP phạm vi project | `.mcp.json` | — |
| Danh tính ghép đôi go-ios tạo khi chạy tunnel go-ios (chứa khoá riêng, đừng chia sẻ) | `selfIdentity.plist` | — |
| Log | `logs/` | — |
| Script | `scripts/start-all.sh` (dùng hằng ngày), `scripts/resign-wda.sh` (ký lại), `scripts/start-all-goios-usb.sh` (bản cũ, chỉ cáp), `scripts/start-wda.sh`, `scripts/wda-status.sh`; hàm chung `scripts/lib/common.sh` | — |
| Cấu hình thiết bị (UDID, model) dùng chung cho scripts, tools, chỉ mục | `config/device.env` | — |
| Skills và hook cho Claude Code (tra chỉ mục, cập nhật chỉ mục, điều khiển iPhone; chặn đặt lịch ký lại) | `.claude/skills/`, `.claude/hooks/guard.py`, `.claude/settings.json` | — |
| App trên iPhone | `com.doquan.WebDriverAgentRunner.xctrunner` (WebDriverAgentRunner-Runner) | — |

`.mcp.json` chạy mobile-mcp bằng `node` với:
- `MOBILEMCP_LEGACY_ROBOT=1` — dùng WDA (chế độ mặc định của mobile-mcp cài agent riêng "devicekit", không dùng được vì Apple ID miễn phí chỉ cho **3 app tự ký** và máy từng đủ 3 app tự ký).
- `GO_IOS_PATH=…/tools/ios-devicectl.mjs` — "go-ios" giả chạy bằng `devicectl`, để mobile-mcp thấy iPhone qua Wi-Fi (đồng thời sửa lỗi `uninstall` của mobile-mcp). Muốn quay lại go-ios thật (chỉ cáp): đổi thành `…/tools/go-ios/ios` và dùng `start-all-goios-usb.sh`.
- `MOBILEMCP_DISABLE_TELEMETRY=1` — tắt gửi số liệu sử dụng (PostHog/Scarf).

Thiết lập ký trong Xcode (đã lưu trong `WebDriverAgent.xcodeproj`):
- Target **WebDriverAgentLib**: Automatically manage signing, Team = Personal Team.
- Target **WebDriverAgentRunner**: như trên + Bundle ID `com.doquan.WebDriverAgentRunner`.

`/status` hiển thị `productBundleIdentifier: com.facebook.WebDriverAgentRunner` — chuỗi cố định trong mã WDA, không ảnh hưởng.

## Mỗi lần dùng

1. iPhone **cùng Wi-Fi với Mac** (hoặc cắm cáp), **mở khoá iPhone** và để màn hình sáng khi khởi động.
2. Mở **Terminal riêng** — Terminal.app, hoặc một tab trong Terminal panel của app Claude (tab đó không bị tắt khi phiên Claude khởi động lại) — và giữ mở suốt lúc dùng:
   ```bash
   cd ~/Desktop/Personal/Application/IPhone-controller && ./scripts/start-all.sh
   ```
   Script lần lượt: chờ thấy iPhone → bật cầu nối `localhost:8100`/`:60105` → chạy WDA, rồi in
   `✅ WDA sẵn sàng tại http://localhost:8100`. Ctrl+C để dừng tất cả.
   Cầu nối in `[bridge] iPhone qua Wi-Fi/cáp, tunnel <IP>` và tự lấy lại IP khi đổi cáp ↔ Wi-Fi.
3. Mở Claude Code **trong thư mục này** (app Claude: phiên mới chọn thư mục này; hoặc chạy `claude` trong Terminal tại đây).
   Lần đầu Claude Code hỏi có tin dùng server `mobile-mcp` từ `.mcp.json` không → chọn đồng ý.
   Kiểm tra bằng lệnh `/mcp` (phải thấy `mobile-mcp` connected), hoặc hỏi Claude "liệt kê thiết bị".
4. Nếu đã mở Claude Code trước khi tạo `.mcp.json` → thoát và mở lại phiên để nạp tool.

Kiểm tra nhanh WDA còn sống:
```bash
curl -s http://localhost:8100/status
```
Không qua cầu nối (gọi thẳng IP tunnel CoreDevice): `./scripts/wda-status.sh`.
Chỉ chạy WDA (không cầu nối): `./scripts/start-wda.sh`.

### Tool mobile-mcp hay dùng

| Việc | Tool |
|---|---|
| Liệt kê thiết bị | `mobile_list_available_devices` |
| Mở app | `mobile_launch_app` (vd. `com.apple.Preferences`) |
| Đọc cây UI dạng văn bản | `mobile_list_elements_on_screen` — mỗi dòng: loại, label, `at=x,y size=WxH` |
| Tap | `mobile_click_on_screen_at_coordinates` — tap vào **tâm** phần tử: `x + W/2, y + H/2` |
| Vuốt / gõ / nút cứng | `mobile_swipe_on_screen`, `mobile_type_keys`, `mobile_press_button` |
| Chụp màn hình (dự phòng) | `mobile_take_screenshot` |

Ví dụ đã chạy bằng tool thật trong Claude Code: `mobile_terminate_app` + `mobile_launch_app com.apple.Preferences`
→ đọc cây UI → vuốt lên 300 px (General bị ô Search che) → General ở `at=16,155 size=370x57` → tap (201, 183)
→ đọc lại: tiêu đề "General", nút Back mang nhãn "Settings", có About / Software Update.
Đã chạy lại y hệt **qua Wi-Fi, không cắm cáp** (General lúc đó ở `at=16,162` → tap (201, 190)).

## Ký lại sau 7 ngày (Apple ID miễn phí) — `scripts/resign-wda.sh`

Profile của tài khoản miễn phí hết hạn sau 7 ngày; khi đó WDA không mở được nữa.

```bash
./scripts/resign-wda.sh --check    # xem hạn còn lại
./scripts/resign-wda.sh            # chỉ ký lại khi còn < 2 ngày (đổi bằng DAYS=3 ./scripts/resign-wda.sh)
./scripts/resign-wda.sh --force    # ký lại ngay
```

Script: kiểm tra thấy iPhone → **kiểm tra iPhone đang mở khoá** → `xcodebuild build-for-testing -allowProvisioningUpdates`
(Xcode tự tạo profile mới, không cần mở Xcode) → `devicectl device install app` cài lại WDA → in hạn mới.
Chạy qua **Wi-Fi hoặc cáp** đều được.

- **Chỉ ký khi iPhone đang bật và mở khoá.** Nếu máy khoá (`devicectl device info lockState` báo `passcodeRequired: true`)
  hoặc không đọc được trạng thái khoá, script dừng ngay với `⛔ … KHÔNG ký` (exit 2), không thử lại, không chờ —
  ký lúc máy khoá có thể làm Apple ID bị đăng xuất khỏi Xcode. Vì vậy **không đặt lịch chạy tự động** script này.
- Cài lại WDA sẽ tắt WDA đang chạy → sau khi ký xong, chạy lại `./scripts/start-all.sh`.
- Đã kiểm chứng 28/11/2026 qua Wi-Fi: tạm chuyển 2 profile WDA cũ ra ngoài, chạy `--force` → Xcode tự tải profile mới
  (hạn 05/12/2026 13:25) mà không mở Xcode.
- Nếu báo `❌ Ký lại thất bại`: Xcode → Settings → Accounts → đăng nhập lại Apple ID (tự làm, không đưa mật khẩu cho Claude), chạy lại.
  Vẫn lỗi: mở `WebDriverAgent/WebDriverAgent.xcodeproj` → target WebDriverAgentRunner → Signing & Capabilities → **Try Again**.
- Nếu iPhone báo "Untrusted Developer": Cài đặt → Cài đặt chung → Quản lý VPN & thiết bị → Apple ID của bạn → Tin cậy.
- App **Bấm Giờ 1.0** cũng hết hạn khoảng 05/12/2026 11:21 — script này chỉ ký lại WDA, không ký Bấm Giờ.

Giới hạn tài khoản miễn phí: tối đa **3 app tự ký** trên máy (hiện dùng 2: Bấm Giờ 1.0 + WDA — đã gỡ Bấm giờ 2.0 ngày 28/11/2026), tối đa 10 App ID mới / 7 ngày.

## Chỉ mục tri thức iOS (RAG cục bộ)

`tools/ios_index.py` dựng chỉ mục tìm kiếm (SQLite FTS5) về iOS của máy: release notes, nội dung bảo mật, tính năng mới từng bản,
iPhone User Guide, hồ sơ iPhone + bundle ID. Claude tra chỉ mục này trước khi trả lời câu hỏi về iOS (xem `CLAUDE.md`).
Sau khi cập nhật iOS, nhắn Claude "update chỉ mục" (hoặc chạy `python3 -I tools/ios_index.py update`). Chi tiết: `knowledge/README.md`.

## Gỡ toàn bộ

1. Dừng `start-all.sh` (Ctrl+C).
2. iPhone: giữ icon **WebDriverAgentRunner-Runner** → Xoá app.
3. Mac, trong thư mục này:
   ```bash
   rm -rf WebDriverAgent build mcp tools logs scripts config .mcp.json selfIdentity.plist
   ```
4. (Tuỳ chọn) Claude Code có thể đã ghi lựa chọn "tin dùng mobile-mcp" vào cấu hình cục bộ của project (`.claude/settings.local.json`); xoá dòng `mobile-mcp` ở đó nếu muốn.
5. Không xoá chứng chỉ Apple Development trong Xcode — nó còn dùng cho app Bấm Giờ.

## Giới hạn đã gặp / cần biết

Đã gặp thực tế:
- **Màn hình khoá**: WDA không khởi động được khi iPhone đang khoá (`Unlock Do Quan to Continue`) — phải mở khoá trước. WDA không mở khoá hộ được (không nhập passcode).
- **App mở lại trang cũ**: `mobile_launch_app` mở Settings đúng trang đã xem lần trước (không về trang gốc) → gọi `mobile_terminate_app` trước rồi mới `mobile_launch_app` để vào trang gốc; luôn đọc cây UI trước khi tap.
- **Phần tử bị che**: iOS 27 có ô Search nổi ở đáy Settings (`at=28,806`) đè lên hàng cuối danh sách. Cây UI vẫn liệt kê hàng bị che → nếu toạ độ phần tử trùng với ô nổi, vuốt lên (`mobile_swipe_on_screen`) rồi đọc lại trước khi tap.
- **`mobile_uninstall_app` lỗi với go-ios thật** (mobile-mcp 1.0.20 truyền `--bundleid` sai cú pháp) → `tools/ios-devicectl.mjs` đã xử lý; nếu dùng go-ios thật thì gỡ bằng `xcrun devicectl device uninstall app --device <UDID> <bundleID>`.
- **Chưa có `@ref`**: ở chế độ WDA (`MOBILEMCP_LEGACY_ROBOT=1`) cây UI không kèm ref `@eN`, nên tap bằng toạ độ tâm phần tử.
- **Lỗi "iOS tunnel is not running"** trong Claude: `start-all.sh` chưa chạy hoặc đã bị tắt (vd. chạy nó như tiến trình nền của một phiên Claude rồi phiên đó khởi động lại) → chạy lại trong Terminal riêng.
- **Cây UI chứa dữ liệu cá nhân** (email Apple ID, tên app…) — văn bản này đi vào ngữ cảnh của Claude.
- **mDNS `*.coredevice.local`** đôi khi timeout → cầu nối và script dùng IP tunnel lấy từ `devicectl`.
- **Khởi động lại Claude Code** làm dừng mọi tiến trình nền mà Claude đã chạy → luôn chạy `start-all.sh` trong Terminal riêng của bạn.
- **go-ios không thấy iPhone qua Wi-Fi** (dù đã bật `EnableWifiConnections`) → đã thay go-ios bằng `tools/ios-devicectl.mjs` + `tools/wifi-bridge.mjs`.
- **Qua Wi-Fi chậm hơn cáp một chút**; mỗi lệnh mở/đóng app gọi `devicectl` mất ~1–3 giây.
- **Màn hình khoá qua Wi-Fi**: iPhone tự khoá → WDA vẫn chạy nhưng không thao tác được; mở khoá là dùng tiếp. Nếu WDA bị iOS tắt → chạy lại `start-all.sh`.

Đã biết từ tài liệu WDA/iOS, **chưa kiểm chứng trên máy này**:
- Ô mật khẩu (secure text field): iOS ẩn nội dung; ảnh chụp màn hình có thể bị che đen. Không dùng Claude để nhập mật khẩu.
- App vẽ bằng canvas/game/Flutter/WebView không có nhãn trợ năng: cây UI rỗng hoặc chỉ 1 phần tử lớn → phải dùng ảnh chụp + toạ độ.
- Hộp thoại hệ thống (Face ID, quyền truy cập, Apple Pay) và Control/Notification Center có thể không thao tác được.
- WDA bị iOS tắt khi máy khoá lâu hoặc app bị đẩy xuống nền quá lâu → chạy lại `start-all.sh`.

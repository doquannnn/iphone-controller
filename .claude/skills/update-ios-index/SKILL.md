---
name: update-ios-index
description: Cập nhật chỉ mục tri thức iOS (tools/ios_index.py update), chạy kiểm thử và tóm tắt thay đổi. Dùng khi người dùng nhắn "update chỉ mục", "cập nhật chỉ mục", thường sau khi cập nhật iOS trên iPhone.
argument-hint: "[phiên bản iOS, vd 27.4]"
---

# Cập nhật chỉ mục iOS

Phiên bản ép từ người dùng (nếu có): $ARGUMENTS

1. **Phiên bản.** Nhắc người dùng kết nối iPhone (Wi-Fi hoặc cáp) và mở khoá để đọc đúng phiên bản. Không kết nối được thì hỏi số phiên bản và truyền `--version`.
2. **Chạy ở nền** (Bash `run_in_background`), vì khi phiên bản đổi, lệnh tải lại toàn bộ User Guide, mất khoảng 25–30 phút. Bị ngắt giữa chừng thì chạy lại sẽ tiếp tục từ chỗ dở:
   ```bash
   python3 -I tools/ios_index.py update            # hoặc: update --version 27.4
   ```
   - Lên **major mới** (vd iOS 28): nguồn `updates` báo lỗi vì hằng `UPDATES_PAGE` trong `tools/ios_index.py` trỏ tới "About iOS 27 Updates" (support.apple.com/149076). Tìm ID bài "About iOS 28 Updates" trên support.apple.com, sửa hằng đó, chạy lại.
   - iPhone đang khoá: danh sách app (bundle ID) không đọc được, lệnh giữ danh sách cũ. Mở khoá rồi chạy `update --skip-guide` (khoảng 1 phút).
3. **Kiểm thử:** `python3 -I tests/test_ios_index.py`. Ca gắn với bản cũ không còn đúng thì sửa cho bản mới, và thêm ca cho bản mới (vd release notes 27.4) vào `CASES`.
4. **Tóm tắt** từ `knowledge/ios/CHANGELOG.md`: phiên bản cũ và mới, tài liệu mới hoặc đã đổi, cảnh báo nếu Apple đã có bản mới hơn máy, các nguồn bị lỗi (trường `errors` trong manifest).
5. **Commit** (chỉ khi người dùng muốn): `knowledge/ios/manifest.json`, `knowledge/ios/CHANGELOG.md`, `knowledge/ios/device-profile.json`. Không commit `knowledge/ios/device-apps.json` (app trên iPhone, riêng tư vì repo công khai), `knowledge/ios/raw/` hay `index.sqlite`: nội dung bản quyền Apple, đã có trong `.gitignore`.

# Chỉ mục tri thức iOS (RAG cục bộ)

Bộ ngữ cảnh về iOS trên iPhone của repo này, để Claude tra cứu trước khi trả lời hoặc trước khi điều khiển máy.
Công cụ: [`tools/ios_index.py`](../tools/ios_index.py). Chỉ dùng thư viện chuẩn Python và SQLite FTS5 (xếp hạng BM25). Tìm kiếm không cần mạng.

## Nguồn

| Nguồn (`--source`) | Lấy từ đâu | Nội dung | Gắn phiên bản |
|---|---|---|---|
| `release-notes` | developer.apple.com, DocC JSON `ios-ipados-release-notes/ios-ipados-<major>_<minor>-release-notes.json`, tự dò từ mục lục | Tính năng mới, lỗi đã sửa, lỗi đã biết, API bị khai tử (cho lập trình viên) | Theo từng bản: 27, 27.2, 27.3… |
| `security` | support.apple.com/100100, chỉ lấy các trang "iOS <major>.x" | Từng thành phần: thiết bị áp dụng, tác động, mô tả, CVE | Theo từng bản |
| `updates` | support.apple.com/149076 "About iOS 27 Updates" | Tính năng mới cho người dùng, từng bản 27.x | Từng đoạn theo tiêu đề "iOS 27.x" |
| `guide` | support.apple.com/guide/iphone (khoảng 985 chủ đề, lấy từ mục lục) | Cách dùng mọi tính năng và cài đặt | **Không ghim theo bản phụ.** Apple luôn đăng bản mới nhất ("iOS 27"), có ngày xuất bản |
| `local` | `README.md` của repo, `devicectl` (hồ sơ iPhone, danh sách app + bundle ID), Xcode SDK | Khả năng và giới hạn khi điều khiển máy này, bundle ID để `mobile_launch_app` | SDK ghi rõ là 27.2. Đó là SDK của Xcode, **không phải** iOS trên máy |
| *(kích hoạt cập nhật)* | gdmf.apple.com/v2/pmv | Bản iOS công khai mới nhất cho `iPhone18,3` | Chỉ để phát hiện có bản mới, không đưa vào chỉ mục |

## Tệp

| Tệp | Commit? | Ghi chú |
|---|---|---|
| `knowledge/ios/raw/<source>/*.json.gz` | Không (gitignore) | Cache thô: các section đã trích từ nội dung Apple |
| `knowledge/ios/index.sqlite` | Không | Bảng `docs` + FTS5 `chunks`. Lệnh `build` tạo lại được từ cache |
| `knowledge/ios/manifest.json` | Có | Phiên bản đang chỉ mục, số lượng, bản mới nhất của Apple, lỗi |
| `knowledge/ios/CHANGELOG.md` | Có | Mỗi lần update: tài liệu mới, đã đổi, đã gỡ |
| `knowledge/ios/device-profile.json` | Có | Lần đọc iPhone gần nhất qua devicectl, không có danh sách app |
| `knowledge/ios/device-apps.json` | Không (gitignore) | App cài trên iPhone và bundle ID. Riêng tư, vì repo công khai |
| `knowledge/vi_aliases.json` | Có | Cụm tiếng Việt → từ khoá tiếng Anh (`A\|B` nghĩa là A hoặc B) |

## Lệnh

```bash
python3 -I tools/ios_index.py status
python3 -I tools/ios_index.py search "Lock Screen widget" -k 5
python3 -I tools/ios_index.py search "deprecated" --source release-notes --version 27.3
python3 -I tools/ios_index.py search "Siri AI" --full          # in toàn văn đoạn
python3 -I tools/ios_index.py show 123                         # toàn văn tài liệu chứa chunk 123 (hoặc URL / doc_id)
python3 -I tools/ios_index.py update                           # phiên bản đọc từ iPhone; máy không kết nối thì lấy từ manifest
python3 -I tools/ios_index.py update --version 27.4            # ép phiên bản
python3 -I tools/ios_index.py update --skip-guide              # nhanh (~1 phút), bỏ qua User Guide
python3 -I tests/test_ios_index.py                             # kiểm thử câu hỏi có đáp án biết trước
```

`update` chạy lại được nhiều lần mà kết quả vẫn vậy. Lệnh này:
1. xác định phiên bản: `--version`, nếu không có thì đọc từ iPhone, nếu máy không kết nối thì lấy từ manifest;
2. dò lại release notes, trang bảo mật và trang Updates của major đó;
3. tải User Guide. Nếu phiên bản iOS đã đổi so với manifest thì tải lại toàn bộ; nếu không thì chỉ tải trang còn thiếu (`--refresh-guide` hoặc `--guide-max-age N` để ép tải lại). Mỗi trang có hash nội dung để ghi nhận trang mới, trang đã đổi, trang Apple đã gỡ. Lượt tải lại bị ngắt thì chạy tiếp được, vì trang đã tải cho phiên bản đích sẽ được bỏ qua;
4. build lại DB, ghi manifest và CHANGELOG.

Tải song song 6 luồng (khoảng 25 phút cho 985 trang), mỗi request cách nhau tối thiểu 0,4 giây, tự lùi khi gặp HTTP 429. Chỉnh bằng `IOS_INDEX_WORKERS` và `IOS_INDEX_DELAY`.
Trang lỗi không làm hỏng cả lượt: chạy `update` lần nữa sẽ tải lại đúng các trang còn thiếu.

## Giới hạn

- Tìm theo từ khoá (BM25), không dùng embedding. Truy vấn bằng **từ khoá tiếng Anh** là tốt nhất (tên tính năng, app, mục Settings).
  Tiếng Việt chỉ hiểu được các cụm có trong `vi_aliases.json`.
- User Guide là bản Apple đang đăng, có thể đã có nội dung của bản mới hơn máy. Muốn biết tính năng nào có từ bản nào thì dựa vào `updates` và `release-notes`.
- `devicectl` báo build `24C69` (trường `osBuildUpdate`), khác build công khai trên gdmf (`24C6069`). Nội dung chỉ mục theo bản công khai.
- `UPDATES_PAGE` (About iOS 27 Updates) gán cứng theo major. Lên iOS 28 thì `update` báo lỗi nguồn `updates` cho tới khi sửa ID bài.
- Nội dung thuộc bản quyền Apple, chỉ giữ cục bộ (gitignore) để tra cứu. Đừng commit `raw/` hay `index.sqlite`.

# source_ingestion

Module đọc SODA3 bằng POST với `SOCRATA_APP_TOKEN`. [Khoảng tháng và scope](stage1_period_scope.md) quyết định tải cohort hay mọi dòng sách thuộc mapping. Việc ghi và xác minh snapshot do [`raw_snapshot`](raw_snapshot.md) đảm nhiệm; mỗi lần tải tạo thư mục mới và không ghi đè snapshot cũ.

Code được chia theo trách nhiệm: `client.py` gọi SODA3, `selection.py` quản lý truy vấn/cohort, `overview.py` và `detail.py` trích xuất từng luồng, `extract.py` điều phối một tháng, `audit.py` kiểm tra toàn dải. `ingest.py` chỉ giữ các import tương thích với code cũ.

## Chạy

Ví dụ sau tải [kỳ MVP](mvp_validation.md) từ thư mục gốc sau khi đã [cài môi trường](../README.md#cài-đặt) và cấu hình `SOCRATA_APP_TOKEN` trong `.env`.

```powershell
$env:PYTHONPATH = "src"
$py = ".\.venv\Scripts\python.exe"
& $py -m modules.source_ingestion run --start 2023-01 --end 2025-12 --detail-scope SELECTED_DETAIL --stream both --resume
& $py -m modules.source_ingestion audit --start 2023-01 --end 2025-12 --detail-scope SELECTED_DETAIL
```

Xem [cách tải lịch sử vào Raw](stage1_period_scope.md#tải-lịch-sử-vào-raw) để lấy toàn bộ chi tiết từ 04/2005. `run` tự tạo cohort khi cần. `audit` tìm tháng cuối trên đĩa nếu không truyền tháng cụ thể.

`run` mặc định dùng cohort và truy vấn SPL để xác định tháng đã kết thúc gần nhất có dữ liệu. `ALL_ELIGIBLE_DETAIL` bỏ qua bước tạo cohort, phân trang theo `:id` và đối soát tổng độc lập.

| Tùy chọn | Tác dụng |
| --- | --- |
| `--start` và `--end` | Giới hạn hai đầu khoảng tháng, tính cả tháng biên |
| `--stream` | Chọn `overview`, `detail` hoặc `both` |
| `--page-size` | Số dòng mỗi trang |
| `--title-batch-size` | Số tiêu đề mỗi lô khi truy vấn cohort |
| `--resume` | Dùng lại snapshot `COMPLETE` hợp lệ có cùng quy tắc trích xuất. Bỏ cờ này khi cần kiểm tra dữ liệu SPL đã sửa hồi tố |

`audit` xác minh cả hai luồng theo tháng, checksum, số dòng, tổng lượt và mapping. Với cohort, audit kiểm tra khóa theo chính sách alias. Với toàn bộ chi tiết, audit đối chiếu số dòng và lượt theo định dạng. Báo cáo `ingestion_audit.json` nằm dưới `--raw-root`. Mã thoát 2 cho biết còn lỗi chặn.

`python -m modules.raw_snapshot verify <thư_mục_snapshot>` xác minh một snapshot cục bộ mà không cần mạng hay token.

`python -m modules.raw_snapshot compare <snapshot_A> <snapshot_B>` xác minh và so sánh nội dung logic của hai snapshot cùng tháng/scope, bỏ qua khác biệt thứ tự dòng và cách chia part. Exit code 0 là cùng nội dung; 3 là khác nội dung và cần xem nguồn có cập nhật ngược hay không. Lệnh này chạy offline.

## Dữ liệu và giới hạn

- `monthly_overview`: file `part-*.jsonl.gz` gồm các nhóm nguồn `materialtype × usageclass` thuộc [mapping v2](material_type_review.md). `row_count` trong manifest là số nhóm Raw; `source_row_count` là số bản ghi nguồn đủ điều kiện. `source_totals` được truy vấn độc lập và đối soát với tổng nhóm. `format_totals` tổng hợp theo `PRINT_BOOK`, `EBOOK`, `AUDIOBOOK` và `COMIC` khi có dữ liệu; `source_material_distribution` giữ đủ nhóm kể cả mã ngoài mapping để rà soát.
- `book_details` với `SELECTED_DETAIL` dùng cohort gồm tối đa 1.000 tuple `(title, creator, materialtype, checkouttype)` xếp theo tổng checkouts năm 2023. Mỗi tháng truy vấn theo từng nhóm title, phân trang bằng `ORDER BY :id`, đối soát số dòng và checkouts của mỗi nhóm title với nguồn, rồi chỉ lưu những dòng khớp cohort. Quy tắc `v3_ebook_audiobook_case_alias` chuẩn hóa `Ebook → EBOOK` và `Audiobook → AUDIOBOOK` khi đối chiếu cohort. Raw giữ nguyên mã gốc. Đây chỉ là alias của mã định dạng, không chứng minh các dòng là cùng ấn bản. Các dòng trùng tuple vẫn được giữ nguyên. `:id` là ID nội bộ nguồn; thứ tự dòng qua các part là `source_row_number` 1-based khi nạp Bronze. `coverage_percent` và `coverage_by_format_percent` đo độ phủ checkouts của cohort so với tổng đủ điều kiện.
- Manifest ghi `snapshot_id`, URL, query, phiên bản mapping/config/matching, log trang, hash SHA-256 và số dòng từng part. Chỉ ghi `COMPLETE` sau khi tự xác minh checksum, số dòng và đối soát. Lỗi tải hoặc đối soát để lại manifest `FAILED`. Tháng cũ có thể tải lại thành snapshot mới; downstream chọn snapshot COMPLETE mới nhất theo tháng và scope, không cộng dồn.
- `reviewed_excluded_material_types` trong `configs/source_ingestion.json` chứa 67 mã đã chốt ngoài phạm vi. Không tách mã ghép hoặc đưa bản ghi trở lại dựa trên tiêu đề. Mã mới được liệt kê ở `unreviewed_material_types`; `ingestion_audit.json` tổng hợp số tháng, dòng và lượt mượn theo từng mã tại `material_type_review`. Cần rà soát từng mã trước khi thêm vào mapping hoặc danh sách loại trừ. `mapping_review_status` trong snapshot phản ánh chính sách tại lúc tải; trạng thái hiện hành để công bố là `current_mapping_review_status` trong audit, được tính từ cấu hình duyệt mới nhất. Xem [quyết định và giới hạn phạm vi](material_type_review.md).

Snapshot và cohort trong `data/raw/` không đưa vào Git; giữ bản sao và checksum khi nộp bằng chứng. `source_ingestion` chưa nạp PostgreSQL hoặc publish Gold: đó là trách nhiệm các module sau. API có thể sửa dữ liệu trong lúc đang phân trang; thứ tự `:id`, tổng nguồn và ID biên trang giúp phát hiện nhiều sai lệch nhưng không đảm bảo snapshot giao dịch của phía Socrata. Tải lại kỳ bị lệch.

## Kết quả kiểm chứng ngày 25/12/2026

- [MVP](mvp_validation.md) có 36 snapshot tổng quan với 180 nhóm nguồn và 36 snapshot chi tiết với 32.654 ID riêng biệt. Cohort đóng băng tại `cohort_2023_v2_2026_12_25.jsonl` gồm 1.000 khóa.
- [Kiểm thử toàn phạm vi](stage1_period_scope.md#kết-quả-kiểm-thử) dùng 626.578 dòng chi tiết thật của bốn tháng, bao phủ cả tám mã. Tổng số dòng và lượt mượn từng định dạng khớp với nguồn.
- Xem [hợp đồng dữ liệu](data_contract.md), [khảo sát nguồn](project_foundation.md) và [SODA3 Query API](https://dev.socrata.com/docs/queries/).

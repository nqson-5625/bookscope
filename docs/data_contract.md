# Hợp đồng dữ liệu tổng quan

[Nguồn SPL](project_foundation.md) dùng tên trường viết thường qua SODA3. Các quy tắc chuẩn hóa và khóa chi tiết được mô tả trong [hợp đồng Silver](silver_contract.md) và [hợp đồng Gold](gold_contract.md).

| Field nguồn | Kiểu dự kiến | Quy tắc | Vai trò |
| --- | --- | --- | --- |
| `usageclass` | text | Giữ mã gốc để đối soát nhóm nguồn | format/context |
| `checkouttype` | text | Giữ nguyên giá trị nguồn khi tạo khóa sách | grain |
| `materialtype` | text | [Mapping v2](material_type_review.md) giữ 8 mã chính xác thuộc `PRINT_BOOK`, `EBOOK`, `AUDIOBOOK`, `COMIC` | eligibility |
| `checkoutyear`, `checkoutmonth` | integer dạng chuỗi/số | Năm trong phạm vi, tháng 1–12; tạo `month_start` | time |
| `checkouts` | integer dạng chuỗi/số | Không âm; zero khác missing | measure |
| `title` | text | Không rỗng với detail; giữ nguyên và có search field riêng | identity/display |
| `creator` | text nullable | Missing được đo và ghi cờ; không tự gán tác giả | identity/context |
| `isbn` | text nullable | Có thể nhiều ISBN hoặc thiếu; không dùng làm khóa toàn cục | metadata |
| `subjects` | text nullable | Có thể nhiều giá trị; không join trước khi aggregate | metadata |
| `publisher`, `publicationyear` | text nullable | Giữ nguyên chuỗi nguồn | metadata |

| Lớp | Grain và khóa | Bắt buộc/đối soát | Truy vết |
| --- | --- | --- | --- |
| Raw | Một snapshot theo stream × tháng × scope; nhiều part | JSONL.gz đọc được; SHA-256 và số dòng khớp; trạng thái COMPLETE | `snapshot_id`, query, source URL, extracted_at, code/config version, page log |
| Bronze | Một dòng nguồn × snapshot; unique `(snapshot_id, source_row_number)` | Payload JSONB và số dòng bằng Raw | `raw_path`, `snapshot_id`, `source_row_number` |
| Silver | Một nhóm overview hoặc một dòng detail hợp lệ theo snapshot; không dedup detail theo metadata | Kỳ/checkouts/mapping hợp lệ, quarantine có reason; đối soát từng snapshot | source key, snapshot, scope, mapping/contract version |
| Gold overview | `month_start × format_key × scope_id × data_version` | Không trùng key; tổng checkouts đối soát theo đúng scope | publication/data version, source snapshot |
| Gold detail | `book_record_key × month_start × format_key × scope_id × data_version` | Không trùng grain; không nhân bản do Subjects | source identity, mapping version |
| DS | Book/key × evaluation month × scope × data/model version | Score có components, evidence, reliability, reason/limitation codes | Gold version và incident policy |

KPI của [Gold](gold_kpi_spec.md) dùng một trong hai phạm vi chi tiết. `SELECTED_DETAIL` chỉ chứa các dòng phù hợp với cohort 2023. `ALL_ELIGIBLE_DETAIL` bao phủ tất cả dòng thuộc mã sách được duyệt. Trong cả hai trường hợp, lượt chi tiết đã nằm trong tổng quan.

`raw_snapshot.iter_rows` chỉ phát các dòng từ snapshot `COMPLETE` đã xác minh. Mỗi dòng có `snapshot_id`, `source_row_number` (đánh số từ 1 theo thứ tự part trong manifest), `raw_path` và payload gốc; `bronze_loading` dùng cặp `(snapshot_id, source_row_number)` làm khóa kỹ thuật. Với overview, `row_count` là số nhóm Raw để nạp Bronze, còn `source_row_count` là số dòng SODA3 bên dưới các nhóm.

DDL PostgreSQL của `ops.data_snapshots`, `bronze.load_batches` và `bronze.checkout_records` nằm trong [thiết kế database](database.md). `bronze.snapshot_load_reconciliation` chỉ tính bản ghi từ batch `COMPLETE`, kiểm tra số dòng Bronze, tổng `checkouts` và, với overview, tổng `row_count` nguồn trước khi đưa snapshot sang Silver.

Đối soát số dòng và lượt mượn theo từng tháng, định dạng và phạm vi. Thiếu ISBN hoặc chủ đề sinh `WARN`. Lỗi lượt mượn, khóa, checksum hoặc đối soát sinh `BLOCK`. Gold chỉ công bố khi DQ đạt. Nếu snapshot mới nhất không hợp lệ, bản đã công bố vẫn phục vụ cho tới khi có bản mới đạt kiểm tra.

Trong [MVP đã công bố](mvp_validation.md), 2.308 nhóm khóa sách × tháng có nhiều ID nguồn. Giữ từng dòng qua Raw, Bronze và Silver. Gold cộng lượt theo khóa sách và tháng, giữ lineage từng dòng và không dùng ISBN hoặc Subjects để xóa trùng.

Khi truy hồi cohort qua các tháng, ingestion áp dụng hai alias `Ebook → EBOOK` và `Audiobook → AUDIOBOOK` vì nguồn dùng hai cách viết ở những tháng khác nhau. Khi tạo khóa Gold, cùng quy tắc alias được áp dụng. Raw luôn giữ `materialtype` gốc và báo số dòng/lượt mượn được ghép bằng alias. Các mã in khác như `BOOK`, `REGPRINT`, `LARGEPRINT` vẫn là các giá trị phân biệt trong tuple cohort.

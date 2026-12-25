# Silver Data Contract và Logical Schema — v1_2026_11_03

[Silver](silver_transformation.md) xử lý hai luồng cho mỗi tháng trong [khoảng đã chọn](stage1_period_scope.md). `contract_version` định danh quy tắc Silver. `mapping_version` định danh riêng [phạm vi sách](material_type_review.md).

## Phạm vi, grain và khóa

| Quan hệ logic | Grain | Khóa duy nhất | Vai trò |
| --- | --- | --- | --- |
| `silver.overview_groups` | Một nhóm nguồn `materialtype × usageclass` trong một snapshot `monthly_overview` | `(snapshot_id, source_row_number)`; kiểm tra thêm `(snapshot_id, materialtype_raw, usageclass_raw)` | Tổng `checkouts` và `source_row_count` của toàn bộ sách đủ điều kiện, scope `ALL_ELIGIBLE_AGG` |
| `silver.detail_records` | Một dòng nguồn trong một snapshot `book_details` | `(snapshot_id, source_row_number)`; kiểm tra thêm `(snapshot_id, source_id)` với `source_id = payload[':id']` | Dòng của cohort `SELECTED_DETAIL` hoặc toàn bộ `ALL_ELIGIBLE_DETAIL` |
| `silver.quarantine_records` | Một lỗi trên một dòng Bronze theo phiên bản rule | `(snapshot_id, source_row_number, rule_code, contract_version)` | Lưu mọi dòng bị từ chối, nhiều reason nếu cần |
| `silver.snapshot_quality` | Một snapshot theo contract version | `(snapshot_id, contract_version)` | Số dòng hợp lệ/reject, tổng và kết quả gate |

Không dùng `title`, `creator`, `materialtype`, `checkouttype`, ISBN hay Subjects
để xóa trùng detail. Nhiều dòng cùng tuple là hợp lệ; `:id` chỉ là khóa kiểm
tra trong snapshot, chưa chứng minh là định danh sách/ấn bản ổn định qua tháng.
[Gold](gold_contract.md) tạo `book_record_key` và cộng lượt theo khóa sách × tháng. Tổng quan và chi tiết phải được đối soát riêng.

## Cột chuẩn hóa

Mọi dòng Silver hợp lệ có `snapshot_id` (text), `source_row_number` (bigint),
`stream`, `scope_id`, `month_start` (date, ngày 1), `raw_path`,
`materialtype_raw` (text giữ nguyên), `format_key` (`PRINT_BOOK`, `EBOOK`, `AUDIOBOOK`, `COMIC`),
`usageclass_raw` (text giữ nguyên), `usage_class` (text sau trim, không đổi
hoa/thường), `checkouts` (bigint không âm), `mapping_version` lấy từ
`ops.data_snapshots`, và `contract_version = v1_2026_11_03`. `month_start` lấy
từ `ops.data_snapshots.period`, không suy từ ngày chạy dbt.

| Quan hệ | Cột thêm | Quy tắc |
| --- | --- | --- |
| `overview_groups` | `source_row_count` bigint | Parse `payload.row_count`, phải > 0; đây là **số dòng nguồn bên dưới nhóm**, không phải số dòng Bronze. |
| `detail_records` | `source_id`, `title_raw`, `title_display`, `title_search`, `creator_raw`, `creator_display`, `checkouttype_raw`, `checkout_type`, `isbn_raw`, `subjects_raw`, `publisher_raw`, `publication_year_raw` | `source_id` lấy từ `:id`; `title_display`/`creator_display` trim; `title_search` lower + gộp khoảng trắng để tìm kiếm, tuyệt đối không làm khóa; các metadata khác giữ chuỗi nguồn, missing thành NULL. `checkout_type` trim nhưng giữ nguyên hoa/thường. |

`materialtype_raw` chỉ nhận [8 mã được duyệt](material_type_review.md).
`silver.format_map` chứa mã gốc, `format_key`, `material_family` và `mapping_version`.
Khi đối chiếu cohort, `v3_ebook_audiobook_case_alias` áp dụng hai alias
`Ebook → EBOOK` và `Audiobook → AUDIOBOOK`. Silver giữ mã gốc và không
tách mã ghép. Mapping hiện hành là `v2_2026_12_25`. Khi version ở registry khác version
được duyệt, chặn snapshot cho đến khi cập nhật rule và audit.

## Chọn snapshot hiệu lực

1. Xét riêng từng `(stream, scope_id, period)`; stream/scope phải là
   `monthly_overview/ALL_ELIGIBLE_AGG` và `book_details` với `SELECTED_DETAIL` hoặc `ALL_ELIGIBLE_DETAIL`.
2. Snapshot ứng viên phải có `status = COMPLETE`, đúng mapping version và
   `bronze.snapshot_load_reconciliation.ready_for_transform = true`. Gate này
   xác nhận batch COMPLETE, số dòng, tổng checkouts và `source_row_count` của
   overview; kiểm tra hash manifest vẫn thuộc Raw audit.
3. Chọn **một** snapshot mới nhất theo `completed_at DESC, extracted_at DESC,
   snapshot_id DESC`. Nếu snapshot COMPLETE mới hơn chưa qua gate, đánh dấu
   tháng/scope bị chặn, không âm thầm quay về bản cũ để publish. Một lần chạy
   ghi hai `snapshot_id` mỗi tháng để có thể tái lập.
4. Mỗi lần chạy chỉ dùng một scope chi tiết. Raw audit kiểm tra checksum cohort và alias cho `SELECTED_DETAIL`. Với `ALL_ELIGIBLE_DETAIL`, Raw audit so khớp số dòng và lượt mượn từng định dạng với tổng quan.

## Validation và quality gate

| Rule | Mức | Xử lý |
| --- | --- | --- |
| `SNAPSHOT_NOT_READY`, `VERSION_MISMATCH`, thiếu tháng/scope | BLOCK snapshot | Không đọc sang Silver/publish; snapshot có ID được ghi vào `snapshot_quality`, tháng thiếu ID được ghi ở `pipeline_gate` và `run_snapshot_selection`. |
| `INVALID_PERIOD`, `INVALID_CHECKOUTS`, `BIGINT_OVERFLOW`, `UNKNOWN_MATERIAL`, `BLANK_USAGE_CLASS` | BLOCK row và snapshot | Đưa dòng vào quarantine, kèm mã rule và payload; không cộng dòng lỗi. |
| `INVALID_SOURCE_ROW_COUNT`, `DUPLICATE_OVERVIEW_GROUP` | BLOCK row và snapshot | Overview cần `row_count > 0`, mỗi nhóm nguồn duy nhất trong snapshot. |
| `DETAIL_PERIOD_MISMATCH`, `MISSING_SOURCE_ID`, `DUPLICATE_SOURCE_ID`, `BLANK_TITLE`, `BLANK_CHECKOUT_TYPE` | BLOCK row và snapshot | Detail phải có year/month đúng `period`, ID và title/checkout type có nội dung; giữ tất cả dòng khác nhau cùng tuple. |
| `MISSING_CREATOR`, `MISSING_ISBN`, `MISSING_SUBJECTS`, `MISSING_PUBLISHER`, `MISSING_PUBLICATION_YEAR` | WARN | Giữ dòng với NULL; ghi số lượng, không tự điền metadata. |
| Sai số dòng/tổng `checkouts`/tổng `source_row_count` với manifest, hoặc trùng khóa Silver | BLOCK snapshot | Đối soát **theo snapshot** và theo `month_start × format_key` trong cùng scope; không che sai lệch bằng cách gộp khác scope. |

Chỉ parse số nguyên thập phân không dấu, không âm, nằm trong `bigint`; `0`
checkouts hợp lệ và khác NULL. Không ép giá trị sai thành 0. Overview không có
`checkoutyear/checkoutmonth` trong payload nên kỳ lấy từ registry; detail phải
kiểm tra hai cột nguồn khớp kỳ đó. Mọi dòng Bronze của snapshot được phân
loại vào valid hoặc quarantine với snapshot `READY`, không mất dòng. Gate pass khi reject = 0,
không có lỗi cấp snapshot, các khóa duy nhất và tổng khớp Bronze/manifest.
WARN được thống kê riêng, không làm mất dòng. `silver_transformation` hiện
thực các rule này bằng model và dbt tests trước khi Gold dùng dữ liệu.

## Quarantine và truy vết

Mỗi bản ghi quarantine giữ `snapshot_id`, `source_row_number`, `stream`,
`scope_id`, `month_start`, `rule_code`, `contract_version`, `raw_path`,
`source_payload` JSONB, `observed_value` (nếu có) và thời điểm chạy. Không
sửa/xóa Bronze. Quarantine phải idempotent theo khóa logic; khi sửa rule, tạo
version mới và chạy lại snapshot. `snapshot_quality` ghi số Bronze, valid,
reject, số WARN, tổng checkout/source-row ở từng phía, `mapping_version`,
`contract_version`, trạng thái PASS/BLOCK và lý do. Mọi reject dù chỉ một dòng
đều chặn công bố của snapshot; không dùng tổng thiếu hụt làm số liệu Gold.

Các source dbt tương ứng đã khai báo tại
[`dbt_bookscope/models/sources.yml`](../dbt_bookscope/models/sources.yml).

[Kết quả MVP ngày 25/12/2026](mvp_validation.md) ghi nhận 72 snapshot với mapping `v2_2026_12_25`, 0 dòng cách ly và 0 dòng dư theo khóa kỹ thuật.

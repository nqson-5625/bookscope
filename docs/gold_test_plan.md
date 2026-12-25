# Gold Test Plan — v2_2026_12_25

Các kiểm thử đã triển khai trong `dbt_bookscope/models/gold/schema.yml`,
`dbt_bookscope/tests/gold/`, `src/modules/gold_analytics_marts/validation.py`
và `tests/test_gold_analytics_marts.py`. Mọi phép kiểm BLOCK chạy trên cùng
`build_id` và các snapshot đã pin trước promotion; khi đủ điều kiện,
`data_version` được tính từ output digest. Query chỉ đọc `silver.dq_approved_*`
khi DQ gate PASS. Số tháng, snapshot, cặp tháng × định dạng và khóa sách phụ thuộc dữ liệu của lần chạy.

| Nhóm | Kiểm thử và kết quả mong đợi | Gate |
| --- | --- | --- |
| Input | DQ gate PASS, `source_state_matches=true`, hai snapshot mỗi tháng, đúng phiên bản Silver, DQ và cohort nếu được chọn; thay source sau pin làm fail. | BLOCK |
| Overview reconciliation | Theo `month_start × format_key × ALL_ELIGIBLE_AGG`: Gold checkouts = `SUM(Silver.checkouts)`, source rows = `SUM(source_row_count)`, group count = `COUNT(*)`; tổng Gold/lineage cũng khớp. | BLOCK |
| Detail reconciliation | Mỗi dòng Silver detail map đúng một `book_source_lineage`; theo snapshot, tháng, format và `book_record_key`, `SUM(checkouts)`/`COUNT(*)` của Gold bằng Silver. Nhiều dòng cùng tuple phải được cộng, không mất hoặc nhân dòng. | BLOCK |
| Grain/keys | Không trùng PK composite của fact, feature, lineage, `publication_snapshots`; số khóa sách bằng số tuple đã chuẩn hóa; FK tới publication, month, format và book. | BLOCK |
| Identity | `Ebook`/`EBOOK` và `Audiobook`/`AUDIOBOOK` cùng tuple → cùng key theo từng cặp; `BOOK` khác `REGPRINT`; NULL creator khác chuỗi rỗng; title khác hoa/trắng giữ key khác; thay `source_id` không đổi key; mỗi hash chỉ một tuple. | BLOCK |
| Scope/format | Không cộng overview và detail như cùng tổng; `cohort_coverage ∈ [0,1]` theo cùng tháng/format; material mapping nhất quán. | BLOCK |
| KPI correctness | Fixture độc lập cho MoM/YoY/MA3/rolling 3m/growth 3m, format share; tỷ trọng các định dạng cộng thành 1 khi mẫu số > 0; kiểm tra tháng thiếu, zero, mẫu số 0, kỳ cách quãng, năm trước thiếu, nhiều dòng nguồn. | BLOCK |
| Missing vs zero | Fact book không có dòng khi không quan sát; feature calendar spine có `observed=false`, `checkouts=NULL`. Dòng nguồn checkouts 0 vẫn `observed=true`, giá trị 0. | BLOCK |
| Temporal leakage | Không dùng cohort chọn từ cả năm 2023 để đánh giá/backtest trước `2023-12`; kỳ sự cố chỉ gắn cờ theo policy, không tự sửa số nguồn. | BLOCK |
| Replay/idempotency | Hai build cùng selection/rules/output cho cùng `data_version`, cùng digest và cùng số dòng; không duplicate fact/lineage; version cũ còn nguyên. | BLOCK |
| Publication | Snapshot mới chưa DQ duyệt, DQ revision đổi, thiếu snapshot bắt buộc, Gold test fail hoặc digest collision: không đổi `current_publication`; PUBLISHED cũ vẫn đọc được. | BLOCK |
| Published Dimension | UPDATE/DELETE mọi dòng `dim_month`, `dim_format`, `dim_book_record` đã được version PUBLISHED dùng phải bị chặn; INSERT dòng mới hợp lệ được phép. TRUNCATE bị chặn. | BLOCK |
| Concurrent builds | Hai Gold build cùng khởi chạy được thực hiện tuần tự; mỗi build có `manifest.json`/`run_results.json` riêng, invocation ID và artifact checksum đúng `build_id`; version cũ và pointer không đổi khi replay. | BLOCK |

Fixture lỗi DB dùng transaction riêng và rollback. dbt build chạy 8 models,
31 schema/singular tests; runner kiểm tra đủ danh tính model/test trong
`run_results.json` và `manifest.json`, đối soát lại với Silver, tính digest
trên staging, so với bản versioned sau khi copy và khóa DQ/source state trước
promotion. Bằng chứng dbt, validation, digest và trạng thái từng build được
lưu ở `ops.gold_builds`; test độc lập so Python reference với KPI thực tế.
Xem [kết quả MVP](mvp_validation.md) và [phạm vi đã kiểm thử với dữ liệu lịch sử](stage1_period_scope.md#kết-quả-kiểm-thử). Chỉ công bố khi mọi phép kiểm bắt buộc đạt. Cảnh báo metadata được báo riêng.

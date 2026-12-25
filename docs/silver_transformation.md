# silver_transformation

Module dùng dbt trên PostgreSQL để chuẩn hóa hai stream Bronze theo
[Silver Data Contract](silver_contract.md). [Phạm vi của run](stage1_period_scope.md) gồm tổng quan `ALL_ELIGIBLE_AGG` và một trong hai scope chi tiết `SELECTED_DETAIL` hoặc `ALL_ELIGIBLE_DETAIL`. Các dòng detail cùng tuple metadata vẫn được giữ riêng.

## Chạy

Từ gốc repo, sau khi [cài dbt](dbt_setup.md), khởi động PostgreSQL, nạp đủ
Bronze và giữ Raw snapshot/cohort tại `data/raw/`:

```powershell
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe -m modules.silver_transformation run
.\.venv\Scripts\python.exe -m modules.silver_transformation status
```

`run` xác minh offline Raw, mapping và cohort nếu được chọn, đối chiếu các
`snapshot_id` mới nhất, `ready_for_transform` và SHA-256 manifest đã đăng ký
trong PostgreSQL; sau đó chạy `dbt build`. Exit code khác 0 là gate thất bại.
`status` trả JSON tổng hàng, lượt mượn, reject/WARN và trạng thái gate.
Lệnh `python scripts/run_dbt.py build` chạy trực tiếp dbt nhưng không thực hiện
bước đối chiếu Raw với registry của CLI này.

Các [kiểm thử SQL riêng của Silver](../dbt_bookscope/tests/silver/) kiểm tra tính duy nhất của khóa, giới hạn `bigint` và danh sách snapshot được chọn. Các kiểm thử theo cột nằm trong [schema.yml](../dbt_bookscope/models/silver/schema.yml).

## Model và truy vết

| Model | Trách nhiệm |
| --- | --- |
| `format_map`, `int_snapshot_selection`, `int_validated_rows` | Mapping 8 mã thành 4 định dạng và 3 nhóm, chọn snapshot mới nhất theo tháng/scope, parse số an toàn và gắn reason/WARN cho từng dòng. |
| `overview_groups`, `detail_records` | Dòng hợp lệ, khóa `(snapshot_id, source_row_number, contract_version)`; incremental để giữ snapshot/version cũ. |
| `quarantine_records` | Một dòng mỗi blocking reason, giữ JSONB và `raw_path`, incremental theo khóa logic. |
| `warning_counts`, `format_reconciliation`, `snapshot_quality` | Đếm WARN, đối soát theo snapshot × format và tổng với manifest, ghi PASS/BLOCK. |
| `run_snapshot_selection` | Lưu hai snapshot ID/trạng thái mỗi tháng cho mỗi dbt invocation để tái lập. |
| `pipeline_gate`, `active_overview_groups`, `active_detail_records` | Chỉ mở dữ liệu hiện hành khi mọi tháng/scope đều PASS; snapshot mới chưa sẵn sàng làm gate BLOCK. |

`snapshot_quality` và các bảng dữ liệu giữ bản ghi theo contract version.
`run_snapshot_selection` là lịch sử append theo `invocation_id`. Các view
`active_*` chỉ dùng snapshot mới nhất, contract version hiện hành và gate PASS.
Gold chỉ đọc hai view `silver.dq_approved_*` khi DQ Gate PASS, pin snapshot
theo build và lưu provenance ở [publication](gold_analytics_marts.md).
Sau Silver, chạy [module Data Quality](data_quality.md) để đối soát độc lập
với manifest Raw theo từng định dạng và mở `silver.dq_approved_*` cho Gold.

## Kết quả MVP ngày 25/12/2026

`pipeline_gate` đạt 72/72 snapshot. Silver giữ 180 nhóm tổng quan đại diện cho 7.297.881 dòng nguồn và 24.957.231 lượt. 32.654 dòng chi tiết thuộc cohort có 2.080.735 lượt. Không có dòng bị cách ly. Xem [báo cáo đối soát MVP](mvp_validation.md) và [kiểm tra dữ liệu lịch sử](stage1_period_scope.md#kết-quả-kiểm-thử).

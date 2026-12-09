# Nghiệm thu `trend_analytics` — 09/12/2026

**Quyết định: PASS cho riêng module `trend_analytics` trên Gold publication hiện
hành.** Mốc G4 toàn phần còn cần nghiệm thu `incident_awareness`. Tài liệu
[BookScope](BookScope.pdf), mục 8.1–8.4 và 11, yêu cầu trend, robust anomaly,
phân biệt 0/missing/insufficient history và không suy diễn nguyên nhân. Hợp
đồng thực thi ở [hướng dẫn module](trend_analytics.md).

## Phạm vi và provenance

| Mục | Bằng chứng | Kết quả |
| --- | --- | --- |
| Nguồn Gold | `data_version=054b82c4b0f5be802d27f72d6537e480ba09aadef824206e6def46a3ee801fee`, `PUBLISHED`; output SHA-256 `1c588aa7c76d2a09686d7c3d7a2c6c07bb1ab0ce6dcab06408f6f790a3bd3e3a` | PASS |
| DQ nguồn | `ops.dq_gate`: PASS, 72/72 period-scopes, 0 BLOCK | PASS |
| Quy tắc trend | `rules_version=trend_v3_2026_12_09`; `ops.current_trend_run` trỏ đúng phiên bản Gold hiện hành | PASS |
| Kết quả | 72 overview rows = 36 tháng × 2 format; 36.000 book rows = 1.000 tuple × 36 tháng | PASS |
| Grain/scope | PK/FK và CHECK trong `sql/trend_analytics/001_trends.sql`; view hiện hành có đúng 36 tháng, 2 format và 1.000 book keys | PASS |
| Tổng overview | 17.042.420 checkouts, cùng tổng Gold hiện hành | PASS |

## Phép tính và bằng chứng âm

| Kiểm tra | Kết quả |
| --- | --- |
| Fixture `[10,20,30,20,30,40]` cho growth 3 tháng = 0,5; thêm giá trị tương lai không đổi kết quả cũ | PASS |
| Tháng thiếu cắt chuỗi; 0 quan sát khác NULL; mẫu số 0 cho `NEW_ACTIVITY`/`NO_ACTIVITY` với ratio NULL | PASS |
| MAD=0 hoặc lịch sử chưa đủ không tạo Z-score; ngưỡng absolute delta ngăn gán anomaly chỉ vì tỷ lệ lớn | PASS |
| SQL window độc lập đối chiếu `growth_status` và `growth_3m` trên toàn bộ 36.000 book rows | 0 sai khác |
| `ds.current_book_trends` khớp Gold `checkouts`, `observed`, `format_key` theo khóa | 0 sai khác |
| 4.598 book-month không quan sát giữ NULL và nhãn `MISSING`; trạng thái NULL/growth không nhất quán | 0 sai khác |
| 7 overview và 1.843 book anomaly labels (`HIGH`/`LOW`); nhãn vi phạm `|z|>3` hoặc ngưỡng sai khác tuyệt đối | 0 vi phạm |
| `run` với `data_version` không PUBLISHED | exit 1, không tạo trend run |

Anomaly label là tín hiệu thống kê, **không phải nhãn nguyên nhân hoặc ground
truth**. Không có book-month quan sát với checkouts bằng 0 trong Gold hiện tại;
quy tắc zero được chứng minh bằng fixture. Cohort là tuple đã chọn, không thể
suy rộng 1.843 nhãn bất thường thành số đầu sách bất thường của toàn thư viện.

## Replay, lưu trữ và an toàn

- `validate` so 72 + 36.000 dòng với digest
  `f1336a8fa22af90231d7fc01c9db7c0341cddd59c3c61d154aed3c4d4b87099c`.
  `replay` tính lại từ Gold và trả `REPRODUCED`; `run` lần hai trả `REUSED`.
- Trong transaction rollback, UPDATE/DELETE trend fact đã `SUCCEEDED`, UPDATE
  metadata của run, INSERT bổ sung và TRUNCATE bị trigger từ chối. Fixture run
  `FAILED` không thể thành con trỏ hiện hành. Lỗi tiêm sau khi chèn overview
  nhưng trước book rows rollback toàn bộ fact và giữ nguyên con trỏ; sau
  rollback không còn fixture trong DB.
- Các bản thử `v1` và `v2` còn lưu dưới cùng `data_version`; chỉ `v3` là con
  trỏ hiện hành. View `ds.current_*_trends` chỉ trả kết quả của con trỏ này.
- Replay có đo `tracemalloc` trên máy kiểm thử: 8,853 giây, peak Python
  allocations 46,5 MiB. Đây không phải peak RSS toàn tiến trình hoặc RAM
  PostgreSQL; kết quả chỉ chứng minh phần cấp phát Python được đo.

## Chạy trên dữ liệu thực sau nghiệm thu

Ngày 09/12/2026, Gold hiện hành vẫn là version nêu trên, DQ gate `PASS`
(72/72, 0 BLOCK, source state khớp). Chạy CLI `run` với cấu hình mặc định trả
`SUCCEEDED`, `current=true`, `outcome=REUSED`; vì Gold, code và cấu hình không
đổi, module tái sử dụng đúng 72 + 36.000 dòng thay vì chèn trùng.
`validate` xác nhận digest `f1336a8fa22af90231d7fc01c9db7c0341cddd59c3c61d154aed3c4d4b87099c`;
`replay` trả `REPRODUCED` cùng digest. Sau đó chạy lại 11/11 test unit và
PostgreSQL integration: tất cả đạt, gồm đối chiếu SQL độc lập, rollback lỗi
tiêm và bảo vệ dữ liệu đã công bố.

## Lệnh kiểm tra lại

```powershell
$env:PYTHONPATH = 'src'
$env:BOOKSCOPE_TEST_DB = '1'
.\.venv\Scripts\python.exe -m unittest tests.test_trend_analytics -v
.\.venv\Scripts\python.exe -m modules.trend_analytics status
.\.venv\Scripts\python.exe -m modules.trend_analytics validate --publication 054b82c4b0f5be802d27f72d6537e480ba09aadef824206e6def46a3ee801fee --rules-version trend_v3_2026_12_09
.\.venv\Scripts\python.exe -m modules.trend_analytics replay --publication 054b82c4b0f5be802d27f72d6537e480ba09aadef824206e6def46a3ee801fee
```

11/11 unit và PostgreSQL integration tests của module đạt. Full suite mặc định
đạt 79/79 test (37 test tích hợp được skip theo cấu hình). Test unit Data
Quality đã dùng fixture Silver độc lập với `dbt_bookscope/target/`, đồng thời
vẫn kiểm tra artifact Gold hoặc invocation sai bị chặn. `incident_awareness`,
scoring và backtest chưa thuộc quyết định PASS của module này.

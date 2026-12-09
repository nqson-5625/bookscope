# Nghiệm thu `incident_awareness` — 10/12/2026

**Quyết định: PASS cho toàn bộ module `incident_awareness` trên Gold/Trend hiện
hành.** Tiêu chí là mục 8.3–8.4, DoD và T-INC-01 của [BookScope](BookScope.pdf):
có bảng sự cố và policy truy vết được, ba chế độ xử lý, so sánh độ nhạy KPI và
thứ hạng, đồng thời không nối phép tính qua tháng thiếu. Hợp đồng chi tiết ở
[hướng dẫn module](incident_awareness.md). Quyết định này chỉ áp dụng cho
`incident_awareness`; decision scoring và backtest là các module về sau.

## Nguồn và phiên bản

| Mục | Bằng chứng | Kết quả |
| --- | --- | --- |
| DQ gate | `PASS`, 72/72 period-scopes, 0 BLOCK | PASS |
| Gold | `data_version=054b82c4b0f5be802d27f72d6537e480ba09aadef824206e6def46a3ee801fee`, `PUBLISHED`; output SHA-256 `1c588aa7c76d2a09686d7c3d7a2c6c07bb1ab0ce6dcab06408f6f790a3bd3e3a` | PASS |
| Trend | `trend_v3_2026_12_09`, `SUCCEEDED`; result SHA-256 `f1336a8fa22af90231d7fc01c9db7c0341cddd59c3c61d154aed3c4d4b87099c` | PASS |
| Incident | `incident_v4_2026_12_10`, `SUCCEEDED`, con trỏ hiện hành; result SHA-256 `6ff76fccb9d2ecd20de7379094dc87bccc6616128de8dc128e57ca5711639b6e` | PASS |
| Config/code | SHA-256 `28c6f70d8045368979e0fccdb5252ae2c5c6141060cd807299858437b6b0af61` / `c4f98eb924fa3c44a35e4a3e0aae5c584ee013899a577f197d0c390342fafaa7` trong `ops.incident_runs` | PASS |

`ops.data_incidents` lưu `spl_ransomware_2024`, ngày 25/05/2024, giai đoạn
05–07/2024, hai format, ghi chú bằng chứng và hai URL nguồn: [báo cáo SPL
quý 2–3/2024](https://www.spl.org/Seattle-Public-Library/documents/about-us/levy/reports/Q2-Q3%202024%20Levy%20Report.pdf)
và [Gupta, Christensen, Walsh (2025)](https://doi.org/10.5334/johd.332).
Không gán quan hệ nhân quả cho từng format hoặc book tuple. Loại cả hai format
là một **kịch bản độ nhạy** đã ghi trong policy, không thay dữ liệu Gold.

## Đầu ra và đối chiếu

| Kiểm tra | Kết quả |
| --- | --- |
| Grain hiện hành | 72 overview = 36 tháng × 2 format; 36.000 book = 1.000 tuple × 36 tháng; 72 comparison; 1 incident |
| Cờ bối cảnh | Đúng 6 overview rows: 05–07/2024 × 2 format |
| Raw overview đối chiếu Gold | 72/72 rows, tổng 17.042.420 checkouts ở cả hai nguồn; 0 sai khác |
| Raw book đối chiếu Gold | Checkouts, rolling 3 tháng và format của 36.000 rows: 0 sai khác |
| Excluded book | 2.608 book-month có checkouts gốc nhưng bị loại; 4.598 book-month vốn đã không quan sát; tổng `excluded_checkouts=NULL` là 7.206 |
| SQL window độc lập | Rolling 3 tháng, trạng thái MoM/YoY của overview và book: 0 sai khác; trạng thái và tỷ lệ growth 3 tháng của book: 0 sai khác |
| Tỷ lệ MoM/YoY | 0 sai khác vượt 0,000001; sai số tối đa so với tỷ lệ chưa làm tròn là 0,0000005 do quy tắc half-even của Python |
| SQL rank độc lập | `RANK()` theo rolling 3 tháng, partition tháng × format: 0 sai khác cho raw và excluded |
| Comparison độc lập | Số book xếp hạng, điều kiện comparable, top-20 overlap và số hạng đổi: 0 sai khác |

Trong giai đoạn bị gắn cờ, tổng số raw checkouts là 575.881 cho `EBOOK` và
343.077 cho `PRINT_BOOK`; excluded giữ các tháng này là `NULL`, không dùng 0.
Ví dụ 05/2024, `FLAGGED` giữ 205.550 (`EBOOK`) và 167.334 (`PRINT_BOOK`) lượt
mượn, còn `EXCLUDED` không tính KPI/hạng. Tháng 08/2024, checkouts raw và
excluded bằng nhau (240.663 / 185.524), nhưng excluded MoM và rolling 3 tháng
vẫn `NULL` vì tháng 07 nằm trong cửa sổ. Có 14 comparison rows không thể so
hạng: hai tháng đầu chuỗi và 05–09/2024 ở mỗi format. `kpi_status` của bảng
comparison chỉ phản ánh checkouts đúng tháng; các KPI cửa sổ có trạng thái
riêng.

## Replay, phiên bản lịch sử và thử nghiệm âm

- CLI `validate` khớp 72/36.000/72 rows và digest hiện hành. `replay` tính lại
  kết quả, trả `REPRODUCED`; `run` lặp lại trả `REUSED`, `current=true`.
- Run thử `v1`, `v2`, `v3` vẫn bất biến và `validate` đều khớp checksum gốc.
  `v1`/`v2` dùng projection book trước khi thêm MoM/YoY; schema hiện hành không
  làm sai checksum lịch sử. Chỉ `v4` là con trỏ hiện hành. Replay theo config/code
  hiện hành dành cho `v4`; replay run cũ cần đúng config/code của phiên bản đó.
- Cùng `policy_version` nhưng sửa `rank_top_n` bị từ chối và yêu cầu tăng version.
  Gold version không `PUBLISHED` bị từ chối trước khi tạo run. Run `FAILED`
  không thể thành con trỏ hiện hành.
- UPDATE/DELETE fact hoặc metadata `SUCCEEDED` và TRUNCATE bảng fact bị PostgreSQL
  từ chối. Lỗi tiêm sau khi chèn incident/overview nhưng trước book rows
  rollback toàn bộ run thử và giữ nguyên con trỏ.
- Fixture xác nhận 0 khác thiếu, tháng loại trừ cắt MoM/rolling/growth/anomaly,
  thứ hạng đồng hạng theo competition rank và policy thiếu URL HTTPS bị từ chối.

Chạy 13/13 test của `incident_awareness` với PostgreSQL; chạy chung Trend và
Incident đạt 24/24. Full suite mặc định phát hiện 92 test: 47 đạt, 45
integration tests được skip theo cấu hình. Các truy vấn SQL độc lập ở trên được chạy trực tiếp
trên publication hiện hành; `git diff --check` đạt. Không có thay đổi tới Gold
hay Trend đã công bố.

## Chạy trên dữ liệu thực sau nghiệm thu

Ngày 10/12/2026, kiểm tra lại DQ gate `PASS` (72/72, 0 BLOCK), Gold
`PUBLISHED` và Trend `SUCCEEDED` cùng `data_version` nêu trên. Chạy CLI
`incident_awareness run` với policy mặc định trả `SUCCEEDED`, `current=true`,
`REUSED`: 1 incident, 72 overview, 36.000 book và 72 comparison. `validate`
khớp digest `6ff76fccb9d2ecd20de7379094dc87bccc6616128de8dc128e57ca5711639b6e`;
`replay` trả `REPRODUCED`. Với `PRINT_BOOK` tháng 05/2024, `FLAGGED` giữ
167.334 checkouts và cờ sự cố; `EXCLUDED` trả `NULL`. Tháng 08/2024 có
185.524 checkouts nhưng excluded MoM và rolling 3 tháng vẫn `NULL` vì
tháng 07 bị loại.

## Lệnh kiểm tra lại

```powershell
$env:PYTHONPATH = 'src'
$env:BOOKSCOPE_TEST_DB = '1'
.\.venv\Scripts\python.exe -m unittest tests.test_incident_awareness -v
.\.venv\Scripts\python.exe -m unittest tests.test_trend_analytics tests.test_incident_awareness -q
.\.venv\Scripts\python.exe -m modules.incident_awareness status
.\.venv\Scripts\python.exe -m modules.incident_awareness validate --publication 054b82c4b0f5be802d27f72d6537e480ba09aadef824206e6def46a3ee801fee --trend-rules-version trend_v3_2026_12_09 --policy-version incident_v4_2026_12_10
.\.venv\Scripts\python.exe -m modules.incident_awareness replay --publication 054b82c4b0f5be802d27f72d6537e480ba09aadef824206e6def46a3ee801fee
```

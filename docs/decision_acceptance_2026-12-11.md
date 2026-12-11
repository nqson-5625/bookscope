# Nghiệm thu `decision_support` ngày 11/12/2026

**Kết luận PASS cho module `decision_support` trên publication hiện hành.** Phạm
vi gồm chấm điểm, xếp hạng, giải thích, độ tin cậy và tái lập kết quả của cohort
`SELECTED_DETAIL`. Tiêu chí lấy từ mục 3.3, 8.3, 9.1–9.2, 11 và 13.1 của
[BookScope.pdf](BookScope.pdf). Danh sách ưu tiên phục vụ nhân viên thư viện xem
xét từng bản ghi. Mốc G5 còn cần baseline, backtest và kiểm tra độ nhạy trọng số
của `analytics_evaluation` theo mục 9.3 và 12.

## Dữ liệu và phiên bản đã kiểm tra

| Đầu vào hoặc đầu ra | Bằng chứng |
| --- | --- |
| DQ | `PASS`, đủ 72/72 phạm vi theo kỳ, 0 `BLOCK`, trạng thái nguồn khớp với gate |
| Gold | `054b82c4b0f5be802d27f72d6537e480ba09aadef824206e6def46a3ee801fee`, `PUBLISHED` |
| Trend | `trend_v3_2026_12_09`, `SUCCEEDED` |
| Incident | `incident_v4_2026_12_10`, `SUCCEEDED` |
| Decision Support | `decision_v1_2026_12_10`, `SUCCEEDED`, con trỏ hiện hành khớp cả ba đầu vào |
| SHA-256 kết quả | `69426616533b6a713d47a6f66801d873dfe77be55fcceb8ffc5469215bf115f9` |

Phạm vi gồm 1.000 book tuple, 25 kỳ từ 12/2023 đến 12/2025, hai định dạng
`EBOOK` và `PRINT_BOOK`, tổng cộng 75.000 dòng ở ba chế độ. SQL đối chiếu đủ
36.000 bản ghi nguồn theo tuple và tháng giữa Gold, Trend và Incident, sai lệch
0 cho lượt mượn và định dạng.

| Chế độ | Số dòng | Có điểm | Thiếu lịch sử | Thiếu dữ liệu đáng tin cậy |
| --- | ---: | ---: | ---: | ---: |
| `RAW` | 25.000 | 21.004 | 3.996 | 0 |
| `FLAGGED` | 25.000 | 14.391 | 2.609 | 8.000 |
| `EXCLUDED` | 25.000 | 14.391 | 2.609 | 8.000 |
| **Tổng** | **75.000** | **49.786** | **9.214** | **16.000** |

## Ma trận nghiệm thu

| Tiêu chí | Bằng chứng | Kết quả |
| --- | --- | --- |
| Điểm và hạng (§9.1) | Từ cửa sổ SQL trên Incident, tính độc lập V/G/S, tập so sánh, điểm theo trọng số 0,40/0,35/0,25 với làm tròn half-even và hạng đồng điểm cho 150 nhóm tháng × định dạng × chế độ. Đối chiếu 75.000 dòng, 0 sai lệch. | PASS |
| Giải thích và truy vết (§3.3, §9.2, §11) | Đối chiếu đủ 75.000 cửa sổ và số quan sát, lượt mượn/tăng trưởng, kỳ sự cố, trạng thái, mã lý do và mã giới hạn. `explain` trả cả phạm vi, kỳ, định dạng và các phiên bản. `score_version` định danh bộ quy tắc scoring. | PASS |
| T-DS-01 · Mẫu số 0 | Fixture phân biệt tháng thiếu với lượt mượn quan sát bằng 0. Baseline ba tháng bằng 0 cho `UNDEFINED_GROWTH` cùng score/rank `NULL`. Phần MAD đã được nghiệm thu ở [Trend](trend_acceptance_2026-12-09.md). | PASS |
| T-DS-02 · Dữ liệu có sẵn tại kỳ t | Fixture so sánh kết quả giữa chuỗi cắt ở t và chuỗi đầy đủ. Toàn bộ cửa sổ thực kết thúc tại tháng đánh giá. Kỳ đánh giá đầu tiên là 12/2023 vì cohort được chọn bằng dữ liệu cả năm 2023. | PASS cho scoring |
| T-INC-01 · Ba chế độ sự cố | Các cửa sổ chạm kỳ 05–07/2024 được kiểm tra ở cả ba chế độ. Từ kỳ đánh giá 05–12/2024, `RAW` giữ 6.613 điểm có cờ `CONTEXT`, còn `FLAGGED` và `EXCLUDED` trả `NULL` cho 8.000 dòng mỗi chế độ. Kỳ 01/2025 có lại 855 điểm ở mỗi chế độ. | PASS |
| T-PUB-01 · Lỗi khi ghi điểm | Sau khi ghi thử một dòng, lỗi tiêm đưa run về `FAILED`, rollback điểm và giữ 75.000 dòng của bản đang phục vụ với cùng đầu vào. Run thử thành công sau khi chạy lại. | PASS trong module |
| T-REP-01 · Replay | `validate` khớp số dòng, số dòng có điểm và SHA-256. `replay` trả `REPRODUCED` từ dữ liệu PostgreSQL đã công bố. Chạy lại cùng phiên bản trả `REUSED`. | PASS |

## Thử nghiệm công bố và vận hành

- Gold chưa công bố bị từ chối trước khi tạo run. Thay config với cùng
  `score_version` bị từ chối và yêu cầu tăng phiên bản. PostgreSQL chặn sửa
  điểm, sửa metadata của run thành công, `TRUNCATE` bảng điểm và chuyển con trỏ
  sang run `FAILED`.
- Chạy thử nhánh tạo mới trong transaction kiểm thử. Sau lỗi ở dòng đầu, lần
  chạy lại trả `CREATED`, lưu đủ 75.000 dòng và khớp nội dung của từng dòng
  hiện hành sau khi bỏ cột `score_version` khỏi phép so sánh. Rollback cuối
  cùng loại bỏ run thử và phục hồi con trỏ gốc.
- Khi trỏ Incident sang phiên bản thành công khác trong transaction kiểm thử,
  view điểm hiện hành trả 0 dòng. Phiên bản Decision cũ vẫn `validate` đủ
  75.000 dòng theo khóa phiên bản. T-PUB-01 ở cấp hệ thống còn cần cơ chế công
  bố đồng bộ Gold/Trend/Incident/Decision để dashboard tiếp tục đọc bản cũ
  khi DS lỗi sau khi một đầu vào đã chuyển phiên bản.
- Dùng `top` và `explain` trên `EBOOK` tháng 12/2025. Bản ghi *Writers &
  Lovers: A Novel* đứng hạng 1 trong cohort `FLAGGED` với 96,34 điểm, cửa sổ
  07–12/2025, 6/6 tháng quan sát, lượt mượn tăng từ 134 lên 349 giữa hai
  cửa sổ ba tháng và 507 bản ghi có thể so sánh.
- Dùng `compare` trên một bản ghi `PRINT_BOOK` tháng 05/2024. `RAW` trả 82,43
  với `CONTEXT`, hai chế độ còn lại trả `NULL` cùng
  `INSUFFICIENT_RELIABLE_DATA`. `EXCLUDED` liệt kê 05/2024 trong
  `excluded_months`.
- Đo 60 lần gọi mỗi truy vấn `top` và `explain` ở kỳ 12/2025, chia đều hai định
  dạng, trên một kết nối PostgreSQL đã mở. P95 lần lượt là 4,52 ms và 3,40 ms.
  Phép đo gồm truy vấn và xử lý kết quả trong Python, trước bước khởi động CLI
  hoặc hiển thị dashboard.

## Chạy lại kiểm thử

Suite `decision_support` đạt 11/11. Chạy chung Trend, Incident và Decision
Support đạt 35/35 với PostgreSQL. Full suite mặc định phát hiện 103 kiểm thử,
52 đạt và 51 kiểm thử tích hợp được bỏ qua theo cấu hình mặc định.

```powershell
$env:PYTHONPATH = 'src'
$env:BOOKSCOPE_TEST_DB = '1'
$publication = '054b82c4b0f5be802d27f72d6537e480ba09aadef824206e6def46a3ee801fee'
.\.venv\Scripts\python.exe -m unittest tests.test_trend_analytics tests.test_incident_awareness tests.test_decision_support -q
.\.venv\Scripts\python.exe -m modules.decision_support status
.\.venv\Scripts\python.exe -m modules.decision_support validate --publication $publication --trend-rules-version trend_v3_2026_12_09 --incident-policy-version incident_v4_2026_12_10 --score-version decision_v1_2026_12_10
.\.venv\Scripts\python.exe -m modules.decision_support replay --publication $publication
.\.venv\Scripts\python.exe -m modules.decision_support top --month 2025-12 --format EBOOK --k 20
```

Xem [hướng dẫn Decision Support](decision_support.md) về chính sách chấm điểm,
grain và lệnh giải thích theo `book_record_key`.

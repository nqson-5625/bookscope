# Analytics Evaluation

`modules.analytics_evaluation` đánh giá Review Priority List trên cohort
`SELECTED_DETAIL` của [Decision Support](decision_support.md).
Mỗi báo cáo gắn với bộ phiên bản Gold, Trend, Incident, Decision Support
và một `evaluation_version`.

## Thiết kế backtest

1. Với mỗi tháng `t`, định dạng và chế độ incident, dùng chung tập bản ghi
   có score công bố tại `t`. Điều kiện lịch sử, độ tin cậy và cỡ tập so sánh
   lấy theo [Decision Support](decision_support.md). Mốc đầu tiên là 12/2023,
   khi kỳ dùng để chọn cohort kết thúc.
2. Chọn tối đa `K` bản ghi theo từng phương pháp. `COMPOSITE` dùng điểm
   công bố, `VOLUME` dùng tổng lượt mượn tại `t-2..t`, và `GROWTH` dùng
   tỷ lệ tăng trưởng ba tháng công bố. Khi bằng nhau, xếp theo
   `book_record_key` tăng dần. Cách này giữ cùng kích thước Top-K kể cả khi
   bản công bố có nhiều dòng đồng hạng.
3. Sau khi chọn xong, gán nhãn tiếp diễn nếu quan sát đủ `t+1..t+3`, tổng lượt
   mượn dương và ít nhất bằng tổng tại `t-2..t` nhân `continuation_ratio`
   (mặc định 1,00). `RAW` dùng dữ liệu gốc và đếm cửa sổ có cờ sự cố.
   `FLAGGED` để trống nhãn nếu cửa sổ chạm kỳ gắn cờ. `EXCLUDED` để trống
   nhãn nếu cửa sổ chạm kỳ bị loại. Tháng thiếu và kỳ nằm ngoài dữ liệu được
   ghi riêng thành `FUTURE_MISSING` và `NO_FUTURE_WINDOW`.
4. Tính `Precision@K` khi đủ K nhãn. Với Top-K thiếu nhãn, lưu tỷ lệ thiếu,
   precision trên số nhãn quan sát được và khoảng giá trị khả dĩ của
   Precision@K. Khoảng dưới giả định mọi nhãn thiếu đều âm, khoảng trên giả
   định mọi nhãn thiếu đều dương. Tập ứng viên dưới K có số đếm và
   precision trên nhãn quan sát được. Các chênh lệch, thắng/hòa/thua dùng
   những kỳ mà cả điểm tổng hợp lẫn baseline đều đủ K nhãn.

Cửa sổ sau `t` chỉ dùng để gán nhãn. Báo cáo lưu danh sách khóa Top-K, kỳ,
coverage và ví dụ các bản ghi riêng của mỗi phương pháp ở kỳ thắng/thua.
Kết quả đo mức duy trì lượt mượn của các book tuple trong cohort hồi cứu.

## Kiểm tra độ nhạy

| Thí nghiệm | Báo cáo theo tháng, định dạng và chế độ |
| --- | --- |
| Trọng số | Tái tính điểm từ V/G/S đã công bố với ba bộ thiên về volume, growth hoặc stability. So với điểm gốc bằng Jaccard Top-K, số bản ghi xếp hạng và tỷ lệ đổi competition rank trên giao hai tập. |
| Incident | So `RAW` và `EXCLUDED` với `FLAGGED` mặc định. Báo số ứng viên, Jaccard Top-K, đổi hạng và thay đổi số cảnh báo độ tin cậy. Jaccard là 0 khi chỉ một phía có Top-K và là `NULL` khi hai phía cùng rỗng. |
| Ngưỡng trend | Chạy lại quy tắc Trend đã công bố với ngưỡng 5%, 10% và 20%, giữ các ngưỡng tuyệt đối và mức hoạt động. Báo thay đổi số cảnh báo `RISING`/`FALLING` và số nhãn thay đổi. `FLAGGED` loại khỏi thống kê cảnh báo các cửa sổ lịch sử chạm kỳ gắn cờ. |

Điểm tổng hợp tính từ V/G/S. Thí nghiệm ngưỡng trend đo nhãn cảnh báo của
Trend. Thí nghiệm trọng số đo độ nhạy của thứ hạng theo điểm.

## Chạy và truy xuất kết quả

```powershell
$env:PYTHONPATH = 'src'
.\.venv\Scripts\python.exe -m modules.analytics_evaluation run
.\.venv\Scripts\python.exe -m modules.analytics_evaluation status
.\.venv\Scripts\python.exe -m modules.analytics_evaluation validate
.\.venv\Scripts\python.exe -m modules.analytics_evaluation replay
.\.venv\Scripts\python.exe -m modules.analytics_evaluation show
```

`run` kiểm tra Decision Support và Incident theo checksum đã công bố, lập
báo cáo từ đúng phiên bản đầu vào và lưu một dòng JSONB bất biến trong
`ds.evaluation_reports`. Chạy lặp cùng đầu vào, config và code trả `REUSED`.
`validate` so checksum báo cáo với bản lưu và kiểm tra nguồn Decision.
`replay` tính lại báo cáo và so SHA-256. `show` trả đầy đủ dữ liệu để phân
tích từng kỳ hoặc xuất JSON. Các lệnh mặc định đọc Decision hiện hành.
Dùng `--decision GOLD TREND INCIDENT SCORE` để ghim đầu vào lịch sử và
`--config` để chọn bản cấu hình đánh giá. `run` và `replay` nhận thêm
`--trend-config` khi cần dùng đúng cấu hình của Trend lịch sử.

Thay quy tắc, code hoặc cấu hình đánh giá cần tăng `evaluation_version`.
Các giả thuyết về Top-K, nhãn tiếp diễn và độ nhạy nằm trong
[config](../configs/analytics_evaluation.json).

## Kiểm thử

```powershell
$env:PYTHONPATH = 'src'
$env:BOOKSCOPE_TEST_DB = '1'
.\.venv\Scripts\python.exe -m unittest tests.test_analytics_evaluation -v
.\.venv\Scripts\python.exe scripts/run_dbt.py test --target-path target/evaluation-dq --log-path logs/evaluation-dq --select analytics_evaluation_dq_fixture
```

Bộ kiểm thử ghim tập Top-K khi thay số liệu tương lai, kiểm tra hòa điểm,
khuyết quan sát, incident ở cửa sổ kết quả, cohort cutoff và báo cáo bất biến.
Fixture dbt chạy quy tắc phân loại Silver trên các dòng tốt/xấu gắn nhãn.
Fixture PostgreSQL kiểm tra DQ chặn Gold và Decision từ chối đầu vào chưa
công bố. Mọi thao tác thử trên gate được rollback.

## Kết quả MVP ngày 25/12/2026

Báo cáo `evaluation_v1_2026_12_11` của [bản công bố MVP](mvp_validation.md) dùng 75.000 dòng từ `ds.decision_scores`. Bộ dữ liệu có **225 nhóm** gồm 25 tháng đánh giá × 3 định dạng có dữ liệu × 3 chế độ. Trong đó, 22 tháng có đủ ba tháng tiếp theo trên lịch. Ba tháng cuối chưa có cửa sổ kết quả đầy đủ.

### So sánh trên cùng tập nhóm

Chỉ so sánh khi cả điểm tổng hợp và phương pháp đối chiếu đều có đủ 20 nhãn. Chênh lệch trong bảng là trung bình Precision@20 của điểm tổng hợp trừ Precision@20 của phương pháp đối chiếu trên cùng nhóm.

| Chế độ | Đối chiếu | Nhóm đủ nhãn | Chênh lệch (điểm phần trăm) | Thắng / hòa / thua |
| --- | --- | ---: | ---: | ---: |
| `FLAGGED` | Lượt mượn | 26 | +3,46 | 15 / 6 / 5 |
| `FLAGGED` | Tăng trưởng | 12 | 0,00 | 6 / 1 / 5 |
| `RAW` | Lượt mượn | 39 | +4,10 | 23 / 7 / 9 |
| `RAW` | Tăng trưởng | 19 | +3,95 | 10 / 2 / 7 |
| `EXCLUDED` | Lượt mượn | 26 | +3,46 | 15 / 6 / 5 |
| `EXCLUDED` | Tăng trưởng | 12 | 0,00 | 6 / 1 / 5 |

Trong 75 nhóm `FLAGGED`, 16 nhóm thiếu ứng viên. Điểm tổng hợp chọn 1.180 lượt bản ghi trong 59 nhóm còn lại. Có 796 lượt có nhãn, trong đó 317 đạt tiêu chí tiếp diễn. Trong 384 lượt thiếu nhãn, 180 nằm ngoài cửa sổ kết quả, 120 gặp kỳ sự cố và 84 thiếu quan sát.

### Độ nhạy của kết quả

- Trên 59 nhóm `FLAGGED` có đủ ứng viên, Jaccard trung bình giữa Top 20 đã công bố và Top 20 sau khi tăng trọng số lần lượt là 0,750 cho lượt mượn, 0,481 cho tăng trưởng và 0,610 cho độ ổn định.
- Trong các kỳ đánh giá `FLAGGED`, số nhãn `RISING` và `FALLING` cộng lại là 7.053 ở ngưỡng 5%, 6.155 ở ngưỡng 10% và 4.170 ở ngưỡng 20%.

Các cửa sổ liền kề có thể dùng chung tháng quan sát. Kết quả chỉ mô tả cohort và những nhóm đủ dữ liệu của bản công bố này. Hiệu quả mua sách chưa được đánh giá.

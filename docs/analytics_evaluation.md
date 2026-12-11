# Analytics Evaluation

`modules.analytics_evaluation` đánh giá Review Priority List trên cohort
`SELECTED_DETAIL` theo mục 9.3, 11 và 13 của [BookScope.pdf](BookScope.pdf).
Mỗi báo cáo gắn với bộ phiên bản Gold, Trend, Incident, Decision Support
và một `evaluation_version`.

Xem [biên bản nghiệm thu ngày 11/12/2026](evaluation_acceptance_2026-12-11.md)
để đối chiếu tiêu chí, phiên bản dữ liệu và kết quả kiểm thử.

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

Ngày 11/12/2026, module đạt 8/8 kiểm thử. Chạy chung Trend, Incident,
Decision Support và Analytics Evaluation đạt 43/43 với PostgreSQL. Fixture
dbt đạt 1/1. Bộ kiểm thử mặc định đạt 57 kiểm thử và bỏ qua 54 kiểm thử
tích hợp theo cấu hình mặc định.

## Kết quả trên dữ liệu Seattle Public Library ngày 11/12/2026

Lần chạy lúc 21:06 giờ Việt Nam ghi báo cáo `evaluation_v1_2026_12_11` cho
`decision_v1_2026_12_10`, Trend `trend_v3_2026_12_09` và Incident
`incident_v4_2026_12_10`. Gold data version là
`054b82c4b0f5be802d27f72d6537e480ba09aadef824206e6def46a3ee801fee`.
SHA-256 của báo cáo là
`534142cc322e1d92fb159d92afaa87383b8b09d4986d23bf57b474fabc1b05cf`.
`validate` khớp checksum, `replay` trả `REPRODUCED` và chạy lại trả `REUSED`.
Đối chiếu SQL độc lập bằng `ROW_NUMBER()` để dựng Top-20 và cửa sổ ba tháng
tương lai để tính nhãn. Cả 450 tổ hợp nhóm × phương pháp khớp danh sách
Top-20, số dòng có nhãn và số nhãn tiếp diễn.

Từ 75.000 dòng Decision, báo cáo tạo 150 nhóm tháng × định dạng × chế độ.
Có 25 kỳ chọn ứng viên từ 12/2023 đến 12/2025, trong đó 22 kỳ có đủ ba tháng
trên lịch để quan sát kết quả. Ba tháng cuối vẫn có danh sách Top-K theo
lịch sử khi đủ ứng viên, với nhãn kết quả để trống.

### Baseline và coverage

| Chế độ | Baseline | Nhóm đủ nhãn cho cả hai | Chênh lệch Precision@20 của composite | Thắng / hòa / thua |
| --- | --- | ---: | ---: | ---: |
| `FLAGGED` | Volume | 18 | +4,44 điểm % | 10 / 3 / 5 |
| `FLAGGED` | Growth | 12 | +3,75 điểm % | 7 / 2 / 3 |
| `RAW` | Volume | 32 | +4,06 điểm % | 17 / 5 / 10 |
| `RAW` | Growth | 19 | +3,95 điểm % | 11 / 2 / 6 |
| `EXCLUDED` | Volume | 18 | +4,44 điểm % | 10 / 3 / 5 |
| `EXCLUDED` | Growth | 12 | +3,75 điểm % | 7 / 2 / 3 |

Trong các nhóm `FLAGGED` có thể so trực tiếp, Precision@20 là 26,94% so với
22,50% của volume và 35,00% so với 31,25% của growth. Hai phép so có tập kỳ
đủ nhãn khác nhau. So riêng với growth, composite cao hơn 6,88 điểm % ở
`EBOOK` trên 8 nhóm và thấp hơn 2,50 điểm % ở `PRINT_BOOK` trên 4 nhóm.

Composite ở `FLAGGED` chọn 680 lượt bản ghi, có nhãn cho 434 lượt. Có
246 lượt thiếu nhãn (36,18%), gồm 120 do kỳ kết quả chạm incident, 120 do
nằm ngoài kỳ dữ liệu và 6 do thiếu quan sát. Có thêm 16 nhóm tháng × định
dạng thiếu ứng viên do cửa sổ chấm điểm chạm incident. Các kỳ dùng cửa sổ
liền kề có thể chia sẻ tháng quan sát. Các chênh lệch là kết quả mô tả của
cohort, chưa có kiểm định suy rộng.

Tháng 02/2025 trên `EBOOK`, composite có 9/20 nhãn tiếp diễn so với 4/20
của growth. Một ứng viên chỉ composite chọn và tiếp diễn là *The Handmaid's
Tale*. Tháng 01/2025 trên cùng định dạng, composite có 3/20 so với 9/20 của
growth. *The Song of Achilles* là một ứng viên tiếp diễn chỉ growth chọn
trong kỳ đó. Báo cáo JSON lưu khóa bản ghi để truy xuất các trường hợp này.

### Độ nhạy và DQ robustness

- Trong 34 nhóm `FLAGGED` có Top-20, Jaccard trung bình so với điểm công bố
  là 0,650 khi tăng trọng số volume, 0,369 khi tăng trọng số growth và 0,574
  khi tăng trọng số stability. Tỷ lệ đổi hạng trung bình tương ứng là
  96,60%, 97,95% và 97,80% trên toàn bộ bản ghi xếp hạng chung.
- Khi đổi ngưỡng trend `FLAGGED` từ 10% xuống 5%, tổng cảnh báo
  `RISING`/`FALLING` tăng từ 5.063 lên 5.477. Khi tăng lên 20%, số cảnh báo
  giảm còn 3.725.
- So với `FLAGGED`, `RAW` có Top-20 ở 16 nhóm mà chế độ mặc định thiếu ứng
  viên và trùng Top-20 ở 34 nhóm còn lại. `EXCLUDED` trùng Top-20 ở 34 nhóm
  có thể xếp và cùng thiếu ứng viên ở 16 nhóm.
- Fixture dbt bắt đúng cả 6 dòng lỗi, giữ đúng 2 dòng đối chứng sạch
  (precision 6/6, recall 6/6, 0 dương tính giả). Nhóm lỗi gồm lượt mượn âm,
  tháng 13, tràn bigint, mã tài liệu lạ và trùng source ID. Thử nghiệm
  công bố chặn 1/1 kịch bản DQ `BLOCK` trước khi ghi Gold. Decision từ chối
  phiên bản Gold chưa được công bố trong cùng kịch bản.

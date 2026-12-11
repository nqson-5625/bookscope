# Nghiệm thu `analytics_evaluation` ngày 11/12/2026

**Kết luận PASS cho `analytics_evaluation` trên publication hiện hành của cohort
`SELECTED_DETAIL`.** Backtest, đối chứng volume/growth và kiểm tra độ nhạy đã
được xác minh cho phần đánh giá của mốc G5. Tiêu chí lấy từ mục 9.3, 11, 12
và 13.1 của [đặc tả BookScope](BookScope.pdf). Phần chấm điểm và giải thích có
bằng chứng tại [biên bản nghiệm thu Decision Support](decision_acceptance_2026-12-11.md).

## Phiên bản đã kiểm tra

| Thành phần | Phiên bản hoặc trạng thái |
| --- | --- |
| DQ hiện hành | `PASS`, 72/72 phạm vi theo kỳ, 0 `BLOCK`, `source_state_matches=true` |
| Gold | `054b82c4b0f5be802d27f72d6537e480ba09aadef824206e6def46a3ee801fee`, `PUBLISHED` |
| Trend | `trend_v3_2026_12_09`, `SUCCEEDED` |
| Incident | `incident_v4_2026_12_10`, `SUCCEEDED` |
| Decision Support | `decision_v1_2026_12_10`, `SUCCEEDED`, 75.000 dòng |
| Analytics Evaluation | `evaluation_v1_2026_12_11`, `SUCCEEDED` |
| SHA-256 báo cáo | `534142cc322e1d92fb159d92afaa87383b8b09d4986d23bf57b474fabc1b05cf` |

Báo cáo gồm 150 nhóm trên 25 kỳ từ 12/2023 đến 12/2025, hai định dạng và ba
chế độ incident. Trong đó, 22 kỳ có đủ ba tháng kết quả trên lịch. Nhãn tiếp
diễn yêu cầu đủ quan sát, tổng lượt mượn ba tháng sau kỳ đánh giá dương và
ít nhất bằng tổng của ba tháng kết thúc tại kỳ đánh giá.

## Ma trận nghiệm thu

| Tiêu chí | Bằng chứng | Kết quả |
| --- | --- | --- |
| Backtest tại kỳ `t` (§9.3, §11, T-DS-02) | Fixture thay dữ liệu tương lai và giữ nguyên tập chọn. SQL kiểm tra cửa sổ chấm điểm kết thúc tại `t`, rồi tính nhãn riêng từ `t+1` đến `t+3`. | PASS |
| Baseline và coverage (§9.3) | SQL dùng `ROW_NUMBER()` dựng lại Top-20 cho 450 tổ hợp nhóm × phương pháp. Thứ tự Top-20, số ứng viên, số nhãn, số nhãn tiếp diễn và từng lý do thiếu nhãn đều khớp. Hiệu số Precision@20 và số nhóm thắng/hòa/thua khớp trên các kỳ có đủ nhãn cho từng cặp. | PASS |
| Độ nhạy (§9.3, T-INC-01) | Tính lại Jaccard và số hạng đổi cho 450 nhóm trọng số và 100 nhóm incident. Tính lại nhãn theo ngưỡng trend 5%, 10% và 20% bằng SQL cho 450 nhóm. Các chỉ tiêu khớp báo cáo. | PASS |
| DQ robustness (§9.3, T-DQ-01) | Fixture dbt nhận diện 6/6 dòng lỗi và giữ 2/2 dòng sạch, precision và recall đều 100% trên fixture. Fixture PostgreSQL mô phỏng một kết quả DQ `BLOCK`. Gold từ chối công bố và Decision từ chối phiên bản đầu vào chưa công bố trong 1/1 kịch bản. | PASS |
| Lưu kết quả và replay (T-REP-01) | `validate` trả `VALIDATED`, `replay` trả `REPRODUCED`, `run` lặp trả `REUSED` cùng SHA-256. Phiên bản thử trả `CREATED`, sau đó `REUSED` và có cùng nội dung với báo cáo hiện hành sau khi đối chiếu theo phiên bản. Rollback loại bỏ bản thử. PostgreSQL từ chối cập nhật báo cáo đã lưu. | PASS |

## Kết quả trên chế độ mặc định `FLAGGED`

| Đối chứng | Nhóm đủ nhãn cho cả hai | Precision@20 composite / baseline | Chênh lệch | Thắng / hòa / thua |
| --- | ---: | ---: | ---: | ---: |
| Volume | 18 | 26,94% / 22,50% | +4,44 điểm % | 10 / 3 / 5 |
| Growth | 12 | 35,00% / 31,25% | +3,75 điểm % | 7 / 2 / 3 |

Composite thiếu nhãn cho 246/680 lượt chọn (36,18%). Trong số đó, 120 lượt
chạm incident trong cửa sổ kết quả, 120 lượt nằm ngoài kỳ dữ liệu và 6 lượt
thiếu quan sát. Có 16 nhóm tháng × định dạng thiếu ứng viên do cửa sổ chấm
điểm chạm incident. Khi so với growth theo từng định dạng, composite cao hơn
6,88 điểm % ở `EBOOK` và thấp hơn 2,50 điểm % ở `PRINT_BOOK`.

Trên 34 nhóm có Top-20, Jaccard trung bình là 0,650 khi tăng trọng số volume,
0,369 khi tăng trọng số growth và 0,574 khi tăng trọng số stability. Số cảnh
báo `RISING`/`FALLING` lần lượt là 5.477, 5.063 và 3.725 khi dùng ngưỡng
trend 5%, 10% và 20%. `RAW` có Top-20 ở 16 nhóm mà `FLAGGED` thiếu ứng viên.
Xem chi tiết từng chế độ và ví dụ kỳ thắng/thua tại [hướng dẫn và kết quả](analytics_evaluation.md).

Các chênh lệch mô tả khả năng nhận diện lượt mượn tiếp diễn trong cohort hồi cứu.
Các cửa sổ liền kề có thể dùng chung tháng kết quả. Phạm vi nghiệm thu là
module đánh giá. T-PUB-01 cho dashboard khi chuyển đồng thời các phiên bản đầu
vào vẫn là hạng mục tích hợp đã ghi trong [biên bản Decision Support](decision_acceptance_2026-12-11.md).

## Chạy lại

Kiểm thử module đạt 8/8. Suite Trend, Incident, Decision và Evaluation đạt
43/43 với PostgreSQL. Fixture dbt đạt 1/1. Suite mặc định phát hiện 111 kiểm
thử, 57 đạt và 54 kiểm thử tích hợp được bỏ qua theo cấu hình mặc định.

```powershell
$env:PYTHONPATH = 'src'
$env:BOOKSCOPE_TEST_DB = '1'
.\.venv\Scripts\python.exe -m unittest tests.test_trend_analytics tests.test_incident_awareness tests.test_decision_support tests.test_analytics_evaluation -q
.\.venv\Scripts\python.exe scripts/run_dbt.py test --target-path target/evaluation-dq --log-path logs/evaluation-dq --select analytics_evaluation_dq_fixture
.\.venv\Scripts\python.exe -m modules.analytics_evaluation validate
.\.venv\Scripts\python.exe -m modules.analytics_evaluation replay
.\.venv\Scripts\python.exe -m modules.analytics_evaluation run
```

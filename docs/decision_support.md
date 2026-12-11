# Decision Support

`modules.decision_support` tạo **Review Priority List** cho book tuple trong
cohort `SELECTED_DETAIL`. Đây là danh sách để nhân viên xem xét, không phải
quyết định mua tự động. Thiết kế dựa trên [BookScope.pdf](BookScope.pdf), mục
9.1–9.2: điểm có thành phần, cửa sổ bằng chứng, trạng thái độ tin cậy, lý do
và giới hạn. Module đọc Gold, Trend và Incident đã công bố; không sửa các bảng
nguồn hoặc suy đoán nguyên nhân biến động.

## Công thức khởi tạo

Mỗi tháng đánh giá `t`, format và incident mode tạo một tập book **đủ điều kiện
so sánh** trong cùng cohort. Cần sáu tháng lịch liên tục `t-5` đến `t`, tất cả
có quan sát, tổng ba tháng trước > 0, và ít nhất 20 book đủ điều kiện trong
nhóm. Không có score trước `2023-12` vì cohort được chọn bằng cả năm 2023.

| Thành phần | Công thức, miền `[0,1]` | Ý nghĩa |
| --- | --- | --- |
| `V` | `(số book có volume thấp hơn + 0,5 × số book khác đồng volume) / (N-1)`; volume là tổng checkouts ba tháng gần nhất | Phân vị volume trong cùng tháng × format × mode; đồng hạng nhận cùng điểm |
| `G` | `clip((growth_3m + 1)/2, 0, 1)`, với `growth_3m=(recent3-previous3)/previous3` | Tăng trưởng -100% → 0, ổn định → 0,5, ≥100% → 1 |
| `S` | `min(C(t-2),C(t-1),C(t)) / max(C(t-2),C(t-1),C(t))`; recent3 toàn 0 → 0 | Mức đều của ba tháng gần nhất |

`score = round_half_even(100 × (0,40V + 0,35G + 0,25S), 2)`. Ba thành phần được
làm tròn half-even tới sáu chữ số thập phân trước khi gộp. Trọng số và ngưỡng
trong [config](../configs/decision_support.json) là **giả thuyết ban đầu**;
`analytics_evaluation` so baseline và kiểm tra độ nhạy trong
[báo cáo đánh giá](analytics_evaluation.md). Score cao
không chứng minh nhu cầu mua thêm hay thành công dự báo.

`reason_codes` ghi các tín hiệu đạt ngưỡng: `HIGH_VOLUME` (`V≥0,75`),
`POSITIVE_GROWTH` (`G≥0,65`), `STABLE_ACTIVITY` (`S≥0,75`). Nếu không có tín
hiệu mạnh, dùng `NO_STRONG_SIGNAL`. `limitation_codes` luôn ghi
`SELECTED_COHORT_ONLY`, `UNVALIDATED_WEIGHTS`; các hạn chế về incident,
thiếu quan sát, mẫu số 0 hoặc tập so sánh nhỏ được thêm theo trường hợp.

## Chính sách sự cố và độ tin cậy

| Mode | Dữ liệu dùng cho score | Khi cửa sổ sáu tháng chạm kỳ incident |
| --- | --- | --- |
| `RAW` | Gold gốc | Vẫn tính nếu đủ lịch sử; `reliability_status=CONTEXT`, ghi `INCIDENT_CONTEXT` |
| `FLAGGED` (mặc định) | Gold gốc | `score=NULL`, `INSUFFICIENT_RELIABLE_DATA`; giữ context trong explanation |
| `EXCLUDED` | Incident excluded checkouts | Tháng bị loại là `NULL`; `score=NULL`, `INSUFFICIENT_RELIABLE_DATA`, ghi `excluded_months` |

Tháng không có bản ghi detail vốn đã là `NULL`, khác số 0 quan sát được; thiếu
bất kỳ tháng nào trong sáu tháng cho `INSUFFICIENT_HISTORY`. Mẫu số ba tháng
trước bằng 0 cho `UNDEFINED_GROWTH` với score `NULL`, không ép tỷ lệ tăng vô
hạn. Khi thiếu tháng trọng yếu, không phát score trông có vẻ chính xác. Mode
`FLAGGED` và `EXCLUDED` có thể bắt đầu chấm lại khi cửa sổ đã rời kỳ sự cố;
policy hiện hành làm score tạm dừng 05–12/2024 và trở lại từ 01/2025 cho các
book đủ lịch sử. Những trạng thái này là kiểm tra độ tin cậy, không phải quy
kết tác động của sự cố lên từng đầu sách.

## Đầu ra và provenance

`ds.decision_scores` có grain
`data_version × trend_rules_version × incident_policy_version × score_version × incident_mode × book_record_key × evaluation_month`.
Mỗi dòng có `score`, `rank` (competition rank trong cùng tháng/format/mode),
`component_scores`, `evidence_window`, `summary_metrics`,
`reliability_status`, `context_months`, `excluded_months`, `reason_codes` và
`limitation_codes`. `score=NULL` đi cùng component/rank `NULL`; lý do và
bằng chứng vẫn được lưu. `book_record_key` là tuple metadata trong cohort,
không phải work/edition duy nhất. `top` chỉ trả **top trong cohort này**;
đồng hạng tại ranh giới có thể làm số dòng lớn hơn K.

`ops.decision_runs` lưu hash Gold, Trend, Incident, config, code và kết quả.
`ops.current_decision_run` chỉ trỏ tới run thành công có đúng ba input đang
hiện hành. View `ds.current_decision_scores` đọc mọi mode của run đó;
`ds.current_flagged_decision_scores` là view mặc định cho dashboard. Nếu Gold,
Trend hoặc Incident chuyển phiên bản, view hiện hành trả rỗng tới khi chạy
scoring tương ứng. Trigger chặn sửa/xóa/chèn thêm score của run thành công,
TRUNCATE và chuyển con trỏ tới run thất bại.

## Chạy từ thư mục gốc

Yêu cầu PostgreSQL và `.env` giống các module trước; Gold `PUBLISHED`, Trend và
Incident `SUCCEEDED`:

```powershell
$env:PYTHONPATH = 'src'
.\.venv\Scripts\python.exe -m modules.decision_support migrate
.\.venv\Scripts\python.exe -m modules.decision_support run
.\.venv\Scripts\python.exe -m modules.decision_support status
.\.venv\Scripts\python.exe -m modules.decision_support top --month 2025-12 --format EBOOK --mode FLAGGED --k 20
.\.venv\Scripts\python.exe -m modules.decision_support explain --book-record-key <key> --month 2025-12
.\.venv\Scripts\python.exe -m modules.decision_support compare --book-record-key <key> --month 2024-05
.\.venv\Scripts\python.exe -m modules.decision_support validate --publication <data-version> --trend-rules-version trend_v3_2026_12_09 --incident-policy-version incident_v4_2026_12_10 --score-version decision_v1_2026_12_10
.\.venv\Scripts\python.exe -m modules.decision_support replay --publication <data-version>
```

`run` mặc định đọc Gold hiện hành và dùng Trend/Incident version ghi trong
config. `--publication` cho phép ghi score cho Gold lịch sử đã công bố, nhưng
không chuyển con trỏ current nếu ba input không cùng phiên bản hiện hành.
Chạy lại cùng input/config/code trả `REUSED`. Khi thay scoring code, công thức,
ngưỡng hoặc config, tăng `score_version`; `replay` tính lại mà không chèn fact.

## Kết quả chạy thử trên publication hiện hành

Gold `054b82c4b0f5be802d27f72d6537e480ba09aadef824206e6def46a3ee801fee`,
Trend `trend_v3_2026_12_09`, Incident `incident_v4_2026_12_10` tạo 75.000
decision rows (25 tháng × 1.000 tuple × 3 mode), trong đó 49.786 dòng có
score: RAW 21.004, FLAGGED 14.391, EXCLUDED 14.391. Tháng 05–12/2024,
FLAGGED/EXCLUDED không xuất score cho 8.000 book-months; RAW có 6.613 score
nhưng mang `CONTEXT`. Kết quả `decision_v1_2026_12_10` có checksum
`69426616533b6a713d47a6f66801d873dfe77be55fcceb8ffc5469215bf115f9`.
Đây là kiểm tra chạy module, chưa phải kết luận rằng heuristic tốt hơn baseline.

[Biên bản nghiệm thu ngày 11/12/2026](decision_acceptance_2026-12-11.md) ghi
kết quả kiểm thử PostgreSQL, đối chiếu độc lập và phạm vi nghiệm thu.

# Incident Awareness

`modules.incident_awareness` gắn bối cảnh sự cố với Gold và Trend đã công bố, rồi
so sánh độ nhạy KPI và thứ hạng của cohort. Theo [BookScope.pdf](BookScope.pdf)
mục 8.3–8.4 và T-INC-01, module cung cấp ba chế độ:

| Chế độ | Lượt mượn | Cờ bối cảnh | KPI và hạng |
| --- | --- | --- | --- |
| `RAW` | Số Gold gốc | Ẩn | Gold/Trend gốc |
| `FLAGGED` (mặc định) | Số Gold gốc | Hiển thị | Gold/Trend gốc |
| `EXCLUDED` | Tháng thuộc policy thành `NULL` | Hiển thị | Tính lại trên lịch tháng, không đi qua tháng bị loại |

Các tháng bị loại là **kịch bản kiểm tra độ nhạy**, không phải bản sửa dữ liệu
Gold hay kết luận rằng sự cố gây ra biến động ở mọi định dạng/tựa sách. Cờ chỉ
nói có bối cảnh vận hành cần lưu ý. Việc chuyển chế độ không thay đổi Gold hoặc
Trend đã công bố.

## Bằng chứng và policy

`configs/incident_awareness.json` định nghĩa `spl_ransomware_2024`, ngày xảy ra
25/05/2024 và khoảng bối cảnh 05–07/2024. Nguồn là
[báo cáo quý 2–3/2024 của SPL](https://www.spl.org/Seattle-Public-Library/documents/about-us/levy/reports/Q2-Q3%202024%20Levy%20Report.pdf)
và [nghiên cứu Gupta, Christensen, Walsh (2025)](https://doi.org/10.5334/johd.332).
Hai định dạng `EBOOK` và `PRINT_BOOK` đều được gắn cờ. Policy mặc định loại cả
hai khỏi kịch bản `EXCLUDED` để đo độ nhạy; dữ liệu này chưa chứng minh ảnh hưởng
đồng đều cho từng định dạng hay book tuple. `context_formats` và
`excluded_formats` có thể cấu hình riêng, nhưng phải tăng `policy_version` khi
đổi policy, nguồn, mã hoặc phiên bản Trend đầu vào.

`ops.data_incidents` lưu khoảng thời gian, định dạng, ghi chú bằng chứng và URL
theo `data_version × trend_rules_version × policy_version × incident_id`.
`ops.incident_runs` lưu checksum Gold, Trend, config, code và kết quả. Dòng của
run `SUCCEEDED` bất biến; `ops.current_incident_run` chỉ trỏ tới Gold và Trend
hiện hành cùng phiên bản. Các view `ds.current_incident_*` sẽ rỗng nếu Gold hoặc
Trend đổi phiên bản mà chưa chạy lại policy tương ứng.

## Đầu ra

| Bảng | Grain và nội dung |
| --- | --- |
| `ds.incident_overview` | Một tháng × format × version; raw Gold KPI, cờ, excluded KPI, nhãn trend/anomaly |
| `ds.incident_books` | Một book tuple × tháng × version; raw/excluded checkouts, excluded MoM/YoY, rolling 3 tháng, thứ hạng và trend |
| `ds.incident_comparisons` | Một tháng × format × version; độ nhạy KPI, số book xếp hạng, mức trùng top N và số hạng thay đổi |

Mỗi bảng dùng `ALL_ELIGIBLE_AGG` hoặc `SELECTED_DETAIL` đúng nguồn; không cộng
hai scope. Hạng dùng `rolling_3m_sum` trên các book tuple trong cohort cùng
format, sắp giảm dần; bằng nhau dùng competition rank (1, 1, 3). Đây là hạng
trong **cohort đã chọn**, không phải hạng toàn thư viện. `top_n=20` là giá trị
policy; top N có thể nhiều hơn N do đồng hạng.

Một tháng `EXCLUDED` có `checkouts=NULL`, khác với số 0 được quan sát. MoM cần
hai tháng liền nhau; rolling 3 tháng cần đủ ba; tăng trưởng Trend cần sáu;
anomaly cần ít nhất sáu tháng lịch liên tục trước đó. Không nối tắt qua tháng
thiếu. `kpi_status` trong bảng so sánh chỉ nói về **checkouts của đúng tháng**;
MoM, YoY và rolling 3 tháng có trạng thái/giá trị riêng trong bảng fact, nên
chúng vẫn có thể `NULL` ở các tháng sau khi checkouts đã trở lại. Hạng được đánh
`NOT_COMPARABLE` khi hai kịch bản không có cùng tập book đủ cửa sổ ba tháng
hoặc không có book nào đủ dữ liệu. Khi đó `top_n_overlap` và
`changed_rank_count` là `NULL`, không phải 0. Kết quả so sánh là độ nhạy của
số liệu; không suy ra quan hệ nhân quả. Module này không tạo decision score;
[decision_support](decision_support.md) đọc policy/version và cờ bối cảnh để
quyết định khi nào có đủ bằng chứng chấm điểm.

## Chạy từ thư mục gốc

Yêu cầu PostgreSQL đang chạy, `.env` được cấu hình và Gold/Trend đã `PUBLISHED` /
`SUCCEEDED`:

```powershell
$env:PYTHONPATH = 'src'
.\.venv\Scripts\python.exe -m modules.incident_awareness migrate
.\.venv\Scripts\python.exe -m modules.incident_awareness run
.\.venv\Scripts\python.exe -m modules.incident_awareness status
.\.venv\Scripts\python.exe -m modules.incident_awareness compare --month 2024-05 --format PRINT_BOOK --mode FLAGGED
.\.venv\Scripts\python.exe -m modules.incident_awareness compare --month 2024-05 --format PRINT_BOOK --mode EXCLUDED
.\.venv\Scripts\python.exe -m modules.incident_awareness validate --publication <data-version> --trend-rules-version trend_v3_2026_12_09 --policy-version incident_v4_2026_12_10
.\.venv\Scripts\python.exe -m modules.incident_awareness replay --publication <data-version>
```

`run` mặc định dùng Gold hiện hành. Có thể chỉ định publication lịch sử bằng
`--publication`; nếu không khớp Gold/Trend hiện hành, run vẫn được lưu nhưng
không chuyển con trỏ `current`. `run` lặp lại với cùng phiên bản, config và code
trả `REUSED`. `validate` kiểm số dòng và checksum đã lưu. `replay` tính lại từ
Gold/Trend và so checksum mà không ghi lại fact.

## Kiểm tra trên dữ liệu hiện hành

Gold `054b82c4b0f5be802d27f72d6537e480ba09aadef824206e6def46a3ee801fee`
và Trend `trend_v3_2026_12_09` tạo 1 incident, 72 overview, 36.000 book, 72
comparison. Sáu dòng overview có cờ (ba tháng × hai format). Checksum kết quả:
`6ff76fccb9d2ecd20de7379094dc87bccc6616128de8dc128e57ca5711639b6e`.
Với `PRINT_BOOK` tháng 05/2024, `FLAGGED` giữ 167.334 lượt mượn; `EXCLUDED`
trả `NULL` và không xếp hạng. Tháng 08/2024 có 185.524 lượt mượn nhưng MoM và
rolling 3 tháng ở kịch bản loại trừ vẫn `NULL` vì cửa sổ đi qua tháng 07.
Tổng cộng 14 dòng comparison không thể so hạng, gồm cả đầu chuỗi chưa đủ lịch
sử ba tháng. Bộ kiểm thử unit và PostgreSQL kiểm tra replay, số gốc, policy
toggle, khoảng trống lịch và tính bất biến của run thành công. Xem
[biên bản nghiệm thu ngày 10/12/2026](incident_acceptance_2026-12-10.md) cho
đối chiếu SQL độc lập và thử nghiệm lỗi.

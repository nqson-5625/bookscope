# Nghiệm thu Dashboard BookScope ngày 11/12/2026

**G6 đạt trong môi trường nghiệm thu local.** Đã bổ sung quy mô/độ phủ cohort,
chạy pipeline thực đủ bảy bước và kiểm tra trực quan bốn trang trên trình
duyệt. Đã đối chiếu lại năm CSV từ server trên publication mới và giữ bằng
chứng trong [JSON nghiệm thu](evidence/dashboard_acceptance_2026-12-11.json).
[Đặc tả BookScope, mục 3.1, 3.4, 10–13](BookScope.pdf),
[hợp đồng phạm vi](project_foundation.md).

## Phạm vi kiểm tra

Luồng Overview của website mẫu được đối chiếu với Tổng quan của BookScope.
Checkout Trends và Most Borrowed tương ứng với tra cứu tên sách hoặc tác giả,
lịch sử theo tháng và xếp hạng trong BookScope. Hỗ trợ quyết định và Độ tin cậy
dữ liệu được kiểm theo chức năng riêng trong mục 10 của đặc tả.
[What’s Seattle Reading?](https://www.whats-seattle-reading.com/),
[đặc tả BookScope, mục 1 và 10](BookScope.pdf).

| Thành phần | Bản đã kiểm tra |
| --- | --- |
| Gold `PUBLISHED` | `2489bf73328603093942bfdb96d64fc72c56e989d499931671359d303c2b56eb`, công bố 11/12/2026 lúc 22:26 giờ Việt Nam |
| Trend / Incident / Decision `SUCCEEDED` | `trend_v3_2026_12_09` / `incident_v4_2026_12_10` / `decision_v1_2026_12_10` |
| Overview | `ALL_ELIGIBLE_AGG`, 36 tháng từ 01/2023 đến 12/2025, `EBOOK` và `PRINT_BOOK` |
| Detail và score | `SELECTED_DETAIL`, 1.000 bản ghi cohort, 25 kỳ chấm điểm từ 12/2023 đến 12/2025 |
| Data Quality | Run `fe03c463-c963-40e2-90a7-b3ff3606c02c`, gate `PASS`, 72/72 phạm vi theo kỳ, 1.412 kết quả, 180 `WARN`, 0 `BLOCK` |
| Pipeline thực | Run `0eaed0ac-2efd-4bc9-b9fe-6d7839072bc5`, `REFRESH`, `PUBLISHED`, 7/7 bước `SUCCEEDED` |

Publication mới có cùng SHA-256 đầu ra Gold với bản đối chiếu ban đầu
`054b82c4b0f5…`: `1c588aa7c76d2a09686d7c3d7a2c6c07bb1ab0ce6dcab06408f6f790a3bd3e3a`.
Phiên bản thay đổi theo provenance DQ. Trend, Incident và 75.000 dòng Decision
đã được tính lại thành công cho Gold mới; dashboard đọc một bộ đồng bộ và
`waiting_for_decision=false`.

## Ma trận nghiệm thu

| Tiêu chí | Bằng chứng | Kết quả |
| --- | --- | --- |
| Tổng quan · §10.1 | SQL độc lập trên `gold.overview_source_lineage` khớp 17.042.420 lượt toàn kỳ, 474.505 lượt tháng 12/2025, MoM −1,9% và YoY −0,7%. Đổi kỳ sang 11–12/2025 và chọn EBOOK cho 522.801 lượt. Biểu đồ có lớp tô nền sự cố 05–07/2024, bộ lọc bỏ kỳ này làm cảnh báo biến mất. | Đạt |
| Sách & Xếp hạng · §10.1 | Tra cứu theo tên *A Court of Thorns and Roses* và tác giả *Sarah J. Maas*. Bản ghi EBOOK này đứng hạng 1 theo volume tháng 12/2025 với 1.002 lượt trong ba tháng. Đổi sang tăng trưởng và các cửa sổ 12, 24, 36 tháng thành công. CSV lịch sử khớp số lượt và snapshot Gold. | Đạt chức năng |
| Hỗ trợ quyết định · §9.2, §10.1 | Top 20 EBOOK tháng 12/2025 ở chế độ `FLAGGED` có *Writers & Lovers: A Novel* hạng 1, 96,34 điểm. Ba thành phần hiển thị lần lượt 0,955, 1,000 và 0,926 trên thang 0–1. Có cửa sổ bằng chứng, lý do, giới hạn, độ tin cậy và CSV. | Đạt chức năng |
| Độ tin cậy dữ liệu · §10.1 | Bộ lọc kỳ và mức WARN trả DQ chi tiết. Timeline có khoảng sự cố và hai liên kết nguồn. Lineage có 72 snapshot. Đã mở trên trình duyệt run thực `PUBLISHED`, xem đủ bảy bước, trạng thái, thời lượng và giờ Việt Nam; chọn run lỗi thực `254f771e…` và mở lỗi `data_quality`. | Đạt, kiểm chứng bằng run thực |
| Nhãn và giới hạn mẫu · §10.1–10.2, T-UI-01 | Hai trang cohort hiển thị số bản ghi quan sát và độ phủ theo tháng/định dạng/publication. Đối chiếu 12/2025 EBOOK 514 / 6,41%, PRINT_BOOK 342 / 2,24%; đổi tháng sang 11/2025 trả EBOOK 515 / 6,58% và PRINT_BOOK 329 / 2,24%. Kiểm bằng SQL độc lập, AppTest và trình duyệt. | Đạt |
| Giá trị 0 và thiếu quan sát · §10.2 | Publication có 4.598 tháng–bản ghi thiếu quan sát. CSV giữ ô trống và biểu đồ được cấu hình ngắt đường tại giá trị thiếu. Fixture kiểm xác nhận số 0 được giữ và mẫu số 0 không sinh tỷ lệ. | Đạt |
| Chính sách sự cố · T-INC-01 | Cùng bản ghi sách in *The house in the Cerulean Sea* tại 05/2024, `RAW` trả 82,43 điểm với cờ bối cảnh. `FLAGGED` và `EXCLUDED` để trống điểm và hiển thị thiếu dữ liệu đáng tin cậy. `EXCLUDED` liệt kê 05/2024 trong kỳ bị loại. | Đạt |
| Giữ bản công bố · T-PUB-01 | Hai điểm lỗi ở bước Gold và một lỗi ghi Decision đều rollback và giữ con trỏ cũ. Mô phỏng chuyển con trỏ Gold sang phiên bản khác cho thấy dashboard giữ bộ Gold/Trend/Incident/Decision hoàn chỉnh đã ghim, bật thông báo chờ Decision và vẫn đọc đúng KPI cũ. | Đạt các tình huống đã thử |
| Truy vết và CSV · §11–12 | Kiểm tra lại đủ bốn route qua WebSocket và tải trực tiếp năm CSV do server trả sau lần chạy thực. Số dòng lần lượt là 72 tổng quan, 50 xếp hạng, 36 lịch sử sách, 20 ứng viên và 72 lineage. Mọi dòng ghim publication mới; tổng overview, sách đứng đầu, điểm 96,34 và hai tháng lịch sử thiếu quan sát đều khớp. Checksum từng CSV nằm trong bằng chứng JSON. | Đạt |

## 1. Quy mô và độ phủ cohort — đã hoàn tất

**Đã hiển thị số bản ghi quan sát và độ bao phủ lượt mượn của cohort** theo tháng
và định dạng đã chọn trên Sách & Xếp hạng và Hỗ trợ quyết định. Lấy
`active_book_records` và `cohort_coverage` từ cùng publication đang phục vụ.
Tháng 12/2025, Gold ghi nhận **514 bản ghi EBOOK có quan sát, chiếm 6,41% lượt
mượn EBOOK** trong phạm vi tổng quan. Sách in có **342 bản ghi, chiếm 2,24% lượt
mượn sách in**. Số ứng viên so sánh của điểm EBOOK là 507, một chỉ tiêu riêng
phụ thuộc cửa sổ bằng chứng của scoring.
[Tiêu chí hiển thị phạm vi](project_foundation.md),
[định nghĩa KPI](gold_kpi_spec.md),
[hai trang dùng cohort](../src/modules/dashboard/pages.py).

Tìm kiếm không đổi quy mô toàn cohort. AppTest đối chiếu cả hai trang qua bốn
tổ hợp tháng/định dạng với SQL độc lập trên `gold.book_monthly_stats` và tổng
overview; kiểm cả trường hợp tìm kiếm không có kết quả. Kiểm thử chuyển con
trỏ Gold xác nhận dashboard vẫn lấy hai chỉ số từ bộ publication đã ghim.
Hai giá trị độ phủ sách in tháng 11 và 12 khác nhau ở giá trị lưu, nhưng cùng
làm tròn thành 2,24%; đây là kết quả đúng.

## 2. Lịch sử pipeline thực — đã hoàn tất

Lệnh `pipeline_runner refresh --start 2023-01 --end 2025-12 --stream both`
tái dùng 72 snapshot hợp lệ, thực hiện đối soát Bronze, build Silver, DQ,
build Gold và validate publication. Run `0eaed0ac-2efd-4bc9-b9fe-6d7839072bc5`
bắt đầu 22:24:03 và kết thúc 22:27:24 ngày 11/12/2026, giờ Việt Nam.

| Bước | Trạng thái | Thời lượng (giây) |
| --- | --- | ---: |
| ingestion | SUCCEEDED | 1,688 |
| raw_snapshot | SUCCEEDED | 0,880 |
| bronze | SUCCEEDED | 3,677 |
| silver | SUCCEEDED | 25,673 |
| data_quality | SUCCEEDED | 5,499 |
| gold | SUCCEEDED | 158,001 |
| publish | SUCCEEDED | 5,396 |

Lần chạy đầu phát hiện Silver gọi dbt không giới hạn phạm vi, khiến kiểm thử
Gold chạy trước khi có build pin. Đã sửa Silver dùng `--exclude tag:gold`, giữ
đủ kiểm thử nguồn và Silver độc lập; DQ chỉ chấp nhận ngoại lệ này và vẫn
kiểm đầy đủ tài nguyên, invocation và trạng thái. Silver đạt 50/50 tài nguyên
dbt, Gold đạt 40/40. Run lỗi thực `254f771e-afcb-4729-b955-d2e27798acdc` vẫn
được giữ trong lịch sử, cùng lỗi DQ khi thiếu bằng chứng ở lần thử phạm vi
ban đầu. Kiểm thử hồi quy xác nhận thiếu kiểm thử nguồn/Silver vẫn bị chặn.

## 3. Kiểm tra trực quan trình duyệt — đã hoàn tất

Đã mở ứng dụng thật tại `http://127.0.0.1:8502` bằng trình duyệt tích hợp.
Kiểm tra bố cục bốn trang ở chiều rộng 1.440 px và bố cục hẹp 718 px. Sidebar
chuyển sang chế độ tự động, không che nội dung khi tải trang ở màn hình hẹp.

- Tổng quan: thấy vùng tô nền 05–07/2024 và cảnh báo; chọn 11–12/2025 và EBOOK
  cho 522.801 lượt, cảnh báo và vùng tô sự cố biến mất.
- Sách & Xếp hạng: đổi định dạng/tháng, tìm Sarah J. Maas, chuyển sang hạng
  tăng trưởng, mở lịch sử 12 tháng; hai thẻ cohort cập nhật đúng.
- Hỗ trợ quyết định: thấy 514 / 6,41% và điểm mẫu 96,34; đổi sang sách in,
  kỳ 11/2025 và 05/2024. Kỳ sự cố hiển thị cảnh báo, 347 / 4,21%, và trạng
  thái thiếu dữ liệu đáng tin cậy thay cho danh sách có điểm ở FLAGGED.
- Độ tin cậy dữ liệu: xác nhận PASS, 72/72, xem run thực thành công, bảy bước
  và lỗi của run thực trước đó. Tải CSV lineage từ trình duyệt khớp bản server.

## Truy vết điểm mẫu

1. Mở Hỗ trợ quyết định với kỳ 12/2025, EBOOK và `FLAGGED`. Chọn *Writers & Lovers: A Novel* để xem cửa sổ 07–12/2025 và lấy `book_record_key` từ CSV.
2. Tra cùng tên sách, kỳ và định dạng trên Sách & Xếp hạng. Chọn bản ghi có khóa bắt đầu bằng `84cbb306`. Mở bảng quan sát hoặc CSV lịch sử để lấy sáu snapshot của cửa sổ bằng chứng.
3. Đối chiếu các snapshot với bảng lineage của publication. SQL trên `gold.book_source_lineage` cho 59, 32, 43, 113, 122 và 114 lượt mượn theo thứ tự tháng. Hai tổng 134 và 349 khớp giải thích điểm.

## Hiệu năng và kiểm thử lại

Đo lại bản cuối sau bốn lượt làm nóng, 40 mẫu mỗi trang trên máy hiện tại với Windows 11,
RAM ghi nhận 7,68 GiB, Python 3.13.3, PostgreSQL 16.15 và
Streamlit 1.68.0. Phép đo gồm mở kết nối và đọc toàn bộ dữ liệu của một lượt
trang, gồm cả truy vấn chọn publication. Hai trang detail luân phiên kỳ
05/2024 và 12/2025, cả hai định dạng. P95 theo hạng 38/40. Đây là thời gian
đọc dữ liệu, trước khi trình duyệt vẽ giao diện.

| Trang | P95 | Mục tiêu §13.2 |
| --- | ---: | --- |
| Tổng quan | 114,6 ms | Đạt ≤ 3 giây |
| Sách & Xếp hạng | 205,6 ms | Đạt ≤ 3 giây |
| Hỗ trợ quyết định | 276,7 ms | Đạt ≤ 3 giây |
| Độ tin cậy dữ liệu | 271,2 ms | Đạt ≤ 3 giây |

Bộ kiểm thử liên quan Dashboard, Silver, DQ và Pipeline đạt **35/35**, gồm
**6/6** kiểm thử dashboard trên PostgreSQL/AppTest; không có kiểm thử bị bỏ
qua trong lượt này. Toàn repo phát hiện **118** kiểm thử, **60 đạt**, **58**
kiểm thử tích hợp được bỏ qua khi tắt `BOOKSCOPE_TEST_DB`. Hai kiểm thử lỗi
công bố Gold và Decision đã đạt ở lần đối chiếu ban đầu. Bốn trang đã được
kiểm thêm trực quan trên trình duyệt thật. P95 ở bảng trên đã bao gồm truy vấn
cohort của hai trang detail; mẫu đo và giá trị lớn nhất nằm trong JSON nghiệm thu.

```powershell
$env:PYTHONPATH = 'src'
$env:BOOKSCOPE_TEST_DB = '1'
.\.venv\Scripts\python.exe -m unittest tests.test_dashboard -v
.\.venv\Scripts\python.exe -m unittest tests.test_dashboard tests.test_silver_transformation tests.test_data_quality tests.test_pipeline_runner -v
.\.venv\Scripts\python.exe -m unittest tests.test_gold_analytics_marts.GoldPostgres.test_publication_failure_rolls_back tests.test_decision_support.DecisionPostgresTests.test_changed_policy_same_version_and_partial_insert_are_rejected -v
.\.venv\Scripts\python.exe -m modules.dashboard --server.headless=true
```

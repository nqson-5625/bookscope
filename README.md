# BookScope

BookScope phân tích lượt mượn hằng tháng tại Seattle Public Library (SPL) để theo dõi nhu cầu theo định dạng và hỗ trợ thư viện chọn sách cần xem xét. Pipeline batch dùng Python, PostgreSQL và dbt để tạo các bảng phân tích có phiên bản. Dashboard Streamlit cho phép tra cứu thứ hạng và truy ngược chỉ số đến dữ liệu nguồn cùng kết quả kiểm tra chất lượng.

**MVP 01/2023–12/2025** - **24.957.231** lượt mượn - **36** tháng - **72/72** snapshot đạt kiểm tra - **0** lỗi chặn công bố

[Kết quả](#kết-quả-mvp) - [Kiến trúc](#kiến-trúc) - [Mô hình dữ liệu](#mô-hình-dữ-liệu) - [Độ tin cậy](#độ-tin-cậy) - [Phân tích](#phân-tích-và-dashboard) - [Công nghệ](#công-nghệ-và-mã-nguồn) - [Cài đặt](#cài-đặt) - [Vận hành](#vận-hành) - [Lộ trình](#giới-hạn-và-hướng-phát-triển)

## Kết quả MVP

**Nhóm sách phổ biến năm 2023 có còn đại diện cho nhu cầu năm 2025?** Từ 2023 đến 2025, tổng lượt mượn trong phạm vi sách tăng từ 8,43 lên 8,82 triệu. Tỷ trọng lượt mượn của 1.000 khóa sách phổ biến nhất năm 2023 giảm từ 12,56% xuống 4,48%. Vì vậy, BookScope dùng một luồng để đo nhu cầu chung và một luồng để theo dõi nhóm cố định (cohort).

| Năm | Lượt mượn toàn phạm vi | Lượt mượn của nhóm cố định | Tỷ lệ bao phủ |
| --- | ---: | ---: | ---: |
| 2023 | 8.432.417 | 1.059.374 | 12,56% |
| 2024 | 7.709.429 | 626.631 | 8,13% |
| 2025 | 8.815.385 | 394.730 | 4,48% |
| **Tổng** | **24.957.231** | **2.080.735** | **8,34%** |

Số liệu lấy từ `gold.current_monthly_overview` của bản công bố ngày 25/12/2026 (giờ Việt Nam), mapping `v2_2026_12_25`. Tỷ lệ bao phủ bằng tổng lượt của nhóm cố định chia cho tổng lượt toàn phạm vi trong cùng kỳ. Lượt của nhóm này đã nằm trong cột tổng quan. [Truy vấn kiểm chứng](#xác-nhận-bản-công-bố) đọc trực tiếp từ Gold.

| Mã `MaterialType` gốc | `format_key` | Dòng nguồn theo SPL | Lượt mượn | Khóa sách trong nhóm |
| --- | --- | ---: | ---: | ---: |
| `BOOK`, `REGPRINT`, `LARGEPRINT` | `PRINT_BOOK` | 3.039.629 | 8.037.733 | 218 |
| `EBOOK`, `Ebook` | `EBOOK` | 2.705.812 | 9.004.687 | 361 |
| `AUDIOBOOK`, `Audiobook` | `AUDIOBOOK` | 1.552.440 | 7.914.811 | 421 |
| `COMIC` | `COMIC` | 0 | 0 | 0 |
| **Tổng** | | **7.297.881** | **24.957.231** | **1.000** |

BookScope giữ [8 mã đã duyệt](configs/project_foundation.json) trong [75 mã đã khảo sát](docs/material_type_review.md). `COMIC` không phát sinh dữ liệu trong kỳ MVP. Do đó Gold có **108** cặp tháng và định dạng, dù danh mục có bốn định dạng.

## Kiến trúc

```mermaid
flowchart TB
    subgraph ingest["Thu thập theo tháng - Python"]
        direction LR
        SPL["Seattle Open Data"] --> OV["Tổng quan"]
        SPL --> DT["Chi tiết"]
        OV --> RAW["Raw - JSONL.gz và manifest"]
        DT --> RAW
    end
    subgraph warehouse["PostgreSQL - dbt và Python"]
        direction LR
        B["Bronze - JSONB"] --> S["Silver"] --> Q{"DQ"}
        Q -->|PASS| G["Gold có phiên bản"]
        Q -->|BLOCK| STOP["Dừng và lưu lỗi"]
    end
    ingest --> warehouse
    warehouse -->|Gold| DS["Phân tích nhóm sách"]
    warehouse -->|Gold và lịch sử chạy| UI["Dashboard Streamlit"]
    DS --> EV["Đánh giá hồi cứu"]
    DS --> UI
```

[Pipeline Runner](src/modules/pipeline_runner/runner.py) điều phối bảy bước theo thứ tự `ingestion → raw_snapshot → bronze → silver → data_quality → gold → publish`. Mỗi lần chạy chốt khoảng tháng một lần và lưu trạng thái từng bước trong PostgreSQL. Các bước phân tích nhóm sách chạy riêng sau khi Gold đã công bố.

### Từ API đến bảng phân tích

BookScope truy vấn [Checkouts by Title](https://data.seattle.gov/Community-and-Culture/Checkouts-by-Title/tmmm-ytt6) (`tmmm-ytt6`) qua API SODA3 của Seattle Open Data. Mỗi dòng nguồn chứa số lượt mượn `checkouts` trong tháng và thông tin mô tả tài liệu. Dữ liệu không có lịch sử mượn của từng độc giả.

| Luồng | Cách lấy dữ liệu qua SODA3 | Dữ liệu lưu trong MVP |
| --- | --- | ---: |
| `ALL_ELIGIBLE_AGG` | Truy vấn số dòng và tổng lượt theo tháng, `MaterialType` và `UsageClass`. Đối chiếu với một truy vấn tổng độc lập cho các mã được duyệt. | 180 nhóm đại diện cho 7.297.881 dòng nguồn |
| `SELECTED_DETAIL` | Cố định tối đa 1.000 bộ khóa có tổng lượt cao nhất năm 2023. Truy vấn theo lô tiêu đề, phân trang theo `:id`, rồi lọc đúng bộ khóa. | 32.654 dòng chi tiết |
| `ALL_ELIGIBLE_DETAIL` | Lấy mọi dòng thuộc các mã được duyệt, không lọc theo nhóm năm 2023. | Ngoài phạm vi lần chạy MVP |

| Giai đoạn | Đầu vào và xử lý | Đầu ra |
| --- | --- | --- |
| [Thu thập](src/modules/source_ingestion/) và [Raw](src/modules/raw_snapshot/) | Python gửi truy vấn SoQL qua HTTPS, nhận JSON, kiểm tra ID và tổng từng lô. [Cấu hình mặc định](configs/source_ingestion.json) giới hạn mỗi trang ở 1.000 dòng và mỗi lô ở 500 tiêu đề. | Các tệp `part-*.jsonl.gz` và `manifest.json` chứa truy vấn, số dòng, tổng lượt và SHA-256 |
| [Bronze](src/modules/bronze_loading/) | Đọc tuần tự snapshot `COMPLETE`, nạp từng lô vào PostgreSQL, giữ nội dung JSONB và vị trí dòng gốc. | `bronze.checkout_records`, `bronze.load_batches`, `ops.data_snapshots` |
| [Silver](dbt_bookscope/models/silver/) | dbt chọn snapshot theo kỳ, ép kiểu, chuẩn hóa chuỗi, ánh xạ định dạng và tách dòng vi phạm quy tắc. | `silver.overview_groups`, `silver.detail_records`, `silver.quarantine_records` |
| [Data Quality](src/modules/data_quality/) | So sánh manifest với Bronze và Silver, kiểm tra khóa, phạm vi từng tháng và kết quả build dbt. | `ops.dq_results`, `ops.dq_gate` và các view `silver.dq_approved_*` |
| [Gold](src/modules/gold_analytics_marts/) | Xây dựng dimension, fact và KPI trong schema riêng. Kiểm thử, đối chiếu dữ liệu và chuyển phiên bản hiện hành trong giao dịch PostgreSQL. | Các bảng `gold.*` theo phiên bản và view `gold.current_*` |

## Mô hình dữ liệu

Một **khóa sách** biểu diễn bộ thông tin nguồn `(title, creator, materialtype, checkouttype)`. [Macro tạo khóa](dbt_bookscope/macros/gold_book_record_key.sql) chuẩn hóa `Ebook → EBOOK` và `Audiobook → AUDIOBOOK`, rồi tính SHA-256 trên bộ thông tin kèm phiên bản quy tắc định danh. Hai bản ghi có cùng ISBN vẫn có thể mang hai khóa nếu SPL đổi cách ghi tiêu đề hoặc tác giả.

| Bảng Gold | Ý nghĩa một dòng trong một phiên bản | Số dòng MVP |
| --- | --- | ---: |
| `monthly_overview` | Một tháng và định dạng có dữ liệu, gồm tổng lượt, tỷ trọng và độ bao phủ của nhóm sách | 108 |
| `book_monthly_stats` | Một khóa sách trong tháng có quan sát, gồm tổng lượt và số dòng nguồn đã gộp | 29.692 |
| `book_monthly_features` | Một khóa sách và một tháng trên toàn bộ lịch, kèm trạng thái quan sát, tăng trưởng và cửa sổ ba tháng | 36.000 |
| `overview_source_lineage` | Một nhóm tổng quan gắn với snapshot và số thứ tự dòng nguồn | 180 |
| `book_source_lineage` | Một dòng chi tiết gắn với `book_record_key`, snapshot và số thứ tự dòng nguồn | 32.654 |

Các bảng fact dùng `month_start`, `format_key` và `book_record_key` để liên kết với `dim_month`, `dim_format` và `dim_book_record`. Để truy ngược một KPI, chọn đúng `data_version` và khóa của bảng tổng hợp, rồi nối bảng lineage với Bronze qua `(snapshot_id, source_row_number)`.

**Tháng thiếu dữ liệu.** [Mô hình đặc trưng](dbt_bookscope/models/gold/book_monthly_features.sql) ghép 1.000 khóa với 36 tháng. Với 6.308 cặp không có quan sát, hệ thống đặt `observed = false` và `checkouts = NULL`. Cách này giúp phân biệt thiếu dữ liệu với lượt mượn bằng 0. Tăng trưởng ba tháng chỉ được tính khi có đủ hai cửa sổ ba tháng liên tiếp và tổng kỳ gốc dương.

Xem [hợp đồng Silver](docs/silver_contract.md), [ERD và từ điển dữ liệu Gold](docs/gold_contract.md) và [công thức KPI](docs/gold_kpi_spec.md).

## Độ tin cậy

| Rủi ro | Cách xử lý | Bằng chứng kiểm tra |
| --- | --- | --- |
| API lỗi tạm thời hoặc trả thiếu trang | [HTTP client](src/modules/source_ingestion/client.py) thử tối đa 4 lần với thời gian chờ tăng dần. So sánh số dòng và lượt mượn từng lô với tổng từ SPL. | [Manifest và kiểm tra Raw](docs/raw_snapshot.md) |
| Nạp trùng khi chạy lại | Runner dùng `--resume` để tái sử dụng snapshot đã xác minh. Bronze khóa theo snapshot và chỉ xác nhận lô khi đối soát đạt. Silver dùng `delete+insert` theo khóa của từng model incremental. | [Đối soát Bronze](sql/init/002_checkout_reconciliation.sql) và [kiểm tra khóa Silver](dbt_bookscope/tests/silver/silver_grain_unique.sql) |
| Mã tài liệu mới, sai tháng, thiếu hoặc trùng ID | Mã chưa được duyệt chặn kiểm tra Raw. Silver cách ly các dòng vi phạm quy tắc bắt buộc. Thiếu metadata mô tả được ghi nhận riêng. | [Quy tắc Silver](dbt_bookscope/models/silver/int_validated_rows.sql) và [kiểm tra chất lượng](docs/data_quality.md) |
| Cộng sai phạm vi | So sánh từng tháng và định dạng. Lượt của nhóm cố định không được vượt tổng quan. Với toàn bộ chi tiết, cả số dòng và lượt phải khớp. | [Kiểm tra độ bao phủ](src/modules/data_quality/coverage.py) |
| Công bố khi dữ liệu đầu vào đã đổi | Gold kiểm tra lại tập snapshot và trạng thái DQ, so sánh mã băm dữ liệu đã ghi với bản đã kiểm thử trước khi đổi `ops.current_publication`. | [Giao dịch công bố](src/modules/gold_analytics_marts/publish.py) và [kiểm thử Gold](dbt_bookscope/tests/gold/) |

### Kết quả đối soát

[Báo cáo kiểm chứng MVP](docs/mvp_validation.md) ghi số liệu từng mã, khóa kiểm tra trùng lặp, mã phiên bản Gold và các trường hợp một ISBN có nhiều khóa sách.

Lần chạy `4cc222e9-c172-4258-8040-0b4ececbbb29` đã công bố phiên bản Gold có mã bắt đầu bằng `32074cb95e7b`. Kết quả được đối chiếu theo phiên bản này để tránh cộng lặp dữ liệu lịch sử.

- **1.772 kết quả kiểm tra**, gồm 0 lỗi chặn và 180 cảnh báo theo tháng về tác giả, ISBN, năm xuất bản, nhà xuất bản và chủ đề. Không có dòng bị cách ly.
- **32.654 dòng chi tiết có 32.654 ID nguồn khác nhau.** Có 2.308 nhóm sách theo tháng nhận nhiều dòng nguồn. Tổng sau khi gộp vẫn là 2.080.735 lượt. Luồng tổng quan được kiểm tra theo nhóm vì SPL đã tổng hợp trước khi trả dữ liệu.
- **52,7 giây** cho lần `refresh` trên PostgreSQL 16.15 với cả 72 snapshot có sẵn. Bronze mất 9,0 giây, Silver 12,8 giây và Gold 25,4 giây. Phép đo này không bao gồm thời gian tải từ SPL hay các bước phân tích sau Gold.

## Phân tích và dashboard

[Trend Analytics](docs/trend_analytics.md) tính xu hướng và tìm bất thường bằng trung vị và độ lệch tuyệt đối trung vị (MAD) từ lịch sử liền trước. [Incident Awareness](configs/incident_awareness.json) đánh dấu 05–07/2024 cho sách in và sách điện tử để so sánh ba kịch bản `RAW`, `FLAGGED` và `EXCLUDED`. Cờ sự cố cung cấp bối cảnh khi đọc số liệu, chưa đủ để kết luận nguyên nhân biến động.

[Decision Support](docs/decision_support.md) dùng sáu tháng quan sát để xếp hạng trong từng định dạng. [Trọng số cấu hình](configs/decision_support.json) gồm 40% quy mô lượt mượn, 35% tăng trưởng và 25% độ ổn định. Khi thiếu bằng chứng, hệ thống để trống điểm và trả lý do. Trong 75.000 dòng đánh giá của 25 tháng và ba kịch bản, 48.028 dòng đủ điều kiện có điểm.

**Kiểm tra hồi cứu.** [Analytics Evaluation](src/modules/analytics_evaluation/analysis.py) chọn Top 20 tại tháng đánh giá rồi mới đối chiếu ba tháng tiếp theo. Một bản ghi đạt tiêu chí nếu tổng lượt ba tháng sau dương và ít nhất bằng tổng ba tháng vừa qua. Ở chế độ `FLAGGED`, chỉ so sánh trên các cặp tháng và định dạng mà cả hai phương pháp đều có đủ 20 nhãn.

| Cách xếp hạng đối chiếu | Số kỳ so sánh được | Thắng / hòa / thua của điểm tổng hợp | Chênh lệch Precision@20 trung bình |
| --- | ---: | ---: | ---: |
| Theo lượt mượn | 26 | 15 / 6 / 5 | +3,46 điểm phần trăm |
| Theo tăng trưởng | 12 | 6 / 1 / 5 | 0,00 điểm phần trăm |

Mỗi kỳ trong bảng là một cặp tháng và định dạng. Điểm ưu tiên giúp chọn bản ghi để xem xét. Kết quả chỉ áp dụng cho nhóm sách và các kỳ đủ dữ liệu, chưa đánh giá hiệu quả mua sách.

Có thể truy vấn xu hướng ở `ds.book_trends`, các kịch bản ở `ds.incident_books`, điểm và lý do ở `ds.decision_scores`, báo cáo hồi cứu ở `ds.evaluation_reports`. [Hướng dẫn đánh giá](docs/analytics_evaluation.md) mô tả cách đọc báo cáo và kiểm tra độ nhạy.

<details>
<summary>Xem dashboard MVP ngày 25/12/2026</summary>

**Lượt mượn theo định dạng** - Các điểm biểu diễn số lượt từng tháng, các đường biểu diễn trung bình ba tháng. Vùng xám đánh dấu giai đoạn 05–07/2024.

![Lượt mượn sách điện tử, sách in và sách nói theo tháng trong kỳ MVP](src/modules/dashboard/static/overview.png)

**Độ tin cậy dữ liệu** - Dashboard hiển thị 72/72 snapshot khớp với bản công bố, 180 cảnh báo và 0 lỗi chặn.

![Kết quả kiểm tra chất lượng của bản công bố ngày 25/12/2026](src/modules/dashboard/static/reliability.png)

</details>

## Công nghệ và mã nguồn

Các phiên bản dưới đây lấy từ môi trường đã xác minh. [requirements.txt](requirements.txt) quy định khoảng phiên bản tương thích.

| Nhóm chức năng | Công nghệ | Phiên bản | Vai trò |
| --- | --- | --- | --- |
| Điều phối và thu thập | Python | 3.13.3 | CLI, SODA3, snapshot, kiểm tra và phân tích |
| Kết nối cơ sở dữ liệu | Psycopg | 3.3.6 | Nạp JSONB và quản lý giao dịch |
| Lưu trữ | PostgreSQL | 16.15 | Lưu bảng nghiệp vụ, metadata vận hành và phiên bản công bố |
| Biến đổi và kiểm thử | dbt Core / dbt-postgres | 1.11.10 / 1.10.0 | Chạy mô hình SQL và kiểm thử trực tiếp trên PostgreSQL |
| Trực quan hóa | Streamlit / Altair | 1.68.0 / 6.4.0 | Dashboard tương tác và xuất CSV |

```text
bookscope/
├── configs/             Cấu hình nguồn, phạm vi sách, xu hướng và chấm điểm
├── data/fixtures/       Mẫu SPL và manifest để kiểm tra ngoại tuyến
├── dbt_bookscope/       Models Silver, Gold, macro và kiểm thử SQL
├── docs/                Hợp đồng dữ liệu, hướng dẫn và báo cáo kiểm chứng
├── scripts/             Tạo cấu hình PostgreSQL và chạy dbt
├── sql/                 Khởi tạo database, migration, bảng và view theo module
├── src/modules/         Pipeline Runner, xử lý dữ liệu, phân tích và dashboard
├── tests/               Kiểm thử Python và kiểm thử tích hợp PostgreSQL
├── docker-compose.yml   Dịch vụ PostgreSQL và volume dữ liệu
└── requirements.txt     Phụ thuộc Python
```

## Cài đặt

Hướng dẫn dùng PowerShell, Git, Python 3.13 và Docker Compose v2. [Compose](docker-compose.yml) chạy PostgreSQL trên máy cục bộ. Python, dbt và Streamlit chạy trong môi trường ảo bên ngoài container. Cần chỗ trống cho snapshot nén, volume PostgreSQL và schema tạm khi xây dựng Gold. Dự án chưa xác định cấu hình phần cứng tối thiểu cho toàn lịch sử.

### Chuẩn bị môi trường

```powershell
git clone https://github.com/nqson-5625/bookscope.git
Set-Location bookscope
python -m venv .venv
$py = ".\.venv\Scripts\python.exe"
$env:PYTHONPATH = "src"
$env:PYTHONUTF8 = "1"
& $py -m pip install -r requirements.txt
```

Các lệnh tiếp theo chạy từ thư mục gốc trong cùng phiên PowerShell. Khi mở terminal mới, đặt lại `$py`, `PYTHONPATH` và `PYTHONUTF8`.

### Chạy thử ngoại tuyến

Bộ mẫu gồm [16 dòng trích từ SPL](data/fixtures/foundation_live_excerpt.jsonl), hai dòng cho mỗi mã được duyệt. Lệnh đầu tiên khảo sát cấu trúc dữ liệu. Bước này không cần PostgreSQL hay token. Lệnh `plan` bên dưới dùng cấu hình hiện hành để kiểm tra phạm vi MVP.

```powershell
& $py -m modules.project_foundation --input data/fixtures/foundation_live_excerpt.jsonl --output data/profiles/excerpt_profile.json
& $py -m modules.pipeline_runner plan --start 2023-01 --end 2025-12 --detail-scope SELECTED_DETAIL
& $py -m unittest discover -s tests -v
```

Ngày 25/12/2026, lệnh khảo sát đọc đủ 16 dòng và `plan` trả về 36 tháng với 72 snapshot cần có. Có 74 kiểm thử Python đạt. Bộ kiểm thử mặc định bỏ qua 59 ca tích hợp khi chưa bật `BOOKSCOPE_TEST_DB=1`. Chỉ bật tùy chọn này trên database kiểm thử riêng đã chuẩn bị dữ liệu.

### Kết nối SPL và PostgreSQL

```powershell
& $py scripts/init_db_env.py
```

[Script khởi tạo](scripts/init_db_env.py) tạo `.env` từ [.env.example](.env.example) nếu tệp chưa tồn tại, tự sinh mật khẩu khi trường này trống và giữ nguyên mật khẩu đã có. Điền `SOCRATA_APP_TOKEN` trong `.env` để truy vấn SPL. Giữ tệp này ngoài Git.

| Biến môi trường | Ý nghĩa | Bắt buộc | Giá trị mặc định hoặc nguồn |
| --- | --- | --- | --- |
| `SOCRATA_APP_TOKEN` | Xác thực yêu cầu SODA3 | Khi gọi SPL, kể cả `--end latest` | App token của Socrata |
| `BOOKSCOPE_DB_PASSWORD` | Mật khẩu PostgreSQL | Khi dùng database | Do script khởi tạo |
| `BOOKSCOPE_DB_HOST` | Máy chủ cho Python và dbt | Tùy chọn | `127.0.0.1` |
| `BOOKSCOPE_DB_PORT` | Cổng PostgreSQL trên máy cục bộ | Tùy chọn | `5433` |
| `BOOKSCOPE_DB_NAME` | Tên database | Tùy chọn | `bookscope` |
| `BOOKSCOPE_DB_USER` | Người dùng PostgreSQL | Tùy chọn | `bookscope` |

```powershell
docker compose config --quiet
docker compose up -d --wait db
docker compose ps
& $py scripts/run_dbt.py debug
```

Khi volume mới được tạo, PostgreSQL chạy các tệp trong [sql/init](sql/init/). Giữ nguyên thông tin đăng nhập khi dùng lại volume. Xem [hướng dẫn database](docs/database.md) và [cấu hình dbt](docs/dbt_setup.md).

## Vận hành

### Chạy MVP từ nguồn SPL

```powershell
& $py -m modules.pipeline_runner refresh --start 2023-01 --end 2025-12 --detail-scope SELECTED_DETAIL
```

Lần đầu, pipeline tạo nhóm sách năm 2023 và tải hai luồng theo tháng. Những lần sau, runner tái sử dụng snapshot hợp lệ có cùng phạm vi và quy tắc. Tệp Raw nằm trong `data/raw/seattle_checkouts/`, phân thư mục theo luồng, năm, tháng và ID snapshot.

### Xác nhận bản công bố

```powershell
$state = & $py -m modules.pipeline_runner status | ConvertFrom-Json
$state.run | Select-Object run_id, status, started_at, finished_at
$state.run.steps | Select-Object name, status, elapsed_seconds
$state.dq_gate
$state.current_publication
& $py -m modules.pipeline_runner validate --publication $state.current_publication.data_version
```

Với kỳ MVP, kiểm tra lần chạy mới nhất đạt `PUBLISHED`, DQ đạt `PASS` và `matched = expected = 72`. Sau một lần chạy lỗi, hệ thống có thể vẫn phục vụ bản công bố trước. Vì vậy cần đọc cả trạng thái lần chạy và phiên bản hiện hành.

Truy vấn sau tính độ bao phủ theo năm trên phiên bản đang phục vụ. Kết quả có thể thay đổi nếu SPL điều chỉnh dữ liệu và bạn trích xuất lại. Lệnh dùng tên database và người dùng mặc định.

```powershell
@'
SELECT EXTRACT(YEAR FROM month_start)::int AS year,
       SUM(checkouts) AS total_checkouts,
       SUM(detail_checkouts) AS cohort_checkouts,
       ROUND(100.0 * SUM(detail_checkouts) / NULLIF(SUM(checkouts), 0), 2) AS coverage_pct
FROM gold.current_monthly_overview
GROUP BY 1
ORDER BY 1
'@ | docker compose exec -T db psql -U bookscope -d bookscope
```

### Chạy phân tích và mở dashboard

Sau khi công bố `SELECTED_DETAIL` thành công, chạy lần lượt các module sau. Kiểm tra mỗi lệnh thành công trước khi chuyển sang bước tiếp theo.

```powershell
& $py -m modules.trend_analytics run
& $py -m modules.incident_awareness run
& $py -m modules.decision_support run
& $py -m modules.analytics_evaluation run
& $py -m modules.analytics_evaluation validate
& $py -m modules.dashboard
```

Mở [BookScope trên máy cục bộ](http://127.0.0.1:8501). [Dashboard](docs/dashboard.md) có bốn trang gồm **Tổng quan**, **Sách & Xếp hạng**, **Hỗ trợ quyết định** và **Độ tin cậy dữ liệu**. Trong lúc chờ chấm điểm cho bản mới, ứng dụng có thể hiển thị bộ kết quả hoàn chỉnh gần nhất cùng lịch tháng và thông báo trạng thái chờ.

Dừng Streamlit bằng `Ctrl+C`. Dùng `docker compose stop db` để dừng PostgreSQL. Khi cần mở lại, chạy `docker compose up -d --wait db` rồi `& $py -m modules.dashboard`.

### Phục hồi và mở rộng kỳ dữ liệu

- **Tiếp tục lần chạy bị gián đoạn.** Sau khi sửa nguyên nhân lỗi và xác nhận `$state.run.run_id` đúng là lần chạy dở, dùng `& $py -m modules.pipeline_runner refresh --run-id $state.run.run_id`. Runner giữ nguyên kỳ và cấu hình đã lưu, bỏ qua các bước đã thành công.
- **Kiểm chứng khả năng tái lập.** Dùng `& $py -m modules.pipeline_runner replay` để dựng lại Gold hiện hành và so sánh phiên bản cùng mã băm. Cần giữ đủ Raw, bằng chứng Bronze và DQ, mã nguồn và cấu hình tương ứng.
- **Chọn tháng cuối tự động.** `--end latest` truy vấn tháng gần nhất có dữ liệu trên SPL trong số các tháng đã kết thúc theo giờ Seattle. SPL vẫn có thể điều chỉnh tháng cũ. Việc dùng lại snapshot không tự phát hiện các điều chỉnh này.

Hai lệnh sau chỉ xem kế hoạch và cần kết nối SPL. Chế độ toàn bộ chi tiết mặc định bắt đầu từ 04/2005.

```powershell
& $py -m modules.pipeline_runner plan --start 2023-01 --end latest --detail-scope SELECTED_DETAIL
& $py -m modules.pipeline_runner plan --end latest --detail-scope ALL_ELIGIBLE_DETAIL
```

**Cập nhật hằng tháng.** Mỗi lần `refresh` công bố đúng khoảng đã chọn. Để giữ lịch sử từ 01/2023, giữ `--start 2023-01` khi mở rộng tháng cuối. Runner chạy theo yêu cầu qua CLI. Repo chưa cấu hình lịch chạy tự động.

Tham khảo [quy trình vận hành và khôi phục](docs/pipeline_runner.md) và [cách chọn kỳ dữ liệu](docs/stage1_period_scope.md).

### Phạm vi đã kiểm thử từ 04/2005

Ngày 25/12/2026, SPL trả về tháng gần nhất là **08/2026**. Đối soát tổng hợp trên **257 tháng** (514 snapshot dự kiến cho hai luồng) cho thấy 8 mã được duyệt có **40.614.838 dòng nguồn** và **125.739.604 lượt mượn**. Đã tải và kiểm tra chi tiết bốn tháng đại diện với 626.578 ID riêng biệt. Chỉ tháng 04/2005 trong bốn tháng này được kiểm tra đến Gold trên dữ liệu thật.

[Xem số liệu theo từng mã](docs/material_type_review.md) và [lệnh tải lịch sử vào thư mục Raw riêng](docs/stage1_period_scope.md#tải-lịch-sử-vào-raw). `--end latest` hỏi lại SPL mỗi lần chạy mới.

## Giới hạn và hướng phát triển

Nhóm cố định ưu tiên các bản ghi phổ biến năm 2023 nên không đại diện cho mọi sách mới. Toàn bộ lịch sử SPL chưa được nạp vào MVP. Chế độ `ALL_ELIGIBLE_DETAIL` hỗ trợ xử lý đến Gold, còn các module phân tích sau Gold yêu cầu `SELECTED_DETAIL`.

- [ ] Đo dung lượng PostgreSQL và chi phí tạo bảng đặc trưng theo số khóa sách × số tháng trước khi mở rộng.
- [ ] Nạp dần lịch sử từ 04/2005 và đối chiếu số dòng, lượt mượn theo từng tháng và định dạng.
- [ ] Tự động hóa cập nhật hằng tháng, rà soát tháng nguồn thay đổi và cảnh báo khi kiểm tra chất lượng thất bại.

Xem [khảo sát nguồn](docs/stage0_source_profile_2026-12-23.md) và [kế hoạch mở rộng](docs/full_history_expansion_plan.md).

## Tác giả và tài nguyên

Tác giả của dự án là [nqson-5625](https://github.com/nqson-5625). Dữ liệu do Seattle Public Library cung cấp qua Seattle Open Data. Thông tin về giấy phép phông chữ và biểu tượng có trong [tài liệu dashboard](docs/dashboard.md).

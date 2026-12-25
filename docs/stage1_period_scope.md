# Giai đoạn 1 — Chạy pipeline theo khoảng tháng và phạm vi sách

Đã kiểm thử ngày **25/12/2026** với [mapping 8 mã](material_type_review.md). Lệnh mới có thể chọn tháng cuối trực tiếp từ SPL. Chưa nạp toàn bộ lịch sử vào hệ thống đang phục vụ.

## Chọn lệnh

Từ thư mục gốc, dùng môi trường Python đã cài `requirements.txt`. Lệnh `plan` chỉ trả JSON, không ghi Raw, không kết nối PostgreSQL. Khi xác định tháng cuối tự động, lệnh cần `SOCRATA_APP_TOKEN` và gửi một truy vấn tổng hợp tới SPL.

```powershell
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe -m modules.pipeline_runner plan --detail-scope ALL_ELIGIBLE_DETAIL
```

| Nhu cầu | Tham số của `plan` hoặc `refresh` |
| --- | --- |
| Tái tạo MVP, cố định hai đầu | `--start 2023-01 --end 2025-12 --detail-scope SELECTED_DETAIL` |
| Cập nhật cohort từ đầu năm 2023 tới tháng SPL mới nhất | Không cần tham số |
| Một tháng đã xác định, mọi dòng sách đủ điều kiện | `--start 2005-04 --end 2005-04 --detail-scope ALL_ELIGIBLE_DETAIL` |
| Từ tháng tùy chọn tới tháng SPL mới nhất | `--start 2020-01 --detail-scope ALL_ELIGIBLE_DETAIL` |
| Toàn dải từ mốc đầu lịch sử trong cấu hình | `--detail-scope ALL_ELIGIBLE_DETAIL` |

**Lưu ý về công bố** - `refresh` dựng và công bố đúng khoảng đã chọn. Nếu chỉ chạy một tháng, con trỏ Gold sẽ chuyển sang phiên bản một tháng khi mọi bước đạt. Dashboard còn kiểm tra sự tương thích của phiên bản Decision. Muốn giữ cả lịch sử, chạy lại cùng tháng đầu, giữ scope và chọn `--end latest`.

## Tải lịch sử vào Raw

Chạy từ thư mục gốc với `SOCRATA_APP_TOKEN` trong `.env`. Lệnh tải hai luồng vào thư mục riêng, không ghi PostgreSQL hay đổi bản công bố MVP.

```powershell
$env:PYTHONPATH = "src"
$py = ".\.venv\Scripts\python.exe"
& $py -m modules.source_ingestion --raw-root data/raw/spl_history run --start 2005-04 --end latest --detail-scope ALL_ELIGIBLE_DETAIL --stream both --page-size 10000 --resume
```

Khi gián đoạn, chạy lại cùng lệnh. `--resume` tái sử dụng snapshot đã xác minh của từng tháng và luồng. Nếu một snapshot chưa hoàn tất, ingestion tải lại snapshot đó. Để đối soát ngoại tuyến sau khi tải, chạy tiếp trong cùng phiên PowerShell.

```powershell
& $py -m modules.source_ingestion --raw-root data/raw/spl_history audit --start 2005-04 --end latest --detail-scope ALL_ELIGIBLE_DETAIL
```

Với `audit`, `latest` lấy tháng cuối **trên đĩa**. So sánh với `plan` để phát hiện trường hợp chưa tải đến tháng cuối của nguồn. Có thể truyền trực tiếp `--end YYYY-MM` theo kết quả `plan` để kiểm tra đúng mốc dự kiến.

## Chạy và khôi phục

`refresh` cần [PostgreSQL đã khởi tạo](database.md) và cấu hình kết nối trong `.env`. Khi thiếu snapshot hoặc phải lấy tháng cuối từ nguồn, cần quyền truy cập SPL. Khi chạy ngoại tuyến, chỉ định rõ hai tháng biên, chuẩn bị đủ snapshot cùng mapping và tệp cohort nếu dùng `SELECTED_DETAIL`.

```powershell
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe -m modules.pipeline_runner refresh --start 2023-01 --end 2025-12 --detail-scope SELECTED_DETAIL
.\.venv\Scripts\python.exe -m modules.pipeline_runner status
```

Nếu bị gián đoạn, lấy UUID của run chưa hoàn tất từ `status`. Chạy tiếp bằng `python -m modules.pipeline_runner refresh --run-id <UUID>`. Runner khôi phục khoảng tháng, thư mục Raw, stream và scope. Nó không hỏi lại SPL về tháng cuối. Nếu thay đổi phạm vi hay checksum cấu hình, hãy tạo run mới. Khi một run khác đã thay Silver hoặc DQ, Gold sẽ từ chối sử dụng kết quả của run đó.

Sau khi kiểm tra dung lượng và chọn database đích, có thể công bố lịch sử từ thư mục Raw ở trên bằng lệnh sau. Lệnh này có thể tải thêm dữ liệu và chuyển phiên bản Gold đang phục vụ.

```powershell
.\.venv\Scripts\python.exe -m modules.pipeline_runner refresh --raw-root data/raw/spl_history --start 2005-04 --end latest --detail-scope ALL_ELIGIBLE_DETAIL
```

Có thể lặp lại lệnh trên mỗi tháng. Run mới xác định lại tháng cuối dù không sửa cấu hình. `--end latest` tương đương bỏ `--end`. `plan` và `refresh` là hai lần xác định độc lập. Nếu muốn chạy đúng bản xem trước, truyền tháng cuối cụ thể từ kết quả `plan`. Runner chưa tự tải lại tháng cũ do SPL sửa hồi tố. Khi cần, tạo snapshot mới cho tháng đó qua ingestion không dùng `--resume`, rồi chạy lại toàn khoảng cần công bố.

## Hợp đồng thực thi

- [Cấu hình](../configs/project_foundation.json) tách `history_start_month` của SPL, `period_start` mặc định của cohort và `period_end_policy`. Hai đầu khoảng đều được tính. [PeriodScope](../src/modules/periods.py) loại tháng sai định dạng, tháng trước 2005-04, khoảng đảo và tháng lịch chưa kết thúc theo giờ Seattle.
- Với `latest_complete_source_month`, chọn tháng lớn nhất có dòng trên SPL trong các tháng đã khép lại. Đây là mốc quan sát, không bảo đảm SPL không sửa dữ liệu sau đó. Nếu truy vấn thất bại hoặc không có kết quả hợp lệ, dừng trước khi tạo run. Không dùng tháng hệ thống hay số liệu khảo sát cũ thay cho kết quả nguồn.
- `ops.pipeline_runs.details` lưu `resolved_period_start`, `resolved_period_end`, `detail_scope`, phiên bản mapping, số tháng, tháng lịch vừa kết thúc và độ trễ nguồn khi chọn tự động. Runner truyền tháng cụ thể xuống các bước. Khi chạy riêng audit, Bronze, Silver hay DQ, nên truyền cả ba tham số. Nếu bỏ tháng cuối, các bước ngoại tuyến lấy tháng cuối có trên đĩa và vẫn chặn khi thiếu một stream.
- Mỗi tháng cần đúng một `ALL_ELIGIBLE_AGG` và một snapshot chi tiết đúng scope. `SELECTED_DETAIL` dùng cohort đã đóng băng, còn `ALL_ELIGIBLE_DETAIL` giữ mọi dòng theo mã đã duyệt. Có thể có cả hai scope trong cùng thư mục Raw. Audit chặn mã chưa phân loại. Full-detail yêu cầu khớp cả số dòng và lượt mượn theo tháng và định dạng.
- [Migration PostgreSQL](../sql/migrations/001_full_detail.sql) được Bronze và Gold áp dụng tự động, có thể chạy lặp. Cần quyền thay đổi constraint trên các bảng liên quan trong lần nâng cấp. Gold dùng `eligible_tuple_v1` và hash cohort rỗng (SQL NULL) cho full-detail. Mỗi dòng vẫn có lineage theo snapshot và số dòng nguồn.
- dbt sinh lịch theo hai đầu đã chốt. Số dòng overview bằng số cặp tháng và định dạng thực sự có trong lineage. Thiếu snapshot chặn công bố. Định dạng không xuất hiện trong snapshot hợp lệ không bị thêm dòng 0. Số sách tính theo khóa phân tích quan sát được. Features hiện tạo một dòng cho mỗi khóa và tháng, nên vẫn phải đo sức chứa trước khi chạy quy mô lớn.
- Dashboard theo scope và lịch của publication. Trend, Incident, Decision Support và backtest là các bước tùy chọn cho cohort, nằm ngoài chuỗi Raw → Gold. Chúng giữ giới hạn chống dùng dữ liệu tương lai khi đánh giá cohort.

## Kết quả kiểm thử

Ngày 25/12/2026, `plan` và ingestion truy vấn trực tiếp SPL và cùng xác định tháng cuối **08/2026**. Từ 04/2005 có **257 tháng**, tương ứng **514 snapshot** cần có cho hai luồng. [Đối soát tổng nguồn](stage0_source_profile_2026-12-23.md) đạt trên cả 257 tháng.

### Dữ liệu chi tiết thật

| Tháng | Dòng chi tiết | Lượt mượn | Phạm vi đã xác minh |
| --- | ---: | ---: | --- |
| 04/2005 | 79.678 | 143.058 | Raw đến Gold, `PUBLISHED`, 77.607 khóa sách |
| 10/2017 | 172.615 | 543.976 | Raw đến DQ, gồm 1.317 dòng `COMIC` |
| 06/2024 | 143.785 | 361.721 | Raw đến DQ, gồm cả `Ebook` và `Audiobook` |
| 08/2026 | 230.500 | 832.836 | Raw đến DQ, chọn bằng `--end latest` |
| **Tổng** | **626.578** | **1.881.591** | **626.578 ID nguồn riêng biệt** |

Cả bốn tháng đều khớp số dòng và lượt theo định dạng, DQ `PASS`, không có dòng bị cách ly. Các database và tệp kiểm thử đã được dọn. [MVP đang phục vụ](mvp_validation.md) vẫn là kỳ 01/2023–12/2025.

### Mô phỏng toàn lịch

Từ tổng hợp SPL, bộ thử tạo 1.180 dòng chi tiết mô phỏng theo tháng, mã và lớp sử dụng. Hai lần `refresh` đều công bố thành công, DQ khớp 514/514 snapshot, tổng lượt khớp 780 cặp tháng × định dạng và SHA-256 đầu ra trùng nhau. `replay` trả `REPLAYED`.

Phép thử xác nhận cách xử lý lịch và phạm vi. Việc xử lý toàn bộ 40.614.838 dòng chi tiết thật đến Gold vẫn cần [kiểm thử dung lượng và backfill](full_history_expansion_plan.md).

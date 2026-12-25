# Điều phối pipeline

[Pipeline Runner](../src/modules/pipeline_runner/runner.py) điều phối bảy bước theo thứ tự sau.

```text
ingestion -> raw_snapshot -> bronze -> silver -> data_quality -> gold -> publish
```

Chạy từ thư mục gốc sau khi [cài môi trường](../README.md#cài-đặt). Để chạy `refresh`, khởi động PostgreSQL và đặt `BOOKSCOPE_DB_*` trong `.env`. Các bước gọi SPL cần `SOCRATA_APP_TOKEN`.

## Lập kế hoạch và công bố

Ví dụ này dùng kỳ [MVP đã kiểm chứng](mvp_validation.md). `plan` chỉ xem phạm vi. `refresh` có thể tải dữ liệu và thay đổi phiên bản Gold đang phục vụ.

```powershell
$env:PYTHONPATH = "src"
$py = ".\.venv\Scripts\python.exe"
& $py -m modules.pipeline_runner plan --start 2023-01 --end 2025-12 --detail-scope SELECTED_DETAIL
& $py -m modules.pipeline_runner refresh --start 2023-01 --end 2025-12 --detail-scope SELECTED_DETAIL --stream both
```

- `SELECTED_DETAIL` dùng cohort năm 2023. `ALL_ELIGIBLE_DETAIL` lấy mọi dòng thuộc [tám mã](material_type_review.md) và mặc định bắt đầu từ 04/2005.
- Bỏ `--end` hoặc truyền `--end latest` để tìm tháng đã kết thúc gần nhất có trên SPL theo giờ Seattle. Runner dừng nếu không xác định được tháng hợp lệ. Truyền tháng cụ thể để giữ nguyên hai đầu kỳ.
- `refresh` công bố đúng khoảng được chọn, kể cả khi chỉ chọn một tháng. `--stream` chỉ giới hạn bước tải. Mọi tháng vẫn phải có cả hai luồng để vượt qua kiểm tra.
- Khi chỉ cần tải [Raw lịch sử](stage1_period_scope.md#tải-lịch-sử-vào-raw), chạy ingestion với thư mục riêng. Dùng cùng `--raw-root` khi quyết định công bố.

## Kiểm tra kết quả

```powershell
$state = & $py -m modules.pipeline_runner status | ConvertFrom-Json
$state.run | Select-Object run_id, status, started_at, finished_at
$state.run.steps | Select-Object name, status, elapsed_seconds, error
$state.dq_gate
$state.current_publication
& $py -m modules.pipeline_runner validate --publication $state.current_publication.data_version
```

| Trường | Nội dung cần đối chiếu | MVP ngày 25/12/2026 |
| --- | --- | --- |
| `run.status` | Trạng thái lần chạy gần nhất | `PUBLISHED`, 7/7 bước thành công |
| `dq_gate` | Đủ hai snapshot mỗi tháng, không có lỗi chặn | `PASS`, 72/72, 0 `BLOCK` |
| `current_publication` | Phiên bản Gold đã công bố | `32074cb95e7b…`, 01/2023–12/2025 |

Nếu lần chạy mới nhất thất bại, phiên bản đang phục vụ có thể thuộc lần chạy trước. Kiểm tra cả trạng thái run và con trỏ Gold.

## Kiểm tra giữa các bước

- `ops.pipeline_runs` lưu kỳ và cấu hình đã chốt. `ops.pipeline_run_steps` lưu trạng thái, thời lượng, kết quả và lỗi của từng bước. Runner khóa phiên chạy dùng chung Silver và dbt, đồng thời khóa từng tháng trong phạm vi.
- [Silver](silver_transformation.md) kiểm tra Raw, manifest đã đăng ký và đối soát Bronze. `dbt build --exclude tag:gold` chạy các model và kiểm thử Silver trong cùng một invocation. [DQ](data_quality.md) xác minh bằng chứng đó trước khi mở hai view được duyệt.
- [Gold](gold_analytics_marts.md) chốt snapshot, dựng schema tạm và xác minh checksum, lineage cùng kết quả kiểm thử. Giao dịch công bố chuyển `ops.current_publication` khi đạt mọi điều kiện. Bước `publish` của runner xác minh bản đang phục vụ và manifest đã chốt.

## Khôi phục và chạy lại

Ingestion thử lại tối đa hai lần sau lần đầu và truyền `--resume` để tận dụng snapshot hợp lệ. Khi run bị gián đoạn hoặc thất bại, kiểm tra lỗi ở `status`. Nếu đó là lần chạy mới nhất, có thể tiếp tục trong cùng phiên PowerShell sau khi khắc phục nguyên nhân.

```powershell
& $py -m modules.pipeline_runner refresh --run-id $state.run.run_id
```

Runner khôi phục khoảng tháng, phạm vi, luồng và thư mục Raw mà không truy vấn lại tháng cuối. Các bước thành công được dùng lại. `--from-step bronze` chạy tiếp từ Bronze, `--only-step silver` chỉ chạy Silver. Mọi bước phụ thuộc phải đã thành công trong cùng run. Hai tùy chọn này loại trừ nhau.

```powershell
& $py -m modules.pipeline_runner replay
```

`replay` dựng lại toàn bộ Gold hiện hành từ đầu vào đã chốt và so khớp phiên bản cùng SHA-256 đầu ra. `--snapshot-id` kiểm tra một snapshot có thuộc bản đó hay không. Cần giữ manifest, các part Raw, cohort nếu có, cấu hình, mã nguồn và bằng chứng Bronze/DQ tương ứng.

# Khảo sát dữ liệu SPL

[Module khảo sát](../src/modules/project_foundation/) đọc dữ liệu JSONL cục bộ hoặc gọi SODA3 để kiểm tra trường dữ liệu, giá trị thiếu, phân phối mã tài liệu và cách chọn cohort. [Cấu hình](../configs/project_foundation.json) quy định các tháng lấy mẫu, số dòng và mapping.

## Kiểm tra ngoại tuyến

Từ thư mục gốc sau khi [cài môi trường](../README.md#cài-đặt), chạy lệnh sau.

```powershell
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe -m modules.project_foundation --input data/fixtures/foundation_live_excerpt.jsonl --output data/profiles/excerpt_profile.json
```

[Mẫu nguồn](../data/fixtures/foundation_live_excerpt.jsonl) có 16 dòng, hai dòng cho mỗi mã trong [phạm vi sách](material_type_review.md). Dữ liệu lấy từ hai đợt khảo sát SPL được ghi trong [manifest](../data/fixtures/foundation_live_excerpt_manifest.json). Mẫu phục vụ kiểm tra schema và mã tài liệu. Xem [khảo sát 257 tháng](stage0_source_profile_2026-12-23.md) để biết quy mô và phân phối thực tế.

## Khảo sát trực tiếp

Đặt `SOCRATA_APP_TOKEN` trong `.env` rồi chạy cùng module không truyền `--input`. Mặc định module truy vấn các tháng 10/2017, 01/2023, 06/2024 và 01/2025, đồng thời khảo sát cohort năm 2023. Kết quả mặc định gồm `foundation_profile.json`, `foundation_sample.jsonl` và `foundation_cohort_2023.jsonl` trong `data/profiles/`.

[Source ingestion](source_ingestion.md) quản lý cohort và snapshot Raw dùng để chạy pipeline. Khảo sát chỉ tạo báo cáo và mẫu.

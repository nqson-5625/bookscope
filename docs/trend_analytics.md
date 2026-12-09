# Trend Analytics

`modules.trend_analytics` đọc một phiên bản Gold đã `PUBLISHED`, tính nhãn xu hướng
và bất thường theo tháng, rồi ghi kết quả có `data_version` và `rules_version`.
Module không gọi API, không thay đổi các bảng Gold và không suy diễn nguyên nhân của
bất thường. Theo thiết kế trong `BookScope.pdf` mục 8.1–8.4, kết quả giữ riêng hai
scope `ALL_ELIGIBLE_AGG` và `SELECTED_DETAIL`.

## Chạy từ thư mục gốc

Yêu cầu PostgreSQL và `.env` giống Gold; đặt `PYTHONPATH=src`:

```powershell
$env:PYTHONPATH = 'src'
.\.venv\Scripts\python.exe -m modules.trend_analytics migrate
.\.venv\Scripts\python.exe -m modules.trend_analytics run
.\.venv\Scripts\python.exe -m modules.trend_analytics status
.\.venv\Scripts\python.exe -m modules.trend_analytics validate --publication <data-version> --rules-version trend_v3_2026_12_09
.\.venv\Scripts\python.exe -m modules.trend_analytics replay --publication <data-version>
```

`run` mặc định dùng `ops.current_publication`; `--publication` cho phép phân tích
phiên bản lịch sử vẫn `PUBLISHED`. `replay` đọc Gold và tính lại toàn bộ kết quả để
so digest, không chèn lại dòng. Chạy `run` lần hai với cùng Gold, cấu hình và code
trả `REUSED`. Nếu code hoặc cấu hình đổi, tăng `rules_version` trong
`configs/trend_analytics.json` trước khi tạo kết quả mới.

## Đầu ra và grain

| Bảng | Grain | Nguồn |
| --- | --- | --- |
| `ds.overview_trends` | `data_version × rules_version × ALL_ELIGIBLE_AGG × month_start × format_key` | `gold.monthly_overview.checkouts` |
| `ds.book_trends` | `data_version × rules_version × SELECTED_DETAIL × book_record_key × month_start` | `gold.book_monthly_features` |
| `ops.trend_runs` | `data_version × rules_version` | Hash Gold, config, code, kết quả; status và lỗi |

`book_record_key` là tuple trong cohort, không phải tác phẩm duy nhất. Mỗi tuple
có lịch 36 tháng; `observed=false` giữ `checkouts=NULL`, khác với số 0 quan sát
được. Module chặn Gold thiếu tháng/format, grain sai, hoặc book features thiếu
calendar spine. `ops.current_trend_run` chỉ trỏ tới kết quả thành công của
publication Gold đang hiện hành; hai view `ds.current_*_trends` trả rỗng khi Gold
đổi phiên bản mà chưa chạy trend tương ứng.
Trigger PostgreSQL chặn sửa/xóa/chèn thêm dòng của run `SUCCEEDED` và chặn
con trỏ trend trỏ vào run thất bại hoặc Gold không hiện hành.

Gold đã tính và kiểm tra MoM, YoY và rolling 3 tháng. Module này bổ sung nhãn
so sánh hai cửa sổ ba tháng và phát hiện bất thường robust; không cộng dồn hai
scope hoặc tính lại KPI Gold từ dòng nguồn.

## Phép tính và trạng thái

- `growth_3m` so tổng ba tháng gần nhất với tổng ba tháng liền trước, cùng
  book/format/scope. Cần đủ sáu tháng lịch liên tiếp có quan sát; tháng thiếu
  cắt chuỗi, không điền 0. Mẫu số 0 trả `NEW_ACTIVITY` hoặc `NO_ACTIVITY` với
  ratio `NULL`.
- `trend_label` là `RISING`, `FALLING`, `STABLE`, `LOW_VOLUME`,
  `NEW_ACTIVITY`, `NO_ACTIVITY`, `INSUFFICIENT_HISTORY` hoặc `MISSING`.
  Nhãn tăng/giảm cần vượt cả ngưỡng tỷ lệ và mức thay đổi tuyệt đối; mức hoạt
  động quá nhỏ thành `LOW_VOLUME` để tránh kết luận từ các số như 1 → 3.
- Baseline anomaly dùng tối đa 12 **tháng trước đó**, chỉ lấy đoạn liên tiếp
  gần nhất và cần ít nhất 6 tháng. `robust_z = (x - median) / (1.4826 × MAD)`.
  `HIGH`/`LOW` cần `|z| > 3` và sai khác tuyệt đối đạt ngưỡng trong config.
  Thiếu lịch sử, tháng không quan sát hoặc `MAD=0` trả trạng thái riêng với
  `robust_z=NULL`; không chia cho 0.

Các ngưỡng trong `configs/trend_analytics.json` là quy tắc phân tích khởi
tạo, chưa được hiệu chỉnh bằng backtest. Nhãn bất thường chỉ là tín hiệu thống
kê. Sự cố Seattle 05–07/2024 cần lớp `incident_awareness` để gắn cờ và phân
tích độ nhạy; trend không tự gán các biến động trong giai đoạn đó cho sự cố.
Khi kết hợp với dashboard hoặc scoring, luôn hiển thị scope, format, kỳ,
`data_version`, `rules_version` và trạng thái bằng chứng.

## Kiểm chứng trên publication hiện hành

Với Gold version `054b82c4b0f5be802d27f72d6537e480ba09aadef824206e6def46a3ee801fee`,
`run` tạo 72 overview rows và 36.000 book rows; `validate` so khớp digest
`f1336a8fa22af90231d7fc01c9db7c0341cddd59c3c61d154aed3c4d4b87099c`.
`replay` trả `REPRODUCED`, chạy lại `run` trả `REUSED`. Các test thuần kiểm
tra tháng thiếu, 0, sáu tháng liên tiếp, baseline chỉ dùng quá khứ, `MAD=0`
và ngưỡng sai khác tuyệt đối.

[Biên bản nghiệm thu module](trend_acceptance_2026-12-09.md) ghi các kiểm tra
PostgreSQL, kiểm thử lỗi có chủ đích và giới hạn phạm vi G4.

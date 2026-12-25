# Trend Analytics

`modules.trend_analytics` đọc một phiên bản Gold đã `PUBLISHED`, tính nhãn xu hướng
và bất thường theo tháng, rồi ghi kết quả có `data_version` và `rules_version`.
Module không gọi API, không thay đổi các bảng Gold và không suy diễn nguyên nhân của
bất thường. Kết quả giữ riêng hai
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
có lịch theo kỳ công bố. `observed=false` giữ `checkouts=NULL`, khác với số 0 quan sát
được. Module chặn tháng không có tổng quan, sai grain hoặc thiếu lịch của bản ghi.
Định dạng vắng mặt trong tháng được giữ là khoảng trống khi tính cửa sổ thời gian.
Chỉ các cặp tháng và định dạng có trên nguồn mới có dòng kết quả tổng quan.
`ops.current_trend_run` chỉ trỏ tới kết quả thành công của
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

## Kết quả MVP ngày 25/12/2026

Trên [bản công bố MVP](mvp_validation.md), `trend_v3_2026_12_09` tạo 108 dòng tổng quan và 36.000 dòng khóa sách × tháng. Có 29.692 dòng có quan sát và 6.308 dòng `MISSING`.

| Nhãn xu hướng của cohort | Số dòng |
| --- | ---: |
| `RISING` | 3.602 |
| `FALLING` | 7.200 |
| `STABLE` | 9.751 |
| `LOW_VOLUME` | 2.547 |
| `INSUFFICIENT_HISTORY` | 6.592 |
| `MISSING` | 6.308 |

Trong cùng bảng `ds.book_trends`, chỉ số bất thường đánh dấu 478 dòng `HIGH` và 1.575 dòng `LOW`. Có 56 dòng `ZERO_MAD`. Nhãn xu hướng và cờ bất thường đo hai khía cạnh khác nhau của cùng chuỗi.

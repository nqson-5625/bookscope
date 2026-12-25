# Dashboard BookScope

Dashboard là ứng dụng Streamlit tiếng Việt đọc dữ liệu BookScope đã công bố
trong PostgreSQL.
Trang chủ, menu, biểu đồ và bảng xếp hạng tham chiếu giao diện
[What’s Seattle Reading?](https://www.whats-seattle-reading.com/).

## Chạy tại máy phát triển

Chuẩn bị PostgreSQL BookScope và `.env` theo [hướng dẫn database](database.md).
Dashboard cần ít nhất một phiên bản Gold `PUBLISHED`. Trang Hỗ trợ quyết định
cần thêm Trend, Incident và Decision đã công bố tương thích.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:PYTHONPATH = 'src'
.\.venv\Scripts\python.exe -m modules.dashboard
```

Streamlit phục vụ tại `http://127.0.0.1:8501` theo mặc định. Có thể truyền
`--server.port=8502` hoặc `--server.headless=true` vào lệnh chạy.

## Các trang

Trang chủ `/` có bốn thẻ điều hướng và biểu đồ tổng lượt mượn. Nhấn biểu tượng
BookScope để về trang chủ, kính lúp để tìm sách hoặc menu bên phải để đổi trang.
Mục **Giới thiệu** hiển thị phiên bản Gold, Trend, Incident và Decision đang đọc.
Trên màn hình hẹp, mục này nằm trong menu.

| Trang | Dữ liệu và thao tác |
| --- | --- |
| [Tổng quan](http://127.0.0.1:8501/overview) | `ALL_ELIGIBLE_AGG`. Dùng thanh trượt dưới biểu đồ để chọn tháng. Chuyển giữa Tổng và Theo định dạng. Xem tổng lượt mượn trong kỳ, MoM/YoY của tháng cuối, tỷ trọng từng định dạng, vùng thời gian có sự cố và snapshot nguồn. |
| [Sách & Xếp hạng](http://127.0.0.1:8501/books) | `SELECTED_DETAIL` hoặc `ALL_ELIGIBLE_DETAIL` theo bản công bố. Tìm theo tên sách hoặc tác giả, đổi giữa hạng lượt mượn 3 tháng và hạng tăng trưởng 3 tháng. Mở lịch sử 12, 24 hoặc 36 tháng của bản ghi, xem nhãn trend và truy vết tháng quan sát. |
| [Hỗ trợ quyết định](http://127.0.0.1:8501/decision) | `SELECTED_DETAIL`. Đọc điểm đã công bố theo tháng, định dạng và chế độ `FLAGGED`, `RAW` hoặc `EXCLUDED`. Xem V/G/S, tập so sánh, cửa sổ bằng chứng, lý do, giới hạn và kết quả của ba chế độ. Tra tên sách hoặc tác giả để xem giải thích khi điểm trống. |
| [Độ tin cậy dữ liệu](http://127.0.0.1:8501/reliability) | Gate DQ hiện tại, phép kiểm theo kỳ và trường, bản ghi cách ly, timeline sự cố, lịch sử pipeline và bảng snapshot của publication. Có thể chọn DQ dùng để công bố hoặc lần DQ mới nhất khi hai lần khác nhau. |

Khi dùng `SELECTED_DETAIL`, Sách & Xếp hạng và Hỗ trợ quyết định hiển thị **Bản ghi cohort có quan sát**
và **Độ phủ lượt mượn của cohort** ngay dưới thông tin phạm vi. Hai thẻ đọc
`active_book_records` và `cohort_coverage` từ `gold.monthly_overview`, theo
tháng, định dạng và publication đang phục vụ. Độ phủ là tỷ lệ lượt mượn
detail trên tổng lượt mượn overview cùng tháng/định dạng, hiển thị hai chữ số
thập phân. Số bản ghi có quan sát bao gồm bản ghi có 0 lượt mượn. Tìm kiếm,
Top-K và chế độ sự cố không đổi hai chỉ số này; tập so sánh chấm điểm là chỉ
tiêu riêng. Thiếu chỉ số hiển thị `—`.

Tab Pipeline & lineage cho phép chọn từng lần chạy thực, xem trạng thái,
thời gian bắt đầu/kết thúc theo giờ Việt Nam và thời lượng từng bước. Bước
lỗi có vùng mở rộng để đọc lỗi đã lưu.

Trong chế độ Tổng, cột xanh nhạt biểu thị lượt mượn từng tháng. Khi tách theo
định dạng, chú giải hiển thị các định dạng có dữ liệu trong phiên bản đang xem.
Đường trung bình ba tháng chỉ tính khi tháng hiện tại và hai tháng liền trước
đều có quan sát trong khoảng đang xem. Bỏ chọn **Trung bình 3 tháng** để xem
đường nối số liệu từng tháng. Vùng xám đánh dấu kỳ có sự cố.

CSV mang phiên bản và phạm vi phục vụ việc đối chiếu. Tên sách và tác giả được
tra cứu theo phạm vi chi tiết của phiên bản. Khoảng trống trên chuỗi biểu thị tháng thiếu quan sát.
Giá trị 0 xuất hiện khi có đúng 0 lượt mượn được ghi nhận. Khi chọn tất cả định
dạng, MoM/YoY được tính từ tổng theo đúng tháng lịch và cùng phạm vi. Biểu đồ
tỷ trọng dùng mọi định dạng có quan sát trong khoảng tháng đã chọn.

## Đọc publication và kiểm thử

Dashboard dùng giao dịch PostgreSQL chỉ đọc. Con trỏ Decision chọn một bộ
Gold/Trend/Incident/Decision thành công và khớp checksum đầu vào. Các truy
vấn màn hình ghim bộ khóa này. Khi một con trỏ thượng nguồn đổi trước bước
Decision, dashboard tiếp tục phục vụ bộ đã ghim từ con trỏ Decision và hiển
thị trạng thái chờ. Khi chưa có Decision, dashboard hiển thị Gold đã công bố
và các kết quả Trend/Incident hiện hành tương thích nếu có.

```powershell
$env:PYTHONPATH = 'src'
$env:BOOKSCOPE_TEST_DB = '1'
.\.venv\Scripts\python.exe -m unittest tests.test_dashboard -v
```

[Bản công bố MVP ngày 25/12/2026](mvp_validation.md) có 108 dòng tổng quan, 72/72 snapshot đạt kiểm tra và 180 cảnh báo metadata. [Ảnh chụp dashboard](../README.md#phân-tích-và-dashboard) dùng cùng phiên bản Gold.

Kiểm thử PostgreSQL cần một bộ publication đầy đủ. Bài kiểm thử chuyển con
trỏ Gold cần thêm một Gold đã công bố để mô phỏng chuyển phiên bản trong giao
dịch rollback. Các kiểm thử Streamlit xác minh cả bốn trang và trạng thái
thiếu dữ liệu đáng tin cậy ở kỳ sự cố.

## Tài nguyên giao diện

Chạy ứng dụng từ thư mục gốc để Streamlit đọc [cấu hình](../.streamlit/config.toml).
[Thư mục static](../src/modules/dashboard/static/) chứa ảnh xem trước chụp từ bốn trang
và các phông chữ có bộ ký tự tiếng Việt. Các ảnh thẻ là minh họa tĩnh. Chỉ số và
biểu đồ bên dưới các thẻ luôn đọc publication đang phục vụ. Trang Sách & Xếp hạng
dùng ô giữ chỗ tỷ lệ 2:3 với [biểu tượng ảnh Lucide](../src/modules/dashboard/static/image.svg)
theo [giấy phép ISC](../src/modules/dashboard/static/lucide-LICENSE.txt).
Tên sách, tác giả và chỉ số xếp hạng hiển thị bên dưới mỗi ô.

Tiêu đề dùng [Fraunces](https://fontsource.org/fonts/fraunces), nội dung và biểu đồ
dùng [Inter](https://fontsource.org/fonts/inter). Cả hai phông được phục vụ tại máy
theo giấy phép [OFL của Fraunces](../src/modules/dashboard/static/fraunces-OFL.txt)
và [OFL của Inter](../src/modules/dashboard/static/inter-OFL.txt).
